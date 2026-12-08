#!/usr/bin/env python3
"""Make the ground map of TRACK 3D (html/track3d.js) for one airport.

From OpenStreetMap coastlines (natural=coastline ways, as Overpass API
returns them with "out geom") around the airport's reference point, draw
north-up square images of land and sea, one per --layer HALF_KM:PIXELS
(a wide coarse one and a near fine one drawn over it), and write

    OUT_DIR/track3d-map-ICAO-<half_km>.png
    OUT_DIR/track3d-map-ICAO.json   {"arp": [lat, lon], "layers": [{"half_km", "image?v="}, ...]
                                     (widest first), "attribution"}

The sea is found from the coastlines themselves: OSM draws a coastline with
the land on its left, so the regions the coastlines enclose are voted sea
or land by points just right and left of them (draw). Only geography around
a public airport is used.

    make_track3d_map.py --icao RJFF --arp 33.5859 130.4507
        [--layer 300:4096 --layer 50:2048] [--coast coast.json | --fetch] [-o html]

--fetch asks overpass-api.de (one query, the widest box; about 100 MB and
a minute for 600 km around RJFF; tried again after 30, 60 and 120 s while
it is busy). Data: (c)
OpenStreetMap contributors, ODbL; the JSON carries the attribution that the
view shows. Needs Pillow (python3-pil).
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw

KM_PER_DEG = 111.2
OVERPASS = "https://overpass-api.de/api/interpreter"
ATTRIBUTION = "© OpenStreetMap contributors"
# Hue, not only brightness, tells land from sea on a dark page: sea blue,
# land a dull olive.
SEA = (6, 22, 46)
LAND = (34, 36, 28)
COAST = (92, 112, 132)


# Overpass is busy at times (502 / 504, or 429 when asked too often):
# try again after these waits.
RETRY_WAITS_S = (30, 60, 120)
RETRY_HTTP = {429, 502, 503, 504}


def fetch(arp, half_km, urlopen=urllib.request.urlopen, sleep=time.sleep):
    dlat = half_km / KM_PER_DEG
    dlon = half_km / (KM_PER_DEG * math.cos(math.radians(arp[0])))
    box = f"{arp[0] - dlat},{arp[1] - dlon},{arp[0] + dlat},{arp[1] + dlon}"
    q = f'[out:json][timeout:120];way["natural"="coastline"]({box});out geom;'
    data = urllib.parse.urlencode({"data": q}).encode()
    for wait in RETRY_WAITS_S + (None,):
        req = urllib.request.Request(OVERPASS, data=data, headers={"User-Agent": "toganomon-map/1"})
        try:
            with urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_HTTP or wait is None:
                raise
            why = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            if wait is None:
                raise
            why = str(getattr(e, "reason", e))
        print(f"Overpass: {why}; trying again in {wait} s", file=sys.stderr)
        sleep(wait)


def ways_of(doc):
    out = []
    for e in doc.get("elements", []):
        g = e.get("geometry") if e.get("type") == "way" else None
        if isinstance(g, list) and len(g) >= 2:
            out.append([(p["lat"], p["lon"]) for p in g if "lat" in p and "lon" in p])
    return out


SEED_STEP_PX = 4
# A region that gets many votes both ways joins land and sea through a gap
# in the coastlines (an edit half done in OSM, a box narrower than the
# map): the votes nearly cancel and a whole mainland can come out as sea.
# Measured at RJAA on 2026-12-08: a broken copy 3985 sea / 3683 land in one
# region (0.48), a good one at most 119 of 3676 (0.03).
CONFLICT_MIN_VOTES = 200
CONFLICT_SHARE = 0.25


def chords(pts, step):
    """(start, end) of consecutive pieces of a line at least step pixels
    long (a dense coastline gives one vote per few pixels, not per point)."""
    out, a = [], pts[0] if pts else None
    for p in pts[1:]:
        if math.hypot(p[0] - a[0], p[1] - a[1]) >= step:
            out.append((a, p))
            a = p
    if a is not None and len(pts) > 1 and a != pts[-1] and math.hypot(pts[-1][0] - a[0], pts[-1][1] - a[1]) >= 1:
        out.append((a, pts[-1]))
    return out


def draw(ways, arp, half_km, size, stats=None):
    """The land/sea image (RGB, size x size, north up).

    The coastlines split the image into regions. Each region is labelled
    by a flood fill, and decided by votes: a point just right of a
    coastline segment says sea, one just left says land (a single
    misplaced point, near a narrow spit, no longer floods a whole side).
    A region with no vote is land (inland, away from the coast). stats, a
    dict, gets "conflict": (minority, total) of the region whose votes
    disagree the most (see CONFLICT_*)."""
    k = size / (2 * half_km)
    cos0 = math.cos(math.radians(arp[0]))

    def px(lat, lon):
        x = (lon - arp[1]) * KM_PER_DEG * cos0
        y = (lat - arp[0]) * KM_PER_DEG
        return ((x + half_km) * k, (half_km - y) * k)

    LINE, FREE = 1, 0
    lab = Image.new("I", (size, size), FREE)
    d = ImageDraw.Draw(lab)
    lines = [[px(*p) for p in w] for w in ways]
    for pts in lines:
        d.line(pts, fill=LINE, width=2)
    votes, cast = {}, {}
    next_label = 2
    for pts in lines:
        for (x0, y0), (x1, y1) in chords(pts, SEED_STEP_PX):
            dx, dy = x1 - x0, y1 - y0
            n = math.hypot(dx, dy)
            # right of the direction of travel (image y points down): sea
            rx, ry = -dy / n, dx / n
            for side, vote in ((3, 1), (-3, -1)):
                mx, my = int((x0 + x1) / 2 + rx * side), int((y0 + y1) / 2 + ry * side)
                if not (0 <= mx < size and 0 <= my < size):
                    continue
                v = lab.getpixel((mx, my))
                if v == LINE:
                    continue
                if v == FREE:
                    v = next_label
                    next_label += 1
                    ImageDraw.floodfill(lab, (mx, my), v)
                votes[v] = votes.get(v, 0) + vote
                cast[v] = cast.get(v, 0) + 1
    if stats is not None:
        # minority votes = (all - |sum|) / 2
        stats["conflict"] = max((((cast[v] - abs(votes[v])) // 2, cast[v]) for v in cast), default=(0, 0))
    sea = {v for v, n in votes.items() if n > 0}
    out = Image.new("RGB", (size, size), LAND)
    out.putdata([COAST if v == LINE else SEA if v in sea else LAND for v in lab.getdata()])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Land/sea ground map for TRACK 3D from OSM coastlines.")
    ap.add_argument("--icao", required=True)
    ap.add_argument("--arp", nargs=2, type=float, required=True, metavar=("LAT", "LON"))
    ap.add_argument("--layer", action="append", metavar="HALF_KM:PIXELS",
                    help="one image: half its side in km and its side in pixels (default 300:4096 and 50:2048)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--coast", help="Overpass JSON (out geom) of natural=coastline ways")
    src.add_argument("--fetch", action="store_true", help="ask overpass-api.de")
    ap.add_argument("-o", "--out-dir", default="html")
    args = ap.parse_args(argv)
    arp = tuple(args.arp)
    try:
        layers = sorted(((float(h), int(n)) for h, n in (x.split(":") for x in (args.layer or ["300:4096", "50:2048"]))),
                        reverse=True)
    except ValueError:
        ap.error("--layer is HALF_KM:PIXELS")
    if args.fetch:
        try:
            doc = fetch(arp, layers[0][0])
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print(f"Overpass: {e}; try again later, or save a query's answer and use --coast", file=sys.stderr)
            return 1
    else:
        with open(args.coast, encoding="utf-8") as f:
            doc = json.load(f)
    when = (doc.get("osm3s") or {}).get("timestamp_osm_base") if isinstance(doc, dict) else None
    if isinstance(doc, dict) and doc.get("remark"):
        # Overpass answers 200 with a remark when it ran out of time or memory:
        # the ways are then only part of the box
        print(f"Overpass: {doc['remark']}", file=sys.stderr)
        print("the coastlines are incomplete: try again later", file=sys.stderr)
        return 1
    ways = ways_of(doc)
    if not ways:
        print("no coastline in the box: the map would be all land", file=sys.stderr)
        return 1
    name = f"track3d-map-{args.icao.upper()}"
    meta = {"arp": [round(arp[0], 6), round(arp[1], 6)], "layers": [], "attribution": ATTRIBUTION}
    for half_km, size in layers:
        stats = {}
        img = draw(ways, arp, half_km, size, stats)
        minority, total = stats["conflict"]
        if minority >= CONFLICT_MIN_VOTES and minority >= CONFLICT_SHARE * total:
            print(f"the {2 * half_km:g} km map: the coastlines do not close (one region got {minority} of "
                  f"{total} votes the other way), so land and sea run into each other and the map "
                  f"would be wrong; nothing written", file=sys.stderr)
            print(f"OSM data as of {when or '?'}: a coastline may be half edited; fetch again "
                  f"later (--fetch), and give --coast only an answer for this --arp and the "
                  f"widest --layer", file=sys.stderr)
            return 1
        image = f"{name}-{half_km:g}.png"
        path = os.path.join(args.out_dir, image)
        img.save(path, optimize=True)
        # ?v= of the content: a redrawn image is not taken from a browser cache
        with open(path, "rb") as f:
            v = hashlib.sha256(f.read()).hexdigest()[:10]
        meta["layers"].append({"half_km": half_km, "image": f"{image}?v={v}"})
        print(f"{image}: {size} px for {2 * half_km:g} km")
    with open(os.path.join(args.out_dir, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
        f.write("\n")
    print(f"{name}.json: {len(ways)} coastline ways")
    return 0


if __name__ == "__main__":
    sys.exit(main())
