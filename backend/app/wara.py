"""Wara parking pilot. Local metres only, no trails or raw device GPS."""
import hashlib
import json
import math
import os
from pathlib import Path

ROOT = Path(__file__).parent / "assets"
LIVE = os.getenv("PPA_WARA_LIVE") == "parking-v1"


def configure():
    if not LIVE:
        return None
    try:
        lat, lon = map(float, os.environ["PPA_WARA_REFERENCE"].split(","))
    except (KeyError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    data = json.loads((ROOT / "wara-demo.json").read_text())
    data["projection"]["referenceLatLon"] = [lat, lon]
    data["parking"] = [[520, 655], [727, 655], [727, 731], [694, 729], [646, 725], [592, 719], [520, 709]]
    data["margin"] = data["projection"]["fitRMSEm"]
    data["version"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    return data


PLAN = configure()


def local(p):
    (a,b),(c,d),(n,e) = PLAN["projection"]["matrixXY1_to_NE_m"]
    return a*p[0]+c*p[1]+n, b*p[0]+d*p[1]+e


def relation(n, e, ring, radius):
    points = [local(p) for p in ring]
    inside = False
    for (a,b),(c,d) in zip(points, points[1:]+points[:1]):
        u,v = c-a,d-b
        t = min(1, max(0, ((n-a)*u+(e-b)*v)/(u*u+v*v or 1)))
        if math.hypot(n-a-u*t, e-b-v*t) <= radius+1e-7:
            return 0
        if (b > e) != (d > e) and n < a+u*(e-b)/v:
            inside = not inside
    return 1 if inside else -1


def approved_point(east, north, accuracy):
    if not PLAN or not (0 < accuracy <= 8 and abs(east)<500 and abs(north)<500):
        return None
    r = accuracy + PLAN["margin"]
    if any(relation(north,east,PLAN[k],r) != 1 for k in ("parking","fence")):
        return None
    if any(relation(north,east,z,r) != -1 for z in PLAN["privateAreas"]):
        return None
    (a,b),(c,d),(n,e) = PLAN["projection"]["matrixXY1_to_NE_m"]
    x = ((north-n)*d-(east-e)*c)/(a*d-b*c)
    y = (a*(east-e)-b*(north-n))/(a*d-b*c)
    return dict(x=round(x,2), y=round(y,2), accuracy=math.ceil(accuracy), zone="Parkir internal")
