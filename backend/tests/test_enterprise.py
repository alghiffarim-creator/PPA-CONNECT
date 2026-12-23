"""V2.9 integration tests: no production data, no external scanner/push required."""
import base64, time, uuid, unittest, os
from unittest.mock import patch
from fixture_client import TestClient
from starlette.websockets import WebSocketDisconnect
from test_messaging import app
from app import main, enterprise as ent

class EnterpriseTests(unittest.TestCase):
    def make_user(self,c):
        pw='TestOnlyAdmin123!';r=c.post('/api/auth/login',json={'email':'admin@ppa.local','password':pw});self.assertEqual(r.status_code,200,r.text)
        a={'Authorization':'Bearer '+r.json()['access_token']};email='v29_'+uuid.uuid4().hex[:10]+'@ppa.local';p='TestOnlyEnterprise42!';r=c.post('/api/admin/users',headers=a,json={'name':'Test Profile','email':email,'password':p,'department':'Planning','role':'staff'});self.assertEqual(r.status_code,200,r.text);return a,r.json()['id'],email,p
    def test_native_login_challenge(self):
        with TestClient(app,base_url='https://testserver') as c:
            _,uid,email,pw=self.make_user(c)
            def login(**fields):
                return c.post('/api/auth/login',json={'email':email,'password':pw,**fields})
            token=login().json()['access_token']
            headers={'Authorization':'Bearer '+token}
            def security(action,**fields):
                return c.post('/api/security/mfa/'+action,headers=headers,json={'password':pw,**fields}).raise_for_status().json()
            secret=security('setup')['secret']
            step=int(time.time())//30
            codes=security('confirm',otp=ent.totp(secret,step))['recovery_codes']
            self.assertEqual(login(password='wrong').status_code,401)
            self.assertEqual(login().status_code,428)
            self.assertEqual(login(otp='wrong').status_code,401)
            self.assertIn('access_token',login(otp=codes[0]).json())
            self.assertEqual(login(otp=codes[0]).status_code,401)
            self.assertIn('access_token',login(otp=ent.totp(secret,step+1)).json())

    def test_cookie_mfa_profile_sessions(self):
        with TestClient(app,base_url='https://testserver') as c:
            admin,uid,email,pw=self.make_user(c)
            browser={'X-PPA-Client':'web','Origin':'https://testserver','Sec-Fetch-Site':'same-origin'};same={**browser,'X-PPA-User':str(uid)}
            def login(**kw):return c.post('/api/auth/login',headers=browser,json={'email':email,'password':pw,'browser':True,**kw})
            r=login();self.assertEqual(r.status_code,200,r.text);self.assertNotIn('access_token',r.json());cookie=r.headers['set-cookie'];self.assertTrue(all(x.lower() in cookie.lower() for x in ('__Host-ppa_session','HttpOnly','Secure','SameSite=strict','Path=/')))
            self.assertEqual(c.get('/api/auth/me',headers=same).json()['id'],uid)
            self.assertEqual(c.get('/api/auth/me',headers={'X-PPA-User':'999999'}).status_code,401)
            self.assertEqual(c.post('/api/messages',json={'body':'csrf'}).status_code,403)
            self.assertEqual(c.post('/api/messages',headers={**same,'Origin':'https://foreign.example'},json={'body':'csrf'}).status_code,403)
            r=c.post('/api/messages',headers=same,json={'body':'cookie test'});self.assertEqual(r.status_code,200,r.text)
            with main.SessionLocal() as db:
                db.query(main.Message).filter_by(id=r.json()['id']).delete();db.commit()
            with c.websocket_connect('wss://testserver/ws',headers={'Origin':'https://testserver'}) as ws:
                ws.send_json({'cookie':True,'user_id':uid});self.assertEqual(ws.receive_json()['type'],'system');ws.send_json({'type':'ping'});self.assertEqual(ws.receive_json()['type'],'pong')
            with c.websocket_connect('wss://testserver/ws',headers={'Origin':'https://testserver'}) as ws:
                ws.send_json({'cookie':True,'user_id':uid+1})
                with self.assertRaises(WebSocketDisconnect):ws.receive_json()
            def api(path, data, code=200):
                r=c.post('/api/security/'+path,headers=same,json=data);self.assertEqual(r.status_code,code,r.text);return r.json()
            self.assertEqual(c.get(f'/api/users/{uid}/profile',headers=admin).json()['email'],email)
            self.assertNotIn('password_hash',c.get(f'/api/users/{uid}/profile',headers=admin).json())
            self.assertEqual(c.get('/api/users/999999/profile',headers=admin).status_code,404)
            api('mfa/setup',{'password':'bad'},400)
            secret=api('mfa/setup',{'password':pw})['secret'];step=int(time.time())//30
            api('mfa/confirm',{'password':pw,'otp':'abcdef'},400)
            codes=api('mfa/confirm',{'password':pw,'otp':ent.totp(secret,step)})['recovery_codes'];self.assertEqual(len(codes),8)
            with main.SessionLocal() as db:
                m=db.get(main.AccountMFA,uid);self.assertNotIn(secret,m.secret);self.assertNotIn(codes[0],m.recovery)
            self.assertTrue(c.get('/api/security/status',headers=same).json()['mfa_enabled'])
            # Correct password alone cannot issue session; setup code cannot be replayed.
            c.cookies.clear();self.assertEqual(login().status_code,428);self.assertEqual(c.get('/api/auth/me').status_code,401)
            self.assertEqual(login(otp=ent.totp(secret,step)).status_code,401)
            r=login(otp=codes[0]);self.assertEqual(r.status_code,200,r.text);c.cookies.clear();self.assertEqual(login(otp=codes[0]).status_code,401)
            r=login(otp=codes[1]);self.assertEqual(r.status_code,200,r.text)
            # Login with one unused future-window factor, then reject replay.
            next_step=max(step+1,int(time.time())//30)
            r=login(otp=ent.totp(secret,next_step));self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(login(otp=ent.totp(secret,next_step)).status_code,401)
            self.assertEqual(c.post('/api/auth/change-password',headers=same,json={'current_password':pw,'new_password':'NewEnterprisePass42!'}).status_code,400)
            sessions=c.get('/api/security/sessions',headers=same).json();self.assertTrue(any(s['current'] for s in sessions))
            admin_sid=main.decode_token(admin['Authorization'].split()[1])['sid']
            self.assertEqual(c.delete('/api/security/sessions/'+admin_sid,headers=same).status_code,404)
            api('mfa/disable',{'password':pw,'otp':codes[2]});self.assertFalse(c.get('/api/security/status',headers=same).json()['mfa_enabled'])
            r=c.post('/api/auth/logout',headers=same);self.assertEqual(r.status_code,200,r.text);self.assertIn('Max-Age=0',r.headers['set-cookie']);self.assertEqual(c.get('/api/auth/me').status_code,401)
            self.assertEqual(c.get(f'/api/users/{uid}/profile').status_code,401)
            # An inactive account is no longer accessible through employee profile.
            self.assertEqual(c.put('/api/admin/accounts/'+str(uid),headers=admin,json={'name':'Test Profile','department':'Planning','role':'staff','active':False}).status_code,200)
            self.assertEqual(c.get(f'/api/users/{uid}/profile',headers=admin).status_code,404)
    def test_mfa_vector_backup_upload_guards(self):
        # RFC 4226 HOTP test vector (same underlying algorithm as TOTP).
        secret=base64.b32encode(b'12345678901234567890').decode();self.assertEqual(ent.totp(secret,0),'755224');self.assertEqual(ent.totp(secret,1),'287082');self.assertEqual(ent.matching_step(secret,'287082',30),1)
        with TestClient(app) as c:
            admin,uid,email,pw=self.make_user(c)
            self.assertEqual(c.post('/api/auth/login',json={'email':email,'password':pw,'browser':True},headers={'X-PPA-Client':'web'}).status_code,400)
            r=c.post('/api/auth/login',json={'email':email,'password':pw});h={'Authorization':'Bearer '+r.json()['access_token']}
            self.assertEqual(c.post('/api/admin/backup',headers=h,json={'password':pw,'passphrase':'BackupPassphrase42!'}).status_code,403)
            self.assertEqual(c.post('/api/admin/backup',headers=admin,json={'password':'incorrect','passphrase':'BackupPassphrase42!'}).status_code,400)
            r=c.post('/api/admin/backup',headers=admin,json={'password':'TestOnlyAdmin123!','otp':c.backup_code,'passphrase':'BackupPassphrase42!'});self.assertEqual(r.status_code,200,r.text[:200]);self.assertTrue(ent.decrypt_backup(r.content,'BackupPassphrase42!').startswith(b'SQLite format 3'))
            with self.assertRaises(Exception):ent.decrypt_backup(r.content,'incorrect')
            with self.assertRaises(Exception):ent.decrypt_backup(r.content[:-1]+bytes([r.content[-1]^1]),'BackupPassphrase42!')
            self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('fake.pdf',b'bad','application/pdf')}).status_code,400)
            self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('fake.docx',b'bad','application/octet-stream')}).status_code,400)
            self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('evil.txt',b'MZbad','text/plain')}).status_code,400)
            self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('old.xls',b'old','application/octet-stream')}).status_code,400)
            with patch.dict(os.environ,{'PPA_CLAMSCAN':'/no/such/scanner'}):
                self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('note.txt',b'hello','text/plain')}).status_code,503)
            with patch.dict(os.environ,{'PPA_CLAMSCAN':'scanner'}),patch.object(ent,'scanner_state',return_value='configured'),patch.object(ent.subprocess,'run',return_value=type('R',(),{'returncode':1})()):
                self.assertEqual(c.post('/api/messages/attachment',headers=h,files={'file':('note.txt',b'hello','text/plain')}).status_code,400)
