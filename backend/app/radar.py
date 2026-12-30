"""Site-scoped field assignments and schematic site plan."""
import base64
import hashlib
import json
import os
from pathlib import Path
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import Column, Date, Integer, String, UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from fastapi import Depends, HTTPException, Response

from .main import Base, User, account_admin, app, audit, current_user, db_session

from . import wara

SITE = "mess-wara" if wara.LIVE else "ppa-tanjung"
# Site owner-designated administrator for PPA Tanjung.
RADAR_ADMIN_EMAIL_HASH = "d44b0aeb2b8d12c34bed4de06dc0270151d3ef9238957b5ea2c155c152f7f931"


def has_access(user):
    if user.role != "admin":
        return False
    # Wara may use a dedicated allowlist. An empty list explicitly denies access.
    grants = os.getenv("PPA_WARA_RADAR_ADMIN_IDS") if SITE == "mess-wara" else None
    if grants is None:
        grants = os.getenv("PPA_TANJUNG_RADAR_ADMIN_IDS")
    if grants is not None:
        return str(user.id) in {value.strip() for value in grants.split(",")}
    email = user.email.strip().lower()
    return hashlib.sha256(email.encode()).hexdigest() == RADAR_ADMIN_EMAIL_HASH


WARA_PREVIEW = "wara-preview"


def can_preview_wara(user):
    # The named owner must be explicitly enabled. Additional site grants do not transfer.
    if os.getenv("PPA_WARA_DEMO_OWNER") == "1" and has_access(user):
        if hashlib.sha256(user.email.strip().lower().encode()).hexdigest() == RADAR_ADMIN_EMAIL_HASH:
            return True
    grants = os.getenv("PPA_WARA_PREVIEW_ADMIN_IDS", "")
    return user.role == "admin" and str(user.id) in {item.strip() for item in grants.split(",")}


@app.get("/api/admin/field/wara-preview/plan")
def wara_preview(response: Response, user=Depends(account_admin)):
    if wara.LIVE or not can_preview_wara(user):
        raise HTTPException(403, "Akses pratinjau Wara diperlukan.")
    response.headers["Cache-Control"] = "private, no-store"
    assets = Path(__file__).parent / "assets"
    plan = json.loads((assets / "wara-demo.json").read_text(encoding="utf-8"))
    try:
        lat, lon = map(float, os.getenv("PPA_WARA_REFERENCE", "").split(","))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            plan["projection"]["referenceLatLon"] = [lat, lon]
    except ValueError:
        pass
    image = base64.b64encode((assets / "wara-base.svg").read_bytes()).decode("ascii")
    return {**plan, "map": "data:image/svg+xml;base64," + image, "demo": True}


@app.get("/api/admin/field/mess-wara/plan")
def live_plan(response: Response, user=Depends(account_admin)):
    if not wara.LIVE or not has_access(user):
        raise HTTPException(403, "Akses radar Wara diperlukan.")
    response.headers["Cache-Control"] = "private, no-store"
    image = base64.b64encode((wara.ROOT / "wara-base.svg").read_bytes()).decode()
    return {"map": "data:image/svg+xml;base64," + image,
            "buildingCenters": wara.PLAN.get("buildingCenters", {}) if wara.PLAN else {},
            "fMapGuides": wara.PLAN.get("fMapGuides", []) if wara.PLAN else [],
            "calibration": wara.PLAN["calibration"] if wara.PLAN else None,
            "localMargin": wara.PLAN["localMargin"] if wara.PLAN else None,
            "margin": wara.PLAN["margin"] if wara.PLAN else None,
            "maxMargin": wara.PLAN["maxMargin"] if wara.PLAN else None,
            "matrixXY1_to_NE_m": wara.PLAN["projection"]["matrixXY1_to_NE_m"] if wara.PLAN else None,
            "checkErrorsM": wara.PLAN["localChecksM"] if wara.PLAN else {},
            "fence": wara.PLAN["fence"] if wara.PLAN else []}


@app.get("/api/field/me/radar-access")
def radar_access(response: Response, user=Depends(current_user)):
    response.headers["Cache-Control"] = "private, no-store"
    sites = [SITE] if has_access(user) else []
    if not wara.LIVE and can_preview_wara(user):
        sites.append(WARA_PREVIEW)
    return {"sites": sites}


WITA = timezone(timedelta(hours=8))
BASE = "/api/admin/field/{site}"


def site_now():
    return datetime.now(WITA)


def site_admin(site: str, response: Response, user=Depends(account_admin)):
    if site != SITE or not has_access(user):
        raise HTTPException(403, "Akses Live Radar untuk site ini diperlukan.")
    response.headers["Cache-Control"] = "private, no-store"
    return user


