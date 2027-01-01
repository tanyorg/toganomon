"""toganomon 0.12's go-around detection, kept for the tuning tools.

Until 1.0 a go-around was an arrival and a departure of the same aircraft
on the same runway within WINDOW_S (find_go_arounds), or a missed approach
flown above the gate (detect_missed). 1.0 decides each final by how it
ends (finals.py) and no longer runs this; tune_airport.py, compare_finals.py
and visibility.py still use it to compare a day with 0.12's answer.

Every function takes the loaded toganomon module first (tg) for its gates,
runways and settings: tg.finals.MA_MAX_FT, MA_CLIMB_FT, MA_WITHIN_S,
MA_FINAL_KM and MA_DESCENT_S and tg.gates.GA_MIN_GS_KT are shared with the
finals.
"""

import common

# Arrival to departure within this (s) is a go-around (0.12's [go_around]
# window_s, 600 by default; 1.0 no longer reads it).
WINDOW_S = 600
# On a final means beyond the runway end by MA_THRESHOLD_KM (a take-off is
# on the runway), having come down at least MA_DESCENT_FT in the last
# tg.finals.MA_DESCENT_S (not a level segment of the approach); one per aircraft
# within MA_MERGE_S (a climb that dips once is still one missed approach).
# A go-around found from the movements within WINDOW_S of it is the same one.
MA_THRESHOLD_KM = 0.3
MA_DESCENT_FT = 300
MA_MERGE_S = 300
# a departure this near (s) a missed approach of the same aircraft is its
# climb come into the gate (ga_movement_keys)
MISSED_DEP_S = 60


def _finals(tg, p, aligned=True):
    """[(runway designator, km before the runway's centre)] of the finals the
    point is on: beyond the runway end, inside the gate's width, and (aligned)
    flying towards the runway within TRACK_TOL_DEG. aligned=False leaves the
    track out: the approach side of each runway end."""
    out = []
    for rw in tg.airport.RUNWAYS:
        along, cross = tg.airport.runway_frame(p[1], p[2], rw)
        if abs(cross) > rw["gate_cross_km"]:
            continue
        end_km = (rw["length_m"] or 3000) / 2000.0 + MA_THRESHOLD_KM
        for rwy, hdg, before in ((rw["ends"][0], rw["true_track"], -along),
                                 (rw["ends"][1], rw["true_track"] + 180.0, along)):
            if end_km <= before <= tg.finals.MA_FINAL_KM and (not aligned or tg.airport._angdiff(p[5], hdg) <= tg.gates.TRACK_TOL_DEG):
                out.append((rwy, before))
    return out


def detect_missed(tg, doc, alt_offset=0.0):
    """readsb trace document -> missed approaches flown above the gate:
    [(time of the climb, runway, callsign, ground speed kt at the lowest
    point, emitter category, {"low_t", "low_ft" (above the airport), "km"
    (before the runway's centre)})].

    Coming down a final (MA_DESCENT_FT within MA_DESCENT_S) to MA_MAX_FT
    or lower, then MA_CLIMB_FT above the lowest point within MA_WITHIN_S
    without touching the ground. An approach given up before the gate
    (RJFF 2026-11-24 AAR132, its second approach: lowest about 1050 ft,
    7.5 km out) makes no arrival, so detect_movements cannot see it; a
    go-around inside the gate usually shows here too and find_go_arounds
    keeps one of the two. alt_offset as for detect_movements (so the
    heights are above the airport).

    The lowest point may be off the runway track (inside the final's width,
    beyond the runway end); the climb from such a point must then be along
    the same final (RJFF 2026-12-26 JAL323: onto the 34 final outside the
    gate, down to about 700 ft still 20-27 deg off the track, up once aligned).
    """
    t0 = doc.get("timestamp")
    out, flight, cat = [], None, None
    if not isinstance(t0, (int, float)):
        return out
    low = None          # [t, ft, runway, km, gs] of the lowest point so far
    recent = []         # [(t, ft)] of the last MA_DESCENT_S
    prev = None
    for p in tg.airport.fill_tracks(doc.get("trace")):
        if not (isinstance(p, list) and p and isinstance(p[0], (int, float))):
            continue
        if tg.airport.is_mlat(p):
            continue        # a go-around only from ADS-B
        flight = tg.airport._flight(p) or flight
        cat = tg.airport._category(p) or cat
        t = t0 + p[0]
        if len(p) > 3 and p[3] == "ground":
            low, recent, prev = None, [], None
            continue
        num = (int, float)
        if len(p) < 6 or not all(isinstance(v, num) and not isinstance(v, bool) for v in (p[1], p[2], p[3], p[4], p[5])):
            continue
        ft = p[3] + alt_offset
        recent = [r for r in recent if t - r[0] <= tg.finals.MA_DESCENT_S] + [(t, ft)]
        if low is not None and t - low[0] > tg.finals.MA_WITHIN_S:
            low = None
        low_ok = ft <= tg.finals.MA_MAX_FT and p[4] >= tg.gates.GA_MIN_GS_KT
        on = _finals(tg, p) if low_ok else []
        side = on or (_finals(tg, p, aligned=False) if low_ok else [])
        descending = prev is not None and prev >= ft
        if side and descending and (low is not None or max(r[1] for r in recent) >= ft + MA_DESCENT_FT) \
                and (low is None or ft <= low[1]):
            low = [t, ft, side[0][0], side[0][1], p[4], bool(on)]
        elif low is not None and ft >= low[1] + tg.finals.MA_CLIMB_FT \
                and (low[5] or any(r == low[2] for r, _ in _finals(tg, p))):
            if not out or t - out[-1][0] > MA_MERGE_S:
                out.append((t, low[2], flight, round(low[4]), cat,
                            {"low_t": low[0], "low_ft": round(low[1]), "km": round(low[3], 1)}))
            low = None
        prev = ft
    return out


