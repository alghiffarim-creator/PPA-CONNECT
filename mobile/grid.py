"""Produce deterministic JVM fixtures using the unchanged V9 server geometry."""
import json
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent / "backend"))
os.environ.update(PPA_WARA_LIVE="compound-v2", PPA_WARA_REFERENCE="0,0")
from app import wara

cases = []
for col in range(23):
    for row in range(18):
        n,e = wara.local([130 + col*30, 50 + row*42])
        cases.append([n,e,[3,5,10,16,30][(col+row)%5]])
for point in [(328,185), (328,218), (660,345), (420,645), (660,691)]:
    cases.append([*wara.local(point), 10])
cases.extend([[-16.088,90.044,25], [51.7198,-71.175,20]])
fixture = {"plan": wara.PLAN, "cases": [[n,e,a, bool(wara.approved_point(e,n,a))] for n,e,a in cases]}
(root / "android/app/src/test/resources/grid.json").write_text(json.dumps(fixture, separators=(",",":")))
