"""V2.5 routing and subscription tests. Mock transport; no external pushes."""
import base64, time, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_messaging import app
from app import main, push
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def b64(value): return base64.urlsafe_b64encode(value).decode().rstrip('=')

class PushTest(unittest.TestCase):
    def test_transport_validation_and_key_stability(self):
        for url in ['http://fcm.googleapis.com/x','https://127.0.0.1/a','https://fcm.googleapis.com.evil.test/a','https://fcm.googleapis.com@evil.test/a','https://evil.test/a','https://fcm.googleapis.com:8080/a','https://user@fcm.googleapis.com/a']:
            self.assertFalse(push.allowed_endpoint(url),url)
        for url in ['https://fcm.googleapis.com/fcm/send/abc','https://updates.push.services.mozilla.com/wpush/v2/abc','https://web.push.apple.com/abc','https://abc.notify.windows.com/w/?token=abc']:
            self.assertTrue(push.allowed_endpoint(url),url)
        with tempfile.TemporaryDirectory() as tmp, patch.object(push,'KEY_PATH',Path(tmp)/'key.pem'):
            key=push.public_key();self.assertEqual(key,push.public_key());self.assertEqual(len(push.decode_key(key)),65)
            self.assertTrue(push.KEY_PATH.exists());self.assertFalse(push.valid_keys({'p256dh':key,'auth':'bad'}))

    def test_delivery_and_revocation(self):
        sent=[]
        def fake(sub,payload,ttl=300):
            sent.append((sub['endpoint'],payload,ttl));return 'accepted'
        with tempfile.TemporaryDirectory() as tmp, patch.object(push,'KEY_PATH',Path(tmp)/'key.pem'), patch.object(push,'transport_available',return_value=True), patch.object(push,'send_webpush',side_effect=fake), TestClient(app) as c:
            def login(name,pw):
                r=c.post('/api/auth/login',json={'email':name+'@ppa.local','password':pw});self.assertEqual(r.status_code,200,r.text);d=r.json();return d['user']['id'],{'Authorization':'Bearer '+d['access_token']}
            a,ah=login('admin','TestOnlyAdmin123!')
            for name in ['push_b','push_c','push_d']:
                r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':name+'@ppa.local','password':'TestOnlyStaff123!'});self.assertEqual(r.status_code,200,r.text)
            b,bh=login('push_b','TestOnlyStaff123!');d,dh=login('push_c','TestOnlyStaff123!');e,eh=login('push_d','TestOnlyStaff123!')
            point=ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
            def subscribe(h,device):
                sub={'endpoint':'https://fcm.googleapis.com/fcm/send/'+device,'keys':{'p256dh':b64(point),'auth':b64(b'x'*16)}}
                r=c.post('/api/push/subscribe',headers=h,json=sub);self.assertEqual(r.status_code,200,r.text);return sub
            sa=subscribe(ah,'admin');sb=subscribe(bh,'b');sd=subscribe(dh,'c');se=subscribe(eh,'d')
            self.assertEqual(c.get('/api/push/config',headers=bh).status_code,200)
            self.assertEqual(c.post('/api/push/subscribe',headers=bh,json={**sb,'endpoint':'https://localhost/a'}).status_code,400)
            self.assertEqual(c.post('/api/push/subscribe',headers=bh,json={**sb,'keys':{}}).status_code,400)
            self.assertEqual(c.post('/api/push/test',headers=dh,json={'endpoint':sb['endpoint']}).status_code,404)
            self.assertEqual(c.post('/api/push/status',headers=dh,json={'endpoint':sb['endpoint']}).json(),{'registered':False})
            r=c.post('/api/push/test',headers=bh,json={'endpoint':sb['endpoint']});self.assertEqual(r.status_code,200,r.text);self.assertEqual(sent[-1][1]['kind'],'test');sent.clear()
            r=c.post('/api/messages',headers=ah,json={'recipient_id':b,'body':'Confidential text'});self.assertEqual(r.status_code,200,r.text);mid=r.json()['id']
            self.assertEqual([x[0] for x in sent],[sb['endpoint']]);self.assertNotIn('Confidential',str(sent));self.assertNotIn('push_b',str(sent));sent.clear()
            c.patch(f'/api/messages/{mid}/edit',headers=ah,json={'body':'edit'});self.assertEqual(sent,[])
            c.post('/api/messages',headers=ah,json={'body':'public'});self.assertEqual(set(x[0] for x in sent),{sb['endpoint'],sd['endpoint'],se['endpoint']});sent.clear()
            r=c.post('/api/messages/attachment',headers=ah,data={'recipient_id':b},files={'file':('secret.txt',b'private','text/plain')});self.assertEqual(r.status_code,200,r.text);self.assertEqual([x[0] for x in sent],[sb['endpoint']]);self.assertNotIn('secret.txt',str(sent));sent.clear()
            r=c.post(f'/api/messages/{mid}/forward',headers=bh,json={'recipient_id':d});self.assertEqual(r.status_code,200,r.text);self.assertEqual([x[0] for x in sent],[sd['endpoint']]);sent.clear()
            r=c.post('/api/groups',headers=ah,json={'name':'Private group','member_ids':[b]});self.assertEqual(r.status_code,200,r.text);gid=r.json()['id']
            r=c.post(f'/api/groups/{gid}/messages',headers=ah,json={'body':'Private group text'});self.assertEqual(r.status_code,200,r.text);self.assertEqual([x[0] for x in sent],[sb['endpoint']]);self.assertEqual(sent[0][1]['kind'],'group');sent.clear()
            r=c.post('/api/calls',headers=ah,json={'recipient_id':b,'kind':'audio','sdp':'v=0'});self.assertEqual(r.status_code,200,r.text);self.assertEqual([x[0] for x in sent],[sb['endpoint']]);self.assertEqual(sent[0][2],60);sent.clear();c.post(f'/api/calls/{r.json()["id"]}/end',headers=ah)
            r=c.post('/api/productivity/tasks',headers=ah,json={'title':'Confidential assignment','assignee_id':b,'due':int(time.time())+3600,'priority':'normal'});self.assertEqual(r.status_code,200,r.text);self.assertEqual([x[0] for x in sent],[sb['endpoint']]);self.assertEqual(sent[0][1]['kind'],'task');self.assertNotIn('Confidential',str(sent));sent.clear()
            c.post('/api/push/unsubscribe',headers=dh,json={'endpoint':sb['endpoint']});self.assertTrue(c.post('/api/push/status',headers=bh,json={'endpoint':sb['endpoint']}).json()['registered'])
            c.post('/api/auth/logout',headers=bh);c.post('/api/messages',headers=ah,json={'recipient_id':b,'body':'after logout'});self.assertEqual(sent,[])
            # Revoked/expired sessions are removed even when user is offline.
            sid=main.decode_token(eh['Authorization'].split()[1])['sid']
            with main.SessionLocal() as db:
                db.get(main.LoginSession,sid).expires=int(time.time())-1;db.commit()
            c.post('/api/messages',headers=ah,json={'recipient_id':e,'body':'expired'});self.assertEqual(sent,[])
            with main.SessionLocal() as db:self.assertIsNone(db.get(main.PushDevice,main.push_id(se['endpoint'])))
            # Browser endpoint expiration removes it; no indefinite stale registrations.
            with patch.object(push,'send_webpush',return_value='expired'):
                c.post('/api/messages',headers=ah,json={'recipient_id':d,'body':'gone'})
            self.assertFalse(c.post('/api/push/status',headers=dh,json={'endpoint':sd['endpoint']}).json()['registered'])
            c.post('/api/push/unsubscribe',headers=ah,json={'endpoint':sa['endpoint']})

if __name__=='__main__':unittest.main()
