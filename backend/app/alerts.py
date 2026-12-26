"""Single-process signals for the Railway instance. Never retain event payloads."""
from collections import deque
import logging
import threading
import time

FAILURES = ('login_failed','passkey_failed','mfa_failed','email_failed','radar_code_failed','reauth_failed')


class Signals:
    def __init__(self):
        self.lock = threading.Lock()
        self.failed = deque(maxlen=20)
        self.until = 0
        self.mail = None

    def record(self, action):
        with self.lock:
            now = time.monotonic()
            if action in ('email_delivery_failed', 'email_requested'):
                ok = action == 'email_requested'
                if not ok and self.mail is not False:
                    logging.getLogger('uvicorn.error').warning('PPA alert: OTP delivery failed')
                self.mail = ok
            elif action in FAILURES:
                self.failed.append(now)
                if len(self.failed) == 20 and now-self.failed[0] <= 900:
                    if now >= self.until:
                        logging.getLogger('uvicorn.error').warning('PPA alert: elevated authentication failures')
                    self.until = now + 3600

    def status(self):
        with self.lock:
            return {'auth_alert': time.monotonic() < self.until, 'last_delivery': self.mail}


signals = Signals()
