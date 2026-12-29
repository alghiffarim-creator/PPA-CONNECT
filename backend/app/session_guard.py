"""Browser background lock. Keep the original session ID for active field sharing."""
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import Session
from pydantic import BaseModel

from . import main as m, passkeys as pk, email_otp

GRACE = 300


class ScreenLock(m.Base):
    __tablename__ = "browser_screen_locks"
    sid = Column(String(64), primary_key=True)
    due = Column(Integer, nullable=False)
    expires = Column(Integer, nullable=False, index=True)


class ScreenCode(m.Base):
    __tablename__ = "browser_unlock_codes"
    sid = Column(String(64), primary_key=True)
    nonce = Column(String(48), nullable=False)
    digest = Column(String(64), nullable=False)
    issued = Column(Integer, nullable=False, index=True)
    attempts = Column(Integer, nullable=False)


def locked(db, sid):
    row = db.get(ScreenLock, sid)
    return bool(row and row.due <= time.time())


def binding(request, user):
    m.ent.browser_https(request)
    m.ent.browser_write(request)
    token = request.cookies.get(m.ent.COOKIE)
    if not token or request.headers.get("authorization"):
        raise HTTPException(403, "Gunakan sesi browser.")
    return m.decode_token(token)["sid"]


class Visibility(BaseModel):
    hidden: bool


@m.app.post("/api/security/visibility")
def visibility(data: Visibility, request: Request, db: Session = Depends(m.db_session),
               user=Depends(m.session_user)):
    sid = binding(request, user)
    session = db.query(m.LoginSession).filter_by(id=sid).with_for_update().one()
    now = int(time.time())
    row = db.get(ScreenLock, sid)
    if row and row.due <= now:
        return {"locked": True}
    if data.hidden and not row:
        db.query(ScreenLock).filter(ScreenLock.expires < now).delete(synchronize_session=False)
        db.add(ScreenLock(sid=sid, due=now + GRACE, expires=session.expires))
    elif not data.hidden and row:
        db.delete(row)
    db.commit()
    return {"locked": False}


def unlock(db, user, sid, method):
    if not m.valid_session(db, user.id, sid):
        raise HTTPException(401, "Sesi berakhir.")
    db.query(ScreenCode).filter_by(sid=sid).delete(synchronize_session=False)
    db.query(ScreenLock).filter_by(sid=sid).delete()
    m.audit(db, user.id, "unlock_" + method, user.id)
    db.commit()
    return {"ok": True}


@m.app.post("/api/security/unlock/password")
def password(data: m.MfaIn, request: Request, db: Session = Depends(m.db_session),
             user=Depends(m.session_user)):
    sid = binding(request, user)
    # Resume only this existing session. Login and privileged actions retain their own MFA.
    key = (user.id, "screen_password")
    m.enforce_limit(m.actions, key, 5, 300)
    if not m.verify_password(data.password, user.password_hash):
        m.audit(db, user.id, "reauth_failed", "unlock")
        db.commit()
        raise HTTPException(400, "Password akun salah. Silakan coba lagi.")
    m.actions.clear(key)
    return unlock(db, user, sid, "password")


