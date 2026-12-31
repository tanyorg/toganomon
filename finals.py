"""The go-around redesign (toganomon 1.0): each final is one episode,
decided by how it ends. toganomon.py runs it only in shadow mode ([finals]
shadow), beside the current detection: the episodes, finals.json and the
lists made from it are written next to the state, nothing served changes.

In this module, in order:
- the receiver's floor per runway end (arrival_end, summarize, drift): how
  far down it sees an arrival, measured from the ordinary arrivals with
  guard rails (FLOOR_RANGE_FT, DRIFT_FT). tools/tune/visibility.py prints
  it; the episodes do not use it.
- the episodes (episodes, lost_outcome): a band around each runway end's
  glide path; landed, go-around, touch-and-go, go-around or touch-and-go
  (touchdown unseen), left, open, each with a reason.
- the live shadow (shadow_run, key, link_after): recomputed every run from
  the last window of trace, no episode state; a go-around's outcome is the
  aircraft's next final.
- the glide angle per runway end (approach_angle, drift_add,
  drift_angles): learned from long landed finals like ntpd's drift, with
  slew and panic.
- the output (gate_time, finals_doc, lists_from): finals.json, the one
  source, and the go-around and movement lists made from it.

Every function takes the configured toganomon module as tg (its runway
geometry and settings); nothing here reads files. Output is runway-relative
numbers, counts and percentiles only, never positions.
"""

import math
import statistics

GAP_S = 60                  # no point for this long: the aircraft is lost
LOOK_S = 180                # a final lost low and not seen climbing this long: landed
                            # (replays: the go-arounds are the same from 120 to 600 s; at 60 s
                            # some seen again 1-2 minutes later are lost). [finals] look_s
FLOOR_LOOK_S = 600          # still airborne this long after the arrival: neither
MIN_N = 100                 # arrivals on a runway end before its floor is used
FLOOR_RANGE_FT = (-200.0, 1500.0)   # a floor outside this is not believed
DRIFT_FT = 100.0            # a median floor moving more than this is reported
PCTS = (10, 50, 90)
GROUND_SHARE = 0.5          # this share of ground points: the receiver sees the runway


def percentile(vals, pct):
    """pct (0..100) of vals, linear between the closest ranks; None if empty."""
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * pct / 100.0
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def past_threshold_km(tg, p, rwy):
    """km of trace point p past the landing threshold of runway end rwy
    (negative: before it), on the runway's centre line."""
    rw = tg.runway_of(rwy)
    along, _ = tg.runway_frame(p[1], p[2], rw)
    half = (rw["length_m"] or 3000) / 2000.0
    return along + half if rwy == rw["ends"][0] else -along + half


def arrival_end(tg, doc, t, rwy, off, gap_s=GAP_S, look_s=FLOOR_LOOK_S):
    """How the receiver last saw an arrival at time t on rwy: {"end":
    "ground" (a ground point), "lost" (no point for gap_s, or the trace
    ends) or "airborne" (still in the air look_s later), "ft" (height above
    the airport of the last airborne point, off added), "km"
    (past_threshold_km of it)}; ft and km are None without such a point."""
    ts = doc["timestamp"]
    end, last = "lost", None
    for p in doc.get("trace") or []:
        if not (isinstance(p, list) and len(p) > 3) or ts + p[0] < t:
            continue
        if last is not None and p[0] - last[0] > gap_s:
            break
        if p[3] == "ground":
            end = "ground"
            break
        if ts + p[0] - t > look_s:
            end = "airborne"
            break
        if isinstance(p[3], (int, float)):
            last = p
    ft = last[3] + off if last is not None else None
    km = past_threshold_km(tg, last, rwy) if last is not None else None
    return {"end": end, "ft": ft, "km": km}


def summarize(rows, min_n=MIN_N):
    """rows [(runway end, arrival_end result)] -> {end: {"n", "ground",
    "lost", "airborne", "ft" and "km" ({pct: value} of the lost ones),
    "usable", "why" (reasons it is not)}}. A runway end is usable with at
    least min_n arrivals and either mostly ground points (GROUND_SHARE) or a
    median floor within FLOOR_RANGE_FT."""
    by = {}
    for rwy, r in rows:
        by.setdefault(rwy, []).append(r)
    out = {}
    for rwy, rs in sorted(by.items()):
        lost = [r for r in rs if r["end"] == "lost" and r["ft"] is not None]
        s = {"n": len(rs)}
        for k in ("ground", "lost", "airborne"):
            s[k] = sum(r["end"] == k for r in rs)
        s["ft"] = {p: percentile([r["ft"] for r in lost], p) for p in PCTS}
        s["km"] = {p: percentile([r["km"] for r in lost], p) for p in PCTS}
        why = []
        if s["n"] < min_n:
            why.append(f"only {s['n']} arrival{'s' if s['n'] != 1 else ''} (< {min_n})")
        if not sees_ground(s):
            mid = s["ft"][50]
            if mid is None or not FLOOR_RANGE_FT[0] <= mid <= FLOOR_RANGE_FT[1]:
                why.append(f"floor {mid if mid is None else round(mid)} ft outside {FLOOR_RANGE_FT}")
        s["usable"], s["why"] = not why, why
        out[rwy] = s
    return out


def sees_ground(s):
    """A summarize entry of a runway end where the receiver sees the runway."""
    return s["n"] > 0 and s["ground"] >= GROUND_SHARE * s["n"]


