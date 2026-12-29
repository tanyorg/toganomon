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


def compare(shadow, movements, gas, since):
    """{"counts": {rwy: [current arrivals, shadow landed]}, "ga": [(side, row)],
    "arr": [(side, row)]} for events at or after since."""
    sh = [r for r in shadow if r["t"] >= since]
    cur_arr = [m for m in movements if m.get("kind") == "arr" and m.get("src") == "adsb"
               and not m.get("ga") and isinstance(m.get("t"), (int, float)) and m["t"] >= since]
    sh_land = [r for r in sh if r.get("outcome") == "landed"]
    counts = {}
    for m in cur_arr:
        counts.setdefault(m.get("rwy"), [0, 0])[0] += 1
    for r in sh_land:
        counts.setdefault(r.get("rwy"), [0, 0])[1] += 1
    cur_ga = [g for g in gas if isinstance(g.get("t"), (int, float)) and g["t"] >= since]
    sh_ga = [r for r in sh if r.get("outcome") in SHOWN]
    ga = [("current only", g) for g in cur_ga if not matched(g, sh_ga)]
    ga += [("shadow only", r) for r in sh_ga if not matched(r, cur_ga)]
    arr = [("current only", m) for m in cur_arr if not matched(m, sh_land)]
    arr += [("shadow only", r) for r in sh_land if not matched(r, cur_arr)]
    return {"counts": counts, "ga": sorted(ga, key=lambda x: x[1]["t"]),
            "arr": sorted(arr, key=lambda x: x[1]["t"]), "n_ga": (len(cur_ga), len(sh_ga))}


def line(side, r):
    what = r.get("outcome") if isinstance(r.get("outcome"), str) else ("missed" if r.get("missed") else "ga")
    why = f" ({r['reason']})" if r.get("reason") else ""
    return (f"  {side:13s} {time.strftime('%H:%M:%SZ', time.gmtime(r['t']))} {r.get('flight') or '-':9s} "
            f"{r.get('hex')} RWY{r.get('rwy')} {what}{why}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--shadow", required=True)
    ap.add_argument("--movements", required=True)
    ap.add_argument("--go-arounds", required=True)
    ap.add_argument("--since", type=float, help="epoch seconds (default: the shadow log's first run)")
    args = ap.parse_args(argv)
    shadow = read_shadow(args.shadow)
    with open(args.movements, encoding="utf-8") as f:
        movements = json.load(f).get("movements", [])
    with open(args.go_arounds, encoding="utf-8") as f:
        gas = json.load(f).get("go_arounds", [])
    since = args.since if args.since is not None else min((r.get("run", r["t"]) for r in shadow), default=0)
    d = compare(shadow, movements, gas, since)
    print(f"since {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(since))}: go-arounds current {d['n_ga'][0]}"
          f" shadow {d['n_ga'][1]}; " + " ".join(f"{k} arr {v[0]}/{v[1]}" for k, v in sorted(d["counts"].items(), key=str)))
    for side, r in d["ga"]:
        print(line(side, r))
    for side, r in d["arr"][:40]:
        print(line(side, r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
