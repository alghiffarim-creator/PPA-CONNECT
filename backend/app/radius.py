"""Short-lived, device-reported presence for the single-worker Tanjung service."""
import asyncio
import secrets
from time import monotonic
from dataclasses import dataclass
from threading import Lock

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .main import current_user, db_session, decode_token, session_credentials, valid_session
from . import radar
from .radar import FieldShift, SITE, app, shift_status

TTL = 45
PATH = "/api/field/me/radius"


@dataclass
class Presence:
    session: str
    key: str
    deadline: float
    sequence: int = 0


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


def remaining(shift, now, db):
    if shift_status(shift, now) != "Dalam shift":
        return 0
    with _lock:
        record = _active.get((shift.id, shift.user_id))
    if not record or not record.sequence:
        return 0
    if not valid_session(db, shift.user_id, record.session):
        return 0
    return max(0, int(record.deadline - monotonic()))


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
    return {"shift": shift.id, "status": shift_status(shift, now), "end": shift.end,
            "seconds": window(shift, now)}


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    shift: int


class Stop(Start):
    key: str = Field(min_length=32, max_length=32)


class Update(Stop):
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
async def start(data: Start, shift=Depends(my_shift), creds=Depends(session_credentials)):
    seconds = check_window(data, shift)
    delay = min(seconds, TTL)
    session = decode_token(creds.credentials)["sid"]
    record = Presence(session, secrets.token_hex(16), monotonic() + delay)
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
        store(key, Presence(session, data.key, now + delay, data.sequence), delay)
    return {"seconds": seconds}


@app.post(PATH + "/stop")
async def stop(data: Stop, user=Depends(current_user)):
    key = (data.shift, user.id)
    with _lock:
        old = _active.get(key)
        if old and old.key == data.key:
            _active.pop(key)
    return {"stopped": True}
