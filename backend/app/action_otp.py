"""One-time email confirmation for one sensitive web action."""
import hashlib
import hmac
import json
import secrets
import time
from typing import Literal

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, SecretStr
from sqlalchemy import Column, Integer, String

from . import email_otp, main as m, session_guard


class Code(m.Base):
    __tablename__ = "security_action_codes"
    sid = Column(String(64), primary_key=True)
    action = Column(String(32), primary_key=True)
    uid = Column(Integer, nullable=False, index=True)
    nonce = Column(String(48), nullable=False)
    issued = Column(Integer, nullable=False, index=True)
    digest = Column(String(64), nullable=False)
    attempts = Column(Integer, nullable=False)


class Send(BaseModel):
    action: Literal["password_change", "device"]
    password: SecretStr


def digest(row, user, otp):
    payload = json.dumps(["security-action-v1", row.sid, row.action, user.id,
                          user.email, user.password_hash, row.nonce, otp]).encode()
    return hmac.new(m.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


@m.app.post("/api/security/email/send")
def send(data: Send, request: Request, db=Depends(m.db_session), user=Depends(m.current_user)):
    sid = session_guard.binding(request, user)
    uid = user.id
    m.enforce_limit(m.actions, ("action_password", uid), 5, 300)
    if not m.verify_password(data.password.get_secret_value(), user.password_hash):
        m.audit(db, uid, "reauth_failed", data.action)
        db.commit()
        raise HTTPException(400, "Password akun salah.")
    m.actions.clear(("action_password", uid))
    address = user.email
    if not email_otp.ready() or not email_otp.address(address):
        raise HTTPException(503, "Pengiriman email belum tersedia.")
    session = db.query(m.LoginSession).filter_by(id=sid, user_id=uid, revoked=False).with_for_update().first()
    now = int(time.time())
    if not session or session.expires <= now:
        raise HTTPException(401, "Sesi tidak aktif.")
    db.query(Code).filter(Code.issued <= now-300).delete(synchronize_session=False)
    row = db.get(Code, (sid, data.action))
    if row:
        email_otp.check_resend(now, row.issued)
    m.enforce_limit(m.actions, ("action_send", uid), 5, 300)
    m.enforce_limit(m.actions, "action_total", 60, 300)
    row = row or Code(sid=sid, action=data.action, uid=uid)
    otp = f"{secrets.randbelow(1000000):06d}"
    nonce = secrets.token_hex(24)
    row.attempts, row.issued, row.nonce = 0, now, nonce
    row.digest = digest(row, user, otp)
    db.add(row)
    db.commit()
    purpose = "mengubah password" if data.action == "password_change" else "mendaftarkan perangkat chat terenkripsi"
    try:
        email_otp.deliver(address, otp, security_action=purpose)
    except Exception:
        db.query(Code).filter_by(sid=sid, nonce=nonce).delete(synchronize_session=False)
        m.audit(db, uid, "email_delivery_failed", data.action)
        db.commit()
        raise HTTPException(503, "Kode gagal dikirim. Coba lagi.") from None
    m.audit(db, uid, "security_code_sent", data.action)
    db.commit()
    return {"retry_after": 60}


def consume(db, user, creds, action, password, otp):
    if not creds:
        raise HTTPException(403, "Verifikasi sesi diperlukan.")
    sid = m.decode_token(creds.credentials)["sid"]
    key = (user.id, "sensitive")
    m.enforce_limit(m.actions, key, 5, 300)
    query = db.query(Code).filter_by(sid=sid, uid=user.id, action=action).filter(
        Code.issued > int(time.time())-300, Code.attempts < 5)
    row = query.with_for_update().first()
    if not (row and len(otp) == 6 and hmac.compare_digest(row.digest, digest(row, user, otp))
            and m.verify_password(password, user.password_hash)):
        if row:
            row.attempts += 1
        m.audit(db, user.id, "reauth_failed", action)
        db.commit()
        raise HTTPException(400, "Periksa password dan OTP email terbaru untuk tindakan ini.")
    if query.filter(Code.nonce == row.nonce).delete(synchronize_session=False) != 1:
        raise HTTPException(400, "Minta kode baru.")
    m.actions.clear(key)
    m.audit(db, user.id, "security_code_used", action)
    db.commit()
