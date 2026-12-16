"""PHC Argon2id with bounded memory concurrency. PBKDF2 is read-only."""
import base64
import hashlib
import hmac
import os
import re
from threading import BoundedSemaphore

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

_slots = BoundedSemaphore(2)
PREFIX = "$argon2id$v=19$m=65536,t=3,p=1$"


def hash_password(password):
    with _slots:
        return Argon2id(salt=os.urandom(16), length=32, iterations=3, lanes=1,
                        memory_cost=65536).derive_phc_encoded(password.encode())


def verify_password(password, stored):
    try:
        if len(password) > 256:
            return False
        if stored.startswith(PREFIX):
            if not re.fullmatch(r"[A-Za-z0-9+/]{22}\$[A-Za-z0-9+/]{43}", stored[len(PREFIX):]):
                return False
            with _slots:
                Argon2id.verify_phc_encoded(password.encode(), stored)
            return True
        legacy = stored.startswith("pbkdf2_sha256$600000$")
        raw = base64.b64decode(stored.split("$", 2)[2] if legacy else stored, validate=True)
        if len(raw) != 48:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), raw[:16], 600000 if legacy else 240000)
        return hmac.compare_digest(actual, raw[16:])
    except (ValueError, TypeError, InvalidKey):
        return False
