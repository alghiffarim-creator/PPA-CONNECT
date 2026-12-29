import os, hmac, hashlib, base64, json, time, secrets, uuid, asyncio
from pathlib import Path
from contextlib import asynccontextmanager
from sqlalchemy import event as sql_event
from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, WebSocket, WebSocketDisconnect, UploadFile, File, Form, Request, BackgroundTasks, Response
from fastapi.responses import FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from .passwords import hash_password, verify_password, PREFIX as ARGON_PREFIX
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, SecretStr
from sqlalchemy.exc import TimeoutError as PoolTimeout, OperationalError
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text, and_, or_, ForeignKey, func, case
from sqlalchemy.orm import declarative_base, sessionmaker, Session, object_session
from starlette.background import BackgroundTask
import sqlite3, tempfile, struct
from datetime import datetime, timezone
from . import push as push_transport
from . import enterprise as ent
from . import cloud, storage, chat_crypto, cloud_backup, compact_av
from starlette.concurrency import run_in_threadpool
from .alerts import signals
from .security import GuardMiddleware, strong_password, login_accounts, login_ips, actions, fingerprint
import logging

DATABASE_URL = cloud.database_url(os.getenv("DATABASE_URL", "sqlite:///./ppa_connect.db"))
def local_secret():
    configured = os.getenv("SECRET_KEY")
    if configured:
        if len(configured) < 32 or configured == "CHANGE-THIS-TO-A-LONG-RANDOM-SECRET":
            raise RuntimeError("SECRET_KEY lemah. Gunakan secret acak minimal 32 karakter atau hapus override untuk memakai .session-key lokal.")
        return configured
    if cloud.CLOUD: raise RuntimeError("Cloud mode requires a permanent SECRET_KEY")
    path = Path(__file__).resolve().parent.parent / ".session-key"
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f: f.write(secrets.token_hex(48))
    except FileExistsError: pass
    if os.name != "nt": path.chmod(0o600)
    value = path.read_text(encoding="utf-8").strip()
    if len(value)<32: raise RuntimeError(".session-key tidak valid; pulihkan dari backup privat.")
    return value

SECRET_KEY = local_secret()
CHAT_KEYS = chat_crypto.keyring(SECRET_KEY, cloud.CLOUD)
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@ppa.local").lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")

