#!/usr/bin/env python3
"""Compare the finals shadow log with the current detection on the same host.

    tools/tune/compare_shadow.py --shadow finals-shadow.jsonl \
        --movements movements.json --go-arounds go-arounds.json [--since EPOCH]

finals-shadow.jsonl is what [finals] shadow writes next to the state;
movements.json and go-arounds.json are the console's files of the same
run (the last 24 hours). Prints, per runway end, the current ADS-B
arrivals that were not go-arounds against the shadow's landed episodes,
and the go-arounds only one side has. Callsigns, hex, times and runway
ends only: no position is printed.
"""
import argparse
import json
import sys
import time

MATCH_S = 300           # one event on both sides: same hex, this near in time
# a landing lost low is decided look_s (the records', else 180 s) after
# its last point, which may come up to MATCH_S after the current
# detection's time for it
LOOK_S = 180
SHOWN = ("go_around", "touch_and_go", "ga_or_tg")


def read_shadow(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("t"), (int, float)):
                out.append(r)
    return out


def matched(a, others):
    return any(o["hex"] == a["hex"] and abs(o["t"] - a["t"]) <= MATCH_S for o in others)


# the current detection's outcome statuses, as the shadow's next final says them
CURRENT_AS = {"landed": "landed", "again": "go_around"}


def ga_outcomes(shadow, gas, since, until=float("inf")):
    """[(current go-around, its shadow go-around or None, current outcome,
    shadow outcome)] for the current go-arounds from since to until; the
    shadow's outcome is the next final's (the record whose "after" names
    its go-around): landed, go_around (again), ..., or "pending"."""
    by_after = {}
    for r in shadow:
        if r.get("after"):
            by_after.setdefault(r["after"], []).append(r)
    out = []
    for g in gas:
        if not (isinstance(g.get("t"), (int, float)) and since <= g["t"] <= until):
            continue
        s = next((r for r in shadow if r.get("outcome") in SHOWN and r["hex"] == g["hex"]
                  and abs(r["t"] - g["t"]) <= MATCH_S), None)
        nxt = [r for r in by_after.get(s["key"], []) if r.get("outcome") != "left"] if s else []
        cur = (g.get("outcome") or {}).get("status") or "-"
        out.append((g, s, cur, nxt[0]["outcome"] if nxt else ("pending" if s else "-")))
    return out


def compare(shadow, movements, gas, since, until=float("inf")):
    """{"counts": {rwy: [current arrivals, shadow landed]}, "ga": [(side, row)],
    "arr": [(side, row)]} for events from since to until."""
    inside = lambda t: isinstance(t, (int, float)) and since <= t <= until
    sh = [r for r in shadow if inside(r["t"])]
    cur_arr = [m for m in movements if m.get("kind") == "arr" and m.get("src") == "adsb"
               and not m.get("ga") and inside(m.get("t"))]
    sh_land = [r for r in sh if r.get("outcome") == "landed"]
    counts = {}
    for m in cur_arr:
        counts.setdefault(m.get("rwy"), [0, 0])[0] += 1
    for r in sh_land:
        counts.setdefault(r.get("rwy"), [0, 0])[1] += 1
    cur_ga = [g for g in gas if inside(g.get("t"))]
    sh_ga = [r for r in sh if r.get("outcome") in SHOWN]
    # the other side is looked up beyond the window's ends: an event near an
    # end may be just across it there
    near = lambda t: isinstance(t, (int, float)) and since - MATCH_S <= t <= until + MATCH_S
    all_sh_ga = [r for r in shadow if r.get("outcome") in SHOWN and near(r["t"])]
    all_sh_land = [r for r in shadow if r.get("outcome") == "landed" and near(r["t"])]
    all_cur_ga = [g for g in gas if near(g.get("t"))]
    all_cur_arr = [m for m in movements if m.get("kind") == "arr" and m.get("src") == "adsb"
                   and not m.get("ga") and near(m.get("t"))]
    ga = [("current only", g) for g in cur_ga if not matched(g, all_sh_ga)]
    ga += [("shadow only", r) for r in sh_ga if not matched(r, all_cur_ga)]
    arr = [("current only", m) for m in cur_arr if not matched(m, all_sh_land)]
    arr += [("shadow only", r) for r in sh_land if not matched(r, all_cur_arr)]
    return {"counts": counts, "ga": sorted(ga, key=lambda x: x[1]["t"]),
            "arr": sorted(arr, key=lambda x: x[1]["t"]), "n_ga": (len(cur_ga), len(sh_ga))}


def line(side, r):
    if isinstance(r.get("outcome"), str):
        what = r["outcome"]                         # a shadow episode
    elif r.get("kind"):
        what = r["kind"]                            # a current movement
    else:
        what = "missed" if r.get("missed") else "go-around"
    why = f" ({r['reason']})" if r.get("reason") else ""
    return (f"  {side:13s} {time.strftime('%H:%M:%SZ', time.gmtime(r['t']))} {r.get('flight') or '-':9s} "
            f"{r.get('hex')} RWY{r.get('rwy')} {what}{why}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--shadow", required=True)
    ap.add_argument("--movements", required=True)
    ap.add_argument("--go-arounds", required=True)
    ap.add_argument("--since", type=float, help="epoch seconds (default: the shadow's first run)")
    ap.add_argument("--until", type=float,
                    help="epoch seconds (default: look_s + MATCH_S before movements.json's run: later landings are not decided yet)")
    args = ap.parse_args(argv)
    shadow = read_shadow(args.shadow)
    with open(args.movements, encoding="utf-8") as f:
        mdoc = json.load(f)
    movements = mdoc.get("movements", [])
    with open(args.go_arounds, encoding="utf-8") as f:
        gas = json.load(f).get("go_arounds", [])
    runs = [r.get("run", r["t"]) for r in shadow]
    since = args.since if args.since is not None else min(runs, default=0)
    # the run that wrote movements.json ran the shadow too, records or not
    last = mdoc.get("now") if isinstance(mdoc.get("now"), (int, float)) else max(runs, default=0)
    look = max((r["look_s"] for r in shadow if isinstance(r.get("look_s"), (int, float))), default=LOOK_S)
    until = args.until if args.until is not None else last - look - MATCH_S
    d = compare(shadow, movements, gas, since, until)
    print(f"{time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(since))} to "
          f"{time.strftime('%H:%M:%SZ', time.gmtime(until))}: go-arounds current {d['n_ga'][0]}"
          f" shadow {d['n_ga'][1]}; " + " ".join(f"{k} arr {v[0]}/{v[1]}" for k, v in sorted(d["counts"].items(), key=str)))
    for side, r in d["ga"]:
        print(line(side, r))
    for g, s, cur, new in ga_outcomes(shadow, gas, since):
        same = "same" if CURRENT_AS.get(cur, cur) == new else "differs"
        print(f"  go-around    {time.strftime('%H:%M:%SZ', time.gmtime(g['t']))} {g.get('flight') or '-':9s} "
              f"{g.get('hex')} RWY{g.get('rwy')} outcome current {cur}, shadow {new} ({same})")
    for side, r in d["arr"][:40]:
        print(line(side, r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
