"""Disposable authenticated calls. No public STUN/TURN dependency."""
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from test_messaging import app
from app.calls import CallLink, CallSeat
from app.main import SessionLocal, CallRecord


class SignalingTest(unittest.TestCase):
    def setUp(self):
        self.c = self.enterContext(TestClient(app))

        def login(name, password):
            r = self.c.post('/api/auth/login', json=dict(email=name+'@ppa.local', password=password))
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()['user']['id'], {'Authorization': 'Bearer '+r.json()['access_token']}

        self.a, self.ah = login('admin', 'TestOnlyAdmin123!')
        for n in ('callee', 'observer'):
            name = n + self._testMethodName
            r = self.c.post('/api/admin/users', headers=self.ah, json=dict(
                name=n, email=name+'@ppa.local', password='TestOnlyStaff123!'))
            self.assertEqual(r.status_code, 200, r.text)
            if n == 'callee':
                self.b, self.bh = login(name, 'TestOnlyStaff123!')
            else:
                _, self.oh = login(name, 'TestOnlyStaff123!')
        self.offer = dict(kind='audio', recipient_id=self.b, sdp='v=0\r\n', endpoint='a'*32)
        self.answer = dict(sdp='v=0\r\n', endpoint='b'*32)
        self.id = self.c.post('/api/calls', headers=self.ah, json=self.offer).json()['id']
        self.path = f'/api/calls/{self.id}'
        self.addCleanup(self.c.post, self.path+'/end', headers=self.ah, json={'endpoint': 'a'*32})

    def sync(self, who, code=200, **extra):
        data = dict(endpoint=who*32, revision=1, media='off')
        data.update(extra)
        r = self.c.post(self.path+'/exchange', headers=getattr(self, who+'h'), json=data)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def test_trickle(self):
        self.assertEqual(self.c.post('/api/calls', headers=self.ah, json=self.offer).json()['id'], self.id)
        self.assertIsNone(self.c.get('/api/calls/incoming', headers=self.oh).json())
        self.assertNotIn('offer', self.c.get('/api/calls/incoming', headers=self.bh).json())
        self.assertEqual(self.c.post(self.path+'/exchange', json={}).status_code, 401)
        self.sync('o', 404, endpoint='d'*32)
        self.sync('b', 409)
        self.assertEqual(self.c.post(self.path+'/sync', headers=self.bh, json={}).status_code, 409)
        self.sync('a', 422, candidates=[{'candidate':'bad'}])
        cand = dict(candidate='candidate:1 1 udp 1 192.0.2.1 4000 typ host', sdpMid='0')
        for _ in range(2):
            self.sync('a', candidates=[cand])
            self.assertEqual(self.c.post(self.path+'/accept', headers=self.bh, json=self.answer).status_code, 200)
        self.assertEqual(self.sync('b', restart=True)['candidates'], [cand])
        self.assertTrue(self.sync('a')['restart'])
        self.assertEqual(self.sync('b', offset=1)['candidates'], [])
        self.sync('b', 409, revision=2, sdp='v=0')
        self.sync('a', 409, revision=3, sdp='v=0')
        for _ in range(2):
            self.sync('a', revision=2, sdp='v=0\r\na=ice-ufrag:new', relay=True)
        stale = self.sync('b', candidates=[cand])
        self.assertEqual(stale['revision'], 2)
        self.assertTrue(stale['relay'])
        self.assertEqual(stale['candidates'], [])
        self.sync('b', revision=2, sdp='v=0', media='camera')
        response = self.sync('a', revision=2, need_sdp=True)
        self.assertEqual(response['sdp'], 'v=0')
        self.assertEqual(response['kind'], 'video')
        self.assertEqual(response['candidates'], [])

    def test_race(self):
        def accept(key):
            return self.c.post(self.path+'/accept', headers=self.bh, json=dict(self.answer, endpoint=key*32)).status_code
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(accept, 'bc'))
        self.assertEqual(sorted(results), [200, 409])
        losing_key = 'bc'[results.index(409)]*32
        self.sync('b', 409, endpoint=losing_key)
        self.assertEqual(self.c.post(self.path+'/end', headers=self.bh, json={'endpoint':losing_key}).status_code, 409)
        with SessionLocal() as db:
            db.get(CallSeat, self.b).last_seen = int(time.time())-80
            db.commit()
        self.assertEqual(self.sync('a')['state'], 'ended')
        with SessionLocal() as db:
            self.assertIsNone(db.get(CallLink, self.id))
            c = db.get(CallRecord, self.id)
            self.assertIsNone(c.offer)
            self.assertIsNone(c.answer)
