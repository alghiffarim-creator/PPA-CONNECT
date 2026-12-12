"""V2.8: additive calendar, tasks and approved application links.
No location collection; every read and mutation is authenticated and scoped.
"""
import time, ipaddress, re
from urllib.parse import urlsplit
from typing import Literal
from fastapi import BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, BigInteger, String, Text, Boolean, ForeignKey, or_, and_
from sqlalchemy.orm import Session
from .main import (app, Base, engine, User, db_session, current_user, audit,
                   actions, enforce_limit, notify_devices, SessionLocal)

class Agenda(Base):
    __tablename__ = 'productivity_agenda'
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    description = Column(Text, nullable=False)
    start = Column(BigInteger, nullable=False, index=True)
    end = Column(BigInteger, nullable=False)
    place = Column(String(160), nullable=False)
    scope = Column(String(120), nullable=False, index=True)

class Task(Base):
    __tablename__ = 'productivity_tasks'
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    assignee_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    description = Column(Text, nullable=False)
    due = Column(BigInteger, nullable=False, index=True)
    priority = Column(String(12), nullable=False)
    status = Column(String(16), nullable=False, default='todo')
    created = Column(Integer, nullable=False)

class TaskItem(Base):
    __tablename__ = 'productivity_task_items'
    id = Column(Integer, primary_key=True)
    task_id = Column(Integer, ForeignKey('productivity_tasks.id'), nullable=False, index=True)
    label = Column(String(160), nullable=False)
    done = Column(Boolean, nullable=False, default=False)

class AppLink(Base):
    __tablename__ = 'productivity_apps'
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    title = Column(String(100), nullable=False)
    description = Column(String(300), nullable=False)
    url = Column(Text, nullable=False)
    category = Column(String(60), nullable=False)
    scope = Column(String(120), nullable=False, index=True)

ROOT = '/api/productivity'

class AgendaIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default='', max_length=3000)
    start: int = Field(ge=0, le=4102444800)
    end: int = Field(ge=0, le=4102444800)
    place: str = Field(default='', max_length=160)
    scope: Literal['personal','department','all'] = 'personal'

class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default='', max_length=3000)
    due: int = Field(ge=0, le=4102444800)
    priority: Literal['low','normal','high'] = 'normal'
    assignee_id: int = Field(gt=0)
    checklist: list[str] = Field(default_factory=list, max_length=20)

class TaskEdit(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default='', max_length=3000)
    due: int = Field(ge=0, le=4102444800)
    priority: Literal['low','normal','high'] = 'normal'

class TaskStatus(BaseModel):
    status: Literal['todo','doing','done']

class ItemIn(BaseModel):
    done: bool

class LinkIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default='', max_length=300)
    url: str = Field(min_length=9, max_length=2048)
    category: str = Field(default='Internal', max_length=60)
    scope: Literal['department','all'] = 'department'


def clean(value, limit):
    value=value.strip()
    if not value or len(value)>limit: raise HTTPException(400,'Isi kosong atau terlalu panjang')
    return value

def rate(user, key, count=40):
    enforce_limit(actions,(user.id,'productivity_'+key),count,60)

def visibility(model,user):
    return or_(and_(model.owner_id==user.id,model.scope=='personal'), model.scope=='all', model.scope=='dept:'+str(user.department))

def visible(row,user):
    return bool(row and ((row.owner_id==user.id and row.scope=='personal') or row.scope=='all' or row.scope=='dept:'+str(user.department)))

def scope_for(value,user,personal=False):
    if personal and value=='personal': return 'personal'
    if value=='department' and user.role in ('admin','department_admin'): return 'dept:'+str(user.department)
    if value=='all' and user.role=='admin': return 'all'
    raise HTTPException(403,'Lingkup ini tidak diizinkan')

def can_manage(row,user,personal=False):
    if personal and row.scope=='personal': return row.owner_id==user.id
    if user.role=='admin': return True
    return user.role=='department_admin' and row.owner_id==user.id and row.scope=='dept:'+str(user.department)

def name(db,uid):
    u=db.get(User,uid)
    return u.name if u else 'Pengguna'

def agenda_dict(db,r,user):
    return dict(id=r.id,title=r.title,description=r.description,start=r.start,end=r.end,place=r.place,scope=r.scope,owner_id=r.owner_id,owner_name=name(db,r.owner_id),can_edit=can_manage(r,user,True))

def agenda_values(data,user):
    if data.end<=data.start or data.end-data.start>31*86400: raise HTTPException(400,'Waktu akhir harus setelah mulai; durasi maksimal 31 hari')
    return dict(title=clean(data.title,160),description=data.description.strip(),start=data.start,end=data.end,place=data.place.strip(),scope=scope_for(data.scope,user,True))

@app.get(ROOT+'/agenda')
def agenda_list(start:int=Query(ge=0,le=4102444800),end:int=Query(ge=0,le=4102444800),db:Session=Depends(db_session),user:User=Depends(current_user)):
    if end<=start or end-start>93*86400:raise HTTPException(400,'Rentang agenda maksimal 93 hari')
    rows=db.query(Agenda).filter(visibility(Agenda,user),Agenda.start<end,Agenda.end>start).order_by(Agenda.start,Agenda.id).limit(501).all()
    if len(rows)>500:raise HTTPException(400,'Terlalu banyak agenda. Persempit rentang tanggal.')
    return [agenda_dict(db,r,user) for r in rows]

