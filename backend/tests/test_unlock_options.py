import secrets
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main as core, session_guard as guard
from app.security import WindowLimit


class UnlockOptions(unittest.TestCase):
    def setUp(self):
        self.host = "https://testserver"
        self.a = self.enterContext(TestClient(app, base_url=self.host, headers={
            "Origin": self.host, "X-PPA-Client": "web"}))
        self.enterContext(patch.object(core, "actions", WindowLimit()))
        self.enterContext(patch.object(core.email_otp, "ready", return_value=True))
        self.mail = self.enterContext(patch.object(core.email_otp, "deliver"))
        self.password = secrets.token_urlsafe(22)
        self.email = secrets.token_hex(8) + "@example.invalid"
        self.ids = [secrets.token_hex(24), "email-" + secrets.token_hex(24)]
        self.cookies = []
        with core.SessionLocal() as db:
            user = core.User(name="Unlock test", email=self.email,
                             password_hash=core.hash_password(self.password))
            db.add(user)
            db.flush()
            self.uid = user.id
            now = int(time.time())
            for sid in self.ids:
                db.add(core.LoginSession(id=sid, user_id=user.id, device="test",
                                         created=now, expires=now+600))
                db.add(guard.ScreenLock(sid=sid, due=now-1, expires=now+600))
                self.cookies.append(core.make_token(user, sid, True))
            db.commit()
        self.use(0)

    def use(self, i):
        self.a.cookies.clear()
        self.a.cookies.set(core.ent.COOKIE, self.cookies[i])

    def call(self, method, **payload):
        return self.a.post("/api/security/unlock/"+method, json=payload)

    def send(self):
        r = self.call("email/send")
        self.assertEqual(r.status_code, 200, r.text)
        args, kw = self.mail.call_args
        self.assertEqual(args[0], self.email)
        self.assertTrue(kw["screen_unlock"])
        self.assertRegex(args[1], "^[0-9]{6}$")
        self.assertNotIn(args[1], r.text)
        return args[1]

    def test_password_resumes_only_current_session(self):
        self.assertEqual(self.call("password", password="wrong").status_code, 400)
        self.assertTrue(self.a.get("/api/auth/me").json()["locked"])
        r = self.call("password", password=self.password)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("set-cookie", r.headers)
        self.assertEqual(self.a.get("/api/auth/me").json()["email"], self.email)
        self.use(1)
        self.assertTrue(self.a.get("/api/auth/me").json()["locked"])
        with core.SessionLocal() as db:
            db.add(core.AccountMFA(user_id=self.uid, secret=core.ent.seal(
                core.SECRET_KEY, self.uid, core.ent.new_secret())))
            db.commit()
        self.assertEqual(self.call("password", password=self.password).status_code, 200)
        self.assertEqual(self.a.post("/api/auth/login", json=dict(
            email=self.email, password=self.password, browser=True)).status_code, 428)

    def test_email_bound_to_device_and_single_use(self):
        code = self.send()
        self.assertEqual(self.call("email/send").status_code, 429)
        self.use(1)
        self.assertEqual(self.call("email/verify", otp=code).status_code, 400)
        self.use(0)
        r = self.call("email/verify", otp=code)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("set-cookie", r.headers)
        self.assertEqual(self.call("email/verify", otp=code).status_code, 400)
        self.assertEqual(self.a.get("/api/auth/me").json()["email"], self.email)
        self.use(1)
        self.assertTrue(self.a.get("/api/auth/me").json()["locked"])
        other = self.send()
        self.assertEqual(self.call("email/verify", otp=other).status_code, 200)

    def test_retry_expiry_and_password_invalidation(self):
        code = self.send()
        for _ in range(5):
            self.assertEqual(self.call("email/verify", otp="invalid").status_code, 400)
        self.assertEqual(self.call("email/verify", otp=code).status_code, 400)
        with core.SessionLocal() as db:
            row = db.get(guard.ScreenCode, self.ids[0])
            row.issued -= 301
            row.attempts = 0
            db.commit()
        self.assertEqual(self.call("email/verify", otp=code).status_code, 400)
        self.send()
        self.assertEqual(self.call("password", password=self.password).status_code, 200)
        with core.SessionLocal() as db:
            self.assertIsNone(db.get(guard.ScreenCode, self.ids[0]))

    def test_delivery_failure_and_revoked_session(self):
        self.mail.side_effect = RuntimeError("test")
        self.assertEqual(self.call("email/send").status_code, 503)
        self.assertTrue(self.a.get("/api/auth/me").json()["locked"])
        self.mail.side_effect = None
        code = self.send()
        with core.SessionLocal() as db:
            db.get(core.LoginSession, self.ids[0]).revoked = True
            db.commit()
        self.assertEqual(self.call("email/verify", otp=code).status_code, 401)
        self.assertEqual(self.call("password", password=self.password).status_code, 401)
        self.a.cookies.clear()
        self.assertEqual(self.call("email/send").status_code, 401)
