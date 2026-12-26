"""Discoverable, user-verified WebAuthn credentials for the same-origin web client."""
import json
import secrets
import time
from threading import Lock
from urllib.parse import urlsplit

import webauthn
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import BigInteger, Column, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
    ResidentKeyRequirement, UserVerificationRequirement,
)
from . import main as core

app = core.app
UV = UserVerificationRequirement.REQUIRED
FLOW = "__Host-ppa_passkey"
TTL = 120


class Passkey(core.Base):
    __tablename__ = "web_passkeys"
    id = Column(Integer, primary_key=True)
    uid = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    credential = Column(String(1400), nullable=False, unique=True)
    handle = Column(LargeBinary, nullable=False)
    public_key = Column(LargeBinary, nullable=False)
    counter = Column(BigInteger, nullable=False)
    created = Column(BigInteger, nullable=False)


def revoke_all(db, uid):
    # Serialize account changes with enrollment and login, even for a first passkey.
    db.query(core.User.id).filter_by(id=uid).with_for_update().one()
    db.query(Passkey).filter_by(uid=uid).delete()


def origin(request):
    core.ent.browser_https(request)
    core.ent.browser_write(request)
    value = request.headers.get("origin", "")
    hosts = core.cloud.public_hosts() if core.cloud.CLOUD else None
    if (hosts is not None and value not in {"https://" + h for h in hosts}) or (
        hosts is None and value not in {core.FRONTEND_ORIGIN}
    ):
        raise HTTPException(403, "Alamat passkey tidak diizinkan.")
    return value


# This deployment uses one Uvicorn worker. Restart discards outstanding challenges.
_pending = {}
_lock = Lock()


def begin(response, options, binding, handle=None):
    now = time.monotonic()
    nonce = secrets.token_urlsafe(32)
    with _lock:
        while _pending:
            oldest = next(iter(_pending))
            if _pending[oldest][0] > now:
                break
            del _pending[oldest]
        if len(_pending) >= 2048:
            raise HTTPException(429, "Silakan coba lagi nanti.")
        _pending[nonce] = (now + TTL, binding, options.challenge, handle)
    response.set_cookie(FLOW, nonce, max_age=TTL, secure=True, httponly=True, samesite="strict")
    return json.loads(webauthn.options_to_json(options))


def finish(request, response, binding):
    with _lock:
        state = _pending.pop(request.cookies.get(FLOW), None)
    response.delete_cookie(FLOW, secure=True, httponly=True, samesite="strict")
    if not state or state[0] <= time.monotonic() or state[1] != binding:
        raise HTTPException(400, "Permintaan passkey berakhir. Silakan ulangi.")
    return state[2:]


def needs_trusted_session(db, user):
    if not core.cloud.CLOUD:
        return False
    mfa = db.get(core.AccountMFA,user.id)
    return bool((mfa and mfa.secret) or db.query(Passkey.id).filter_by(uid=user.id).first())


def check_enrollment(db, user, token):
    if core.decode_token(token).get("sid","").startswith("email-") and needs_trusted_session(db, user):
        raise HTTPException(403, "Masuk dengan Passkey untuk mengubah metode verifikasi.")
    if needs_trusted_session(db, user) and not core.decode_token(token).get("verified"):
        raise HTTPException(403, "Masuk kembali dengan passkey yang terdaftar atau password dan 2FA.")


def registration_binding(request, user):
    token = request.cookies.get(core.ent.COOKIE)
    if not token or request.headers.get("authorization"):
        raise HTTPException(403, "Gunakan sesi browser.")
    return ("register", origin(request), user.id, core.decode_token(token)["sid"])


def keys(db, uid):
    return db.query(Passkey).filter_by(uid=uid).order_by(Passkey.id).all()


@app.get("/api/security/passkeys")
def listing(db: Session = Depends(core.db_session), user=Depends(core.current_user)):
    return [{"id": k.id, "created": k.created} for k in keys(db, user.id)]


@app.post("/api/security/passkeys/register")
def register(data: core.MfaIn, request: Request, response: Response,
             db: Session = Depends(core.db_session), user=Depends(core.enrollment_user)):
    binding = registration_binding(request, user)
    check_enrollment(db, user, request.cookies[core.ent.COOKIE])
    core.reauthenticate(db, user, data.password, data.otp, "passkey_add")
    return prepare_registration(db, user, response, binding)


def prepare_registration(db, user, response, binding):
    saved = keys(db, user.id)
    if len(saved) >= 8:
        raise HTTPException(400, "Hapus salah satu passkey terlebih dahulu.")
    handle = saved[0].handle if saved else secrets.token_bytes(32)
    options = webauthn.generate_registration_options(
        rp_id=urlsplit(binding[1]).hostname, rp_name="PPA CONNECT",
        user_id=handle, user_name=user.email, user_display_name=user.name,
        timeout=TTL * 1000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True,
            user_verification=UV),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(k.credential)) for k in saved])
    return begin(response, options, binding, handle)


