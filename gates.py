"""toganomon's gates: arrivals and departures through a box on a runway's
extended centreline ([gate]), and the aircraft near and low enough to read
([candidates]).

A point inside a runway's gate, tracking along the runway, descending
below the arrival height is an arrival, climbing below the departure
height a departure once the altitude has really risen DEP_CONFIRM_FT within
DEP_CONFIRM_S. One aircraft passes a gate at most once per kind within
DEDUP_S unless the other kind came in between. Since 1.0 an arrival is a
final that landed (finals.py) timed by its gate pass, and a departure is a
gate pass no final owns. toganomon.py calls configure() with the parsed
configuration before anything here is used; the others read the settings
as gates.GATE_ARR_ALT_FT and so on."""

import glob
import os

import airport
from airport import (_angdiff, _category, _flight, _gs, arp_distance_km, fill_tracks, good_hex, is_mlat,
                     load_trace, runway_frame, trace_path)
from common import WINDOW_S

DEDUP_S = 20 * 60
OTHER = {"arr": "dep", "dep": "arr"}
# A departure point counts only when the altitude really rises by
# DEP_CONFIRM_FT within DEP_CONFIRM_S after it: in gusts the baro rate of an
# aircraft on final flips above +rate_fpm for single points (JFS91
# 2026-11-20, +320..+832 fpm while descending to land).
DEP_CONFIRM_S = 30
DEP_CONFIRM_FT = 200
# A departure's callsign and category are taken from the first points within
# DEP_IDENT_S after the gate pass, not before it: a departing aircraft is
# often first received in the gate itself, its callsign a few seconds later,
# and one tracked since its arrival may still carry the arriving flight's
# callsign until the new one is broadcast.
DEP_IDENT_S = 60
# No arrival within this after a point on the ground: on the take-off roll
# the baro rate can read a few hundred ft/min down while the aircraft is
# already on the runway in the gate, and the climb after it would then
# look like a go-around (RJBB, 2026-11-16/20, with receivers that hear the
# ground).
GROUND_ARR_S = 120
# An aircraft that was a candidate (near and low) stays one this long, so its
# trace_recent is still read after it climbed out of the candidate box: a
# fast departure goes from the runway to above max_alt_ft between two runs.
# trace_recent covers about the last 5 minutes.
CANDIDATE_KEEP_S = 5 * 60

# Set by configure().
GATE_ARR_ALT_FT = GATE_DEP_ALT_FT = TRACK_TOL_DEG = RATE_FPM = None
GA_MIN_GS_KT = None
GA_EXCLUDE_CATEGORIES = set()
CANDIDATE_KM = CANDIDATE_ALT_FT = None
MLAT_ON = True


def configure(cfg):
    """[gate], [candidates] and the aircraft never given a go-around
    ([go_around] min_gs_kt, exclude_categories) from a parsed configuration."""
    global GATE_ARR_ALT_FT, GATE_DEP_ALT_FT, TRACK_TOL_DEG, RATE_FPM, GA_MIN_GS_KT, GA_EXCLUDE_CATEGORIES
    global CANDIDATE_KM, CANDIDATE_ALT_FT, MLAT_ON
    g, ga, c = cfg["gate"], cfg["go_around"], cfg["candidates"]
    GATE_ARR_ALT_FT, GATE_DEP_ALT_FT = g["arr_alt_ft"], g["dep_alt_ft"]
    TRACK_TOL_DEG, RATE_FPM = g["track_tol_deg"], g["rate_fpm"]
    GA_MIN_GS_KT = ga["min_gs_kt"]
    GA_EXCLUDE_CATEGORIES = set(ga["exclude_categories"])
    CANDIDATE_KM, CANDIDATE_ALT_FT = c["radius_km"], c["max_alt_ft"]
    MLAT_ON = bool(c.get("mlat", True))


