#!/usr/bin/env python3
"""Replay recorded readsb traces with toganomon's detection (finals.py:
each final decided by how it ends) and check the known cases
(tools/tune/cases.jsonl): the go-arounds that must be found and the false
ones that must stay away. Run it after every change to the detection; a
case whose traces you do not have is skipped.

    tools/tune/regress.py --data own=~/archive/globe-history \\
        --data adsblol=~/toganomon-data/adsblol --metar metar-2026-11.txt --metar metar-2026-12.txt

A case is one JSON object a line:

    {"airport": "RJFF", "time": "2026-12-03T03:39:00Z", "hex": "71c504", "flight": "ABL453",
     "expect": "go-around", "rwy": "16", "kind": "pair", "source": "own",
     "basis": "...", "note": "..."}

    expect  "go-around": a go-around of hex within MATCH_S of time (rwy and
            kind checked when given: "pair" through the arrival gate,
            "missed" given up before it); "none": no
            go-around of hex within NONE_S of time; "no-go-arounds": none
            at all on the UTC day of time (hex not used)
    source  the name of the traces it was checked with; --data NAME=DIR
            says where those are. A day is DIR/YYYY/MM/DD/traces (readsb
            globe history), DIR/YYYY/MM/DD or DIR/YYYY.MM.DD (extract_traces.py)
    basis   how the answer is known (confirmed on FlightAware, posted, ...)

--save FILE writes each replayed day's movements and go-arounds; --against
FILE compares them with an earlier --save and lists what changed (for a
person to judge: a change is not a failure). Exit 1 if a case fails.
Standard library only; reads tune_airport.py's helpers.
"""
import argparse
import calendar
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import tune_airport as tune  # noqa: E402
import finals  # noqa: E402
import common  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(HERE, "cases.jsonl")
MATCH_S = 600       # a go-around matches a case within this of its time
NONE_S = 1800       # "none": no go-around of the aircraft within this


def parse_time(s):
    return calendar.timegm(time.strptime(s.replace(".000", ""), "%Y-%m-%dT%H:%M:%SZ"))


def hhmm(t):
    return time.strftime("%H:%MZ", time.gmtime(t))


