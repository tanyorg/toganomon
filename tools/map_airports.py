#!/usr/bin/env python3
"""Add the airports on a TRACK 3D ground map to its .json (AIRPORTS).

Reads OurAirports' airports.csv and runways.csv (public domain,
https://ourairports.com/data/) and writes into track3d-map-ICAO.json,
next to its layers, every airport inside the widest layer's square:

    "airports": {"source": "...", "home": "RJFF",
                 "list": [{"icao": "RJFS", "iata": "HSG", "pos": [lat, lon],
                           "rwy": [["11/29", lat1, lon1, lat2, lon2], ...]}, ...]}

An airport is one of type large_airport, medium_airport or small_airport
with a four-letter code in icao_code, or else in gps_code: military fields
often have their ICAO code only there (JASDF Tsuiki: gps_code RJFZ), and
they belong on the map as much as an airport with flights. Heliports,
seaplane bases and closed airports are left out, and so are closed
runways, helipads and runways without both threshold positions (an
airport without any is drawn as a point). --min-runway-m leaves out the
airports whose longest open runway is shorter (default 0: none; for a
crowded map, e.g. around KJFK). --home (the map's own airport) is always
in, whatever its type. Each runway is drawn as it is: RJFF's 16L/34R and
16R/34L stay two lines, though toganomon judges them as one (16/34).

    map_airports.py track3d-map-RJFF.json --ourairports DIR [--home RJFF] [--min-runway-m 0]

The images are not drawn again; run it again on a newer OurAirports to
bring the list up to date. tools/make_track3d_map.py --ourairports DIR does
the same while drawing a map.
"""
import argparse
import csv
import datetime
import json
import math
import os
import sys

KM_PER_DEG = 111.2
FT_TO_M = 0.3048
TYPES = ("large_airport", "medium_airport", "small_airport")


def _float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def code_of(row):
    """The four-letter code of an airports.csv row (icao_code, else
    gps_code), or ''."""
    for k in ("icao_code", "gps_code"):
        c = (row.get(k) or "").strip().upper()
        if len(c) == 4 and c.isalpha():
            return c
    return ""


def runway_of(row):
    """A runways.csv row -> ["11/29", lat1, lon1, lat2, lon2], or None
    (closed, a helipad, a threshold position missing)."""
    if (row.get("closed") or "").strip() == "1":
        return None
    le, he = (row.get("le_ident") or "").strip(), (row.get("he_ident") or "").strip()
    if not le or not he or le.upper().startswith("H"):
        return None
    pos = [_float(row.get(k)) for k in ("le_latitude_deg", "le_longitude_deg", "he_latitude_deg", "he_longitude_deg")]
    if None in pos:
        return None
    return [f"{le}/{he}"] + [round(v, 6) for v in pos]


def longest_m(rows):
    """{airport ident: its longest open runway (m)} from runways.csv rows."""
    out = {}
    for r in rows:
        if (r.get("closed") or "").strip() == "1":
            continue
        le = (r.get("le_ident") or "").strip().upper()
        ft = _float(r.get("length_ft"))
        if ft is None or le.startswith("H"):
            continue
        out[r["airport_ident"]] = max(out.get(r["airport_ident"], 0.0), ft * FT_TO_M)
    return out


def inside(lat, lon, arp, half_km):
    """True when (lat, lon) is in the square of half_km around arp (north-up,
    as the map's images)."""
    return (abs(lat - arp[0]) * KM_PER_DEG <= half_km
            and abs(lon - arp[1]) * KM_PER_DEG * math.cos(math.radians(arp[0])) <= half_km)


def airports_on_map(airports, runways, arp, half_km, home="", min_runway_m=0.0):
    """airports.csv rows, runways.csv rows -> the "list" for the map: the
    home airport first, then the others nearest first."""
    home = (home or "").upper()
    longest = longest_m(runways)
    rwys = {}
    for r in runways:
        rw = runway_of(r)
        if rw:
            rwys.setdefault(r["airport_ident"], []).append(rw)
    out, seen = [], set()
    for a in airports:
        code = code_of(a)
        lat, lon = _float(a.get("latitude_deg")), _float(a.get("longitude_deg"))
        if not code or lat is None or lon is None or code in seen:
            continue
        if code != home:
            if a.get("type") not in TYPES or not inside(lat, lon, arp, half_km):
                continue
            if min_runway_m > 0 and longest.get(a["ident"], 0.0) < min_runway_m:
                continue
        seen.add(code)
        iata = (a.get("iata_code") or "").strip().upper()
        out.append({"icao": code, "iata": iata if len(iata) == 3 and iata.isalpha() else None,
                    "pos": [round(lat, 6), round(lon, 6)], "rwy": sorted(rwys.get(a["ident"], []))})

    def key(e):
        dy = (e["pos"][0] - arp[0]) * KM_PER_DEG
        dx = (e["pos"][1] - arp[1]) * KM_PER_DEG * math.cos(math.radians(arp[0]))
        return (e["icao"] != home, math.hypot(dx, dy), e["icao"])
    return sorted(out, key=key)


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def add_airports(meta, oa_dir, home="", min_runway_m=0.0):
    """Put "airports" into a map's meta (its arp and widest layer); returns
    the number of airports, or raises ValueError / OSError."""
    arp = meta.get("arp")
    halves = [l.get("half_km") for l in meta.get("layers") or [] if isinstance(l, dict)]
    halves = [h for h in halves if isinstance(h, (int, float)) and h > 0]
    if not (isinstance(arp, list) and len(arp) == 2 and all(isinstance(v, (int, float)) for v in arp)) or not halves:
        raise ValueError("not a TRACK 3D map: no arp or layers")
    path = os.path.join(oa_dir, "airports.csv")
    day = datetime.datetime.fromtimestamp(os.path.getmtime(path), datetime.timezone.utc).date().isoformat()
    lst = airports_on_map(read_csv(path), read_csv(os.path.join(oa_dir, "runways.csv")),
                         arp, max(halves), home, min_runway_m)
    meta["airports"] = {"source": f"OurAirports (public domain), data of {day}",
                        "home": (home or "").upper() or None, "list": lst}
    return len(lst)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Add the airports on a TRACK 3D map to its .json (OurAirports).")
    ap.add_argument("map", help="track3d-map-ICAO.json")
    ap.add_argument("--ourairports", required=True, metavar="DIR", help="airports.csv and runways.csv of OurAirports")
    ap.add_argument("--home", help="the map's own airport (default: ICAO of the file name)")
    ap.add_argument("--min-runway-m", type=float, default=0.0,
                    help="leave out airports whose longest runway is shorter (default 0: none)")
    args = ap.parse_args(argv)
    home = args.home
    if not home:
        base = os.path.basename(args.map)
        home = base[len("track3d-map-"):-len(".json")] if base.startswith("track3d-map-") and base.endswith(".json") else ""
    try:
        with open(args.map, encoding="utf-8") as f:
            meta = json.load(f)
        n = add_airports(meta, args.ourairports, home, args.min_runway_m)
    except (OSError, ValueError) as e:
        print(f"{e}", file=sys.stderr)
        return 1
    if not any(e["icao"] == home.upper() for e in meta["airports"]["list"]):
        print(f"{home}: not in OurAirports; its own runways are drawn from airports.json as before", file=sys.stderr)
    tmp = args.map + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, args.map)
    print(f"{os.path.basename(args.map)}: {n} airports")
    return 0


if __name__ == "__main__":
    sys.exit(main())
