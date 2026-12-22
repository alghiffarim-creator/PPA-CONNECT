"""OwnTracks HTTP pilot for the designated Wara owner. Single worker, no GPS history."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import secrets
from time import monotonic, time
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import HTTPBasic
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import main, radar, radius, wara
from .main import app, current_user, db_session, decode_token, session_credentials


@dataclass
class Device:
    digest: bytes
    sid: str
    assignment: tuple
    key: str
    version: str
    since: float
    latest: int = 0


_devices = {}
basic = HTTPBasic(auto_error=False)


def eligible(user):
    return (wara.LIVE and radar.SITE == "mess-wara" and user and user.active and
            radar.has_access(user) and
            sha256(user.email.strip().lower().encode()).hexdigest() == radar.RADAR_ADMIN_EMAIL_HASH)


def presence(device):
    if device:
        with radius._lock:
            record = radius._active.get(device.assignment)
            if (record and record.key == device.key and record.session == device.sid
                    and record.until > monotonic()):
                return record


def status(user, creds, shift, db):
    if not eligible(user):
        return {}
    device = _devices.get(user.id)
    record = presence(device)
    own = bool(device and device.sid == decode_token(creds.credentials)["sid"])
    if record and not own and not main.valid_session(db, user.id, device.sid):
        record = None
    info = {"paired": own, "active": bool(record), "assigned": bool(shift)}
    if record:
        info.update(last=record.sampled, live=bool(record.point and record.deadline > monotonic()),
                    received=bool(record.sequence))
        ep = record.episode
        if own and ep and "sent" in ep and "answer" not in ep and record.deadline > monotonic():
            info["prompt"] = {"id": ep["id"], "reason": ep["reason"]}
    return {"owntracks": info}


class Consent(radius.Begin):
    consent: Literal["personal-server-filter-v1"]


@app.post(radius.PATH + "/owntracks/start")
async def begin(data: Consent, response: Response, user=Depends(current_user),
                shift=Depends(radius.my_shift), creds=Depends(session_credentials)):
    if not eligible(user) or not data.precise:
        raise HTTPException(403)
    response.headers["Cache-Control"] = "private, no-store"
    sid = decode_token(creds.credentials)["sid"]
    device = _devices.get(user.id)
    password = None
    if not device or device.sid != sid:
        password = secrets.token_urlsafe(32)
    result = await radius.start(data, shift, creds)
    digest = sha256(password.encode()).digest() if password else device.digest
    _devices[user.id] = Device(digest, sid, (shift.id, user.id), result["key"], data.version, time())
    return {"password": password, "resume": "resume_in" in result}


@app.post(radius.PATH + "/owntracks/stop")
async def revoke(user=Depends(current_user)):
    if not eligible(user):
        raise HTTPException(403)
    device = _devices.pop(user.id, None)
    if device:
        await radius.stop(radius.Stop(shift=device.assignment[0], key=device.key), user)
    return {"stopped": True}


class Answer(radius.Start):
    episode: str
    answer: Literal["Sedang bekerja", "Bekerja di tempat", "Perlu bantuan"]


@app.post(radius.PATH + "/owntracks/reply")
async def reply(data: Answer, user=Depends(current_user), shift=Depends(radius.my_shift),
                creds=Depends(session_credentials)):
    device = _devices.get(user.id)
    if not eligible(user) or not presence(device) or device.sid != decode_token(creds.credentials)["sid"]:
        raise HTTPException(403)
    return await radius.reply(radius.Reply(**data.model_dump(), key=device.key), shift, creds)


class Fix(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    acc: float = Field(gt=0, le=100000)
    tst: float = Field(gt=0, lt=10**11)


@app.post("/api/owntracks")
async def receive(request: Request, auth=Depends(basic), db=Depends(db_session)):
    # Never echo a payload in validation errors or put credentials in a URL.
    if request.url.scheme != "https" or not auth or auth.username != "ppa":
        raise HTTPException(401)
    digest = sha256(auth.password.encode()).digest()
    device = next((d for d in _devices.values() if secrets.compare_digest(d.digest, digest)), None)
    if not device:
        raise HTTPException(401)
    record = presence(device)
    if not record:
        return []
    shift_id, uid = device.assignment
    if (not eligible(db.get(main.User, uid)) or not main.valid_session(db, uid, device.sid)
            or not wara.PLAN or wara.PLAN["version"] != device.version):
        raise HTTPException(403)
    shift = db.query(radar.FieldShift).filter_by(id=shift_id, site=radar.SITE, user_id=uid).first()
    if not shift or radius.window(shift, radar.site_now()) < 1:
        return []
    try:
        body = await request.json()
    except (ValueError, RecursionError):
        return []
    if not isinstance(body, dict) or body.get("_type") != "location":
        return []
    if _devices.get(uid) is not device or presence(device) is not record:
        return []
    fields = dict(shift=shift.id, key=device.key, sequence=record.sequence+1)

    def mask():
        radius.apply_update(radius.Update(**fields, unavailable=True), shift, device.sid)
        fields["sequence"] += 1

    try:
        fix = Fix.model_validate(body)
    except ValidationError:
        mask()
        return []
    if (not fix.tst.is_integer() or fix.tst < device.since or fix.tst <= device.latest or not -1 <= time()-fix.tst <= 10
            or not radius.window(shift, datetime.fromtimestamp(fix.tst, radar.WITA))):
        return []
    device.latest = int(fix.tst)
    projection = wara.PLAN["projection"]
    lat, lon = projection["referenceLatLon"]
    m, n = projection["metresPerDegreeLatLon"]
    east, north = (fix.lon-lon)*n, (fix.lat-lat)*m
    if not wara.approved_point(east, north, fix.acc):
        mask()
        if wara.relation(north, east, wara.PLAN["fence"], fix.acc+wara.PLAN["maxMargin"]) == -1:
            await radius.stop(radius.Stop(shift=shift.id, key=device.key), db.get(main.User, uid))
        return []
    if record.deadline <= monotonic() or (record.sampled and fix.tst*1000-record.sampled >= radius.TTL*1000):
        mask()
    sample = radius.Sample(east=east, north=north, accuracy=fix.acc, sampled=device.latest*1000)
    radius.apply_update(radius.Update(**fields, position=sample), shift, device.sid)
    return []
