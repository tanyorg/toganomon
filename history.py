"""toganomon's history and lists: the long-term go-around history and the
public JSON the console reads.

The history ([paths] history) gets one entry per go-around from the finals
(add_finals_history); update_history then waits for its outcome, reads its
track from the traces and settles it. The lists are made from the history,
the finals and the state: GA_OUT (public_history, with the old tracks split
into one file per UTC month), the movements list (public_movements_from),
the summary (summary_from, runways_in_use) and the movements log lines.
toganomon.py calls configure() with the parsed configuration before
anything here is used."""

import hashlib
import json
import os
import sys
import time

import airport
import finals
from airport import _flight, is_mlat, load_trace, parse_metar_wind, runway_frame, runway_of, trace_path, wind_components
from common import WINDOW_S, _isnum, aircraft_info, move_src, write_atomic
from tracks import trace_end

# A go-around within this long after the previous one of the same airframe
# and callsign is its 2nd (3rd, ...) in the public history.
SAME_AIRFRAME_S = 2 * 3600
# History: wait this long for the aircraft to land before calling it "not
# landed"; keep the track from TRACK_BEFORE_S before the approach to
# TRACK_AFTER_S after landing (or TRACK_MAX_AFTER_S after the go-around),
# one point per TRACK_STEP_S.
OUTCOME_WAIT_S = 60 * 60
TRACK_BEFORE_S = 5 * 60
TRACK_AFTER_S = 60
TRACK_MAX_AFTER_S = 30 * 60
TRACK_STEP_S = 10
# readsb rewrites trace_full only every few minutes (often more than 10 min
# apart). A go-around is settled (its trace no longer re-read, its outcome no
# longer re-judged) SETTLE_S after the end of its track once trace_full
# reaches that end, or SETTLE_MAX_S after it if trace_full never does (the
# aircraft was lost before landing).
SETTLE_S = 10 * 60
SETTLE_MAX_S = 60 * 60
# Runways in use (summary "runways"): the runway ends with a movement in the
# last RUNWAYS_RECENT_S, arrivals and departures apart, busiest first. An end
# with fewer than RUNWAYS_MIN_SHARE of the busiest end's movements of the
# same kind is left out: a stray pass (KJFK: low flights along the shore
# across the 13R approach, 1 or 2 in half an hour next to 15 or more on 04)
# or the last one before a runway change. RJTT lands on 22 and 23 and takes
# off from 16L and 16R at once (2 of 13 arrivals on 23 still count). Of the
# two ends of one runway only the one used last counts for a kind (after a
# change of direction, not "16/34"); arrivals on one end and departures from
# the other stay.
RUNWAYS_RECENT_S = 30 * 60
RUNWAYS_MIN_SHARE = 0.15
# Use the current METAR only for a go-around detected this recently.
METAR_FRESH_S = 15 * 60
# Go-arounds older than this (and settled) leave their track out of GA_OUT:
# it is most of an entry's size. The tracks go to one file per UTC month next
# to GA_OUT (track_files), read by the web view when such an entry is opened.
TRACK_INLINE_S = 30 * 86400

# Set by configure().
FLIGHT_LINKS = None


def configure(cfg):
    """[web] flight_links from a parsed configuration."""
    global FLIGHT_LINKS
    FLIGHT_LINKS = cfg["web"]["flight_links"]


def flight_from_trace(hx, t):
    """Last callsign broadcast up to time t, from the long trace (or None)."""
    doc = load_trace(trace_path(hx, "full"))
    if not doc or not isinstance(doc.get("timestamp"), (int, float)):
        return None
    flight = None
    for p in doc.get("trace") or []:
        if isinstance(p, list) and p and isinstance(p[0], (int, float)) and doc["timestamp"] + p[0] <= t + 60:
            flight = _flight(p) or flight
    return flight


def log_line(ga):
    """One tab-separated log line: UTC time, callsign ("-" if unknown), runway, hex."""
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ga["t"]))
    return f"{when}\t{ga.get('flight') or '-'}\t{ga['rwy']}\t{ga['hex']}\n"


def movement_key(m):
    return (m[0], m[1], m[3])


def movement_lines(moves, known):
    """Log lines for the movements whose key is not in known, oldest first.
    One tab-separated line each: UTC time, arr/dep, runway, hex, callsign,
    ground speed (kt), emitter category, position source (adsb / mlat);
    "-" for an unknown value. Lines written before the source was added
    have seven fields: read them as adsb."""
    out = []
    for m in sorted(moves, key=lambda m: m[0]):
        if movement_key(m) in known:
            continue
        t, kind, rwy, hx = m[:4]
        flight, gs, cat = (list(m[4:7]) + [None] * 3)[:3]
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        out.append("\t".join([when, kind, rwy, hx, flight or "-",
                              str(round(gs)) if isinstance(gs, (int, float)) else "-", cat or "-",
                              move_src(m)]) + "\n")
    return out


