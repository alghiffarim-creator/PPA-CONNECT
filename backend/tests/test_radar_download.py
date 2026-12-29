import hashlib
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from test_messaging import app
from app import main as m, compact_av


class RadarReleaseTests(unittest.TestCase):
    def test_whole_release_gate(self):
        content = b"local fixture"
        with patch.object(m.Path, 'read_bytes', return_value=content), patch.object(m.ent, 'scan_bytes') as scan:
            with self.assertRaises(HTTPException):
                m.verified_radar_apk()
            scan.assert_not_called()
            with patch.object(m, 'RADAR_APK_SHA256', hashlib.sha256(content).hexdigest()):
                response = m.android_radar_download(user=object())
                self.assertEqual(response.headers['x-checksum-sha256'], m.RADAR_APK_SHA256)
                scan.assert_called_once_with(content)
                for status in (400, 503):
                    scan.side_effect = HTTPException(status, 'denied')
                    with self.assertRaises(HTTPException) as result:
                        m.android_radar_download(user=object())
                    self.assertEqual(result.exception.status_code, 503)

    def test_rejected_apk_does_not_prevent_av_refresh(self):
        with self.assertLogs('uvicorn.error', level='WARNING'):
            compact_av.verify_release(lambda: 1 / 0)
