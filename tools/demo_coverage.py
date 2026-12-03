#!/usr/bin/env python3
"""Put a made-up COVERAGE into a page that Track 3D's SAVE wrote, for a demo.

The real coverage of a receiver shows where the receiver is, so a page to
publish gets cells of an imaginary receiver instead: at the airport's
reference point (the map's), ANTENNA_M above the airport, losing aircraft
beyond its radio horizon (4/3 earth) and behind made-up ridges
(--ridge FROM_DEG:TO_DEG:MASK_DEG, elevation angle it hides below). Only
where to count comes from real tracks: the ADS-B positions of the day
files given (the airport's routes), joined over any gap and cut at
--radius-km from the airport, so that neither the real receiver's holes
nor the edge of its range shape the cells; whether the imaginary receiver
sees a piece is the model's alone. The cells are as toganomon.py makes them (COV_VERSION, the same
cell size, step and least number of tracks), with "note" set so the view
says what they are, and the page opens with COVERAGE on.

    demo_coverage.py --page saved.html --tracks tracks-*.jsonl -o docs/demo/index.html
        [--ridge 40:110:4.0 --ridge 235:285:3.5] [--radius-km 100] [--antenna-m 30] [--note TEXT]
"""
import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import toganomon as tg  # noqa: E402

ANTENNA_M = 30.0
EARTH_K_M = 4 / 3 * 6371000.0     # effective earth radius for VHF/UHF
SOFT_HORIZON = 0.08               # share of the horizon distance over which loss fades in
SOFT_MASK_DEG = 0.6
DATA_RE = re.compile(r'(<script type="application/json" id="t3-data">)(.*?)(</script>)', re.S)
DEFAULT_RIDGES = ("40:110:4.0", "235:285:3.5")
RADIUS_KM = 100.0


def lost_share(e_km, n_km, h_ft, ridges, antenna_m=ANTENNA_M):
    """0..1: how much of the time the imaginary receiver at (0, 0) misses
    an aircraft at e_km east, n_km north, h_ft above the airport."""
    d_km = math.hypot(e_km, n_km)
    h_m = max(0.0, h_ft * 0.3048)
    horizon_km = math.sqrt(2 * EARTH_K_M) / 1000 * (math.sqrt(antenna_m) + math.sqrt(h_m))
    p = min(1.0, max(0.0, 0.5 - (horizon_km - d_km) / horizon_km / SOFT_HORIZON))
    if d_km > 0.5:
        az = math.degrees(math.atan2(e_km, n_km)) % 360
        d_m = d_km * 1000
        elev = math.degrees(math.atan2(h_m - antenna_m - d_m * d_m / (2 * EARTH_K_M), d_m))
        for a0, a1, mask in ridges:
            inside = a0 <= az <= a1 if a0 <= a1 else (az >= a0 or az <= a1)
            if inside:
                p = max(p, min(1.0, max(0.0, 0.5 - (elev - mask) / SOFT_MASK_DEG)))
    return p


def demo_cells(records, ridges, radius_km=RADIUS_KM, antenna_m=ANTENNA_M):
    """{(i, j, k): [seen s, lost s, tracks]} of the imaginary receiver along
    the ADS-B positions of records (tracks day file lines), within
    radius_km of the airport."""
    cells = {}
    for rec in records:
        fr = rec.get("frame") if isinstance(rec, dict) else None
        pts = rec.get("p") if isinstance(rec, dict) else None
        if not isinstance(fr, dict) or not isinstance(pts, list) or not tg._isnum(fr.get("true_track")):
            continue
        ps = []
        for p in pts:
            if (isinstance(p, list) and len(p) >= 7 and all(tg._isnum(v) for v in p[:4]) and p[6] != 1):
                e, n = tg.frame_to_en(p[1], p[2], fr)
                ps.append((p[0], e, n, max(0.0, p[3])))
        ps.sort(key=lambda x: x[0])
        seen = set()
        for p, q in zip(ps, ps[1:]):
            dt = q[0] - p[0]
            if dt <= 0:
                continue
            steps = max(1, math.ceil(dt / tg.COV_STEP_S))
            w = dt / steps
            for s in range(steps):
                f = (s + 0.5) / steps
                e, n, h = (p[1] + (q[1] - p[1]) * f, p[2] + (q[2] - p[2]) * f, p[3] + (q[3] - p[3]) * f)
                if math.hypot(e, n) > radius_km:
                    continue
                key = (math.floor(e / tg.COV_CELL_KM), math.floor(n / tg.COV_CELL_KM), math.floor(h / tg.COV_CELL_FT))
                lost = lost_share(e, n, h, ridges, antenna_m)
                c = cells.setdefault(key, [0.0, 0.0, 0])
                c[0] += w * (1 - lost)
                c[1] += w * lost
                if key not in seen:
                    seen.add(key)
                    c[2] += 1
    return cells


def parse_ridge(text):
    a0, a1, mask = (float(x) for x in text.split(":"))
    return a0 % 360, a1 % 360, mask


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--page", required=True, help="a page Track 3D's SAVE wrote")
    ap.add_argument("--tracks", nargs="+", required=True, help="tracks-YYYY-MM-DD.jsonl files (where to count)")
    ap.add_argument("--ridge", action="append", help="FROM_DEG:TO_DEG:MASK_DEG (default %s)" % " ".join(DEFAULT_RIDGES))
    ap.add_argument("--radius-km", type=float, default=RADIUS_KM)
    ap.add_argument("--antenna-m", type=float, default=ANTENNA_M)
    ap.add_argument("--note", default="imaginary receiver (demo)")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    with open(a.page, encoding="utf-8") as f:
        html = f.read()
    found = list(DATA_RE.finditer(html))
    if not found:
        sys.exit("no Track 3D data in the page")
    m = found[-1]     # the page's own; track3d.js inside it has the same text in a string
    data = json.loads(m.group(2))
    arp = (data.get("map") or {}).get("arp")
    if not (isinstance(arp, list) and len(arp) == 2 and all(tg._isnum(v) for v in arp)):
        sys.exit("the page has no ground map (its arp places the imaginary receiver)")
    tg.ARP_LAT, tg.ARP_LON = arp
    records, days = [], []
    for path in a.tracks:
        mm = re.search(r"tracks-(\d{4}-\d{2}-\d{2})\.jsonl$", path)
        if mm:
            days.append(mm[1])
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    records.append(json.loads(line))
                except ValueError:
                    pass
    ridges = [parse_ridge(r) for r in (a.ridge or DEFAULT_RIDGES)]
    rows = tg._cov_rows(demo_cells(records, ridges, a.radius_km, a.antenna_m), tg.COV_MIN_TRACKS)
    data["coverage"] = {"v": tg.COV_VERSION, "t": int(data["records"][-1]["t"]) if data.get("records") else 0,
                        "params": tg.cov_params(), "days": [min(days), max(days)] if days else None,
                        "n_days": len(days), "complete": True, "cells": rows, "note": a.note}
    data["coverageOn"] = True
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    out = html[:m.start(2)] + text + html[m.end(2):]
    tg.write_atomic(a.out, out)
    lost = sum(1 for r in rows if r[4] / (r[3] + r[4]) >= 0.15)
    print(f"{a.out}: {len(rows)} cells ({lost} drawn), {len(records)} tracks, {len(out)} bytes")


if __name__ == "__main__":
    main()
