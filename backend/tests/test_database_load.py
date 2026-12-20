"""Regression checks on the disposable test database only."""
import asyncio
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from test_messaging import app
from app import main


class AdmissionTest(unittest.IsolatedAsyncioTestCase):
    async def test_queue_timeout_and_release(self):
        slots = asyncio.BoundedSemaphore(1)
        with patch.object(main, 'DB_SLOTS', slots), patch.object(main, 'DB_WAIT', 0.05):
            first = main.db_session()
            await anext(first)
            with self.assertRaises(HTTPException) as err:
                await anext(main.db_session())
            self.assertEqual(err.exception.status_code, 503)
            self.assertIn('Retry-After', err.exception.headers)
            await first.aclose()
            self.assertFalse(slots.locked())


class DatabaseLoadTest(unittest.TestCase):
    def test_chat_page_and_concurrent_reads(self):
        with TestClient(app) as client:
            login = client.post('/api/auth/login', json={
                'email':os.environ['ADMIN_EMAIL'], 'password':os.environ['ADMIN_PASSWORD']}).json()
            uid = login['user']['id']
            headers = {'Authorization':'Bearer ' + login['access_token']}
            # Synthetic peer for the history query. Keep other conversations untouched.
            peer = 80000001
            with main.SessionLocal() as db:
                db.add_all([main.Message(sender_id=peer, recipient_id=uid, body=str(i)) for i in range(100)])
                db.commit()
            path = '/api/messages?recipient_id=' + str(peer)
            statements = []
            def count(*args):
                statements.append(1)
            event.listen(main.engine, 'before_cursor_execute', count)
            try:
                response = client.get(path, headers=headers)
            finally:
                event.remove(main.engine, 'before_cursor_execute', count)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(response.json()), 100)
            self.assertTrue(all(m['receipt']=='delivered' for m in response.json()))
            self.assertLessEqual(len(statements), 15)
            paths = [path, '/api/messages/unread', '/api/chat/pin', '/api/admin/field/ppa-tanjung/overview']
            with patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=str(uid)), \
                    patch.object(main, 'DB_SLOTS', asyncio.BoundedSemaphore(3)), \
                    ThreadPoolExecutor(max_workers=12) as workers:
                results = list(workers.map(lambda url: client.get(url, headers=headers).status_code, paths * 12))
            self.assertEqual(results, [200]*48)
            self.assertEqual(main.engine.pool.checkedout(), 0)
            with main.SessionLocal() as db:
                mids = db.query(main.Message.id).filter_by(sender_id=peer, recipient_id=uid)
                db.query(main.DeliveryReceipt).filter(main.DeliveryReceipt.message_id.in_(mids)).delete(synchronize_session=False)
                db.query(main.Message).filter_by(sender_id=peer, recipient_id=uid).delete()
                db.commit()