def drift(prev, cur, ft=DRIFT_FT):
    """Runway ends whose median floor moved more than ft between two
    summarize results (both measured): [(end, previous ft, current ft)].
    An end where either sees the ground is left out: its few lost arrivals
    make no floor."""
    out = []
    for rwy in sorted(set(prev) & set(cur)):
        if sees_ground(prev[rwy]) or sees_ground(cur[rwy]):
            continue
        a, b = prev[rwy]["ft"][50], cur[rwy]["ft"][50]
        if a is not None and b is not None and abs(b - a) > ft:
            out.append((rwy, a, b))
    return out


# ---------- stage 2: one final, decided by how it ends ----------
#
# An episode opens when an aircraft comes down a runway end's descent-path
# band and is decided by how it ends:
#   "landed"        a ground point slower than GA_MIN_GS_KT, past the
#                   threshold low and slower than that though airborne by its
#                   altitude (some transponders never say "ground": KLAX
#                   N57111), or lost in the band and not seen climbing within
#                   LOOK_S (provisional when lost, final LOOK_S later)
#   "go_around"     climbed away from its lowest point with no ground point
#   "touch_and_go"  a ground point (faster than GA_MIN_GS_KT), then a climb
#   "ga_or_tg"      lost low in the band, seen again climbing within LOOK_S:
#                   a go-around or a touch-and-go, this receiver cannot tell
#   "left"          out of the band before any of the above (broke off high)
#   "open"          the trace ends with the episode undecided
# The episode owns its points from its start until it is released (landed;
# after a climb: GATE_DEP_ALT_FT above the airport, RELEASE_S after the
# climb, or a new episode); a departure is only looked for outside them.
# Only ADS-B positions are used (MLAT is never judged), and no episode is
# opened for the categories the go-around detection leaves out
# (GA_EXCLUDE_CATEGORIES: helicopters, which set down anywhere: KJFK N84BL).

GLIDE_FT_PER_KM = 172.0     # 3 degrees
FT_PER_KM = 3280.84
TCH_FT = 50.0               # over the threshold on the glide path
BAND_ABOVE_FT = 800.0       # how far above the glide path the band reaches
BAND_SPLAY = 0.1            # the band's half width grows this much per km out
BAND_TRACK_DEG = 45.0       # heading towards the runway within this (intercepts)
OPEN_DESCENT_FT = 200.0     # come down this much in the band to open an episode
LEAVE_S = 30                # out of the band this long: the episode is left
RELEASE_S = 300             # a climbed-away episode is released this long after the climb
SHORT_GAP_S = 180           # a gap on the way down this short is the same final (go-arounds: <= 83 s seen)
LOST_BELOW_FT = 600         # lost further below the glide path than this: not landing on this runway


def end_frame(tg, p, rw, end):
    """(km before the threshold of runway end `end` (negative: past it),
    |cross| km, heading towards the runway) of trace point p."""
    along, cross = tg.runway_frame(p[1], p[2], rw)
    half = (rw["length_m"] or 3000) / 2000.0
    first = end == rw["ends"][0]
    before = -(along + half) if first else along - half
    hdg = rw["true_track"] if first else rw["true_track"] + 180.0
    return before, abs(cross), hdg


def gate_km(tg, rwy):
    """How far before the threshold of runway end rwy its gate reaches."""
    rw = tg.runway_of(rwy)
    return rw["gate_along_km"] - (rw["length_m"] or 3000) / 2000.0


def glide_ft(km, deg=None):
    """Height above the airport of the glide path km before the threshold
    (3 degrees unless deg says otherwise)."""
    per_km = GLIDE_FT_PER_KM if deg is None else math.tan(math.radians(deg)) * FT_PER_KM
    return TCH_FT + per_km * max(km, 0.0)


