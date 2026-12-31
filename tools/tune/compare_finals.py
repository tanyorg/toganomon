#!/usr/bin/env python3
"""Final-outcome prototype, stage 2 (feat/final-outcome): replay recorded
traces with toganomon's current detection and with finals.py's episodes,
side by side, and list where they differ. For a person to judge: a
difference is not a failure.

    tools/tune/compare_finals.py RJFF --data DIR [--data DIR ...] --metar F [--metar F ...]
        [--cases tools/tune/cases.jsonl --source NAME=DIR ...] [--save FILE]

DIR holds days as regress.py reads them (DIR/YYYY/MM/DD/traces, DIR/YYYY/MM/DD,
DIR/YYYY.MM.DD). Per day: the arrivals (current: gate arrivals less the
go-arounds'; new: landed episodes) and departures (current: gate
departures less the go-arounds'; new: the current gate departures outside
the episodes) per runway end (current/new; "open": episodes still undecided where the
day's data ends, mostly landings in its last LOOK_S), and the go-arounds only one side has or
that differ in kind. With --cases, the known cases are also checked
against the new episodes (as regress.py checks the current detection).
Prints callsigns, hex, times and runway ends only: never positions.
"""
import argparse
import collections
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import tune_airport as tune  # noqa: E402
import regress  # noqa: E402
import finals  # noqa: E402
import common  # noqa: E402
import legacy012  # noqa: E402

MATCH_S = 300       # a go-around of the same aircraft this close in time is the same one


def hhmm(t):
    return time.strftime("%H:%MZ", time.gmtime(t))


def offset(tg, series, t0, t1):
    q = tune.qnh_at(series, (t0 + t1) / 2) if series else None
    return tg.airport.qnh_offset_ft(q) - tg.airport.ELEVATION_FT


def replay_day(tg, path, series):
    """-> {"current": {"moves", "go_arounds"}, "new": {"episodes", "deps"}}"""
    docs = tune.load_docs(tg, tune.trace_files(path))
    missed = []
    moves = tune.replay(tg, docs, series, missed)
    gas = legacy012.find_go_arounds(tg, moves, missed)
    eps_by_hex = {}
    end = max((t1 for _, _, t1 in docs), default=None)     # where the day's data ends
    for doc, t0, t1 in docs:
        eps_by_hex[doc["icao"]] = finals.episodes(doc, offset(tg, series, t0, t1), now=end)
    deps = [m for m in moves if m[1] == "dep" and common.move_src(m) != "mlat"
            and not finals.owned(eps_by_hex.get(m[3], []), m[0])]
    eps = sorted((e for es in eps_by_hex.values() for e in es), key=lambda e: e["t"])
    return {"current": {"moves": moves, "go_arounds": gas}, "new": {"episodes": eps, "deps": deps}}


def counts(tg, day):
    cur, new = day["current"], day["new"]
    ga_keys = legacy012.ga_movement_keys(tg, cur["go_arounds"], cur["moves"])
    c = collections.defaultdict(lambda: {"arr": [0, 0], "dep": [0, 0], "open": 0})
    for m in cur["moves"]:
        if common.move_src(m) == "mlat" or (m[3], m[1], m[0]) in ga_keys:
            continue
        c[m[2]][m[1]][0] += 1
    for e in new["episodes"]:
        if e["outcome"] == "landed":
            c[e["rwy"]]["arr"][1] += 1
        elif e["outcome"] == "open":
            c[e["rwy"]]["open"] += 1        # undecided at the end of the day's data
    for m in new["deps"]:
        c[m[2]]["dep"][1] += 1
    return dict(c)


def ga_diff(tg, day):
    """[(kind of difference, text)]: go-arounds only one side has, or both
    with a different runway end."""
    cur = day["current"]["go_arounds"]
    new = finals.go_arounds(day["new"]["episodes"])
    out, used = [], set()
    for g in cur:
        who = f"{g.get('flight') or '-'} {g['hex']}"
        kind = "missed" if g.get("missed") else "pair"
        m = [e for e in new if e["hex"] == g["hex"] and abs(e["t"] - g["t"]) <= MATCH_S and id(e) not in used]
        if not m:
            out.append(("current only", f"{hhmm(g['t'])} {who} RWY{g['rwy']} {kind}"))
            continue
        e = min(m, key=lambda e: abs(e["t"] - g["t"]))
        used.add(id(e))
        if e["rwy"] != g["rwy"]:
            out.append(("runway differs", f"{hhmm(g['t'])} {who} RWY{g['rwy']} -> RWY{e['rwy']} {e['outcome']}"))
    for e in new:
        if id(e) not in used:
            out.append(("new only", f"{hhmm(e['t'])} {e.get('flight') or '-'} {e['hex']} RWY{e['rwy']} "
                                    f"{e['outcome']} ({e['reason']}, lowest {round(e['low_ft'])} ft "
                                    f"{e['low_km']:.1f} km before)"))
    return out


