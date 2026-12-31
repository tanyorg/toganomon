#!/usr/bin/env python3
"""Measure how far down a receiver sees the arrivals on each runway end
(the receiver's floor, stage 1 of the 1.0 rework; see floor.py). Replays
recorded readsb traces with 0.12's detection (legacy012.py), leaves out MLAT arrivals and the
arrivals of go-arounds, and prints for each runway end: how the arrivals
were last seen (ground point / lost / still airborne) and the height above
the airport and the distance past the threshold where the lost ones were
lost (10th, 50th and 90th percentile), then the median floor week by week
so a change of the receiver shows (where the receiver sees the ground: the
share of ground points instead). Counts and percentiles only, never
positions.

    tools/tune/visibility.py RJFF --data ~/archive/globe-history \\
        --metar metar-2026-11.txt --metar metar-2026-12.txt [--json FILE]

--data holds days as DIR/YYYY/MM/DD/traces or DIR/YYYY.MM.DD/traces.
EXPERIMENTAL, like tune_airport.py.
"""
import argparse
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import floor  # noqa: E402
import common  # noqa: E402
import legacy012  # noqa: E402
import regress  # noqa: E402
import tune_airport as tune  # noqa: E402

WEEK_S = 7 * 86400


def days_in(root):
    return sorted({os.path.dirname(t) for t in glob.glob(os.path.join(root, "**", "traces"), recursive=True)})


def measure_day(tg, path, series):
    """[(t, runway end, arrival_end result)] of one day's ordinary arrivals."""
    docs = tune.load_docs(tg, tune.trace_files(path))
    if not docs:
        return []
    by_hex = {doc["icao"]: (doc, t0, t1) for doc, t0, t1 in docs}
    missed = []
    moves = tune.replay(tg, docs, series, missed)
    ga_arr = {(g["hex"], g.get("arr_t")) for g in legacy012.find_go_arounds(tg, moves, missed) if not g.get("missed")}
    out = []
    for m in moves:
        if m[1] != "arr" or common.move_src(m) == "mlat" or (m[3], m[0]) in ga_arr:
            continue
        doc, t0, t1 = by_hex[m[3]]
        q = tune.qnh_at(series, (t0 + t1) / 2) if series else None
        off = tg.airport.qnh_offset_ft(q) - tg.airport.ELEVATION_FT
        out.append((m[0], m[2], floor.arrival_end(doc, m[0], m[2], off)))
    return out


def fmt(v, scale=1.0):
    return "-" if v is None else f"{v * scale:.0f}"


def report(icao, rows, n_days, qnh):
    s = floor.summarize([(r, e) for _, r, e in rows])
    print(f"{icao}: {n_days} days, {len(rows)} arrivals, QNH {'yes' if qnh else 'no (pressure altitude)'}")
    print(f"  {'end':5s} {'n':>6s} {'ground':>7s} {'lost':>6s} {'air':>4s}  "
          f"{'lost ft p10/50/90':>18s}  {'m past thr p10/50/90':>21s}  usable")
    for rwy, v in s.items():
        ft = "/".join(fmt(v["ft"][p]) for p in floor.PCTS)
        km = "/".join(fmt(v["km"][p], 1000) for p in floor.PCTS)
        use = "yes" if v["usable"] else "no: " + "; ".join(v["why"])
        print(f"  {rwy:5s} {v['n']:6d} {v['ground']:7d} {v['lost']:6d} {v['airborne']:4d}  {ft:>18s}  {km:>21s}  {use}")
    if rows:
        print("  median floor (ft) by week:")
        start = min(t for t, _, _ in rows)
        weeks = {}
        for t, r, e in rows:
            weeks.setdefault(int((t - start) // WEEK_S), []).append((r, e))
        prev = None
        for w in sorted(weeks):
            ws = floor.summarize(weeks[w], min_n=1)
            day = time.strftime("%Y-%m-%d", time.gmtime(start + w * WEEK_S))
            cells = "  ".join(f"{r} ground {100 * v['ground'] / v['n']:.0f}% (n={v['n']})" if floor.sees_ground(v)
                              else f"{r} {fmt(v['ft'][50])} (n={v['lost']})" for r, v in ws.items())
            moved = floor.drift(prev, ws) if prev else []
            note = ("  MOVED: " + ", ".join(f"{r} {a:.0f}->{b:.0f}" for r, a, b in moved)) if moved else ""
            print(f"    {day}  {cells}{note}")
            prev = ws
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("icao")
    ap.add_argument("--data", required=True, help="a folder of trace days")
    ap.add_argument("--metar", action="append", default=[], help="METAR archive (repeatable)")
    ap.add_argument("--airports", help="airports.json (default: the bundled one)")
    ap.add_argument("--json", help="write the summary to this file")
    a = ap.parse_args(argv)
    tg = tune.load_toganomon()
    table = tg.load_airports(a.airports)
    if a.icao not in table:
        sys.exit(f"{a.icao}: not in the airports file")
    tune.configure(tg, a.icao, table[a.icao])
    series = regress.qnh_series(tg, [os.path.expanduser(m) for m in a.metar])
    rows, n = [], 0
    for d in days_in(os.path.expanduser(a.data)):
        got = measure_day(tg, os.path.join(d, "traces"), series)
        n += bool(got)
        rows.extend(got)
    s = report(a.icao, rows, n, bool(series))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"icao": a.icao, "days": n, "runways": s}, f, indent=1)
            f.write("\n")


if __name__ == "__main__":
    main()
