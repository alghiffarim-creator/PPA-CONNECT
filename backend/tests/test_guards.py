import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m
from app.session_guard import ScreenLock


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.c = self.enterContext(TestClient(app, base_url='https://testserver',
            client=('192.0.2.35',4321), headers={'X-PPA-Client':'web','Origin':'https://testserver'}))
        self.password='TestOnlyAdmin123!'
        self.c.post('/api/auth/login',json=dict(email='admin@ppa.local',password=self.password,browser=True)).raise_for_status()
        self.sid=m.decode_token(self.c.cookies[m.ent.COOKIE])['sid']

    def test_lock_and_unlock(self):
        def hide(hidden):
            return self.c.post('/api/security/visibility',json={'hidden':hidden}).json()['locked']
        self.assertFalse(hide(True))
        self.assertFalse(hide(False))
        self.assertFalse(hide(True))
        with m.SessionLocal() as db:
            row=db.get(ScreenLock,self.sid)
            self.assertAlmostEqual(row.due-time.time(),300,delta=2)
            row.due=1
            db.commit()
        self.assertTrue(hide(False))
        self.assertTrue(hide(True))
        self.assertEqual(self.c.get('/api/messages').status_code,423)
        self.assertEqual(self.c.get('/api/admin/accounts').status_code,423)
        self.assertNotIn(self.sid,m.socket_sessions({self.sid}))
        self.assertEqual(self.c.get('/api/field/me/radius').status_code,200)
        self.assertEqual(self.c.get('/api/auth/me').json().get('locked'),True)
        self.assertEqual(self.c.post('/api/security/unlock/password',json={'password':'wrong'}).status_code,400)
        self.assertEqual(self.c.get('/api/users').status_code,423)
        self.c.post('/api/security/unlock/password',json={'password':self.password}).raise_for_status()
        self.assertEqual(self.c.get('/api/users').status_code,200)
        self.assertEqual(m.decode_token(self.c.cookies[m.ent.COOKIE])['sid'], self.sid)

    def test_temporary(self):
        data=dict(browser=True,email='temp-guard@example.test',password='TemporaryOnly123!')
        uid=self.c.post('/api/admin/users',json=dict(data,name='Example')).json()['id']
        self.c.cookies.clear()
        login='/api/auth/login'
        self.assertEqual(self.c.post(login,json=data).status_code,409)
        self.assertEqual(self.c.post(login,json=dict(data,new_password=data['password'])).status_code,400)
        self.assertEqual(self.c.get('/api/auth/me').status_code,401)
        with m.SessionLocal() as db:
            row=db.get(m.TemporaryPassword,uid)
            self.assertAlmostEqual(row.expires-time.time(),86400,delta=8)
            row.expires=1
            db.commit()
        self.assertEqual(self.c.post(login,json=dict(data,new_password='UpdatedOnly123!')).status_code,403)

    def test_cloud_account_management_requires_verified_session(self):
        with patch.object(m.cloud, 'CLOUD', True):
            for path in ('/api/admin/accounts','/api/admin/sessions','/api/admin/audit',
                         '/api/users','/api/messages','/api/field/me/radius'):
                self.assertEqual(self.c.get(path).status_code,401,path)
            payload=m.decode_token(self.c.cookies[m.ent.COOKIE])
            with self.assertRaises(m.HTTPException) as denied:
                m.socket_packet(payload['sub'],payload,{'type':'hello'})
            self.assertEqual(denied.exception.status_code,401)

    def test_upload_rules(self):
        for data,ext in [(b'<script>alert</script>', '.txt'),(b'plain', '.mp4'),(b'abc\x00', '.csv')]:
            with self.assertRaises(m.HTTPException):
                m.ent.scan_upload(data,ext)

    def test_verified_admin_login(self):
        with m.SessionLocal() as db:
            session=db.get(m.LoginSession,self.sid)
            uid=session.user_id
            secret=m.ent.new_secret()
            db.add(m.AccountMFA(user_id=uid,secret=m.ent.seal(m.SECRET_KEY,uid,secret)))
            db.commit()
        try:
            with patch.object(m.cloud,'CLOUD',True):
                data=dict(email='admin@ppa.local',password=self.password,browser=True)
                self.assertEqual(self.c.post('/api/auth/login',json=data).status_code,428)
                data['otp']=m.ent.totp(secret,int(time.time())//30)
                self.assertEqual(self.c.post('/api/auth/login',json=data).status_code,428)
                self.c.cookies.clear()
                data.update(email_login=True, otp='')
                with patch.object(m.email_otp,'ready',return_value=True), patch.object(m.email_otp,'deliver') as mail:
                    challenge=self.c.post('/api/auth/login',json=data).raise_for_status().json()
                    self.assertEqual(self.c.get('/api/admin/accounts').status_code,401)
                    data.update(challenge, otp=mail.call_args.args[1])
                    self.c.post('/api/auth/login',json=data).raise_for_status()
                    self.assertEqual(self.c.get('/api/admin/accounts').status_code,200)
        finally:
            with m.SessionLocal() as db:
                db.query(m.AccountMFA).filter_by(user_id=uid).delete()
                db.commit()