def verify(payload, site, challenge, key=None):
    try:
        data = json.loads(base64url_to_bytes(payload["response"]["clientDataJSON"]))
        if data.get("crossOrigin", False) or "topOrigin" in data:
            raise ValueError()
        args = dict(credential=payload, expected_origin=site, expected_rp_id=urlsplit(site).hostname,
                    expected_challenge=challenge, require_user_verification=True)
        if key is None:
            return webauthn.verify_registration_response(**args)
        if payload["response"]["userHandle"] != bytes_to_base64url(key.handle):
            raise ValueError()
        result = webauthn.verify_authentication_response(
            **args, credential_public_key=key.public_key, credential_current_sign_count=key.counter)
        if bytes_to_base64url(result.credential_id) != key.credential:
            raise ValueError()
        return result
    except Exception:
        raise HTTPException(400, "Verifikasi passkey gagal. Silakan ulangi.") from None


@app.post("/api/security/passkeys/confirm")
def confirm(payload: dict, request: Request, response: Response,
            db: Session = Depends(core.db_session), user=Depends(core.enrollment_user)):
    binding = registration_binding(request, user)
    check_enrollment(db, user, request.cookies[core.ent.COOKIE])
    challenge, handle = finish(request, response, binding)
    result = verify(payload, binding[1], challenge)
    db.query(core.User).filter_by(id=user.id).with_for_update().one()
    db.expire_all()
    check_enrollment(db, user, request.cookies[core.ent.COOKIE])
    if not user.active or not core.valid_session(db, user.id, binding[3],enrollment=True) or len(keys(db, user.id)) >= 8:
        raise HTTPException(403, "Sesi atau batas passkey berubah.")
    db.add(Passkey(uid=user.id, handle=handle, credential=bytes_to_base64url(result.credential_id),
                   public_key=result.credential_public_key, counter=result.sign_count, created=int(time.time())))
    if binding[3].startswith('setup-'):
        db.query(core.LoginSession).filter_by(user_id=user.id).filter(core.LoginSession.id.like('setup-%')).update({'revoked':True},synchronize_session=False)
    core.audit(db, user.id, "passkey_add", user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Passkey sudah didaftarkan.") from None
    return {"ok": True}


@app.post("/api/security/passkeys/{kid}/remove")
def remove(kid: int, data: core.MfaIn, request: Request,
           db: Session = Depends(core.db_session), user=Depends(core.current_user)):
    binding = registration_binding(request, user)
    check_enrollment(db, user, request.cookies[core.ent.COOKIE])
    core.reauthenticate(db, user, data.password, data.otp, "passkey_remove")
    db.query(core.User.id).filter_by(id=user.id).with_for_update().one()
    factor = db.get(core.AccountMFA,user.id)
    if core.cloud.CLOUD and not (factor and factor.secret) and len(keys(db,user.id))<=1:
        raise HTTPException(403,"Tambahkan metode verifikasi lain sebelum menghapus passkey terakhir.")
    if not db.query(Passkey).filter_by(uid=user.id, id=kid).delete():
        raise HTTPException(404, "Passkey tidak ditemukan.")
    db.query(core.LoginSession).filter(core.LoginSession.user_id == user.id,
        core.LoginSession.id != binding[3]).update({"revoked": True})
    core.audit(db, user.id, "passkey_remove", kid)
    db.commit()
    return {"ok": True}


@app.post("/api/auth/passkey/options")
def options(request: Request, response: Response):
    site = origin(request)
    core.enforce_limit(core.actions, ("passkey", request.client.host if request.client else ""), 300, 300)
    opts = webauthn.generate_authentication_options(
        rp_id=urlsplit(site).hostname, timeout=TTL * 1000, user_verification=UV)
    return begin(response, opts, ("login", site))


@app.post("/api/auth/passkey/login")
def authenticate(payload: dict, request: Request, response: Response, db: Session = Depends(core.db_session)):
    site = origin(request)
    challenge, _ = finish(request, response, ("login", site))
    cid = payload.get("id")
    if not isinstance(cid, str) or len(cid) > 1400:
        raise HTTPException(400, "Passkey tidak valid.")
    uid = db.query(Passkey.uid).filter_by(credential=cid).scalar()
    user = db.query(core.User).filter_by(id=uid, active=True).with_for_update().first()
    key = db.query(Passkey).filter_by(credential=cid, uid=uid).with_for_update().first()
    if not user or not key:
        raise HTTPException(400, "Passkey tidak tersedia. Masuk dengan password.")
    try:
        result = verify(payload, site, challenge, key)
    except HTTPException:
        core.audit(db, uid, "passkey_failed", uid)
        db.commit()
        raise
    key.counter = result.new_sign_count
    core.audit(db, uid, "passkey_login", uid)
    return core.issue_session(db, user, request, response, True, verified=True)
