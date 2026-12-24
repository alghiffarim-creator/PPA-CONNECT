"""V2.4 regression checks; disposable test database only."""
import unittest, sqlite3, tempfile
from contextlib import closing
from pathlib import Path
from test_messaging import app
from provisioned import TestClient

class PremiumTest(unittest.TestCase):
    def test_message_profile_sessions(self):
        with TestClient(app) as c:
            def login(email,pw):
                r=c.post('/api/auth/login',json={'email':email,'password':pw});self.assertEqual(r.status_code,200,r.text);d=r.json();return d['user']['id'],{'Authorization':'Bearer '+d['access_token']}
            a,ah=login('admin@ppa.local','TestOnlyAdmin123!')
            for name in ['prem_b','prem_c']:
                r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':name+'@ppa.local','password':'TestOnlyStaff123!'});self.assertEqual(r.status_code,200,r.text)
            b,bh=login('prem_b@ppa.local','TestOnlyStaff123!');d,dh=login('prem_c@ppa.local','TestOnlyStaff123!')
            # Delivery must be specific to the recipient/message; read is explicit.
            r=c.post('/api/messages',headers=ah,json={'body':'premium original','recipient_id':b});self.assertEqual(r.status_code,200,r.text);m=r.json();mid=m['id'];url=f'/api/messages/{mid}'
            self.assertEqual(m['receipt'],'sent')
            self.assertEqual(c.get('/api/messages',headers=ah,params={'recipient_id':b}).json()[-1]['receipt'],'sent')
            self.assertEqual(c.get('/api/messages',headers=dh,params={'recipient_id':a}).json(),[])
            c.get('/api/messages',headers=bh,params={'recipient_id':a})
            self.assertEqual(c.get('/api/messages',headers=ah,params={'recipient_id':b}).json()[-1]['receipt'],'delivered')
            c.post('/api/messages/read',headers=bh,json={'recipient_id':a,'through_id':mid})
            self.assertEqual(c.get('/api/messages',headers=ah,params={'recipient_id':b}).json()[-1]['receipt'],'read')
            # Reply scope, edit ownership, and reaction privacy.
            self.assertEqual(c.post('/api/messages',headers=dh,json={'body':'spy','recipient_id':a,'reply_id':mid}).status_code,404)
            r=c.post('/api/messages',headers=bh,json={'body':'reply','recipient_id':a,'reply_id':mid});self.assertEqual(r.status_code,200,r.text);rid=r.json()['id'];self.assertEqual(r.json()['reply']['body'],'premium original')
            self.assertEqual(c.patch(url+'/edit',headers=bh,json={'body':'bad'}).status_code,403)
            self.assertEqual(c.patch(url+'/edit',headers=dh,json={'body':'bad'}).status_code,404)
            r=c.patch(url+'/edit',headers=ah,json={'body':'edited text'});self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['edited'])
            self.assertEqual(c.put(url+'/reaction',headers=dh,json={'emoji':'👍'}).status_code,404)
            r=c.put(url+'/reaction',headers=bh,json={'emoji':'👍'});self.assertEqual(r.json()['reactions'],[{'user_id':b,'emoji':'👍'}])
            self.assertEqual(c.put(url+'/reaction',headers=bh,json={'emoji':'👍'}).json()['reactions'],[])
            self.assertEqual(c.put('/api/chat/pin',headers=bh,json={'recipient_id':a,'message_id':mid}).json()['message']['id'],mid)
            self.assertIsNone(c.get('/api/chat/pin',headers=ah,params={'recipient_id':b}).json()['message'])
            self.assertEqual(c.put('/api/chat/pin',headers=dh,json={'recipient_id':a,'message_id':mid}).status_code,404)
            self.assertEqual(c.post(url+'/forward',headers=dh,json={'recipient_id':a}).status_code,404)
            r=c.post(url+'/forward',headers=bh,json={'recipient_id':d});self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['forwarded']);self.assertEqual(r.json()['body'],'edited text')
            self.assertEqual(c.delete(url,headers=bh).status_code,403)
            self.assertEqual(c.delete(url,headers=ah).status_code,200)
            history=c.get('/api/messages',headers=bh,params={'recipient_id':a}).json();self.assertTrue(next(m for m in history if m['id']==mid)['deleted']);self.assertEqual(next(m for m in history if m['id']==rid)['reply']['body'],'Pesan dihapus')
            self.assertIsNone(c.get('/api/chat/pin',headers=bh,params={'recipient_id':a}).json()['message'])
            # Forwarding an authorized attachment creates another access-scoped reference.
            r=c.post('/api/messages/attachment',headers=ah,data={'recipient_id':b},files={'file':('premium.txt',b'hello','text/plain')});self.assertEqual(r.status_code,200,r.text);original=r.json();path=f"/api/messages/{original['id']}"
            r=c.post(path+'/forward',headers=bh,json={'recipient_id':d});self.assertEqual(r.status_code,200,r.text);new=r.json()['attachment']['id']
            self.assertEqual(c.get('/api/attachments/'+str(new),headers=dh).content,b'hello');self.assertEqual(c.get('/api/attachments/'+str(new),headers=ah).status_code,404)
            c.delete(path,headers=ah);self.assertEqual(c.get('/api/attachments/'+str(original['attachment']['id']),headers=bh).status_code,404);self.assertEqual(c.get('/api/attachments/'+str(new),headers=dh).content,b'hello')
            # Valid tiny PNG, profile and presence. No profile cover in the directory.
            png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aKioAAAAASUVORK5CYII='
            self.assertEqual(c.put('/api/profile',headers=bh,json={'status':'On duty','avatar':png,'cover':png}).status_code,200)
            self.assertEqual(c.put('/api/profile',headers=bh,json={'status':'x','avatar':'data:image/svg+xml;base64,AAAA'}).status_code,400)
            self.assertEqual(c.get('/api/profile',headers=bh).json()['cover'],png)
            with c.websocket_connect('/ws') as wb:
                wb.send_json({'token':bh['Authorization'].split()[1]});self.assertEqual(wb.receive_json()['type'],'system')
                peer=next(u for u in c.get('/api/users',headers=ah).json() if u['id']==b);self.assertTrue(peer['online']);self.assertEqual(peer['status'],'On duty');self.assertNotIn('cover',peer)
            # Incoming calls record decline/missed outcome separately from state.
            r=c.post('/api/calls',headers=ah,json={'recipient_id':b,'kind':'audio','sdp':'v=0\r\n'});self.assertEqual(r.status_code,200,r.text);call=r.json()['id'];c.post(f'/api/calls/{call}/end',headers=bh);self.assertEqual(c.get(f'/api/calls/{call}',headers=ah).json()['outcome'],'declined')
            # Admin access, revocation, and SQLite backup.
            for endpoint in ['/api/admin/accounts','/api/admin/sessions','/api/admin/audit','/api/admin/backup']:
                self.assertEqual(c.get(endpoint,headers=bh).status_code,403)
            r=c.put(f'/api/admin/accounts/{b}',headers=ah,json={'name':'Renamed','department':'IT','role':'department_admin','active':True});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['role'],'department_admin')
            self.assertEqual(c.get('/api/admin/backup',headers=ah).status_code,410)
            from app.enterprise import decrypt_backup, BACKUP_MAGIC
            phrase='TestOnlyBackupPhrase42!'
            r=c.post('/api/admin/backup',headers=ah,json={'password':'TestOnlyAdmin123!','passphrase':phrase});self.assertEqual(r.status_code,200,r.text[:100]);self.assertTrue(r.content.startswith(BACKUP_MAGIC))
            with tempfile.TemporaryDirectory() as t:
                f=Path(t)/'snapshot.db';f.write_bytes(decrypt_backup(r.content,phrase))
                with closing(sqlite3.connect(f)) as db:self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            # V2.6 revokes old sessions when role/department changes.
            self.assertEqual(c.get('/api/auth/me',headers=bh).status_code,401)
            b,bh=login('prem_b@ppa.local','TestOnlyStaff123!')
            sessions=c.get('/api/admin/sessions',headers=ah).json();sid=next(s['id'] for s in sessions if s['user_id']==b);self.assertEqual(c.delete('/api/admin/sessions/'+sid,headers=ah).status_code,200);self.assertEqual(c.get('/api/auth/me',headers=bh).status_code,401)
            b,bh=login('prem_b@ppa.local','TestOnlyStaff123!');self.assertEqual(c.post(f'/api/admin/accounts/{b}/reset-password',headers=ah,json={'password':'PremiumReset123!'}).status_code,200);self.assertEqual(c.get('/api/auth/me',headers=bh).status_code,401)
            credentials = dict(email='prem_b@ppa.local',password='PremiumReset123!')
            self.assertEqual(c.post('/api/auth/login',json=credentials).status_code,409)
            changed = c.post('/api/auth/login',json=dict(credentials,new_password='PremiumNew1234!'))
            bh={'Authorization':'Bearer '+changed.json()['access_token']}
            self.assertEqual(c.post('/api/auth/logout',headers=bh).status_code,200);self.assertEqual(c.get('/api/auth/me',headers=bh).status_code,401)
            self.assertIn('password_reset',[x['action'] for x in c.get('/api/admin/audit',headers=ah).json()])
