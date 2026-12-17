import os
import unittest
from unittest.mock import patch
from base64 import b64decode
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from test_messaging import app

PLAN = '/api/admin/field/wara-preview/plan'
ACCESS = '/api/field/me/radar-access'


class WaraTest(unittest.TestCase):
    def test_grants_are_independent_and_revocable(self):
        with TestClient(app) as client, patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=""):
            self.assertEqual(client.get(PLAN).status_code, 401)

            def login(email, password):
                result = client.post('/api/auth/login', json=dict(email=email, password=password)).json()
                return str(result['user']['id']), {'Authorization': 'Bearer '+result['access_token']}

            uid, admin = login('admin@ppa.local', os.environ['ADMIN_PASSWORD'])
            os.environ.pop('PPA_WARA_PREVIEW_ADMIN_IDS', None)
            os.environ['PPA_TANJUNG_RADAR_ADMIN_IDS'] = uid
            self.assertEqual(client.get(PLAN, headers=admin).status_code, 403)
            with patch.dict(os.environ, PPA_WARA_DEMO_OWNER="1", PPA_WARA_REFERENCE="0,0"):
                self.assertEqual(client.get(PLAN, headers=admin).status_code, 403)
                import hashlib
                with patch("app.radar.RADAR_ADMIN_EMAIL_HASH", hashlib.sha256(b"admin@ppa.local").hexdigest()):
                    self.assertEqual(client.get(PLAN, headers=admin).json()["projection"]["referenceLatLon"], [0,0])
            os.environ['PPA_TANJUNG_RADAR_ADMIN_IDS'] = ''
            os.environ['PPA_WARA_PREVIEW_ADMIN_IDS'] = uid
            self.assertEqual(client.get(ACCESS, headers=admin).json()['sites'], ['wara-preview'])
            self.assertEqual(client.get('/api/admin/field/ppa-tanjung/overview', headers=admin).status_code, 403)
            result = client.get(PLAN, headers=admin)
            self.assertEqual(result.status_code, 200)
            self.assertIn('no-store', result.headers['cache-control'])
            data = result.json()
            self.assertTrue(data['demo'])
            self.assertNotIn('people', data)
            self.assertEqual(len(data['fence']), 20)
            svg = ElementTree.fromstring(b64decode(data['map'].split(',')[1]))
            self.assertEqual(svg.attrib['viewBox'], '120 10 680 790')
            os.environ['PPA_WARA_PREVIEW_ADMIN_IDS'] = ''
            self.assertEqual(client.get(PLAN, headers=admin).status_code, 403)
            email, password = 'wara-staff@ppa.local', 'OnlyForTest471!'
            client.post('/api/admin/users', headers=admin,
                        json=dict(name='Wara test', email=email, password=password, role='staff')).raise_for_status()
            sid, staff = login(email, password)
            os.environ['PPA_WARA_PREVIEW_ADMIN_IDS'] = sid
            self.assertEqual(client.get(PLAN, headers=staff).status_code, 403)
            self.assertEqual(client.get(ACCESS, headers=staff).json()['sites'], [])