def read_cases(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for n, ln in enumerate(f, 1):
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            c = json.loads(ln)
            for k in ("airport", "time", "expect", "source"):
                if k not in c:
                    raise SystemExit(f"{path}:{n}: no {k}")
            if c["expect"] not in ("go-around", "none", "no-go-arounds"):
                raise SystemExit(f"{path}:{n}: expect must be go-around, none or no-go-arounds")
            if c["expect"] != "no-go-arounds" and not c.get("hex"):
                raise SystemExit(f"{path}:{n}: no hex")
            c["t"] = parse_time(c["time"])
            c["day"] = c["time"][:10]
            c["line"] = n
            out.append(c)
    return out


def day_dir(root, day):
    """The traces of one UTC day under root, or None."""
    y, m, d = day.split("-")
    for p in (os.path.join(root, y, m, d, "traces"), os.path.join(root, y, m, d),
              os.path.join(root, f"{y}.{m}.{d}")):
        if os.path.isdir(p):
            return p
    return None


def qnh_series(tg, paths):
    out = []
    for p in paths or []:
        out.extend(tune.qnh_series(tg, p))
    return sorted(out)


def replay_day(tg, path, series):
    """-> {"moves": [[t, kind, rwy, hex]...], "go_arounds": [...]}: the
    finals of each aircraft (finals.episodes, decided as at the end of the
    day's data); the landed ones are arrivals, the gate departures no final
    owns departures, as the live run counts them."""
    docs = tune.load_docs(tg, tune.trace_files(path))
    passes = tune.replay(tg, docs, series, [])
    end = max((t1 for _, _, t1 in docs), default=None)
    moves, gas, owned = [], [], {}
    for doc, t0, t1 in docs:
        q = tune.qnh_at(series, (t0 + t1) / 2) if series else None
        off = tg.airport.qnh_offset_ft(q) - tg.airport.ELEVATION_FT
        eps = finals.episodes(doc, off, now=end)
        owned[doc["icao"]] = eps
        moves += [[e["t"], "arr", e["rwy"], e["hex"]] for e in eps if e["outcome"] == "landed"]
        gas += [{"t": e["t"], "hex": e["hex"], "rwy": e["rwy"], "flight": e.get("flight"),
                 "missed": finals.gate_time(doc, e, off) is None} for e in finals.go_arounds(eps)]
    moves += [m[:4] for m in passes if m[1] == "dep" and common.move_src(m) != "mlat"
              and not finals.owned(owned.get(m[3], []), m[0])]
    return {"moves": sorted(moves), "go_arounds": sorted(gas, key=lambda g: g["t"]), "traces": len(docs)}


def check(case, gas):
    """-> (ok, text)"""
    who = case.get("flight") or case.get("hex") or ""
    if case["expect"] == "no-go-arounds":
        same = [g for g in gas if time.strftime("%Y-%m-%d", time.gmtime(g["t"])) == case["day"]]
        return (not same, "no go-around" if not same else
                "go-arounds found: " + ", ".join(f"{g['flight'] or g['hex']} {hhmm(g['t'])}" for g in same))
    hx = case["hex"].lower()
    if case["expect"] == "none":
        near = [g for g in gas if g["hex"] == hx and abs(g["t"] - case["t"]) <= NONE_S]
        return (not near, f"{who}: none" if not near else f"{who}: go-around at {hhmm(near[0]['t'])}")
    near = sorted((g for g in gas if g["hex"] == hx and abs(g["t"] - case["t"]) <= MATCH_S),
                  key=lambda g: abs(g["t"] - case["t"]))
    if not near:
        return False, f"{who}: no go-around within {MATCH_S // 60} min of {hhmm(case['t'])}"
    g = near[0]
    kind = "missed" if g.get("missed") else "pair"
    wrong = []
    if case.get("rwy") and g["rwy"] != case["rwy"]:
        wrong.append(f"RWY{g['rwy']}, not {case['rwy']}")
    if case.get("kind") and kind != case["kind"]:
        wrong.append(f"{kind}, not {case['kind']}")
    text = f"{who}: go-around {hhmm(g['t'])} RWY{g['rwy']} {kind}"
    return (not wrong, text + ("; " + "; ".join(wrong) if wrong else ""))


def summary(day):
    """A replayed day as --save keeps it: movement counts and the go-arounds."""
    counts = {}
    for m in day["moves"]:
        c = counts.setdefault(m[2], {"arr": 0, "dep": 0})
        c[m[1]] += 1
    return {"counts": counts,
            "go_arounds": sorted(f"{time.strftime('%H:%M', time.gmtime(g['t']))} {g['hex']} {g['flight'] or '-'} "
                                 f"RWY{g['rwy']}{' missed' if g.get('missed') else ''}" for g in day["go_arounds"])}


def differences(old, new):
    lines = []
    for key in sorted(set(old) | set(new)):
        a, b = old.get(key), new.get(key)
        if a is None or b is None:
            continue        # a day replayed only once: nothing to compare
        if a["counts"] != b["counts"]:
            lines.append(f"  {key}: movements {fmt_counts(a['counts'])} -> {fmt_counts(b['counts'])}")
        for g in sorted(set(a["go_arounds"]) - set(b["go_arounds"])):
            lines.append(f"  {key}: go-around gone: {g}")
        for g in sorted(set(b["go_arounds"]) - set(a["go_arounds"])):
            lines.append(f"  {key}: go-around new:  {g}")
    return lines


def fmt_counts(c):
    return " ".join(f"{r} {v['arr']}/{v['dep']}" for r, v in sorted(c.items()))


def run(cases, data, metar=None, tg=None, save=None, against=None, out=print):
    """-> number of failed cases"""
    emit = out

    def out(line):
        emit(tune.plain(line))
    tg = tg or tune.load_toganomon()
    table = tg.load_airports()
    by_day = {}
    for c in cases:
        by_day.setdefault((c["airport"], c["source"], c["day"]), []).append(c)
    failed = passed = skipped = 0
    saved = {}
    series = qnh_series(tg, metar)
    configured = None
    for (icao, source, day), group in sorted(by_day.items(), key=lambda kv: kv[0][::-1]):
        root = data.get(source)
        path = day_dir(root, day) if root else None
        if not path:
            skipped += len(group)
            out(f"SKIP {icao} {day} {source}: no traces ({len(group)} case(s))")
            continue
        if icao not in table:
            raise SystemExit(f"{icao} is not in airports.json")
        if configured != icao:
            tune.configure(tg, icao, table[icao])
            configured = icao
        result = replay_day(tg, path, series)
        saved[f"{icao} {source} {day}"] = summary(result)
        for c in sorted(group, key=lambda c: c["t"]):
            ok, text = check(c, result["go_arounds"])
            out(f"{'PASS' if ok else 'FAIL'} {icao} {day} {text}")
            if ok:
                passed += 1
            else:
                failed += 1
    out(f"{passed} passed, {failed} failed, {skipped} skipped")
    if against:
        with open(against, encoding="utf-8") as f:
            changes = differences(json.load(f), saved)
        out(f"changes since {os.path.basename(against)}: {len(changes) or 'none'}")
        for ln in changes:
            out(ln)
    if save:
        with open(save, "w", encoding="utf-8") as f:
            json.dump(saved, f, indent=1, sort_keys=True)
    return failed


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check toganomon's detection against the known cases.")
    ap.add_argument("--cases", default=CASES, help="cases file (default: tools/tune/cases.jsonl)")
    ap.add_argument("--data", action="append", default=[], metavar="NAME=DIR",
                    help="where the traces of a case source are (repeat for each source)")
    ap.add_argument("--metar", action="append", default=[], help="METAR archive(s) for the QNH correction")
    ap.add_argument("--airport", help="only this airport's cases")
    ap.add_argument("--save", metavar="FILE", help="write each day's movements and go-arounds")
    ap.add_argument("--against", metavar="FILE", help="list what changed since an earlier --save")
    a = ap.parse_args(argv)
    data = {}
    for d in a.data:
        name, sep, path = d.partition("=")
        if not sep:
            ap.error(f"--data {d}: use NAME=DIR")
        data[name] = os.path.expanduser(path)
    cases = [c for c in read_cases(a.cases) if not a.airport or c["airport"] == a.airport]
    return 1 if run(cases, data, a.metar, save=a.save, against=a.against) else 0


if __name__ == "__main__":
    sys.exit(main())
