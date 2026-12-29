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
        with patch.object(m.cloud, 'CLOUD', True):
            self.assertEqual(self.post(email_login=False).status_code,428)
            valid=self.request()
            self.assertEqual(self.post().status_code,429)
            self.assertEqual(self.post(**dict(valid,otp='invalid')).status_code,401)
            self.post(**valid).raise_for_status()
            self.assertEqual(self.client.delete('/api/admin/sessions/example').status_code,403)
            info=self.client.get('/api/admin/protection').raise_for_status().json()
            self.assertTrue(info['last_delivery'])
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
            self.assertFalse(m.signals.status()['last_delivery'])
            self.assertTrue(self.client.get('/api/health').json()['security_alert'])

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

    def test_legacy_authenticator_users_require_email(self):
        with m.SessionLocal() as db:
            db.add(m.AccountMFA(user_id=self.uid,secret='configured'))
            db.commit()
        try:
            self.assertEqual(self.post(email_login=False,otp="123456").status_code,428)
            proof = self.request()
            self.assertEqual(self.post(**proof).status_code,200)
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


@patch.dict(os.environ, PPA_EMAIL_PROVIDER='gmail', PPA_EMAIL_FROM='sender@gmail.com',
            GMAIL_CLIENT_ID='desktop-test', GMAIL_CLIENT_SECRET='test&secret',
            GMAIL_REFRESH_TOKEN='test-refresh', RESEND_API_KEY='test-resend')
class GmailTransport(unittest.TestCase):
    @patch('app.email_otp.http.client.HTTPSConnection')
    def test_gmail_send(self, https):
        import json, base64, email
        from email.policy import default
        from urllib.parse import parse_qs
        from unittest.mock import MagicMock
        token, mail = MagicMock(), MagicMock()
        https.side_effect = [token, mail]
        for conn in (token, mail):
            conn.getresponse.return_value.status = 200
        token.getresponse.return_value.read.return_value = b'{"access_token":"short"}'
        mail.getresponse.return_value.read.return_value = b'{"id":"accepted"}'
        otp.deliver('staff@example.org', '012345')
        self.assertEqual([c.args[0] for c in https.call_args_list],
                         ['oauth2.googleapis.com', 'gmail.googleapis.com'])
        args = token.request.call_args.args
        self.assertEqual(args[:2], ('POST','/token'))
        self.assertEqual(parse_qs(args[2])['client_secret'], ['test&secret'])
        self.assertNotIn('012345',args[2])
        req = mail.request.call_args
        self.assertEqual(req.args[:2],('POST','/gmail/v1/users/me/messages/send'))
        self.assertEqual(req.kwargs['headers']['Authorization'], 'Bearer short')
        msg = email.message_from_bytes(base64.urlsafe_b64decode(json.loads(req.args[2])['raw']),policy=default)
        self.assertEqual(msg['To'],'staff@example.org')
        self.assertEqual(msg['From'],'PPA CONNECT <sender@gmail.com>')
        self.assertIn('012345',msg.get_content())
        self.assertNotIn('test-refresh',msg.as_string())
        for conn in (token,mail):
            conn.close.assert_called_once()

    @patch('app.email_otp.http.client.HTTPSConnection')
    def test_no_fallback(self, https):
        for bad in ({'GMAIL_REFRESH_TOKEN':''},{'PPA_EMAIL_PROVIDER':'typo'},
                    {'PPA_EMAIL_FROM':'sender@gmail.com\nBcc: hidden@example.org'}):
            with patch.dict(os.environ,bad):
                self.assertFalse(otp.ready())
                with self.assertRaises(RuntimeError):
                    otp.deliver('staff@example.org','123456')
        https.assert_not_called()
        https.return_value.getresponse.return_value.status = 400
        with self.assertRaises(RuntimeError):
            otp.deliver('staff@example.org','123456')
        self.assertEqual(https.call_count,1)

    @patch('app.email_otp.google_post')
    def test_scope_and_delivery_failure(self, post):
        post.return_value={'access_token':'test','scope':'unrelated'}
        with self.assertRaises(RuntimeError):
            otp.deliver('staff@example.org','123456')
        self.assertEqual(post.call_count,1)
        post.side_effect=[{'access_token':'test','scope':otp.GMAIL_SCOPE},{}]
        with self.assertRaises(RuntimeError):
            otp.deliver('staff@example.org','123456')

    @patch.dict(os.environ, PPA_GMAIL_SELF_TEST='local-test-310')
    @patch('app.email_otp.gmail_send')
    def test_self_test_once_to_sender(self, send):
        with TestClient(app):
            otp.self_test()
            otp.self_test()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[:2],('sender@gmail.com', 'sender@gmail.com'))

