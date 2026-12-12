"""V2.6 regression tests using the existing disposable database fixture."""
import base64, hashlib, secrets, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_messaging import app
from app import main
from app.security import fingerprint, login_accounts, strong_password, WindowLimit

class SecurityTests(unittest.TestCase):
    def test_throttle_and_legacy_upgrade(self):
        email='secure_legacy@ppa.local'; password='LegacyOnly123!'
        salt=secrets.token_bytes(16)
        legacy=base64.b64encode(salt+hashlib.pbkdf2_hmac('sha256',password.encode(),salt,240000)).decode()
        with main.SessionLocal() as db:
            u=main.User(name='Legacy',email=email,password_hash=legacy,role='staff');db.add(u);db.commit();uid=u.id
        with TestClient(app) as c:
            r=c.post('/api/auth/login',json={'email':email,'password':password});self.assertEqual(r.status_code,200,r.text)
            h={'Authorization':'Bearer '+r.json()['access_token']}
            with main.SessionLocal() as db:
                upgraded=db.get(main.User,uid).password_hash
                self.assertTrue(upgraded.startswith('pbkdf2_sha256$600000$'));self.assertTrue(main.verify_password(password,upgraded))
            self.assertEqual(c.get('/api/security/status',headers=h).json()['hash_rounds'],600000)
            for i in range(5):
                r=c.post('/api/auth/login',json={'email':email,'password':'incorrect'});self.assertEqual(r.status_code,401,r.text)
            r=c.post('/api/auth/login',json={'email':email,'password':password});self.assertEqual(r.status_code,429,r.text);self.assertGreater(int(r.headers['retry-after']),0)
            login_accounts.clear(fingerprint(main.SECRET_KEY,email))
            r=c.post('/api/auth/login',json={'email':email,'password':password});self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(c.post('/api/auth/change-password',headers=h,json={'current_password':password,'new_password':'GantiPasswordAdmin123!'}).status_code,400)
            self.assertEqual(c.post('/api/auth/change-password',headers=h,json={'current_password':password,'new_password':'short'}).status_code,400)
            with main.SessionLocal() as db:self.assertGreaterEqual(db.query(main.AuditEvent).filter_by(action='login_failed',target=fingerprint(main.SECRET_KEY,email)).count(),5)
    def test_request_guard_and_storage(self):
        with TestClient(app) as c:
            r=c.get('/api/health');self.assertEqual(r.status_code,200);self.assertEqual(r.headers['cache-control'],'private, no-store');self.assertEqual(r.headers['x-frame-options'],'DENY');self.assertEqual(r.headers['x-content-type-options'],'nosniff')
            self.assertEqual(c.get('/api/health',headers={'Origin':'https://foreign.example'}).status_code,403)
            self.assertEqual(c.get('/api/health',headers={'Origin':'https://testserver'}).status_code,200)
            self.assertEqual(c.post('/api/auth/login',content=b'x'*8200).status_code,413)
            def stream():
                yield b'x'*6000;yield b'y'*6000
            self.assertEqual(c.post('/api/auth/login',content=stream()).status_code,413)
            with self.assertRaises(WebSocketDisconnect):
                with c.websocket_connect('/ws',headers={'Origin':'https://foreign.example'}):pass
            with c.websocket_connect('/ws',headers={'Origin':'https://testserver'}) as ws:
                ws.send_text('x'*8193)
                with self.assertRaises(WebSocketDisconnect):ws.receive_json()
            with tempfile.TemporaryDirectory() as t:
                root=Path(t)/'uploads';root.mkdir();(root/'valid.wav').write_bytes(b'a')
                self.assertEqual(main.safe_storage(root,'valid.wav'),root/'valid.wav')
                for key in ('../secret','..\\secret','/etc/passwd'):
                    with self.assertRaises(main.HTTPException):main.safe_storage(root,key)
    def test_limiter_is_bounded(self):
        bucket=WindowLimit(2)
        self.assertEqual(bucket.take('a',1,60),0);self.assertGreater(bucket.take('a',1,60),0)
        self.assertEqual(bucket.take('b',1,60),0);self.assertGreater(bucket.take('c',1,60),0);self.assertGreater(bucket.take('a',1,60),0)
        self.assertFalse(strong_password('ChangeMe123!'));self.assertFalse(strong_password('GantiPasswordAdmin123!'));self.assertTrue(strong_password('ExampleOnlyPassphrase42!'))
