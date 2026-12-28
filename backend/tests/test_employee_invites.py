import secrets
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as core, employee_invites as inv
from app.security import WindowLimit


class InvitationTests(unittest.TestCase):
    def setUp(self):
        host = "https://testserver"
        # Keep real limits, but do not consume the shared admin fixture quota in other suites.
        self.enterContext(patch.object(core, "actions", WindowLimit()))
        self.client = self.enterContext(TestClient(app, base_url=host, headers={
            "Origin": host, "X-PPA-Client": "web", "X-PPA-Invite": "1"}))
        self.enterContext(patch.object(core, "FRONTEND_ORIGIN", host))
        self.enterContext(patch.object(core.email_otp, "ready", return_value=True))
        self.delivery = self.enterContext(patch.object(core.email_otp, "deliver"))
        self.data = dict(name="Demo", email=secrets.token_hex(8)+"@example.invalid",
                         password=secrets.token_urlsafe(22))
        with core.SessionLocal() as db:
            admin = db.query(core.User).filter_by(role="admin", active=True).first()
            self.uid = admin.id
            self.session(db, admin, "email-")

    def session(self, db, admin, prefix):
        sid = prefix + secrets.token_hex(24)
        db.add(core.LoginSession(id=sid, user_id=admin.id, device="test",
                                  created=int(time.time()), expires=int(time.time())+600))
        db.commit()
        self.client.cookies.set(core.ent.COOKIE, core.make_token(admin, sid, True))

    def invite(self):
        with core.SessionLocal() as db:
            self.session(db, db.get(core.User, self.uid), "")
        r = self.client.post("/api/admin/users", json=self.data)
        self.assertTrue(r.json().get("pending"), r.text)
        args, kwargs = self.delivery.call_args
        self.assertEqual(args[0], self.data["email"])
        self.assertRegex(args[1], r"^[0-9]{6}$")
        self.assertTrue(kwargs["invite_url"].startswith("https://testserver/#aktivasi/"))
        self.client.cookies.clear()
        return dict(invitation=kwargs["invite_url"].split("/")[-1], otp=args[1])

    def test_activation_once(self):
        r = self.client.post("/api/admin/users", json=self.data)
        self.assertEqual(r.status_code, 403)
        self.delivery.assert_not_called()
        proof = self.invite()
        with core.SessionLocal() as db:
            self.assertIsNone(db.query(core.User).filter_by(email=self.data["email"]).first())
        path = "/api/auth/employee/activate"
        self.assertEqual(self.client.post(path, json=dict(proof, otp="bad")).status_code, 400)
        self.assertEqual(self.client.post(path, json=proof).json(), {"activated": True})
        self.assertEqual(self.client.post(path, json=proof).status_code, 400)
        with core.SessionLocal() as db:
            account = db.query(core.User).filter_by(email=self.data["email"]).one()
            self.assertIsNotNone(db.get(core.TemporaryPassword, account.id))

    def test_expiry_attempts_and_resend(self):
        proof = self.invite()
        path = "/api/auth/employee/activate"
        resend = "/api/auth/employee/resend"
        self.assertEqual(self.client.post(resend, json=proof).status_code, 429)
        for _ in range(5):
            self.assertEqual(self.client.post(path, json=dict(proof, otp="bad")).status_code, 400)
        self.assertEqual(self.client.post(path, json=proof).status_code, 400)
        with core.SessionLocal() as db:
            row = db.get(inv.Invitation, self.data["email"])
            row.issued -= 301
            row.attempts = 0
            row.digest = inv.digest(row, proof["otp"])
            db.commit()
        self.assertEqual(self.client.post(path, json=proof).status_code, 400)
        self.assertEqual(self.client.post(resend, json=proof).status_code, 200)
        proof["otp"] = self.delivery.call_args.args[1]
        self.assertEqual(self.client.post(path, json=proof).status_code, 200)

    def test_delivery_failure(self):
        self.delivery.side_effect = RuntimeError("provider unavailable")
        with core.SessionLocal() as db:
            self.session(db, db.get(core.User, self.uid), "")
        self.assertEqual(self.client.post("/api/admin/users", json=self.data).status_code, 503)
        with core.SessionLocal() as db:
            self.assertIsNone(db.get(inv.Invitation, self.data["email"]))
            self.assertIsNone(db.query(core.User).filter_by(email=self.data["email"]).first())

    def test_email_session_and_fresh_authenticator(self):
        secret = core.ent.new_secret()
        with core.SessionLocal() as db:
            admin = core.User(name="Test admin", role="admin", password_hash="fixture",
                              email=secrets.token_hex(8)+"@example.invalid")
            db.add(admin)
            db.flush()
            db.add(core.AccountMFA(user_id=admin.id, secret=core.ent.seal(core.SECRET_KEY, admin.id, secret)))
            self.client.cookies.clear()
            self.session(db, admin, "email-")
        options = self.client.post("/api/admin/users/verification")
        self.assertEqual(options.json()["method"], "totp")
        data = {"employee": self.data, "otp": core.ent.totp(secret, int(time.time())//30)}
        r = self.client.post("/api/admin/users/verified", json=data)
        self.assertTrue(r.json().get("pending"), r.text)
        self.assertEqual(self.client.post("/api/admin/users/verified", json=data).status_code, 400)
        self.delivery.assert_called_once()

    def test_staff_invitation_from_email_session(self):
        path = "/api/admin/users/invite-staff"
        data = dict(self.data, role="staff")
        for role in ("admin", "department_admin"):
            self.assertEqual(self.client.post(path, json=dict(data, role=role)).status_code, 403)
        self.delivery.assert_not_called()
        r = self.client.post(path, json=data)
        self.assertTrue(r.json().get("pending"), r.text)
        self.delivery.assert_called_once()
        args, kwargs = self.delivery.call_args
        self.assertEqual(args[0], data["email"])
        with core.SessionLocal() as db:
            self.assertIsNone(db.query(core.User).filter_by(email=data["email"]).first())
        self.assertEqual(self.client.post(path, json=data).status_code, 429)
        self.assertEqual(self.client.post("/api/admin/users", json=data).status_code, 403)
        self.client.cookies.clear()
        self.assertEqual(self.client.post(path, json=data).status_code, 401)
        proof = dict(invitation=kwargs["invite_url"].split("/")[-1], otp=args[1])
        self.assertTrue(self.client.post("/api/auth/employee/activate", json=proof).json()["activated"])
        with core.SessionLocal() as db:
            employee = db.query(core.User).filter_by(email=data["email"]).one()
            self.assertEqual(employee.role, "staff")
            self.session(db, employee, "email-")
        self.assertEqual(self.client.post(path, json=data).status_code, 403)
        self.delivery.assert_called_once()
