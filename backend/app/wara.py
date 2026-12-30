"""Wara compound pilot. Local metres only, no trails or raw device GPS."""
import hashlib
import logging
import json
import math
import os
from pathlib import Path

ROOT = Path(__file__).parent / "assets"
LIVE = os.getenv("PPA_WARA_LIVE") == "compound-v2"


def triangle_fit(controls, ids):
    """Affine map from PDF points to metres for a single control triangle."""
    a,b,c = (controls[i] for i in ids)
    u,v = b[0]-a[0], b[1]-a[1]
    w,z = c[0]-a[0], c[1]-a[1]
    det = u*z-v*w
    dx = [((b[i]-a[i])*z-(c[i]-a[i])*v)/det for i in (2,3)]
    dy = [(u*(c[i]-a[i])-w*(b[i]-a[i]))/det for i in (2,3)]
    origin = [a[i+2]-a[0]*dx[i]-a[1]*dy[i] for i in (0,1)]
    return {"triangle": [p[2:] for p in (a,b,c)], "matrixXY1_to_NE_m": [dx,dy,origin]}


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
    data.pop("maxAccuracy", None)
    data["scope"] = "compound-v2"
    # K1–K5 in PDF points and metres relative to the existing Wara origin.
    # K5 is the midpoint between Staf 1 and 2. U1/U2 are not fit controls.
    data["controls"] = [
        [178, 150, 135.7512491, 49.9881858],
        [574, 159, -31.8486192, 123.6397638],
        [149.16, 660.92, 51.0943519, -124.112531],
        [730.2, 732.68, -154.9969818, -49.5154186],
        [406.5, 373.5, 20.9403081, 1.6101897],
    ]
    # K6 lies on the centreline. Its along-road placement is estimated.
    data["controls"].append([523.5, 232.6, 9.41830095, 77.95376002])
    data["triangles"] = [[0,1,5],[1,3,5],[3,4,5],[4,0,5],[3,2,4],[2,0,4]]
    data["calibration"] = "K6"
    data["seamBounds"] = "directional-v9"
    data["fits"] = [triangle_fit(data["controls"], t) for t in data["triangles"]]
    # Smallest singular value, rounded down for disks spanning multiple fits.
    def floor_scale(fit):
        (a,b),(c,d),_ = fit["matrixXY1_to_NE_m"]
        trace = a*a+b*b+c*c+d*d
        det = a*d-b*c
        if det <= 0:
            raise ValueError("Invalid calibration triangle")
        return math.floor(1000*math.sqrt((trace-math.sqrt(max(0,trace**2-4*det**2)))/2))/1000
    data["minScale"] = min(map(floor_scale,data["fits"]))
    # Wara SVG: prayer building only. The separate forecourt starts at y=221.
    data["privateAreas"] = [[[296,146],[360,146],[360,215],[296,215]]]
    data["localChecksM"] = {"U1": 2.87, "U2": 2.70}
    # Retain global residuals as a safety allowance, not a site-wide 3m claim.
    data["checkErrorsM"] = {"U1": 15.81, "U2": 2.87}
    data["localMargin"] = 3
    data["margin"] = math.ceil(data["projection"]["fitRMSEm"])
    data["maxMargin"] = math.ceil(max(data["checkErrorsM"].values()))
    # Conservative local uplift near controls with residuals above the base margin.
    data["anchors"] = [[178,150,12.09], [574,159,11.22], [149.16,660.92,8.48],
                       [730.2,732.68,7.61], [345,425,15.81], [393.12,681.44,2.87]]
    data["policy"] = "wara-k6-musala"
    data["version"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    return data


PLAN = configure()


def local(p):
    (a,b),(c,d),(n,e) = PLAN["projection"]["matrixXY1_to_NE_m"]
    return a*p[0]+c*p[1]+n, b*p[0]+d*p[1]+e


def relation(n, e, ring, radius):
    return ring_relation(n, e, [local(p) for p in ring], radius)


def ring_relation(n, e, points, radius):
    inside = False
    for (a,b),(c,d) in zip(points, points[1:]+points[:1]):
        u,v = c-a,d-b
        t = min(1, max(0, ((n-a)*u+(e-b)*v)/(u*u+v*v or 1)))
        if math.hypot(n-a-u*t, e-b-v*t) <= radius+1e-7:
            return 0
        if (b > e) != (d > e) and n < a+u*(e-b)/v:
            inside = not inside
    return 1 if inside else -1


def margin_at(north, east):
    margin = PLAN["margin"]
    for x,y,error in PLAN["anchors"]:
        distance = math.dist((north,east),local((x,y)))
        margin = max(margin, math.ceil(error)-max(0, distance-16)/10)
    return margin


def project_fix(north, east):
    """Invert the local fit in measured NE space, never extrapolate a triangle."""
    for indices in PLAN["triangles"]:
        a, b, c = [PLAN["controls"][i] for i in indices]
        u, v = b[2]-a[2], b[3]-a[3]
        w, z = c[2]-a[2], c[3]-a[3]
        dn, de = north-a[2], east-a[3]
        det = u*z-v*w
        s, t = (dn*z-de*w)/det, (de*u-dn*v)/det
        if min(s, t, 1-s-t) >= -1e-9:
            xy = [a[i]+s*(b[i]-a[i])+t*(c[i]-a[i]) for i in (0,1)]
            return (*xy, "local")
    (a,b),(c,d),(n,e) = PLAN["projection"]["matrixXY1_to_NE_m"]
    x = ((north-n)*d-(east-e)*c)/(a*d-b*c)
    y = (a*(east-e)-b*(north-n))/(a*d-b*c)
    return x, y, "global"


def seam_inside(x, y, north, east, r):
    """Bound the inverse displacement along each fence segment's separating axis.
    On the convex K1-K4 hull, an inverse segment is piecewise affine. Its
    displacement is bounded by the largest support of the crossed triangles.
    The global check still covers the whole disk, including outside the hull.
    """
    fits = [f for f in PLAN["fits"] if ring_relation(north,east,f["triangle"],r) >= 0]
    ring = PLAN["fence"]
    if not fits or ring_relation(x,y,ring,0) != 1:
        return False
    for (a,b),(c,d) in zip(ring,ring[1:]+ring[:1]):
        u,v = c-a,d-b
        t = max(0,min(1,((x-a)*u+(y-b)*v)/(u*u+v*v or 1)))
        dx,dy = a+t*u-x,b+t*v-y
        for fit in fits:
            (i,j),(k,l),_ = fit["matrixXY1_to_NE_m"]
            det = i*l-j*k
            if det <= 0 or r*math.hypot(l*dx-j*dy,i*dy-k*dx)/det + 1e-6 >= dx*dx+dy*dy:
                return False
    return True


MUSALA_OPT_IN = "wara-k6-include-musala-v1"


def can_include_musala():
    # Only this known footprint can be opted into. Future zones fail closed.
    return bool(PLAN and PLAN["policy"] == "wara-k6-musala" and
                PLAN["privateAreas"] == [[[296,146],[360,146],[360,215],[296,215]]])


def approved_point(east, north, accuracy, *, include_musala=False):
    if not PLAN or not (math.isfinite(accuracy) and 0 < accuracy and abs(east)<500 and abs(north)<500):
        return None
    zones = [] if include_musala and can_include_musala() else PLAN["privateAreas"]
    x, y, model = project_fix(north, east)
    margin = PLAN["localMargin"] if model == "local" else margin_at(north,east)
    r = math.hypot(accuracy,margin)
    if relation(north,east,PLAN["fence"],r) != 1:
        return None
    radius_pt = None
    axes = None
    # A whole disk within one triangle has an exact affine footprint.
    # At seams retain the previous conservative enclosing disk.
    fit = next((f for f in PLAN["fits"] if ring_relation(north, east, f["triangle"], r) == 1), None)
    if model == "local" and fit:
        (a,b),(c,d),(n,e) = fit["matrixXY1_to_NE_m"]
        def safe(ring, expected):
            projected = [(a*i+c*j+n, b*i+d*j+e) for i,j in ring]
            return ring_relation(north,east,projected,r) == expected
        if not safe(PLAN["fence"],1) or not all(safe(z,-1) for z in zones):
            return None
        scale = r/(a*d-b*c)
        axes = [[d*scale,-b*scale],[-c*scale,a*scale]]
    elif model == "local":
        # An enclosing disk is conservative even across adjacent triangles.
        radius_pt = r / PLAN["minScale"]
        if (ring_relation(x, y, PLAN["fence"], radius_pt) != 1 and
                not (PLAN.get("seamBounds") == "directional-v9" and seam_inside(x,y,north,east,r))):
            return None
        if any(ring_relation(x, y, z, radius_pt) != -1 for z in zones):
            return None
    # Keep the original privacy envelope when the two estimates differ.
    if any(relation(north,east,z,r) != -1 for z in zones):
        return None
    label = "Lokal" if model == "local" else "Global"
    return dict(x=round(x,2), y=round(y,2), accuracy=math.ceil(accuracy),
                margin=round(margin,1), radius=round(r,2), radiusPt=radius_pt,
                axes=axes, model=model, zone=f"Mess Wara · Perkiraan {label}")


def building_centers():
    """Optional plan metadata only. Never use a building as a device fix."""
    value = os.getenv("PPA_WARA_F_CENTER")
    if not PLAN or not value:
        return {}
    try:
        lat, lon = map(float, value.split(","))
    except ValueError:
        return {}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return {}
    projection = PLAN["projection"]
    lat0, lon0 = projection["referenceLatLon"]
    sy, sx = projection["metresPerDegreeLatLon"]
    north, east = (lat - lat0) * sy, (lon - lon0) * sx
    x, y, model = project_fix(north, east)
    # Check the F footprint on the existing schematic. Never shift the origin.
    if model != "local" or not (536 <= x <= 574 and 159 <= y <= 284):
        return {}
    return {"F": {"north": north, "east": east, "x": round(x, 2), "y": round(y, 2)}}


# This additive field does not change the fence version accepted by existing phones.
if PLAN and os.getenv("PPA_WARA_F_CENTER"):
    centers = building_centers()
    if centers:
        PLAN["buildingCenters"] = centers
        logging.getLogger("uvicorn.error").info("Wara F reference loaded")
    else:
        logging.getLogger("uvicorn.error").warning("Wara F reference rejected")


def f_map_guides():
    """Schematic points on the existing Wara plan, never calibration inputs."""
    return [
        {"id": f"F{i}", "x": x, "y": y, "estimated": True}
        for i, (x, y) in enumerate([
            (536, 159), (574, 159), (574, 284), (536, 284),
            (555, 159), (574, 221.5), (555, 221.5), (536, 221.5), (555, 284),
        ], 1)
    ]


# Display metadata only. Keep the accepted K6 projection, version and consent intact.
if PLAN:
    PLAN["fMapGuides"] = f_map_guides()
