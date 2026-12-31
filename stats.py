"""toganomon's daily statistics for the console's STATS page ([stats]).

One file per UTC day: the movements counted in STATS_BIN_S bins by runway,
by airline (and by type with aircraft_db), the go-arounds of the day, and
on a live run the aircraft caught and heard. The movements log can rebuild
past days (stats_from_log). toganomon.py calls configure() with its
settings before any of it is used."""

import calendar
import json
import os
import re
import time

from common import _isnum, aircraft_info, move_src, write_atomic

ICAO = None
# A movement rebuilt from the traces may not have the time the live run
# gave it: the same aircraft and kind this close is the same movement
# (toganomon's CANDIDATE_KEEP_S).
LOG_MATCH_S = None
CATCH_REASONS = ()      # the catch's reasons, in the order they are listed


def configure(icao, log_match_s, catch_reasons):
    """The settings from toganomon.py: the airport, the match window and
    the catch's reasons."""
    global ICAO, LOG_MATCH_S, CATCH_REASONS
    ICAO, LOG_MATCH_S, CATCH_REASONS = icao, log_match_s, tuple(catch_reasons)


STATS_VERSION = 1


STATS_BIN_S = 300


STATS_FILE_RE = re.compile(r"^stats-(\d{4})-(\d{2})-(\d{2})\.json$")


STATS_DAYS_FILE = "days.json"


# an airline's ICAO callsign: three letters, then the flight number
AIRLINE_CALLSIGN_RE = re.compile(r"^([A-Z]{3})[0-9][0-9A-Z]{0,4}$")


def airline_of(flight):
    """The airline of a callsign: its first three letters ("ANA" of
    "ANA247"); "?" for no callsign, "*" for one that is not an airline's
    (a registration as "JA123A")."""
    f = (flight or "").strip().upper()
    if not f or f == "-":
        return "?"
    m = AIRLINE_CALLSIGN_RE.match(f)
    return m[1] if m else "*"


def stats_day(t):
    """"YYYY-MM-DD", the UTC day of an epoch."""
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def stats_new(day, types=False, catch=False):
    """An empty day file for "YYYY-MM-DD"; with types (aircraft_db is set)
    it counts the aircraft types too. A file started without them never
    gets them: a day counted by type from its middle would mislead. With
    catch (a live run) it also has "catch", the aircraft caught that
    day, and "seen", the aircraft heard (update_stats_catch); the same
    holds for those."""
    y, m, d = (int(x) for x in day.split("-"))
    doc = {"v": STATS_VERSION, "icao": ICAO, "day": day, "t0": calendar.timegm((y, m, d, 0, 0, 0)),
           "bin_s": STATS_BIN_S, "last_run": None, "written": [None] * 24,
           "counts": {"adsb": {}, "mlat": {}}, "airlines": {}, "go_arounds": []}
    if types:
        doc["types"] = {}
    if catch:
        doc["catch"] = []
        doc["seen"] = {"n": 0, "airlines": {}, "types": {}}
    return doc