def in_band(tg, p, ft, angles=None):
    """[(runway end, km before its threshold)] of the bands point p is in,
    nearest the centre line first (parallel runways' bands overlap far out):
    within MA_FINAL_KM before the threshold (or over the runway), inside the
    band's width, not more than BAND_ABOVE_FT above the glide path nor
    LOST_BELOW_FT below it (a low crossing far out is no final), and
    heading towards the runway within BAND_TRACK_DEG. angles: runway end ->
    glide angle in degrees (3 for an end not in it)."""
    out = []
    if not isinstance(p[5], (int, float)):
        return out
    for rw in tg.RUNWAYS:
        for end in rw["ends"]:
            before, cross, hdg = end_frame(tg, p, rw, end)
            length_km = (rw["length_m"] or 3000) / 1000.0
            if not -length_km <= before <= tg.MA_FINAL_KM:
                continue
            if cross > max(rw["gate_cross_km"], BAND_SPLAY * before):
                continue
            g = glide_ft(before, (angles or {}).get(end))
            if not g - LOST_BELOW_FT <= ft <= g + BAND_ABOVE_FT or tg._angdiff(p[5], hdg) > BAND_TRACK_DEG:
                continue
            out.append((cross, end, before))
    return [(end, before) for _, end, before in sorted(out)]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def episodes(tg, doc, off, now=None, look_s=LOOK_S, gap_s=GAP_S, angles=None):
    """The finals of one trace: [{"hex", "flight", "category", "rwy", "start",
    "outcome" (see above), "reason", "t" (when it was decided: the climb, the
    ground point or the loss), "final_t" (when a landing by loss is final:
    t + look_s), "low_ft", "low_km", "gs" (at the lowest point), "release"}].
    off is added to the pressure altitudes (QNH and airport elevation).
    now: where the data ends (the time of the call when live, the end of
    the day's data in a replay); an episode whose points stop look_s or more
    before it is lost there, a later one is still "open". angles: runway end
    -> glide angle (see in_band)."""
    ts = doc.get("timestamp")
    if not _num(ts):
        return []
    pts = [p for p in tg.fill_tracks(doc.get("trace"))
           if isinstance(p, list) and len(p) > 5 and _num(p[0]) and not tg.is_mlat(p)
           and _num(p[1]) and _num(p[2]) and (p[3] == "ground" or _num(p[3]))]
    hx = doc.get("icao")
    out, ep, run, flight, cat = [], None, None, None, None
    prev, recent = None, []         # recent: [(t, ft)] of the last MA_DESCENT_S, anywhere

    def close(outcome, reason, t, release=None):
        ep.update(outcome=outcome, reason=reason, t=t,
                  final_t=t + look_s if reason == "lost_low" else t,
                  release=release if release is not None else t)
        out.append(ep)

    i = 0
    while i < len(pts):
        p = pts[i]
        t = ts + p[0]
        flight = tg._flight(p) or flight
        cat = tg._category(p) or cat
        ground = p[3] == "ground"
        ft = 0.0 if ground else p[3] + off
        gs = tg._gs(p)
        gap = prev is not None and p[0] - prev[0] > gap_s
        recent = [] if gap or ground else [r for r in recent if t - r[0] <= tg.MA_DESCENT_S]
        if not ground:
            recent.append((t, ft))

        if ep is not None and ep.get("climbed") is None:
            if gap:
                lost_ft = 0.0 if prev[3] == "ground" else prev[3] + off
                if t - (ts + prev[0]) > look_s:
                    close(*lost_outcome(tg, prev, lost_ft, ep["rwy"], (angles or {}).get(ep["rwy"])), ts + prev[0])
                    ep = None
                elif ground:
                    close("landed", "seen_on_ground", ts + prev[0])
                    ep = None
                elif ft >= lost_ft + tg.DEP_CONFIRM_FT and not in_band(tg, p, ft, angles):
                    close("ga_or_tg", "unseen_low", t, release=None)
                    ep["climbed"] = t
                    out.pop()
                elif t - (ts + prev[0]) > SHORT_GAP_S:
                    # unheard too long to be the same descent: it ended unseen
                    # (KJFK 2026-11-20 N69F: 9 minutes, then low over the runway)
                    close(*lost_outcome(tg, prev, lost_ft, ep["rwy"], (angles or {}).get(ep["rwy"])), ts + prev[0])
                    ep = None
                else:
                    # a short gap on the way down: go on, but if it spans the
                    # threshold low, the touchdown zone went unseen
                    rw = tg.runway_of(ep["rwy"])
                    if end_frame(tg, prev, rw, ep["rwy"])[0] > 0 >= end_frame(tg, p, rw, ep["rwy"])[0] \
                            and lost_ft <= tg.GATE_ARR_ALT_FT:
                        ep["unseen_td"] = True
            if ep is not None and ep.get("climbed") is None:
                if ground:
                    ep.setdefault("ground_t", t)
                    if gs is not None and gs < tg.GA_MIN_GS_KT:
                        close("landed", "ground", ep["ground_t"])
                        ep = None
                else:
                    if ft <= ep["low_ft"]:
                        band = in_band(tg, p, ft, angles)
                        km = next((k for e, k in band if e == ep["rwy"]), ep["low_km"])
                        ep.update(low_ft=ft, low_t=t, low_km=km, gs=gs)
                    # a climb from the lowest point: DEP_CONFIRM_FT within
                    # DEP_CONFIRM_S near the runway (as a gate departure), or
                    # MA_CLIMB_FT within MA_WITHIN_S (as a missed approach)
                    up, since = ft - ep["low_ft"], t - ep["low_t"]
                    near = ep["low_ft"] <= tg.GATE_ARR_ALT_FT and ep["low_km"] <= gate_km(tg, ep["rwy"])
                    if ep["low_ft"] <= tg.MA_MAX_FT and (
                            (near and up >= tg.DEP_CONFIRM_FT and since <= tg.DEP_CONFIRM_S)
                            or (up >= tg.MA_CLIMB_FT and since <= tg.MA_WITHIN_S)):
                        if ep.get("ground_t"):
                            kind, why = "touch_and_go", "ground_then_climb"
                        elif ep.get("unseen_td"):
                            kind, why = "ga_or_tg", "unseen_over_runway"
                        else:
                            kind, why = "go_around", "seen_climb"
                        ep.update(outcome=kind, reason=why, t=t, final_t=t, climbed=t)
                    elif ep["low_km"] <= 0 and ft <= tg.GATE_ARR_ALT_FT and gs is not None \
                            and gs < tg.GA_MIN_GS_KT:
                        # over the runway and too slow to fly: down, whatever
                        # the altitude says
                        close("landed", "slow_past_threshold", t)
                        ep = None
                    elif ep["low_km"] <= 0 and t - ep["low_t"] > look_s:
                        close("left", "no_climb_past_threshold", ep["low_t"])
                        ep = None
                    elif ep["low_km"] > 0:
                        # on the approach side: still in the band? Once over
                        # the runway, an episode waits for the climb or the ground
                        band = in_band(tg, p, ft, angles)
                        if any(e == ep["rwy"] for e, _ in band):
                            ep.pop("out_since", None)
                        elif band and parallel(tg, ep["rwy"], band[0][0]):
                            # on a parallel runway end's final: follow it
                            ep["rwy"], ep["low_km"] = band[0][0], band[0][1]
                            ep.pop("out_since", None)
                        else:
                            ep["out_since"] = ep.get("out_since") or t
                            if t - ep["out_since"] >= LEAVE_S:
                                close("left", "out_of_band", ep["out_since"])
                                ep = None
        elif ep is not None:
            # climbed away: owned until released
            if (not ground and ft >= tg.GATE_DEP_ALT_FT) or t - ep["climbed"] >= RELEASE_S:
                ep["release"] = t
                out.append(ep)
                ep = None

        # a new episode: a run of band points coming down OPEN_DESCENT_FT
        if ep is None or ep.get("climbed") is not None:
            band = [] if ground else in_band(tg, p, ft, angles)
            if band and (run is None or gap or run["rwy"] not in [e for e, _ in band]):
                run = {"rwy": band[0][0], "start": t, "top": ft, "km": band[0][1]}
            elif not band:
                run = None
            km_here = next((k for e, k in band if run is not None and e == run["rwy"]), -1.0)
            rate = p[7] if len(p) > 7 and _num(p[7]) else (p[11] if len(p) > 11 and _num(p[11]) else None)
            # come down OPEN_DESCENT_FT in the band, or in the last
            # MA_DESCENT_S before it (a curved or offset approach joins the
            # band late: RJTT 22)
            top = max([run["top"]] + [f for _, f in recent]) if run is not None else None
            coming_down = run is not None and km_here > 0 and (
                top - ft >= OPEN_DESCENT_FT
                or (ft <= tg.GATE_ARR_ALT_FT and rate is not None and rate <= -tg.RATE_FPM))
            if coming_down and cat in tg.GA_EXCLUDE_CATEGORIES:
                coming_down = False
            if coming_down and (ep is None or run["start"] > ep["climbed"]):
                if ep is not None:          # a new final ends the climbed-away one
                    ep["release"] = t
                    out.append(ep)
                km = next(k for e, k in band if e == run["rwy"])
                ep = {"hex": hx, "flight": flight, "category": cat, "rwy": run["rwy"], "start": run["start"],
                      "low_ft": ft, "low_t": t, "low_km": km, "gs": gs}
                run = None
        prev = p
        i += 1

    if ep is not None:
        if ep.get("climbed") is not None:
            ep["release"] = ts + prev[0]
            out.append(ep)
        elif now is not None and now - (ts + prev[0]) >= look_s and prev[3] != "ground":
            close(*lost_outcome(tg, prev, prev[3] + off, ep["rwy"], (angles or {}).get(ep["rwy"])), ts + prev[0])
        else:
            # the points stop near the end of the data: the aircraft may still
            # be heard (live) or go on in the next day's file
            close("open", "trace_ends", ts + prev[0])
    for e in out:
        e["flight"] = e["flight"] or flight
        for k in ("climbed", "out_since", "ground_t", "unseen_td"):
            e.pop(k, None)
    return out


