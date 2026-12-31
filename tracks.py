"""toganomon's saved tracks (TRACK 3D) and the coverage layer ([tracks]).

Each movement's track is appended to its UTC day file once readsb's
trace_full covers its window (or the aircraft was lost, or TRK_GIVE_UP_S
passed), in the frame of the runway used: km along and across, height,
never latitude and longitude. With [tracks] coverage the gaps of the
saved ADS-B tracks are summed per cell (update_coverage). Of the settings
it reads only the airport's (airport.py); the directories and the QNH come
in as arguments."""

import calendar
import json
import math
import os
import re
import time

import airport
from airport import KM_PER_DEG, is_mlat, load_trace, qnh_offset_ft, runway_frame, runway_of, trace_path
from common import WINDOW_S, _isnum, move_src, write_atomic

# Saved movement tracks (TRACK 3D). Window around the movement time: the
# same as the console's TRACE in MOVEMENTS.
TRK_ARR_BEFORE_S, TRK_ARR_AFTER_S = 15 * 60, 3 * 60
TRK_DEP_BEFORE_S, TRK_DEP_AFTER_S = 3 * 60, 15 * 60
# an arrival after a missed approach of the same aircraft (go-arounds with
# "missed") at most TRK_MISSED_REACH_S before it: its track starts
# TRK_MISSED_BEFORE_S before the missed approach (it is the only record
# that holds it; a missed approach passes no gate)
TRK_MISSED_REACH_S, TRK_MISSED_BEFORE_S = 45 * 60, 5 * 60
# readsb rewrites trace_full only every few minutes: wait for it to reach
# the end of the window, but save what there is this long after the end.
TRK_GIVE_UP_S = 60 * 60
# An aircraft no longer received (often: an arrival on the ground, out of
# the receiver's sight) gets no more points, and readsb may not rewrite its
# trace_full for half an hour. Once its last position is TRK_LOST_S old,
# trace_full with trace_recent's newer points (lost_trace) is complete when
# it reaches that position: save it without waiting.
TRK_LOST_S = 5 * 60
TRK_END_SLACK_S = 10
TRK_JOIN_S = 60          # trace_recent must start before trace_full ends + this
TRK_VERSION = 1
TRK_FILE_RE = re.compile(r"^tracks-(\d{4})-(\d{2})-(\d{2})\.jsonl$")


def track_key(m):
    return f"{m[3]}|{m[1]}|{int(m[0])}"


def track_window(m, missed_t=None):
    """(from, to) of movement m's saved track. missed_t: the time of a
    missed approach of the aircraft before the arrival (missed_before)."""
    if m[1] == "dep":
        return m[0] - TRK_DEP_BEFORE_S, m[0] + TRK_DEP_AFTER_S
    t_from = m[0] - TRK_ARR_BEFORE_S
    if _isnum(missed_t) and m[0] - TRK_MISSED_REACH_S <= missed_t < m[0]:
        t_from = min(t_from, missed_t - TRK_MISSED_BEFORE_S)
    return t_from, m[0] + TRK_ARR_AFTER_S


def missed_before(go_arounds, hx, t):
    """The time of the first missed approach of aircraft hx in the
    TRK_MISSED_REACH_S before arrival time t, or None."""
    ts = [g["t"] for g in go_arounds or []
          if isinstance(g, dict) and g.get("missed") and g.get("hex") == hx and _isnum(g.get("t"))
          and t - TRK_MISSED_REACH_S <= g["t"] < t]
    return min(ts) if ts else None


def trace_end(doc):
    """Time of the last point of a trace doc, or None."""
    base = doc.get("timestamp") if isinstance(doc, dict) else None
    tr = doc.get("trace") if isinstance(doc, dict) else None
    if not _isnum(base) or not isinstance(tr, list):
        return None
    for p in reversed(tr):
        if isinstance(p, list) and p and _isnum(p[0]):
            return base + p[0]
    return None