class FieldShift(Base):
    __tablename__ = "field_shifts"
    __table_args__ = (UniqueConstraint("site", "day", "user_id"),)
    id = Column(Integer, primary_key=True)
    site = Column(String(40), nullable=False)
    day = Column(Date, nullable=False)
    user_id = Column(Integer, nullable=False)
    start = Column(String(5), nullable=False)
    end = Column(String(5), nullable=False)
    assignment = Column(String(120), nullable=False)


class ShiftInput(BaseModel):
    day: date
    user_id: int = Field(gt=0)
    start: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    end: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    assignment: str = Field(min_length=1, max_length=120)


def shift_status(shift, now):
    clock = now.strftime("%H:%M")
    if now.date() < shift.day or (now.date() == shift.day and clock < shift.start):
        return "Terjadwal"
    if now.date() > shift.day or clock >= shift.end or clock >= "16:50":
        return "Selesai"
    if "12:00" <= clock < "13:00":
        return "Istirahat"
    return "Dalam shift"


@app.get(BASE + "/overview")
def overview(day: date | None = None, admin=Depends(site_admin), db: Session = Depends(db_session)):
    from . import site_projection
    from .radius import current_status, radar_sessions
    now = site_now()
    day = day or now.date()
    rows = (db.query(FieldShift, User).join(User, FieldShift.user_id == User.id)
            .filter(FieldShift.site == SITE, FieldShift.day == day, User.active.is_(True))
            .order_by(FieldShift.start, User.name).all())
    sessions = radar_sessions(rows, db)
    # Deduplicate map polling. No position, coordinates or device identifiers.
    from .main import AuditEvent
    import time
    target = f"{SITE}/{day}"
    if not db.query(AuditEvent.id).filter_by(actor_id=admin.id,action='radar_view',target=target).filter(
            AuditEvent.created > time.time()-300).first():
        audit(db,admin.id,'radar_view',target)
        db.commit()
    asset = Path(__file__).parent / "assets" / "PPA_Tanjung_Site_Map.svg"
    return {
        "day": day, "today": now.date(), "clock": now.strftime("%H:%M"),
        "position_enabled": bool(wara.PLAN) if wara.LIVE else site_projection.calibration is not None,
        "map": None if wara.LIVE else "data:image/svg+xml;base64," + base64.b64encode(asset.read_bytes()).decode(),
        "people": [
            {"id": shift.id, "user_id": person.id, "name": person.name,
             "start": shift.start, "end": shift.end, "assignment": shift.assignment,
             "status": shift_status(shift, now), **current_status(shift, now, db, sessions)}
            for shift, person in rows
        ],
    }


@app.post(BASE + "/shifts", status_code=201)
def assign_shift(data: ShiftInput, admin=Depends(site_admin), db: Session = Depends(db_session)):
    now = site_now()
    if data.day < now.date() or (data.day == now.date() and data.end <= now.strftime("%H:%M")):
        raise HTTPException(400, "Pilih shift yang belum selesai.")
    if data.start >= data.end or data.end > "16:50" or (data.start >= "12:00" and data.end <= "13:00"):
        raise HTTPException(400, "Periksa jam kerja, jeda siang, dan batas selesai 16.50 WITA.")
    task = data.assignment.strip()
    if not task:
        raise HTTPException(400, "Isi tugas lapangan.")
    person = db.get(User, data.user_id)
    if not person or not person.active:
        raise HTTPException(400, "Pilih akun aktif.")
    shift = FieldShift(site=SITE, day=data.day, user_id=person.id, start=data.start,
                       end=data.end, assignment=task)
    db.add(shift)
    try:
        db.flush()
        shift_id = shift.id
        audit(db, admin.id, "field_shift_create", f"{SITE}/{shift_id}/{person.id}/{data.day}")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Karyawan sudah memiliki shift pada tanggal tersebut.")
    return {"id": shift_id}


@app.delete(BASE + "/shifts/{shift_id}")
def cancel_shift(shift_id: int, admin=Depends(site_admin), db: Session = Depends(db_session)):
    shift = db.query(FieldShift).filter_by(id=shift_id, site=SITE).with_for_update().first()
    if not shift:
        raise HTTPException(404, "Shift tidak ditemukan.")
    if shift_status(shift, site_now()) == "Selesai":
        raise HTTPException(409, "Shift sudah selesai.")
    audit(db, admin.id, "field_shift_cancel", f"{SITE}/{shift_id}/{shift.user_id}/{shift.day}")
    from .radius import clear_shift
    clear_shift(shift)
    db.delete(shift)
    db.commit()
    return {"cancelled": True}
