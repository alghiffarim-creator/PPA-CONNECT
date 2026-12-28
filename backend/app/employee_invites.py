"""One-time employee email verification. No user/session exists until redemption."""
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import Column, Integer, String
from sqlalchemy.exc import IntegrityError

from . import main as core, email_otp, passkeys


class Invitation(core.Base):
    __tablename__ = "employee_invites"
    email = Column(String(190), primary_key=True)
    nonce = Column(String(64), unique=True, nullable=False)
    issuer = Column(Integer, nullable=False)
    name = Column(String(120), nullable=False)
    department = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False)
    password_hash = Column(String(256), nullable=False)
    expires = Column(Integer, nullable=False)
    issued = Column(Integer, nullable=False)
    attempts = Column(Integer, nullable=False)
    digest = Column(String(64), nullable=False)


def digest(row, code):
    message = json.dumps(["employee-invite-v1", row.nonce, row.email, row.issuer,
                          row.role, row.department, row.name, row.password_hash,
                          row.issued, code]).encode()
    return hmac.new(core.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def dispatch(db, row, site):
    now = int(time.time())
    if row.issued and now - row.issued < 60:
        raise HTTPException(429, "Tunggu 60 detik sebelum mengirim ulang.")
    destination, issuer, nonce = row.email, row.issuer, row.nonce
    core.enforce_limit(core.actions, ("invite-mail", core.fingerprint(core.SECRET_KEY, destination)), 5, 3600)
    core.enforce_limit(core.actions, "invite-total", 60, 3600)
    code = f"{secrets.randbelow(1000000):06d}"
    row.attempts = 0
    row.issued = now
    row.digest = digest(row, code)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Undangan sudah diproses. Periksa email.") from None
    try:
        email_otp.deliver(destination, code, invite_url=f"{site}/#aktivasi/{nonce}")
    except Exception:
        db.query(Invitation).filter_by(nonce=nonce, issued=now).delete(synchronize_session=False)
        core.audit(db, issuer, "email_delivery_failed", "employee_invite")
        db.commit()
        raise HTTPException(503, "OTP gagal dikirim. Minta admin mengirim undangan baru.") from None
    core.audit(db, issuer, "employee_invited")
    db.commit()
    return {"pending": True, "expires_in": 300}


@core.app.post("/api/admin/users/invite-staff")
def invite_staff(data: core.UserIn, request: Request, db=Depends(core.db_session),
                 admin=Depends(core.account_admin)):
    # The existing admin session can request a staff invitation only.
    # No direct account creation, role elevation, or persistent session upgrade.
    if data.role != "staff":
        raise HTTPException(403, "Verifikasi admin diperlukan untuk peran ini.")
    email = core.validate_employee(data, db, admin)
    return invite(db, admin, data, email, request)


def invite(db, admin, data, email, request):
    site = passkeys.origin(request)
    if not email_otp.address(email):
        raise HTTPException(400, "Periksa alamat email karyawan.")
    if not email_otp.ready():
        raise HTTPException(503, "Pengiriman OTP email belum tersedia.")
    now = int(time.time())
    db.query(Invitation).filter(Invitation.expires <= now).delete(synchronize_session=False)
    row = db.query(Invitation).filter_by(email=email).with_for_update().first()
    if row and row.role != "staff" and data.role == "staff":
        raise HTTPException(409, "Undangan untuk peran lain masih aktif.")
    if not row:
        row = Invitation(email=email)
    row.nonce = secrets.token_hex(24)
    row.issuer, row.name = admin.id, data.name.strip()
    row.department, row.role = data.department.strip(), data.role
    row.password_hash = core.hash_password(data.password)
    row.expires = now + 86400
    return dispatch(db, row, site)


class Ticket(BaseModel):
    invitation: str = Field(pattern="^[a-f0-9]{48}$")


class Activation(Ticket):
    otp: SecretStr


def lookup(db, token):
    row = db.query(Invitation).filter_by(nonce=token).with_for_update().first()
    if row and row.expires > time.time():
        issuer = db.query(core.User).filter_by(id=row.issuer, active=True, role="admin").with_for_update().first()
        if issuer and not db.query(core.User.id).filter_by(email=row.email).first():
            return row
    raise HTTPException(400, "Undangan tidak berlaku. Jika belum aktif, minta undangan baru.")


@core.app.post("/api/auth/employee/resend")
def resend(data: Ticket, request: Request, db=Depends(core.db_session)):
    site = passkeys.origin(request)
    return dispatch(db, lookup(db, data.invitation), site)


@core.app.post("/api/auth/employee/activate")
def activate(data: Activation, request: Request, db=Depends(core.db_session)):
    passkeys.origin(request)
    row = lookup(db, data.invitation)
    if row.issued + 300 <= time.time() or row.attempts >= 5:
        raise HTTPException(400, "Kode kedaluwarsa atau batas percobaan tercapai. Kirim ulang kode.")
    code = data.otp.get_secret_value()
    if not (len(code) == 6 and code.isascii() and code.isdigit()
            and hmac.compare_digest(row.digest, digest(row, code))):
        row.attempts += 1
        db.commit()
        raise HTTPException(400, "Kode salah. Periksa kembali kode terbaru di email.")
    user = core.User(name=row.name, department=row.department, role=row.role,
                     email=row.email, password_hash=row.password_hash)
    if db.query(Invitation).filter_by(nonce=row.nonce, digest=row.digest).delete(synchronize_session=False) != 1:
        raise HTTPException(409, "Undangan sudah berubah.")
    try:
        db.add(user)
        db.flush()
        core.mark_temporary(db, user.id)
        core.audit(db, row.issuer, "user_create", user.id)
        core.audit(db, user.id, "employee_email_verified")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Akun sudah terdaftar.") from None
    return {"activated": True}
