"""Tanjung work zones. No surveyed zone is enabled by default."""
from dataclasses import dataclass
from math import hypot, isfinite


@dataclass(frozen=True)
class WorkZone:
    name: str
    east: float
    north: float
    radius: float


@dataclass(frozen=True)
class Calibration:
    # Survey control tuples: east/north metres from Spotlight, then SVG x/y.
    controls: tuple
    validation: tuple
    zones: tuple[WorkZone, ...]

    def project(self, east, north):
        (e0, n0, x0, y0), (e1, n1, x1, y1), (e2, n2, x2, y2) = self.controls
        area = (e1-e0)*(n2-n0) - (e2-e0)*(n1-n0)
        if abs(area) < 1:
            raise ValueError("Titik kontrol hampir segaris")
        u = ((east-e0)*(n2-n0) - (north-n0)*(e2-e0)) / area
        v = ((north-n0)*(e1-e0) - (east-e0)*(n1-n0)) / area
        return x0 + u*(x1-x0) + v*(x2-x0), y0 + u*(y1-y0) + v*(y2-y0)

    def __post_init__(self):
        if not self.validation or not self.zones:
            raise ValueError("Kalibrasi dan zona kerja wajib diverifikasi")
        for e, n, x, y in (*self.controls, *self.validation):
            if not all(map(isfinite, (e, n, x, y))) or not (0 <= x <= 660 and 0 <= y <= 668.6):
                raise ValueError("Titik kalibrasi tidak valid")
        (_, _, a, b), (_, _, c, d), (_, _, f, g) = self.controls
        if abs((c-a)*(g-b) - (d-b)*(f-a)) < 1:
            raise ValueError("Titik denah hampir segaris")
        for zone in self.zones:
            if not (zone.name.strip() and 0 < zone.radius <= 153
                    and hypot(zone.east, zone.north) + zone.radius <= 153):
                raise ValueError("Zona kerja tidak valid")
        for e, n, x, y in self.validation:
            px, py = self.project(e, n)
            if (e, n) in [pair[:2] for pair in self.controls] or not hypot(px-x, py-y) <= 10:
                raise ValueError("Titik validasi independen di luar toleransi denah")


# Populate only with surveyed circles wholly within approved non-private areas.
calibration: Calibration | None = None


def approved_point(east, north, accuracy):
    if not calibration or not all(map(isfinite, (east, north, accuracy))):
        return None
    if not 0 < accuracy <= 30 or hypot(east, north) + accuracy > 153:
        return None
    for zone in calibration.zones:
        if hypot(east-zone.east, north-zone.north) + accuracy <= zone.radius:
            x, y = calibration.project(east, north)
            if 0 <= x <= 660 and 0 <= y <= 668.6:
                return {"x": round(x, 1), "y": round(y, 1), "accuracy": round(accuracy, 1),
                        "zone": zone.name}
    return None
