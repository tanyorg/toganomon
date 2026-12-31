#!/usr/bin/env python3
"""Put the COVERAGE along its own track into a page that Track 3D's SAVE
wrote, for a demo.

A receiver's whole coverage shows where the receiver is; a page to publish
gets only the cells near the saved track: from coverage.json, the cells
whose centre is within --corridor-km (horizontally, any height) of the
track's ADS-B positions or the straight lines between them (gaps
included), so the holes the track itself went through show and little
else. The page says so (note) and opens with COVERAGE on, at ALL (or
--max-ft): not at the height the saving browser had picked.

    demo_coverage.py --page saved.html --coverage tracks/coverage.json \\
        -o docs/demo/index.html [--corridor-km 12] [--max-ft 45000] [--note TEXT]
"""
import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import toganomon as tg  # noqa: E402
import tracks  # noqa: E402
import common  # noqa: E402

CORRIDOR_KM = 12.0
STEP_KM = 0.5
COV_HEIGHTS = (1000, 2000, 3000, 5000, 10000, 20000, 45000)   # track3d.js's list; 45000 is ALL
DATA_RE = re.compile(r'(<script type="application/json" id="t3-data">)(.*?)(</script>)', re.S)


def track_path(records):
    """(east, north) km from the reference point along the records' ADS-B
    positions, every STEP_KM or closer (tg.airport.ARP_LAT/LON set)."""
    out = []
    for rec in records:
        fr = rec.get("frame")
        pts = sorted((p for p in rec.get("p") or [] if isinstance(p, list) and len(p) >= 7 and p[6] != 1
                      and all(common._isnum(v) for v in p[:3])), key=lambda p: p[0])
        xy = [tracks.frame_to_en(p[1], p[2], fr) for p in pts]
        for (e0, n0), (e1, n1) in zip(xy, xy[1:]):
            steps = max(1, math.ceil(math.hypot(e1 - e0, n1 - n0) / STEP_KM))
            out += [(e0 + (e1 - e0) * s / steps, n0 + (n1 - n0) * s / steps) for s in range(steps)]
        out += xy[-1:]
    return out


def corridor_cells(cells, path, corridor_km):
    """The rows of cells (coverage.json) whose centre is within corridor_km
    of a point of path."""
    km = tracks.COV_CELL_KM
    near = set()
    reach = math.ceil(corridor_km / km) + 1
    for e, n in path:
        i0, j0 = math.floor(e / km), math.floor(n / km)
        for i in range(i0 - reach, i0 + reach + 1):
            for j in range(j0 - reach, j0 + reach + 1):
                if math.hypot((i + 0.5) * km - e, (j + 0.5) * km - n) <= corridor_km:
                    near.add((i, j))
    return [r for r in cells if (r[0], r[1]) in near]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--page", required=True, help="a page Track 3D's SAVE wrote")
    ap.add_argument("--coverage", required=True, help="coverage.json (toganomon.py, [tracks] coverage = true)")
    ap.add_argument("--corridor-km", type=float, default=CORRIDOR_KM)
    ap.add_argument("--max-ft", type=int, default=COV_HEIGHTS[-1], choices=COV_HEIGHTS,
                    help="COVERAGE's height list at opening (default: ALL)")
    ap.add_argument("--note", default="only along this track")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    with open(a.page, encoding="utf-8") as f:
        html = f.read()
    found = list(DATA_RE.finditer(html))
    if not found:
        sys.exit("no Track 3D data in the page")
    m = found[-1]     # the page's own; track3d.js inside it has the same text in a string
    data = json.loads(m.group(2))
    with open(a.coverage, encoding="utf-8") as f:
        cov = json.load(f)
    if cov.get("v") != tracks.COV_VERSION or not isinstance(cov.get("cells"), list):
        sys.exit(f"coverage.json is not version {tracks.COV_VERSION}")
    tg.airport.ARP_LAT, tg.airport.ARP_LON = cov["params"]["arp"]
    cells = corridor_cells(cov["cells"], track_path(data.get("records") or []), a.corridor_km)
    data["coverage"] = dict(cov, cells=cells, note=a.note)
    data["coverageOn"] = True
    data["coverageMax"] = a.max_ft
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    out = html[:m.start(2)] + text + html[m.end(2):]
    common.write_atomic(a.out, out)
    lost = sum(1 for r in cells if r[4] / (r[3] + r[4]) >= 0.15)
    print(f"{a.out}: {len(cells)} of {len(cov['cells'])} cells ({lost} drawn), {len(out)} bytes")


if __name__ == "__main__":
    main()
