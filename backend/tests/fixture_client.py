"""Provision a disposable authenticator for privileged fixtures in legacy feature tests."""
import time
from fastapi.testclient import TestClient as BaseClient


class TestClient(BaseClient):
    __test__ = False

    def post(self, url, **kwargs):
        from app import main as m
        data = kwargs.get("json") or {}
        if url == "/api/auth/login" and "otp" not in data:
            assert m.engine.dialect.name == "sqlite"
            with m.SessionLocal() as db:
                user = db.query(m.User).filter_by(email=data["email"]).first()
                if user and user.role in m.ADMIN_ROLES:
                    secret = m.ent.new_secret()
                    codes, hashed = m.ent.new_recovery(m.SECRET_KEY, user.id)
                    db.merge(m.AccountMFA(user_id=user.id, secret=m.ent.seal(m.SECRET_KEY, user.id, secret),
                                          recovery=hashed, last_step=-1))
                    db.commit()
                    self.backup_code = codes[0]
                    kwargs["json"] = dict(data, otp=m.ent.totp(secret, int(time.time()) // 30))
        return super().post(url, **kwargs)