connect_args = {"check_same_thread": False} if DATABASE_URL.get_backend_name() == "sqlite" else {"prepare_threshold":None,"connect_timeout":10}
# Per process. Leave capacity for WebSockets and background work.
DB_SLOTS = asyncio.BoundedSemaphore(8) if DATABASE_URL.get_backend_name()=="postgresql" else None
DB_WAIT = 3
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, hide_parameters=True, **({"pool_size":6,"max_overflow":4,"pool_timeout":DB_WAIT,"pool_recycle":300} if DATABASE_URL.get_backend_name()=="postgresql" else {}))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(190), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    department = Column(String(100), default="Umum")
    role = Column(String(20), default="staff")
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, nullable=False)
    recipient_id = Column(Integer, nullable=True)  # null = room message
    room = Column(String(120), default="umum")
    body = Column(chat_crypto.ChatText(CHAT_KEYS, "messages"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    message_id = Column(Integer, ForeignKey("messages.id"), unique=True, nullable=False)
    storage_key = Column(String(80), nullable=False)
    filename = Column(String(250), nullable=False)
    media_type = Column(String(100), nullable=False)
    size = Column(Integer, nullable=False)

class ReadCursor(Base):
    __tablename__ = "read_cursors"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    conversation = Column(Integer, primary_key=True)  # 0 = general, otherwise peer ID
    last_id = Column(Integer, nullable=False, default=0)

# V2.4: new tables only. Existing database schema and messages remain intact.
class MessageExtra(Base):
    __tablename__ = "message_extras"
    message_id = Column(Integer, ForeignKey("messages.id"), primary_key=True)
    reply_id = Column(Integer, nullable=True)
    forwarded = Column(Boolean, default=False)
    edited = Column(Boolean, default=False)
    deleted = Column(Boolean, default=False)
class Reaction(Base):
    __tablename__ = "message_reactions"
    message_id = Column(Integer, ForeignKey("messages.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    emoji = Column(String(16), nullable=False)
class Pin(Base):
    __tablename__ = "message_pins"
    user_id = Column(Integer, primary_key=True)
    conversation = Column(Integer, primary_key=True)
    message_id = Column(Integer, nullable=False)
class DeliveryReceipt(Base):
    __tablename__ = "delivery_receipts"
    message_id = Column(Integer, primary_key=True)
    user_id = Column(Integer, primary_key=True)
class ProfileExtra(Base):
    __tablename__ = "profile_extras"
    user_id = Column(Integer, primary_key=True)
    avatar = Column(Text, default="")
    cover = Column(Text, default="")
    status = Column(String(140), default="")
class Presence(Base):
    __tablename__ = "user_presence"
    user_id = Column(Integer, primary_key=True)
    last_seen = Column(Integer, nullable=False)
class LoginSession(Base):
    __tablename__ = "login_sessions"
    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    device = Column(String(250), nullable=False)
    created = Column(Integer, nullable=False)
    expires = Column(Integer, nullable=False)
    revoked = Column(Boolean, default=False)
class AuditEvent(Base):
    __tablename__ = "admin_audit_events"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, nullable=False)
    action = Column(String(60), nullable=False)
    target = Column(String(150), default="")
    created = Column(Integer, nullable=False)


@sql_event.listens_for(AuditEvent, "after_insert")
def security_log(mapper, connection, record):
    signals.record(record.action)
    # Separate operational signal. No account names, target, GPS or message data.
    if cloud.CLOUD and record.action in {
        'user_create', 'user_deactivate', 'access_changed', 'password_reset',
        'session_revoke', 'radar_view', 'mfa_failed', 'radar_code_failed',
        'mfa_enable', 'mfa_disable', 'passkey_add', 'passkey_remove',
        'password_change', 'email_delivery_failed', 'reauth_failed'
    }:
        import logging
        logging.getLogger("uvicorn.error").info(
            "PPA security event=%s audit_id=%s actor_id=%s",
            record.action, record.id, record.actor_id)


class CallTiming(Base):
    __tablename__ = "call_timings"
    call_id = Column(Integer, primary_key=True)
    accepted = Column(Integer, nullable=True)
    finished = Column(Integer, nullable=True)
    outcome = Column(String(20), default="")
# V2.5: device subscriptions, tied to revocable login sessions.
class PushDevice(Base):
    __tablename__ = 'push_devices'
    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    endpoint = Column(Text, nullable=False)
    p256dh = Column(String(128), nullable=False)
    auth_key = Column(String(128), nullable=False)
    updated = Column(Integer, nullable=False)
class SecurityMigration(Base):
    __tablename__ = 'security_migrations'
    name = Column(String(80), primary_key=True)
    applied = Column(Integer, nullable=False)
class AccountMFA(Base):
    __tablename__ = 'account_mfa'
    user_id = Column(Integer, primary_key=True)
    secret = Column(Text, nullable=False, default='')
    pending = Column(Text, nullable=False, default='')
    pending_until = Column(Integer, nullable=False, default=0)
    recovery = Column(Text, nullable=False, default='[]')
    last_step = Column(Integer, nullable=False, default=-1)
app = FastAPI(title="PPA CONNECT API", version="3.0.11", docs_url=None if cloud.CLOUD else "/docs", redoc_url=None if cloud.CLOUD else "/redoc", openapi_url=None if cloud.CLOUD else "/openapi.json")


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Never reflect passwords, OTPs, upload bodies or private message data.
    return JSONResponse({"detail": "Data permintaan tidak valid."}, status_code=422)


APP_ORIGINS = {FRONTEND_ORIGIN, "http://127.0.0.1:5173"}
app.add_middleware(CORSMiddleware, allow_origins=list(APP_ORIGINS), allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-PPA-Client", "X-PPA-User"])
app.add_middleware(GuardMiddleware, origins=APP_ORIGINS)
if cloud.CLOUD:app.add_middleware(cloud.RenderEdge, hosts=cloud.public_hosts())
bearer = HTTPBearer(auto_error=False)

def session_credentials(request: Request, creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    if creds: return creds  # Non-browser API clients; never exposed by the web login.
    cookie=request.cookies.get(ent.COOKIE)
    if not cookie:return None
    ent.browser_https(request)
    if request.method not in ('GET','HEAD','OPTIONS'):ent.browser_write(request)
    expected=request.headers.get('X-PPA-User')
    if expected is not None and expected!=str(decode_token(cookie)['sub']):raise HTTPException(401,'Akun pada tab ini telah berubah. Muat ulang aplikasi.')
    return HTTPAuthorizationCredentials(scheme='Bearer',credentials=cookie)


BUSY = "Layanan sedang sibuk. Coba lagi sebentar."

@app.exception_handler(PoolTimeout)
async def pool_busy(request, exc):
    return JSONResponse({"detail": BUSY}, status_code=503, headers={"Retry-After": "3"})

async def db_session():
    # Queue before occupying a worker. Never replay writes on timeout.
    slots = DB_SLOTS
    if slots is not None:
        try:
            await asyncio.wait_for(slots.acquire(), timeout=DB_WAIT)
        except asyncio.TimeoutError:
            raise HTTPException(503, BUSY, headers={"Retry-After": "3"}) from None
    try:
        db = SessionLocal()
        try:
            yield db
        finally:
            await run_in_threadpool(db.close)
    finally:
        if slots is not None:
            slots.release()


# Perform comparable work on unknown accounts; no username enumeration via a fast failure.
DUMMY_HASH = hash_password(secrets.token_hex(32))

def require_strong_password(password):
    if not strong_password(password):
        raise HTTPException(400, "Gunakan password unik 14-256 karakter, bukan password contoh/bawaan.")

def enforce_limit(bucket, key, limit, window):
    retry = bucket.take(key, limit, window)
    if retry: raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi nanti.", headers={"Retry-After": str(retry)})

def make_token(user: User, session_id: Optional[str] = None, verified=False) -> str:
    payload = {"sub": user.id, "role": user.role, "exp": int(time.time()) + 60*60*12}
    if verified: payload["verified"] = True
    if session_id: payload["sid"] = session_id
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET_KEY.encode(), body.encode(), hashlib.sha256).digest()
    return body + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")

def decode_token(token: str):
    try:
        body, signature = token.split(".")
        expected = base64.urlsafe_b64encode(hmac.new(SECRET_KEY.encode(), body.encode(), hashlib.sha256).digest()).decode().rstrip("=")
        if not hmac.compare_digest(signature, expected): raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if payload["exp"] < time.time(): raise ValueError()
        return payload
    except Exception: raise HTTPException(401, "Sesi tidak valid atau sudah berakhir")

def valid_session(db, uid, sid, *, enrollment=False):
    if sid and sid.startswith('setup-') and not enrollment:
        return False
    if not sid: return False  # Sign in again after upgrading; old tokens cannot be revoked individually.
    row = db.get(LoginSession, sid)
    return bool(row and row.user_id == uid and not row.revoked and row.expires > time.time())

def audit(db, uid, action, target=""):
    db.add(AuditEvent(actor_id=uid,action=action,target=str(target)[:150],created=int(time.time())))

def session_user(request: Request, creds: Optional[HTTPAuthorizationCredentials] = Depends(session_credentials), db: Session = Depends(db_session)):
    if not creds: raise HTTPException(401, "Silakan login")
    payload = decode_token(creds.credentials)
    if cloud.CLOUD and not payload.get('verified') and (request is None or request.url.path not in {
            '/api/auth/logout','/api/field/me/radius/inside','/api/field/me/radius/stop'}):
        raise HTTPException(401,"Masuk ulang dengan passkey atau password dan 2FA.")
    if payload.get("sid","").startswith("field-") and (request is None or request.url.path not in {
        "/api/field/me/radius"+suffix for suffix in ("","/start","/inside","/stop","/reply")
    } | {"/api/auth/logout"}):
        raise HTTPException(403,"Sesi ini khusus Radar.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.active or not valid_session(db, user.id, payload.get("sid")): raise HTTPException(401, "Akun atau sesi tidak aktif")
    return user

def current_user(request: Request, creds: Optional[HTTPAuthorizationCredentials] = Depends(session_credentials), db: Session = Depends(db_session)):
    user = session_user(request, creds, db)
    if session_guard.locked(db, decode_token(creds.credentials)["sid"]):
        raise HTTPException(423, "Layar terkunci.")
    return user

def enrollment_user(request: Request, creds=Depends(session_credentials), db=Depends(db_session)):
    if not creds:
        raise HTTPException(401,"Masuk kembali untuk mendaftar.")
    payload = decode_token(creds.credentials)
    sid = payload.get("sid","")
    if not sid.startswith("setup-"):
        return current_user(request, creds, db)
    if request.headers.get('authorization') or not valid_session(db,payload['sub'],sid,enrollment=True):
        raise HTTPException(401,"Pendaftaran berakhir. Masuk kembali.")
    user = db.query(User).filter_by(id=payload['sub'],active=True).with_for_update().first()
    if not user:
        raise HTTPException(401,"Akun tidak aktif.")
    passkeys.check_enrollment(db,user,creds.credentials)
    return user


def admin_only(user: User = Depends(current_user)):
    if user.role != "admin": raise HTTPException(403, "Khusus administrator")
    return user

def account_admin(user=Depends(admin_only), creds=Depends(session_credentials)):
    if cloud.CLOUD and not decode_token(creds.credentials).get("verified"):
        raise HTTPException(403, "Untuk mengelola akun, masuk kembali dengan passkey atau password dan 2FA. Daftarkan di Pengaturan jika belum tersedia.")
    return user


def account_writer(admin=Depends(account_admin), creds=Depends(session_credentials)):
    if decode_token(creds.credentials).get("sid","").startswith("email-"):
        raise HTTPException(403, "Masuk dengan Passkey atau Authenticator untuk mengubah akun karyawan.")
    return admin


def clear_pending_access(db, uid, keep_sid=None):
    """Cancel unfinished logins and detach notifications in the revocation transaction."""
    staff_accounts.cancel(db, uid)
    db.query(employee_invites.Invitation).filter_by(issuer=uid).delete(synchronize_session=False)
    db.query(email_otp.Challenge).filter_by(uid=uid).delete(synchronize_session=False)
    db.query(field_access.Pairing).filter_by(uid=uid).delete(synchronize_session=False)
    devices = db.query(PushDevice).filter_by(user_id=uid)
    if keep_sid:
        devices = devices.filter(PushDevice.session_id != keep_sid)
    devices.delete(synchronize_session=False)


class TemporaryPassword(Base):
    __tablename__ = "temporary_passwords"
    uid = Column(Integer, ForeignKey("users.id"), primary_key=True)
    expires = Column(Integer, nullable=False)


def mark_temporary(db, uid):
    db.merge(TemporaryPassword(uid=uid, expires=int(time.time()) + 86400))


class LoginIn(BaseModel):
    email_login: bool = False
    email_challenge: str = ""
    new_password: str = ""
    email: str
    password: str
    otp: str = ""
    browser: bool = False
    offer_passkey: bool = False
class UserIn(BaseModel):
    name: str
    email: str
    password: str
    department: str = "Umum"
    role: str = "staff"
class MessageIn(BaseModel):
    body: str
    recipient_id: Optional[int] = None
    room: str = "umum"
    reply_id: Optional[int] = None
class ReadIn(BaseModel):
    recipient_id: Optional[int] = None
    through_id: int
class PasswordIn(BaseModel):
    current_password: str
    new_password: str
    otp: str = ""

def user_dict(u):
    db=object_session(u)
    p=db.get(ProfileExtra,u.id) if db else None
    seen=db.get(Presence,u.id) if db else None
    now=int(time.time())
    online=bool(u.active and any(v[0]==u.id and v[1]>now and valid_session(db,u.id,v[2]) for v in list(connections.values())))
    return {"id":u.id,"name":u.name,"email":u.email,"department":u.department,"role":u.role,"active":u.active,
            "avatar":profile_url(u.id,"avatar",p.avatar) if p else "","status":p.status if p else "","online":online,"last_seen":seen.last_seen if seen else None}

@app.on_event("startup")
def seed_admin():
    logger = logging.getLogger("uvicorn.error")
    stage = "DATABASE"
    try:
        logger.info("PPA startup: checking DATABASE")
        Base.metadata.create_all(bind=engine)
        logger.info("PPA startup: DATABASE OK")
        stage = "STORAGE"
        logger.info("PPA startup: checking STORAGE")
        storage.check_ready(engine)
        logger.info("PPA startup: STORAGE OK")
        stage = "VAPID"
        if cloud.CLOUD:push_transport.configure_cloud_key(SECRET_KEY)
        logger.info("PPA startup: VAPID OK")
    except Exception as exc:
        # Do not print exception messages, DSNs, SQL, or credentials.
        original = getattr(exc, "orig", exc)
        state = getattr(original, "sqlstate", None)
        allowed = {"28P01", "28000", "42501", "3D000", "08001", "08006", "53300", "57P03", "42P01"}
        logger.error("PPA STARTUP FAILED: stage=%s type=%s sqlstate=%s", stage, type(original).__name__, state if state in allowed else "unavailable")
        raise RuntimeError("PPA startup failed at " + stage + "; see sanitized diagnostic above") from None
    db = SessionLocal()
    try:
        if not db.get(SecurityMigration,'v29_browser_cookie'):
            # One-time revocation of all V2.8 sessions, including old localStorage tokens.
            db.query(LoginSession).filter_by(revoked=False).update({'revoked':True})
            db.query(PushDevice).delete()
            db.add(SecurityMigration(name='v29_browser_cookie',applied=int(time.time())))
            db.commit()
        if not db.query(User).first():
            if not strong_password(ADMIN_PASSWORD):
                logging.getLogger("uvicorn.error").warning("Database baru: set ADMIN_EMAIL dan ADMIN_PASSWORD unik minimal 14 karakter sebelum membuat admin pertama. Tidak ada password bawaan.")
                if cloud.CLOUD:raise RuntimeError("Set a unique ADMIN_PASSWORD (14-256 characters) for the first cloud admin")
                return
            if cloud.CLOUD and (not ADMIN_EMAIL or "@" not in ADMIN_EMAIL or ADMIN_EMAIL=="admin@ppa.local"):raise RuntimeError("Set ADMIN_EMAIL for the first cloud admin")
            db.add(User(name="Administrator PPA", email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD), department="IT", role="admin"))
            db.commit()
    finally: db.close()

@app.on_event("startup")
def background_protection():
    if compact_av.enabled():
        import threading
        threading.Thread(target=compact_av.worker,daemon=True).start()
    cloud_backup.start(engine,[Message.__table__,GroupPost.__table__])
    if cloud.CLOUD and os.getenv('PPA_GMAIL_SELF_TEST'):
        import threading
        threading.Thread(target=email_otp.self_test, daemon=True).start()


RADAR_APK_SHA256 = "9fb4a34a1d55c362a3a8c44f9571639f4c35804cae5ab70fc62090d51b923afa"


@app.get("/api/downloads/PPA-Radar-V10.6-Android.apk", response_class=FileResponse)
def android_radar_download(user: User = Depends(current_user)):
    apk = Path(__file__).parent / "downloads" / "PPA-Radar-V10.6-Android.apk"
    # Serve only the release that passed the offline scan, even for range requests.
    if not apk.is_file() or hashlib.sha256(apk.read_bytes()).hexdigest() != RADAR_APK_SHA256:
        raise HTTPException(503, "APK belum dapat diverifikasi. Hubungi admin.")
    return FileResponse(apk, filename=apk.name, media_type="application/vnd.android.package-archive",
                        headers={"X-Checksum-SHA256": RADAR_APK_SHA256})


@app.get("/api/health")
def health():
    status = signals.status()
    return {"status":"ok","service":"PPA CONNECT API","version":"3.0.11","recovery":cloud_backup.recovery,"history":cloud_backup.history,"media":cloud_backup.media,
            "archive":cloud_backup.state,"backup_fresh":cloud_backup.fresh(),
            "security_alert":status["auth_alert"] or status["last_delivery"] is False,
            "email_otp":email_otp.ready(), "scanner_stale":compact_av.stale(), "file_checks":compact_av.ready() if compact_av.enabled() else None}

@app.post("/api/auth/login")
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(db_session)):
    if data.browser:
        ent.browser_https(request);ent.browser_write(request)
    elif request.headers.get('sec-fetch-site') or request.headers.get('origin'):
        raise HTTPException(400, 'Gunakan login browser V2.9 melalui HTTPS.')
    email = data.email.strip().lower()
    # IP comes from Uvicorn's trusted proxy (Vite strips user-supplied forwarding headers).
    ip = request.client.host if request.client else "unknown"
    enforce_limit(login_ips, ip, 300 if cloud.CLOUD else 100, 300)
    account_key = fingerprint(SECRET_KEY, email[:190])
    enforce_limit(login_accounts, account_key, 5, 300)
    user = db.query(User).filter(User.email == email).first() if len(email) <= 190 else None
    original_hash = user.password_hash if user else DUMMY_HASH
    valid = verify_password(data.password, original_hash)
    if not user or not user.active or not valid:
        audit(db, 0, 'login_failed', account_key); db.commit()
        raise HTTPException(401, "Email atau password salah")
    user = db.query(User).filter_by(id=user.id, active=True, email=email, password_hash=original_hash).populate_existing().with_for_update().first()
    if not user:
        raise HTTPException(401, "Email atau password salah")
    temporary = db.get(TemporaryPassword, user.id)
    if temporary:
        if temporary.expires <= time.time():
            raise HTTPException(403, "Password sementara kedaluwarsa. Minta reset kepada admin.")
        if not data.new_password:
            raise HTTPException(409, "Ganti password sementara melalui website sebelum masuk.")
        require_strong_password(data.new_password)
        if data.password == data.new_password:
            raise HTTPException(400, "Pilih password baru yang berbeda.")
    mfa=db.get(AccountMFA,user.id)
    if data.email_login:
        if not data.browser or temporary:
            raise HTTPException(400, 'Gunakan login web dengan password permanen.')
        if mfa and mfa.secret:
            raise HTTPException(400, 'Authenticator aktif. Gunakan Masuk biasa atau Passkey.')
        if not data.email_challenge:
            return email_otp.send(db, user)
        email_otp.verify(db, user, data.email_challenge, data.otp.strip())
    elif mfa and mfa.secret:
        if not data.otp.strip():raise HTTPException(428,'Masukkan kode Authenticator atau recovery code.')
        if not consume_factor(db,mfa,data.otp):
            audit(db,user.id,'mfa_failed',user.id);db.commit()
            raise HTTPException(401,'Kode verifikasi tidak valid atau telah digunakan.')
    protected = data.email_login or bool(mfa and mfa.secret)
    if cloud.CLOUD and not protected:
        if not data.browser:
            if not data.otp:
                raise HTTPException(428,"Ambil kode Radar di Pengaturan web setelah masuk dengan passkey.")
            if not field_access.consume(db,user.id,data.otp):
                audit(db,user.id,"radar_code_failed"); db.commit()
                raise HTTPException(401,"Kode Radar salah atau sudah berakhir.")
            protected = True
        elif passkeys.keys(db,user.id):
            if email_otp.ready():
                raise HTTPException(403,"Gunakan Passkey atau pilih Kirim OTP ke email.")
            raise HTTPException(403,"Gunakan tombol Passkey untuk masuk. Jika perangkat hilang, hubungi admin.")
    login_accounts.clear(account_key)
    if temporary:
        user.password_hash = hash_password(data.new_password)
        db.delete(temporary)
        audit(db, user.id, "temporary_password_changed", user.id)
    elif os.getenv("PPA_REHASH_ON_LOGIN", "1") == "1" and not user.password_hash.startswith(ARGON_PREFIX):
        upgraded = hash_password(data.password)
        changed = db.query(User).filter_by(id=user.id, password_hash=user.password_hash).update(
            {"password_hash": upgraded}, synchronize_session=False)
        if changed != 1:
            raise HTTPException(409, "Silakan ulangi login.")
        audit(db, user.id, "password_hash_upgrade", user.id)
    return issue_session(db, user, request, response, data.browser, data.offer_passkey and not data.email_login, verified=protected, email_login=data.email_login)


def issue_session(db, user, request, response, browser, offer_passkey=False, verified=False, email_login=False):
    if browser and request.cookies.get(ent.COOKIE):
        try:
            previous=decode_token(request.cookies[ent.COOKIE]);old=db.get(LoginSession,previous.get('sid'))
            if old and old.user_id==previous['sub']:old.revoked=True
        except HTTPException:pass
    setup = cloud.CLOUD and browser and not verified
    scope = 'setup-' if setup else 'field-' if cloud.CLOUD and not browser else ''
    sid=('email-' if email_login else scope)+secrets.token_hex(24); now=int(time.time())
    lifetime = 600 if setup else 43200
    db.add(LoginSession(id=sid,user_id=user.id,device=request.headers.get('user-agent','Unknown')[:250],created=now,expires=now+lifetime))
    audit(db,user.id,'enrollment_start' if setup else 'radar_login' if scope else 'login',user.id);db.commit()
    token=make_token(user,sid,verified)
    if browser:
        response.set_cookie(ent.COOKIE,token,max_age=lifetime,path='/',secure=True,httponly=True,samesite='strict')
        if setup:
            result = {'enrollment_required':True,'uid':user.id}
            try:
                binding = ('register', passkeys.origin(request), user.id, sid)
                result['options'] = passkeys.prepare_registration(db,user,response,binding)
            except HTTPException:
                pass
            return result
        result = {'user': user_dict(user), 'session': 'cookie'}
        if offer_passkey and (verified or not passkeys.needs_trusted_session(db, user)):
            # Only a just-completed password login (including MFA, if enabled).
            try:
                binding = ('register', passkeys.origin(request), user.id, sid)
                result['passkey_options'] = passkeys.prepare_registration(db, user, response, binding)
            except HTTPException:
                # A full credential list or unavailable challenge must not block login.
                pass
        return result
    return {"access_token":token,"token_type":"bearer","user":user_dict(user)}

@app.get("/api/auth/me")
def me(user: User = Depends(session_user), db: Session = Depends(db_session), creds=Depends(session_credentials)):
    if session_guard.locked(db, decode_token(creds.credentials)["sid"]):
        return {"locked": True, "id": user.id}
    return user_dict(user)

@app.post("/api/auth/change-password")
def change_password(data: PasswordIn, creds: HTTPAuthorizationCredentials = Depends(session_credentials), db: Session = Depends(db_session), user: User = Depends(current_user)):
    enforce_limit(actions, (user.id, "password_change"), 5, 300)
    passkeys.check_enrollment(db, user, creds.credentials)
    require_strong_password(data.new_password)
    if data.current_password == data.new_password:
        raise HTTPException(400, "Password baru harus berbeda.")
    reauthenticate(db,user,data.current_password,data.otp,"password_change")
    user.password_hash = hash_password(data.new_password); sid=decode_token(creds.credentials).get("sid"); db.query(LoginSession).filter(LoginSession.user_id==user.id,LoginSession.id!=sid).update({"revoked":True}); clear_pending_access(db,user.id,sid); audit(db,user.id,"password_change",user.id); db.commit()
    return {"message":"Password berhasil diubah"}

@app.get("/api/users")
def list_users(db: Session = Depends(db_session), user: User = Depends(current_user)):
    return [user_dict(u) for u in db.query(User).filter(User.active == True).order_by(User.name).all()]

def validate_employee(data, db, admin):
    enforce_limit(actions, (admin.id, "create_user"), 30, 60)
    require_strong_password(data.password)
    if not data.name.strip() or len(data.name)>120 or not data.department.strip() or len(data.department)>100: raise HTTPException(400, "Nama/departemen tidak valid")
    email = data.email.lower().strip()
    if not 3 <= len(email) <= 190 or email.count("@") != 1 or any(c.isspace() for c in email) or not all(email.split("@")): raise HTTPException(400, "Email tidak valid")
    if db.query(User).filter(User.email == email).first(): raise HTTPException(409, "Email sudah terdaftar")
    if data.role not in ("staff", "department_admin", "admin"): raise HTTPException(400, "Role tidak valid")
    return email


@app.post("/api/admin/users")
def create_user(data: UserIn, db: Session = Depends(db_session), admin: User = Depends(account_writer), request: Request = None):
    email = validate_employee(data, db, admin)
    if cloud.CLOUD or (request and request.headers.get("x-ppa-invite") == "1"):
        return employee_invites.invite(db, admin, data, email, request)
    u = User(name=data.name, email=email, password_hash=hash_password(data.password), department=data.department, role=data.role)
    db.add(u); db.flush(); mark_temporary(db, u.id); audit(db,admin.id,"user_create",u.id); db.commit(); db.refresh(u)
    return user_dict(u)

@app.patch("/api/admin/users/{user_id}/deactivate")
def deactivate_user(user_id: int, db: Session = Depends(db_session), admin: User = Depends(account_writer)):
    u = db.get(User, user_id)
    if not u: raise HTTPException(404, "Pengguna tidak ditemukan")
    if u.id == admin.id: raise HTTPException(400, "Admin tidak dapat menonaktifkan akunnya sendiri")
    passkeys.revoke_all(db, u.id)
    clear_pending_access(db, u.id)
    u.active = False; db.query(LoginSession).filter_by(user_id=u.id).update({"revoked":True}); audit(db,admin.id,"user_deactivate",u.id); db.commit()
    from .radius import clear_user
    clear_user(u.id)
    return {"message":"Akun dinonaktifkan"}

MAX_FILE = 10 * 1024 * 1024
UPLOAD_DIR = storage.ROOT
FILE_TYPES = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".gif":"image/gif", ".webp":"image/webp", ".pdf":"application/pdf", ".docx":"application/octet-stream", ".xlsx":"application/octet-stream", ".pptx":"application/octet-stream", ".doc":"application/octet-stream", ".xls":"application/octet-stream", ".txt":"application/octet-stream", ".csv":"application/octet-stream", ".mp4":"application/octet-stream", ".mp3":"audio/mpeg", ".webm":"audio/webm", ".ogg":"audio/ogg", ".m4a":"audio/mp4", ".wav":"audio/wav", ".aac":"audio/aac", ".3gp":"audio/3gpp"}

def safe_storage(root, key):
    if not key or Path(key).name != key or '/' in key or '\\' in key:
        raise HTTPException(404, "File tidak ditemukan")
    path = (root / key).resolve()
    if path.parent != root.resolve(): raise HTTPException(404, "File tidak ditemukan")
    return path

def serialize_message(db, m):
    return serialize_messages(db, [m])[0]


def serialize_messages(db, rows, deliver_to=None):
    """Load related records once per authorized page, including one level of replies."""
    if not rows:
        return []
    messages = {m.id: m for m in rows}
    ids = set(messages)
    extras = {e.message_id:e for e in db.query(MessageExtra).filter(MessageExtra.message_id.in_(ids))}
    missing = {e.reply_id for e in extras.values() if e.reply_id and not e.deleted} - ids
    if missing:
        messages.update({m.id:m for m in db.query(Message).filter(Message.id.in_(missing))})
        extras.update({e.message_id:e for e in db.query(MessageExtra).filter(MessageExtra.message_id.in_(missing))})
    authors = {m.sender_id for m in messages.values()}
    names = dict(db.query(User.id, User.name).filter(User.id.in_(authors)).all())
    files = {a.message_id:a for a in db.query(Attachment).filter(Attachment.message_id.in_(messages.keys()))}
    reactions_by_id = {}
    for r in db.query(Reaction).filter(Reaction.message_id.in_(ids)):
        reactions_by_id.setdefault(r.message_id, []).append({"user_id":r.user_id,"emoji":r.emoji})
    polls = dict(db.query(social.Poll.message_id, social.Poll.id).filter(social.Poll.message_id.in_(ids)).all())
    recipients = {m.recipient_id for m in rows if m.recipient_id is not None}
    reads, delivered = {}, set()
    if recipients:
        reads = {(r.user_id,r.conversation):r.last_id for r in db.query(ReadCursor).filter(
            ReadCursor.user_id.in_(recipients), ReadCursor.conversation.in_(authors))}
        delivered = {(r.message_id,r.user_id) for r in db.query(DeliveryReceipt).filter(
            DeliveryReceipt.message_id.in_(ids))}
    pending = [m.id for m in rows if deliver_to is not None and m.recipient_id == deliver_to
               and (m.id,deliver_to) not in delivered]
    delivered.update((mid,deliver_to) for mid in pending)
    result = []
    for m in rows:
        extra = extras.get(m.id)
        deleted = bool(extra and extra.deleted)
        a = None if deleted else files.get(m.id)
        reply = None
        if extra and extra.reply_id and not deleted:
            parent = messages.get(extra.reply_id)
            if parent and same_conversation(parent,m.sender_id,m.recipient_id):
                pe, pa = extras.get(parent.id), files.get(parent.id)
                reply = {"id":parent.id,"name":names.get(parent.sender_id,"Pengguna"),
                         "body":"Pesan dihapus" if pe and pe.deleted else (parent.body or (pa.filename if pa else "Pesan"))[:180]}
        receipts = "sent"
        if m.recipient_id is not None:
            if reads.get((m.recipient_id,m.sender_id),0) >= m.id: receipts = "read"
            elif (m.id,m.recipient_id) in delivered: receipts = "delivered"
        reactions = [] if deleted else reactions_by_id.get(m.id, [])
        result.append({"poll_id":None if deleted else polls.get(m.id),"type":"chat", "id":m.id,"sender_id":m.sender_id,"sender_name":names.get(m.sender_id,"Pengguna"), "recipient_id":m.recipient_id,"body":"" if deleted else m.body,"room":m.room,"created_at":m.created_at.replace(tzinfo=timezone.utc).isoformat(), "attachment": {"id":a.id,"filename":a.filename,"media_type":a.media_type,"size":a.size} if a else None,"reply":reply,"forwarded":bool(extra and extra.forwarded and not deleted),"edited":bool(extra and extra.edited and not deleted),"deleted":deleted,"receipt":receipts,"reactions":reactions})
    # Commit only new receipts after serialization to avoid reloading expired ORM rows.
    if pending:
        mark_delivered(db, deliver_to, pending)
    return result


def check_recipient(db, user, recipient_id):
    if recipient_id is None: return
    target = db.get(User, recipient_id)
    if recipient_id == user.id or not target or not target.active:
        raise HTTPException(400, "Penerima tidak valid atau tidak aktif")

@app.get("/api/messages")
def get_messages(recipient_id: Optional[int] = None, room: str = "umum", db: Session = Depends(db_session), user: User = Depends(current_user)):
    q = db.query(Message)
    if recipient_id is None:
        q = q.filter(Message.room == "umum", Message.recipient_id.is_(None))
    else:
        q = q.filter(or_(and_(Message.sender_id == user.id, Message.recipient_id == recipient_id), and_(Message.sender_id == recipient_id, Message.recipient_id == user.id)))
    rows = q.order_by(Message.id.desc()).limit(100).all()
    return serialize_messages(db, rows[::-1], user.id if recipient_id is not None else None)

@app.get("/api/messages/unread")
def unread(db: Session = Depends(db_session), user: User = Depends(current_user)):
    key = case((Message.recipient_id.is_(None), 0), else_=Message.sender_id)
    rows = (db.query(key, func.count(Message.id))
        .outerjoin(ReadCursor, and_(ReadCursor.user_id == user.id, ReadCursor.conversation == key))
        .outerjoin(MessageExtra, MessageExtra.message_id == Message.id)
        .filter(or_(MessageExtra.deleted.is_(None),MessageExtra.deleted == False),Message.sender_id != user.id,
                or_(Message.recipient_id == user.id, and_(Message.recipient_id.is_(None), Message.room == "umum")),
                Message.id > func.coalesce(ReadCursor.last_id, 0))
        .group_by(key).all())
    return {"counts": {str(k): n for k, n in rows}}

@app.post("/api/messages/read")
async def mark_read(data: ReadIn, db: Session = Depends(db_session), user: User = Depends(current_user)):
    uid = await run_in_threadpool(update_cursor, data, db, user)
    await broadcast({"type":"read_sync", "sender_id":uid, "recipient_id":uid})
    return {"ok": True}

def update_cursor(data, db, user):
    uid = user.id
    key = data.recipient_id or 0
    q = db.query(func.max(Message.id)).filter(Message.id <= data.through_id, Message.sender_id != user.id)
    if data.recipient_id is None:
        q = q.filter(Message.recipient_id.is_(None), Message.room == "umum")
    else:
        q = q.filter(Message.sender_id == data.recipient_id, Message.recipient_id == user.id)
    last = q.scalar()
    if last is not None:
        if engine.dialect.name in ("sqlite","postgresql"):
            if engine.dialect.name=="sqlite":from sqlalchemy.dialects.sqlite import insert
            else:from sqlalchemy.dialects.postgresql import insert
            stmt = insert(ReadCursor).values(user_id=user.id, conversation=key, last_id=last)
            db.execute(stmt.on_conflict_do_update(index_elements=[ReadCursor.user_id, ReadCursor.conversation], set_={"last_id": (func.max(ReadCursor.last_id,last) if engine.dialect.name=="sqlite" else func.greatest(ReadCursor.last_id,last))}))
        else:
            cursor = db.get(ReadCursor, (user.id, key))
            if cursor: cursor.last_id = max(cursor.last_id, last)
            else: db.add(ReadCursor(user_id=user.id, conversation=key, last_id=last))
        db.commit()
    db.close()
    return uid

connections = {}  # WebSocket -> (authenticated user ID, token expiration, session ID).

def active_sessions(db, ids):
    if not ids:
        return {}
    return {sid: (uid, expiry) for sid, uid, expiry in (
        db.query(LoginSession.id, LoginSession.user_id, LoginSession.expires)
        .join(User, User.id == LoginSession.user_id)
        .filter(LoginSession.id.in_(ids), User.active.is_(True),
                LoginSession.revoked.is_(False), LoginSession.expires > time.time()).all())}

def socket_sessions(ids):
    with SessionLocal() as db:
        sessions = active_sessions(db, ids)
        for (sid,) in db.query(session_guard.ScreenLock.sid).filter(
                session_guard.ScreenLock.sid.in_(ids), session_guard.ScreenLock.due <= time.time()):
            sessions.pop(sid, None)
        return sessions

async def broadcast(event):
    targets = None if event["recipient_id"] is None else {event["sender_id"], event["recipient_id"]}
    peers = [(ws, login) for ws, login in list(connections.items())
             if targets is None or login[0] in targets]
    if not peers:
        return
    try:
        sessions = await asyncio.to_thread(socket_sessions, {login[2] for _, login in peers})
    except (PoolTimeout, OperationalError):
        # Already committed. Let clients resync, never send without validation.
        import logging
        logging.warning("Live delivery deferred: database unavailable")
        return

    async def deliver(ws, login):
        if connections.get(ws) != login:
            return
        uid, expires, sid = login
        owner, until = sessions.get(sid, (None, 0))
        if owner != uid or min(expires, until) <= time.time():
            connections.pop(ws, None)
            try: await asyncio.wait_for(ws.close(code=4401), timeout=2)
            except Exception: pass
            return
        try: await asyncio.wait_for(ws.send_json(event), timeout=2)
        except Exception: connections.pop(ws, None)

    await asyncio.gather(*(deliver(ws, login) for ws, login in peers))

def save_message(db, user, body, recipient_id, attachment=None, reply_id=None, forwarded=False):
    check_recipient(db, user, recipient_id)
    body = body.strip()
    if len(body) > 4000 or (not body and not attachment): raise HTTPException(400, "Pesan kosong atau melebihi 4000 karakter")
    msg = Message(sender_id=user.id, recipient_id=recipient_id, room="umum" if recipient_id is None else "direct", body=body)
    if reply_id is not None:
        parent=db.get(Message,reply_id)
        if not parent or not same_conversation(parent,user.id,recipient_id) or is_deleted(db,parent.id): raise HTTPException(404,"Pesan balasan tidak tersedia")
    db.add(msg); db.flush()
    if reply_id is not None or forwarded: db.add(MessageExtra(message_id=msg.id,reply_id=reply_id,forwarded=forwarded))
    if attachment:
        db.add(Attachment(message_id=msg.id, **attachment))
    db.commit(); db.refresh(msg)
    event = serialize_message(db, msg)
    db.close()
    return event

@app.post("/api/messages")
async def post_message(data: MessageIn, background: BackgroundTasks, db: Session = Depends(db_session), user: User = Depends(current_user)):
    enforce_limit(actions, (user.id,"message"), 90, 60)
    event = await run_in_threadpool(save_message, db, user, data.body, data.recipient_id, reply_id=data.reply_id)
    await broadcast(event)
    background.add_task(push_message, event["id"])
    return event

# One shared lane per server process. Wait outside both the DB pool and worker pool.
UPLOAD_WAIT = 60

@app.on_event("startup")
async def init_upload_lane():
    app.state.upload_slots = asyncio.BoundedSemaphore(3)
    app.state.upload_pending = 0

async def upload_lane(creds=Depends(session_credentials)):
    if not creds:
        raise HTTPException(401, "Silakan login")
    decode_token(creds.credentials)
    state = app.state
    if state.upload_pending >= 45:
        raise HTTPException(503, "Antrean unggahan penuh. Coba lagi nanti.", headers={"Retry-After":"5"})
    state.upload_pending += 1
    slots = state.upload_slots
    try:
        try:
            await asyncio.wait_for(slots.acquire(), UPLOAD_WAIT)
        except asyncio.TimeoutError:
            raise HTTPException(503, "Antrean unggahan sibuk. Coba lagi nanti.", headers={"Retry-After":"5"}) from None
        try:
            yield creds
        finally:
            slots.release()
    finally:
        state.upload_pending -= 1


async def upload_db(creds, operation, stored=None):
    # Recheck the session in a fresh transaction after any slow storage I/O.
    committed = False
    def on_commit(session):
        nonlocal committed
        committed = True
    def run(db):
        if stored:
            sql_event.listen(db, "after_commit", on_commit, once=True)
        return operation(db, current_user(None, creds, db))
    try:
        async with asynccontextmanager(db_session)() as db:
            return await run_in_threadpool(run, db)
    except BaseException:
        if stored and not committed:
            for root, key in stored:
                await run_in_threadpool(storage.delete, root, key)
        raise


@app.post("/api/messages/attachment")
async def upload_attachment(background: BackgroundTasks, file: UploadFile = File(...), body: str = Form(""), recipient_id: Optional[int] = Form(None), reply_id: Optional[int] = Form(None), creds=Depends(upload_lane, scope="function")):
    def authorize(db, user):
        enforce_limit(actions, (user.id,"upload"), 20, 60)
        check_recipient(db, user, recipient_id)
    await upload_db(creds, authorize)
    if len(body) > 4000: raise HTTPException(400, "Pesan terlalu panjang")
    name = Path((file.filename or "file").replace("\\", "/")).name[:250]
    ext = Path(name).suffix.lower()
    if ext not in FILE_TYPES: raise HTTPException(400, "Jenis file tidak didukung")
    content = await file.read(MAX_FILE + 1)
    if not content or len(content) > MAX_FILE: raise HTTPException(400, "File kosong atau melebihi 10 MB")
    # Only render raster images with recognized signatures; other files are downloads.
    media = FILE_TYPES[ext]
    signatures = {".png": content.startswith(b"\x89PNG\r\n\x1a\n"), ".jpg": content.startswith(b"\xff\xd8\xff"), ".jpeg": content.startswith(b"\xff\xd8\xff"), ".gif": content[:6] in (b"GIF87a",b"GIF89a"), ".webp": content[:4]==b"RIFF" and content[8:12]==b"WEBP"}
    if ext in signatures and not signatures[ext]: raise HTTPException(400, "Isi gambar tidak sesuai ekstensi")
    audio_signatures = {".webm": content.startswith(b"\x1a\x45\xdf\xa3"), ".ogg": content.startswith(b"OggS"), ".m4a": content[4:8] == b"ftyp", ".wav": content[:4] == b"RIFF" and content[8:12] == b"WAVE", ".3gp": content[4:8] == b"ftyp", ".aac": len(content)>1 and content[0]==255 and content[1]&0xF0==0xF0, ".mp3": content.startswith(b"ID3") or (len(content)>1 and content[0]==255 and content[1]&0xE0==0xE0)}
    if ext in audio_signatures and not audio_signatures[ext]: raise HTTPException(400, "Isi audio tidak sesuai ekstensi")
    await run_in_threadpool(ent.scan_upload,content,ext)
    key = storage.new_key(uuid.uuid4().hex + ext)
    await run_in_threadpool(storage.put,UPLOAD_DIR,key,content)
    attachment = {"storage_key":key,"filename":name,"media_type":media,"size":len(content)}
    def persist(db, user):
        return save_message(db, user, body, recipient_id, attachment, reply_id=reply_id)
    event = await upload_db(creds, persist, [(UPLOAD_DIR,key)])
    await broadcast(event)
    background.add_task(push_message, event["id"])
    return event

@app.get("/api/attachments/{attachment_id}")
def download_attachment(attachment_id: int, request: Request, db: Session = Depends(db_session), user: User = Depends(current_user)):
    a = db.get(Attachment, attachment_id)
    m = db.get(Message, a.message_id) if a else None
    if not m or not can_view(m,user.id) or is_deleted(db,m.id):
        raise HTTPException(404, "Lampiran tidak ditemukan")
    return storage.response(UPLOAD_DIR,a.storage_key,request, filename=a.filename, media_type=a.media_type, content_disposition_type="inline" if a.media_type.startswith(("audio/", "image/")) else "attachment", headers={"X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store","Content-Security-Policy":"default-src 'none'; sandbox"})

def socket_packet(uid, payload, data):
    with SessionLocal() as db:
        user = db.get(User, uid)
        if cloud.CLOUD and not payload.get("verified"):
            raise HTTPException(401,"Diperlukan sesi terverifikasi.")
        if payload.get("sid","").startswith("field-") or not user or not user.active or payload["exp"] <= time.time() or not valid_session(db,uid,payload.get("sid")):
            raise HTTPException(401, "Akun tidak aktif")
        if session_guard.locked(db, payload["sid"]):
            raise HTTPException(423, "Layar terkunci.")
        name = user.name
        if data.get("type") == "typing":
            target = data.get("recipient_id")
            if target is not None and type(target) is not int:
                return None
            try: check_recipient(db, user, target)
            except HTTPException: return None
        if data.get("type") == "delivered" and type(data.get("id")) is int:
            m = db.get(Message, data["id"])
            if m and m.recipient_id == uid:
                mark_delivered(db, uid, [m.id])
        touch_presence(db, uid)
        return name

def socket_leave(uid):
    with SessionLocal() as db:
        touch_presence(db, uid)

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=10)
        if len(raw)>8192: await ws.close(code=1009); return
        first = json.loads(raw)
        if first.get('cookie') is True:
            # WebSocket cookies are automatic: insist on the browser's own HTTPS origin.
            if ws.url.scheme!='wss' or ws.headers.get('origin') != 'https://'+ws.headers.get('host',''):
                await ws.close(code=4403);return
            payload=decode_token(ws.cookies.get(ent.COOKIE,''))
            if first.get('user_id')!=payload['sub']:await ws.close(code=4401);return
        else:
            if ws.headers.get('origin'):
                await ws.close(code=4403);return
            payload = decode_token(first.get("token", ""))
        uid = int(payload["sub"])
        await asyncio.to_thread(socket_packet, uid, payload, {})
        if sum(v[0]==uid for v in connections.values()) >= 12:
            await ws.close(code=4429); return
        connections[ws] = (uid, payload["exp"], payload.get("sid"))
        await ws.send_json({"type":"system","message":"Terhubung"})
        typing_targets = set()
        last_typing = {}
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=70)
            if len(raw)>8192: await ws.close(code=1009); return
            if actions.take((uid,"ws"), 300, 60): await ws.close(code=4429); return
            data = json.loads(raw)
            name = await asyncio.to_thread(socket_packet, uid, payload, data)
            if data.get("type") == "ping": await ws.send_json({"type":"pong"})
            elif data.get("type") == "typing":
                target = data.get("recipient_id")
                active = data.get("active")
                if name is None or type(active) is not bool: continue
                now = time.monotonic()
                if active and now - last_typing.get(target, -100) < 0.5: continue
                last_typing[target] = now
                if active: typing_targets.add(target)
                else: typing_targets.discard(target)
                await broadcast({"type":"typing", "sender_id":uid, "sender_name":name, "recipient_id":target, "active":active})
    except (PoolTimeout, OperationalError):
        try: await ws.close(code=1013)
        except Exception: pass
    except (WebSocketDisconnect, HTTPException, asyncio.TimeoutError, ValueError, TypeError, AttributeError):
        try: await ws.close(code=4401)
        except Exception: pass
    finally:
        if connections.pop(ws, None) is not None:
            try: await asyncio.to_thread(socket_leave, uid)
            except (PoolTimeout, OperationalError): pass
        for target in locals().get("typing_targets", set()):
            await broadcast({"type":"typing", "sender_id":uid, "recipient_id":target, "active":False})