def parallel(tg, a, b):
    """True for two runway ends landed on in the same direction (within 10 degrees)."""
    def hdg(end):
        rw = tg.runway_of(end)
        return rw["true_track"] if end == rw["ends"][0] else rw["true_track"] + 180.0
    return a != b and tg._angdiff(hdg(a), hdg(b)) <= 10.0


def lost_outcome(tg, p, ft, rwy, deg=None):
    """(outcome, reason) of an episode whose aircraft was last seen at point
    p (ft above the airport) and not again within LOOK_S: landed when it was
    lost inside the runway end's arrival gate (gate_km before the threshold
    or nearer, GATE_ARR_ALT_FT or lower: where the current detection counts
    an arrival); left when it was lost before it (reception lost on the
    final, not a landing) or far below the glide path (coming down
    somewhere else, e.g. a helicopter to a heliport under the final)."""
    rw = tg.runway_of(rwy)
    km = end_frame(tg, p, rw, rwy)[0]
    if ft < glide_ft(km, deg) - LOST_BELOW_FT:
        return "left", "lost_below_path"
    if km > gate_km(tg, rwy) or ft > tg.GATE_ARR_ALT_FT:
        return "left", "lost_before_gate"
    return "landed", "lost_low"


def owned(eps, t):
    """True if time t falls inside an episode (start .. release)."""
    return any(e["start"] <= t <= e["release"] for e in eps)


def go_arounds(tg, eps):
    """The episodes a go-around list shows: go-arounds, touch-and-goes and
    the ones this receiver cannot tell apart, of aircraft that can go around
    (toganomon's _ga_capable: not too slow, not a rotorcraft)."""
    return [e for e in eps if e["outcome"] in ("go_around", "touch_and_go", "ga_or_tg")
            and tg._ga_capable([None] * 5 + [e.get("gs"), e.get("category")])]


DECIDED = ("landed", "go_around", "touch_and_go", "ga_or_tg", "left")


def key(e):
    """An episode's key for a live run that recomputes from the recent
    trace: (hex, runway end, when it was decided). Its start is no key: it
    goes back to where the aircraft entered the band, which a window that
    begins later cuts off. Only decided episodes have one."""
    return (e["hex"], e["rwy"], round(e["t"])) if e["outcome"] in DECIDED else None


def window_doc(doc, now, window_s):
    """doc with only the points of the last window_s before now: what a
    stateless live run sees (the same trace, cut where the window begins)."""
    ts = doc.get("timestamp")
    tr = doc.get("trace")
    if not isinstance(ts, (int, float)) or not isinstance(tr, list):
        return None
    pts = [p for p in tr if isinstance(p, list) and p and isinstance(p[0], (int, float))
           and now - window_s <= ts + p[0] <= now]
    return dict(doc, trace=pts) if pts else None


# ---------- after a go-around: how the aircraft's next final ended ----------
#
# A go-around (or touch-and-go, or one this receiver cannot tell apart) has
# no outcome of its own: what happened next is the aircraft's next final.
# Each decided episode that comes within AFTER_S of a go-around of the same
# aircraft names it in "after" (its key string). A left final passes the
# link on (the aircraft broke off and may come round again); a landing or
# another go-around takes it (a second go-around starts the next link).