def classify_point(p, alt_offset=0.0):
    """Trace point -> ("arr" | "dep", runway designator) inside a gate, else None.

    readsb trace point: [dt, lat, lon, alt, gs, track, flags, baro_rate,
    details, type, alt_geom, geom_rate, ...]; alt is "ground" or feet
    (pressure altitude). alt_offset (ft) is added before the gate check.
    """
    if len(p) < 8:
        return None
    lat, lon, alt, track, rate = p[1], p[2], p[3], p[5], p[7]
    # No baro rate (some transponders send only the geometric one): the
    # geometric rate stands in. The gate only needs the sign and a clear
    # RATE_FPM, which both rates give on a final or a climb-out.
    if rate is None and len(p) > 11:
        rate = p[11]
    num = (int, float)
    if not all(isinstance(v, num) and not isinstance(v, bool) for v in (lat, lon, alt, track, rate)):
        return None
    alt += alt_offset
    if alt > max(GATE_ARR_ALT_FT, GATE_DEP_ALT_FT):
        return None
    for rw in airport.RUNWAYS:
        along, cross = runway_frame(lat, lon, rw)
        if abs(along) > rw["gate_along_km"] or abs(cross) > rw["gate_cross_km"]:
            continue
        if _angdiff(track, rw["true_track"]) <= TRACK_TOL_DEG:
            rwy = rw["ends"][0]
        elif _angdiff(track, rw["true_track"] + 180.0) <= TRACK_TOL_DEG:
            rwy = rw["ends"][1]
        else:
            continue
        if rate <= -RATE_FPM and alt <= GATE_ARR_ALT_FT:
            return "arr", rwy
        if rate >= RATE_FPM and alt <= GATE_DEP_ALT_FT:
            return "dep", rwy
    return None


def _climb_confirmed(pts, i):
    """True when a point within DEP_CONFIRM_S after pts[i] is at least
    DEP_CONFIRM_FT above it (both pressure altitudes, so no QNH needed)."""
    alt0 = pts[i][3]
    for p in pts[i + 1:]:
        if p[0] - pts[i][0] > DEP_CONFIRM_S:
            break
        alt = p[3] if len(p) > 3 else None
        if isinstance(alt, (int, float)) and not isinstance(alt, bool) and alt - alt0 >= DEP_CONFIRM_FT:
            return True
    return False


def detect_movements(doc, alt_offset=0.0, now=None):
    """readsb trace document -> [(time, kind, runway, callsign, ground speed kt,
    emitter category, landed, source)]; callsign, speed and category may be
    None; source is "mlat" when the point in the gate was an MLAT position,
    else "adsb" (MLAT points are left out when MLAT_ON is false).
    landed (departures only, else False): the aircraft was on the ground
    slower than GA_MIN_GS_KT since its last arrival, so the departure is a
    new flight, not a go-around (KJFK 2026-11-15: a helicopter that sent
    category A1 landed and lifted off 8 minutes later). A touch-and-go
    stays faster on the runway.

    One event per pass: the same kind again within DEDUP_S is the same pass,
    unless the other kind came in between. With now (the per-minute run), a
    departure whose callsign has not been broadcast since the pass is held
    back until DEP_IDENT_S after it: a steep climb confirms it in seconds,
    before the new callsign, and a recorded movement is not rewritten.
    """
    t0 = doc.get("timestamp")
    out, last, flight, cat = [], {}, None, None
    if not isinstance(t0, (int, float)):
        return out
    pts = [p for p in fill_tracks(doc.get("trace"))
           if isinstance(p, list) and p and isinstance(p[0], (int, float))
           and not (not MLAT_ON and is_mlat(p))]
    last_ground = None
    landed = False
    for i, p in enumerate(pts):
        flight = _flight(p) or flight
        cat = _category(p) or cat
        if len(p) > 3 and p[3] == "ground":
            last_ground = t0 + p[0]
            gs = _gs(p)
            landed = landed or (gs is not None and gs < GA_MIN_GS_KT)
        hit = classify_point(p, alt_offset)
        if not hit:
            continue
        if hit[0] == "dep" and not _climb_confirmed(pts, i):
            continue
        t = t0 + p[0]
        if hit[0] == "arr" and last_ground is not None and t - last_ground <= GROUND_ARR_S:
            continue
        if t - last.get(hit[0], -1e18) < DEDUP_S:
            continue
        ident_flight, ident_cat = flight, cat
        if hit[0] == "dep":
            ident_flight, ident_cat, fresh = _ident_after(pts, i, flight, cat)
            if not fresh and now is not None and now - t < DEP_IDENT_S:
                continue
        last[hit[0]] = t
        last.pop(OTHER[hit[0]], None)
        out.append((t, hit[0], hit[1], ident_flight, _gs(p), ident_cat, hit[0] == "dep" and landed,
                    "mlat" if is_mlat(p) else "adsb"))
        if hit[0] == "arr":
            landed = False
    return out


