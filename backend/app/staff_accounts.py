"""Staff lifecycle. Keep message ownership stable across address changes and removal."""
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, SecretStr
from sqlalchemy import Column, Integer, String, or_
from sqlalchemy.exc import IntegrityError

from . import main as m, email_otp, passkeys, employee_invites


class Removed(m.Base):
    __tablename__ = "removed_staff"
    uid = Column(Integer, primary_key=True)


class Change(m.Base):
    __tablename__ = "staff_email_changes"
    uid = Column(Integer, primary_key=True)
    issuer = Column(Integer, nullable=False)
    email = Column(String(190), nullable=False)
    nonce = Column(String(48), unique=True, nullable=False)
    issued = Column(Integer, nullable=False)
    attempts = Column(Integer, nullable=False)
    digest = Column(String(64), nullable=False)


def cancel(db, uid):
    db.query(Change).filter(or_(Change.uid == uid, Change.issuer == uid)).delete(
        synchronize_session=False)


def target(db, uid):
    u = db.query(m.User).filter_by(id=uid).populate_existing().with_for_update().first()
    if not u or db.get(Removed, uid):
        raise HTTPException(404, "Akun tidak ditemukan.")
    return u


def confirm(db, admin, proof):
    key = ("account_confirmation", admin.id)
    m.enforce_limit(m.actions, key, 5, 300)
    if not proof or not m.verify_password(proof.get_secret_value(), admin.password_hash):
        m.audit(db, admin.id, "reauth_failed", "staff_management")
        db.commit()
        raise HTTPException(403, "Periksa password admin.")
    m.actions.clear(key)


def staff(db, uid):
    user = target(db, uid)
    if user.role != "staff":
        raise HTTPException(403, "Tindakan ini hanya untuk akun staf.")
    return user


def revoke(db, uid):
    passkeys.revoke_all(db, uid)
    m.clear_pending_access(db, uid)
    db.query(m.LoginSession).filter_by(user_id=uid).update({"revoked": True})


class Removal(BaseModel):
    admin_password: SecretStr
    email: str


@m.app.delete("/api/admin/accounts/{uid}")
def remove(uid: int, data: Removal, db=Depends(m.db_session), admin=Depends(m.account_admin)):
    user = staff(db, uid)
    if user.email != data.email:
        raise HTTPException(409, "Email berubah. Muat ulang data akun.")
    confirm(db, admin, data.admin_password)
    revoke(db, uid)
    db.query(m.AccountMFA).filter_by(user_id=uid).delete()
    db.query(m.TemporaryPassword).filter_by(uid=uid).delete()
    db.query(employee_invites.Invitation).filter_by(email=user.email).delete()
    user.active = False
    user.password_hash = m.hash_password(secrets.token_urlsafe(48))
    user.email = "removed-" + secrets.token_hex(24) + "@example.invalid"
    db.add(Removed(uid=uid))
    m.audit(db, admin.id, "staff_removed", uid)
    db.commit()
    from .radius import clear_user
    clear_user(uid)
    return {"removed": True}


def digest(row, user, code):
    payload = json.dumps(["staff-email-v1", row.uid, row.issuer, row.email, row.nonce,
                          user.email, user.password_hash, code]).encode()
    return hmac.new(m.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


class Address(BaseModel):
    email: str


def available(db, email):
    if db.query(m.User.id).filter_by(email=email).first() or db.query(
            employee_invites.Invitation).filter_by(email=email).filter(
                employee_invites.Invitation.expires > time.time()).first():
        raise HTTPException(409, "Email sudah terdaftar atau memiliki undangan aktif.")


@m.app.post("/api/admin/accounts/{uid}/email")
def request_change(uid: int, data: Address, request: Request, db=Depends(m.db_session),
                   admin=Depends(m.account_admin)):
    site = passkeys.origin(request)
    user = staff(db, uid)
    email = data.email.strip().lower()
    if len(email) > 190 or not email_otp.address(email):
        raise HTTPException(400, "Alamat email baru tidak valid.")
    available(db, email)
    if not email_otp.ready():
        raise HTTPException(503, "Pengiriman email belum tersedia.")
    now = int(time.time())
    db.query(Change).filter(Change.issued <= now - 300).delete(synchronize_session=False)
    row = db.get(Change, uid)
    if row and row.issued:
        email_otp.check_resend(now, row.issued)
    m.enforce_limit(m.actions, ("change_staff", uid), 5, email_otp.SEND_WINDOW)
    m.enforce_limit(m.actions, ("change_mail", m.fingerprint(m.SECRET_KEY, email)), 5, email_otp.SEND_WINDOW)
    m.enforce_limit(m.actions, "change_total", 60, email_otp.SEND_WINDOW)
    nonce, code = secrets.token_hex(24), f"{secrets.randbelow(1000000):06d}"
    row = row or Change(uid=uid)
    issuer = admin.id
    row.email, row.issuer, row.nonce = email, issuer, nonce
    row.issued, row.attempts = now, 0
    row.digest = digest(row, user, code)
    db.add(row)
    db.commit()
    try:
        email_otp.deliver(email, code, change_url=f"{site}/#ganti-email/{nonce}")
    except Exception:
        db.query(Change).filter_by(uid=uid, nonce=nonce).delete(synchronize_session=False)
        m.audit(db, issuer, "email_delivery_failed", "staff_change")
        db.commit()
        raise HTTPException(503, "Email gagal terkirim. Alamat lama tetap digunakan.") from None
    m.audit(db, issuer, "staff_email_requested", uid)
    db.commit()
    return {"pending": True}


class Proof(employee_invites.Activation):
    password: SecretStr


@m.app.post("/api/auth/employee/change-email")
def complete(data: Proof, request: Request, db=Depends(m.db_session)):
    passkeys.origin(request)
    invalid = HTTPException(400, "Permintaan tidak berlaku. Minta admin mengirim kode baru.")
    ids = db.query(Change.uid, Change.issuer).filter_by(nonce=data.invitation).first()
    if not ids:
        raise invalid
    issuer = db.query(m.User).filter_by(id=ids.issuer, role="admin", active=True).with_for_update().first()
    user = staff(db, ids.uid)
    query = db.query(Change).filter_by(uid=ids.uid, nonce=data.invitation, issuer=ids.issuer)
    row = query.with_for_update().first()
    if not issuer or not row or row.issued + 300 <= time.time() or row.attempts >= 5:
        raise invalid
    code = data.otp.get_secret_value().strip()
    if not (len(code) == 6 and hmac.compare_digest(row.digest, digest(row, user, code))
            and m.verify_password(data.password.get_secret_value(), user.password_hash)):
        row.attempts += 1
        db.commit()
        raise HTTPException(400, "Periksa OTP dan password akun karyawan.")
    email = row.email
    available(db, email)
    if query.delete(synchronize_session=False) != 1:
        raise invalid
    revoke(db, ids.uid)
    user.email = email
    m.audit(db, ids.issuer, "staff_email_changed", ids.uid)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email sudah terdaftar.") from None
    from .radius import clear_user
    clear_user(ids.uid)
    return {"activated": True, "active": user.active}
