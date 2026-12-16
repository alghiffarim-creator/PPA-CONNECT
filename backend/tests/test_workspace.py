import unittest
from test_messaging import app
from fastapi.testclient import TestClient

class WorkspaceTest(unittest.TestCase):
    def test_group_company_call(self):
        with TestClient(app) as c:
            def login(email,pw):
                r=c.post('/api/auth/login',json={'email':email,'password':pw});self.assertEqual(r.status_code,200,r.text);d=r.json();return d['user']['id'],{'Authorization':'Bearer '+d['access_token']}
            a,ah=login('admin@ppa.local','TestOnlyAdmin123!')
            for name,dept,role in [('ws_b','IT','staff'),('ws_c','HR','staff'),('ws_d','HR','department_admin')]:
                r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':name+'@ppa.local','password':'TestOnlyStaff123!','department':dept,'role':role});self.assertEqual(r.status_code,200,r.text)
            b,bh=login('ws_b@ppa.local','TestOnlyStaff123!');d,dh=login('ws_c@ppa.local','TestOnlyStaff123!');e,eh=login('ws_d@ppa.local','TestOnlyStaff123!')
            r=c.post('/api/groups',headers=ah,json={'name':'Test group','member_ids':[b]});self.assertEqual(r.status_code,200,r.text);g=r.json()['id'];path=f'/api/groups/{g}/messages'
            self.assertEqual(c.post(path,headers=bh,json={'body':'Hello group'}).status_code,200)
            self.assertEqual(c.get(path,headers=ah).json()[0]['body'],'Hello group');self.assertEqual(c.get(path,headers=dh).status_code,404);self.assertEqual(c.get('/api/groups',headers=dh).json(),[])
            self.assertEqual(c.put(f'/api/groups/{g}/members',headers=bh,json={'name':'x','member_ids':[d]}).status_code,403)
            self.assertEqual(c.put(f'/api/groups/{g}/members',headers=ah,json={'name':'New name','member_ids':[d]}).status_code,200);self.assertEqual(c.get(path,headers=bh).status_code,404);self.assertEqual(c.get(path,headers=dh).status_code,200)
            file={'file':('hello.txt',b'hello','text/plain')};url='/api/company/files'
            self.assertEqual(c.post(url,headers=bh,files=file).status_code,403);self.assertEqual(c.post(url,headers=eh,files=file,data={'scope':'all'}).status_code,403)
            r=c.post(url,headers=ah,files=file,data={'scope':'department'});self.assertEqual(r.status_code,200,r.text);f=r.json()['id'];self.assertEqual(c.get(f'{url}/{f}',headers=bh).content,b'hello');self.assertEqual(c.get(f'{url}/{f}',headers=dh).status_code,404);self.assertEqual(c.delete(f'{url}/{f}',headers=bh).status_code,404)
            self.assertEqual(c.delete(f'{url}/{f}',headers=ah).status_code,200)
            r=c.post(url,headers=ah,files=file,data={'scope':'all'});self.assertEqual(r.status_code,200,r.text);self.assertEqual(c.get(f'{url}/{r.json()["id"]}',headers=dh).content,b'hello')
            r=c.post('/api/calls',headers=ah,json={'recipient_id':b,'kind':'audio','sdp':'v=0\r\n'});self.assertEqual(r.status_code,200,r.text);cid=r.json()['id'];p=f'/api/calls/{cid}'
            self.assertEqual(c.get(p,headers=dh).status_code,404);self.assertEqual(c.get('/api/calls',headers=dh).json(),[]);self.assertEqual(c.post(p+'/accept',headers=ah,json={'sdp':'v=0'}).status_code,409)
            batch={'events':[{'nonce':'late-ice','type':'ice','value':{'candidate':'candidate:test','sdpMid':'0'}}]}
            for _ in range(2):
                self.assertEqual(c.post(p+'/sync',headers=ah,json=batch).status_code,200)
            self.assertEqual(c.post(p+'/sync',headers=dh,json={}).status_code,404)
            events=c.post(p+'/sync',headers=bh,json={}).json()['events']
            self.assertEqual([e['event'] for e in events],batch['events'])
            self.assertEqual(c.post(p+'/sync',headers=bh,json={'cursor':events[0]['id']}).json()['events'],[])
            self.assertEqual(c.post(p+'/accept',headers=bh,json={'sdp':'v=0\r\n'}).status_code,200);self.assertEqual(c.get(p,headers=ah).json()['state'],'accepted');self.assertEqual(c.post(p+'/end',headers=dh).status_code,404);self.assertEqual(c.post(p+'/end',headers=ah).status_code,200);self.assertIsNone(c.get(p,headers=bh).json()['offer'])
if __name__=='__main__':unittest.main()
