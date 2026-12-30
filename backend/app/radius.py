"""Short-lived, device-reported presence for the single-worker Tanjung service."""
import asyncio
from typing import Literal
from math import dist
import secrets
from time import monotonic, time
from dataclasses import dataclass, asdict, field
from threading import Lock

from starlette.concurrency import run_in_threadpool
from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .main import audit, session_user, current_user, db_session, decode_token, session_credentials, valid_session
from . import radar, site_projection, wara
from .radar import FieldShift, SITE, app, shift_status

TTL = 45
PATH = "/api/field/me/radius"


@dataclass
class Presence:
    session: str
    key: str
    deadline: float
    sequence: int = 0
    precise: bool = False
    point: dict | None = None
    sampled: int = 0
    first: float | None = None
    first_sample: int = 0
    unavailable: bool = False
    stationary: bool = False
    episode: dict | None = None
    until: float = 0
    updated: float = field(default_factory=monotonic)
    needs_reset: bool = False
    include_musala: bool = False


# One current share per assignment. Never persist a sample or a trail.
_active = {}
_lock = Lock()


def expire(key, deadline):
    with _lock:
        if key in _active and _active[key].deadline == deadline:
            record = _active[key]
            if record.until > deadline + 0.01:
                # Only the session identity and timestamps survive a signal gap.
                record.point = record.episode = record.first = None
                record.first_sample = 0
                asyncio.get_running_loop().call_later(max(0, record.until - monotonic()),
                                                     forget, key, record)
            else:
                _active.pop(key)


def forget(key, record):
    with _lock:
        if _active.get(key) is record:
            _active.pop(key)


def clear_user(uid):
    # Immediately discard location and episode state on offboarding.
    with _lock:
        for key in list(_active):
            if key[1] == uid:
                _active.pop(key)


def clear_shift(shift):
    with _lock:
        _active.pop((shift.id, shift.user_id), None)


def radar_sessions(rows, db):
    from .main import active_sessions
    with _lock:
        ids = {record.session for shift, _ in rows
               if (record := _active.get((shift.id, shift.user_id)))}
    return active_sessions(db, ids)


def current_status(shift, now, db, sessions=None):
    if shift_status(shift, now) != "Dalam shift":
        return {"radius_seconds": 0}
    with _lock:
        record = _active.get((shift.id, shift.user_id))
    if not record or (not wara.LIVE and not record.sequence):
        return {"radius_seconds": 0}
    if sessions is not None:
        owner, expiry = sessions.get(record.session, (None, 0))
        if owner != shift.user_id or expiry <= time():
            return {"radius_seconds": 0}
    elif not valid_session(db, shift.user_id, record.session):
        return {"radius_seconds": 0}
    seconds = max(0, int(record.deadline - monotonic()))
    result = {"radius_seconds": seconds}
    if wara.LIVE:
        result["last_fix"] = record.sampled or None
        if not seconds:
            result["signal"] = "late" if monotonic()-record.updated < 90 else "offline"
    point = record.point
    if point and seconds and (wara.PLAN if wara.LIVE else site_projection.calibration):
        result["position"] = {**point, "age": max(0, int(time() - record.sampled / 1000))}
    ep = record.episode
    if wara.LIVE and "position" in result and ep:
        result["still"] = ep["duration"]
        if ep["duration"] >= 1200:
            result["confirmation"] = ep["id"]
            if ep.get("sent") is not None:
                result["response"] = ep.get("answer") or (
                    "Belum merespons" if monotonic()-ep["sent"] >= 300 else "Menunggu jawaban")
    if wara.LIVE and seconds:
        result["share_state"] = ("visible" if "position" in result else
                                 "unavailable" if record.unavailable else
                                 "waiting" if not record.sequence or record.first is not None else
                                 "uncertain")
        result["update_age"] = max(0, int(monotonic()-record.updated))
    return result


def window(shift, now):
    if shift_status(shift, now) != "Dalam shift":
        return 0
    hour, minute = map(int, shift.end.split(":"))
    end = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now.hour < 12:
        end = min(end, now.replace(hour=12, minute=0, second=0, microsecond=0))
    end = min(end, now.replace(hour=16, minute=50, second=0, microsecond=0))
    return (end - now).total_seconds()


def my_shift(user=Depends(session_user), db: Session = Depends(db_session)):
    return db.query(FieldShift).filter_by(site=SITE, user_id=user.id, day=radar.site_now().date()).first()


