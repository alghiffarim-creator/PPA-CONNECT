from datetime import datetime
import os
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import radar, radius, wara

class Parking(unittest.TestCase):
    def test_live_parking(self):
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
            shift=c.post(path+"shifts",headers=admin,json=dict(day="2026-12-17",start="08:00",end="15:00",user_id=sid,assignment="Parkir")).json()["id"]
            plan=c.get(radius.PATH,headers=staff).json()["plan"]
            def send(action,**kw):
                return c.post(radius.PATH+"/"+action,headers=staff,json=dict(shift=shift,**kw))
            def status():
                return c.get(path+"overview",headers=admin).json()["people"][0]
            self.assertEqual(send("start",precise=True,version="old").status_code,403)
            key=send("start",precise=True,version=plan["version"]).json()["key"]
            t=radius.monotonic()
            ts=int(time.time()*1000)
            def sample(seq,xy,age):
                n,e=wara.local(xy)
                with patch.object(radius,"time",return_value=ts/1000+age),patch.object(radius,"monotonic",return_value=t+age):
                    return send("inside",key=key,sequence=seq,position=dict(east=e,north=n,accuracy=2,sampled=ts+age*1000))
            xy=(660,691)
            sample(1,xy,0).raise_for_status()
            self.assertNotIn("position",status())
            sample(2,xy,11).raise_for_status()
            self.assertEqual(status()["position"]["x"],660)
            with patch.object(radius,"monotonic",return_value=t+57):
                self.assertNotIn("position",status())
            self.assertEqual(sample(3,(406,694),22).status_code,403)
            self.assertNotIn("position",status())
            for pt in ((444,402),(270,705),(501,366),(406,538)):
                self.assertIsNone(wara.approved_point(*wara.local(pt)[::-1],1))
            self.assertIsNone(wara.approved_point(*wara.local(xy)[::-1],8))
