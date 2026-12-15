import base64
import hashlib
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from test_messaging import app

ACCESS = "/api/field/me/radar-access"
DEMO = "/api/admin/field/ppa-tanjung/demo"


class RadarTests(unittest.TestCase):
    def test_configured_demo_admin(self):
        from app import radar
        digest = hashlib.sha256(b"site-admin@example.test").hexdigest()
        account = SimpleNamespace(role="admin", id=2, email=" Site-Admin@example.test ")
        with patch.dict(os.environ), patch.object(radar, "DEMO_ADMIN_EMAIL_HASH", digest):
            os.environ.pop("PPA_TANJUNG_RADAR_ADMIN_IDS", None)
            self.assertTrue(radar.has_access(account))
            account.role = "staff"
            self.assertFalse(radar.has_access(account))
            account.role = "admin"
            os.environ["PPA_TANJUNG_RADAR_ADMIN_IDS"] = ""
            self.assertFalse(radar.has_access(account))

    def test_site_authorization_and_demo_map(self):
        with TestClient(app) as client:
            self.assertEqual(client.get(DEMO).status_code, 401)
            self.assertEqual(client.get(ACCESS).status_code, 401)

            def login(email, password):
                result = client.post("/api/auth/login", json={"email": email, "password": password})
                self.assertEqual(result.status_code, 200)
                data = result.json()
                return data["user"]["id"], {"Authorization": "Bearer " + data["access_token"]}

            uid, admin = login("admin@ppa.local", "TestOnlyAdmin123!")
            with patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=""):
                self.assertEqual(client.get(DEMO, headers=admin).status_code, 403)
                self.assertEqual(client.get(ACCESS, headers=admin).json()["sites"], [])
            email, password = "radar-test@ppa.local", "DemoOnlyTest123!"
            result = client.post("/api/admin/users", headers=admin, json={
                "name": "Radar test", "email": email, "password": password, "role": "staff"})
            self.assertEqual(result.status_code, 200)
            staff_id, staff = login(email, password)
            with patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=f"{uid}, {staff_id}"):
                self.assertEqual(client.get(DEMO, headers=staff).status_code, 403)
                self.assertEqual(client.get(ACCESS, headers=staff).json()["sites"], [])
                self.assertEqual(client.get(ACCESS, headers=admin).json()["sites"], ["ppa-tanjung"])
                self.assertEqual(client.get(DEMO.replace("ppa-tanjung", "other"), headers=admin).status_code, 403)
                response = client.get(DEMO, headers=admin)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.headers["Cache-Control"])
                data = response.json()
                self.assertEqual(data["mode"], "DEMO")
                svg = ElementTree.fromstring(base64.b64decode(data["map"].split(",")[1]))
                ids = {element.get("id") for element in svg.iter()}
                for row, count in [("rear", 4), ("front", 5)]:
                    self.assertTrue(all(f"mess-{row}-{i}" in ids for i in range(1, count+1)))
                self.assertTrue(all("Demo" in person["name"] for person in data["people"]))