def lost_trace(full, recent):
    """trace_full doc with the points of a trace_recent doc after its end,
    or None when they do not join (a gap of more than TRK_JOIN_S) or either
    is unusable."""
    def parts(doc):
        base = doc.get("timestamp") if isinstance(doc, dict) else None
        tr = doc.get("trace") if isinstance(doc, dict) else None
        if not _isnum(base) or not isinstance(tr, list):
            return None, []
        return base, [p for p in tr if isinstance(p, list) and p and _isnum(p[0])]
    fb, fp = parts(full)
    rb, rp = parts(recent)
    if fb is None or rb is None or not rp:
        return None
    f_end = fb + fp[-1][0] if fp else None
    if f_end is not None and rb + rp[0][0] > f_end + TRK_JOIN_S:
        return None
    tail = [[rb + p[0] - fb] + p[1:] for p in rp if f_end is None or rb + p[0] > f_end + 0.5]
    return {"timestamp": fb, "trace": fp + tail}


def cut_track(doc, m, alt_offset, missed_t=None):
    """(t0, points) of movement m from a trace_full doc, in the frame of its
    runway with along positive in the direction of travel:
    [s from t0, along km, cross km (+ right), height ft above the airport
    (0 on the ground), gs kt, vertical rate fpm, 1 if MLAT else 0, selected
    altitude ft (nav_altitude_mcp as sent, carried over; None until then)]."""
    t_from, t_to = track_window(m, missed_t)
    rw = runway_of(m[2])
    sign = 1.0 if rw["ends"][0] == m[2] else -1.0
    base = doc.get("timestamp") if isinstance(doc, dict) else None
    tr = doc.get("trace") if isinstance(doc, dict) else None
    if not _isnum(base) or not isinstance(tr, list):
        return None, []
    pts, mcp, t0 = [], None, None
    for p in tr:
        if not isinstance(p, list) or len(p) < 4:
            continue
        dt, lat, lon, alt = p[0], p[1], p[2], p[3]
        if len(p) > 8 and isinstance(p[8], dict) and _isnum(p[8].get("nav_altitude_mcp")):
            mcp = p[8]["nav_altitude_mcp"]
        if not (_isnum(dt) and _isnum(lat) and _isnum(lon)):
            continue
        t = base + dt
        if t < t_from or t > t_to:
            continue
        if alt == "ground":
            h = 0
        elif _isnum(alt):
            h = round(alt + alt_offset)
        else:
            continue
        along, cross = runway_frame(lat, lon, rw)
        gs = p[4] if len(p) > 4 and _isnum(p[4]) else None
        vs = p[7] if len(p) > 7 and _isnum(p[7]) else None
        if t0 is None:
            t0 = int(t)
        pts.append([round(t - t0, 1), round(along * sign, 3), round(cross * sign, 3), h,
                    None if gs is None else round(gs), None if vs is None else round(vs),
                    1 if is_mlat(p) else 0, mcp])
    return t0, pts


def track_record(m, t0, pts, airframes, qnh, ga_arr_t=None):
    """One line of a tracks day file (version 1). ga_arr_t: the departure is
    the climb of a go-around (finals_track_marks) whose arrival was at that time."""
    rw = runway_of(m[2])
    reg, typ = (list(airframes.get(m[3]) or []) + [None, None])[:2]
    return {
        "v": TRK_VERSION, "t": m[0], "kind": m[1], "rwy": m[2], "hex": m[3],
        "flight": m[4] if len(m) > 4 else None, "reg": reg, "type": typ,
        "cat": m[6] if len(m) > 6 else None, "src": move_src(m),
        "landed": bool(m[7]) if len(m) > 7 else None,
        "elev_ft": airport.ELEVATION_FT, "qnh": qnh,
        "frame": {"rwy": m[2], "center": [round(rw["lat"], 6), round(rw["lon"], 6)],
                  "true_track": (rw["true_track"] + (0.0 if rw["ends"][0] == m[2] else 180.0)) % 360.0,
                  "length_m": rw.get("length_m")},
        "t0": t0, "p": pts,
        "ga": None if ga_arr_t is None else {"arr_t": ga_arr_t},
    }


def track_day_file(out_dir, t):
    d = time.gmtime(t)
    return os.path.join(out_dir, f"tracks-{d.tm_year:04d}-{d.tm_mon:02d}-{d.tm_mday:02d}.jsonl")


