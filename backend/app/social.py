"""V2.7 workspace features. All reads and mutations use the existing bearer auth.
New tables only; existing chats and uploads are not migrated or rewritten.
"""
import json, time, uuid
from pathlib import Path
from fastapi import Request, BackgroundTasks, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from .enterprise import scan_upload
from . import storage
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Text, Boolean, ForeignKey, and_, or_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .main import (app, upload_lane, upload_db, Base, engine, db_session, current_user, User, Message, GroupPost,
    GroupMember, WorkGroup, UPLOAD_DIR, MAX_FILE, safe_storage, actions, enforce_limit,
    check_recipient, group_access, is_deleted, serialize_message, group_post_dict,
    broadcast, push_message, push_group, audit)

class News(Base):
    __tablename__='workspace_news'
    id=Column(Integer,primary_key=True)
    author_id=Column(Integer,nullable=False)
    title=Column(String(160),nullable=False)
    body=Column(Text,nullable=False)
    scope=Column(String(120),nullable=False,index=True)
    important=Column(Boolean,nullable=False,default=False)
    storage_key=Column(String(80),nullable=True)
    media_type=Column(String(80),nullable=True)
    created=Column(Integer,nullable=False)
class NewsComment(Base):
    __tablename__='workspace_news_comments'
    id=Column(Integer,primary_key=True)
    news_id=Column(Integer,ForeignKey('workspace_news.id'),nullable=False,index=True)
    user_id=Column(Integer,nullable=False)
    body=Column(String(1000),nullable=False)
    created=Column(Integer,nullable=False)
class NewsLike(Base):
    __tablename__='workspace_news_likes'
    news_id=Column(Integer,primary_key=True)
    user_id=Column(Integer,primary_key=True)
class NewsAck(Base):
    __tablename__='workspace_news_ack'
    news_id=Column(Integer,primary_key=True)
    user_id=Column(Integer,primary_key=True)
    created=Column(Integer,nullable=False)
class Moment(Base):
    __tablename__='workspace_moments'
    id=Column(Integer,primary_key=True)
    author_id=Column(Integer,nullable=False,index=True)
    body=Column(String(500),nullable=False)
    scope=Column(String(120),nullable=False)
    storage_key=Column(String(80),nullable=True)
    media_type=Column(String(80),nullable=True)
    created=Column(Integer,nullable=False)
    expires=Column(Integer,nullable=False,index=True)
class Poll(Base):
    __tablename__='workspace_polls'
    id=Column(Integer,primary_key=True)
    author_id=Column(Integer,nullable=False)
    question=Column(String(200),nullable=False)
    options=Column(Text,nullable=False)
    kind=Column(String(12),nullable=False)
    target_id=Column(Integer,nullable=True)
    message_id=Column(Integer,unique=True,nullable=True)
    group_post_id=Column(Integer,unique=True,nullable=True)
    closed=Column(Boolean,nullable=False,default=False)
    created=Column(Integer,nullable=False)
class PollVote(Base):
    __tablename__='workspace_poll_votes'
    poll_id=Column(Integer,primary_key=True)
    user_id=Column(Integer,primary_key=True)
    choice=Column(Integer,nullable=False)

class NewsIn(BaseModel):
    title:str=Field(min_length=1,max_length=160)
    body:str=Field(min_length=1,max_length=6000)
    scope:str='department'
    important:bool=False
class CommentIn(BaseModel):
    body:str=Field(min_length=1,max_length=1000)
class ToggleIn(BaseModel):
    active:bool=True
class PollIn(BaseModel):
    question:str=Field(min_length=1,max_length=200)
    options:list[str]=Field(min_length=2,max_length=6)
    kind:str='general'
    target_id:int|None=None
class VoteIn(BaseModel):
    choice:int=Field(ge=0,le=5)

def clean(s,limit):
    s=s.strip()
    if not s or len(s)>limit: raise HTTPException(400,'Isi kosong atau terlalu panjang')
    return s

def now(): return int(time.time())
def author(db,uid):
    u=db.get(User,uid)
    return u.name if u else 'Pengguna'
