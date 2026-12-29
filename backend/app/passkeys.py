"""Retired credential records kept only for cleanup on account changes."""
from fastapi import HTTPException
from sqlalchemy import BigInteger, Column, ForeignKey, Integer, LargeBinary, String
from . import main as core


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
        raise HTTPException(403, "Alamat situs tidak diizinkan.")
    return value


def binding(request, user):
    token = request.cookies.get(core.ent.COOKIE)
    if not token or request.headers.get("authorization"):
        raise HTTPException(403, "Gunakan sesi browser.")
    return ("browser", origin(request), user.id, core.decode_token(token)["sid"])
