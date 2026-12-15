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
        [--layer 300:4096 --layer 50:2048] [--shp coastlines-split-4326.zip | --coast coast.json | --fetch] [-o html]
        [--ourairports DIR]

--ourairports DIR (OurAirports' airports.csv and runways.csv) also writes
the airports on the map into the .json, as tools/map_airports.py does (for
TRACK 3D's AIRPORTS).

--shp reads the coastlines from a file of osmdata.openstreetmap.de
(coastlines-split-4326.zip, about 900 MB, updated daily; the .zip as it
is, or the .shp out of it): one download for any number of airports, no
query to anyone, and a coastline that OSMCoastline could not repair is
not in a new file there (the previous one stays). Fetch it again only
when it changed: curl -z coastlines-split-4326.zip -R -O <its URL>.

--fetch asks overpass-api.de (one query, the widest box; about 100 MB and
a minute for 600 km around RJFF; tried again after 30, 60 and 120 s while
it is busy). It is a shared public server: for one airport now and then,
not for many (use --shp; overpass-api.de bans heavy users). Data: (c)
OpenStreetMap contributors, ODbL; the JSON carries the attribution that the
view shows. Needs Pillow (python3-pil).
"""
import argparse
import hashlib
import io
import json
import math
import os
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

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
    box = ",".join(str(x) for x in box_of(arp, half_km))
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


def box_of(arp, half_km):
    """(lat0, lon0, lat1, lon1) of the square half_km around arp, as fetch asks."""
    dlat = half_km / KM_PER_DEG
    dlon = half_km / (KM_PER_DEG * math.cos(math.radians(arp[0])))
    return arp[0] - dlat, arp[1] - dlon, arp[0] + dlat, arp[1] + dlon


SHP_POLYLINE = 3


def shp_ways(f, box):
    """The PolyLine parts of a Shapefile stream (.shp, lon/lat) that touch
    box (lat0, lon0, lat1, lon1), as ways_of gives them: [[(lat, lon), ...]].
    The file is read once from the start; records outside the box are only
    skipped (each carries its bounding box)."""
    head = f.read(100)
    if len(head) != 100 or int.from_bytes(head[0:4], "big") != 9994:
        raise ValueError("not a Shapefile (.shp)")
    if int.from_bytes(head[32:36], "little") != SHP_POLYLINE:
        raise ValueError("the Shapefile is not of lines (PolyLine)")
    lat0, lon0, lat1, lon1 = box
    out = []
    while True:
        rh = f.read(8)
        if len(rh) < 8:
            break
        n = int.from_bytes(rh[4:8], "big") * 2
        rec = f.read(n)
        if len(rec) != n:
            raise ValueError("the Shapefile ends inside a record")
        if n < 44 or int.from_bytes(rec[0:4], "little") != SHP_POLYLINE:
            continue                    # a null shape
        xmin, ymin, xmax, ymax = struct.unpack_from("<4d", rec, 4)
        if xmax < lon0 or xmin > lon1 or ymax < lat0 or ymin > lat1:
            continue
        nparts, npts = struct.unpack_from("<2i", rec, 36)
        parts = list(struct.unpack_from(f"<{nparts}i", rec, 44)) + [npts]
        xy = struct.unpack_from(f"<{2 * npts}d", rec, 44 + 4 * nparts)
        # osmdata's lines run the other way from OSM's ways (land on the
        # right; checked against Overpass maps of RJFF and RJAA): turned round
        for a, b in zip(parts, parts[1:]):
            if b - a >= 2:
                out.append([(xy[2 * i + 1], xy[2 * i]) for i in range(b - 1, a - 1, -1)])
    return out


def shp_date(path):
    """The data's date from the README.txt in osmdata's .zip ("Date of the
    data used is 2026-12-06T12:00:00Z"), else the file's own date."""
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.endswith("README.txt"):
                        for line in z.read(n).decode("utf-8", "replace").splitlines():
                            if line.startswith("Date of the data used is "):
                                return line.rsplit(" ", 1)[1]
        return time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(path)))
    except (OSError, zipfile.BadZipFile):
        return "?"


def read_shp(path, box):
    """shp_ways of a .shp file, or of the .shp inside a .zip (not unpacked)."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".shp")]
            if len(names) != 1:
                raise ValueError(f"{path}: expected one .shp inside, found {len(names)}")
            with z.open(names[0]) as f:
                return shp_ways(io.BufferedReader(f, 1 << 20), box)
    with open(path, "rb") as f:
        return shp_ways(io.BufferedReader(f, 1 << 20), box)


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
    src.add_argument("--shp", help="osmdata.openstreetmap.de coastlines-split-4326 (.zip or .shp)")
    src.add_argument("--coast", help="Overpass JSON (out geom) of natural=coastline ways")
    src.add_argument("--fetch", action="store_true", help="ask overpass-api.de")
    ap.add_argument("-o", "--out-dir", default="html")
    ap.add_argument("--ourairports", metavar="DIR", help="also list the airports on the map (tools/map_airports.py)")
    args = ap.parse_args(argv)
    arp = tuple(args.arp)
    try:
        layers = sorted(((float(h), int(n)) for h, n in (x.split(":") for x in (args.layer or ["300:4096", "50:2048"]))),
                        reverse=True)
    except ValueError:
        ap.error("--layer is HALF_KM:PIXELS")
    doc = None
    if args.shp:
        try:
            ways = read_shp(args.shp, box_of(arp, layers[0][0]))
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            print(f"{args.shp}: {e}", file=sys.stderr)
            return 1
        when = shp_date(args.shp)
    elif args.fetch:
        try:
            doc = fetch(arp, layers[0][0])
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print(f"Overpass: {e}; try again later, or save a query's answer and use --coast", file=sys.stderr)
            return 1
    else:
        with open(args.coast, encoding="utf-8") as f:
            doc = json.load(f)
    if doc is not None:
        when = (doc.get("osm3s") or {}).get("timestamp_osm_base") if isinstance(doc, dict) else None
    if isinstance(doc, dict) and doc.get("remark"):
        # Overpass answers 200 with a remark when it ran out of time or memory:
        # the ways are then only part of the box
        print(f"Overpass: {doc['remark']}", file=sys.stderr)
        print("the coastlines are incomplete: try again later", file=sys.stderr)
        return 1
    if doc is not None:
        ways = ways_of(doc)
    if not ways:
        print("no coastline in the box: the map would be all land", file=sys.stderr)
        return 1
    name = f"track3d-map-{args.icao.upper()}"
    meta = {"arp": [round(arp[0], 6), round(arp[1], 6)], "layers": [], "attribution": ATTRIBUTION}
    oa = None
    if args.ourairports:
        # checked before drawing: a missing file stops it before the images are written
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import map_airports as oa
        for n in ("airports.csv", "runways.csv"):
            if not os.path.isfile(os.path.join(args.ourairports, n)):
                print(f"--ourairports: no {n} in {args.ourairports}", file=sys.stderr)
                return 1
    for half_km, size in layers:
        stats = {}
        img = draw(ways, arp, half_km, size, stats)
        minority, total = stats["conflict"]
        if minority >= CONFLICT_MIN_VOTES and minority >= CONFLICT_SHARE * total:
            print(f"the {2 * half_km:g} km map: the coastlines do not close (one region got {minority} of "
                  f"{total} votes the other way), so land and sea run into each other and the map "
                  f"would be wrong; nothing written", file=sys.stderr)
            if args.shp:
                print(f"{args.shp} (OSM data of {when}): a coastline may be broken there; try a newer "
                      f"file", file=sys.stderr)
            else:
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
    if oa:
        oa.add_airports(meta, args.ourairports, args.icao)
        print(f"{name}.json: {len(meta['airports']['list'])} airports")
    with open(os.path.join(args.out_dir, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
        f.write("\n")
    print(f"{name}.json: {len(ways)} coastline ways")
    return 0


if __name__ == "__main__":
    sys.exit(main())