def append_line(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def prune_track_files(out_dir, now, keep_days):
    """Delete day files whose UTC day is more than keep_days before today."""
    removed = []
    try:
        names = os.listdir(out_dir)
    except OSError:
        return removed
    today = calendar.timegm(time.gmtime(now)[:3] + (0, 0, 0))
    for name in names:
        mt = TRK_FILE_RE.match(name)
        if not mt:
            continue
        try:
            day = calendar.timegm((int(mt[1]), int(mt[2]), int(mt[3]), 0, 0, 0))
        except (ValueError, OverflowError):
            continue
        if day < today - keep_days * 86400:
            try:
                os.unlink(os.path.join(out_dir, name))
                removed.append(name)
            except OSError:
                pass
    return removed


TRK_DAYS_FILE = "days.json"


def write_track_days(out_dir, keep_days):
    """tracks/days.json: {"keep_days", "days": the UTC days with a day
    file, oldest first}, for the console's day picker. Written only when
    it changes (a Pi's SD card). Returns True if it was written."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return False
    days = []
    for m in map(TRK_FILE_RE.match, names):
        # a real date only: the picker could not show "2026-13-01"
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= calendar.monthrange(int(m[1]), int(m[2]))[1]:
            days.append(f"{m[1]}-{m[2]}-{m[3]}")
    days.sort()
    text = json.dumps({"keep_days": keep_days, "days": days}, separators=(",", ":")) + "\n"
    path = os.path.join(out_dir, TRK_DAYS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    write_atomic(path, text)
    return True


# Where the receiver loses aircraft, from the saved tracks. Each track is cut
# into pieces of at most COV_STEP_S, each counted in a cell: COV_CELL_KM
# square, north-up from the airport's reference point, COV_CELL_FT high
# above the airport. Only the ADS-B positions are used (MLAT results belong
# to the MLAT networks: personal use, no redistribution). A piece is
#   ADS-B  between two positions less than COV_GAP_S apart,
#   gap    between two positions COV_GAP_S or more apart (on the straight
#          line between them; up to COV_GAP_MAX_S).
# A track without any ADS-B position (an aircraft that sends none) is left out.
# Each cell also counts the tracks that went through it: a fast aircraft
# spends only seconds in a cell, so a time limit would hide the cells far out.
# One summary per UTC day (coverage-YYYY-MM-DD.json, made again when its
# tracks file changes) and their sum over the days kept (coverage.json, at
# most every COV_EVERY_S, with coverage.kml and coverage-low.kml for a map),
# all in the tracks directory. No receiver position
# is read or written, but the picture shows where the receiver is.
COV_VERSION = 3
COV_CELL_KM = 2.0
COV_CELL_FT = 1000
COV_GAP_S = 60
COV_GAP_MAX_S = 600
COV_STEP_S = 5
COV_MIN_TRACKS = 3       # cells fewer tracks went through are left out
COV_EVERY_S = 3600
COV_DAYS_PER_RUN = 3     # day summaries made per run: the first runs catch up a few days at a time
COV_FILE = "coverage.json"
# The same as 2D polygons for a map (tar1090: add_kml_overlay in config.js):
# every height, and below COV_LOW_FT. A column of cells is summed; drawn from
# COV_KML_MIN lost, more opaque at each of COV_KML_LEVELS.
COV_KML = (("coverage.kml", None), ("coverage-low.kml", 5000))
COV_KML_MIN = 0.15
COV_KML_LEVELS = (0.15, 0.3, 0.5, 0.75)
COV_DAY_RE = re.compile(r"^coverage-(\d{4})-(\d{2})-(\d{2})\.json$")


def cov_params():
    """What a summary was made with; another value makes it again."""
    return {"v": COV_VERSION, "cell_km": COV_CELL_KM, "cell_ft": COV_CELL_FT, "gap_s": COV_GAP_S,
            "gap_max_s": COV_GAP_MAX_S, "step_s": COV_STEP_S,
            "arp": [airport.ARP_LAT, airport.ARP_LON]}


def frame_to_en(a, c, frame):
    """(along, cross) km in a track's runway frame -> (east, north) km from
    the airport's reference point (flat earth, as the console's reframe)."""
    t = math.radians(frame["true_track"])
    x = a * math.sin(t) + c * math.cos(t)
    y = a * math.cos(t) - c * math.sin(t)
    lat, lon = frame["center"]
    x += (lon - airport.ARP_LON) * KM_PER_DEG * math.cos(math.radians((lat + airport.ARP_LAT) / 2))
    y += (lat - airport.ARP_LAT) * KM_PER_DEG
    return x, y


def coverage_of_track(rec, cells):
    """Add one saved track (a tracks day file record) to cells:
    {(i east, j north, k height): [ADS-B s, gap s, tracks]}; its ADS-B
    positions only."""
    fr = rec.get("frame") if isinstance(rec, dict) else None
    pts = rec.get("p") if isinstance(rec, dict) else None
    if not isinstance(fr, dict) or not isinstance(pts, list) or not _isnum(fr.get("true_track")):
        return
    ctr = fr.get("center")
    if not isinstance(ctr, list) or len(ctr) != 2 or not all(_isnum(v) for v in ctr):
        return
    ps = []
    for p in pts:
        if not isinstance(p, list) or len(p) < 7 or not all(_isnum(v) for v in p[:4]):
            continue
        if p[6] == 1:
            continue
        e, n = frame_to_en(p[1], p[2], fr)
        ps.append((p[0], e, n, max(0.0, p[3])))
    # an aircraft without ADS-B (MLAT only all the way) says nothing about
    # the receiver: no positions, nothing added
    ps.sort(key=lambda x: x[0])
    seen = set()
    for p, q in zip(ps, ps[1:]):
        dt = q[0] - p[0]
        if dt <= 0 or dt > COV_GAP_MAX_S:
            continue
        kind = 1 if dt >= COV_GAP_S else 0
        steps = max(1, math.ceil(dt / COV_STEP_S))
        w = dt / steps
        for s in range(steps):
            f = (s + 0.5) / steps
            key = (math.floor((p[1] + (q[1] - p[1]) * f) / COV_CELL_KM),
                   math.floor((p[2] + (q[2] - p[2]) * f) / COV_CELL_KM),
                   math.floor((p[3] + (q[3] - p[3]) * f) / COV_CELL_FT))
            c = cells.setdefault(key, [0.0, 0.0, 0])
            c[kind] += w
            if key not in seen:
                seen.add(key)
                c[2] += 1


def coverage_of_day(path):
    """cells of one tracks day file (bad lines skipped)."""
    cells = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            coverage_of_track(rec, cells)
    return cells


def _cov_rows(cells, min_tracks=0):
    return [[i, j, k, round(a, 1), round(g, 1), int(n)]
            for (i, j, k), (a, g, n) in sorted(cells.items()) if n >= min_tracks]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def update_coverage(out_dir, now, force=False):
    """Make the day summaries that are missing or out of date (at most
    COV_DAYS_PER_RUN per run, newest day first) and, at most every
    COV_EVERY_S (at once while days are missing), coverage.json: the sum over
    every tracks day file there, cells with at least COV_MIN_TRACKS only:
    {"v", "t", "params", "days": [first, last], "n_days", "complete",
     "cells": [[i, j, k, adsb_s, gap_s, tracks], ...]}
    (cell i east, j north from the reference point; k height band above
    the airport). Returns True if coverage.json was written. No out_dir yet
    (a new installation before its first track is saved): nothing to sum."""
    if not os.path.isdir(out_dir):
        return False
    params = cov_params()
    out = os.path.join(out_dir, COV_FILE)
    old = _read_json(out)
    if (not force and isinstance(old, dict) and old.get("params") == params and old.get("complete")
            and _isnum(old.get("t")) and 0 <= now - old["t"] < COV_EVERY_S):
        return False
    names = set(os.listdir(out_dir))
    days = sorted((f"{m[1]}-{m[2]}-{m[3]}" for m in map(TRK_FILE_RE.match, names) if m), reverse=True)
    for name in names:
        m = COV_DAY_RE.match(name)
        if m and f"tracks-{m[1]}-{m[2]}-{m[3]}.jsonl" not in names:
            try:
                os.unlink(os.path.join(out_dir, name))
            except OSError:
                pass
    total, used, made = {}, [], 0
    for day in days:
        src = os.path.join(out_dir, f"tracks-{day}.jsonl")
        dst = os.path.join(out_dir, f"coverage-{day}.json")
        try:
            st = os.stat(src)
        except OSError:
            continue
        sig = [st.st_size, int(st.st_mtime)]
        doc = _read_json(dst)
        if isinstance(doc, dict) and doc.get("params") == params and doc.get("src") == sig \
                and isinstance(doc.get("cells"), list):
            rows = doc["cells"]
        elif made < COV_DAYS_PER_RUN:
            made += 1
            try:
                rows = _cov_rows(coverage_of_day(src))
            except OSError:
                continue
            write_atomic(dst, json.dumps({"day": day, "params": params, "src": sig, "cells": rows},
                                         separators=(",", ":")))
        else:
            continue
        used.append(day)
        for r in rows:
            if isinstance(r, list) and len(r) == 6 and all(_isnum(v) for v in r):
                acc = total.setdefault((int(r[0]), int(r[1]), int(r[2])), [0.0, 0.0, 0])
                for x in range(3):
                    acc[x] += r[3 + x]
    doc = {"v": COV_VERSION, "t": now, "params": params,
           "days": [min(used), max(used)] if used else None, "n_days": len(used),
           "complete": len(used) == len(days), "cells": _cov_rows(total, COV_MIN_TRACKS)}
    write_atomic(out, json.dumps(doc, separators=(",", ":")))
    for name, max_ft in COV_KML:
        write_atomic(os.path.join(out_dir, name), coverage_kml(doc["cells"], max_ft))
    return True


def coverage_kml(cells, max_ft=None):
    """KML text: one square per column of cells (rows of coverage.json,
    bands below max_ft) whose lost share (gap over all time) is
    COV_KML_MIN or more."""
    cols = {}
    for i, j, k, a, g, _n in cells:
        if max_ft is not None and k * COV_CELL_FT >= max_ft:
            continue
        c = cols.setdefault((i, j), [0.0, 0.0])
        c[0] += a
        c[1] += g
    kx = KM_PER_DEG * math.cos(math.radians(airport.ARP_LAT))

    def ll(e, n):
        return f"{airport.ARP_LON + e / kx:.5f},{airport.ARP_LAT + n / KM_PER_DEG:.5f}"

    alpha = ("30", "50", "78", "a0")
    styles = "".join(
        f'<Style id="g{lv}"><LineStyle><width>0</width></LineStyle>'
        f'<PolyStyle><color>{alpha[lv]}727bff</color><outline>0</outline></PolyStyle></Style>'
        for lv in range(len(COV_KML_LEVELS)))
    marks = []
    for (i, j), (a, g) in sorted(cols.items()):
        tot = a + g
        if tot <= 0 or g / tot < COV_KML_MIN:
            continue
        lost = g / tot
        lv = sum(1 for x in COV_KML_LEVELS[1:] if lost >= x)
        e0, n0, e1, n1 = i * COV_CELL_KM, j * COV_CELL_KM, (i + 1) * COV_CELL_KM, (j + 1) * COV_CELL_KM
        ring = " ".join(ll(e, n) for e, n in ((e0, n0), (e1, n0), (e1, n1), (e0, n1), (e0, n0)))
        marks.append(f'<Placemark><description>lost {lost:.0%}</description>'
                     f'<styleUrl>#g{lv}</styleUrl>'
                     f'<Polygon><outerBoundaryIs><LinearRing><coordinates>{ring}</coordinates>'
                     f'</LinearRing></outerBoundaryIs></Polygon></Placemark>')
    name = "lost" + ("" if max_ft is None else f" below {max_ft} ft")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            f'<name>toganomon coverage: {name}</name>{styles}{"".join(marks)}</Document></kml>\n')


def remove_coverage(out_dir):
    """Coverage off: delete what update_coverage wrote, so the console
    shows no coverage."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return
    for name in names:
        if name == COV_FILE or COV_DAY_RE.match(name) or name in dict(COV_KML):
            try:
                os.unlink(os.path.join(out_dir, name))
            except OSError:
                pass