def stats_stamp(doc, t, stamp):
    """Note in written that the UTC hour of t got something at stamp (a run's
    time): a page tells when a part of the day was last written from it."""
    if stamp is None:
        return
    h = int((t - doc["t0"]) // 3600)
    w = doc.get("written")
    if not isinstance(w, list) or len(w) != 24:
        w = doc["written"] = [None] * 24
    if 0 <= h < 24:
        w[h] = stamp


def _stats_row(table, key, i, kind, src):
    """Count one movement in table[key]: the row of bin i [bin, arr, dep,
    arr MLAT, dep MLAT] (bins with none have no row)."""
    rows = table.setdefault(key, [])
    row = next((r for r in reversed(rows) if r[0] == i), None)
    if row is None:
        row = [i, 0, 0, 0, 0]
        rows.append(row)
        rows.sort(key=lambda r: r[0])
    row[(1 if kind == "arr" else 2) + (2 if src == "mlat" else 0)] += 1


def stats_add_movement(doc, t, kind, rwy, flight, src, stamp=None, typ=None):
    """Count one movement in its day file: its bin, under its source,
    kind and runway; under its airline, the row of its bin [bin, arr, dep,
    arr MLAT, dep MLAT] (bins with none have no row), so a page can sum
    the airlines of any part of the day (a day in another time zone); and
    the same under its aircraft type (typ, "?" when unknown) in a file that
    counts types."""
    if kind not in ("arr", "dep") or not rwy:
        return
    i = int((t - doc["t0"]) // doc["bin_s"])
    n = 86400 // doc["bin_s"]
    if not 0 <= i < n:
        return
    src = "mlat" if src == "mlat" else "adsb"
    bins = doc["counts"].setdefault(src, {}).setdefault(kind, {}).setdefault(str(rwy), [0] * n)
    bins[i] += 1
    _stats_row(doc["airlines"], airline_of(flight), i, kind, src)
    if isinstance(doc.get("types"), dict):
        _stats_row(doc["types"], typ or "?", i, kind, src)
    stats_stamp(doc, t, stamp)


def aircraft_types(db_dir):
    """hex -> ICAO type designator (or None) from the tar1090-db directory,
    each file read once; None when there is no aircraft_db (no types)."""
    if not db_dir:
        return None
    cache = {}

    def type_of(hx):
        info = aircraft_info(hx, db_dir, cache) if hx else None
        typ = info and info.get("type")
        return typ.strip().upper() if isinstance(typ, str) and typ.strip() else None
    return type_of


def stats_add_go_around(doc, ga, stamp=None):
    """Add a go-around ({t, hex, flight, rwy}) unless the day has it (the
    same aircraft within a minute). True if added."""
    t, hx = ga.get("t"), ga.get("hex")
    if not _isnum(t) or not hx:
        return False
    if any(g["hex"] == hx and abs(g["t"] - t) < 60 for g in doc["go_arounds"]):
        return False
    doc["go_arounds"].append({"t": round(t, 1), "hex": hx, "flight": ga.get("flight") or None,
                              "rwy": ga.get("rwy")})
    doc["go_arounds"].sort(key=lambda g: g["t"])
    stats_stamp(doc, t, stamp)
    return True


def stats_read(path):
    """A day file, or None if there is none or it is not one."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("v") != STATS_VERSION or not isinstance(doc.get("counts"), dict):
        return None
    return doc


def stats_path(out_dir, day):
    return os.path.join(out_dir, f"stats-{day}.json")


def stats_moves(new, new_passes, events):
    """The movements to count this run (1.0): the landings the finals
    decided (new: their new records), at their gate time as a gate pass
    would count them, and of the new gate passes the departures no final
    owns and the MLAT ones (as in events). A go-around is counted once, as
    a go-around (update_stats' gas), not as an arrival and a departure."""
    out = [[r.get("gate_t") if _isnum(r.get("gate_t")) else r["t"], "arr", r["rwy"], r["hex"], r.get("flight"),
            r.get("gs"), r.get("category"), None, "adsb"]
           for r in new if r.get("outcome") == "landed"]
    shown = {(e["hex"], e["kind"], round(e["t"], 1)) for e in events if e["kind"] in ("arr", "dep")
             and (e["kind"] == "dep" or e.get("src") == "mlat")}
    out += [m for m in new_passes if (m[3], m[1], round(m[0], 1)) in shown]
    return sorted(out, key=lambda m: m[0])


def update_stats(out_dir, moves, gas, now, rebuilt=False, type_of=None, logged=None):
    """Add the new movements (movements-list entries) and go-arounds to
    their day files and stamp the files written with last_run = now.
    rebuilt: a rebuilt state, whose movements are all "new". With logged
    (logged_index of the movements log before this run) one already in
    the log is not added again, so one detected late, after the last run
    before the state was lost, still counts. Without it only those after
    the day file's last_run are added (a file without one gets them all).
    type_of (aircraft_types): a new day file counts the types.
    Returns the days written."""
    by_day = {}
    for m in moves:
        by_day.setdefault(stats_day(m[0]), [[], []])[0].append(m)
    for g in gas:
        if _isnum(g.get("t")):
            by_day.setdefault(stats_day(g["t"]), [[], []])[1].append(g)
    written = []
    for day, (ms, gs) in sorted(by_day.items()):
        path = stats_path(out_dir, day)
        doc = stats_read(path) or stats_new(day, types=type_of is not None, catch=True)
        after = doc.get("last_run") if rebuilt and logged is None else None
        changed = False
        for m in sorted(ms, key=lambda m: m[0]):
            if _isnum(after) and m[0] <= after:
                continue
            if rebuilt and logged is not None and logged_has(logged, m[0], m[1], m[3]):
                continue
            typ = type_of(m[3]) if type_of and len(m) > 3 else None
            stats_add_movement(doc, m[0], m[1], m[2], m[4] if len(m) > 4 else None, move_src(m), now, typ)
            changed = True
        for g in gs:
            changed = stats_add_go_around(doc, g, now) or changed
        if changed:
            doc["last_run"] = now
            write_atomic(path, json.dumps(doc, separators=(",", ":")))
            written.append(day)
    return written


def stats_days(out_dir):
    """The real days ("YYYY-MM-DD") with a day file in out_dir, oldest first."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return []
    days = []
    for m in map(STATS_FILE_RE.match, names):
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= calendar.monthrange(int(m[1]), int(m[2]))[1]:
            days.append(f"{m[1]}-{m[2]}-{m[3]}")
    return sorted(days)


def prune_stats(out_dir, now, keep_days):
    """Delete the day files more than keep_days before today (UTC); 0
    keeps them all. Returns the names removed."""
    if keep_days <= 0:
        return []
    cut = stats_day(calendar.timegm(time.gmtime(now)[:3] + (0, 0, 0)) - keep_days * 86400)
    removed = []
    for day in stats_days(out_dir):
        if day < cut:
            try:
                os.unlink(stats_path(out_dir, day))
                removed.append(f"stats-{day}.json")
            except OSError:
                pass
    return removed


def write_stats_days(out_dir, keep_days):
    """stats/days.json: {"keep_days", "bin_s", "days"}; written only when it
    changes. True if written."""
    text = json.dumps({"keep_days": keep_days, "bin_s": STATS_BIN_S, "days": stats_days(out_dir)},
                      separators=(",", ":")) + "\n"
    path = os.path.join(out_dir, STATS_DAYS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    write_atomic(path, text)
    return True


def parse_movement_line(line):
    """One movements log line (movement_lines) -> (t, kind, rwy, hex,
    flight, src), or None for a line that is not one."""
    f = line.rstrip("\n").split("\t")
    if len(f) < 7:
        return None
    try:
        t = calendar.timegm(time.strptime(f[0], "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return None
    if f[1] not in ("arr", "dep"):
        return None
    return (t, f[1], f[2], f[3], None if f[4] == "-" else f[4], "mlat" if len(f) > 7 and f[7] == "mlat" else "adsb")


def logged_index(lines, since=None):
    """{(hex, kind): [times]} of the movements log lines (from since on)."""
    idx = {}
    for line in lines:
        mv = parse_movement_line(line)
        if mv is not None and (since is None or mv[0] >= since):
            idx.setdefault((mv[3], mv[1]), []).append(mv[0])
    return idx


def logged_has(idx, t, kind, hx):
    """True if idx (logged_index) has this movement (LOG_MATCH_S)."""
    return any(abs(u - t) <= LOG_MATCH_S for u in idx.get((hx, kind), ()))


def read_logged(path, since):
    """logged_index of the movements log at path, or None if it cannot be
    read (a missing log too: the day files may still have its movements)."""
    try:
        with open(path, encoding="utf-8") as f:
            return logged_index(f, since)
    except OSError:
        return None


def stats_add_catch(doc, touched, new_seen):
    """Add to a day file what was caught (one entry per aircraft, its
    times within the day) and the aircraft seen; only in a file that has
    "catch" and "seen" (stats_new). True if anything changed."""
    changed = False
    seen = doc.get("seen")
    if isinstance(seen, dict) and new_seen:
        for airline, typ in new_seen:
            seen["n"] = seen.get("n", 0) + 1
            seen.setdefault("airlines", {})
            seen["airlines"][airline] = seen["airlines"].get(airline, 0) + 1
            seen.setdefault("types", {})
            seen["types"][typ or "?"] = seen["types"].get(typ or "?", 0) + 1
        changed = True
    got = doc.get("catch")
    if isinstance(got, list):
        for c in touched:
            e = next((x for x in got if x.get("hex") == c["hex"]), None)
            if e is None:
                e = {"hex": c["hex"], "t0": max(c["t0"], doc["t0"])}
                got.append(e)
            e["t1"] = c["t1"]
            for k in ("flight", "reg", "type", "fix", "alt_max"):
                if c.get(k) is not None:
                    e[k] = c[k]
            had = set(e.get("reasons") or [])
            e["reasons"] = [r for r in CATCH_REASONS if r in had or r in c["reasons"]]
            changed = True
        got.sort(key=lambda x: x["t0"])
    return changed


def update_stats_catch(out_dir, now, touched, new_seen, types=False):
    """stats_add_catch to today's day file (made if there is none, counting
    the types with types). last_run is left alone: it tells how far the
    movements are counted. True if the file was written."""
    if not touched and not new_seen:
        return False
    day = stats_day(now)
    path = stats_path(out_dir, day)
    doc = stats_read(path) or stats_new(day, types=types, catch=True)
    if not stats_add_catch(doc, touched, new_seen):
        return False
    write_atomic(path, json.dumps(doc, separators=(",", ":")))
    return True


def stats_from_log(lines, history, stamp=None, type_of=None):
    """Day files built from the movements log lines and the go-around
    history (on the days the log has): {day: doc}, last_run unset; the
    hours with something written at stamp. type_of (aircraft_types): the
    files count the types too (as the database has them now). The 24
    hours a rebuilt state logs again are counted once."""
    docs = {}
    seen = {}
    for line in lines:
        mv = parse_movement_line(line)
        if mv is None:
            continue
        t, kind, rwy, hx, flight, src = mv
        if logged_has(seen, t, kind, hx):
            continue
        seen.setdefault((hx, kind), []).append(t)
        day = stats_day(t)
        doc = docs.get(day) or docs.setdefault(day, stats_new(day, types=type_of is not None))
        stats_add_movement(doc, t, kind, rwy, flight, src, stamp, type_of(hx) if type_of else None)
    # go-arounds only on days the log has: a day before it would show
    # go-arounds without the arrivals they are counted against
    for g in history or []:
        if isinstance(g, dict) and _isnum(g.get("t")) and stats_day(g["t"]) in docs:
            stats_add_go_around(docs[stats_day(g["t"])], g, stamp)
    return docs
