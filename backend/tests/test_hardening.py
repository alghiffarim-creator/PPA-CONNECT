import base64
import hashlib
import os
import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main as m


class Hardening(unittest.TestCase):
    def test_password_compatibility_and_audit(self):
        salt = secrets.token_bytes(16)
        password = secrets.token_urlsafe(20)
        email = secrets.token_hex(10) + '@ppa.local'
        old = 'pbkdf2_sha256$600000$' + base64.b64encode(
            salt + hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 600000)).decode()
        with TestClient(app) as c:
            with m.SessionLocal() as db:
                u = m.User(name='Old', email=email, password_hash=old, role='staff')
                db.add(u)
                db.commit()
                uid = u.id
            def login(pw):
                return c.post('/api/auth/login',json={'email':email,'password':pw})
            self.assertEqual(login('unrelated').status_code,401)
            with m.SessionLocal() as db:
                self.assertEqual(db.get(m.User,uid).password_hash,old)
            with patch.dict(os.environ, PPA_REHASH_ON_LOGIN='0'):
                self.assertEqual(login(password).status_code,200)
            with m.SessionLocal() as db:
                self.assertEqual(db.get(m.User,uid).password_hash,old)
            r = login(password)
            self.assertEqual(r.status_code,200)
            with m.SessionLocal() as db:
                value = db.get(m.User,uid).password_hash
                self.assertTrue(value.startswith('$argon2id$'))
                self.assertFalse(m.verify_password(password, value.replace('65536','99999999')))
                self.assertFalse(m.verify_password('invalid', value))
                events = db.query(m.AuditEvent).filter_by(actor_id=uid).all()
                self.assertEqual(sum(e.action=='password_hash_upgrade' for e in events),1)
                self.assertTrue(all(password not in e.target and password not in e.action for e in events))
            h={'Authorization':'Bearer '+r.json()['access_token']}
            with patch.dict(os.environ, PPA_SEALED_CHAT='0'):
                self.assertEqual(c.get('/api/sealed/directory?room=g1',headers=h).status_code,404)
            with patch.dict(os.environ, PPA_SEALED_CHAT='1'):
                res=c.post('/api/sealed/send', headers=h, json={'body':password})
                self.assertEqual(res.status_code,422)
                self.assertNotIn(password,res.text)
                self.assertEqual(c.get('/api/sealed/directory?room=d999991_999992',headers=h).status_code,403)
                self.assertEqual(c.get('/api/sealed/directory?room=g1%27',headers=h).status_code,400)

    def test_no_validation_echo_or_cross_site_writes(self):
        with TestClient(app) as c:
            payload={'email':'a','password':{'value':'test_private_value'}}
            r=c.post('/api/auth/login',json=payload)
            self.assertEqual(r.status_code,422)
            self.assertNotIn('test_private_value',r.text)
            self.assertEqual(r.headers['cross-origin-resource-policy'],'same-origin')
            self.assertEqual(c.post('/api/auth/login',json=payload,headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
