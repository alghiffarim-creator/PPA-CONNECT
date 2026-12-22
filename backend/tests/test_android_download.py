import hashlib
import unittest

from fastapi.testclient import TestClient
from test_messaging import app
from app import main


class AndroidDownload(unittest.TestCase):
    def test_staff_without_shift(self):
        path = '/api/downloads/PPA-Radar-V10.4-Android.apk'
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
                self.assertIn('attachment; filename="PPA-Radar-V10.4-Android.apk"', response.headers['content-disposition'])
                self.assertEqual(hashlib.sha256(response.content).hexdigest(),
                                 '9faea18bda455ee6e7be879dd3a7eb03aa225163f7e04b7cbed138a2784c7487')
                part = client.get(path, headers={'Range': 'bytes=0-15'})
                self.assertEqual(part.status_code, 206)
                self.assertEqual(part.content, response.content[:16])
                client.post('/api/auth/logout', headers=headers).raise_for_status()
                self.assertEqual(client.get(path).status_code, 401)
            finally:
                db.query(main.LoginSession).filter_by(user_id=user.id).delete()
                db.delete(user)
                db.commit()
