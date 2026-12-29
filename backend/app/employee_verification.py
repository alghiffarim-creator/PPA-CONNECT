"""Verify one employee creation without granting other privileges to email sessions."""
from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr

from . import main as core, passkeys


def binding(request, admin):
    _, site, uid, sid = passkeys.binding(request, admin)
    return ("employee-create", site, uid, sid)


@core.app.post("/api/admin/users/verification")
def methods(request: Request, db=Depends(core.db_session), admin=Depends(core.account_admin)):
    scope = binding(request, admin)
    if not core.cloud.CLOUD:
        factor = db.get(core.AccountMFA, admin.id)
        if factor and factor.secret:
            return {"method": "totp"}
    return {"method": "password" if scope[3].startswith("email-") else "session"}


class VerifiedCreation(BaseModel):
    employee: core.UserIn
    otp: SecretStr | None = None
    model_config = {"extra": "forbid"}
    admin_password: SecretStr | None = None


def verify_once(db, admin, data, request, response, scope):
    if sum(v is not None for v in (data.otp, data.admin_password)) != 1:
        raise HTTPException(400, "Pilih satu metode verifikasi.")
    if data.admin_password is not None:
        if not scope[3].startswith("email-") or not core.verify_password(
                data.admin_password.get_secret_value(), admin.password_hash):
            raise HTTPException(403, "Periksa password admin.")
        return
    if data.otp is not None and not core.cloud.CLOUD:
        code = data.otp.get_secret_value()
        factor = db.get(core.AccountMFA, admin.id)
        if not (factor and factor.secret and len(code) == 6 and code.isascii()
                and code.isdigit() and core.consume_factor(db, factor, code, allow_recovery=False)):
            raise HTTPException(400, "Kode tidak valid atau sudah dipakai. Masukkan kode terbaru.")
        return
    raise HTTPException(403, "Konfirmasi password admin diperlukan.")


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
