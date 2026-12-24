"""Isolated API simulation. No device GPS or external backend."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import asyncio
from threading import Barrier
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main, radar, radius, wara


class V10(unittest.TestCase):
    def test_wita_work_window(self):
        day = datetime(2030, 1, 10, 9, tzinfo=radar.WITA)
        shift = radar.FieldShift(day=day.date(), start="07:00", end="16:50")
        for hour, minute, expected in [(11,59,60),(12,0,0),(12,59,0),(13,0,13800),
                                       (16,49,60),(16,50,0),(16,51,0)]:
            self.assertEqual(radius.window(shift, day.replace(hour=hour, minute=minute)), expected)

    def test_site_grant(self):
        admin = main.User(id=42, role="admin")
        with (patch.object(radar, "SITE", "mess-wara"),
              patch.dict(os.environ, PPA_WARA_RADAR_ADMIN_IDS="7", PPA_TANJUNG_RADAR_ADMIN_IDS="42")):
            self.assertFalse(radar.has_access(admin))
            admin.id = 7
            self.assertTrue(radar.has_access(admin))
            admin.role = "staff"
            self.assertFalse(radar.has_access(admin))

    def test_concurrent_shares_and_recovery(self):
        count = int(os.getenv('PPA_SIMULATED_WORKERS','21'))
        self.assertTrue(21<=count<=100)
        day = datetime(2030, 1, 10, 9, tzinfo=radar.WITA)
        with (patch.object(main,'DB_SLOTS',asyncio.BoundedSemaphore(8)), TestClient(app) as client, patch.dict(os.environ, PPA_WARA_REFERENCE="0,0"),
              patch.object(radar, "site_now", return_value=day),
              patch.object(wara, "LIVE", True), patch.object(wara, "PLAN", wara.configure()),
              patch.object(radius, "_active", {}), patch.object(radius, "SITE", "mess-wara"),
              patch.object(radar, "SITE", "mess-wara"), main.SessionLocal() as db):
            users, shifts, sessions, headers = [], [], [], []
            for i in range(count):
                user = main.User(name=f"V10 {i}", email=f"v10-{i}@example.invalid", password_hash="disabled")
                db.add(user)
                db.flush()
                shift = radar.FieldShift(user_id=user.id, site=radius.SITE, day=day.date(),
                                         start="08:00", end="16:00", assignment="Test")
                sid = f"test-v10-{i}"
                login = main.LoginSession(id=sid, user_id=user.id, device="sim", created=int(time.time()),
                                          expires=int(time.time())+3600)
                db.add_all([shift, login])
                db.flush()
                users.append(user)
                sessions.append(login)
                shifts.append(shift.id)
                headers.append({"Authorization": "Bearer "+main.make_token(user, sid)})
            db.commit()
            try:
                plan = wara.PLAN
                def post(i, action, **data):
                    return client.post(radius.PATH+"/"+action, headers=headers[i], json={"shift": shifts[i], **data})
                gate = Barrier(count, timeout=15)
                def start(i):
                    gate.wait()
                    return post(i, "start", precise=True, scope=plan["scope"], version=plan["version"],
                                accepted_policy=plan["policy"]).raise_for_status().json()["key"]
                n, e = wara.local((660, 345))
                ts = int(time.time()*1000)
                t = radius.monotonic()
                def fix(i, seq, seconds):
                    return post(i, "inside", key=keys[i], sequence=seq,
                                position=dict(north=n, east=e, accuracy=4, sampled=ts+seconds*1000))
                with ThreadPoolExecutor(max_workers=count) as workers:
                    keys = list(workers.map(start, range(count)))
                    self.assertEqual(len(set(keys)), count)
                    for seq, elapsed in [(1, 0), (2, 12)]:
                        def update(i):
                            gate.wait()
                            return fix(i, seq, elapsed).raise_for_status().json()["visible"]
                        with (patch.object(radius, "monotonic", return_value=t+elapsed),
                              patch.object(radius, "time", return_value=ts/1000+elapsed)):
                            self.assertEqual(list(workers.map(update, range(count))), [seq==2]*count)
                self.assertEqual(post(1, "inside", key=keys[0], sequence=3).status_code, 409)
                shift = db.get(radar.FieldShift, shifts[0])
                with patch.object(radius, "monotonic", return_value=t+58):
                    status = radius.current_status(shift, day, db)
                    self.assertNotIn("position", status)
                    self.assertEqual(status["signal"], "late")
                    self.assertEqual(status["last_fix"], ts+12000)
                    self.assertEqual(fix(0, 3, 58).status_code, 409)
                    post(0, "inside", key=keys[0], unavailable=True, sequence=4).raise_for_status()
                for seq, elapsed in [(5, 59), (6, 71)]:
                    with (patch.object(radius, "monotonic", return_value=t+elapsed),
                          patch.object(radius, "time", return_value=ts/1000+elapsed)):
                        self.assertEqual(fix(0, seq, elapsed).json()["visible"], seq==6)
                        self.assertEqual(radius.current_status(shift, day, db).get("still", 0), 0)
                # V10.6: a slow packet must never publish a point or revoke consent.
                for idx, lag in [(4, 21), (5, 13)]:
                    user_shift = db.get(radar.FieldShift, shifts[idx])
                    with (patch.object(radius, "monotonic", return_value=t+24+lag),
                          patch.object(radius, "time", return_value=ts/1000+24+lag)):
                        self.assertEqual(fix(idx, 3, 24).status_code, 409)
                        status = radius.current_status(user_shift, day, db)
                        self.assertEqual(status["last_fix"], ts+12000)
                        self.assertEqual(status["share_state"], "unavailable")
                        self.assertNotIn("position", status)
                        self.assertNotIn("still", status)
                        self.assertEqual(fix(idx, 4, 24+lag).status_code, 409)
                        self.assertEqual(post(idx, "inside", key=keys[idx], sequence=3).status_code, 409)
                    # Longer than TTL; the original key must still work without start.
                    with patch.object(radius, "monotonic", return_value=t+180):
                        post(idx, "inside", key=keys[idx], unavailable=True, sequence=5).raise_for_status()
                    for seq, elapsed in [(6,181),(7,193)]:
                        with (patch.object(radius, "monotonic", return_value=t+elapsed),
                              patch.object(radius, "time", return_value=ts/1000+elapsed)):
                            self.assertEqual(fix(idx, seq, elapsed).json()["visible"], seq==7)
                            self.assertEqual(radius.current_status(user_shift, day, db).get("still",0),0)
                post(0, "stop", key=keys[0]).raise_for_status()
                self.assertEqual(post(0, "inside", key=keys[0], sequence=7).status_code, 409)
                client.post("/api/auth/logout", headers=headers[1]).raise_for_status()
                self.assertEqual(post(1, "inside", key=keys[1], sequence=3).status_code, 401)
                with patch.object(radar, "site_now", return_value=day.replace(hour=12)):
                    self.assertEqual(post(2, "inside", key=keys[2], sequence=3).status_code, 403)
                # Auto-resume keeps only the consenting key across lunch.
                with patch.object(radius, "monotonic", return_value=t):
                    opt = post(3, "start", precise=True, scope=plan["scope"], version=plan["version"],
                               accepted_policy=plan["policy"], auto_resume=True).raise_for_status().json()
                    self.assertEqual((opt["seconds"], opt["resume_in"], opt["end_in"]), (10800,14400,25200))
                    keys[3] = opt["key"]
                with (patch.object(radar, "site_now", return_value=day.replace(hour=12)),
                      patch.object(radius, "monotonic", return_value=t+10800)):
                    self.assertEqual(post(3, "inside", key=keys[3], sequence=1).status_code, 403)
                with (patch.object(radar, "site_now", return_value=day.replace(hour=13)),
                      patch.object(radius, "monotonic", return_value=t+14401)):
                    self.assertEqual(post(2, "inside", key=keys[2], sequence=4).status_code, 409)
                    self.assertEqual(fix(3, 1, 14401).status_code, 409)
                    self.assertFalse(post(3, "inside", key=keys[3], sequence=2, unavailable=True).json()["visible"])
                    for seq, elapsed in [(3,14402),(4,14414)]:
                        with (patch.object(radius, "monotonic", return_value=t+elapsed),
                              patch.object(radius, "time", return_value=ts/1000+elapsed)):
                            self.assertEqual(fix(3, seq, elapsed).json()["visible"], seq==4)
                with patch.object(radar, "site_now", return_value=day.replace(hour=16)):
                    self.assertEqual(post(3, "inside", key=keys[3], sequence=5).status_code, 403)
            finally:
                db.query(radar.FieldShift).filter(radar.FieldShift.id.in_(shifts)).delete()
                for item in sessions + users:
                    db.delete(item)
                db.commit()
