import sys,os,uvicorn
from pathlib import Path
root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/'backend/tests'),str(root/'backend')]
os.environ.update(PPA_MODE='local',PPA_SEALED_CHAT='1')
from test_messaging import app
from starlette.testclient import TestClient
from fastapi.staticfiles import StaticFiles
with TestClient(app) as c:
 h={'Authorization':'Bearer '+c.post('/api/auth/login',json=dict(email='admin@ppa.local',password='TestOnlyAdmin123!')).json()['access_token']}
 for i in range(2,5):
  assert c.post('/api/admin/users',headers=h,json=dict(name='Test '+str(i),email=f'user{i}@ppa.local',password='TemporaryStaff123!')).status_code==200
  assert c.post('/api/auth/login',json=dict(email=f'user{i}@ppa.local',password='TemporaryStaff123!',new_password='TestOnlyStaff123!')).status_code==200
 assert c.post('/api/groups',headers=h,json=dict(name='Test',member_ids=[2,3])).status_code==200
app.mount('/test',StaticFiles(directory=os.environ['PPA_TEST_DIST'],html=True))
app.mount('/',StaticFiles(directory=root/'frontend/dist',html=True))
tls = os.getenv('PPA_TEST_TLS')
uvicorn.run(app, host='127.0.0.1', port=3813 if tls else 3812, log_level='error',
            access_log=False, ssl_keyfile=tls and tls+'.key', ssl_certfile=tls and tls+'.crt')
