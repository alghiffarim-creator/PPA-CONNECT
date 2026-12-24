"""Browser background lock. Keep the original session ID for active field sharing."""
import time
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import Session
from pydantic import BaseModel

from . import main as m, passkeys as pk

GRACE = 300


class ScreenLock(m.Base):
    __tablename__ = "browser_screen_locks"
    sid = Column(String(64), primary_key=True)
    due = Column(Integer, nullable=False)
    expires = Column(Integer, nullable=False, index=True)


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
    db.query(ScreenLock).filter_by(sid=sid).delete()
    m.audit(db, user.id, "unlock_" + method, user.id)
    db.commit()
    return {"ok": True}


@m.app.post("/api/security/unlock/password")
def password(data: m.MfaIn, request: Request, db: Session = Depends(m.db_session),
             user=Depends(m.session_user)):
    sid = binding(request, user)
    token = m.decode_token(request.cookies[m.ent.COOKIE])
    factor = db.get(m.AccountMFA, user.id)
    if token.get("verified") and not (factor and factor.secret):
        raise HTTPException(403, "Sesi passkey harus dibuka dengan passkey. Pilih Keluar untuk login ulang.")
    m.reauthenticate(db, user, data.password, data.otp, "unlock")
    return unlock(db, user, sid, "password")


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
