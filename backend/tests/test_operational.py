from fastapi.testclient import TestClient
import unittest
from unittest.mock import patch
from test_messaging import app
from app import main as m
from app.alerts import Signals


class Operational(unittest.TestCase):
    @patch('app.alerts.time.monotonic')
    def test_threshold_and_recovery(self, clock):
        s = Signals()
        clock.return_value = 10
        for _ in range(19):
            s.record('login_failed')
        self.assertFalse(s.status()['auth_alert'])
        s.record('reauth_failed')
        self.assertTrue(s.status()['auth_alert'])
        clock.return_value = 3611
        s.record('email_failed')
        self.assertFalse(s.status()['auth_alert'])
        s.record('email_delivery_failed')
        self.assertFalse(s.status()['last_delivery'])
        s.record('email_requested')
        self.assertTrue(s.status()['last_delivery'])

    def test_clear_pending(self):
        with TestClient(app), m.SessionLocal() as db:
            uid = 912345
            db.add(m.email_otp.Challenge(uid=uid,nonce='test',digest='sample',issued=10,attempts=0))
            db.add(m.field_access.Pairing(uid=uid,sid='old',digest='sample',expires=10))
            for sid in ('old','current'):
                db.add(m.PushDevice(id=sid,user_id=uid,session_id=sid,endpoint='test',p256dh='',auth_key='',updated=0))
            db.flush()
            m.clear_pending_access(db,uid,'current')
            self.assertEqual(db.query(m.PushDevice.session_id).filter_by(user_id=uid).all(),[('current',)])
            self.assertIsNone(db.get(m.email_otp.Challenge,uid))
            self.assertIsNone(db.get(m.field_access.Pairing,uid))
            db.rollback()

    def test_scanner_rejects_unavailable_and_detected_files(self):
        from app import compact_av as av
        from fastapi import HTTPException
        with patch.object(av,'ready',return_value=False), self.assertRaises(HTTPException) as error:
            av.scan(b'synthetic input')
        self.assertEqual(error.exception.status_code,503)
        with patch.object(av,'command') as command, self.assertRaises(HTTPException) as error:
            command.return_value.returncode = 1
            av.run_scan('test',b'synthetic input')
        self.assertEqual(error.exception.status_code,400)