@app.post(ROOT+'/agenda')
def agenda_create(data:AgendaIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'agenda',20)
    r=Agenda(owner_id=user.id,**agenda_values(data,user));db.add(r);db.flush();audit(db,user.id,'agenda_create',r.id);db.commit();return agenda_dict(db,r,user)

@app.put(ROOT+'/agenda/{rid}')
def agenda_edit(rid:int,data:AgendaIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'agenda',20);r=db.get(Agenda,rid)
    if not visible(r,user):raise HTTPException(404,'Agenda tidak ditemukan')
    if not can_manage(r,user,True):raise HTTPException(403,'Tidak diizinkan')
    values=agenda_values(data,user)
    # Do not silently move an agenda to another audience on edit.
    if values['scope']!=r.scope:raise HTTPException(400,'Lingkup agenda tidak dapat diubah. Buat agenda baru.')
    for k,v in values.items():setattr(r,k,v)
    audit(db,user.id,'agenda_edit',rid);db.commit();return agenda_dict(db,r,user)

@app.delete(ROOT+'/agenda/{rid}')
def agenda_delete(rid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'agenda',20);r=db.get(Agenda,rid)
    if not visible(r,user):raise HTTPException(404,'Agenda tidak ditemukan')
    if not can_manage(r,user,True):raise HTTPException(403,'Tidak diizinkan')
    db.delete(r);audit(db,user.id,'agenda_delete',rid);db.commit();return {'ok':True}

def assignable(db,user,active_only=True):
    q=db.query(User)
    if active_only:q=q.filter(User.active==True)
    if user.role=='admin':return q
    if user.role=='department_admin':return q.filter(or_(User.id==user.id,and_(User.department==user.department,User.role!='admin')))
    return q.filter(User.id==user.id)

def task_can_manage(r,user,db):
    if r.owner_id!=user.id:return False
    if r.assignee_id==user.id:return True
    return assignable(db,user,active_only=False).filter(User.id==r.assignee_id).first() is not None

def task_access(db,rid,user):
    r=db.get(Task,rid)
    if not r or (r.assignee_id!=user.id and not task_can_manage(r,user,db)):raise HTTPException(404,'Tugas tidak ditemukan')
    return r

def task_dict(db,r,user):
    items=db.query(TaskItem).filter_by(task_id=r.id).order_by(TaskItem.id).all()
    return dict(id=r.id,title=r.title,description=r.description,due=r.due,priority=r.priority,status=r.status,created=r.created,owner_id=r.owner_id,owner_name=name(db,r.owner_id),assignee_id=r.assignee_id,assignee_name=name(db,r.assignee_id),can_manage=task_can_manage(r,user,db),can_update=r.assignee_id==user.id,checklist=[dict(id=x.id,label=x.label,done=x.done) for x in items])

@app.get(ROOT+'/assignees')
def task_assignees(db:Session=Depends(db_session),user:User=Depends(current_user)):
    return [dict(id=u.id,name=u.name,department=u.department) for u in assignable(db,user).order_by(User.name).all()]

@app.get(ROOT+'/tasks')
def task_list(db:Session=Depends(db_session),user:User=Depends(current_user)):
    # Re-evaluate the manager's role and the assignee's department at read time.
    ids=assignable(db,user,active_only=False).with_entities(User.id).subquery()
    rows=db.query(Task).filter(or_(Task.assignee_id==user.id,and_(Task.owner_id==user.id,Task.assignee_id.in_(ids.select())))).order_by(Task.due,Task.id).limit(501).all()
    if len(rows)>500:raise HTTPException(409,'Batas 500 tugas tercapai; arsipkan tugas lama melalui pengelola.')
    return [task_dict(db,r,user) for r in rows]

def task_push(rid):
    with SessionLocal() as db:
        r=db.get(Task,rid)
        if not r or r.owner_id==r.assignee_id:return
        uid=r.assignee_id
    notify_devices([uid],'task')

@app.post(ROOT+'/tasks')
def task_create(data:TaskIn,background:BackgroundTasks,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'task_create',20)
    if not assignable(db,user).filter(User.id==data.assignee_id).first():raise HTTPException(403,'Penanggung jawab tidak diizinkan')
    labels=[clean(x,160) for x in data.checklist]
    if len({x.casefold() for x in labels})!=len(labels):raise HTTPException(400,'Checklist tidak boleh duplikat')
    if db.query(Task).filter(Task.owner_id==user.id).count()>=250 or db.query(Task).filter(Task.assignee_id==data.assignee_id).count()>=250:raise HTTPException(409,'Batas tugas tercapai; hapus tugas lama yang tidak diperlukan')
    r=Task(owner_id=user.id,assignee_id=data.assignee_id,title=clean(data.title,160),description=data.description.strip(),due=data.due,priority=data.priority,status='todo',created=int(time.time()));db.add(r);db.flush()
    for label in labels:db.add(TaskItem(task_id=r.id,label=label,done=False))
    audit(db,user.id,'task_create',r.id);db.commit()
    background.add_task(task_push,r.id)
    return task_dict(db,r,user)

