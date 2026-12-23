"""Cloud configuration. No automatic fallback to ephemeral local storage."""
import os, re, logging
from urllib.parse import urlsplit
from sqlalchemy.engine import make_url
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

CLOUD = os.getenv('PPA_MODE','local') == 'cloud'
if os.getenv('PPA_MODE','local') not in ('local','cloud'):
    raise RuntimeError('PPA_MODE must be local or cloud')

def database_url(raw):
    # Only the isolated Railway test container can select this fixed peer-auth socket.
    if (CLOUD and os.getenv('RAILWAY_SERVICE_NAME') == 'ppa-2fa-test'
            and os.getenv('RAILWAY_ENVIRONMENT_NAME') == 'staging'
            and raw == 'postgresql+psycopg://ppa@/ppa_test?host=/run/ppa-test'):
        return make_url(raw)
    url=make_url(raw)
    if url.drivername in ('postgres','postgresql','postgresql+psycopg'):
        url=url.set(drivername='postgresql+psycopg')
        if CLOUD:
            host=(url.host or '').lower()
            if any(k in url.query for k in ('host','hostaddr','port','service','servicefile')):
                raise RuntimeError('Database connection routing overrides are not allowed')
            if re.fullmatch(r'[a-z0-9.-]+\.neon\.tech',host):
                # Keep public Neon connections verified against system trust roots.
                url=url.update_query_dict({'sslmode':'verify-full','sslrootcert':'system'})
            elif os.getenv('RAILWAY_PROJECT_ID') and re.fullmatch(r'[a-z0-9-]+\.railway\.internal',host):
                # Railway's standard SSL-enabled Postgres template uses an internal
                # certificate. Require TLS inside the isolated WireGuard network;
                # never apply this policy to arbitrary public hosts.
                url=url.difference_update_query(['sslrootcert']).update_query_dict({'sslmode':'require'})
            else:
                raise RuntimeError('Use a Neon endpoint or a private Railway PostgreSQL endpoint')
        elif 'sslmode' not in url.query:
            url=url.update_query_dict({'sslmode':'require'})
        return url
    if CLOUD:raise RuntimeError('Cloud mode requires a PostgreSQL DATABASE_URL')
    return url

def public_hosts():
    values=[os.getenv('RENDER_EXTERNAL_HOSTNAME',''),os.getenv('RAILWAY_PUBLIC_DOMAIN',''),*os.getenv('PPA_PUBLIC_HOSTS','').split(',')]
    hosts={s.strip().lower() for s in values if s.strip()}
    if not hosts or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',s) for s in hosts):
        raise RuntimeError('Cloud mode requires a public hostname in PPA_PUBLIC_HOSTS (hostname only)')
    return hosts

class RenderEdge:
    """Only for Render or Railway managed public HTTPS ingress, not an exposed bare HTTP port.
    Ignore untrusted forwarded headers; do not infer a client IP from them.
    The managed edge terminates public TLS before reaching this service.
    """
    def __init__(self, app, hosts): self.app=app;self.hosts=set(hosts)
    async def __call__(self,scope,receive,send):
        if scope['type'] not in ('http','websocket'):return await self.app(scope,receive,send)
        headers=Headers(scope=scope);host=headers.get('host','').lower()
        if scope['type']=='http' and scope.get('path')=='/api/health' and scope.get('method') in ('GET','HEAD'):
            return await self.app(scope,receive,send)
        if host not in self.hosts or (headers.get('origin') and headers['origin']!='https://'+host):
            if scope['type']=='websocket':return await send({'type':'websocket.close','code':4403})
            return await JSONResponse({'detail':'Host atau origin tidak diizinkan'},403)(scope,receive,send)
        scope=dict(scope,scheme='wss' if scope['type']=='websocket' else 'https')
        async def secure_send(msg):
            if msg['type']=='http.response.start':
                h=MutableHeaders(scope=msg)
                h['Strict-Transport-Security']='max-age=31536000'
                wasm = " 'wasm-unsafe-eval'" if os.getenv("PPA_SEALED_CHAT") == "1" else ""
                if 'Content-Security-Policy' not in h:h['Content-Security-Policy']=("default-src 'self'; script-src 'self'"+wasm+"; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob: data:; connect-src 'self' wss://"+host+"; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
                if scope.get('path') in ('/','/index.html','/sw.js','/manifest.webmanifest'):h['Cache-Control']='no-store'
                if scope.get('path')=='/sw.js':h['Service-Worker-Allowed']='/'
            await send(msg)
        return await self.app(scope,receive,secure_send)
