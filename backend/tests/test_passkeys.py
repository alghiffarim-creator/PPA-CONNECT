"""Web migration tests. The legacy credentials must no longer be usable."""
import unittest
import secrets
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m
from app.security import WindowLimit


class SecurityEmailTests(unittest.TestCase):
    def setUp(self):
        host = "https://testserver"
        self.client = self.enterContext(TestClient(app, base_url=host, headers={
            "Origin": host, "X-PPA-Client":"web"}))
        self.enterContext(patch.object(m.cloud, "CLOUD", True))
        self.enterContext(patch.object(m.cloud, "public_hosts", return_value={"testserver"}))
        self.enterContext(patch.object(m, "actions", WindowLimit()))
        self.enterContext(patch.object(m, "login_accounts", WindowLimit()))
        self.enterContext(patch.object(m.email_otp, "ready", return_value=True))
        self.delivery = self.enterContext(patch.object(m.email_otp, "deliver"))
        self.password = secrets.token_urlsafe(24)
        self.email = secrets.token_hex(8)+"@example.invalid"
        with m.SessionLocal() as db:
            db.add(m.User(name="Test", password_hash=m.hash_password(self.password), email=self.email))
            db.commit()

    def login(self):
        path = "/api/auth/login"
        payload = dict(email=self.email, password=self.password, browser=True, email_login=True)
        challenge = self.client.post(path, json=payload).raise_for_status().json()
        self.assertNotIn(m.ent.COOKIE, self.client.cookies)
        body = dict(payload, **challenge, otp=self.delivery.call_args.args[1])
        result = self.client.post(path, json=body).raise_for_status().json()
        self.assertNotIn("passkey_options",result)
        self.assertEqual(result["user"]["email"],self.email)

    def test_retired_routes(self):
        paths = [r.path for r in app.routes]
        self.assertFalse(any("passkey" in p for p in paths))
        self.assertNotIn("/api/security/unlock/options",paths)
        self.assertNotIn("/api/security/field-code",paths)
        self.login()
        for name in ("setup","confirm","disable"):
            response=self.client.post("/api/security/mfa/"+name, json={"password":self.password})
            self.assertEqual(response.status_code,410)

    def test_email_code_is_bound_to_session_and_action(self):
        self.login()
        send = "/api/security/email/send"
        change = "/api/auth/change-password"
        request = dict(password=self.password,action="password_change")
        self.assertEqual(self.client.post(send,json=dict(request,password="wrong")).status_code,400)
        self.client.post(send,json=request).raise_for_status()
        proof = dict(current_password=self.password, new_password="Example-Changed-321!",
                     otp=self.delivery.call_args.args[1])
        with m.SessionLocal() as db:
            user=db.query(m.User).filter_by(email=self.email).one()
            original=self.client.cookies[m.ent.COOKIE]
            from fastapi.security import HTTPAuthorizationCredentials
            from fastapi import HTTPException
            creds=HTTPAuthorizationCredentials(scheme="Bearer",credentials=original)
            with self.assertRaises(HTTPException):
                m.reauthenticate(db,user,self.password,proof["otp"],"device",creds)
        self.client.cookies.clear()
        self.login()
        self.assertEqual(self.client.post(change,json=proof).status_code,400)
        self.client.cookies.clear()
        self.client.cookies.set(m.ent.COOKIE,original)
        self.client.post(change,json=proof).raise_for_status()
        self.assertEqual(self.client.post(change,json=proof).status_code,400)