def write_ga_log(path, new, stamp):
    """Append the log lines of the new go-arounds to path. They are in the
    state already, so a line that cannot be written is not tried again:
    it goes to stderr instead, not lost without a word."""
    lines = [log_line(ga) for ga in new]
    if not lines:
        return True
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.writelines(lines)
        return True
    except OSError as e:
        print(f"[{stamp}] cannot write {path}: {e}; not logged there:", file=sys.stderr)
        sys.stderr.writelines(lines)
        return False


def extract_track(doc, t_from, t_to, rwy=None):
    """Thinned track [[s from t_from, along km, cross km, alt ft]] from a trace
    doc, in the frame of the runway with designator rwy (default: the first).
    ADS-B positions only: an MLAT one is left out (a go-around's track is
    published in go-arounds.json and may be passed on), so a stretch of them
    shows as a gap."""
    rw = runway_of(rwy)
    out, last = [], None
    t0 = doc.get("timestamp") if doc else None
    if not isinstance(t0, (int, float)):
        return out
    for p in doc.get("trace") or []:
        if not isinstance(p, list) or len(p) < 4 or not isinstance(p[0], (int, float)):
            continue
        t = t0 + p[0]
        if t < t_from or t > t_to or not isinstance(p[1], (int, float)) or not isinstance(p[2], (int, float)):
            continue
        if is_mlat(p):
            continue
        if last is not None and t - last < TRACK_STEP_S:
            continue
        last = t
        alt = 0 if p[3] == "ground" else p[3] if isinstance(p[3], (int, float)) else None
        along, cross = runway_frame(p[1], p[2], rw)
        out.append([round(t - t_from), round(along, 2), round(cross, 2), alt])
    return out


def track_span(h):
    """(start, end) of the track kept for a history entry."""
    start = (h.get("arr_t") or h["t"]) - TRACK_BEFORE_S
    end = h["outcome"]["t"] + TRACK_AFTER_S if h["outcome"].get("t") else h["t"] + TRACK_MAX_AFTER_S
    return start, end


def load_history(path):
    """The history list; [] if the file does not exist yet, None if it exists
    but cannot be used (the caller must then not overwrite it)."""
    try:
        with open(path, encoding="utf-8") as f:
            h = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return None
    return h if isinstance(h, list) else None


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def update_history(history, state, now, metar_text=None, trace_loader=None, qnh=None):
    """Add the finals' new go-arounds to the history (add_finals_history),
    settle outcomes and grow tracks.

    qnh is the value the gate was corrected with (kept for later checks).
    An outcome is the go-around's next final (finals.ga_outcome). One whose
    finals are gone while it is still pending (the state was lost: a
    Raspberry Pi keeping it in RAM, rebooted), and one 0.12 recorded that
    the finals never took over, settles as "unknown" after OUTCOME_WAIT_S:
    no next final seen proves nothing there."""
    load = trace_loader or (lambda hx: load_trace(trace_path(hx, "full")))
    docs = {}       # one read per aircraft and run, as save_tracks

    def trace_loader(hx):
        if hx not in docs:
            docs[hx] = load(hx)
        return docs[hx]
    rows = state.get("finals") if isinstance(state.get("finals"), list) else []
    add_finals_history(history, rows, now, metar_text, qnh)
    by_key = {r["key"]: r for r in rows if isinstance(r, dict) and r.get("key")}
    for h in history:
        if h.get("done"):
            # Settled before trace_full reached the end of the track (before
            # 2026-11-16; "track_full" absent): one more try while readsb
            # still keeps the trace (WINDOW_S).
            if "track_full" not in h:
                start, end = track_span(h)
                doc = trace_loader(h["hex"]) if now - end <= WINDOW_S else None
                full = (trace_end(doc) or 0) >= end
                if full:
                    track = extract_track(doc, start, end, h["rwy"])
                    if len(track) > len(h.get("track") or []):
                        h["track"], h["track_from"] = track, start
                h["track_full"] = full
            continue
        r = by_key.get(h.get("key"))
        if r is not None:
            h["outcome"] = finals.ga_outcome(r, by_key, now)
            h["series"], h["series_n"] = r.get("series"), r.get("series_n")
        elif h["outcome"].get("status") == "pending" and now - h["t"] > OUTCOME_WAIT_S:
            h["outcome"] = {"status": "unknown"}
        settle_track(h, now, trace_loader)
    history.sort(key=lambda h: h["t"])
    return history