GA_KINDS = ("go_around", "touch_and_go", "ga_or_tg")
AFTER_S = 3600              # a next final this long after the go-around is not its outcome


KEY_MATCH_S = 2.0           # a decided episode this near in time to an emitted one of the
                            # same aircraft and runway end is that one: the same point's
                            # time differs by milliseconds between trace_full and the
                            # trace_recent joined to it, and round() may then cross a second


def emitted_as(emitted, k, t):
    """The key string under which the decided episode k (key(e)) with
    decision time t was emitted before, or None. Keys are compared by
    aircraft and runway end, times within KEY_MATCH_S: a recomputation
    does not always land on the same rounded second."""
    ks = "%s|%s|%d" % k
    if ks in emitted:
        return ks
    head = "%s|%s|" % k[:2]
    for old, ot in emitted.items():
        if old.startswith(head) and isinstance(ot, (int, float)) and abs(ot - t) <= KEY_MATCH_S:
            return old
    return None


def key_str(e):
    k = key(e)
    return None if k is None else "%s|%s|%d" % k


def link_after(eps, last_ga=None, now=None):
    """Set "after" on the episodes (decided ones, oldest first by "t") that
    follow a go-around of the same aircraft. last_ga: hex -> [key string,
    decision time] of the last go-around not followed yet, carried between
    calls when live (updated here; entries older than AFTER_S before now
    dropped). Returns eps."""
    last_ga = {} if last_ga is None else last_ga
    for e in sorted(eps, key=lambda x: x["t"]):
        ks = key_str(e)
        if ks is None:
            continue
        prev = last_ga.get(e["hex"])
        if prev and e["t"] > prev[1] and e["t"] - prev[1] <= AFTER_S:
            e["after"] = prev[0]
        if e["outcome"] in GA_KINDS:
            last_ga[e["hex"]] = [ks, e["t"]]
        elif e["outcome"] == "landed":
            last_ga.pop(e["hex"], None)
    if now is not None:
        for hx in [h for h, v in last_ga.items() if not isinstance(v, list) or now - v[1] > AFTER_S]:
            del last_ga[hx]
    return eps


def gate_time(tg, doc, e, off):
    """When episode e was first counted as an arrival in its runway end's
    gate by the current detection's own test (classify_point: the gate,
    its height, the track and the descent), inside the episode: the
    current detection's arrival time, kept as "gate_t" beside the
    episode's own times. None when it never was (a go-around given up
    before the gate: the current detection's missed approach)."""
    ts = doc.get("timestamp")
    if not _num(ts):
        return None
    for p in tg.fill_tracks(doc.get("trace")):
        if not (isinstance(p, list) and p and _num(p[0])) or tg.is_mlat(p):
            continue
        t = ts + p[0]
        if t < e["start"] - 5:
            continue
        if t > e["t"] + 1:
            break
        hit = tg.classify_point(p, off)
        if hit and hit[0] == "arr" and hit[1] == e["rwy"]:
            return t
    return None


def shadow_run(tg, docs, off, now, emitted, window_s=1800, look_s=LOOK_S, last_ga=None, glide=None,
               opens=None):
    """One live run in shadow mode: the episodes of each doc (hex -> trace
    doc) in the last window_s, recomputed from scratch, and the decided
    ones not emitted before (emitted: key string -> decision time, updated
    here; entries older than 2 * window_s dropped). Returns the new
    records, oldest first: the episode's fields plus "key", "look_s" and,
    after a go-around of the same aircraft, "after" (see link_after;
    last_ga carries the go-arounds between runs). glide: runway end ->
    {"deg", "src"} (drift_angles); each record says the angle its end was
    judged with ("glide_deg", "glide_src": fixed, drift or default) and a
    long final that landed its own measured angle ("approach_deg"), and
    "gate_t" (gate_time). opens: a list the episodes still open are added
    to (the same fields, no key), for finals_doc."""
    glide = glide or {}
    angles = {end: g["deg"] for end, g in glide.items()}
    out = []
    for hx in sorted(docs):
        sub = window_doc(docs[hx], now, window_s)
        if sub is None:
            continue
        for e in episodes(tg, sub, off, now=now, look_s=look_s, angles=angles):
            k = key(e)
            if k is None:
                if opens is not None and e.get("outcome") == "open":
                    g = glide.get(e["rwy"]) or {"deg": GLIDE_DEFAULT_DEG, "src": "default"}
                    opens.append(dict({f: v for f, v in e.items() if not f.startswith("_")}, look_s=look_s,
                                      glide_deg=g["deg"], glide_src=g["src"], gate_t=gate_time(tg, sub, e, off)))
                continue
            if emitted_as(emitted, k, e["t"]) is not None:
                continue
            ks = "%s|%s|%d" % k
            emitted[ks] = e["t"]
            g = glide.get(e["rwy"]) or {"deg": GLIDE_DEFAULT_DEG, "src": "default"}
            r = dict({f: v for f, v in e.items() if not f.startswith("_")}, key=ks, look_s=look_s,
                     glide_deg=g["deg"], glide_src=g["src"])
            a = approach_angle(tg, sub, e, off)
            if a is not None:
                r["approach_deg"] = round(a, 3)
            r["gate_t"] = gate_time(tg, sub, e, off)
            out.append(r)
    for ks in [ks for ks, t in emitted.items() if not isinstance(t, (int, float)) or t < now - 2 * window_s]:
        del emitted[ks]
    out.sort(key=lambda r: r["t"])
    return link_after(out, {} if last_ga is None else last_ga, now)


