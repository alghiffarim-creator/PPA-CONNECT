"""Authenticated HTTP snapshots. WebSocket hints never contain SDP or ICE."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from contextlib import suppress
from functools import wraps
from threading import RLock

from fastapi import BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Text, and_, or_
from sqlalchemy.orm import Session, aliased
from sqlalchemy.exc import IntegrityError

from .main import (Base, CallRecord, CallTiming, SessionLocal, User, actions, app, broadcast,
                   check_recipient, current_user, db_session, enforce_limit,
                   engine, push_call)


class CallSeat(Base):
    __tablename__ = 'call_seats'
    user_id = Column(Integer, primary_key=True)
    call_id = Column(Integer, nullable=False, index=True)
    last_seen = Column(Integer, nullable=True)


class CallSignal(Base):
    __tablename__ = 'call_signals'
    id = Column(Integer, primary_key=True)
    call_id = Column(Integer, nullable=False, index=True)
    sender = Column(Integer, nullable=False)
    nonce = Column(String(64), nullable=False)
    body = Column(Text, nullable=False)


class SignalBatch(BaseModel):
    need_answer: bool = False
    cursor: int = 0
    events: list[dict] = Field(default_factory=list, max_length=32)


class CallLink(Base):
    """Only the current ICE generation is retained. Leases are per endpoint."""
    __tablename__ = 'call_links'
    call_id = Column(Integer, primary_key=True)
    caller = Column(String(64))
    callee = Column(String(64))
    revision = Column(Integer, default=1)
    caller_ice = Column(Text, default='[]')
    callee_ice = Column(Text, default='[]')
    caller_media = Column(String(8), default='off')
    callee_media = Column(String(8), default='off')
    restart = Column(Integer, default=0)
    relay = Column(Integer, default=0)


class Endpoint(BaseModel):
    # Optional only for pre-upgrade clients.
    endpoint: str = Field(default='', pattern=r'^([a-f0-9]{32})?$')

    def key(self):
        return hashlib.sha256(self.endpoint.encode()).hexdigest() if self.endpoint else None


class CallAnswer(Endpoint):
    heartbeat: bool = False
    sdp: str = Field(max_length=100000)


class CallIn(CallAnswer):
    recipient_id: int
    kind: str


class Candidate(BaseModel):
    candidate: str = Field(max_length=2048, pattern=r'^candidate:[^\r\n]+$')
    sdpMid: str | None = Field(default=None, max_length=64)
    sdpMLineIndex: int | None = Field(default=None, ge=0, le=64)
    usernameFragment: str | None = Field(default=None, max_length=256)


class Exchange(Endpoint):
    revision: int = Field(ge=1, le=10000)
    offset: int = Field(default=0, ge=0, le=96)
    candidates: list[Candidate] = Field(default_factory=list, max_length=32)
    media: str = Field(pattern='^(off|camera|screen)$')
    restart: bool = False
    relay: bool = False
    sdp: str = Field(default='', max_length=100000)
    need_sdp: bool = False


# PostgreSQL locks the two user rows (ordered) for creation and the call row
# for transitions. SQLite lacks SELECT FOR UPDATE on the single-worker app.
_sqlite_lock = RLock()


def serialized(fn):
    if engine.dialect.name != 'sqlite':
        return fn

    @wraps(fn)
    def guarded(*args, **kwargs):
        with _sqlite_lock:
            return fn(*args, **kwargs)
    return guarded


def expire_calls(db, cid=None):
    now = int(time.time())
    stale = db.query(CallSeat.call_id).filter(CallSeat.last_seen < now - 75)
    records = db.query(CallRecord)
    if cid is not None:
        records = records.filter(CallRecord.id == cid)
    expired = records.filter(
        CallRecord.state.in_(['ringing', 'accepted']),
        or_(and_(CallRecord.state == 'ringing', CallRecord.created < now - 90),
            CallRecord.id.in_(stale), CallRecord.updated < now - 7200)
    ).order_by(CallRecord.id).with_for_update().all()
    for c in expired:
        finish_call(db, c, 'missed' if c.state == 'ringing' else 'ended', now)
    if expired:
        db.commit()


@serialized
def sweep():
    with SessionLocal() as db:
        expire_calls(db)
        return db.query(CallRecord.id).filter(CallRecord.state.in_(['ringing', 'accepted'])).first()


async def cleanup_calls(event):
    # Keep checking after both browsers disappear. Sleep without DB traffic
    # while there are no active calls (important for serverless PostgreSQL).
    while True:
        event.clear()
        try:
            if not await asyncio.to_thread(sweep):
                await event.wait()
                continue
        except Exception:
            logging.getLogger('uvicorn.error').warning('Call expiry check unavailable')
        await asyncio.sleep(15)


@app.on_event('startup')
async def start_call_cleanup():
    app.state.calls_changed = asyncio.Event()
    app.state.call_cleanup = asyncio.create_task(cleanup_calls(app.state.calls_changed))


@app.on_event('shutdown')
async def stop_call_cleanup():
    app.state.call_cleanup.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.call_cleanup


async def wake_cleanup():
    app.state.calls_changed.set()


def call_access(db, uid, cid):
    c = db.get(CallRecord, cid, with_for_update=True)
    if not c or uid not in (c.caller_id, c.callee_id):
        raise HTTPException(404, 'Panggilan tidak ditemukan')
    return c


def hint(background, c):
    background.add_task(broadcast, dict(type='call_changed', sender_id=c.caller_id,
                                        recipient_id=c.callee_id))


def describe(c, caller, callee, timing):
    return dict(id=c.id, caller_id=c.caller_id, callee_id=c.callee_id,
                caller_name=caller or 'Pengguna', callee_name=callee or 'Pengguna',
                kind=c.kind, state=c.state, created=c.created,
                accepted_at=timing.accepted if timing else None,
                finished_at=timing.finished if timing else None,
                outcome=timing.outcome if timing else '')


def call_dict(db, c, signals=False):
    a, b = db.get(User, c.caller_id), db.get(User, c.callee_id)
    d = describe(c, a and a.name, b and b.name, db.get(CallTiming, c.id))
    if signals:
        d.update(offer=c.offer, answer=c.answer)
    return d


def ice_urls(variable, schemes):
    urls = []
    for raw in os.getenv(variable, '').split(','):
        value = raw.strip()
        match = re.fullmatch(r'([a-z]+):([a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::(\d{1,5}))?(?:\?transport=(udp|tcp))?', value)
        if not match or match[1] not in schemes or not 0 < int(match[3] or 3478) <= 65535:
            continue
        if match[4] and (match[1].startswith('stun') or match[1] == 'turns' and match[4] == 'udp'):
            continue
        urls.append(value)
    return urls


@app.get('/api/calls/ice-config')
def ice_config(user: User = Depends(current_user)):
    enforce_limit(actions, (user.id, 'ice_config'), 30, 60)
    servers = []
    stun = ice_urls('PPA_STUN_URLS', ('stun', 'stuns'))
    turn = ice_urls('PPA_TURN_URLS', ('turn', 'turns'))
    if stun:
        servers.append({'urls': stun})
    secret = os.getenv('PPA_TURN_SECRET', '')
    configured = bool(turn and len(secret) >= 32)
    if configured:
        username = f'{int(time.time())+3600}:{user.id}'
        digest = hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()
        servers.append(dict(urls=turn, username=username, credential=base64.b64encode(digest).decode()))
    return {'iceServers': servers, 'turn_configured': configured}


def finish_call(db, c, outcome, now):
    timing = db.get(CallTiming, c.id)
    if not timing:
        timing = CallTiming(call_id=c.id)
        db.add(timing)
    timing.finished, timing.outcome = now, outcome
    c.state, c.offer, c.answer, c.updated = 'ended', None, None, now
    for model in (CallLink, CallSeat, CallSignal):
        db.query(model).filter_by(call_id=c.id).delete()


@app.get('/api/calls')
@serialized
def calls_list(db: Session = Depends(db_session), user: User = Depends(current_user)):
    expire_calls(db)
    caller, callee = aliased(User), aliased(User)
    rows = (db.query(CallRecord, caller.name, callee.name, CallTiming)
            .outerjoin(caller, caller.id == CallRecord.caller_id)
            .outerjoin(callee, callee.id == CallRecord.callee_id)
            .outerjoin(CallTiming, CallTiming.call_id == CallRecord.id)
            .filter(or_(CallRecord.caller_id == user.id, CallRecord.callee_id == user.id))
            .order_by(CallRecord.id.desc()).limit(40))
    return [describe(*row) for row in rows]


@app.get('/api/calls/incoming')
@serialized
def incoming(db: Session = Depends(db_session), user: User = Depends(current_user)):
    c = db.query(CallRecord).filter_by(callee_id=user.id, state='ringing').first()
    if c and c.created < int(time.time()) - 90:
        expire_calls(db, c.id)
        return None
    return call_dict(db, c) if c else None


@app.post('/api/calls')
@serialized
def calls_create(data: CallIn, background: BackgroundTasks,
                 db: Session = Depends(db_session), user: User = Depends(current_user)):
    enforce_limit(actions, (user.id, 'dial'), 20, 60)
    check_recipient(db, user, data.recipient_id)
    if data.kind not in ('audio', 'video') or not data.sdp.startswith('v=0'):
        raise HTTPException(400, 'Panggilan tidak valid')
    expire_calls(db)
    ids = [user.id, data.recipient_id]
    db.query(User.id).filter(User.id.in_(ids)).order_by(User.id).with_for_update().all()
    live = db.query(CallRecord).filter(CallRecord.state.in_(['ringing', 'accepted']),
        or_(CallRecord.caller_id.in_(ids), CallRecord.callee_id.in_(ids))).first()
    if live:
        if (data.endpoint and live.caller_id == user.id and live.callee_id == data.recipient_id
                and db.query(CallLink).filter_by(call_id=live.id, caller=data.key()).first()):
            return call_dict(db, live, True)
        raise HTTPException(409, 'Salah satu pengguna sedang dalam panggilan')
    now = int(time.time())
    c = CallRecord(caller_id=user.id, callee_id=data.recipient_id, kind=data.kind,
                   state='ringing', offer=data.sdp, created=now, updated=now)
    db.add(c)
    db.flush()
    db.add(CallLink(call_id=c.id, caller=data.key(),
                    caller_media='camera' if c.kind == 'video' else 'off'))
    for uid in sorted(ids):
        leased = uid == user.id and (data.endpoint or data.heartbeat)
        db.add(CallSeat(user_id=uid, call_id=c.id, last_seen=now if leased else None))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Salah satu pengguna sedang dalam panggilan')
    background.add_task(wake_cleanup)
    hint(background, c)
    background.add_task(push_call, c.id)
    result = call_dict(db, c, True)
    db.commit()
    return result


@app.get('/api/calls/{cid}')
@serialized
def calls_get(cid: int, db: Session = Depends(db_session), user: User = Depends(current_user)):
    expire_calls(db, cid)
    c = call_access(db, user.id, cid)
    link = db.get(CallLink, cid)
    # Other signed-in tabs only need status after a new client takes ownership.
    signals = not link or not link.caller or c.state == 'ringing'
    return dict(call_dict(db, c, signals), trickle=bool(link and link.caller))


@app.post('/api/calls/{cid}/accept')
@serialized
def calls_accept(cid: int, data: CallAnswer, background: BackgroundTasks,
                 db: Session = Depends(db_session), user: User = Depends(current_user)):
    expire_calls(db, cid)
    c = call_access(db, user.id, cid)
    link = db.get(CallLink, cid)
    if (user.id == c.callee_id and c.state == 'accepted' and data.endpoint
            and link and link.callee == data.key() and c.answer == data.sdp):
        return call_dict(db, c, True)
    if c.callee_id != user.id or c.state != 'ringing':
        raise HTTPException(409, 'Panggilan sudah berakhir atau dijawab di perangkat lain')
    if not data.sdp.startswith('v=0'):
        raise HTTPException(400, 'Jawaban tidak valid')
    c.answer, c.state, c.updated = data.sdp, 'accepted', int(time.time())
    if not link:
        # A ringing call can straddle the additive schema upgrade.
        link = CallLink(call_id=c.id, caller_media='camera' if c.kind == 'video' else 'off')
        db.add(link)
    if data.endpoint:
        link.callee = data.key()
    if data.endpoint or data.heartbeat:
        seat = db.get(CallSeat, user.id)
        if seat and seat.call_id == cid:
            seat.last_seen = c.updated
        else:
            db.add(CallSeat(user_id=user.id, call_id=cid, last_seen=c.updated))
    link.callee_media = 'camera' if c.kind == 'video' else 'off'
    db.add(CallTiming(call_id=cid, accepted=c.updated))
    hint(background, c)
    db.flush()
    result = call_dict(db, c, True)
    db.commit()
    return result


@app.post('/api/calls/{cid}/end')
@serialized
def calls_end(cid: int, background: BackgroundTasks, data: Endpoint | None = None,
              db: Session = Depends(db_session), user: User = Depends(current_user)):
    c = call_access(db, user.id, cid)
    if c.state != 'ended':
        link = db.get(CallLink, cid)
        owner = (link.caller if user.id == c.caller_id else link.callee) if link else None
        if owner and (not data or owner != data.key()):
            raise HTTPException(409, 'Panggilan aktif di perangkat lain')
        outcome = 'ended'
        if c.state == 'ringing':
            outcome = 'declined' if user.id == c.callee_id else 'cancelled'
        finish_call(db, c, outcome, int(time.time()))
        hint(background, c)
        db.commit()
    return {'ok': True}


@app.post('/api/calls/{cid}/exchange')
@serialized
def exchange(cid: int, data: Exchange, background: BackgroundTasks,
             db: Session = Depends(db_session), user: User = Depends(current_user)):
    enforce_limit(actions, (user.id, 'call_sync'), 240, 60)
    expire_calls(db, cid)
    c = call_access(db, user.id, cid)
    if c.state == 'ended':
        return {'state': 'ended', 'outcome': db.get(CallTiming, cid).outcome}
    caller = c.caller_id == user.id
    me, peer = ('caller', 'callee') if caller else ('callee', 'caller')
    link = db.get(CallLink, cid)
    if not link or not data.endpoint or getattr(link, me) != data.key():
        raise HTTPException(409, 'Panggilan tidak aktif pada perangkat ini')
    now = int(time.time())
    changed = False
    seat = db.get(CallSeat, user.id)
    if not seat or seat.call_id != cid:
        raise HTTPException(409, 'Sesi panggilan tidak aktif')
    if now - (seat.last_seen or 0) >= 8:
        seat.last_seen = now
        c.updated = now

    # Only the original caller may offer. Replaying a lost HTTP response
    # must neither advance the generation twice nor discard fresh candidates.
    if data.revision > link.revision:
        if (not caller or data.revision != link.revision + 1 or c.state != 'accepted'
                or not c.answer or not data.sdp.startswith('v=0')):
            raise HTTPException(409, 'Urutan penawaran tidak valid')
        enforce_limit(actions, (user.id, 'call_restart'), 10, 60)
        c.offer, c.answer = data.sdp, None
        link.revision, link.restart, link.relay = data.revision, 0, int(data.relay)
        link.caller_ice = link.callee_ice = '[]'
        changed = True
    stale = data.revision != link.revision
    if not stale:
        if data.sdp and not caller and not c.answer and data.sdp.startswith('v=0'):
            c.answer = data.sdp
            changed = True
        if data.sdp and data.sdp != (c.offer if caller else c.answer):
            raise HTTPException(409, 'SDP tidak sesuai dengan sesi')
        if not caller and data.restart and not link.restart:
            link.restart = 1
            changed = True
        if getattr(link, me + '_media') != data.media:
            setattr(link, me + '_media', data.media)
            if data.media != 'off':
                c.kind = 'video'
            changed = True
        if data.candidates:
            batch = json.loads(getattr(link, me + '_ice'))
            for item in data.candidates:
                candidate = item.model_dump(exclude_none=True)
                if candidate not in batch:
                    batch.append(candidate)
                    changed = True
            if len(batch) > 96:
                raise HTTPException(400, 'Terlalu banyak kandidat ICE')
            setattr(link, me + '_ice', json.dumps(batch))
    if changed:
        hint(background, c)
    remote = json.loads(getattr(link, peer + '_ice'))
    result = dict(state=c.state, revision=link.revision, relay=bool(link.relay),
                  media=getattr(link, peer + '_media'), kind=c.kind,
                  restart=bool(caller and link.restart),
                  candidates=remote[0 if stale else data.offset:],
                  sdp=(c.answer if caller else c.offer) if stale or data.need_sdp else None)
    db.commit()
    return result


# Compatibility for clients of the original cursor-based signaling API.
# A legacy tab must never inject events into an endpoint-bound session.
@app.post('/api/calls/{cid}/sync')
@serialized
def call_sync(cid: int, data: SignalBatch, db: Session = Depends(db_session),
              user: User = Depends(current_user)):
    enforce_limit(actions, (user.id, 'call_sync'), 180, 60)
    expire_calls(db, cid)
    c = call_access(db, user.id, cid)
    if c.state == 'ended':
        return {'state': 'ended', 'events': []}
    link = db.get(CallLink, cid)
    if link and (link.caller or link.callee):
        raise HTTPException(409, 'Muat ulang PPA CONNECT untuk menggunakan versi panggilan terbaru')
    if data.cursor < 0:
        raise HTTPException(400, 'Posisi sinyal tidak valid')
    seat = db.get(CallSeat, user.id)
    c.updated = int(time.time())
    if seat and seat.call_id == cid:
        seat.last_seen = c.updated
    seen = set()
    for event in data.events:
        nonce, kind, value = event.get('nonce'), event.get('type'), event.get('value')
        body = json.dumps(event)
        if not isinstance(nonce, str) or not 1 <= len(nonce) <= 64 or len(body) > 110000:
            raise HTTPException(400, 'Sinyal tidak valid')
        if kind in ('offer', 'answer'):
            if (kind == 'offer') != (user.id == c.caller_id):
                raise HTTPException(403, 'Peran signaling tidak sesuai')
            if not isinstance(value, str) or not value.startswith('v=0'):
                raise HTTPException(400, 'SDP tidak valid')
        elif kind == 'ice':
            if not isinstance(value, dict) or not isinstance(value.get('candidate'), str) or len(body) > 8192:
                raise HTTPException(400, 'Kandidat ICE tidak valid')
        elif kind not in ('camera', 'restart') or not isinstance(value, bool):
            raise HTTPException(400, 'Status media tidak valid')
        if nonce in seen or db.query(CallSignal.id).filter_by(call_id=cid, sender=user.id, nonce=nonce).first():
            continue
        seen.add(nonce)
        db.add(CallSignal(call_id=cid, sender=user.id, nonce=nonce, body=body))
    if seen and len(seen) + db.query(CallSignal.id).filter_by(call_id=cid).count() > 4096:
        raise HTTPException(429, 'Batas sinyal panggilan tercapai')
    events = db.query(CallSignal).filter(CallSignal.call_id == cid, CallSignal.sender != user.id,
        CallSignal.id > data.cursor).order_by(CallSignal.id).limit(64)
    result = dict(state=c.state, answer=c.answer if user.id == c.caller_id and data.need_answer else None,
                  events=[dict(id=e.id, event=json.loads(e.body)) for e in events])
    db.commit()
    return result