def check_case(tg, case, eps):
    """regress.check for the new episodes."""
    gas = [{"t": e["t"], "hex": e["hex"], "rwy": e["rwy"], "flight": e.get("flight"),
            "missed": e["low_km"] > 0 and e["low_ft"] > tg.gates.GATE_ARR_ALT_FT}
           for e in finals.go_arounds(eps)]
    c = dict(case)
    c.pop("kind", None)     # pair / missed is the current design's split
    return regress.check(c, gas)


def days_under(root):
    out = {}
    for p in glob.glob(os.path.join(root, "**", "traces"), recursive=True) + \
            glob.glob(os.path.join(root, "[0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9]")):
        parts = p.rstrip("/").split(os.sep)
        if parts[-1] == "traces" and "." in parts[-2]:     # DIR/YYYY.MM.DD/traces
            day = parts[-2].replace(".", "-")
        elif parts[-1] == "traces":                         # DIR/YYYY/MM/DD/traces
            day = "-".join(parts[-4:-1])
        else:
            day = parts[-1].replace(".", "-")
        out.setdefault(day, p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compare toganomon's detection with finals.py's episodes.")
    ap.add_argument("icao")
    ap.add_argument("--data", action="append", default=[], help="a directory of days to replay")
    ap.add_argument("--metar", action="append", default=[], help="METAR archive(s) for the QNH correction")
    ap.add_argument("--day", action="append", default=[], help="only this UTC day (YYYY-MM-DD)")
    ap.add_argument("--cases", help="also check these known cases (regress.py's format)")
    ap.add_argument("--source", action="append", default=[], metavar="NAME=DIR",
                    help="where the traces of a case source are")
    ap.add_argument("--save", metavar="FILE", help="write each day's counts and differences as JSON")
    a = ap.parse_args(argv)
    tg = tune.load_toganomon()
    table = tg.load_airports()
    tune.configure(tg, a.icao, table[a.icao])
    series = regress.qnh_series(tg, [os.path.expanduser(m) for m in a.metar])
    saved, totals = {}, collections.Counter()
    for root in a.data:
        for day, path in sorted(days_under(os.path.expanduser(root)).items()):
            if a.day and day not in a.day:
                continue
            d = replay_day(tg, path, series)
            c, diffs = counts(tg, d), ga_diff(tg, d)
            cur_n = len(d["current"]["go_arounds"])
            new_n = len(finals.go_arounds(d["new"]["episodes"]))
            outc = collections.Counter(e["outcome"] for e in d["new"]["episodes"])
            print(f"{day}: go-arounds current {cur_n} new {new_n}; "
                  + " ".join(f"{r} arr {v['arr'][0]}/{v['arr'][1]} (+{v['open']} open) dep {v['dep'][0]}/{v['dep'][1]}"
                             for r, v in sorted(c.items()))
                  + "; episodes " + " ".join(f"{k} {n}" for k, n in sorted(outc.items())))
            for kind, text in diffs:
                print(f"  {kind:14} {text}")
                totals[kind] += 1
            totals["days"] += 1
            totals["current"] += cur_n
            totals["new"] += new_n
            saved[day] = {"counts": c, "diffs": diffs, "outcomes": dict(outc)}
    print("total: " + ", ".join(f"{k} {v}" for k, v in sorted(totals.items())))
    if a.cases:
        src = dict(s.partition("=")[::2] for s in a.source)
        failed = passed = skipped = 0
        by_day = collections.defaultdict(list)
        for c in regress.read_cases(a.cases):
            if c["airport"] == a.icao:
                by_day[(c["source"], c["day"])].append(c)
        for (source, day), group in sorted(by_day.items()):
            root = src.get(source)
            path = regress.day_dir(os.path.expanduser(root), day) if root else None
            if not path:
                skipped += len(group)
                continue
            eps = replay_day(tg, path, series)["new"]["episodes"]
            for c in group:
                ok, text = check_case(tg, c, eps)
                print(f"{'PASS' if ok else 'FAIL'} {day} {text}")
                passed, failed = passed + ok, failed + (not ok)
        print(f"cases: {passed} passed, {failed} failed, {skipped} skipped")
    if a.save:
        with open(a.save, "w", encoding="utf-8") as f:
            json.dump(saved, f, indent=1, sort_keys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
