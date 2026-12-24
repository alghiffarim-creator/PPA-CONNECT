import io
import time
import unittest
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m, cloud_backup as backup


class FieldAccessTests(unittest.TestCase):
    def setUp(self):
        origin = 'https://testserver'
        self.web = self.enterContext(TestClient(app,base_url=origin,headers={'Origin':origin,'X-PPA-Client':'web'}))
        self.native = TestClient(app,base_url=origin)
        self.addCleanup(self.native.close)
        self.enterContext(patch.object(m.cloud,'CLOUD',True))
        self.enterContext(patch.object(m.cloud,'public_hosts',return_value={'testserver'}))
        self.identity = dict(email='admin@ppa.local',password='TestOnlyAdmin123!')
        self.route = '/api/auth/login'

    def test_enrollment_only(self):
        info = self.web.post(self.route,json={**self.identity,'browser':True}).raise_for_status().json()
        self.assertTrue(info['enrollment_required'])
        self.assertEqual(info['options']['authenticatorSelection']['userVerification'],'required')
        for path in ('/api/auth/me','/api/messages','/api/admin/accounts','/api/field/me/radius'):
            self.assertEqual(self.web.get(path).status_code,401)
        self.assertEqual(self.web.post('/api/security/field-code').status_code,401)
        self.assertEqual(self.native.post(self.route,json=self.identity).status_code,428)
        with m.SessionLocal() as db:
            uid=info['uid']
            self.assertFalse(m.valid_session(db,uid,m.decode_token(self.web.cookies[m.ent.COOKIE])['sid']))

    def test_paired_session(self):
        with m.SessionLocal() as db:
            user=db.query(m.User).filter_by(email=self.identity['email']).one()
            sid=m.secrets.token_hex(24)
            db.add(m.LoginSession(id=sid,user_id=user.id,created=int(time.time()),expires=int(time.time())+600,device='test'))
            db.commit()
            self.web.cookies.set(m.ent.COOKIE,m.make_token(user,sid,verified=True))
        code=self.web.post('/api/security/field-code').raise_for_status().json()['code']
        body={**self.identity,'otp':code}
        token=self.native.post(self.route,json=body).raise_for_status().json()['access_token']
        h={'Authorization':'Bearer '+token}
        self.assertEqual(self.native.get('/api/field/me/radius',headers=h).status_code,200)
        for path in ('/api/messages','/api/security/status','/api/admin/accounts'):
            self.assertEqual(self.native.get(path,headers=h).status_code,403)
        self.assertEqual(self.native.post(self.route,json=body).status_code,401)
        self.assertEqual(self.native.post('/api/auth/logout',headers=h).status_code,200)
        self.assertEqual(self.native.get('/api/field/me/radius',headers=h).status_code,401)

    def test_ciphertext_only_replica(self):
        cipher=Fernet(Fernet.generate_key())
        def store():
            objects={}
            client=Mock()
            client.put_object.side_effect=lambda **kw:objects.update({kw['Key']:kw['Body']})
            client.get_object.side_effect=lambda **kw:{'Body':io.BytesIO(objects[kw['Key']])}
            client.get_paginator.return_value.paginate.return_value=[]
            return backup.Archive(client,cipher),objects
        source,primary=store()
        dest,mirror=store()
        name=backup.INDEX+'test'
        index=dict(name=name,db=[source.part(b'PGDMP-private')],files={})
        source.put(name,cipher.encrypt(backup.json.dumps(index).encode()))
        with patch.object(backup,'verify_dump',side_effect=lambda parts:list(parts)):
            backup.replicate(source,dest,name,0)
        self.assertEqual(primary,mirror)
        self.assertFalse(any(b'PGDMP-private' in blob for blob in mirror.values()))
