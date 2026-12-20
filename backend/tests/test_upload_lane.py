"""Exercise the shared multipart lane on a disposable database and local storage."""
import asyncio
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main


class UploadLaneTest(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        login = self.client.post('/api/auth/login', json={
            'email': os.environ['ADMIN_EMAIL'], 'password': os.environ['ADMIN_PASSWORD']
        }).raise_for_status().json()
        self.headers = {'Authorization': 'Bearer ' + login['access_token']}
        self.enterContext(patch.object(main, 'DB_SLOTS', asyncio.BoundedSemaphore(8)))

    def upload(self, company=False):
        url = '/api/company/files' if company else '/api/messages/attachment'
        return self.client.post(url, headers=self.headers, files={'file': ('test.txt', b'test')})

    def test_shared_lane_and_priority(self):
        started, release = threading.Event(), threading.Event()
        lock = threading.Lock()
        active = peak = 0
        original = main.storage.put

        def slow(*args):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(active, peak)
                if active == 3:
                    started.set()
            try:
                self.assertTrue(release.wait(10))
                return original(*args)
            finally:
                with lock:
                    active -= 1

        with patch.object(main.storage, 'put', slow), ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(self.upload) for _ in range(3)]
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(main.engine.pool.checkedout(), 0)
                with patch.object(main, 'UPLOAD_WAIT', 0.05):
                    self.assertEqual(self.upload(company=True).status_code, 503)
                for path in ['/api/messages/unread', '/api/calls/incoming', '/api/field/me/radius']:
                    self.assertEqual(self.client.get(path, headers=self.headers).status_code, 200)
                jobs.append(pool.submit(self.upload, True))
            finally:
                release.set()
            for job in jobs:
                self.assertEqual(job.result().status_code, 200)
        self.assertEqual(peak, 3)
        self.assertEqual(app.state.upload_pending, 0)

    def test_revoke_during_storage(self):
        original = main.storage.put
        paths = []
        def revoke(root, key, data):
            original(root, key, data)
            paths.append(root / key)
            self.client.post('/api/auth/logout', headers=self.headers).raise_for_status()

        with patch.object(main.storage, 'put', revoke):
            self.assertEqual(self.upload().status_code, 401)
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())
        self.assertEqual(app.state.upload_pending, 0)