def scope_value(scope,user,news=False):
    if scope=='department':return 'dept:'+str(user.department)
    if scope=='all' and (not news or user.role=='admin'):return 'all'
    raise HTTPException(403,'Lingkup tidak diizinkan')
def scoped(model,user):
    return or_(model.author_id==user.id,model.scope=='all',model.scope=='dept:'+str(user.department))
def scope_ok(row,user):
    return row and (row.author_id==user.id or row.scope=='all' or row.scope=='dept:'+str(user.department))
def allowed_news(db,nid,user):
    row=db.get(News,nid)
    if not scope_ok(row,user):raise HTTPException(404,'Pengumuman tidak tersedia')
    return row

def news_dict(db,n,user):
    result={'id':n.id,'title':n.title,'body':n.body,'author_id':n.author_id,'author_name':author(db,n.author_id),'scope':n.scope,'important':n.important,'media_type':n.media_type,'created':n.created,'likes':db.query(NewsLike).filter_by(news_id=n.id).count(),'liked':bool(db.get(NewsLike,(n.id,user.id))),'acknowledged':bool(db.get(NewsAck,(n.id,user.id))),'comments':db.query(NewsComment).filter_by(news_id=n.id).count()}
    if n.author_id==user.id or user.role=='admin':
        q=db.query(User.id).filter(User.active==True)
        if n.scope!='all':q=q.filter(User.department==n.scope[5:])
        ids=q.subquery()
        result['ack_total']=q.count();result['ack_count']=db.query(NewsAck).filter(NewsAck.news_id==n.id,NewsAck.user_id.in_(ids.select())).count()
    return result

@app.get('/api/workspace/news')
def news_list(db:Session=Depends(db_session),user:User=Depends(current_user)):
    return [news_dict(db,n,user) for n in db.query(News).filter(scoped(News,user)).order_by(News.important.desc(),News.id.desc()).limit(100).all()]
