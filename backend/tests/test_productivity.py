"""V2.8 authorization, progress and routing regression tests."""
import time, unittest, uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from test_messaging import app
from app import main, productivity

class ProductivityTests(unittest.TestCase):
    def test_calendar_tasks_and_application_links(self):
        with TestClient(app) as c, patch.object(productivity,'notify_devices') as notify:
            def login(email,pw):
                r=c.post('/api/auth/login',json={'email':email,'password':pw});self.assertEqual(r.status_code,200,r.text);d=r.json();return d['user']['id'],{'Authorization':'Bearer '+d['access_token']}
            a,ah=login('admin@ppa.local','TestOnlyAdmin123!')
            def make(name,dep,role='staff'):
                email='v28_'+uuid.uuid4().hex[:10]+'@ppa.local';pw='TestOnlyProductivity123!';r=c.post('/api/admin/users',headers=ah,json={'name':name,'email':email,'password':pw,'department':dep,'role':role});self.assertEqual(r.status_code,200,r.text);return login(email,pw)
            m,mh=make('Planning Manager','Planning','department_admin');b,bh=make('Planning Staff','Planning');x,xh=make('Other Staff','Different')
            def req(method,path,h=None,code=200,**kw):
                r=c.request(method,'/api/productivity'+path,headers=h or {},**kw);self.assertEqual(r.status_code,code,r.text[:400]);return r.json()
            now=int(time.time());window={'start':now-86400,'end':now+86400};base={'title':'Plan meeting','description':'Internal detail','start':now+3600,'end':now+7200,'place':'Meeting room','scope':'personal'}
            p=req('POST','/agenda',bh,json=base);pid=p['id'];self.assertIn(pid,[r['id'] for r in req('GET','/agenda',bh,params=window)])
            self.assertNotIn(pid,[r['id'] for r in req('GET','/agenda',ah,params=window)])
            req('DELETE',f'/agenda/{pid}',mh,404);req('POST','/agenda',bh,403,json={**base,'scope':'all'});req('POST','/agenda',mh,403,json={**base,'scope':'all'});req('POST','/agenda',bh,400,json={**base,'end':now})
            e=req('POST','/agenda',mh,json={**base,'scope':'department'});eid=e['id'];self.assertIn(eid,[r['id'] for r in req('GET','/agenda',bh,params=window)]);self.assertNotIn(eid,[r['id'] for r in req('GET','/agenda',xh,params=window)]);req('PUT',f'/agenda/{eid}',bh,403,json={**base,'scope':'department'});req('PUT',f'/agenda/{eid}',mh,json={**base,'scope':'department','title':'Updated'});req('PUT',f'/agenda/{eid}',mh,400,json=base)
            all_e=req('POST','/agenda',ah,json={**base,'scope':'all'});self.assertIn(all_e['id'],[r['id'] for r in req('GET','/agenda',xh,params=window)])
            req('GET','/agenda',xh,400,params={'start':now,'end':now+100*86400})
            task={'title':'Private assignment','description':'Prepare report','assignee_id':b,'due':now+86400,'priority':'high','checklist':['Draft','Review']}
            req('POST','/tasks',xh,403,json=task);req('POST','/tasks',mh,403,json={**task,'assignee_id':x});req('POST','/tasks',mh,400,json={**task,'checklist':['Same','same']})
            r=req('POST','/tasks',mh,json=task);tid=r['id'];notify.assert_called_once_with([b],'task');self.assertNotIn(task['title'],str(main.push_payload('task')))
            self.assertIn(tid,[t['id'] for t in req('GET','/tasks',bh)]);self.assertNotIn(tid,[t['id'] for t in req('GET','/tasks',xh)]);self.assertNotIn(tid,[t['id'] for t in req('GET','/tasks',ah)])
            req('PUT',f'/tasks/{tid}/status',xh,404,json={'status':'done'});req('PUT',f'/tasks/{tid}/status',mh,403,json={'status':'doing'});req('PUT',f'/tasks/{tid}/status',bh,409,json={'status':'done'})
            req('PUT',f'/tasks/{tid}/status',bh,json={'status':'doing'});req('DELETE',f'/tasks/{tid}',bh,403);req('PUT',f'/tasks/{tid}',bh,403,json={k:task[k] for k in ('title','description','due','priority')})
            for i in r['checklist']:req('PUT',f'/tasks/{tid}/checklist/{i["id"]}',bh,json={'done':True})
            self.assertEqual(req('PUT',f'/tasks/{tid}/status',bh,json={'status':'done'})['status'],'done')
            self.assertEqual(req('PUT',f'/tasks/{tid}/checklist/{r["checklist"][0]["id"]}',bh,json={'done':False})['status'],'doing')
            self.assertEqual([u['id'] for u in req('GET','/assignees',bh)],[b]);self.assertNotIn(x,[u['id'] for u in req('GET','/assignees',mh)])
            links={'title':'Internal application','description':'Planning portal','category':'Planning','url':'https://example.com/planning','scope':'department'}
            req('POST','/apps',bh,403,json=links);req('POST','/apps',mh,403,json={**links,'scope':'all'})
            for bad in ['javascript:alert(1)','http://example.com','https://user:secret@example.com','https://example.com:bad','https://example.com\\@evil.test','https://%65xample.com','https://bad|host.com']:
                req('POST','/apps',mh,400,json={**links,'url':bad})
            link=req('POST','/apps',mh,json=links);lid=link['id'];self.assertIn(lid,[v['id'] for v in req('GET','/apps',bh)]);self.assertNotIn(lid,[v['id'] for v in req('GET','/apps',xh)])
            req('DELETE',f'/apps/{lid}',xh,404);req('DELETE',f'/apps/{lid}',bh,403);req('PUT',f'/apps/{lid}',mh,json={**links,'title':'Renamed'});req('DELETE',f'/apps/{lid}',mh)
            global_link=req('POST','/apps',ah,json={**links,'scope':'all'});self.assertIn(global_link['id'],[v['id'] for v in req('GET','/apps',xh)])
            for path in ['/tasks','/assignees','/apps','/agenda?start=0&end=100']:req('GET',path,code=401)
            with main.SessionLocal() as db:
                u=db.get(main.User,m);u.department='Different';u.role='staff';db.commit()
            self.assertNotIn(eid,[v['id'] for v in req('GET','/agenda',mh,params=window)]);self.assertNotIn(tid,[v['id'] for v in req('GET','/tasks',mh)]);req('PUT',f'/tasks/{tid}/status',mh,404,json={'status':'done'})
            self.assertIn(tid,[v['id'] for v in req('GET','/tasks',bh)]);req('DELETE',f'/agenda/{pid}',bh)