def find_go_arounds(tg, moves, missed=()):
    """Arrival -> departure pairs of one aircraft on one runway within WINDOW_S,
    unless the aircraft landed in between (the departure's landed flag); and
    the missed approaches (state["missed"]) that no such pair of the same
    aircraft is within WINDOW_S of.

    Returns [{"t": departure time, "arr_t", "hex", "flight", "rwy", "gs"
    (arrival ground speed), "category"}], sorted by time; a missed approach
    has "t" its climb, "arr_t" its lowest point and "missed": {"low_ft", "km"}.
    """
    out, last_arr = [], {}
    for m in sorted(moves, key=lambda m: m[0]):
        if common.move_src(m) == "mlat":
            continue        # an MLAT movement is never part of a go-around
        t, kind, rwy, hx = m[:4]
        flight = m[4] if len(m) > 4 else None
        if kind == "arr":
            last_arr[hx] = m
            continue
        a = last_arr.pop(hx, None)
        landed = len(m) > 7 and m[7]
        if a and a[2] == rwy and 0 < t - a[0] <= WINDOW_S and _ga_capable(tg, a) and not landed:
            cat = (m[6] if len(m) > 6 else None) or (a[6] if len(a) > 6 else None)
            out.append({"t": t, "arr_t": a[0], "hex": hx,
                        "flight": flight or (a[4] if len(a) > 4 else None), "rwy": rwy,
                        "gs": a[5] if len(a) > 5 else None, "category": cat})
    pairs = list(out)
    for t, rwy, hx, flight, gs, cat, info in missed:
        if not _ga_capable(tg, [None] * 5 + [gs, cat]):
            continue
        if any(g["hex"] == hx and abs(g["t"] - t) <= WINDOW_S for g in pairs):
            continue
        out.append({"t": t, "arr_t": info["low_t"], "hex": hx, "flight": flight, "rwy": rwy, "gs": gs,
                    "category": cat, "missed": {"low_ft": info["low_ft"], "km": info["km"]}})
    out.sort(key=lambda g: g["t"])
    return out


def ga_movement_keys(tg, gas, moves=()):
    """(hex, kind, t) of the arrival and the climb that make up each
    go-around through the gate. A missed approach, given up short of the
    gate, has no arrival; its climb may still come into the gate and make a
    departure (KAL777 RJFF 2026-12-20: lowest 6.9 km out, a departure 4 s
    before its go-around): a departure of the same aircraft within
    MISSED_DEP_S of it is its climb (moves: the movements list)."""
    keys = set()
    for g in gas:
        if g.get("missed"):
            t = g.get("t")
            if common._isnum(t):
                for m in moves:
                    if (isinstance(m, list) and len(m) >= 4 and m[1] == "dep" and m[3] == g.get("hex")
                            and common._isnum(m[0]) and abs(m[0] - t) <= MISSED_DEP_S):
                        keys.add((m[3], "dep", m[0]))
            continue
        keys.add((g.get("hex"), "dep", g.get("t")))
        if g.get("arr_t") is not None:
            keys.add((g.get("hex"), "arr", g.get("arr_t")))
    return keys


def _ga_capable(tg, m):
    """False for an arrival known to be too slow or from a rotorcraft (0.12:
    such an arrival and departure were no go-around; 1.0 opens no final for
    the rotorcraft and has no speed test)."""
    gs = m[5] if len(m) > 5 else None
    cat = m[6] if len(m) > 6 else None
    return not ((gs is not None and gs < tg.gates.GA_MIN_GS_KT) or cat in tg.gates.GA_EXCLUDE_CATEGORIES)