@app.post('/api/workspace/news')
def news_create(data:NewsIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    if user.role not in ('admin','department_admin'):raise HTTPException(403,'Khusus admin')
    enforce_limit(actions,(user.id,'news'),12,60)
    n=News(author_id=user.id,title=clean(data.title,160),body=clean(data.body,6000),scope=scope_value(data.scope,user,True),important=data.important,created=now());db.add(n);db.flush();audit(db,user.id,'news_create',n.id);db.commit();return news_dict(db,n,user)
@app.get('/api/workspace/news/{nid}/comments')
def news_comments(nid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    allowed_news(db,nid,user)
    rows=db.query(NewsComment).filter_by(news_id=nid).order_by(NewsComment.id.desc()).limit(100).all()
    return [{'id':c.id,'user_id':c.user_id,'name':author(db,c.user_id),'body':c.body,'created':c.created} for c in reversed(rows)]
@app.post('/api/workspace/news/{nid}/comments')
def news_comment(nid:int,data:CommentIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    allowed_news(db,nid,user);enforce_limit(actions,(user.id,'news_comment'),40,60)
    c=NewsComment(news_id=nid,user_id=user.id,body=clean(data.body,1000),created=now());db.add(c);db.commit();return {'ok':True}
@app.delete('/api/workspace/news/{nid}/comments/{cid}')
def news_comment_delete(nid:int,cid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    n=allowed_news(db,nid,user);c=db.get(NewsComment,cid)
    if not c or c.news_id!=nid or (c.user_id!=user.id and n.author_id!=user.id and user.role!='admin'):raise HTTPException(404,'Komentar tidak tersedia')
    db.delete(c);db.commit();return {'ok':True}
@app.put('/api/workspace/news/{nid}/like')
def news_like(nid:int,data:ToggleIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    n=allowed_news(db,nid,user);enforce_limit(actions,(user.id,'news_like'),90,60)
    x=db.get(NewsLike,(nid,user.id))
    if data.active and not x:db.add(NewsLike(news_id=nid,user_id=user.id))
    elif not data.active and x:db.delete(x)
    try:db.commit()
    except IntegrityError:db.rollback()
    return news_dict(db,n,user)
@app.put('/api/workspace/news/{nid}/ack')
def news_ack(nid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    n=allowed_news(db,nid,user)
    if not n.important:raise HTTPException(400,'Tidak memerlukan konfirmasi')
    if not db.get(NewsAck,(nid,user.id)):
        db.add(NewsAck(news_id=nid,user_id=user.id,created=now()))
        try:db.commit()
        except IntegrityError:db.rollback()
    return news_dict(db,n,user)
@app.delete('/api/workspace/news/{nid}')
def news_delete(nid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    n=allowed_news(db,nid,user)
    if n.author_id!=user.id and user.role!='admin':raise HTTPException(403,'Tidak diizinkan')
    for model in (NewsComment,NewsLike,NewsAck):db.query(model).filter_by(news_id=nid).delete()
    key=n.storage_key;db.delete(n);audit(db,user.id,'news_delete',nid);db.commit()
    if key:storage.delete(NEWS_DIR,key)
    return {'ok':True}

MOMENT_DIR=UPLOAD_DIR/'moments'
def media_kind(content,filename):
    ext=Path(filename or '').suffix.lower()
    if ext=='.png' and content.startswith(b'\x89PNG\r\n\x1a\n'):return ext,'image/png'
    if ext in ('.jpg','.jpeg') and content.startswith(b'\xff\xd8\xff'):return ext,'image/jpeg'
    if ext=='.webp' and content[:4]==b'RIFF' and content[8:12]==b'WEBP':return ext,'image/webp'
    if ext=='.gif' and content[:6] in (b'GIF87a',b'GIF89a'):return ext,'image/gif'
    if ext=='.mp4' and content[4:8]==b'ftyp':return ext,'video/mp4'
    if ext=='.webm' and content[:4]==b'\x1aE\xdf\xa3':return ext,'video/webm'
    raise HTTPException(400,'Gunakan PNG/JPG/WebP/GIF/MP4/WebM yang valid')
NEWS_DIR=UPLOAD_DIR/'news'
@app.post('/api/workspace/news-with-photo')
async def news_create_photo(title:str=Form(...),body:str=Form(...),scope:str=Form('department'),important:bool=Form(False),file:UploadFile=File(...),creds=Depends(upload_lane, scope="function")):
    def authorize(db, user):
        if user.role not in ('admin','department_admin'):
            raise HTTPException(403,'Khusus admin')
        return user.id, scope_value(scope,user,True)
    uid, audience = await upload_db(creds, authorize)
    enforce_limit(actions,(uid,'news'),12,60)
    title=clean(title,160);body=clean(body,6000)
    content=await file.read(MAX_FILE+1)
    if not content or len(content)>MAX_FILE:raise HTTPException(400,'Maksimum 10 MB')
    ext,kind=media_kind(content,file.filename)
    if not kind.startswith('image/'):raise HTTPException(400,'Lampiran pengumuman hanya foto')
    await run_in_threadpool(scan_upload,content,ext)
    key=storage.new_key(uuid.uuid4().hex+ext);await run_in_threadpool(storage.put,NEWS_DIR,key,content)
    def persist(db, user):
        if authorize(db,user) != (uid, audience):
            raise HTTPException(403,'Hak akses berubah.')
        n=News(author_id=uid,title=title,body=body,scope=audience,important=important,storage_key=key,media_type=kind,created=now())
        db.add(n);db.flush();audit(db,uid,'news_create',n.id);db.commit()
        return news_dict(db,n,user)
    return await upload_db(creds, persist, [(NEWS_DIR,key)])

@app.get('/api/workspace/news/{nid}/media')
def news_media(nid:int,request:Request,db:Session=Depends(db_session),user:User=Depends(current_user)):
    n=allowed_news(db,nid,user)
    if not n.storage_key:raise HTTPException(404,'Foto tidak tersedia')
    return storage.response(NEWS_DIR,n.storage_key,request,media_type=n.media_type,headers={'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; sandbox"})

def moment_dict(db,m):
    return {'id':m.id,'author_id':m.author_id,'author_name':author(db,m.author_id),'body':m.body,'scope':m.scope,'media_type':m.media_type,'created':m.created,'expires':m.expires}
def purge_moments(db):
    rows=db.query(Moment).filter(Moment.expires<=now()).limit(100).all()
    if not rows:return
    keys=[m.storage_key for m in rows if m.storage_key]
    for m in rows:db.delete(m)
    db.commit()
    for key in keys:
        try:storage.delete(MOMENT_DIR,key)
        except (OSError,HTTPException):pass

def allowed_moment(db,mid,user):
    m=db.get(Moment,mid)
    if not scope_ok(m,user) or m.expires<=now():raise HTTPException(404,'Moment tidak tersedia atau kedaluwarsa')
    return m
@app.get('/api/workspace/moments')
def moments(db:Session=Depends(db_session),user:User=Depends(current_user)):
    purge_moments(db)
    return [moment_dict(db,m) for m in db.query(Moment).filter(scoped(Moment,user),Moment.expires>now()).order_by(Moment.id.desc()).limit(100).all()]
@app.post('/api/workspace/moments')
async def moment_create(body:str=Form(''),scope:str=Form('department'),file:UploadFile|None=File(None),creds=Depends(upload_lane, scope="function")):
    def authorize(db, user):
        return user.id, scope_value(scope,user)
    def prepare(db, user):
        enforce_limit(actions,(user.id,'moment'),10,3600)
        target = authorize(db, user)
        purge_moments(db)
        return target
    uid, audience = await upload_db(creds, prepare)
    body=body.strip()
    if len(body)>500 or (not body and not file):raise HTTPException(400,'Isi kosong atau terlalu panjang')
    key=None;kind=None
    if file:
        content=await file.read(MAX_FILE+1)
        if not content or len(content)>MAX_FILE:raise HTTPException(400,'Maksimum 10 MB')
        ext,kind=media_kind(content,file.filename)
        await run_in_threadpool(scan_upload,content,ext)
        key=storage.new_key(uuid.uuid4().hex+ext);await run_in_threadpool(storage.put,MOMENT_DIR,key,content)
    def persist(db, user):
        if authorize(db, user) != (uid, audience):
            raise HTTPException(403,'Hak akses berubah.')
        m=Moment(author_id=uid,body=body,scope=audience,storage_key=key,media_type=kind,created=now(),expires=now()+86400)
        db.add(m);db.commit()
        return moment_dict(db,m)
    return await upload_db(creds, persist, [(MOMENT_DIR,key)] if key else None)

@app.get('/api/workspace/moments/{mid}/media')
def moment_media(mid:int,request:Request,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=allowed_moment(db,mid,user)
    if not m.storage_key:raise HTTPException(404,'Media tidak tersedia')
    return storage.response(MOMENT_DIR,m.storage_key,request,media_type=m.media_type,headers={'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; sandbox"})
@app.delete('/api/workspace/moments/{mid}')
def moment_delete(mid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    m=allowed_moment(db,mid,user)
    if m.author_id!=user.id and user.role!='admin':raise HTTPException(403,'Tidak diizinkan')
    key=m.storage_key;db.delete(m);db.commit()
    if key:storage.delete(MOMENT_DIR,key)
    return {'ok':True}

# Polls are bound to an actual chat message/group post. Never trust client scope.
def visible_poll(db,p,user):
    if not p:return False
    if p.kind=='group':return bool(db.get(GroupMember,(p.target_id,user.id)) and db.get(GroupPost,p.group_post_id))
    if not db.get(Message,p.message_id) or is_deleted(db,p.message_id):return False
    return p.kind=='general' or user.id in (p.author_id,p.target_id)
def get_poll(db,pid,user):
    p=db.get(Poll,pid)
    if not visible_poll(db,p,user):raise HTTPException(404,'Polling tidak tersedia')
    return p
def poll_dict(db,p,user):
    options=json.loads(p.options);counts=[0]*len(options)
    # Removed group members and deactivated accounts are not included in tallies.
    q=db.query(PollVote.choice,func.count(PollVote.user_id)).join(User,User.id==PollVote.user_id).filter(PollVote.poll_id==p.id,User.active==True)
    if p.kind=='group':q=q.join(GroupMember,and_(GroupMember.user_id==PollVote.user_id,GroupMember.group_id==p.target_id))
    for i,c in q.group_by(PollVote.choice).all():
        if 0<=i<len(counts):counts[i]=c
    vote=db.get(PollVote,(p.id,user.id))
    return {'id':p.id,'question':p.question,'options':options,'counts':counts,'total':sum(counts),'my_choice':vote.choice if vote else None,'author_id':p.author_id,'author_name':author(db,p.author_id),'kind':p.kind,'target_id':p.target_id,'closed':p.closed,'created':p.created}
@app.get('/api/workspace/polls')
def polls(db:Session=Depends(db_session),user:User=Depends(current_user)):
    member_ids=db.query(GroupMember.group_id).filter_by(user_id=user.id)
    q=db.query(Poll).filter(or_(Poll.kind=='general',and_(Poll.kind=='direct',or_(Poll.author_id==user.id,Poll.target_id==user.id)),and_(Poll.kind=='group',Poll.target_id.in_(member_ids))))
    return [poll_dict(db,p,user) for p in q.order_by(Poll.id.desc()).limit(100).all() if visible_poll(db,p,user)]
@app.get('/api/workspace/polls/{pid}')
def poll_get(pid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    return poll_dict(db,get_poll(db,pid,user),user)
@app.post('/api/workspace/polls')
async def poll_create(data:PollIn,background:BackgroundTasks,db:Session=Depends(db_session),user:User=Depends(current_user)):
    enforce_limit(actions,(user.id,'poll'),12,60)
    question=clean(data.question,200);opts=[clean(o,100) for o in data.options]
    if len(set(o.casefold() for o in opts))!=len(opts):raise HTTPException(400,'Pilihan harus berbeda')
    p=Poll(author_id=user.id,question=question,options=json.dumps(opts,ensure_ascii=False),kind=data.kind,target_id=data.target_id,created=now())
    if data.kind=='group' and data.target_id is not None:
        group_access(db,user.id,data.target_id);m=GroupPost(group_id=data.target_id,sender_id=user.id,body='Polling: '+question);db.add(m);db.flush();p.group_post_id=m.id
    elif data.kind=='general' and data.target_id is None or data.kind=='direct' and data.target_id is not None:
        check_recipient(db,user,data.target_id);m=Message(sender_id=user.id,recipient_id=data.target_id,room='umum' if data.kind=='general' else 'direct',body='Polling: '+question);db.add(m);db.flush();p.message_id=m.id
    else:raise HTTPException(400,'Percakapan tidak valid')
    db.add(p);db.commit()
    if p.message_id:
        event=serialize_message(db,m);await broadcast(event);background.add_task(push_message,m.id)
    else:background.add_task(push_group,m.id)
    return poll_dict(db,p,user)
@app.put('/api/workspace/polls/{pid}/vote')
def poll_vote(pid:int,data:VoteIn,db:Session=Depends(db_session),user:User=Depends(current_user)):
    p=get_poll(db,pid,user);enforce_limit(actions,(user.id,'poll_vote'),60,60)
    if p.closed:raise HTTPException(409,'Polling sudah ditutup')
    if data.choice>=len(json.loads(p.options)):raise HTTPException(400,'Pilihan tidak valid')
    v=db.get(PollVote,(pid,user.id))
    if v:v.choice=data.choice
    else:db.add(PollVote(poll_id=pid,user_id=user.id,choice=data.choice))
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Ulangi pilihan Anda')
    return poll_dict(db,p,user)
@app.put('/api/workspace/polls/{pid}/close')
def poll_close(pid:int,db:Session=Depends(db_session),user:User=Depends(current_user)):
    p=get_poll(db,pid,user)
    if p.author_id!=user.id:raise HTTPException(403,'Khusus pembuat polling')
    p.closed=True;db.commit();return poll_dict(db,p,user)
