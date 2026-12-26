import os
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m, email_otp as otp


class EmailLogin(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app, client=('192.0.2.89', 443), base_url='https://testserver',
            headers={'X-PPA-Client':'web','Origin':'https://testserver'}))
        self.enterContext(patch.object(m.cloud,'CLOUD',True))
        self.enterContext(patch.dict(os.environ,RESEND_API_KEY='test-only',PPA_EMAIL_FROM='sender@example.test'))
        self.send = self.enterContext(patch.object(otp,'deliver'))
        self.data = dict(email='admin@ppa.local',password='TestOnlyAdmin123!',browser=True,email_login=True)
        self.key = m.fingerprint(m.SECRET_KEY,self.data['email'])
        m.login_accounts.clear(self.key)
        self.addCleanup(m.login_accounts.clear,self.key)
        with m.SessionLocal() as db:
            self.uid=db.query(m.User).filter_by(email=self.data['email']).one().id
            db.query(otp.Challenge).filter_by(uid=self.uid).delete()
            db.commit()
        m.actions.clear(('email-send',self.uid))

    def post(self, **changes):
        return self.client.post('/api/auth/login',json=dict(self.data,**changes))

    def request(self):
        r=self.post()
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(m.ent.COOKIE,self.client.cookies)
        self.assertEqual(list(r.json()),['email_challenge'])
        address,code=self.send.call_args.args
        self.assertEqual(address,self.data['email'])
        self.assertRegex(code,r'^\d{6}$')
        return dict(email_challenge=r.json()['email_challenge'],otp=code)

    def test_login_and_replay(self):
        with patch.object(m.passkeys,'keys',return_value=['registered']):
            self.assertEqual(self.post(email_login=False).status_code,403)
            valid=self.request()
            self.assertEqual(self.post().status_code,429)
            self.assertEqual(self.post(**dict(valid,otp='invalid')).status_code,401)
            self.post(**valid).raise_for_status()
            self.client.get('/api/field/me/radar-access').raise_for_status()
            self.assertEqual(self.client.post('/api/admin/accounts/99/reset-password',json={'password':'example'}).status_code,403)
            self.assertEqual(self.post(**valid).status_code,401)

    def test_no_send_without_password_or_provider(self):
        self.assertEqual(self.post(password='wrong').status_code,401)
        self.assertEqual(self.post(browser=False).status_code,400)
        with patch.dict(os.environ,RESEND_API_KEY=''):
            self.assertEqual(self.post().status_code,503)
            self.assertFalse(self.client.get('/api/health').json()['email_otp'])
        self.send.assert_not_called()
        self.send.side_effect=TimeoutError()
        self.assertEqual(self.post().status_code,503)
        with m.SessionLocal() as db:
            self.assertIsNone(db.get(otp.Challenge,self.uid))

    def test_expiry_and_attempt_limit(self):
        valid=self.request()
        with m.SessionLocal() as db:
            db.get(otp.Challenge,self.uid).issued-=301
            db.commit()
        self.assertEqual(self.post(**valid).status_code,401)
        fresh=self.request()
        self.assertEqual(self.post(**valid).status_code,401)
        for _ in range(5):
            m.login_accounts.clear(self.key)
            self.assertEqual(self.post(**dict(fresh,otp='wrong')).status_code,401)
        m.login_accounts.clear(self.key)
        self.assertEqual(self.post(**fresh).status_code,401)

    def test_authenticator_is_preserved(self):
        with m.SessionLocal() as db:
            db.add(m.AccountMFA(user_id=self.uid,secret='configured'))
            db.commit()
        try:
            self.assertEqual(self.post().status_code,400)
            self.send.assert_not_called()
        finally:
            with m.SessionLocal() as db:
                db.query(m.AccountMFA).filter_by(user_id=self.uid).delete()
                db.commit()


class MailTransport(unittest.TestCase):
    @patch.dict(os.environ,RESEND_API_KEY='test-only',PPA_EMAIL_FROM='sender@example.test')
    @patch('app.email_otp.http.client.HTTPSConnection')
    def test_resend_contract(self, https):
        import json
        client=https.return_value
        client.getresponse.return_value.status=200
        otp.deliver('staff@example.test','000001')
        https.assert_called_once_with('api.resend.com',timeout=7)
        method,path,body=client.request.call_args.args
        self.assertEqual((method,path),('POST','/emails'))
        self.assertEqual(json.loads(body)['to'],['staff@example.test'])
        self.assertIn('000001',json.loads(body)['text'])
        client.getresponse.return_value.status=403
        with self.assertRaises(RuntimeError):
            otp.deliver('staff@example.test','000002')