# ---------- the glide angle of each runway end, learned like ntpd's drift ----------
#
# Every end starts at GLIDE_DEFAULT_DEG. Each long final that landed (in the
# band from DRIFT_LONG_KM or further out) gives the angle of its heights
# DRIFT_AT_KM before the threshold (the median of the three; further out
# the aircraft are often still level, below the glide slope). Once a day
# (UTC) an end with DRIFT_MIN_N of them in the last DRIFT_DAYS takes their
# median, held within DRIFT_RANGE_DEG; a value set by hand (glide_deg)
# always wins. Replays: RJTT 16L went from 3.0 to 3.42 (published 3.45),
# RJFF stayed within 2.88-3.00.

GLIDE_DEFAULT_DEG = 3.0
DRIFT_LONG_KM = 10.0
DRIFT_AT_KM = (3.0, 6.0, 9.0)
DRIFT_MIN_N = 30
DRIFT_DAYS = 7
DRIFT_RANGE_DEG = (2.5, 3.8)    # 3.8: the band still holds the default path (+800 ft) out to 15 km
DRIFT_LOG_DEG = 0.1
DRIFT_SLEW_DEG = 0.1        # the angle in use moves at most this far a day (like ntpd's slew)
DRIFT_PANIC_DEG = 0.4       # once settled, a median this far from where it settled is not followed             # a change this big is logged


def approach_angle(tg, doc, e, off):
    """The glide angle (degrees) of a landed episode e of trace doc, from its
    heights DRIFT_AT_KM before the threshold, or None when it is no long
    final (first band point nearer than DRIFT_LONG_KM) or a height is missing."""
    if e.get("outcome") != "landed":
        return None
    ts, rw = doc.get("timestamp"), tg.runway_of(e["rwy"])
    if not _num(ts) or rw is None:
        return None
    seg = [(end_frame(tg, p, rw, e["rwy"])[0], p[3] + off) for p in doc.get("trace") or []
           if isinstance(p, list) and len(p) > 5 and _num(p[0]) and _num(p[1]) and _num(p[2])
           and _num(p[3]) and not tg.is_mlat(p) and e["start"] - 5 <= ts + p[0] <= e["t"] + 1]
    if not seg or seg[0][0] < DRIFT_LONG_KM:
        return None
    out = []
    for k in DRIFT_AT_KM:
        for (a, ha), (b, hb) in zip(seg, seg[1:]):
            if a >= k >= b and a != b:
                h = ha + (hb - ha) * (a - k) / (a - b)
                out.append(math.degrees(math.atan((h - TCH_FT) / (k * FT_PER_KM))))
                break
    return statistics.median(out) if len(out) == len(DRIFT_AT_KM) else None


def drift_add(drift, end, t, deg):
    """Note one long final's angle for runway end `end` at time t (once:
    a rebuilt day adds the finals it already noted again)."""
    s = drift.setdefault("samples", {}).setdefault(end, [])
    if not any(isinstance(x, list) and x and x[0] == round(t) for x in s):
        s.append([round(t), round(deg, 3)])