def finals_track_marks(state):
    """The go-arounds save_tracks marks the tracks with, in the 0.12 form
    ({hex, t, arr_t, missed}): from the state's finals (1.0) a go-around
    through the gate at the time of its climb's gate pass (the departure
    inside its final), one given up before it (missed) at its own time."""
    rows = state.get("finals")
    if not isinstance(rows, list):
        return []
    import finals
    deps = [m for m in state.get("movements", []) if isinstance(m, list) and len(m) >= 4 and m[1] == "dep"
            and _isnum(m[0])]
    out = []
    for r in rows:
        if not (isinstance(r, dict) and r.get("outcome") in finals.GA_KINDS and _isnum(r.get("t"))):
            continue
        if not _isnum(r.get("gate_t")):
            out.append({"hex": r["hex"], "t": r["t"], "arr_t": None, "missed": True})
            continue
        a, b = r.get("start", r["t"]), r.get("release", r["t"])
        climb = next((m for m in deps if m[3] == r["hex"] and _isnum(a) and _isnum(b) and a <= m[0] <= b), None)
        if climb is not None:
            out.append({"hex": r["hex"], "t": climb[0], "arr_t": r["gate_t"], "missed": None})
    return out


def save_tracks(state, now, out_dir, qnh=None, loader=None, recent_loader=None):
    """Append the track of each movement whose window has ended to its day
    file once it is complete: trace_full covers the window, or the aircraft
    has not been received for TRK_LOST_S and trace_full with trace_recent
    (lost_trace) reaches its last position, or TRK_GIVE_UP_S has passed
    (what there is). Returns (saved,
    dropped) keys (dropped: no point in the window). state["tracks_done"]
    (key -> movement time) remembers what is done for WINDOW_S. The climb of
    a go-around (finals_track_marks) is marked with its arrival's time."""
    loader = loader or (lambda hx: load_trace(trace_path(hx, "full")))
    recent_loader = recent_loader or (lambda hx: load_trace(trace_path(hx, "recent")))
    done = state.get("tracks_done")
    if not isinstance(done, dict):
        done = state["tracks_done"] = {}
    alt_offset = qnh_offset_ft(qnh) - airport.ELEVATION_FT
    airframes = state.get("airframes") if isinstance(state.get("airframes"), dict) else {}
    heard = state.get("aircraft") if isinstance(state.get("aircraft"), dict) else {}
    gas = finals_track_marks(state)
    ga_climbs = {}
    for g in gas:
        if isinstance(g, dict) and _isnum(g.get("t")) and _isnum(g.get("arr_t")) and not g.get("missed"):
            ga_climbs[(g.get("hex"), int(g["t"]))] = g["arr_t"]
    saved, dropped, docs = [], [], {}
    for m in state.get("movements", []):
        if not (isinstance(m, list) and len(m) >= 4 and _isnum(m[0]) and m[1] in ("arr", "dep")
                and isinstance(m[3], str) and m[3] and any(m[2] in rw["ends"] for rw in airport.RUNWAYS)):
            continue
        key = track_key(m)
        if key in done:
            continue
        t_to = track_window(m)[1]
        if now < t_to:
            continue
        if m[3] not in docs:
            docs[m[3]] = loader(m[3])
        doc = docs[m[3]]
        end = trace_end(doc)
        if (end is None or end < t_to) and now < t_to + TRK_GIVE_UP_S:
            last = heard[m[3]].get("p") if isinstance(heard.get(m[3]), dict) else None
            if not (_isnum(last) and now - last >= TRK_LOST_S):
                continue
            joined = lost_trace(doc, recent_loader(m[3]))
            j_end = trace_end(joined) if joined else None
            if j_end is None or j_end < last - TRK_END_SLACK_S:
                continue
            doc = joined
        missed_t = missed_before(gas, m[3], m[0]) if m[1] == "arr" else None
        t0, pts = cut_track(doc, m, alt_offset, missed_t) if doc else (None, [])
        if pts:
            ga = ga_climbs.get((m[3], int(m[0]))) if m[1] == "dep" else None
            append_line(track_day_file(out_dir, m[0]), track_record(m, t0, pts, airframes, qnh, ga))
            saved.append(key)
        else:
            dropped.append(key)
        done[key] = m[0]
    for k in [k for k, t in done.items() if not _isnum(t) or t < now - 2 * WINDOW_S]:
        del done[k]
    return saved, dropped

