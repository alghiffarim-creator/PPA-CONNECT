"""Read-only Live Radar prototype. All roster entries and samples are fictional."""
import base64
import os
from pathlib import Path

from fastapi import Depends, HTTPException, Response

from .main import admin_only, app, current_user

SITE = "ppa-tanjung"


def has_access(user):
    grants = os.getenv("PPA_TANJUNG_RADAR_ADMIN_IDS", "").split(",")
    return user.role == "admin" and str(user.id) in {value.strip() for value in grants}


@app.get("/api/field/me/radar-access")
def radar_access(response: Response, user=Depends(current_user)):
    response.headers["Cache-Control"] = "private, no-store"
    return {"sites": [SITE] if has_access(user) else []}


@app.get("/api/admin/field/{site}/demo")
def radar_demo(site: str, response: Response, user=Depends(admin_only)):
    if site != SITE or not has_access(user):
        raise HTTPException(403, "Akses Live Radar untuk site ini diperlukan.")
    response.headers["Cache-Control"] = "private, no-store"
    asset = Path(__file__).parent / "assets" / "PPA_Tanjung_Site_Map.svg"
    return {
        "mode": "DEMO", "site": "PPA Tanjung", "snapshot": "10.30 WITA",
        "map": "data:image/svg+xml;base64," + base64.b64encode(asset.read_bytes()).decode(),
        "people": [
            {"id": "D1", "name": "Ari Demo", "shift": "Pagi", "status": "Aktif",
             "zone": "Jalur lapangan", "point": [182, 448], "sample": "10.30", "accuracy": 6},
            {"id": "D2", "name": "Dina Demo", "shift": "Pagi", "status": "Perlu verifikasi",
             "zone": "Jalur gudang", "point": [334, 97], "sample": "10.29", "accuracy": 8},
            {"id": "D3", "name": "Raka Demo", "shift": "Siang", "status": "GPS tidak pasti",
             "zone": None, "point": None, "sample": "10.08", "accuracy": None},
        ],
    }
