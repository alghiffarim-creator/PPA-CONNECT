import base64
import time
from datetime import datetime, timedelta
import hashlib
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from test_messaging import app

ACCESS = "/api/field/me/radar-access"
OVERVIEW = "/api/admin/field/ppa-tanjung/overview"


class RadarTests(unittest.TestCase):
    def test_configured_site_admin(self):
        from app import radar
        digest = hashlib.sha256(b"site-admin@example.test").hexdigest()
        account = SimpleNamespace(role="admin", id=2, email=" Site-Admin@example.test ")
        with patch.dict(os.environ), patch.object(radar, "RADAR_ADMIN_EMAIL_HASH", digest):
            os.environ.pop("PPA_TANJUNG_RADAR_ADMIN_IDS", None)
            self.assertTrue(radar.has_access(account))
            account.role = "staff"
            self.assertFalse(radar.has_access(account))
            account.role = "admin"
            os.environ["PPA_TANJUNG_RADAR_ADMIN_IDS"] = ""
            self.assertFalse(radar.has_access(account))

    def test_site_authorization_and_site_map(self):
        with TestClient(app) as client:
            self.assertEqual(client.get(OVERVIEW).status_code, 401)
            self.assertEqual(client.get(ACCESS).status_code, 401)

            def login(email, password):
                result = client.post("/api/auth/login", json={"email": email, "password": password})
                self.assertEqual(result.status_code, 200)
                data = result.json()
                return data["user"]["id"], {"Authorization": "Bearer " + data["access_token"]}

            uid, admin = login("admin@ppa.local", "TestOnlyAdmin123!")
            with patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=""):
                self.assertEqual(client.get(OVERVIEW, headers=admin).status_code, 403)
                self.assertEqual(client.get(ACCESS, headers=admin).json()["sites"], [])
            email, password = "radar-test@ppa.local", "DemoOnlyTest123!"
            result = client.post("/api/admin/users", headers=admin, json={
                "name": "Radar test", "email": email, "password": password, "role": "staff"})
            self.assertEqual(result.status_code, 200)
            staff_id, staff = login(email, password)
            with patch.dict(os.environ, PPA_TANJUNG_RADAR_ADMIN_IDS=f"{uid}, {staff_id}"):
                self.assertEqual(client.get(OVERVIEW, headers=staff).status_code, 403)
                self.assertEqual(client.get(ACCESS, headers=staff).json()["sites"], [])
                self.assertEqual(client.get(ACCESS, headers=admin).json()["sites"], ["ppa-tanjung"])
                self.assertEqual(client.get(OVERVIEW.replace("ppa-tanjung", "other"), headers=admin).status_code, 403)
                response = client.get(OVERVIEW, headers=admin)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.headers["Cache-Control"])
                data = response.json()
                self.assertEqual(data["people"], [])
                svg = ElementTree.fromstring(base64.b64decode(data["map"].split(",")[1]))
                ids = {element.get("id") for element in svg.iter()}
                for row, count in [("rear", 4), ("front", 5)]:
                    self.assertTrue(all(f"mess-{row}-{i}" in ids for i in range(1, count+1)))
                from app import radar
                shifts = OVERVIEW.replace("overview", "shifts")
                tomorrow = datetime.now(radar.WITA).date() + timedelta(days=1)
                day = tomorrow.isoformat()
                entry = dict(day=day, user_id=staff_id, start="07:00", end="16:50", assignment="Inspeksi")
                self.assertEqual(client.post(shifts, headers=staff, json=entry).status_code, 403)
                self.assertEqual(client.post(shifts.replace("ppa-tanjung", "other"), headers=admin, json=entry).status_code, 403)
                for invalid in [{"end":"16:51"}, {"start":"12:00","end":"13:00"}, {"assignment":"  "}]:
                    self.assertEqual(client.post(shifts, headers=admin, json={**entry, **invalid}).status_code, 400)
                created = client.post(shifts, headers=admin, json=entry)
                self.assertEqual(created.status_code, 201, created.text)
                self.assertEqual(client.post(shifts, headers=admin, json=entry).status_code, 409)
                self.check_radius(client, admin, staff, created.json()["id"], day)
                target = shifts + "/" + str(created.json()["id"])
                self.assertEqual(client.delete(target, headers=staff).status_code, 403)
                for clock, expected in [("06:59","Terjadwal"), ("07:00","Dalam shift"), ("12:00","Istirahat"),
                                        ("13:00","Dalam shift"), ("16:50","Selesai")]:
                    moment = datetime.fromisoformat(day+"T"+clock+"+08:00")
                    with patch.object(radar, "site_now", return_value=moment):
                        rows = client.get(OVERVIEW, headers=admin).json()["people"]
                        self.assertEqual(len(rows), 1)
                        self.assertEqual(rows[0]["status"], expected)
                        self.assertEqual(rows[0]["user_id"], staff_id)
                        self.assertNotIn("point", rows[0])
                        if expected == "Selesai":
                            self.assertEqual(client.delete(target, headers=admin).status_code, 409)
                self.assertEqual(client.delete(target, headers=admin).status_code, 200)
                self.assertEqual(client.get(OVERVIEW, params={"day":day}, headers=admin).json()["people"], [])

    def check_radius(self, client, admin, staff, shift, day):
        from app import radar, radius
        path = radius.PATH
        self.assertEqual(client.get(path).status_code, 401)
        initial = {"shift": shift}

        def clock(at):
            return patch.object(radar, "site_now", return_value=datetime.fromisoformat(day+"T"+at+"+08:00"))

        def post(action, body, headers=staff):
            return client.post(path + "/" + action, headers=headers, json=body)

        def seconds():
            return client.get(OVERVIEW, headers=admin).json()["people"][0]["radius_seconds"]

        with clock("11:00"):
            self.assertEqual(client.get(path, headers=staff).json()["shift"], shift)
            self.assertEqual(post("start", initial, admin).status_code, 403)
            self.assertEqual(post("start", {"shift": shift+1}).status_code, 403)
            key = post("start", initial).json()["key"]
            payload = dict(initial, key=key, sequence=1)
            self.assertEqual(seconds(), 0)
            self.assertEqual(post("inside", dict(payload, latitude=0)).status_code, 422)
            self.assertEqual(post("inside", payload).status_code, 200)
            self.assertEqual(post("inside", payload).status_code, 409)
            self.assertTrue(0 < seconds() <= 45)
            with patch.object(radius, "monotonic", return_value=radius.monotonic()+46):
                self.assertEqual(seconds(), 0)
                self.assertEqual(post("inside", dict(payload, sequence=2)).status_code, 409)
            self.assertEqual(post("stop", dict(initial, key=key)).status_code, 200)
            self.assertEqual(seconds(), 0)
            self.assertEqual(post("inside", dict(payload, sequence=3)).status_code, 409)
            from app import site_projection as projection
            begin = dict(initial, precise=True)
            self.assertEqual(post("start", begin).status_code, 403)
            self.assertEqual(client.get(path, headers=staff).json()["zones"], [])
            config = projection.Calibration(
                ((0, 0, 330, 276), (40, 0, 410, 276), (0, 40, 330, 196)),
                ((10, 10, 350, 256),),
                (projection.WorkZone("Jalur uji", 0, 0, 20),))
            from dataclasses import replace
            with self.assertRaises(ValueError):
                replace(config, zones=(projection.WorkZone("Invalid", 0, 0, float("inf")),))
            with self.assertRaises(ValueError):
                replace(config, controls=((0, 0, 1, 1), (40, 0, 2, 2), (0, 40, 3, 3)))
            with self.assertRaises(ValueError):
                replace(config, validation=(config.controls[0],))
            with patch.object(projection, "calibration", config):
                def latest():
                    return client.get(OVERVIEW, headers=admin).json()["people"][0]

                sample = dict(east=5, north=2, accuracy=4, sampled=int(time.time()*1000))
                share = post("start", initial).json()["key"]
                update = dict(payload, key=share, position=sample)
                self.assertEqual(post("inside", update).status_code, 403)
                share = post("start", begin).json()["key"]
                update["key"] = share
                self.assertEqual(post("inside", update).status_code, 200)
                point = latest()["position"]
                self.assertEqual((point["x"], point["y"]), (340, 272))
                self.assertNotIn("east", point)
                with patch.object(radius, "monotonic", return_value=radius.monotonic()+46):
                    self.assertNotIn("position", latest())
                self.assertEqual(post("stop", dict(initial, key=share)).status_code, 200)
                self.assertNotIn("position", latest())
                for change in [{"east":17}, {"accuracy":31}, {"sampled":sample["sampled"]-60000}]:
                    update["key"] = post("start", begin).json()["key"]
                    update["position"] = dict(sample, **change)
                    self.assertEqual(post("inside", update).status_code, 403)
                    self.assertNotIn("position", latest())
        for at in ["06:59", "12:00", "12:59", "16:50", "17:00"]:
            with clock(at):
                self.assertEqual(post("start", initial).status_code, 403)
                self.assertEqual(post("inside", payload).status_code, 403)
        for at in ["11:59:50", "16:49:50"]:
            with clock(at):
                session = post("start", initial).json()
                self.assertEqual(session["seconds"], 10)
                self.assertEqual(post("inside", dict(payload, key=session["key"])).status_code, 200)
                self.assertTrue(0 < seconds() <= 10)
                post("stop", dict(initial, key=session["key"]))