def settle_track(h, now, trace_loader):
    """Grow go-around h's track from its trace; settled (done) once the
    outcome is known and the track is complete or SETTLE_MAX_S has passed."""
    start, end = track_span(h)
    doc = trace_loader(h["hex"])
    track = extract_track(doc, start, end, h["rwy"]) if doc else []
    if len(track) >= len(h.get("track") or []):
        h["track"], h["track_from"] = track, start
    full = (trace_end(doc) or 0) >= end
    if h["outcome"]["status"] != "pending" and now >= end + (SETTLE_S if full else SETTLE_MAX_S):
        h["done"], h["track_full"] = True, full


def add_finals_history(history, rows, now, metar_text=None, qnh=None):
    """Add the finals' go-arounds (rows: the state's "finals") not in the
    history yet. One the 0.12 detection already put there (the same
    aircraft within finals.LIST_MATCH_S, no key) is taken over: it keeps
    its id (links to it stay) and gets the finals' key and fields."""
    keys = {h.get("key") for h in history if h.get("key")}
    for r in rows:
        if not (isinstance(r, dict) and r.get("key") and r.get("outcome") in finals.GA_KINDS) or r["key"] in keys:
            continue
        e = finals.history_entry(r)
        old = next((h for h in history if not h.get("key") and h.get("hex") == r["hex"]
                    and _isnum(h.get("t")) and abs(h["t"] - r["t"]) <= finals.LIST_MATCH_S), None)
        if old is not None:
            old.update({f: e[f] for f in finals.HISTORY_FIELDS})
            old["kind"] = e["kind"]
        else:
            wind = parse_metar_wind(metar_text) if now - r["t"] <= METAR_FRESH_S else None
            history.append(dict(e, wind=wind, wind_rwy=wind_components(wind, r["rwy"]), qnh=qnh,
                                outcome={"status": "pending"}, track=[], track_from=None, done=False))
        keys.add(r["key"])


def add_aircraft(history, db_dir):
    """Registration and type for entries that have none yet (looked up once;
    an entry stays without them while the database cannot be read)."""
    cache = {}
    for h in history:
        if "reg" not in h:
            info = aircraft_info(h["hex"], db_dir, cache)
            if info is not None:
                h.update(info)


def airframe_nth(history):
    """id -> 1 for a flight's first go-around, 2 for one of the same airframe
    and callsign within SAME_AIRFRAME_S after its previous go-around, and so
    on (the same airframe on its next flight starts again at 1)."""
    out, last = {}, {}
    for h in sorted(history, key=lambda h: h["t"]):
        key = (h.get("hex"), h.get("flight"))
        prev = last.get(key) if h.get("hex") else None
        n = prev[1] + 1 if prev and h["t"] - prev[0] <= SAME_AIRFRAME_S else 1
        last[key] = (h["t"], n)
        out[h.get("id")] = n
    return out


def airport_info():
    """The airport and runways, for drawing tracks (runway frame) in the web view."""
    return {"icao": airport.ICAO, "arp": [airport.ARP_LAT, airport.ARP_LON], "runways": [
        {"ends": list(rw["ends"]), "true_track": rw["true_track"], "center": [rw["lat"], rw["lon"]],
         "length_m": rw["length_m"]} for rw in airport.RUNWAYS]}


def track_file_name(t, ga_out):
    """The track file of a go-around at t: '<ga_out base>-tracks-YYYY-MM.json'
    (UTC month), ga_out being the [paths] go_arounds file."""
    base, ext = os.path.splitext(os.path.basename(ga_out or "go-arounds.json"))
    return f"{base}-tracks-{time.strftime('%Y-%m', time.gmtime(t))}{ext or '.json'}"


def split_tracks(pub, now, ga_out):
    """Move the tracks of settled go-arounds older than TRACK_INLINE_S out of
    the ga_out payload pub (changed in place): such an entry gets track None
    and track_file. Returns {file name: {"tracks": {id: track}}}."""
    files = {}
    for g in pub["go_arounds"]:
        if g.get("done") and g["t"] < now - TRACK_INLINE_S and g.get("track") is not None:
            name = track_file_name(g["t"], ga_out)
            files.setdefault(name, {"tracks": {}})["tracks"][g["id"]] = g["track"]
            g["track"] = None
            g["track_file"] = name
    return files


