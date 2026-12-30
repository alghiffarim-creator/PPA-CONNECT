import hashlib
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main


class AndroidDownload(unittest.TestCase):
    def test_staff_without_shift(self):
        path = '/api/downloads/PPA-Radar-V10.7-Android.apk'
        with TestClient(app, base_url='https://testserver') as client, main.SessionLocal() as db:
            self.assertEqual(client.get(path).status_code, 401)
            password = 'TestOnlyStaff123!'
            user = main.User(email='download@example.invalid', name='Test',
                             password_hash=main.hash_password(password), role='staff')
            db.add(user)
            db.commit()
            headers = {'X-PPA-Client': 'web'}
            try:
                client.post('/api/auth/login', headers=headers, json={
                    'email': user.email, 'password': password, 'browser': True
                }).raise_for_status()
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['content-type'], 'application/vnd.android.package-archive')
                self.assertIn('attachment; filename="PPA-Radar-V10.7-Android.apk"', response.headers['content-disposition'])
                self.assertEqual(hashlib.sha256(response.content).hexdigest(),
                                 '7746837f8371c1157cd0d01305cfda1e098f1cd8c31160d648d7f44115b2faf0')
                self.assertEqual(response.headers['x-checksum-sha256'], hashlib.sha256(response.content).hexdigest())
                with patch.object(main, 'RADAR_APK_SHA256', '0'*64):
                    self.assertEqual(client.get(path).status_code, 503)
                part = client.get(path, headers={'Range': 'bytes=0-15'})
                self.assertEqual(part.status_code, 206)
                self.assertEqual(part.content, response.content[:16])
                client.post('/api/auth/logout', headers=headers).raise_for_status()
                self.assertEqual(client.get(path).status_code, 401)
            finally:
                db.query(main.LoginSession).filter_by(user_id=user.id).delete()
                db.delete(user)
                db.commit()
