"""Local-pilot safeguards; no claim of production or distributed DDoS protection."""
import hashlib
import hmac
import time
from collections import OrderedDict
from threading import Lock
from urllib.parse import urlsplit
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

MAX_REQUEST = 12 * 1024 * 1024
PASSWORD_MIN = 14
PASSWORD_MAX = 256
_BLOCKED = {'changeme123!', 'gantipasswordadmin123!', 'admin123', 'password123456', '12345678901234'}


def strong_password(password):
    return (isinstance(password, str) and PASSWORD_MIN <= len(password) <= PASSWORD_MAX
            and bool(password.strip()) and password.casefold() not in _BLOCKED)


class WindowLimit:
    """Bounded fixed-window limiter, thread safe, local to a single process."""
    def __init__(self, capacity=10000):
        self.capacity = capacity
        self.rows = OrderedDict()
        self.lock = Lock()

    def take(self, key, limit, seconds):
        now = time.monotonic()
        with self.lock:
            count, until = self.rows.get(key, (0, now + seconds))
            if until <= now:
                count, until = 0, now + seconds
            if count >= limit:
                return max(1, int(until - now + .999))
            if key not in self.rows and len(self.rows) >= self.capacity:
                # Do not let a flood of distinct keys evict active throttles.
                for k, (_, expiry) in list(self.rows.items()):
                    if expiry <= now: self.rows.pop(k, None)
                if len(self.rows) >= self.capacity: return seconds
            self.rows[key] = (count + 1, until)
            return 0

    def clear(self, key):
        with self.lock: self.rows.pop(key, None)


login_accounts = WindowLimit()
login_ips = WindowLimit()
actions = WindowLimit()


def fingerprint(secret, value):
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()[:24]


def origin_allowed(headers, configured):
    origin = headers.get('origin')
    if not origin:
        return True  # CLI and trusted native clients still need bearer auth.
    try:
        u = urlsplit(origin)
        if u.scheme not in ('http', 'https') or u.username or u.password or u.path or u.query or u.fragment:
            return False
        return origin in configured or u.netloc.lower() == headers.get('host', '').lower()
    except ValueError:
        return False


class GuardMiddleware:
    def __init__(self, app, origins=()):
        self.app = app
        self.origins = set(origins)

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        path = scope.get('path', '')
        if (path.startswith('/api/') or scope['type'] == 'websocket') and not origin_allowed(headers, self.origins):
            if scope['type'] == 'websocket':
                return await send({'type': 'websocket.close', 'code': 4403})
            return await JSONResponse({'detail': 'Origin tidak diizinkan'}, 403)(scope, receive, send)
        if scope['type'] == 'websocket':
            return await self.app(scope, receive, send)

        # Cap both Content-Length and actual streamed request bytes. Pre-read only
        # write requests into a bounded buffer; no unbounded multipart spooling.
        if scope.get('method') in ('POST', 'PUT', 'PATCH', 'DELETE'):
            if path.startswith('/api/') and headers.get('sec-fetch-site') == 'cross-site':
                return await JSONResponse({'detail': 'Permintaan lintas situs ditolak'}, 403)(scope, receive, send)
            limit = MAX_REQUEST if path in ('/api/messages/attachment', '/api/company/files', '/api/workspace/moments', '/api/workspace/news-with-photo') else 2 * 1024 * 1024
            if path == '/api/sealed/send': limit = 16 * 1024 * 1024
            if path.startswith(('/api/auth/', '/api/security/')): limit = 65536
            if path == '/api/auth/login': limit = 8192
            try:
                if int(headers.get('content-length', '0')) > limit:
                    return await JSONResponse({'detail': 'Permintaan terlalu besar'}, 413)(scope, receive, send)
            except ValueError:
                return await JSONResponse({'detail': 'Content-Length tidak valid'}, 400)(scope, receive, send)
            chunks = bytearray()
            while True:
                msg = await receive()
                if msg['type'] == 'http.disconnect': return
                part = msg.get('body', b'')
                if len(chunks) + len(part) > limit:
                    return await JSONResponse({'detail': 'Permintaan terlalu besar'}, 413)(scope, receive, send)
                chunks.extend(part)
                if not msg.get('more_body'): break
            # Do not retain an extra copy while a parsed file waits in the upload queue.
            body = bytes(chunks)
            del chunks, part, msg
            original = receive
            async def receive_body():
                nonlocal body
                if body is not None:
                    data, body = body, None
                    return {'type': 'http.request', 'body': data, 'more_body': False}
                return await original()
            receive = receive_body

        async def secure_send(message):
            if message['type'] == 'http.response.start':
                h = MutableHeaders(scope=message)
                h['X-Content-Type-Options'] = 'nosniff'
                h['X-Frame-Options'] = 'DENY'
                h['Referrer-Policy'] = 'no-referrer'
                h['Permissions-Policy'] = 'camera=(self), microphone=(self), geolocation=(self), publickey-credentials-create=(self), publickey-credentials-get=(self)'
                if path.startswith('/api/'):
                    h['Cache-Control'] = 'private, no-store'
                    h['Cross-Origin-Resource-Policy'] = 'same-origin'
            await send(message)
        return await self.app(scope, receive, secure_send)
