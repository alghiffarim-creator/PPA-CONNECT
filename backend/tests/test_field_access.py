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

        self.enterContext(patch.object(m, "login_accounts", type(m.login_accounts)()))

    def test_web_requires_email(self):
        result = self.web.post(self.route,json={**self.identity,'browser':True})
        self.assertEqual(result.status_code,428)
        self.assertNotIn(m.ent.COOKIE,self.web.cookies)
        for path in ('/api/auth/me','/api/messages','/api/admin/accounts','/api/field/me/radius'):
            self.assertEqual(self.web.get(path).status_code,401)
        self.assertEqual(self.web.post(self.route,json=self.identity).status_code,400)

    def test_password_only_radar(self):
        self.assertEqual(self.native.post(self.route,json=dict(self.identity,password="wrong")).status_code,401)
        payload=self.native.post(self.route,json=self.identity).raise_for_status().json()
        self.assertNotIn("user",payload)
        token=payload["access_token"]
        self.assertFalse(m.decode_token(token).get("verified"))
        h={"Authorization":"Bearer "+token}
        self.assertEqual(self.native.get("/api/field/me/radius",headers=h).status_code,200)
        for path in ("/api/messages","/api/security/status","/api/admin/accounts",
                     "/api/field/me/radar-access","/api/auth/me","/api/users"):
            self.assertEqual(self.native.get(path,headers=h).status_code,403,path)
        self.assertEqual(self.native.post("/api/security/email/send",headers=h,
            json={"password":self.identity["password"],"action":"password_change"}).status_code,403)
        self.assertEqual(self.native.post("/api/auth/logout",headers=h).status_code,200)
        self.assertEqual(self.native.get("/api/field/me/radius",headers=h).status_code,401)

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

