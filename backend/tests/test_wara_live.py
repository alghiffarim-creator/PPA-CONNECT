from datetime import datetime
import os
import time
import unittest
from unittest.mock import patch
from provisioned import TestClient
from test_messaging import app
from app import radar, radius, wara, main, session_guard

class Compound(unittest.TestCase):
    def test_live_compound(self):
        path = "/api/admin/field/mess-wara/"
        now = datetime(2026,12,17,9,0,tzinfo=radar.WITA)
        with TestClient(app) as c, patch.object(wara,"LIVE",True), patch.dict(os.environ,PPA_WARA_REFERENCE="0,0"), patch.object(radar,"SITE","mess-wara"), patch.object(radius,"SITE","mess-wara"), patch.object(radar,"site_now",return_value=now), patch.object(wara,"PLAN",wara.configure()):
            def login(email,pw):
                u=c.post("/api/auth/login",json=dict(email=email,password=pw)).json()
                return u["user"]["id"],{"Authorization":"Bearer "+u["access_token"]}
            uid,admin=login("admin@ppa.local",os.environ["ADMIN_PASSWORD"])
            os.environ["PPA_TANJUNG_RADAR_ADMIN_IDS"]=str(uid)
            email,pw="parking@ppa.local","TestingParking123!"
            c.post("/api/admin/users",headers=admin,json=dict(email=email,password=pw,name="Parking",role="staff")).raise_for_status()
            sid,staff=login(email,pw)
            self.assertEqual(c.get(path+"plan",headers=staff).status_code,403)
            self.assertEqual(c.get(path+"overview",headers=staff).status_code,403)
            self.assertEqual(c.get(radius.PATH,headers=staff).json(),{})
            self.assertEqual(c.get(path+"simulation-v8",headers=admin).status_code,404)
            live=c.get(path+"plan",headers=admin).json()
            self.assertEqual(live["checkErrorsM"], {"U1":2.87,"U2":2.70})
            shift=c.post(path+"shifts",headers=admin,json=dict(day="2026-12-17",start="08:00",end="15:00",user_id=sid,assignment="Parkir")).json()["id"]
            plan=c.get(radius.PATH,headers=staff).json()["plan"]
            def send(action,**kw):
                return c.post(radius.PATH+"/"+action,headers=staff,json=dict(shift=shift,**kw))
            def status():
                return c.get(path+"overview",headers=admin).json()["people"][0]
            self.assertEqual(send("start",precise=True,version="old").status_code,403)
            self.assertEqual(send("start",precise=True,version=plan["version"]).status_code,403)
            self.assertEqual(send("start",precise=True,version=plan["version"],scope="compound-v2").status_code,403)
            key=send("start",precise=True,version=plan["version"],scope="compound-v2",accepted_policy=plan["policy"]).json()["key"]
            self.assertEqual(status()["share_state"],"waiting")
            t=radius.monotonic()
            ts=int(time.time()*1000)
            def sample(seq,xy,age):
                n,e=wara.local(xy)
                with patch.object(radius,"time",return_value=ts/1000+age),patch.object(radius,"monotonic",return_value=t+age):
                    return send("inside",key=key,sequence=seq,position=dict(east=e,north=n,accuracy=2,sampled=ts+age*1000))
            xy=(660,345)
            sample(1,xy,0).raise_for_status()
            self.assertNotIn("position",status())
            self.assertEqual(status()["share_state"],"waiting")
            # A server-side screen lock protects chat while the existing share continues.
            session = main.decode_token(staff['Authorization'].split()[1])['sid']
            with main.SessionLocal() as db:
                db.add(session_guard.ScreenLock(sid=session, due=1, expires=int(time.time())+300))
                db.commit()
            self.assertEqual(c.get('/api/messages',headers=staff).status_code,423)
            self.assertEqual(send('start',precise=True,version=plan['version'],scope='compound-v2',
                                  accepted_policy=plan['policy']).status_code,423)
            sample(2,xy,11).raise_for_status()
            with main.SessionLocal() as db:
                db.delete(db.get(session_guard.ScreenLock,session))
                db.commit()
            self.assertEqual(status()["position"]["x"],660)
            self.assertEqual(status()["share_state"],"visible")
            with patch.object(radius,"monotonic",return_value=t+57):
                self.assertNotIn("share_state",status())
                self.assertNotIn("position",status())
            self.assertEqual(status()["position"]["y"],345)
            send("inside",key=key,sequence=3).raise_for_status()
            self.assertNotIn("position",status())
            self.assertEqual(status()["share_state"],"uncertain")
            self.assertIn("update_age",status())
            sample(4,xy,22).raise_for_status()
            self.assertNotIn("position",status())
            sample(5,xy,33).raise_for_status()
            self.assertIn("position",status())
            send("inside",key=key,sequence=6,unavailable=True).raise_for_status()
            self.assertEqual(status()["share_state"],"unavailable")
            self.assertNotIn("position",status())
            self.assertEqual(sample(7,(406,694),44).status_code,403)
            self.assertNotIn("share_state",status())
            self.assertNotIn("position",status())
            self.assertEqual(len(plan["privateAreas"]),1)
            for pt in ((223,528),(444,402),(406,538),(328,247),(528,465)):
                self.assertIsNotNone(wara.approved_point(*wara.local(pt)[::-1],5))
            for pt in ((328,185),(270,705),(328,218)):
                self.assertIsNone(wara.approved_point(*wara.local(pt)[::-1],1))
            self.assertIsNone(wara.approved_point(*wara.local(xy)[::-1],31))
            self.assertEqual(plan["policy"],"wara-k6-musala")
            self.assertEqual(live["calibration"], "K6")
            self.assertEqual(len(plan["controls"]), 6)
            self.assertEqual(len(plan["fits"]), 6)
            self.assertEqual(plan["minScale"], 0.225)
            self.assertEqual(send("start", precise=True,version=plan["version"],scope="compound-v2",accepted_policy="wara-v12-area").status_code,403)
            for x,y,n,e in plan["controls"]:
                px,py,model=wara.project_fix(n,e)
                self.assertEqual(model,"local")
                self.assertAlmostEqual(px,x)
                self.assertAlmostEqual(py,y)
            self.assertIsNotNone(wara.approved_point(*wara.local((660,345))[::-1],28))
            self.assertIsNotNone(wara.approved_point(*wara.local((600,175))[::-1],5))
            for xy,model in [((622,200),"global"),((225,105),"global"),((420,645),"local")]:
                fix=wara.approved_point(*wara.local(xy)[::-1],5)
                self.assertEqual(fix["model"],model)
                self.assertEqual(fix["margin"],3 if model=="local" else round(wara.margin_at(*wara.local(xy)),1))
            for n,e,accuracy in [(-16.088,90.044,25),(51.7198,-71.175,20)]:
                self.assertIsNotNone(wara.approved_point(e,n,accuracy))
                self.assertIsNone(wara.approved_point(e,n,40))
            self.assertEqual(plan["margin"],11)
            self.assertEqual(wara.margin_at(*wara.local((345,425))),16)
            self.assertEqual(wara.margin_at(*wara.local((393.12,681.44))),11)
            self.assertIsNone(wara.approved_point(*wara.local((660,345))[::-1],40))
            self.assertIsNone(wara.approved_point(*wara.local((328,185))[::-1],12))
            # Local seam in internal parking. Verify the mapped disk at 12 m.
            import math
            n,e=wara.local((660,691))
            self.assertIsNotNone(wara.approved_point(e,n,12))
            self.assertIsNone(wara.approved_point(e,n,13))
            r=math.hypot(12,plan["localMargin"])
            for degree in range(360):
                angle=math.radians(degree)
                x,y,_=wara.project_fix(n+r*math.cos(angle),e+r*math.sin(angle))
                self.assertEqual(wara.ring_relation(x,y,plan["fence"],0),1)
            for pt,acc in [((660,370),20),((420,645),10),((660,691),5)]:
                self.assertIsNotNone(wara.approved_point(*wara.local(pt)[::-1],acc))
            self.assertEqual(c.get(path+"simulation-v12",headers=admin).status_code,404)
            self.assertEqual(send("start",precise=True,version=plan["version"],scope="compound-v2").status_code,403)
            key=send("start",precise=True,version=plan["version"],scope="compound-v2",accepted_policy=plan["policy"]).json()["key"]
            sample(1,xy,0).raise_for_status()
            for seq in range(2,42):
                sample(seq,xy,30*(seq-1)).raise_for_status()
            self.assertNotIn("confirmation",status())
            sample(42,xy,1230).raise_for_status()
            self.assertEqual(status().get("still"),1200,status())
            event=status()["confirmation"]
            fields=dict(shift=shift, episode=event, reason="Konfirmasi tugas")
            self.assertEqual(c.post(path+"confirm",headers=staff,json=fields).status_code,403)
            with patch.object(radius,"monotonic",return_value=t+1230):
                c.post(path+"confirm",headers=admin,json=fields).raise_for_status()
                self.assertEqual(c.post(path+"confirm",headers=admin,json=fields).status_code,409)
            self.assertEqual(sample(43,xy,1242).json()["prompt"]["id"],event)
            self.assertEqual(send("reply",key="a"*32,episode=event,answer="Istirahat").status_code,409)
            send("reply",key=key,episode=event,answer="Sedang bekerja").raise_for_status()
            self.assertEqual(status()["response"],"Sedang bekerja")
            with patch.object(radius,"monotonic",return_value=t+1250):
                send("inside",key=key,sequence=44,unavailable=True).raise_for_status()
            self.assertNotIn("confirmation",status())

            # An eligible coarse fix shows the avatar, never an idle event.
            def coarse(seq, accuracy):
                n,e=wara.local((357,643))
                age=1260+(seq-45)*12
                with patch.object(radius,"time",return_value=ts/1000+age), patch.object(radius,"monotonic",return_value=t+age):
                    return send("inside",key=key,sequence=seq,position=dict(east=e,north=n,accuracy=accuracy,sampled=ts+age*1000))
            coarse(45,16).raise_for_status()
            self.assertNotIn("position",status())
            coarse(46,16).raise_for_status()
            self.assertIsNotNone(status()["position"]["axes"])
            self.assertNotIn("still",status())
            self.assertEqual(coarse(47,20).status_code,403)
            self.assertNotIn("position",status())
