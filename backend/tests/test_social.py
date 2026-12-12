"""Workspace API and authorization regression tests using the disposable fixture."""
import base64, time, unittest, uuid
from fastapi.testclient import TestClient
from test_messaging import app
from app import main, social

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXv8AAAAASUVORK5CYII=')
class SocialTests(unittest.TestCase):
    def test_workspace_privacy_and_poll_integration(self):
        with TestClient(app) as c:
            def login(email,pw):
                r=c.post('/api/auth/login',json={'email':email,'password':pw});self.assertEqual(r.status_code,200,r.text);d=r.json();return d['user']['id'],{'Authorization':'Bearer '+d['access_token']}
            admin,ah=login('admin@ppa.local','TestOnlyAdmin123!')
            def make(name,dept,role='staff'):
                email=name.lower().replace(' ','_')+'_'+uuid.uuid4().hex[:7]+'@ppa.local';pw='WorkspaceTestOnly123!';r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':email,'password':pw,'department':dept,'role':role});self.assertEqual(r.status_code,200,r.text);return login(email,pw)
            manager,mh=make('Social Manager','Social Dept','department_admin');b,bh=make('Social Employee','Social Dept');x,xh=make('Social Other','Different Dept')
            def req(method,path,h,code=200,**kw):
                r=c.request(method,'/api/workspace'+path,headers=h,**kw);self.assertEqual(r.status_code,code,r.text[:500]);return r.json() if r.headers.get('content-type','').startswith('application/json') else r.content
            n={'title':'Safety meeting','body':'Confirm internal announcement','scope':'department','important':True}
            req('POST','/news',bh,403,json=n);req('POST','/news',mh,403,json={**n,'scope':'all'})
            news=req('POST','/news',mh,json=n);nid=news['id'];self.assertEqual(news['ack_total'],2)
            self.assertNotIn(nid,[n['id'] for n in req('GET','/news',xh)])
            req('POST',f'/news/{nid}/comments',xh,404,json={'body':'no access'})
            req('POST',f'/news/{nid}/comments',bh,json={'body':'Understood'});self.assertEqual(req('GET',f'/news/{nid}/comments',bh)[0]['body'],'Understood')
            self.assertEqual(req('PUT',f'/news/{nid}/like',bh,json={'active':True})['likes'],1)
            self.assertEqual(req('PUT',f'/news/{nid}/like',bh,json={'active':True})['likes'],1)
            req('PUT',f'/news/{nid}/ack',bh);req('PUT',f'/news/{nid}/ack',bh)
            self.assertEqual(next(n for n in req('GET','/news',mh) if n['id']==nid)['ack_count'],1)
            req('DELETE',f'/news/{nid}',bh,403)
            pic=req('POST','/news-with-photo',mh,data={'title':'Photo','body':'Activity','scope':'department','important':'false'},files={'file':('sample.png',PNG,'image/png')});pid=pic['id']
            self.assertEqual(req('GET',f'/news/{pid}/media',bh),PNG);req('GET',f'/news/{pid}/media',xh,404);req('DELETE',f'/news/{pid}',mh)
            # Scope and authenticated file access; expiry is enforced server side.
            m=req('POST','/moments',bh,data={'body':'Work activity','scope':'department'},files={'file':('sample.png',PNG,'image/png')});mid=m['id']
            self.assertEqual(m['expires']-m['created'],86400)
            self.assertEqual(req('GET',f'/moments/{mid}/media',mh),PNG)
            req('GET',f'/moments/{mid}/media',xh,404)
            req('POST','/moments',bh,400,data={'body':'','scope':'department'},files={'file':('bad.png',b'<html>bad</html>','image/png')})
            with main.SessionLocal() as db:row=db.get(social.Moment,mid);key=row.storage_key;row.expires=int(time.time())-1;db.commit()
            req('GET',f'/moments/{mid}/media',bh,404);self.assertNotIn(mid,[m['id'] for m in req('GET','/moments',bh)]);self.assertFalse((social.MOMENT_DIR/key).exists())
            # Poll in direct chat; private votes, duplicate/replacement voting, no outsider.
            poll=req('POST','/polls',bh,json={'question':'Shift?','options':['Day','Night'],'kind':'direct','target_id':manager});pid=poll['id']
            r=c.get('/api/messages',headers=mh,params={'recipient_id':b});self.assertEqual(r.json()[-1]['poll_id'],pid);msg=r.json()[-1]['id']
            req('GET',f'/polls/{pid}',xh,404);req('PUT',f'/polls/{pid}/vote',xh,404,json={'choice':0})
            req('PUT',f'/polls/{pid}/vote',mh,400,json={'choice':4});self.assertEqual(req('PUT',f'/polls/{pid}/vote',mh,json={'choice':0})['counts'],[1,0]);self.assertEqual(req('PUT',f'/polls/{pid}/vote',mh,json={'choice':1})['counts'],[0,1]);self.assertEqual(req('PUT',f'/polls/{pid}/vote',mh,json={'choice':1})['total'],1)
            self.assertEqual(c.post(f'/api/messages/{msg}/forward',headers=mh,json={'recipient_id':x}).status_code,400)
            req('PUT',f'/polls/{pid}/close',mh,403);req('PUT',f'/polls/{pid}/close',bh);req('PUT',f'/polls/{pid}/vote',mh,409,json={'choice':0})
            self.assertEqual(c.delete(f'/api/messages/{msg}',headers=bh).status_code,200);req('GET',f'/polls/{pid}',mh,404)
            # Group poll: membership is checked at every API request and removed votes are excluded.
            group=c.post('/api/groups',headers=mh,json={'name':'Social test group','member_ids':[b,x]}).json();gid=group['id']
            p=req('POST','/polls',mh,json={'question':'Meeting time','options':['AM','PM'],'kind':'group','target_id':gid});pid=p['id']
            self.assertEqual(c.get(f'/api/groups/{gid}/messages',headers=bh).json()[-1]['poll_id'],pid)
            req('GET',f'/polls/{pid}',ah,404);req('PUT',f'/polls/{pid}/vote',xh,json={'choice':1})
            self.assertEqual(c.put(f'/api/groups/{gid}/members',headers=mh,json={'name':'Social test group','member_ids':[b]}).status_code,200)
            req('GET',f'/polls/{pid}',xh,404);self.assertEqual(req('GET',f'/polls/{pid}',bh)['total'],0)
            # All anonymous endpoints require auth.
            self.assertEqual(c.get('/api/workspace/news').status_code,401)
            self.assertEqual(c.get('/api/workspace/polls').status_code,401)