def _ident_after(pts, i, flight, cat):
    """Callsign and category for a departure at pts[i]: the first ones
    broadcast within DEP_IDENT_S from the pass, else what was known before;
    and whether a callsign was broadcast since the pass."""
    new_flight = new_cat = None
    for p in pts[i:]:
        if p[0] - pts[i][0] > DEP_IDENT_S:
            break
        new_flight = new_flight or _flight(p)
        new_cat = new_cat or _category(p)
        if new_flight and new_cat:
            break
    return new_flight or flight, new_cat or cat, new_flight is not None


def _same_pass(moves, hx, kind, t):
    """True if an event of this aircraft and kind within DEDUP_S of t is already
    recorded with no event of the other kind in between."""
    mine = [m for m in moves if m[3] == hx]
    for m in mine:
        if m[1] != kind or abs(m[0] - t) >= DEDUP_S:
            continue
        lo, hi = min(m[0], t), max(m[0], t)
        if not any(o[1] == OTHER[kind] and lo < o[0] < hi for o in mine):
            return True
    return False


def record_movements(state, hx, events, now):
    """Add one aircraft's events, skipping ones already recorded, and prune.

    A movement is [time, kind, runway, hex, callsign, ground speed, category,
    landed, source] (callsign, speed and category may be None; source "adsb"
    or "mlat"; older states have only the first five, seven or eight).
    """
    moves = state.setdefault("movements", [])
    for e in events:
        t, kind, rwy = e[:3]
        flight, gs, cat, landed, src = (list(e[3:8]) + [None] * 5)[:5]
        if t < now - WINDOW_S or _same_pass(moves, hx, kind, t):
            continue
        moves.append([t, kind, rwy, hx, flight, gs, cat, bool(landed), "mlat" if src == "mlat" else "adsb"])
    cutoff = now - WINDOW_S
    moves[:] = sorted((m for m in moves if m[0] >= cutoff), key=lambda m: m[0])
    return state


def candidates(snapshot, alt_offset=0.0):
    """Hex of aircraft near the airport and low enough to be in a movement."""
    out = []
    for a in snapshot.get("aircraft", []):
        hx, lat, lon, alt = a.get("hex"), a.get("lat"), a.get("lon"), a.get("alt_baro")
        if not good_hex(hx) or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            continue
        if not MLAT_ON and a.get("type") == "mlat":
            continue
        if not (alt == "ground" or (isinstance(alt, (int, float)) and alt + alt_offset <= CANDIDATE_ALT_FT)):
            continue
        if arp_distance_km(lat, lon) <= CANDIDATE_KM:
            out.append(hx)
    return out


def update_movements(state, snapshot, alt_offset=0.0):
    """alt_offset is applied to every trace, also when rebuilding the window
    (one QNH for the last 24 hours: good enough for a one-off backfill)."""
    now = snapshot["now"]
    if "movements" not in state:
        # First run: rebuild the window from the long traces.
        state["movements"] = []
        for path in glob.glob(os.path.join(airport.TRACES_DIR, "*", "trace_full_*.json")):
            doc = load_trace(path)
            if doc and isinstance(doc.get("icao"), str):
                record_movements(state, doc["icao"], detect_movements(doc, alt_offset), now)
    keep = state.get("candidates")
    if not isinstance(keep, dict):
        keep = state["candidates"] = {}
    for hx in candidates(snapshot, alt_offset):
        keep[hx] = now
    for hx in [h for h, t in keep.items() if not isinstance(t, (int, float)) or now - t > CANDIDATE_KEEP_S]:
        del keep[hx]
    for hx in sorted(keep):
        doc = load_trace(trace_path(hx, "recent"))
        if doc:
            record_movements(state, hx, detect_movements(doc, alt_offset, now), now)
    return record_movements(state, "", [], now)


def _ga_capable(m):
    """False for an arrival known to be too slow or from a rotorcraft."""
    gs = m[5] if len(m) > 5 else None
    cat = m[6] if len(m) > 6 else None
    return not ((gs is not None and gs < GA_MIN_GS_KT) or cat in GA_EXCLUDE_CATEGORIES)
