import secrets
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m, staff_accounts as staff
from app.security import WindowLimit


class StaffTests(unittest.TestCase):
    def setUp(self):
        host = "https://testserver"
        self.client = self.enterContext(TestClient(app, base_url=host, headers={
            "Origin": host, "X-PPA-Client": "web"}))
        self.enterContext(patch.object(m, "actions", WindowLimit()))
        self.enterContext(patch.object(m, "FRONTEND_ORIGIN", host))
        self.enterContext(patch.object(m.email_otp, "ready", return_value=True))
        self.mail = self.enterContext(patch.object(m.email_otp, "deliver"))
        self.password = secrets.token_urlsafe(24)
        self.admin_password = secrets.token_urlsafe(24)
        self.email = secrets.token_hex(8) + "@example.invalid"
        self.new = secrets.token_hex(8) + "@example.invalid"
        with m.SessionLocal() as db:
            admin = m.User(name="Admin", email=secrets.token_hex(8)+"@example.invalid",
                           role="admin", password_hash=m.hash_password(self.admin_password))
            user = m.User(name="Staff", email=self.email, password_hash=m.hash_password(self.password))
            db.add_all([admin, user])
            db.flush()
            self.admin, self.uid = admin.id, user.id
            self.path = "/api/admin/accounts/" + str(user.id)
            for actor in (user, admin):
                sid = "email-" + secrets.token_hex(24)
                db.add(m.LoginSession(id=sid, user_id=actor.id, device="test",
                                      created=int(time.time()), expires=int(time.time())+600))
                token = m.make_token(actor, sid, True)
                if actor == user:
                    self.staff_token = token
                    self.sid = sid
                else:
                    self.client.cookies.set(m.ent.COOKIE, token)
            db.commit()
        self.edit = dict(name="New name", department="Umum", role="staff", active=True)
        self.change = "/api/auth/employee/change-email"

    def send(self):
        result = self.client.post(self.path+"/email", json={"email":self.new})
        self.assertEqual(result.status_code, 200, result.text)
        args, kw = self.mail.call_args
        self.assertEqual(args[0], self.new)
        return dict(invitation=kw["change_url"].split("/")[-1], otp=args[1], password=self.password)

    def test_same_identity(self):
        self.assertEqual(self.client.put(self.path, json=self.edit).status_code, 200)
        self.assertEqual(self.client.put(self.path, json=dict(self.edit,role="admin")).status_code,403)
        proof = self.send()
        self.client.cookies.clear()
        self.assertEqual(self.client.post(self.change, json=dict(proof,password="wrong")).status_code,400)
        self.assertEqual(self.client.post(self.change, json=dict(proof,otp="bad")).status_code,400)
        with m.SessionLocal() as db:
            self.assertEqual(db.get(m.User,self.uid).email,self.email)
        result = self.client.post(self.change, json=proof)
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.client.post(self.change, json=proof).status_code,400)
        with m.SessionLocal() as db:
            self.assertEqual(db.get(m.User,self.uid).email,self.new)
            self.assertTrue(db.get(m.LoginSession,self.sid).revoked)

    def test_removal(self):
        proof = self.send()
        data = {"admin_password": self.admin_password, "email": self.email}
        remove = lambda url, body: self.client.request("DELETE",url,json=body)
        self.assertEqual(remove("/api/admin/accounts/"+str(self.admin),data).status_code,403)
        self.assertEqual(remove(self.path,dict(data,admin_password="wrong")).status_code,403)
        r = remove(self.path,data)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.put(self.path,json=self.edit).status_code,404)
        self.assertEqual(self.client.post(self.change,json=proof).status_code,400)
        self.assertNotIn(self.uid,[a["id"] for a in self.client.get("/api/admin/accounts").json()])
        with m.SessionLocal() as db:
            self.assertFalse(db.get(m.User,self.uid).active)
            self.assertTrue(db.get(m.LoginSession,self.sid).revoked)
            self.assertIsNone(db.query(m.User).filter_by(email=self.email).first())

    def test_expiry_duplicate_and_permissions(self):
        self.assertEqual(self.client.post(self.path+"/email",json={"email":self.email}).status_code,409)
        proof = self.send()
        with m.SessionLocal() as db:
            db.get(staff.Change,self.uid).issued -= 301
            db.commit()
        self.assertEqual(self.client.post(self.change,json=proof).status_code,400)
        self.client.cookies.set(m.ent.COOKIE,self.staff_token)
        self.assertEqual(self.client.put(self.path,json=self.edit).status_code,403)
        self.assertEqual(self.client.post(self.path+"/email",json={"email":self.new}).status_code,403)