@app.get(PATH)
def availability(response: Response, shift=Depends(my_shift)):
    response.headers["Cache-Control"] = "private, no-store"
    if not shift:
        return {}
    now = radar.site_now()
    if wara.LIVE:
        seconds = window(shift, now)
        return {"protocol": 10, "musala_policy": wara.MUSALA_OPT_IN if seconds and wara.can_include_musala() else None,
                "plan": wara.PLAN if seconds else None, "shift": shift.id, "end": shift.end,
                "seconds": seconds, "status": shift_status(shift, now)}
    config = site_projection.calibration
    zones = [asdict(z) for z in config.zones] if config and window(shift, now) else []
    return {"zones": zones, "shift": shift.id, "status": shift_status(shift, now), "end": shift.end,
            "seconds": window(shift, now)}


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    shift: int


class Begin(Start):
    auto_resume: bool = False
    accepted_policy: str = ""
    precise: bool = False
    stationary: bool = False
    version: str = ""
    scope: str = ""


class Stop(Start):
    key: str = Field(min_length=32, max_length=32)


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    east: float
    north: float
    accuracy: float
    sampled: int = Field(gt=0, lt=10**14)


class Update(Stop):
    unavailable: bool = False
    position: Sample | None = None
    sequence: int = Field(gt=0)


def store(key, record, delay):
    _active[key] = record
    asyncio.get_running_loop().call_later(delay, expire, key, record.deadline)


def check_window(data, shift, now=None):
    seconds = window(shift, now or radar.site_now()) if shift and data.shift == shift.id else 0
    if seconds < 1:
        raise HTTPException(403, "Shift sedang tidak aktif.")
    return seconds


def log_share(db, uid, action, shift_id):
    # Record a change in sharing consent, never coordinates, tracks or session keys.
    audit(db,uid,action,f"{SITE}/{shift_id}")
    db.commit()


@app.post(PATH + "/start")
async def start(data: Begin, db=Depends(db_session), unlocked=Depends(current_user), shift=Depends(my_shift), creds=Depends(session_credentials)):
    now = radar.site_now()
    seconds = check_window(data, shift, now)
    delay = min(seconds, TTL)
    session = decode_token(creds.credentials)["sid"]
    include_musala = wara.LIVE and data.accepted_policy == wara.MUSALA_OPT_IN and wara.can_include_musala()
    if wara.LIVE:
        if (not data.precise or not wara.PLAN or data.version != wara.PLAN["version"]
                or data.scope != wara.PLAN["scope"] or (not include_musala and data.accepted_policy != wara.PLAN["policy"])):
            raise HTTPException(403, "Peta Wara berubah atau belum tersedia.")
    elif data.precise and not site_projection.calibration:
        raise HTTPException(403, "Zona kerja belum terverifikasi.")
    record = Presence(session, secrets.token_hex(16), monotonic() + delay, precise=data.precise, stationary=data.stationary,
                      include_musala=include_musala)
    timing = {}
    if wara.LIVE:
        duration = seconds
        if data.auto_resume and now.hour < 12 and shift.end > "13:00":
            noon = now.replace(hour=13, minute=0, second=0, microsecond=0)
            resume_in = (noon - now).total_seconds()
            duration = resume_in + window(shift, noon)
            timing = {"resume_in": resume_in, "end_in": duration}
        record.until = record.deadline + duration - delay
    share_id = (shift.id, shift.user_id)
    await run_in_threadpool(log_share,db,share_id[1],"radar_start",share_id[0])
    with _lock:
        store(share_id, record, delay)
    return {"key": record.key, "seconds": seconds, **timing}


