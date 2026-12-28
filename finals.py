"""Final-outcome prototype, stage 1: how far down the receiver sees an
arrival on each runway end (feat/final-outcome; not used by toganomon.py).

The go-around redesign decides each final by how it ends (landed, went
around, touch-and-go, lost low). At most receivers a landing leaves no
ground point: the aircraft drops out of sight a little before the
threshold, and how low that is depends on the receiver and the runway end
(RJFF from a home receiver: about 170 ft, 0.8 km before the threshold; from
other feeders: about 440 ft, 2.4 km). So the floor is measured from the
ordinary arrivals instead of fixed, with guard rails: a floor outside
FLOOR_RANGE_FT or one that moves by more than DRIFT_FT is reported, not
used.

Every function takes the configured toganomon module as tg (its runway
geometry); nothing here reads files or keeps state. Output is counts and
percentiles only, never positions.
"""

GAP_S = 60                  # no point for this long: the aircraft is lost
LOOK_S = 600                # still airborne this long after the arrival: neither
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


def arrival_end(tg, doc, t, rwy, off, gap_s=GAP_S, look_s=LOOK_S):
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