@app.put(ROOT+'/tasks/{rid}')
def task_edit(rid:int,data:TaskEdit,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'task_edit');r=task_access(db,rid,user)
    if not task_can_manage(r,user,db):raise HTTPException(403,'Hanya pembuat dapat mengedit tugas')
    r.title=clean(data.title,160);r.description=data.description.strip();r.due=data.due;r.priority=data.priority
    audit(db,user.id,'task_edit',rid);db.commit();return task_dict(db,r,user)

@app.put(ROOT+'/tasks/{rid}/status')
def task_status(rid:int,data:TaskStatus,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'task_progress',100);r=task_access(db,rid,user)
    if r.assignee_id!=user.id:raise HTTPException(403,'Hanya penanggung jawab dapat mengubah progres')
    if data.status=='done' and db.query(TaskItem).filter_by(task_id=rid,done=False).first():raise HTTPException(409,'Selesaikan semua checklist terlebih dahulu')
    r.status=data.status;audit(db,user.id,'task_status',rid);db.commit();return task_dict(db,r,user)

@app.put(ROOT+'/tasks/{rid}/checklist/{iid}')
def task_item(rid:int,iid:int,data:ItemIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'task_progress',100);r=task_access(db,rid,user)
    if r.assignee_id!=user.id:raise HTTPException(403,'Hanya penanggung jawab dapat mengubah checklist')
    item=db.get(TaskItem,iid)
    if not item or item.task_id!=rid:raise HTTPException(404,'Checklist tidak ditemukan')
    item.done=data.done
    if not data.done and r.status=='done':r.status='doing'
    db.commit();return task_dict(db,r,user)

@app.delete(ROOT+'/tasks/{rid}')
def task_delete(rid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'task_edit');r=task_access(db,rid,user)
    if not task_can_manage(r,user,db):raise HTTPException(403,'Hanya pembuat dapat menghapus tugas')
    db.query(TaskItem).filter_by(task_id=rid).delete();db.delete(r);audit(db,user.id,'task_delete',rid);db.commit();return {'ok':True}

def clean_url(url):
    url=url.strip()
    try:
        if any(ord(c)<=32 or ord(c)==127 or c=='\\' for c in url):raise ValueError()
        p=urlsplit(url)
        if p.scheme.lower()!='https' or not p.hostname or p.username is not None or p.password is not None:raise ValueError()
        if p.port is not None and not 1<=p.port<=65535:raise ValueError()
        if '%' in p.netloc:raise ValueError()
        host=p.hostname.rstrip('.')
        try:ipaddress.ip_address(host)
        except ValueError:
            if len(host)>253 or not all(re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?',part) for part in host.split('.')):raise ValueError()
    except (ValueError,UnicodeError):raise HTTPException(400,'Gunakan tautan HTTPS yang valid tanpa kredensial')
    return url

def link_dict(r,user):
    return dict(id=r.id,title=r.title,description=r.description,url=r.url,category=r.category,scope=r.scope,can_edit=can_manage(r,user))

def link_values(data,user):
    return dict(title=clean(data.title,100),description=data.description.strip(),url=clean_url(data.url),category=clean(data.category,60),scope=scope_for(data.scope,user))

@app.get(ROOT+'/apps')
def apps_list(db:Session=Depends(db_session),user:User=Depends(current_user)):
    return [link_dict(r,user) for r in db.query(AppLink).filter(visibility(AppLink,user)).order_by(AppLink.category,AppLink.title).limit(250).all()]

@app.post(ROOT+'/apps')
def apps_create(data:LinkIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'links',20);values=link_values(data,user)
    if db.query(AppLink).count()>=250:raise HTTPException(409,'Batas tautan tercapai')
    r=AppLink(owner_id=user.id,**values);db.add(r);db.flush();audit(db,user.id,'app_link_create',r.id);db.commit();return link_dict(r,user)

@app.put(ROOT+'/apps/{rid}')
def apps_edit(rid:int,data:LinkIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'links',20);r=db.get(AppLink,rid)
    if not visible(r,user):raise HTTPException(404,'Tautan tidak ditemukan')
    if not can_manage(r,user):raise HTTPException(403,'Tidak diizinkan')
    values=link_values(data,user)
    if values['scope']!=r.scope:raise HTTPException(400,'Lingkup tautan tidak dapat diubah. Buat tautan baru.')
    for k,v in values.items():setattr(r,k,v)
    audit(db,user.id,'app_link_edit',rid);db.commit();return link_dict(r,user)

@app.delete(ROOT+'/apps/{rid}')
def apps_delete(rid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    rate(user,'links',20);r=db.get(AppLink,rid)
    if not visible(r,user):raise HTTPException(404,'Tautan tidak ditemukan')
    if not can_manage(r,user):raise HTTPException(403,'Tidak diizinkan')
    db.delete(r);audit(db,user.id,'app_link_delete',rid);db.commit();return {'ok':True}