def write_track_files(files, state, out_dir):
    """Write each track file whose content changed since it was last written
    (sha1 in state["track_files"]) or that is missing; returns the names written."""
    known = state.get("track_files")
    if not isinstance(known, dict):
        known = state["track_files"] = {}
    written = []
    for name, doc in sorted(files.items()):
        text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        sig = hashlib.sha1(text.encode()).hexdigest()
        path = os.path.join(out_dir, name)
        if known.get(name) == sig and os.path.exists(path):
            continue
        write_atomic(path, text)
        known[name] = sig
        written.append(name)
    for name in [n for n in known if n not in files]:
        del known[name]
    return written


def public_history(history, now):
    """GA_OUT payload: newest first, without internal fields."""
    keep = ("id", "t", "arr_t", "hex", "flight", "reg", "type", "rwy", "climb_after_s", "wind",
            "wind_rwy", "qnh", "gs", "category", "missed", "outcome", "track", "track_from", "done",
            "kind", "reason", "low_ft", "low_km", "series_n")
    nth = airframe_nth(history)
    return {"now": now, "airport": airport_info(), "links": FLIGHT_LINKS,
            "go_arounds": [dict({k: h.get(k) for k in keep}, nth=nth[h.get("id")]) for h in reversed(history)]}


def update_airframes(state, db_dir):
    """Registration and type of every aircraft in the movements, kept in the
    state as hex -> [reg, type] so each is looked up once; dropped with the
    aircraft's last movement. Unchanged while the database cannot be read."""
    known = state.get("airframes")
    if not isinstance(known, dict):
        known = state["airframes"] = {}
    hexes = {m[3] for m in state.get("movements", []) if len(m) > 3 and m[3]}
    cache = {}
    for hx in sorted(hexes - known.keys()):
        info = aircraft_info(hx, db_dir, cache)
        if info is not None:            # else retried on the next run
            known[hx] = [info["reg"], info["type"]]
    for hx in [h for h in known if h not in hexes]:
        del known[hx]


def public_movements_from(events, now):
    """Movements JSON for the console from finals.events: the same rows
    as public_movements (a go-around one "ga" row, "final" true when it was
    given up before the gate), arrivals with "gate_t", "decided" and
    "reason" too."""
    return {"now": now, "window_s": WINDOW_S, "movements": events}


def summary_from(state, events, now):
    """summary.json from finals.events: the counts are ADS-B only (MLAT
    apart), a go-around is counted once and its arrival and climb not."""
    ac = state["aircraft"].values()
    cutoff = now - WINDOW_S
    evs = sorted((e for e in events if e["t"] >= cutoff), key=lambda e: e["t"])
    moves = [[e["t"], e["kind"], e["rwy"], e["hex"]] for e in evs
             if e["kind"] in ("arr", "dep") and e.get("src") != "mlat"]
    mlat = [e for e in evs if e["kind"] in ("arr", "dep") and e.get("src") == "mlat"]
    gas = [e for e in evs if e["kind"] == "ga"]
    return {
        "now": now,
        "window_s": WINDOW_S,
        "total": len(ac),
        "with_pos": sum(1 for e in ac if e["p"] is not None and e["p"] >= cutoff),
        "started": state["started"],
        "arrivals": sum(1 for m in moves if m[1] == "arr"),
        "departures": sum(1 for m in moves if m[1] == "dep"),
        "arrivals_mlat": sum(1 for e in mlat if e["kind"] == "arr"),
        "departures_mlat": sum(1 for e in mlat if e["kind"] == "dep"),
        "runway": moves[-1][2] if moves else None,
        "runway_t": moves[-1][0] if moves else None,
        "runways": runways_in_use(moves, now),
        "go_arounds": len(gas),
        "last_go_around": {"t": gas[-1]["t"], "flight": gas[-1]["flight"]} if gas else None,
    }


def runways_in_use(moves, now):
    """{"arr": [...], "dep": [...]}: the runway ends in use (RUNWAYS_RECENT_S,
    RUNWAYS_MIN_SHARE), busiest first, the latest first on a tie."""
    out = {}
    for kind in ("arr", "dep"):
        count, last = {}, {}
        for m in moves:
            if m[1] == kind and now - m[0] <= RUNWAYS_RECENT_S:
                count[m[2]] = count.get(m[2], 0) + 1
                last[m[2]] = max(last.get(m[2], m[0]), m[0])
        for rw in airport.RUNWAYS:
            a, b = rw["ends"]
            if a in last and b in last:
                del count[a if last[a] < last[b] else b]
        top = max(count.values(), default=0)
        ends = [r for r in count if count[r] >= top * RUNWAYS_MIN_SHARE]
        out[kind] = sorted(ends, key=lambda r: (-count[r], -last[r]))
    return out
