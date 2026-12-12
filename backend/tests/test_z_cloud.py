"""Offline cloud adapter tests, with real boto3 configuration but mocked S3 network.
PostgreSQL DDL compilation is not a live database test.
"""
import base64, io, os, tempfile, time, unittest, uuid
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_mock_engine
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
from test_messaging import app
from app import main, cloud, storage, push

class FakeS3:
    def __init__(self):self.objects={};self.calls=[]
    def put_object(self,**kw):self.calls.append('put');self.objects[kw['Key']]=kw['Body']
    def get_object(self,**kw):
        self.calls.append('get')
        from botocore.exceptions import ClientError
        if kw['Key'] not in self.objects:raise ClientError({'Error':{'Code':'NoSuchKey'}},'GetObject')
        data=self.objects[kw['Key']];return {'Body':io.BytesIO(data),'ContentLength':len(data)}
    def delete_object(self,**kw):self.objects.pop(kw['Key'],None)
    def list_objects_v2(self,**kw):return {'KeyCount':len(self.objects)}

class CloudTests(unittest.TestCase):
    def test_config_and_postgres_ddl(self):
        with patch.object(cloud,'CLOUD',True):
            url=cloud.database_url('postgresql://example:example@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require')
            self.assertEqual(url.drivername,'postgresql+psycopg');self.assertEqual(url.query['sslmode'],'verify-full');self.assertEqual(url.query['channel_binding'],'require')
            with self.assertRaises(RuntimeError):cloud.database_url('sqlite:///bad.db')
        for table in main.Base.metadata.sorted_tables:
            sql=str(CreateTable(table).compile(dialect=postgresql.dialect()));self.assertIn('CREATE TABLE',sql)
        with patch.dict(os.environ,{'AWS_ENDPOINT_URL_S3':'https://br-example.storage.c-2.ap-southeast-1.aws.neon.tech','AWS_REGION':'ap-southeast-1','AWS_ACCESS_KEY_ID':'test-only','AWS_SECRET_ACCESS_KEY':'test-only'}),patch.object(storage,'CLIENT',None):
            client=storage.s3_client();self.assertEqual(client.meta.config.s3['addressing_style'],'path');self.assertEqual(client.meta.config.signature_version,'s3v4')
        with tempfile.TemporaryDirectory() as t,patch.object(push,'KEY_PATH',Path(t)/'original.pem'),patch.object(push.tempfile,'gettempdir',return_value=t):
            push.configure_cloud_key('test-only-high-entropy-secret-0123456789');a=push.public_key();push.KEY_PATH.unlink();push.configure_cloud_key('test-only-high-entropy-secret-0123456789');self.assertEqual(a,push.public_key())
    def test_cloud_edge_cookie_and_origin(self):
        # Wrap local test app in Render ingress middleware, emulating HTTP from its edge.
        with TestClient(cloud.RenderEdge(app,{'ppa-test.onrender.com'}),base_url='http://ppa-test.onrender.com') as c:
            self.assertEqual(c.get('/api/health').status_code,200)
            self.assertEqual(c.get('/api/auth/me',headers={'Host':'other.example'}).status_code,403)
            self.assertEqual(c.get('/api/auth/me',headers={'Origin':'https://other.example'}).status_code,403)
            r=c.post('/api/auth/login',headers={'Origin':'https://ppa-test.onrender.com','X-PPA-Client':'web','Sec-Fetch-Site':'same-origin'},json={'email':'admin@ppa.local','password':'TestOnlyAdmin123!','browser':True});self.assertEqual(r.status_code,200,r.text);self.assertIn('Secure',r.headers['set-cookie']);self.assertIn('HttpOnly',r.headers['set-cookie']);self.assertIn('Strict-Transport-Security',r.headers)
            cookie=r.headers['set-cookie'].split(';')[0];uid=r.json()['user']['id']
            with c.websocket_connect('ws://ppa-test.onrender.com/ws',headers={'Origin':'https://ppa-test.onrender.com','Cookie':cookie}) as ws:
                ws.send_json({'cookie':True,'user_id':uid});self.assertEqual(ws.receive_json()['type'],'system');ws.send_json({'type':'ping'});self.assertEqual(ws.receive_json()['type'],'pong')
    def test_private_s3_routes(self):
        fake=FakeS3()
        with patch.object(storage,'S3_MODE',True),patch.object(storage,'CLIENT',fake),TestClient(app) as c:
            def login(email,pw):
                r=c.post('/api/auth/login',json={'email':email,'password':pw});self.assertEqual(r.status_code,200,r.text);return {'Authorization':'Bearer '+r.json()['access_token']},r.json()['user']['id']
            admin,aid=login('admin@ppa.local','TestOnlyAdmin123!');pw='TestCloudStaff42!';email='cloud_'+uuid.uuid4().hex+'@ppa.local';r=c.post('/api/admin/users',headers=admin,json={'email':email,'password':pw,'name':'Cloud Test','department':'Warehouse','role':'staff'});self.assertEqual(r.status_code,200,r.text);staff,sid=login(email,pw)
            outsider_email='other_'+uuid.uuid4().hex+'@ppa.local';r=c.post('/api/admin/users',headers=admin,json={'email':outsider_email,'password':pw,'name':'Cloud Recipient','department':'Planning','role':'staff'});self.assertEqual(r.status_code,200,r.text);recipient=r.json()['id']
            r=c.post('/api/messages/attachment',headers=admin,data={'recipient_id':recipient},files={'file':('demo.txt',b'cloud test','text/plain')});self.assertEqual(r.status_code,200,r.text);fid=r.json()['attachment']['id'];path=f'/api/attachments/{fid}'
            n=len(fake.calls);self.assertEqual(c.get(path,headers=staff).status_code,404);self.assertEqual(c.get(path).status_code,401);self.assertEqual(len(fake.calls),n)
            r=c.get(path,headers={**admin,'Range':'bytes=0-4'});self.assertEqual(r.status_code,206,r.text);self.assertEqual(r.content,b'cloud');self.assertEqual(r.headers['content-range'],'bytes 0-4/10')
            self.assertEqual(c.get(path,headers=admin).content,b'cloud test')
            self.assertEqual(c.get(path,headers={**admin,'Range':'bytes=99-'}).status_code,416)
            r=c.post('/api/company/files',headers=admin,data={'scope':'all'},files={'file':('doc.txt',b'file','text/plain')});self.assertEqual(r.status_code,200,r.text);f=r.json()['id'];self.assertEqual(c.get(f'/api/company/files/{f}',headers=staff).content,b'file');self.assertEqual(c.delete(f'/api/company/files/{f}',headers=admin).status_code,200)
            png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j+uoAAAAASUVORK5CYII=');uri='data:image/png;base64,'+base64.b64encode(png).decode()
            r=c.put('/api/profile',headers=staff,json={'status':'Cloud profile','avatar':uri,'cover':uri});self.assertEqual(r.status_code,200,r.text);avatar=r.json()['avatar'];cover=r.json()['cover'];self.assertTrue(avatar.startswith('/api/users/'));self.assertEqual(c.get(avatar,headers=admin).content,png);self.assertEqual(c.get(cover).status_code,401)
            r=c.put('/api/profile',headers=staff,json={'status':'Updated','avatar':avatar,'cover':cover});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['avatar'],avatar)
            r=c.post('/api/workspace/moments',headers=staff,data={'body':'Cloud','scope':'all'},files={'file':('pic.png',png,'image/png')});self.assertEqual(r.status_code,200,r.text);mid=r.json()['id'];self.assertEqual(c.get(f'/api/workspace/moments/{mid}/media',headers=admin).content,png);self.assertEqual(c.delete(f'/api/workspace/moments/{mid}',headers=staff).status_code,200)
            r=c.post('/api/workspace/news-with-photo',headers=admin,data={'title':'Cloud test','body':'News','scope':'all'},files={'file':('pic.png',png,'image/png')});self.assertEqual(r.status_code,200,r.text);nid=r.json()['id'];self.assertEqual(c.get(f'/api/workspace/news/{nid}/media',headers=staff).content,png);self.assertEqual(c.delete(f'/api/workspace/news/{nid}',headers=admin).status_code,200)
            with patch.dict(os.environ,{'PPA_TURN_URLS':'turns:turn.example:5349','PPA_TURN_SECRET':'test-only-secret-longer-than-thirty-two','PPA_STUN_URLS':'stun:stun.example:3478'}):
                d=c.get('/api/calls/ice-config',headers=staff).json();self.assertTrue(d['turn_configured']);self.assertEqual(len(d['iceServers']),2);self.assertNotIn(os.environ['PPA_TURN_SECRET'],str(d));self.assertEqual(c.get('/api/calls/ice-config').status_code,401)
            self.assertTrue(all(k.startswith(('attachments/','profiles/')) for k in fake.objects))
