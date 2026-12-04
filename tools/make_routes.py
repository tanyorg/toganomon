#!/usr/bin/env python3
"""Flight routes by callsign for the console, from Virtual Radar Server's
standing data (https://github.com/vradarserver/standing-data, CC0 1.0).

    tools/make_routes.py --src /var/lib/standing-data --out /var/www/html/routes [--update] [--codes iata]

--src is a checkout of the standing-data repository; only routes/ and
airports/ are read, so a sparse one is enough:

    git clone --depth 1 --filter=blob:none --sparse \\
        https://github.com/vradarserver/standing-data.git /var/lib/standing-data
    git -C /var/lib/standing-data sparse-checkout set routes/schema-01 airports/schema-01

--update runs "git pull" in it first (once a day from cron is plenty).
Nothing is sent anywhere: the console looks routes up in these files on
your own web server.

Written to --out (files that did not change are left alone):
  <CODE>.json     one per airline code: {"<flight number>": "RJFF-RJTT", ...},
                  the airports in the order flown, ICAO codes
  airports.json   {"RJFF": ["FUK", 33.5859, 130.451], ...}: the IATA code
                  (null without one) and the position of every airport in a route
  index.json      {"updated": <commit time>, "routes": <count>, "airlines": <count>,
                  "codes": "icao" | "iata"}: --codes, how the console shows the
                  airports until a viewer picks the other with its button

The numbers lose their leading zeros ("SKY003" is looked up as SKY 3), as
in the console. The routes are timetable data: a flight on another day or
a changed schedule can fly something else.
"""
import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

CODE_RE = re.compile(r"^[A-Z0-9]{2,4}$")         # airline codes used as file names
NUM_RE = re.compile(r"^0*(\d{1,5}[A-Z]{0,2})$")
AIRPORT_RE = re.compile(r"^[A-Z0-9]{3,4}$")


def norm_number(n):
    """Flight number without leading zeros, or None if it is not one."""
    m = NUM_RE.match((n or "").strip().upper())
    if not m:
        return None
    return m.group(1).lstrip("0") or "0"


def read_routes(src):
    """{code: {number: "AAAA-BBBB"}} from routes/schema-01/*/*.csv."""
    out = {}
    for path in sorted(glob.glob(os.path.join(src, "routes", "schema-01", "*", "*.csv"))):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                code = (r.get("Code") or "").strip().upper()
                num = norm_number(r.get("Number"))
                legs = [a.strip().upper() for a in (r.get("AirportCodes") or "").split("-")]
                if not CODE_RE.match(code) or num is None or len(legs) < 2 \
                        or not all(AIRPORT_RE.match(a) for a in legs):
                    continue
                out.setdefault(code, {})[num] = "-".join(legs)
    return out


def read_airports(src, wanted):
    """{icao: [iata or None, lat, lon]} for the airports in wanted."""
    out = {}
    for path in sorted(glob.glob(os.path.join(src, "airports", "schema-01", "*", "*.csv"))):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                code = (r.get("Code") or "").strip().upper()
                if code not in wanted:
                    continue
                try:
                    lat, lon = float(r["Latitude"]), float(r["Longitude"])
                except (KeyError, TypeError, ValueError):
                    lat = lon = None
                iata = (r.get("IATA") or "").strip().upper() or None
                out[code] = [iata, None if lat is None else round(lat, 4), None if lon is None else round(lon, 4)]
    return out


def commit_time(src):
    try:
        return int(subprocess.run(["git", "-C", src, "log", "-1", "--format=%ct"], capture_output=True,
                                  text=True, check=True, timeout=60).stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def write_if_changed(path, text):
    """Write text to path (atomically) unless it is there already; True if written."""
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return True


def build(src, out_dir, codes="icao"):
    """Write the files; returns (routes, airlines, files written, files removed)."""
    routes = read_routes(src)
    if not routes:
        raise SystemExit(f"no routes under {os.path.join(src, 'routes', 'schema-01')}; nothing changed")
    wanted = {a for by_num in routes.values() for legs in by_num.values() for a in legs.split("-")}
    airports = read_airports(src, wanted)
    os.makedirs(out_dir, exist_ok=True)
    dump = lambda d: json.dumps(d, separators=(",", ":"), sort_keys=True)
    written = 0
    for code, by_num in routes.items():
        written += write_if_changed(os.path.join(out_dir, code + ".json"), dump(by_num))
    written += write_if_changed(os.path.join(out_dir, "airports.json"), dump(airports))
    n = sum(len(v) for v in routes.values())
    written += write_if_changed(os.path.join(out_dir, "index.json"),
                                dump({"updated": commit_time(src), "routes": n, "airlines": len(routes), "codes": codes}))
    removed = 0
    keep = {c + ".json" for c in routes} | {"airports.json", "index.json"}
    for name in os.listdir(out_dir):
        if name.endswith(".json") and name not in keep and CODE_RE.match(name[:-5]):
            os.unlink(os.path.join(out_dir, name))       # an airline gone from the data
            removed += 1
    return n, len(routes), written, removed


def main(argv=None):
    ap = argparse.ArgumentParser(description="Flight routes by callsign from VRS standing data.")
    ap.add_argument("--src", required=True, help="checkout of github.com/vradarserver/standing-data")
    ap.add_argument("--out", required=True, help="directory the console reads the routes from")
    ap.add_argument("--update", action="store_true", help="git pull in --src first")
    ap.add_argument("--codes", choices=("icao", "iata"), default="icao",
                    help="airport codes the console shows by default (default icao)")
    a = ap.parse_args(argv)
    if a.update:
        r = subprocess.run(["git", "-C", a.src, "pull", "-q", "--ff-only"], capture_output=True, text=True)
        if r.returncode:
            # keep going with what is there: last week's routes beat none
            print(f"git pull in {a.src} failed: {r.stderr.strip()}", file=sys.stderr)
    n, airlines, written, removed = build(a.src, a.out, a.codes)
    print(f"{n} routes of {airlines} airlines; {written} file(s) written, {removed} removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