@app.post(PATH + "/inside")
async def inside(data: Update, shift=Depends(my_shift), creds=Depends(session_credentials)):
    seconds = check_window(data, shift)
    session = decode_token(creds.credentials)["sid"]
    key = (shift.id, shift.user_id)
    with _lock:
        old = _active.get(key)
        now = monotonic()
        if (not old or old.session != session or old.key != data.key or
                (old.deadline <= now and (old.until <= now or data.position is not None))
                or (old.needs_reset and data.position is not None)
                or old.sequence >= data.sequence):
            raise HTTPException(409, "Sesi berbagi berakhir.")
        delay = min(seconds, TTL)
        point, sampled = None, 0
        sample = data.position
        if wara.LIVE and old.precise and sample is None:
            # Withdrawal with no location. Discard any previous fix and restart confirmation.
            store(key, Presence(session, data.key, now + delay, data.sequence, True,
                                sampled=old.sampled, unavailable=data.unavailable, stationary=old.stationary, until=old.until,
                                include_musala=old.include_musala), delay)
            return {"seconds": seconds, "visible": False}
        if old.precise != (sample is not None):
            raise HTTPException(403, "Mode berbagi berbeda.")
        if sample:
            sampled = sample.sampled
            age = time() - sampled / 1000
            project = wara.approved_point if wara.LIVE else site_projection.approved_point
            point = project(sample.east, sample.north, sample.accuracy)
            in_musala_range = False
            if wara.LIVE and old.include_musala and point is None:
                point = wara.approved_point(sample.east, sample.north, sample.accuracy, include_musala=True)
                in_musala_range = point is not None
            if wara.LIVE and point and sampled > old.sampled and age > 10:
                # Drop a delayed fix without revoking the consenting session. Never
                # extend its deadline. Require a coordinate-free resync before GPS.
                old.point = old.episode = old.first = None
                old.first_sample = 0
                old.unavailable = True
                old.sequence = data.sequence
                old.needs_reset = True
                raise HTTPException(409, "Posisi terlambat. Minta posisi baru.")
            if not point or sampled <= old.sampled or not -1 <= age <= 10:
                _active.pop(key)
                raise HTTPException(403, "Sampel tidak memenuhi syarat.")
            delay = min(delay, TTL - max(0, age))
        first = old.first if old.first is not None else now
        first_sample = old.first_sample or sampled
        if wara.LIVE and (now-first < 10 or sampled-first_sample < 10000):
            point = None
        record = Presence(session, data.key, now + delay, data.sequence, old.precise,
                          point, sampled, first, first_sample, stationary=old.stationary, until=old.until,
                                include_musala=old.include_musala)
        prompt = None
        if wara.LIVE and point and not in_musala_range and not old.stationary and point["accuracy"] <= 5:
            ep = old.episode
            # Keep only the current episode in the expiring share, never a trail.
            if not ep or sampled-old.sampled > TTL*1000:
                ep = new_episode(sample, now)
            else:
                ep = dict(ep)
                moved = dist(ep["origin"], (sample.north, sample.east)) > max(6, sample.accuracy*2)
                ep["moves"] = ep["moves"]+1 if moved else 0
                if ep["moves"] >= 3:
                    ep = new_episode(sample, now)
                elif not moved:
                    ep["duration"] = min(round((now-ep["start"])*1000), sampled-ep["sample"])//1000
            record.episode = ep
            if "sent" in ep and not ep.get("answer"):
                prompt = {"id": ep["id"], "reason": ep["reason"], "ring": now-ep["sent"] < 45}
        store(key, record, delay)
    return {"seconds": seconds, "visible": point is not None, "prompt": prompt}


def new_episode(sample, now):
    return dict(id=secrets.token_hex(12), origin=(sample.north, sample.east),
                start=now, sample=sample.sampled, moves=0, duration=0)


class RequestCheck(Start):
    episode: str
    reason: Literal["Konfirmasi tugas", "Pemeriksaan kondisi"]


class Reply(Stop):
    episode: str
    answer: Literal["Sedang bekerja", "Bekerja di tempat", "Istirahat", "Perlu bantuan"]


@app.post("/api/admin/field/{site}/confirm")
def request_check(data: RequestCheck, admin=Depends(radar.site_admin), db=Depends(db_session)):
    shift = db.query(FieldShift).filter_by(site=SITE, id=data.shift).first()
    check_window(data, shift)
    with _lock:
        record = _active.get((shift.id, shift.user_id))
        ep = record and record.episode
        if (not wara.LIVE or not wara.PLAN or not ep or data.episode != ep["id"]
                or record.deadline <= monotonic() or ep["duration"] < 1200 or ep["moves"]
                or "sent" in ep or not valid_session(db, shift.user_id, record.session)):
            raise HTTPException(409, "Konfirmasi sudah diminta atau posisi berubah.")
        ep.update(sent=monotonic(), reason=data.reason)
    audit(db,admin.id,'radar_confirmation_requested',f'{SITE}/{shift.id}')
    db.commit()
    return {"queued": True}


@app.post(PATH + "/reply")
async def reply(data: Reply, unlocked=Depends(current_user), shift=Depends(my_shift), creds=Depends(session_credentials)):
    check_window(data, shift)
    with _lock:
        record = _active.get((shift.id, shift.user_id))
        ep = record and record.episode
        if (not ep or data.episode != ep["id"] or record.key != data.key
                or record.session != decode_token(creds.credentials)["sid"]
                or record.deadline <= monotonic() or "sent" not in ep or "answer" in ep):
            raise HTTPException(409, "Permintaan sudah tidak aktif.")
        ep["answer"] = data.answer
    return {"ok": True}


@app.post(PATH + "/stop")
async def stop(data: Stop, db=Depends(db_session), user=Depends(session_user)):
    key = (data.shift, user.id)
    removed = False
    with _lock:
        old = _active.get(key)
        if old and old.key == data.key:
            _active.pop(key)
            removed = True
    if removed:
        await run_in_threadpool(log_share,db,key[1],"radar_stop",data.shift)
    return {"stopped": True}
