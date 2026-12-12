"""Web Push transport for trusted browser push services only. No chat content leaves PPA."""
import base64
import os
import json
import threading
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

_LOCK = threading.Lock()
KEY_PATH = Path(os.getenv('PPA_PUSH_KEY_PATH', str(Path(__file__).resolve().parent.parent / '.push-vapid.pem')))


def allowed_endpoint(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 4096 or any(ord(c) <= 32 for c in endpoint):
        return False
    try:
        u = urlsplit(endpoint)
        host = u.hostname or ''
        return (u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443)
                and not u.fragment and bool(u.path) and (
                    host == 'fcm.googleapis.com' or host == 'updates.push.services.mozilla.com'
                    or host == 'web.push.apple.com' or host.endswith('.push.apple.com')
                    or host.endswith('.notify.windows.com')))
    except ValueError:
        return False


def decode_key(s):
    if not isinstance(s, str) or len(s) > 128:
        raise ValueError('Invalid key')
    return base64.b64decode(s + '=' * (-len(s) % 4), altchars=b'-_', validate=True)


def valid_keys(keys):
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        point = decode_key(keys['p256dh'])
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
        return len(point) == 65 and point[0] == 4 and len(decode_key(keys['auth'])) == 16
    except (ValueError, KeyError, TypeError, ImportError):
        return False


def transport_available():
    try:
        import pywebpush  # noqa: F401
        from cryptography.hazmat.primitives import serialization  # noqa: F401
        return True
    except ImportError:
        return False


def public_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    with _LOCK:
        if not KEY_PATH.exists():
            KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
            key = ec.generate_private_key(ec.SECP256R1())
            data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            # Atomic publish; one Uvicorn worker is expected for the local pilot.
            fd, name = tempfile.mkstemp(dir=KEY_PATH.parent, prefix='.vapid-')
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(data)
                # Avoid replacing an existing key if another process initialized it.
                try:
                    os.link(name, KEY_PATH)
                except FileExistsError:
                    pass
            finally:
                Path(name).unlink(missing_ok=True)
        key = serialization.load_pem_private_key(KEY_PATH.read_bytes(), password=None)
    point = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(point).decode().rstrip('=')


def send_webpush(subscription, payload, ttl=300):
    """Return accepted, expired or failed. Never log endpoint/keys/message contents."""
    if not allowed_endpoint(subscription.get('endpoint')) or not valid_keys(subscription.get('keys', {})):
        return 'failed'
    if not transport_available():
        return 'unavailable'
    import requests
    from pywebpush import webpush, WebPushException
    # No redirects to arbitrary/private addresses. Never accept untrusted push hosts.
    class NoRedirectSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs['allow_redirects'] = False
            return super().request(*args, **kwargs)
    try:
        public_key()
        with NoRedirectSession() as session:
            r = webpush(subscription_info=subscription, data=json.dumps(payload, ensure_ascii=False),
                        vapid_private_key=str(KEY_PATH),
                        vapid_claims={'sub': os.getenv('PPA_PUSH_CONTACT') or ('mailto:'+os.getenv('ADMIN_EMAIL','admin@ppa.local'))},
                        ttl=ttl, timeout=8, headers={'Urgency': 'high'}, requests_session=session)
        return 'accepted' if 200 <= r.status_code < 300 else 'failed'
    except WebPushException as e:
        status = getattr(e.response, 'status_code', None)
        return 'expired' if status in (404, 410) else 'failed'
    except Exception:
        return 'failed'


def configure_cloud_key(server_secret):
    """Stable, domain-separated P-256 key; no secrets in Git or ephemeral generated state.
    SECRET_KEY must be high entropy, permanent and backed up outside this service.
    """
    import hashlib,hmac
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    global KEY_PATH
    n=int('FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551',16)
    scalar=int.from_bytes(hmac.new(server_secret.encode(),b'ppa/v30/vapid/v1',hashlib.sha256).digest(),'big')%(n-1)+1
    key=ec.derive_private_key(scalar,ec.SECP256R1())
    pem=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    KEY_PATH=Path(tempfile.gettempdir())/'ppa-cloud-vapid.pem'
    fd,name=tempfile.mkstemp(prefix='ppa-vapid-',dir=KEY_PATH.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(pem)
        os.replace(name,KEY_PATH)
    finally:Path(name).unlink(missing_ok=True)
