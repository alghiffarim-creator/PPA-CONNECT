import time
import unittest
import uuid
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m


class AdminEnrollment(unittest.TestCase):
    def setUp(self):
        self.c = self.enterContext(TestClient(app, base_url="https://testserver",
                                              client=("192.0.2.40", 1234)))
        self.email = uuid.uuid4().hex + "@example.test"
        self.password = "DisposableTest123!"
        with m.SessionLocal() as db:
            user = m.User(name="Fixture", email=self.email, role="admin",
                          password_hash=m.hash_password(self.password))
            db.add(user)
            db.commit()
            self.uid = user.id

    def login(self, **values):
        return self.c.post("/api/auth/login", headers={"X-PPA-Client": "web"},
                           json=dict(email=self.email, password=self.password, **values))

    def setup_key(self, **values):
        res = self.login(**values)
        self.assertEqual(res.status_code, 428)
        self.assertNotIn("set-cookie", res.headers)
        self.assertNotIn("access_token", res.json())
        self.assertIn("no-store", res.headers["cache-control"])
        return res.json()["detail"]["enrollment_secret"]

    def code(self, secret, offset=0):
        return m.ent.totp(secret, int(time.time()) // 30 + offset)

    def test_admin_recovery_and_revocation(self):
        key = self.setup_key(browser=True)
        self.assertEqual(self.c.get("/api/admin/accounts").status_code, 401)
        self.assertEqual(self.login(enrollment_otp="invalid").status_code, 401)
        first = self.code(key)
        result = self.login(enrollment_otp=first)
        self.assertEqual(result.status_code, 202)
        self.assertNotIn("access_token", result.json())
        code = result.json()["recovery_codes"][0]
        self.assertEqual(self.login(otp=first).status_code, 401)
        token = self.login(otp=self.code(key, 1)).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(self.c.get("/api/admin/accounts", headers=headers).status_code, 200)
        self.assertEqual(self.c.post("/api/security/mfa/disable", headers=headers,
                                     json={"password": self.password}).status_code, 403)
        replacement = self.setup_key(otp=code)
        self.assertEqual(self.login(otp=code, enrollment_otp=self.code(replacement)).status_code, 202)
        self.assertEqual(self.c.get("/api/admin/accounts", headers=headers).status_code, 401)
        self.assertEqual(self.login(otp=code).status_code, 401)
        self.assertEqual(self.login(otp=self.code(key, 1)).status_code, 401)
        result = self.login(otp=self.code(replacement, 1), browser=True)
        self.assertEqual(result.status_code, 200)
        self.assertIn("HttpOnly", result.headers["set-cookie"])

    def test_department_admin_expired_registration(self):
        with m.SessionLocal() as db:
            db.get(m.User, self.uid).role = "department_admin"
            db.commit()
        key = self.setup_key()
        with m.SessionLocal() as db:
            db.get(m.AccountMFA, self.uid).pending_until = 1
            db.commit()
        self.assertEqual(self.login(enrollment_otp=self.code(key)).status_code, 409)
        with m.SessionLocal() as db:
            self.assertEqual(db.query(m.LoginSession).filter_by(user_id=self.uid).count(), 0)
