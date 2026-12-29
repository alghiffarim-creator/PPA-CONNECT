import unittest
from unittest.mock import patch

from fastapi import HTTPException
from test_messaging import app
from app import main, email_otp, security


class OtpTimerTests(unittest.TestCase):
    def test_resend_uses_remaining_seconds(self):
        for elapsed in (0, 17, 59):
            with self.assertRaises(HTTPException) as result:
                email_otp.check_resend(500 + elapsed, 500)
            self.assertEqual(result.exception.status_code, 429)
            self.assertEqual(result.exception.headers["Retry-After"], str(60 - elapsed))
        email_otp.check_resend(560, 500)

    def test_retries_do_not_extend_five_minute_window(self):
        self.assertEqual(email_otp.SEND_WINDOW, 300)
        limits = security.WindowLimit()
        with patch.object(security.time, "monotonic", return_value=1000) as clock:
            def request():
                main.enforce_limit(limits, "mail", 5, email_otp.SEND_WINDOW)

            for _ in range(5):
                request()
            for elapsed in (0, 30, 299):
                clock.return_value = 1000 + elapsed
                with self.assertRaises(HTTPException) as result:
                    request()
                self.assertEqual(result.exception.headers["Retry-After"], str(300 - elapsed))
            clock.return_value = 1300
            request()
