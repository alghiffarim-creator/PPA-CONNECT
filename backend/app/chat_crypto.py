"""Storage encryption for regular chat. Sealed chat uses its own device keys."""
import base64
import os

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

# A leading newline cannot occur in legacy messages (stripped on input).
PREFIX = "\nPPA-CHAT:"


def keyring(secret, cloud):
    configured = os.getenv("PPA_CHAT_KEYS", "").strip()
    if configured:
        try:
            return MultiFernet([Fernet(key.strip()) for key in configured.split(",")])
        except (TypeError, ValueError):
            raise RuntimeError("PPA_CHAT_KEYS harus berisi kunci Fernet yang valid.") from None
    if cloud:
        raise RuntimeError("Tetapkan PPA_CHAT_KEYS permanen sebelum menjalankan chat cloud.")
    local = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                 info=b"ppa/local-chat/v1").derive(secret.encode())
    return MultiFernet([Fernet(base64.urlsafe_b64encode(local))])


class ChatText(TypeDecorator):
    impl = Text
    cache_ok = True

    def __init__(self, keys, scope):
        super().__init__()
        self.keys = keys
        self.scope = scope

    def process_bind_param(self, value, dialect):
        payload = (self.scope + "\0" + value).encode()
        return PREFIX + "1:" + self.keys.encrypt(payload).decode("ascii")

    def process_result_value(self, value, dialect):
        if not value.startswith(PREFIX):
            return value
        version, _, token = value[len(PREFIX):].partition(":")
        if version != "1":
            raise InvalidToken
        payload = self.keys.decrypt(token)
        scope, sep, message = payload.partition(b"\0")
        if not sep or scope != self.scope.encode():
            raise InvalidToken
        return message.decode()
