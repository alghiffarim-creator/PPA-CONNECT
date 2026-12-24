"""Authenticated private object envelope. Keep historical chat keys for reads."""
import base64
import os
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b'\x00PPA-MEDIA\x01'
OVERHEAD = len(MAGIC) + 12 + 16


def keys():
    for item in os.environ['PPA_CHAT_KEYS'].split(','):
        master = base64.urlsafe_b64decode(item.strip())
        if len(master) != 32:
            raise ValueError('Invalid master key')
        yield AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                          info=b'ppa/private-media/v1').derive(master))


def seal(path, data):
    nonce = os.urandom(12)
    return MAGIC + nonce + next(keys()).encrypt(nonce, data, MAGIC + path.encode())


def unpack(path, blob, limit):
    if blob.startswith(MAGIC):
        nonce = blob[len(MAGIC):len(MAGIC)+12]
        for key in keys():
            try:
                blob = key.decrypt(nonce, blob[len(MAGIC)+12:], MAGIC + path.encode())
                break
            except InvalidTag:
                continue
        else:
            raise ValueError('Media authentication failed')
    elif path.split('/')[-1].startswith('v1-') or blob.startswith(b'\x00PPA-MEDIA'):
        raise ValueError('Unsupported media version')
    # Objects uploaded before encryption retain their original format.
    if not 0 < len(blob) <= limit:
        raise ValueError('Invalid media size')
    return blob
