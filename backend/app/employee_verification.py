"""Verify one employee creation without granting other privileges to email sessions."""
from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from . import main as core, passkeys


def binding(request, admin):
    _, site, uid, sid = passkeys.registration_binding(request, admin)
    return ("employee-create", site, uid, sid)


@core.app.post("/api/admin/users/verification")
def methods(request: Request, db=Depends(core.db_session), admin=Depends(core.account_admin)):
    scope = binding(request, admin)
    factor = db.get(core.AccountMFA, admin.id)
    if factor and factor.secret:
        return {"method": "totp"}
    if not scope[3].startswith("email-"):
        return {"method": "session"}
    if passkeys.keys(db, admin.id):
        return {"method": "passkey"}
    return {"method": "setup"}


@core.app.post("/api/admin/users/verification/passkey")
def options(request: Request, response: Response, db=Depends(core.db_session),
            admin=Depends(core.account_admin)):
    scope = binding(request, admin)
    core.enforce_limit(core.actions, (admin.id, "employee_options"), 20, 300)
    if not passkeys.keys(db, admin.id):
        raise HTTPException(400, "Passkey belum terdaftar.")
    # Discoverable credentials include the user handle required by passkeys.verify.
    opts = passkeys.webauthn.generate_authentication_options(
        rp_id=passkeys.urlsplit(scope[1]).hostname, timeout=passkeys.TTL * 1000,
        user_verification=passkeys.UV)
    return passkeys.begin(response, opts, scope)


class VerifiedCreation(BaseModel):
    employee: core.UserIn
    otp: SecretStr | None = None
    assertion: dict | None = None
    admin_password: SecretStr | None = None


def verify_once(db, admin, data, request, response, scope):
    if sum(v is not None for v in (data.otp, data.assertion, data.admin_password)) != 1:
        raise HTTPException(400, "Pilih satu metode verifikasi.")
    if data.admin_password is not None:
        if not scope[3].startswith("email-") or not core.verify_password(
                data.admin_password.get_secret_value(), admin.password_hash):
            raise HTTPException(403, "Periksa password admin.")
        return
    if data.otp is not None:
        code = data.otp.get_secret_value()
        factor = db.get(core.AccountMFA, admin.id)
        if not (factor and factor.secret and len(code) == 6 and code.isascii()
                and code.isdigit() and core.consume_factor(db, factor, code, allow_recovery=False)):
            raise HTTPException(400, "Kode tidak valid atau sudah dipakai. Masukkan kode terbaru.")
        return
    challenge, _ = passkeys.finish(request, response, scope)
    cid = data.assertion.get("id")
    if not isinstance(cid, str) or not 0 < len(cid) <= 1400:
        raise HTTPException(400, "Passkey tidak valid.")
    key = db.query(passkeys.Passkey).filter_by(uid=admin.id, credential=cid).with_for_update().first()
    if not key:
        raise HTTPException(400, "Pilih passkey milik akun admin ini.")
    result = passkeys.verify(data.assertion, scope[1], challenge, key)
    key.counter = result.new_sign_count


@core.app.post("/api/admin/users/verified")
def create_verified(data: VerifiedCreation, request: Request, response: Response,
                    db=Depends(core.db_session), admin=Depends(core.account_admin)):
    scope = binding(request, admin)
    limit_key = (admin.id, "employee_verification")
    core.enforce_limit(core.actions, limit_key, 5, 300)
    try:
        verify_once(db, admin, data, request, response, scope)
    except HTTPException:
        core.audit(db, admin.id, "reauth_failed", "employee_create")
        db.commit()
        raise
    core.audit(db, admin.id, "employee_verified", "employee_create")
    db.commit()  # Consume the proof even if an employee email is already taken.
    core.actions.clear(limit_key)
    # Recheck session, lock and permissions after committing the factor.
    creds = core.session_credentials(request, None)
    actor = core.current_user(request, creds, db)
    writer = core.account_admin(core.admin_only(actor), creds)
    return core.create_user(data.employee, db, writer, request)
