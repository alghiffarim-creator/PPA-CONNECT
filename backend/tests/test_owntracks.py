"""Simulated HTTPS OwnTracks requests, disposable DB and synthetic reference."""
from datetime import datetime, timedelta
import hashlib
import os
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_messaging import app
from app import main, owntracks as ot, radar, radius, wara


class PersonalPilot(unittest.TestCase):
    def test_personal_shift(self):
        day = datetime.now(radar.WITA).replace(hour=9, minute=0, second=0, microsecond=0)
        email = 'pilot@example.invalid'
        with (TestClient(app, base_url='https://testserver') as c, main.SessionLocal() as db,
              patch.dict(os.environ, PPA_WARA_REFERENCE='0,0'),
              patch.object(wara, 'LIVE', True), patch.object(wara, 'PLAN', wara.configure()),
              patch.object(radar, 'SITE', 'mess-wara'), patch.object(radius, 'SITE', 'mess-wara'),
              patch.object(ot, '_devices', {}), patch.object(radius, '_active', {}),
              patch.object(radar, 'site_now', return_value=day),
              patch.object(ot, 'time', return_value=day.timestamp())):
            u = main.User(name='Pilot', email=email, password_hash='disabled', role='admin')
            db.add(u)
            db.flush()
            shift = radar.FieldShift(user_id=u.id, site=radius.SITE, day=day.date(),
                                     start='08:00', end='16:00', assignment='Test')
            session = main.LoginSession(id='test-pilot', user_id=u.id, device='sim',
                                        created=int(time.time()), expires=int(time.time())+86400)
            db.add_all([shift,session])
            db.commit()
            headers = {'Authorization':'Bearer '+main.make_token(u, session.id)}
            path = radius.PATH+'/owntracks/'
            def post(action, **fields):
                return c.post(path+action, headers=headers, json=fields)
            args = dict(shift=shift.id, precise=True, scope=wara.PLAN['scope'], version=wara.PLAN['version'],
                        accepted_policy=wara.PLAN['policy'], auto_resume=True)
            try:
                self.assertEqual(post('start', **args).status_code, 422)
                args['consent'] = 'personal-server-filter-v1'
                self.assertEqual(post('start', **args).status_code, 403)
                with (patch.object(radar,'RADAR_ADMIN_EMAIL_HASH',hashlib.sha256(email.encode()).hexdigest()),
                      patch.dict(os.environ, PPA_WARA_RADAR_ADMIN_IDS=str(u.id))):
                    result = post('start', **args).raise_for_status().json()
                    self.assertTrue(result['resume'])
                    auth = ('ppa',result['password'])
                    state = c.get(radius.PATH,headers=headers).json()['owntracks']
                    self.assertTrue(state['active'])
                    self.assertNotIn('password',state)
                    def send(data,credentials=auth):
                        return c.post('/api/owntracks',json=data,auth=credentials)
                    self.assertEqual(send({},('ppa','wrong')).status_code,401)
                    self.assertEqual(send({'_type':'transition'}).json(),[])
                    baseline = time.monotonic()
                    def update(sec, xy=(660,345), lag=0):
                        now = day+timedelta(seconds=sec)
                        n,e = wara.local(xy)
                        m,k = wara.PLAN['projection']['metresPerDegreeLatLon']
                        with (patch.object(radar,'site_now',return_value=now),
                              patch.object(ot,'time',return_value=now.timestamp()),
                              patch.object(radius,'time',return_value=now.timestamp()),
                              patch.object(ot,'monotonic',return_value=baseline+sec),
                              patch.object(radius,'monotonic',return_value=baseline+sec)):
                            packet=dict(_type='location',lat=n/m,lon=e/k,acc=4,tst=int(now.timestamp())-lag)
                            self.assertEqual(send(packet).raise_for_status().json(),[])
                            return radius.current_status(shift, now, db)
                    self.assertNotIn('position',update(1))
                    self.assertIn('position',update(13))
                    self.assertNotIn('position',update(14, wara.PLAN['privateAreas'][0][0]))
                    self.assertNotIn('position',update(16,lag=13))
                    self.assertNotIn('position',update(17))
                    self.assertIn('position',update(29))
                    self.assertNotIn('position',update(80))
                    self.assertIn('position',update(92))
                    self.assertNotIn('position',update(10800))
                    self.assertNotIn('position',update(14401,lag=4))
                    self.assertNotIn('position',update(14402))
                    self.assertIn('position',update(14414))
                    self.assertNotIn('position',update(25200))
                    session.revoked=True
                    db.commit()
                    self.assertEqual(send({}).status_code,403)
                    session.revoked=False
                    db.commit()
                    post('stop').raise_for_status()
                    self.assertEqual(send({}).status_code,401)
                    self.assertFalse(radius._active)
            finally:
                for item in (shift,session,u):
                    db.delete(item)
                db.commit()