def screen_digest(user, sid, nonce, code):
    message = json.dumps(["ppa/screen/v1", user.id, user.email, user.password_hash,
                          sid, nonce, code]).encode()
    return hmac.new(m.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


@m.app.post("/api/security/unlock/email/send")
def send_code(request: Request, db: Session = Depends(m.db_session),
              user=Depends(m.session_user)):
    sid = binding(request, user)
    now = int(time.time())
    session = db.query(m.LoginSession).filter_by(id=sid, user_id=user.id, revoked=False).with_for_update().first()
    if not session or session.expires <= now:
        raise HTTPException(401, "Sesi berakhir.")
    # The device timer may have fired offline, before the visibility request arrived.
    lock = db.get(ScreenLock, sid)
    if not lock:
        db.add(ScreenLock(sid=sid, due=now, expires=session.expires))
    elif lock.due > now:
        lock.due = now
    previous = db.get(ScreenCode, sid)
    if previous and now - previous.issued < 60:
        wait = 60 - (now - previous.issued)
        raise HTTPException(429, f"Tunggu {wait} detik sebelum mengirim ulang.")
    destination, uid = user.email, user.id
    if not email_otp.ready() or not email_otp.address(destination):
        raise HTTPException(503, "OTP email belum tersedia. Gunakan password akun.")
    m.enforce_limit(m.actions, ("screen_send", uid), 5, 3600)
    m.enforce_limit(m.actions, "screen_mail_total", 60, 3600)
    db.query(ScreenCode).filter(ScreenCode.issued <= now - 300, ScreenCode.sid != sid).delete(synchronize_session=False)
    code = f"{secrets.randbelow(1000000):06d}"
    nonce = secrets.token_hex(24)
    row = previous or ScreenCode(sid=sid)
    row.nonce, row.issued, row.attempts = nonce, now, 0
    row.digest = screen_digest(user, sid, nonce, code)
    db.add(row)
    db.commit()
    try:
        email_otp.deliver(destination, code, screen_unlock=True)
    except Exception:
        db.query(ScreenCode).filter_by(sid=sid, nonce=nonce).delete(synchronize_session=False)
        m.audit(db, uid, "email_delivery_failed", "unlock")
        db.commit()
        raise HTTPException(503, "OTP belum terkirim. Coba lagi atau gunakan password.") from None
    m.audit(db, uid, "unlock_email_requested")
    db.commit()
    return {"sent": True, "retry_after": 60}


class ScreenProof(BaseModel):
    otp: str


@m.app.post("/api/security/unlock/email/verify")
def verify_code(data: ScreenProof, request: Request, db: Session = Depends(m.db_session),
                user=Depends(m.session_user)):
    sid = binding(request, user)
    if not locked(db, sid):
        raise HTTPException(400, "Tidak ada permintaan aktif untuk sesi ini.")
    query = db.query(ScreenCode).filter(ScreenCode.sid == sid,
        ScreenCode.issued > int(time.time()) - 300, ScreenCode.attempts < 5)
    row = query.with_for_update().first()
    if not row:
        raise HTTPException(400, "Kode sudah tidak berlaku. Minta OTP baru.")
    code = data.otp.strip()
    current = query.filter(ScreenCode.nonce == row.nonce)
    if not (len(code) == 6 and code.isascii() and code.isdigit()
            and hmac.compare_digest(row.digest, screen_digest(user, sid, row.nonce, code))):
        current.update({ScreenCode.attempts: ScreenCode.attempts + 1}, synchronize_session=False)
        m.audit(db, user.id, "reauth_failed", "unlock_email")
        db.commit()
        raise HTTPException(400, "Kode salah. Periksa OTP terbaru untuk perangkat ini.")
    if current.delete(synchronize_session=False) != 1:
        raise HTTPException(400, "Kode sudah digunakan. Minta OTP baru.")
    return unlock(db, user, sid, "email")


@m.app.post("/api/security/unlock/options")
def options(request: Request, response: Response, db: Session = Depends(m.db_session),
            user=Depends(m.session_user)):
    sid = binding(request, user)
    site = pk.origin(request)
    keys = pk.keys(db, user.id)
    if not keys:
        raise HTTPException(400, "Gunakan password. Akun belum memiliki passkey.")
    m.enforce_limit(m.actions, (user.id, "unlock_options"), 12, 60)
    opts = pk.webauthn.generate_authentication_options(
        rp_id=urlsplit(site).hostname, user_verification=pk.UV, timeout=pk.TTL*1000,
        allow_credentials=[pk.PublicKeyCredentialDescriptor(id=pk.base64url_to_bytes(k.credential)) for k in keys])
    return pk.begin(response, opts, ("unlock", site, user.id, sid))


@m.app.post("/api/security/unlock/passkey")
def passkey(payload: dict, request: Request, response: Response, db: Session = Depends(m.db_session),
            user=Depends(m.session_user)):
    sid = binding(request, user)
    site = pk.origin(request)
    challenge, _ = pk.finish(request, response, ("unlock", site, user.id, sid))
    cid = payload.get("id")
    if not isinstance(cid, str) or len(cid) > 1400:
        raise HTTPException(400, "Passkey tidak valid.")
    key = db.query(pk.Passkey).filter_by(uid=user.id, credential=cid).with_for_update().first()
    if not key:
        raise HTTPException(400, "Passkey tidak sesuai.")
    result = pk.verify(payload, site, challenge, key)
    key.counter = result.new_sign_count
    return unlock(db, user, sid, "passkey")