# V2.3: additive tables; existing users, messages and uploads remain untouched.
class WorkGroup(Base):
    __tablename__ = 'work_groups'
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    owner_id = Column(Integer, nullable=False)
class GroupMember(Base):
    __tablename__ = 'group_members'
    group_id = Column(Integer, ForeignKey('work_groups.id'), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), primary_key=True)
class GroupPost(Base):
    __tablename__ = 'group_posts'
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey('work_groups.id'), nullable=False, index=True)
    sender_id = Column(Integer, nullable=False)
    body = Column(chat_crypto.ChatText(CHAT_KEYS, "group_posts"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
class CompanyFile(Base):
    __tablename__ = 'company_files'
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, nullable=False)
    filename = Column(String(250), nullable=False)
    storage_key = Column(String(80), nullable=False)
    size = Column(Integer, nullable=False)
    scope = Column(String(120), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
class CallRecord(Base):
    __tablename__ = 'call_records'
    id = Column(Integer, primary_key=True)
    caller_id = Column(Integer, nullable=False)
    callee_id = Column(Integer, nullable=False)
    kind = Column(String(10), nullable=False)
    state = Column(String(16), default='ringing')
    offer = Column(Text, nullable=True)
    answer = Column(Text, nullable=True)
    created = Column(Integer, nullable=False)
    updated = Column(Integer, nullable=False)

class GroupIn(BaseModel):
    name: str
    member_ids: list[int]
class GroupText(BaseModel):
    body: str
def group_access(db, uid, gid):
    group = db.get(WorkGroup, gid)
    if not group or not db.get(GroupMember, (gid, uid)):
        raise HTTPException(404, 'Grup tidak ditemukan')
    return group

def group_dict(db, g):
    ids = [m.user_id for m in db.query(GroupMember).filter_by(group_id=g.id).all()]
    return {'id':g.id,'name':g.name,'owner_id':g.owner_id,'member_ids':ids}

@app.get('/api/groups')
def groups_list(db: Session=Depends(db_session), user: User=Depends(current_user)):
    rows=db.query(WorkGroup).join(GroupMember).filter(GroupMember.user_id==user.id).order_by(WorkGroup.id.desc()).all()
    return [group_dict(db,g) for g in rows]

@app.post('/api/groups')
def groups_create(data: GroupIn, db: Session=Depends(db_session), user: User=Depends(current_user)):
    name=data.name.strip(); ids=set(data.member_ids)|{user.id}
    if not name or len(name)>100 or not 2<=len(ids)<=100: raise HTTPException(400,'Nama grup dan 2–100 anggota diperlukan')
    if db.query(User).filter(User.id.in_(ids),User.active==True).count()!=len(ids): raise HTTPException(400,'Anggota tidak valid')
    g=WorkGroup(name=name,owner_id=user.id); db.add(g); db.flush()
    db.add_all([GroupMember(group_id=g.id,user_id=i) for i in ids]); db.commit(); return group_dict(db,g)

@app.put('/api/groups/{gid}/members')
def group_members_update(gid:int,data:GroupIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    g=group_access(db,user.id,gid)
    if g.owner_id!=user.id: raise HTTPException(403,'Khusus pembuat grup')
    ids=set(data.member_ids)|{user.id}; name=data.name.strip()
    if not name or len(name)>100 or not 2<=len(ids)<=100 or db.query(User).filter(User.id.in_(ids),User.active==True).count()!=len(ids): raise HTTPException(400,'Nama atau anggota tidak valid')
    g.name=name
    old={m.user_id:m for m in db.query(GroupMember).filter_by(group_id=gid).all()}
    for i,m in old.items():
        if i not in ids: db.delete(m)
    for i in ids-old.keys(): db.add(GroupMember(group_id=gid,user_id=i))
    db.commit(); return group_dict(db,g)

def group_post_dict(db,m):
    u=db.get(User,m.sender_id)
    poll=db.query(social.Poll.id).filter_by(group_post_id=m.id).first()
    return {'poll_id':poll[0] if poll else None,'id':m.id,'sender_id':m.sender_id,'sender_name':u.name if u else 'Pengguna','body':m.body,'created_at':m.created_at.replace(tzinfo=timezone.utc).isoformat()}

@app.get('/api/groups/{gid}/messages')
def group_history(gid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    group_access(db,user.id,gid)
    rows=db.query(GroupPost).filter_by(group_id=gid).order_by(GroupPost.id.desc()).limit(100).all()
    return [group_post_dict(db,m) for m in reversed(rows)]

@app.post('/api/groups/{gid}/messages')
def group_send(gid:int,data:GroupText,background:BackgroundTasks,db:Session=Depends(db_session),user:User=Depends(current_user)):
    group_access(db,user.id,gid); body=data.body.strip()
    if not body or len(body)>4000: raise HTTPException(400,'Pesan kosong atau terlalu panjang')
    m=GroupPost(group_id=gid,sender_id=user.id,body=body); db.add(m); db.commit(); background.add_task(push_group,m.id); return group_post_dict(db,m)

COMPANY_DIR=UPLOAD_DIR/'company'
def file_access(f,user):
    return f and (user.role=='admin' or f.owner_id==user.id or f.scope=='all' or f.scope=='dept:'+str(user.department))
def company_dict(db,f):
    u=db.get(User,f.owner_id)
    return {'id':f.id,'filename':f.filename,'size':f.size,'scope':f.scope,'owner_id':f.owner_id,'owner_name':u.name if u else 'Pengguna','created_at':f.created_at.replace(tzinfo=timezone.utc).isoformat()}
@app.get('/api/company/files')
def company_list(db:Session=Depends(db_session),user:User=Depends(current_user)):
    q=db.query(CompanyFile)
    if user.role!='admin': q=q.filter(or_(CompanyFile.owner_id==user.id,CompanyFile.scope=='all',CompanyFile.scope=='dept:'+str(user.department)))
    return [company_dict(db,f) for f in q.order_by(CompanyFile.id.desc()).limit(500).all()]
@app.post('/api/company/files')
async def company_upload(file:UploadFile=File(...), scope:str=Form('department'),creds=Depends(upload_lane, scope="function")):
    def authorize(db, user):
        if user.role not in ('admin','department_admin'):
            raise HTTPException(403,'Upload khusus admin')
        if scope not in ('department','all') or (scope=='all' and user.role!='admin'):
            raise HTTPException(403,'Lingkup tidak diizinkan')
        return user.id, 'all' if scope=='all' else 'dept:'+str(user.department)
    uid, audience = await upload_db(creds, authorize)
    enforce_limit(actions, (uid,'upload'), 20, 60)
    name=Path((file.filename or 'file').replace('\\','/')).name[:250]; ext=Path(name).suffix.lower()
    if ext not in FILE_TYPES: raise HTTPException(400,'Jenis file tidak didukung')
    content=await file.read(MAX_FILE+1)
    if not content or len(content)>MAX_FILE: raise HTTPException(400,'File kosong atau melebihi 10 MB')
    await run_in_threadpool(ent.scan_upload,content,ext)
    key=storage.new_key(uuid.uuid4().hex+ext); await run_in_threadpool(storage.put,COMPANY_DIR,key,content)
    def persist(db, user):
        if authorize(db, user) != (uid, audience):
            raise HTTPException(403,'Hak akses berubah.')
        f=CompanyFile(owner_id=uid,filename=name,storage_key=key,size=len(content),scope=audience)
        db.add(f)
        db.commit()
        return company_dict(db,f)
    return await upload_db(creds, persist, [(COMPANY_DIR,key)])

@app.get('/api/company/files/{fid}')
def company_download(fid:int,request:Request,db:Session=Depends(db_session),user:User=Depends(current_user)):
    f=db.get(CompanyFile,fid)
    if not file_access(f,user): raise HTTPException(404,'File tidak ditemukan')
    return storage.response(COMPANY_DIR,f.storage_key,request,filename=f.filename,media_type='application/octet-stream',content_disposition_type='attachment',headers={'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store'})
@app.delete('/api/company/files/{fid}')
def company_delete(fid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    f=db.get(CompanyFile,fid)
    if not f or not (user.role=='admin' or f.owner_id==user.id): raise HTTPException(404,'File tidak ditemukan')
    key=f.storage_key; db.delete(f); db.commit(); storage.delete(COMPANY_DIR,key); return {'ok':True}

# V2.4: authorization helpers and additive workspace APIs.
def can_view(m,uid):
    return (m.recipient_id is None and m.room=='umum') or (m.recipient_id is not None and uid in (m.sender_id,m.recipient_id))
def same_conversation(m,uid,peer):
    return (m.recipient_id is None and m.room=='umum') if peer is None else (m.recipient_id is not None and {m.sender_id,m.recipient_id}=={uid,peer})
def is_deleted(db,mid):
    extra=db.get(MessageExtra,mid)
    return bool(extra and extra.deleted)
def visible_message(db,uid,mid,allow_deleted=False):
    m=db.get(Message,mid)
    if not m or not can_view(m,uid) or (not allow_deleted and is_deleted(db,mid)): raise HTTPException(404,'Pesan tidak tersedia')
    return m
def extra_for(db,mid):
    e=db.get(MessageExtra,mid)
    if not e: e=MessageExtra(message_id=mid);db.add(e)
    return e
def touch_presence(db,uid):
    now=int(time.time())
    if engine.dialect.name in ('sqlite','postgresql'):
        if engine.dialect.name=='sqlite':from sqlalchemy.dialects.sqlite import insert
        else:from sqlalchemy.dialects.postgresql import insert
        st=insert(Presence).values(user_id=uid,last_seen=now)
        db.execute(st.on_conflict_do_update(index_elements=[Presence.user_id],set_={'last_seen':now}));db.commit()
    else:
        r=db.get(Presence,uid)
        if r:r.last_seen=now
        else:db.add(Presence(user_id=uid,last_seen=now))
        db.commit()
def mark_delivered(db,uid,ids):
    if not ids:return
    if engine.dialect.name in ('sqlite','postgresql'):
        if engine.dialect.name=='sqlite':from sqlalchemy.dialects.sqlite import insert
        else:from sqlalchemy.dialects.postgresql import insert
        st=insert(DeliveryReceipt).values([{'message_id':mid,'user_id':uid} for mid in ids])
        db.execute(st.on_conflict_do_nothing(index_elements=[DeliveryReceipt.message_id,DeliveryReceipt.user_id]))
    else:
        for mid in ids:
            if not db.get(DeliveryReceipt,(mid,uid)):db.add(DeliveryReceipt(message_id=mid,user_id=uid))
    db.commit()
async def changed_message(db,m):
    d=serialize_message(db,m);d['type']='message_update';db.close();await broadcast(d);return d

class EditText(BaseModel):
    body: str
class ForwardIn(BaseModel):
    recipient_id: Optional[int]=None
class ReactionIn(BaseModel):
    emoji: str
class PinIn(BaseModel):
    recipient_id: Optional[int]=None
    message_id: Optional[int]=None

@app.patch('/api/messages/{mid}/edit')
async def edit_message(mid:int,data:EditText,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=visible_message(db,user.id,mid)
    if m.sender_id!=user.id: raise HTTPException(403,'Hanya pengirim yang dapat mengedit')
    if db.query(social.Poll.id).filter_by(message_id=mid).first():raise HTTPException(400,'Pertanyaan polling tidak dapat diedit setelah dikirim')
    body=data.body.strip()
    if not body or len(body)>4000: raise HTTPException(400,'Isi pesan wajib 1-4000 karakter')
    m.body=body;extra_for(db,mid).edited=True;db.commit();return await changed_message(db,m)

@app.delete('/api/messages/{mid}')
async def delete_message(mid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=visible_message(db,user.id,mid,True)
    if m.sender_id!=user.id: raise HTTPException(403,'Hanya pengirim yang dapat menghapus')
    extra_for(db,mid).deleted=True;m.body=''
    db.query(Reaction).filter_by(message_id=mid).delete();db.query(Pin).filter_by(message_id=mid).delete();db.commit();return await changed_message(db,m)

@app.post('/api/messages/{mid}/forward')
async def forward_message(mid:int,data:ForwardIn,background:BackgroundTasks,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=visible_message(db,user.id,mid)
    if db.query(social.Poll.id).filter_by(message_id=mid).first():raise HTTPException(400,'Polling tidak dapat diteruskan ke luar percakapan')
    a=db.query(Attachment).filter_by(message_id=mid).first()
    attachment={k:getattr(a,k) for k in ('storage_key','filename','media_type','size')} if a else None
    event=await run_in_threadpool(save_message,db,user,m.body,data.recipient_id,attachment,forwarded=True);await broadcast(event);background.add_task(push_message,event["id"]);return event

@app.put('/api/messages/{mid}/reaction')
async def react_message(mid:int,data:ReactionIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=visible_message(db,user.id,mid)
    if data.emoji not in ('','👍','❤️','😂','😮','😢','🙏','🔥'): raise HTTPException(400,'Reaksi tidak valid')
    r=db.get(Reaction,(mid,user.id))
    if not data.emoji or (r and r.emoji==data.emoji):
        if r:db.delete(r)
    elif r:r.emoji=data.emoji
    else:db.add(Reaction(message_id=mid,user_id=user.id,emoji=data.emoji))
    db.commit();return await changed_message(db,m)

@app.get('/api/chat/pin')
def get_pin(recipient_id:Optional[int]=None,db:Session=Depends(db_session),user:User=Depends(current_user)):
    pin=db.get(Pin,(user.id,recipient_id or 0));m=db.get(Message,pin.message_id) if pin else None
    return {'message':serialize_message(db,m) if m and not is_deleted(db,m.id) and same_conversation(m,user.id,recipient_id) else None}
@app.put('/api/chat/pin')
def set_pin(data:PinIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    key=data.recipient_id or 0;pin=db.get(Pin,(user.id,key))
    if data.message_id is None:
        if pin:db.delete(pin);db.commit()
        return {'message':None}
    m=visible_message(db,user.id,data.message_id)
    if not same_conversation(m,user.id,data.recipient_id):raise HTTPException(404,'Pesan bukan dari percakapan ini')
    if pin:pin.message_id=m.id
    else:db.add(Pin(user_id=user.id,conversation=key,message_id=m.id))
    db.commit();return {'message':serialize_message(db,m)}

class ProfileIn(BaseModel):
    status: str=''
    avatar: Optional[str]=None
    cover: Optional[str]=None

def validate_image(data,limit,edge):
    if not data:return ''
    if len(data)>limit or not data.startswith('data:image/png;base64,'):raise HTTPException(400,'Gambar harus berupa PNG yang telah diperkecil')
    try:
        raw=base64.b64decode(data.split(',',1)[1],validate=True)
        if raw[:8]!=b'\x89PNG\r\n\x1a\n' or raw[12:16]!=b'IHDR':raise ValueError()
        w,h=struct.unpack('>II',raw[16:24])
        if not (0<w<=edge and 0<h<=edge):raise ValueError()
    except Exception:raise HTTPException(400,'Gambar tidak valid atau terlalu besar')
    ent.scan_upload(raw,'.png')
    return data
@app.get('/api/profile')
def profile_get(db:Session=Depends(db_session),user:User=Depends(current_user)):
    p=db.get(ProfileExtra,user.id)
    return {**user_dict(user),'cover':profile_url(user.id,'cover',p.cover) if p else ''}
PROFILE_DIR=UPLOAD_DIR/'profiles'
def profile_url(uid,field,value):
    if value and value.startswith('object:'):return f'/api/users/{uid}/media/{field}?v={value[7:]}'
    return value or ''

@app.get('/api/users/{uid}/media/{field}')
def profile_media(uid:int,field:str,request:Request,db:Session=Depends(db_session),user:User=Depends(current_user)):
    target=db.get(User,uid);p=db.get(ProfileExtra,uid)
    if not target or not target.active or not p or field not in ('avatar','cover'):raise HTTPException(404,'Foto tidak tersedia')
    value=getattr(p,field) or ''
    if not value.startswith('object:'):raise HTTPException(404,'Foto tidak tersedia')
    return storage.response(PROFILE_DIR,value[7:],request,media_type='image/png')

@app.put('/api/profile')
def profile_update(data:ProfileIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    if len(data.status)>140:raise HTTPException(400,'Status maksimal 140 karakter')
    enforce_limit(actions,(user.id,'profile_update'),20,60)
    p=db.get(ProfileExtra,user.id)
    if not p:p=ProfileExtra(user_id=user.id);db.add(p)
    old=[];new=[]
    try:
        for field,limit,edge in [('avatar',180000,192),('cover',850000,960)]:
            val=getattr(data,field);prior=getattr(p,field) or ''
            if val is None or val==profile_url(user.id,field,prior):continue
            val=validate_image(val,limit,edge)
            if storage.object_mode() and val:
                key=storage.new_key(uuid.uuid4().hex+'.png');storage.put(PROFILE_DIR,key,base64.b64decode(val.split(',',1)[1]));new.append(key);val='object:'+key
            if prior.startswith('object:'):old.append(prior[7:])
            setattr(p,field,val)
        p.status=data.status.strip();db.commit()
    except Exception:
        db.rollback()
        for key in new:storage.delete(PROFILE_DIR,key)
        raise
    for key in old:storage.delete(PROFILE_DIR,key)
    return {**user_dict(user),'cover':profile_url(user.id,'cover',p.cover)}

@app.post('/api/auth/logout')
def end_session(response:Response,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(session_user)):
    sid=decode_token(creds.credentials).get('sid');r=db.get(LoginSession,sid) if sid else None
    if r:r.revoked=True
    db.query(PushDevice).filter_by(session_id=sid,user_id=user.id).delete()
    audit(db,user.id,'logout',user.id);db.commit();response.delete_cookie(ent.COOKIE,path='/',secure=True,httponly=True,samesite='strict');return {'ok':True}

class AdminProof(BaseModel):
    admin_password: SecretStr


def confirm_account_action(request, creds, db, admin, proof):
    # Non-browser clients retain the original writer policy. Browser sessions
    # must supply a fresh password, including when signed in using email OTP.
    if not cloud.CLOUD and not request.cookies.get(ent.COOKIE):
        account_writer(admin, creds)
    else:
        staff_accounts.confirm(db, admin, proof)


class AdminUpdate(BaseModel):
    admin_password: SecretStr | None = None
    name: str
    department: str
    role: str
    active: bool
class ResetIn(BaseModel):
    admin_password: SecretStr | None = None
    password: str
@app.get('/api/admin/accounts')
def admin_accounts(db:Session=Depends(db_session),admin:User=Depends(account_admin)):
    pending = {r.uid: r.email for r in db.query(staff_accounts.Change).filter(
        staff_accounts.Change.issued > int(time.time())-300, staff_accounts.Change.attempts < 5)}
    accounts = db.query(User).filter(~User.id.in_(db.query(staff_accounts.Removed.uid)))
    return [dict(user_dict(u), pending_email=pending.get(u.id)) for u in accounts.order_by(User.name)]
@app.put('/api/admin/accounts/{uid}')
def admin_update(request:Request,uid:int,data:AdminUpdate,db:Session=Depends(db_session),admin:User=Depends(account_admin),creds=Depends(session_credentials)):
    u = staff_accounts.target(db, uid)
    if not data.name.strip() or len(data.name)>120 or not data.department.strip() or len(data.department)>100 or data.role not in ('admin','staff','department_admin'):raise HTTPException(400,'Data akun tidak valid')
    if uid==admin.id and (not data.active or data.role!='admin'):raise HTTPException(400,'Tidak dapat mencabut akses admin sendiri')
    if u.role != "staff" or data.role != "staff" or u.active != data.active:
        confirm_account_action(request, creds, db, admin, data.admin_password)
    changed_access = u.role != data.role or u.department != data.department or u.active != data.active
    u.name=data.name.strip();u.department=data.department.strip();u.role=data.role;u.active=data.active
    if changed_access:
        passkeys.revoke_all(db, uid)
        clear_pending_access(db, uid)
    if changed_access:db.query(LoginSession).filter_by(user_id=uid).update({'revoked':True})
    audit(db,admin.id,'user_update',uid)
    if changed_access:
        audit(db,admin.id,'access_changed',uid)
    db.commit()
    if changed_access:
        from .radius import clear_user
        clear_user(uid)
    return user_dict(u)
@app.post('/api/admin/accounts/{uid}/reset-password')
def admin_reset(request:Request,uid:int,data:ResetIn,db:Session=Depends(db_session),admin:User=Depends(account_admin),creds=Depends(session_credentials)):
    confirm_account_action(request, creds, db, admin, data.admin_password)
    u = staff_accounts.target(db, uid)
    if uid==admin.id:raise HTTPException(400,'Gunakan ubah password untuk akun sendiri')
    enforce_limit(actions, (admin.id, 'reset_password'), 10, 300)
    require_strong_password(data.password)
    passkeys.revoke_all(db, uid)
    if verify_password(data.password, u.password_hash):
        raise HTTPException(400, "Password sementara harus berbeda.")
    clear_pending_access(db, uid)
    mark_temporary(db, uid)
    u.password_hash=hash_password(data.password);db.query(LoginSession).filter_by(user_id=uid).update({'revoked':True});audit(db,admin.id,'password_reset',uid);db.commit()
    from .radius import clear_user
    clear_user(uid)
    return {'ok':True}
@app.get('/api/admin/sessions')
def admin_sessions(db:Session=Depends(db_session),admin:User=Depends(account_admin)):
    rows=db.query(LoginSession).filter(LoginSession.expires>int(time.time()),LoginSession.revoked==False).order_by(LoginSession.created.desc()).limit(200).all()
    return [{'id':r.id,'user_id':r.user_id,'name':(db.get(User,r.user_id).name if db.get(User,r.user_id) else 'Pengguna'),'device':r.device,'created':r.created,'expires':r.expires} for r in rows]
@app.delete('/api/admin/sessions/{sid}')
def admin_revoke(request:Request,sid:str,data:AdminProof | None=None,db:Session=Depends(db_session),admin:User=Depends(account_admin),creds=Depends(session_credentials)):
    confirm_account_action(request, creds, db, admin, data.admin_password if data else None)
    row=db.get(LoginSession,sid)
    if not row:raise HTTPException(404,'Sesi tidak ditemukan')
    if row.user_id==admin.id:raise HTTPException(400,'Keluar melalui menu profil untuk sesi sendiri')
    db.query(PushDevice).filter_by(session_id=sid,user_id=row.user_id).delete()
    db.query(field_access.Pairing).filter_by(sid=sid,uid=row.user_id).delete()
    row.revoked=True;audit(db,admin.id,'session_revoke',row.user_id);db.commit();return {'ok':True}
@app.get('/api/admin/audit')
def admin_audit(db:Session=Depends(db_session),admin:User=Depends(account_admin)):
    return [{'id':r.id,'actor_id':r.actor_id,'action':r.action,'target':r.target,'created':r.created} for r in db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(200).all()]
@app.get('/api/admin/backup')
def old_backup(admin:User=Depends(account_admin)):
    raise HTTPException(410,'Gunakan backup terenkripsi V2.9.')

class BackupIn(BaseModel):
    password:str
    passphrase:str
    otp:str=''

@app.post('/api/admin/backup')
def admin_backup(data:BackupIn,db:Session=Depends(db_session),admin:User=Depends(account_admin)):
    if engine.dialect.name!='sqlite':raise HTTPException(400,'Backup PostgreSQL dikelola melalui penyedia database; unduh snapshot SQLite hanya pada mode lokal.')
    reauthenticate(db,admin,data.password,data.otp,'backup')
    require_strong_password(data.passphrase)
    if hmac.compare_digest(data.password,data.passphrase):raise HTTPException(400,'Gunakan passphrase backup berbeda dari password akun.')
    if engine.dialect.name!='sqlite' or not engine.url.database or engine.url.database==':memory:':raise HTTPException(400,'Backup ini hanya untuk SQLite lokal')
    db.commit()
    fd,name=tempfile.mkstemp(suffix='.db');os.close(fd)
    try:
        from contextlib import closing
        with closing(sqlite3.connect(engine.url.database)) as src, closing(sqlite3.connect(name)) as dst:src.backup(dst)
        if Path(name).stat().st_size>ent.BACKUP_MAX:raise HTTPException(413,'Backup melebihi batas 128 MB. Hubungi IT.')
        encrypted=ent.encrypt_backup(Path(name).read_bytes(),data.passphrase)
    finally:Path(name).unlink(missing_ok=True)
    audit(db,admin.id,'encrypted_backup');db.commit()
    return Response(encrypted,media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename=ppa-connect-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.ppabackup','Cache-Control':'no-store'})

# V2.5 Web Push: only generic notifications; no sender, text or attachments on lock screen.
class PushSubscriptionIn(BaseModel):
    endpoint: str
    keys: dict[str, str]
class PushEndpointIn(BaseModel):
    endpoint: str


def push_id(endpoint):
    return hashlib.sha256(endpoint.encode()).hexdigest()


def push_payload(kind):
    texts = {'chat': 'Anda memiliki pesan baru.', 'group': 'Ada pesan baru di grup Anda.',
             'call': 'Ada panggilan masuk. Buka PPA CONNECT untuk menjawab.',
             'task': 'Ada tugas baru untuk Anda.', 'test': 'Notifikasi perangkat berhasil diterima.'}
    return {'kind':kind, 'title':'PPA CONNECT', 'body':texts[kind]}


def send_device(device_id, kind, expected_user=None, expected_session=None):
    try:
        with SessionLocal() as db:
            r=db.get(PushDevice,device_id)
            if not r or (expected_user is not None and r.user_id!=expected_user) or (expected_session is not None and r.session_id!=expected_session): return 'missing'
            u=db.get(User,r.user_id)
            if not u or not u.active or not valid_session(db,r.user_id,r.session_id):
                db.delete(r);db.commit();return 'expired'
            sub={'endpoint':r.endpoint,'keys':{'p256dh':r.p256dh,'auth':r.auth_key}}
            owner,sid=r.user_id,r.session_id
        result=push_transport.send_webpush(sub,push_payload(kind),ttl=60 if kind=='call' else 300)
        if result=='expired':
            with SessionLocal() as db:
                r=db.get(PushDevice,device_id)
                if r and r.user_id==owner and r.session_id==sid:db.delete(r);db.commit()
        return result
    except Exception:
        logging.getLogger(__name__).warning('PPA push delivery failed (details withheld).')
        return 'failed'


def notify_devices(ids, kind, exclude=None):
    if not ids:return
    with SessionLocal() as db:
        q=db.query(PushDevice.id,PushDevice.user_id,PushDevice.session_id).filter(PushDevice.user_id.in_(ids))
        if exclude is not None:q=q.filter(PushDevice.user_id!=exclude)
        targets=q.all()
    for did,uid,sid in targets:send_device(did,kind,uid,sid)


def push_message(mid):
    with SessionLocal() as db:
        m=db.get(Message,mid)
        if not m or is_deleted(db,mid):return
        sender=m.sender_id
        if m.recipient_id is not None: ids=[m.recipient_id]
        elif m.room=='umum':ids=[x[0] for x in db.query(PushDevice.user_id).distinct().all()]
        else:return
    notify_devices(ids,'chat',sender)


def push_group(mid):
    with SessionLocal() as db:
        m=db.get(GroupPost,mid)
        if not m:return
        sender=m.sender_id
        ids=[x[0] for x in db.query(GroupMember.user_id).filter_by(group_id=m.group_id).all()]
    notify_devices(ids,'group',sender)


def push_call(cid):
    with SessionLocal() as db:
        c=db.get(CallRecord,cid)
        if not c or c.state!='ringing' or c.created < time.time()-60:return
        ids=[c.callee_id]
    notify_devices(ids,'call')


@app.get('/api/push/config')
def push_config(user:User=Depends(current_user)):
    if not push_transport.transport_available():return {'available':False,'reason':('Web Push belum tersedia di server cloud. Hubungi administrator.' if cloud.CLOUD else 'Web Push belum tersedia. Jalankan INSTALL-V3.0.cmd, restart backend dan tekan Periksa ulang.')}
    try:return {'available':True,'public_key':push_transport.public_key()}
    except Exception:return {'available':False,'reason':'Server tidak dapat menyiapkan kunci push. Periksa izin folder backend dan log terminal; jangan hapus kunci lama sembarangan.'}

@app.post('/api/push/status')
def push_status(data:PushEndpointIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    if not push_transport.allowed_endpoint(data.endpoint):return {'registered':False}
    r=db.get(PushDevice,push_id(data.endpoint));sid=decode_token(creds.credentials).get('sid')
    return {'registered':bool(r and r.user_id==user.id and r.session_id==sid)}

@app.post('/api/push/subscribe')
def push_subscribe(data:PushSubscriptionIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    if not push_transport.transport_available():raise HTTPException(503,'Library Web Push belum terpasang')
    if not push_transport.allowed_endpoint(data.endpoint) or not push_transport.valid_keys(data.keys):raise HTTPException(400,'Subscription browser tidak valid atau layanan push belum didukung')
    sid=decode_token(creds.credentials).get('sid');did=push_id(data.endpoint)
    r=db.get(PushDevice,did)
    if r is None or r.user_id!=user.id:
        # Remove only expired/revoked devices for this account before applying limit.
        for old in db.query(PushDevice).filter_by(user_id=user.id).all():
            if not valid_session(db,user.id,old.session_id):db.delete(old)
        db.flush()
        if db.query(PushDevice).filter_by(user_id=user.id).count()>=12:raise HTTPException(400,'Maksimal 12 perangkat notifikasi aktif per akun')
    if r is None:r=PushDevice(id=did);db.add(r)
    r.user_id=user.id;r.session_id=sid;r.endpoint=data.endpoint;r.p256dh=data.keys['p256dh'];r.auth_key=data.keys['auth'];r.updated=int(time.time());db.commit()
    return {'registered':True}

@app.post('/api/push/unsubscribe')
def push_unsubscribe(data:PushEndpointIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    if push_transport.allowed_endpoint(data.endpoint):
        sid=decode_token(creds.credentials).get('sid')
        db.query(PushDevice).filter_by(id=push_id(data.endpoint),user_id=user.id,session_id=sid).delete();db.commit()
    return {'ok':True}

@app.post('/api/push/test')
def push_test(data:PushEndpointIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    enforce_limit(actions, (user.id,'push_test'), 5, 60)
    sid=decode_token(creds.credentials).get('sid')
    if not push_transport.allowed_endpoint(data.endpoint):raise HTTPException(400,'Perangkat tidak valid')
    r=db.get(PushDevice,push_id(data.endpoint))
    if not r or r.user_id!=user.id or r.session_id!=sid:raise HTTPException(404,'Aktifkan notifikasi di perangkat ini dahulu')
    uid=user.id;did=r.id;db.close()
    result=send_device(did,'test',uid,sid)
    if result!='accepted':raise HTTPException(503,'Push belum diterima layanan browser. Periksa internet, izin, dan aktifkan ulang notifikasi.')
    return {'ok':True,'status':'accepted'}

@app.get('/api/security/status')
def security_status(db:Session=Depends(db_session),user:User=Depends(current_user),creds=Depends(session_credentials)):
    return {"admin_mfa_locked": cloud.CLOUD and user.role in ("admin","department_admin") and not passkeys.keys(db,user.id),"account_step_up": cloud.CLOUD and user.role=="admin" and not decode_token(creds.credentials).get("verified"),"version":"3.0.11", "cloud_mode":cloud.CLOUD,"database_backend":engine.dialect.name,"storage_backend":storage.backend_name(), "mfa_enabled":bool((m:=db.get(AccountMFA,user.id)) and m.secret), "scanner":ent.scanner_state(), "password_min":14, "hash_algorithm":"Argon2id", "hash_rounds":3, "memory_kib":65536, "login_attempts":5,
            "login_window_seconds":300, "push_library":push_transport.transport_available(),
            "legacy_password_hash":not user.password_hash.startswith(ARGON_PREFIX)}

# V2.9: optional per-account TOTP, replay protection, recovery, session management.
def consume_factor(db,mfa,code,allow_recovery=True):
    step=ent.matching_step(ent.unseal(SECRET_KEY,mfa.user_id,mfa.secret),code)
    if step is not None:
        count=db.query(AccountMFA).filter_by(user_id=mfa.user_id,secret=mfa.secret).filter(AccountMFA.last_step<step).update({'last_step':step},synchronize_session=False)
        return count==1
    if not allow_recovery:return False
    digest=ent.recovery_digest(SECRET_KEY,mfa.user_id,code)
    old=mfa.recovery;rows=json.loads(old)
    if not any(hmac.compare_digest(digest,v) for v in rows):return False
    count=db.query(AccountMFA).filter_by(user_id=mfa.user_id,recovery=old,secret=mfa.secret).update({'recovery':json.dumps([v for v in rows if v!=digest])},synchronize_session=False)
    return count==1

def reauthenticate(db,user,password,otp,action):
    enforce_limit(actions,(user.id,'sensitive'),5,300)
    valid = verify_password(password, user.password_hash)
    row = db.get(AccountMFA, user.id)
    if not valid or (row and row.secret and not consume_factor(db, row, otp)):
        audit(db, user.id, "reauth_failed", action)
        db.commit()
        raise HTTPException(400, "Password atau kode verifikasi tidak valid.")
    # Successful proofs must not lock a legitimate user out of later checks.
    actions.clear((user.id, 'sensitive'))
    # Persist one-time factor consumption even if subsequent operation fails.
    db.commit()

class MfaIn(BaseModel):
    password:str
    otp:str=''

@app.post('/api/security/mfa/setup')
def mfa_setup(data:MfaIn,creds=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(enrollment_user)):
    passkeys.check_enrollment(db, user, creds.credentials)
    enforce_limit(actions,(user.id,'mfa_setup'),5,300)
    if not verify_password(data.password,user.password_hash):raise HTTPException(400,'Password saat ini salah.')
    row=db.get(AccountMFA,user.id)
    if row and row.secret:raise HTTPException(409,'2FA sudah aktif.')
    if not row:row=AccountMFA(user_id=user.id);db.add(row)
    secret=ent.new_secret();row.pending=ent.seal(SECRET_KEY,user.id,secret);row.pending_until=int(time.time())+600
    db.commit();return {'secret':secret,'expires_in':600,'issuer':'PPA CONNECT','account':user.email}

@app.post('/api/security/mfa/confirm')
def mfa_confirm(data:MfaIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(enrollment_user)):
    passkeys.check_enrollment(db, user, creds.credentials)
    enforce_limit(actions,(user.id,'mfa_confirm'),5,300)
    if not verify_password(data.password,user.password_hash):raise HTTPException(400,'Password saat ini salah.')
    row=db.get(AccountMFA,user.id)
    if not row or row.secret or not row.pending or row.pending_until<int(time.time()):raise HTTPException(400,'Mulai pengaturan 2FA kembali.')
    step=ent.matching_step(ent.unseal(SECRET_KEY,user.id,row.pending),data.otp)
    if step is None:raise HTTPException(400,'Kode Authenticator tidak valid.')
    codes,hashed=ent.new_recovery(SECRET_KEY,user.id)
    count=db.query(AccountMFA).filter_by(user_id=user.id,secret='',pending=row.pending).update({'secret':row.pending,'pending':'','pending_until':0,'last_step':step,'recovery':hashed},synchronize_session=False)
    if count!=1:raise HTTPException(409,'Pengaturan berubah. Periksa ulang.')
    sid=decode_token(creds.credentials).get('sid');db.query(LoginSession).filter(LoginSession.user_id==user.id,LoginSession.id!=sid).update({'revoked':True})
    if sid.startswith('setup-'):
        db.get(LoginSession,sid).revoked=True
    clear_pending_access(db,user.id,sid)
    audit(db,user.id,'mfa_enable',user.id);db.commit();return {'enabled':True,'recovery_codes':codes}

@app.post('/api/security/mfa/disable')
def mfa_disable(data:MfaIn,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    row=db.get(AccountMFA,user.id)
    if cloud.CLOUD:
        if not passkeys.keys(db, user.id) or not decode_token(creds.credentials).get("verified"):
            raise HTTPException(403, "Daftarkan passkey dan login ulang sebelum mengganti 2FA.")
    if not row or not row.secret:raise HTTPException(400,'2FA belum aktif.')
    reauthenticate(db,user,data.password,data.otp,'mfa_disable')
    row=db.get(AccountMFA,user.id);row.secret='';row.pending='';row.pending_until=0;row.last_step=-1;row.recovery='[]'
    sid=decode_token(creds.credentials).get('sid');db.query(LoginSession).filter(LoginSession.user_id==user.id,LoginSession.id!=sid).update({'revoked':True})
    clear_pending_access(db,user.id,sid)
    audit(db,user.id,'mfa_disable',user.id);db.commit();return {'enabled':False}

@app.get('/api/security/sessions')
def own_sessions(creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    sid=decode_token(creds.credentials).get('sid')
    rows=db.query(LoginSession).filter(LoginSession.user_id==user.id,LoginSession.revoked==False,LoginSession.expires>time.time()).order_by(LoginSession.created.desc()).limit(50).all()
    return [{'id':r.id,'device':r.device,'created':r.created,'expires':r.expires,'current':r.id==sid} for r in rows]

@app.delete('/api/security/sessions/{sid}')
def own_revoke(sid:str,creds:HTTPAuthorizationCredentials=Depends(session_credentials),db:Session=Depends(db_session),user:User=Depends(current_user)):
    row=db.get(LoginSession,sid)
    if not row or row.user_id!=user.id:raise HTTPException(404,'Sesi tidak ditemukan.')
    if sid==decode_token(creds.credentials).get('sid'):raise HTTPException(400,'Gunakan tombol Keluar untuk sesi ini.')
    row.revoked=True;db.query(PushDevice).filter_by(session_id=sid,user_id=user.id).delete();audit(db,user.id,'own_session_revoke',user.id);db.commit();return {'ok':True}

@app.get('/api/users/{uid}/profile')
def employee_profile(uid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    target=db.get(User,uid)
    if not target or not target.active:raise HTTPException(404,'Profil tidak ditemukan.')
    p=db.get(ProfileExtra,uid)
    # Only fields already published in the internal directory, plus the cover.
    return {**user_dict(target),'cover':profile_url(target.id,'cover',p.cover) if p else ''}

# Register additive V2.7 workspace routes after core models and helpers.
from . import social
from . import calls

# Register additive V2.8 productivity routes.
from . import productivity
from . import radar
from . import radius
from . import sealed, field_access, email_otp
from . import passkeys
from . import session_guard
from . import employee_verification, employee_invites, staff_accounts

# Same-origin production SPA (no dev server, no source files, API/WS registered first).
if cloud.CLOUD:
    from fastapi.staticfiles import StaticFiles
    dist=Path(os.getenv('PPA_FRONTEND_DIST',str(Path(__file__).resolve().parents[2]/'frontend'/'dist')))
    if not (dist/'index.html').is_file():raise RuntimeError('Frontend build missing; run npm ci and npm run build')
    app.mount('/',StaticFiles(directory=dist,html=True),name='frontend')
