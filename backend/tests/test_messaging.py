"""Local integration tests, using a disposable SQLite database and files."""
import os, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient

TMP = tempfile.TemporaryDirectory()
os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(TMP.name) / 'test.db')
os.environ['PPA_UPLOAD_DIR'] = str(Path(TMP.name) / 'uploads')
os.environ['SECRET_KEY'] = 'temporary-test-secret-not-for-deployment'
os.environ['ADMIN_EMAIL'] = 'admin@ppa.local'
os.environ['ADMIN_PASSWORD'] = 'TestOnlyAdmin123!'
from app.main import app

class MessagingTest(unittest.TestCase):
    def test_end_to_end(self):
        with TestClient(app) as c:
            def login(email, password):
                r=c.post('/api/auth/login',json={'email':email,'password':password}); self.assertEqual(r.status_code,200,r.text); d=r.json(); return d['user']['id'], {'Authorization':'Bearer '+d['access_token']}
            a, ah=login('admin@ppa.local','TestOnlyAdmin123!')
            for name in ['staff','other']:
                r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':name+'@ppa.local','password':'TestOnlyStaff123!'}); self.assertEqual(r.status_code,200,r.text)
            b,bh=login('staff@ppa.local','TestOnlyStaff123!'); d,dh=login('other@ppa.local','TestOnlyStaff123!')
            with c.websocket_connect('/ws') as wa, c.websocket_connect('/ws') as wb:
                wa.send_json({'token':ah['Authorization'].split()[1]}); self.assertEqual(wa.receive_json()['type'],'system')
                wb.send_json({'token':bh['Authorization'].split()[1]}); self.assertEqual(wb.receive_json()['type'],'system')
                r=c.post('/api/messages',headers=ah,json={'body':'private https://example.com','recipient_id':b}); self.assertEqual(r.status_code,200,r.text); mid=r.json()['id']
                self.assertEqual(wa.receive_json()['id'],mid); self.assertEqual(wb.receive_json()['id'],mid)
                self.assertEqual(c.get('/api/messages',headers=bh,params={'recipient_id':a}).json()[0]['id'],mid)
                self.assertEqual(c.get('/api/messages',headers=dh,params={'recipient_id':a}).json(),[])
                self.assertEqual(c.get('/api/messages',headers=ah).json(),[])
                self.assertEqual(c.get('/api/messages/unread',headers=bh).json(),{'counts':{str(a):1}})
                self.assertEqual(c.get('/api/messages/unread',headers=ah).json(),{'counts':{}})
                self.assertEqual(c.get('/api/messages/unread',headers=dh).json(),{'counts':{}})
                self.assertEqual(c.post('/api/messages/read',headers=bh,json={'recipient_id':a,'through_id':mid}).status_code,200)
                self.assertEqual(wb.receive_json()['type'],'read_sync')
                self.assertEqual(c.get('/api/messages/unread',headers=bh).json(),{'counts':{}})
                with c.websocket_connect('/ws') as wd:
                    wd.send_json({'token':dh['Authorization'].split()[1]});self.assertEqual(wd.receive_json()['type'],'system')
                    wa.send_json({'type':'typing','recipient_id':b,'active':True})
                    self.assertEqual(wa.receive_json()['type'],'typing')
                    self.assertEqual(wb.receive_json()['sender_id'],a)
                    wd.send_json({'type':'ping'});self.assertEqual(wd.receive_json()['type'],'pong')
                    wa.send_json({'type':'typing','recipient_id':b,'active':False})
                    self.assertFalse(wa.receive_json()['active']);self.assertFalse(wb.receive_json()['active'])
                    wd.send_json({'type':'ping'});self.assertEqual(wd.receive_json()['type'],'pong')
                # Upload a valid minimal WAV using the standard library.
                import io, wave
                buf=io.BytesIO()
                with wave.open(buf,'wb') as audio:
                    audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(8000);audio.writeframes(b'\x00\x00'*800)
                wav=buf.getvalue()
                r=c.post('/api/messages/attachment',headers=ah,data={'recipient_id':b},files={'file':('voice.wav',wav,'audio/wav')});self.assertEqual(r.status_code,200,r.text)
                voice=r.json()['attachment'];self.assertEqual(voice['media_type'],'audio/wav');wa.receive_json();wb.receive_json()
                self.assertEqual(c.get('/api/attachments/'+str(voice['id']),headers=bh).content,wav)
                self.assertEqual(c.get('/api/attachments/'+str(voice['id']),headers=dh).status_code,404)
                self.assertEqual(c.get('/api/messages/unread',headers=bh).json(),{'counts':{str(a):1}})
                self.assertEqual(c.post('/api/messages/attachment',headers=ah,files={'file':('bad.wav',b'bad','audio/wav')}).status_code,400)

                r=c.post('/api/messages/attachment',headers=bh,data={'recipient_id':a,'body':'file'},files={'file':('note.txt',b'hello','text/plain')}); self.assertEqual(r.status_code,200,r.text); fid=r.json()['attachment']['id']; wa.receive_json();wb.receive_json()
                self.assertEqual(c.get(f'/api/attachments/{fid}',headers=ah).content,b'hello')
                self.assertEqual(c.get(f'/api/attachments/{fid}',headers=dh).status_code,404)
                self.assertEqual(c.get(f'/api/attachments/{fid}').status_code,401)
                r=c.post('/api/messages',headers=dh,json={'body':'general'}); self.assertEqual(r.status_code,200,r.text); wa.receive_json();wb.receive_json()
                self.assertEqual(c.get('/api/messages',headers=ah).json()[0]['body'],'general')
                wa.send_json({'type':'ping'});self.assertEqual(wa.receive_json()['type'],'pong')
            # More than 100 unread messages retain exact server count, even though the UI caps at 99+.
            from app.main import SessionLocal, Message
            with SessionLocal() as db:
                db.add_all([Message(sender_id=a,recipient_id=b,room='direct',body='bulk') for _ in range(105)]);db.commit()
            self.assertEqual(c.get('/api/messages/unread',headers=bh).json()['counts'][str(a)],106)
            self.assertEqual(c.get('/api/messages/unread',headers=dh).json()['counts'].get(str(a),0),0)
            latest=c.get('/api/messages',headers=bh,params={'recipient_id':a}).json()[-1]['id']
            self.assertEqual(c.post('/api/messages/read',headers=bh,json={'recipient_id':a,'through_id':latest}).status_code,200)
            self.assertEqual(c.get('/api/messages/unread',headers=bh).json()['counts'].get(str(a),0),0)
            self.assertEqual(c.post('/api/messages/read',headers=bh,json={'recipient_id':a,'through_id':mid}).status_code,200)
            self.assertEqual(c.get('/api/messages/unread',headers=bh).json()['counts'].get(str(a),0),0)
            self.assertEqual(c.post('/api/messages/attachment',headers=ah,files={'file':('bad.exe',b'bad','application/octet-stream')}).status_code,400)
            self.assertEqual(c.post('/api/messages/attachment',headers=ah,files={'file':('fake.png',b'bad','image/png')}).status_code,400)
            self.assertEqual(c.post('/api/messages/attachment',headers=ah,files={'file':('large.txt',b'x'*(10*1024*1024+1),'text/plain')}).status_code,400)
            self.assertEqual(c.post('/api/messages',headers=ah,json={'body':'','recipient_id':b}).status_code,400)
            self.assertEqual(c.post('/api/messages',headers=ah,json={'body':'no','recipient_id':99999}).status_code,400)
            self.assertEqual(c.post('/api/admin/users',headers=bh,json={'name':'bad','email':'bad@ppa.local','password':'test12345678'}).status_code,403)
            self.assertEqual(c.post('/api/auth/change-password',headers=bh,json={'current_password':'TestOnlyStaff123!','new_password':'NewTestStaff123!'}).status_code,200)
            login('staff@ppa.local','NewTestStaff123!')
if __name__=='__main__': unittest.main()