def drift_angles(drift, now, fixed=None):
    """-> ({runway end: {"deg", "src" ("fixed", "drift", "default"), "n"}},
    [log lines]). Once per UTC day (drift["day"]) the samples older than
    DRIFT_DAYS are dropped and each end with DRIFT_MIN_N left takes their
    median, held within DRIFT_RANGE_DEG; between days the angles stay.
    The angle in use moves towards that median at most DRIFT_SLEW_DEG a
    day. Once it has reached it, the angle it settled at is kept
    (drift["settled"]): a median DRIFT_PANIC_DEG or more from that is not
    followed but warned about every day (a runway's glide path does not
    move; heights that do are the receiver or the QNH correction), and
    followed again when it comes back. A slow change is caught as well as
    a sudden one, since the settled angle does not follow it. To move a
    settled end for good, set it in glide_deg or remove its samples from
    the drift file. fixed: runway end -> degrees set by hand."""
    fixed = fixed or {}
    logs = []
    day = int(now // 86400)
    if drift.get("day") != day:
        drift["day"] = day
        lo, hi = DRIFT_RANGE_DEG
        samples = drift.setdefault("samples", {})
        used = drift.setdefault("deg", {})
        settled = drift.setdefault("settled", {})
        for end in list(samples):
            v = [s for s in samples[end] if isinstance(s, list) and len(s) == 2 and now - s[0] <= DRIFT_DAYS * 86400]
            samples[end] = v
            if len(v) < DRIFT_MIN_N:
                continue
            med = statistics.median(a for _, a in v)
            target = min(hi, max(lo, med))
            old = used.get(end, GLIDE_DEFAULT_DEG)
            if target != med:
                logs.append(f"glide drift: runway {end} measures {med:.2f} deg, outside {lo}-{hi}: "
                            f"held at {target:.2f}; check this end's approach ([finals] glide_deg)")
            anchor = settled.get(end)
            if isinstance(anchor, (int, float)) and not isinstance(anchor, bool) \
                    and abs(target - anchor) >= DRIFT_PANIC_DEG:
                logs.append(f"glide drift: runway {end} measures {med:.2f} deg, {abs(target - anchor):.2f} from "
                            f"{anchor:.2f} where it settled: not followed; check the receiver and the QNH correction")
                continue
            deg = old + max(-DRIFT_SLEW_DEG, min(DRIFT_SLEW_DEG, target - old))
            if abs(target - deg) < 1e-9 and not isinstance(anchor, (int, float)):
                settled[end] = round(deg, 3)
            used[end] = round(deg, 3)
            # a log line each time the angle has moved DRIFT_LOG_DEG since the last one
            moved = drift.setdefault("logged", {})
            if abs(deg - moved.get(end, GLIDE_DEFAULT_DEG)) >= DRIFT_LOG_DEG - 1e-9:
                logs.append(f"glide drift: runway {end} {moved.get(end, GLIDE_DEFAULT_DEG):.2f} -> {deg:.2f} deg "
                            f"(median {med:.2f} of {len(v)} long finals in {DRIFT_DAYS} days)")
                moved[end] = round(deg, 3)
    out = {}
    for end, deg in drift.get("deg", {}).items():
        out[end] = {"deg": deg, "src": "drift", "n": len(drift.get("samples", {}).get(end, []))}
    for end, deg in fixed.items():
        out[end] = {"deg": deg, "src": "fixed", "n": 0}
    return out, logs


# ---------- finals.json: the last day's finals, the one source for the lists ----------

FINALS_SCHEMA = 2
FINALS_KEEP_S = 86400


def finals_doc(prev, new, opens, now, keep_s=FINALS_KEEP_S):
    """The finals.json document: the decided episodes of the last keep_s
    (prev's, then the new records, one per key) and the ones still open
    (opens, as this run sees them), oldest first, each with "final" (false
    while a landing by loss waits for final_t, and for open ones), "next"
    (the episode whose "after" names it), "series" (the key of the first
    go-around of its chain) and "series_n" (its place in the chain); a
    go-around with no next yet has "next": null."""
    rows = {}
    for r in (prev or {}).get("finals", []) if isinstance(prev, dict) else []:
        if isinstance(r, dict) and r.get("key") and _num(r.get("t")) and now - r["t"] <= keep_s:
            rows[r["key"]] = r
    for r in new:
        rows[r["key"]] = dict(r)
    decided = sorted(rows.values(), key=lambda r: r["t"])
    by_key = {r["key"]: r for r in decided}
    for r in decided:
        r.pop("next", None)
        r["final"] = not (_num(r.get("final_t")) and r["final_t"] > now)
    for r in decided:
        prev_ga = by_key.get(r.get("after"))
        # a go-around's next final: the first after it that is not left
        # (a left final passes the link on, see link_after)
        if prev_ga is not None and r["outcome"] != "left" and "next" not in prev_ga:
            prev_ga["next"] = r["key"]
        if r["outcome"] in GA_KINDS:
            head = by_key.get(r.get("after"))
            if head is not None and head["outcome"] in GA_KINDS:
                r["series"], r["series_n"] = head.get("series", head["key"]), head.get("series_n", 1) + 1
            else:
                r["series"], r["series_n"] = r["key"], 1
    for r in decided:
        if r["outcome"] in GA_KINDS:
            r.setdefault("next", None)
    still = [dict(o, final=False) for o in opens]
    return {"schema": FINALS_SCHEMA, "now": now, "window_s": keep_s,
            "finals": decided + sorted(still, key=lambda r: r["t"])}


# ---------- the go-around and movement lists, made from finals.json ----------
#
# The lists the console and other readers know (go-arounds.json and
# movements.json, schema 2), made from finals.json: the same fields as the
# current detection's, and the new ones beside them. Departures and the
# aircraft seen only by MLAT are no finals: their rows come from the
# current movements as they are (src "mlat" is not judged).

LIST_MATCH_S = 300      # a current go-around of the same aircraft this near is the same one


def ga_outcome(r, by_key, now):
    """The current detection's outcome words for go-around record r, from
    its next final: landed, again (another go-around), not_landed (no next
    final within AFTER_S: it went elsewhere) or pending."""
    nxt = by_key.get(r.get("next"))
    if nxt is not None:
        return {"status": "landed" if nxt["outcome"] == "landed" else "again", "t": nxt["t"], "rwy": nxt["rwy"]}
    if now - r["t"] > AFTER_S:
        return {"status": "not_landed", "within_s": AFTER_S}
    return {"status": "pending"}


HISTORY_FIELDS = ("kind", "reason", "low_ft", "low_km", "key", "series", "series_n", "glide_deg", "glide_src")


def history_entry(r):
    """The go-around history's fields of finals go-around r (the wind and
    QNH are added by the caller, the outcome and the track later)."""
    gate = r.get("gate_t")
    e = {"id": f"{r['hex']}-{int(r['t'])}", "t": r["t"], "arr_t": gate, "hex": r["hex"], "flight": r.get("flight"),
         "rwy": r["rwy"], "climb_after_s": round(r["t"] - gate) if _num(gate) else None,
         "gs": r.get("gs"), "category": r.get("category"),
         # given up before the gate (never counted there): a missed approach
         "missed": {"low_ft": r.get("low_ft"), "km": r.get("low_km")} if gate is None else None}
    e.update({"kind": r["outcome"]}, **{f: r.get(f) for f in HISTORY_FIELDS if f != "kind"})
    return e


def event_row(tg, m, frames):
    """One recorded gate pass (a state "movements" entry: [t, kind, rwy,
    hex, flight, gs, category, ...]) as a movements.json row, with the
    registration and type from frames (hex -> [reg, type])."""
    t, kind, rwy, hx = m[:4]
    flight, gs, cat = (list(m[4:7]) + [None] * 3)[:3]
    reg, typ = ((frames or {}).get(hx) or [None, None])[:2]
    return {"t": t, "kind": kind, "rwy": rwy, "hex": hx, "flight": flight, "gs": gs, "category": cat,
            "reg": reg, "type": typ, "ga": None, "src": tg.move_src(m)}


def events(tg, rows, moves, frames, now, keep_s=FINALS_KEEP_S):
    """The last keep_s of movements, newest first, made from the finals
    (rows: finals.json's "finals") and the recorded gate passes (moves: the
    state's "movements", frames: its "airframes"): a landed final is an
    arrival, a go-around (or touch-and-go) one "ga" row; a departure is
    taken from the gate passes when no final owns its time (a go-around's
    climb is part of its final), and MLAT arrivals and departures as they
    are (MLAT is never judged). A final still open past the gate is an
    arrival at its gate time with "decided" false, as the gate passes would
    count it; once it ends it is a landing or a go-around."""
    out = []
    for r in rows:
        if not _num(r.get("t")) or now - r["t"] > keep_s:
            continue
        reg, typ = ((frames or {}).get(r["hex"]) or [None, None])[:2]
        if r["outcome"] == "landed":
            out.append({"t": r["t"], "kind": "arr", "rwy": r["rwy"], "hex": r["hex"], "flight": r.get("flight"),
                        "gs": r.get("gs"), "category": r.get("category"), "reg": reg, "type": typ, "ga": None,
                        "src": "adsb", "gate_t": r.get("gate_t"), "decided": bool(r.get("final")),
                        "reason": r.get("reason")})
        elif r["outcome"] == "open" and _num(r.get("gate_t")):
            # past the gate, not decided yet: an arrival for now ("decided"
            # false), as the gate passes count it; it becomes a landing or
            # a go-around when the final ends
            out.append({"t": r["gate_t"], "kind": "arr", "rwy": r["rwy"], "hex": r["hex"], "flight": r.get("flight"),
                        "gs": r.get("gs"), "category": r.get("category"), "reg": reg, "type": typ, "ga": None,
                        "src": "adsb", "gate_t": r["gate_t"], "decided": False, "reason": "open"})
        elif r["outcome"] in GA_KINDS:
            out.append({"t": r["t"], "kind": "ga", "rwy": r["rwy"], "hex": r["hex"], "flight": r.get("flight"),
                        "gs": r.get("gs"), "category": r.get("category"), "reg": reg, "type": typ,
                        "ga": f"{r['hex']}-{int(r['t'])}", "final": r.get("gate_t") is None, "src": "adsb",
                        "key": r.get("key")})
    owned_by = {}
    for r in rows:
        if _num(r.get("start")):
            owned_by.setdefault(r["hex"], []).append((r["start"], r.get("release", r["t"])))
    for m in moves or []:
        if not (isinstance(m, list) and len(m) >= 4 and _num(m[0])) or now - m[0] > keep_s:
            continue
        mlat = tg.move_src(m) == "mlat" and m[1] in ("arr", "dep")
        dep = m[1] == "dep" and tg.move_src(m) != "mlat" \
            and not any(a <= m[0] <= b for a, b in owned_by.get(m[3], []))
        if mlat or dep:
            out.append(event_row(tg, m, frames))
    out.sort(key=lambda e: e["t"], reverse=True)
    return out


def lists_from(tg, fdoc, moves, frames, cur_gas, now, keep_s=FINALS_KEEP_S):
    """(go-arounds doc, movements doc) made from finals.json document fdoc
    and the state's gate passes and airframes (see events); cur_gas: the
    current go-arounds.json document (the go-arounds' wind, QNH and the
    airport and links are still taken from it)."""
    rows = [r for r in (fdoc or {}).get("finals", []) if isinstance(r, dict) and _num(r.get("t"))]
    by_key = {r["key"]: r for r in rows if r.get("key")}
    cgas = [g for g in (cur_gas or {}).get("go_arounds", []) if isinstance(g, dict) and _num(g.get("t"))]
    moves_out = events(tg, rows, moves, frames, now, keep_s)
    gas = []
    for r in rows:
        if now - r["t"] > keep_s or r["outcome"] not in GA_KINDS:
            continue
        reg, typ = ((frames or {}).get(r["hex"]) or [None, None])[:2]
        gid = f"{r['hex']}-{int(r['t'])}"
        # missed: given up before the gate (never counted there), as now
        missed = {"low_ft": r.get("low_ft"), "km": r.get("low_km")} if r.get("gate_t") is None else None
        cur = next((g for g in cgas if g.get("hex") == r["hex"] and abs(g["t"] - r["t"]) <= LIST_MATCH_S), {})
        out = ga_outcome(r, by_key, now)
        gas.append({"id": gid, "t": r["t"], "arr_t": r.get("gate_t"), "hex": r["hex"], "flight": r.get("flight"),
                    "reg": reg, "type": typ, "rwy": r["rwy"],
                    "climb_after_s": round(r["t"] - r["gate_t"]) if _num(r.get("gate_t")) else None,
                    "wind": cur.get("wind"), "wind_rwy": cur.get("wind_rwy"), "qnh": cur.get("qnh"),
                    "gs": r.get("gs"), "category": r.get("category"), "missed": missed, "outcome": out,
                    "done": out["status"] != "pending",
                    "kind": r["outcome"], "reason": r.get("reason"), "low_ft": r.get("low_ft"),
                    "low_km": r.get("low_km"), "key": r.get("key"), "series": r.get("series"),
                    "series_n": r.get("series_n"), "glide_deg": r.get("glide_deg"), "glide_src": r.get("glide_src")})
    moves = moves_out
    moves.sort(key=lambda m: m["t"], reverse=True)
    gas.sort(key=lambda g: g["t"], reverse=True)
    ga_doc = {"schema": FINALS_SCHEMA, "now": now, "go_arounds": gas}
    for k in ("airport", "links"):
        if isinstance(cur_gas, dict) and k in cur_gas:
            ga_doc[k] = cur_gas[k]
    return ga_doc, {"schema": FINALS_SCHEMA, "now": now, "window_s": keep_s, "movements": moves}

