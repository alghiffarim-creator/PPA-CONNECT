"""Short-lived, device-reported presence for the single-worker Tanjung service."""
import asyncio
import secrets
from time import monotonic, time
from dataclasses import dataclass, asdict
from threading import Lock

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .main import current_user, db_session, decode_token, session_credentials, valid_session
from . import radar, site_projection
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


# One current share per assignment. Never persist a sample or a trail.
_active = {}
_lock = Lock()


def expire(key, deadline):
    with _lock:
        if key in _active and _active[key].deadline == deadline:
            _active.pop(key)


def clear_shift(shift):
    with _lock:
        _active.pop((shift.id, shift.user_id), None)


def current_status(shift, now, db):
    if shift_status(shift, now) != "Dalam shift":
        return {"radius_seconds": 0}
    with _lock:
        record = _active.get((shift.id, shift.user_id))
    if not record or not record.sequence:
        return {"radius_seconds": 0}
    if not valid_session(db, shift.user_id, record.session):
        return {"radius_seconds": 0}
    seconds = max(0, int(record.deadline - monotonic()))
    result = {"radius_seconds": seconds}
    if record.point and seconds and site_projection.calibration:
        result["position"] = {**record.point, "age": max(0, int(time() - record.sampled / 1000))}
    return result


def window(shift, now):
    if shift_status(shift, now) != "Dalam shift":
        return 0
    hour, minute = map(int, shift.end.split(":"))
    end = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now.hour < 12:
        end = min(end, now.replace(hour=12, minute=0, second=0, microsecond=0))
    return (end - now).total_seconds()


def my_shift(user=Depends(current_user), db: Session = Depends(db_session)):
    return db.query(FieldShift).filter_by(site=SITE, user_id=user.id, day=radar.site_now().date()).first()


@app.get(PATH)
def availability(shift=Depends(my_shift)):
    if not shift:
        return {}
    now = radar.site_now()
    config = site_projection.calibration
    zones = [asdict(z) for z in config.zones] if config and window(shift, now) else []
    return {"zones": zones, "shift": shift.id, "status": shift_status(shift, now), "end": shift.end,
            "seconds": window(shift, now)}


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    shift: int


class Begin(Start):
    precise: bool = False


class Stop(Start):
    key: str = Field(min_length=32, max_length=32)


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    east: float
    north: float
    accuracy: float
    sampled: int = Field(gt=0, lt=10**14)


class Update(Stop):
    position: Sample | None = None
    sequence: int = Field(gt=0)


def store(key, record, delay):
    _active[key] = record
    asyncio.get_running_loop().call_later(delay, expire, key, record.deadline)


def check_window(data, shift):
    seconds = window(shift, radar.site_now()) if shift and data.shift == shift.id else 0
    if seconds < 1:
        raise HTTPException(403, "Shift sedang tidak aktif.")
    return seconds


@app.post(PATH + "/start")
async def start(data: Begin, shift=Depends(my_shift), creds=Depends(session_credentials)):
    seconds = check_window(data, shift)
    delay = min(seconds, TTL)
    session = decode_token(creds.credentials)["sid"]
    if data.precise and not site_projection.calibration:
        raise HTTPException(403, "Zona kerja belum terverifikasi.")
    record = Presence(session, secrets.token_hex(16), monotonic() + delay, precise=data.precise)
    with _lock:
        store((shift.id, shift.user_id), record, delay)
    return {"key": record.key, "seconds": seconds}


@app.post(PATH + "/inside")
async def inside(data: Update, shift=Depends(my_shift), creds=Depends(session_credentials)):
    seconds = check_window(data, shift)
    session = decode_token(creds.credentials)["sid"]
    key = (shift.id, shift.user_id)
    with _lock:
        old = _active.get(key)
        now = monotonic()
        if (not old or old.session != session or old.key != data.key or
                old.deadline <= now or old.sequence >= data.sequence):
            raise HTTPException(409, "Sesi berbagi berakhir.")
        delay = min(seconds, TTL)
        point, sampled = None, 0
        sample = data.position
        if old.precise != (sample is not None):
            raise HTTPException(403, "Mode berbagi berbeda.")
        if sample:
            sampled = sample.sampled
            age = time() - sampled / 1000
            point = site_projection.approved_point(sample.east, sample.north, sample.accuracy)
            if not point or sampled <= old.sampled or not -1 <= age <= 10:
                _active.pop(key)
                raise HTTPException(403, "Sampel tidak memenuhi syarat.")
            delay = min(delay, TTL - max(0, age))
        store(key, Presence(session, data.key, now + delay, data.sequence,
                            old.precise, point, sampled), delay)
    return {"seconds": seconds}


@app.post(PATH + "/stop")
async def stop(data: Stop, user=Depends(current_user)):
    key = (data.shift, user.id)
    with _lock:
        old = _active.get(key)
        if old and old.key == data.key:
            _active.pop(key)
    return {"stopped": True}
