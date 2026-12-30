#!/usr/bin/env python3
"""Compare the lists made from finals.json with the current ones.

    tools/tune/compare_lists.py --movements movements.json --go-arounds go-arounds.json \
        --shadow-movements movements-shadow.json --shadow-go-arounds go-arounds-shadow.json \
        [--since EPOCH] [--until EPOCH]

The shadow ([finals] shadow) writes go-arounds-shadow.json and
movements-shadow.json next to the state, made from finals.json in the
readers' own shape; the current ones are the console's files. Prints the
arrivals, go-arounds and departures only one side has, the go-arounds
whose outcome or missed differs, and how the arrival times compare
(t, and gate_t: the current detection's arrival time). Callsigns, hex,
times and runway ends only: no position is printed.
"""
import argparse
import json
import statistics
import sys
import time

MATCH_S = 300           # one event on both sides: same hex, this near in time
PENDING_S = 480         # a landing lost low is not in the shadow until look_s (180) + this margin


def hm(t):
    return time.strftime("%H:%M:%SZ", time.gmtime(t))


def load(path, key):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    return doc, [r for r in doc.get(key, []) if isinstance(r, dict) and isinstance(r.get("t"), (int, float))]


def when(r):
    """An arrival made from finals.json counts at its gate time, the time the
    current detection gives the same arrival; anything else at its t."""
    return r["gate_t"] if isinstance(r.get("gate_t"), (int, float)) else r["t"]


def pair(a, b):
    """[(row of a, its row of b or None)]: same hex within MATCH_S (b at its
    gate time when it has one), each b row used once."""
    used, out = set(), []
    for r in sorted(a, key=lambda x: x["t"]):
        best = None
        for i, s in enumerate(b):
            if i in used or s.get("hex") != r.get("hex") or abs(when(s) - r["t"]) > MATCH_S:
                continue
            if best is None or abs(when(s) - r["t"]) < abs(when(b[best]) - r["t"]):
                best = i
        if best is not None:
            used.add(best)
        out.append((r, b[best] if best is not None else None))
    return out, [s for i, s in enumerate(b) if i not in used]


def compare(cm, cg, sm, sg, since, until):
    # the two sides are cut at the same moment (when)
    inside = lambda r: since <= when(r) <= until
    arr = lambda rows: [r for r in rows if r.get("kind") == "arr" and r.get("src") != "mlat" and inside(r)]
    dep = lambda rows: [r for r in rows if r.get("kind") == "dep" and inside(r)]
    res = {}
    pairs, s_only = pair(arr(cm), arr(sm))
    res["arr"] = {"current": len(arr(cm)), "shadow": len(arr(sm)),
                  "current_only": [r for r, s in pairs if s is None], "shadow_only": s_only,
                  "dt": [s["t"] - r["t"] for r, s in pairs if s],
                  "gate_dt": [s["gate_t"] - r["t"] for r, s in pairs if s and isinstance(s.get("gate_t"), (int, float))]}
    gp, gs_only = pair([g for g in cg if inside(g)], [g for g in sg if inside(g)])
    res["ga"] = {"current_only": [g for g, s in gp if s is None], "shadow_only": gs_only,
                 "outcome": [(g, s) for g, s in gp if s and (g.get("outcome") or {}).get("status")
                             != (s.get("outcome") or {}).get("status")],
                 "missed": [(g, s) for g, s in gp if s and bool(g.get("missed")) != bool(s.get("missed"))],
                 "matched": sum(1 for _, s in gp if s)}
    dp, ds_only = pair(dep(cm), dep(sm))
    res["dep"] = {"current": len(dep(cm)), "shadow": len(dep(sm)),
                  "current_only": [r for r, s in dp if s is None], "shadow_only": ds_only}
    return res


def summary(v):
    if not v:
        return "-"
    return f"median {statistics.median(v):+.0f} s, range {min(v):+.0f} to {max(v):+.0f} s"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("movements", "go-arounds", "shadow-movements", "shadow-go-arounds"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--since", type=float, help="epoch seconds (default: the shadow's first finals-made event, "
                    "at its gate time when earlier)")
    ap.add_argument("--until", type=float, help="epoch seconds (default: PENDING_S before the shadow's run)")
    a = ap.parse_args(argv)
    _, cm = load(a.movements, "movements")
    _, cg = load(a.go_arounds, "go_arounds")
    smdoc, sm = load(a.shadow_movements, "movements")
    _, sg = load(a.shadow_go_arounds, "go_arounds")
    # from the first event made from finals.json: its gate time, when earlier
    # (the current detection counts an arrival at the gate, before t)
    made = [min(r["t"], r["gate_t"]) if isinstance(r.get("gate_t"), (int, float)) else r["t"]
            for r in sm if "gate_t" in r or r.get("kind") == "ga"]
    since = a.since if a.since is not None else min(made, default=0)
    until = a.until if a.until is not None else smdoc.get("now", 0) - PENDING_S
    d = compare(cm, cg, sm, sg, since, until)
    print(f"{time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(since))} to {hm(until)}")
    r = d["arr"]
    print(f"arrivals (ADS-B): current {r['current']}, shadow {r['shadow']}; t {summary(r['dt'])}; "
          f"gate_t {summary(r['gate_dt'])}")
    for x in r["current_only"]:
        print(f"  arrival current only  {hm(x['t'])} {x.get('flight') or '-':9s} {x.get('hex')} RWY{x.get('rwy')}")
    for x in r["shadow_only"]:
        print(f"  arrival shadow only   {hm(x['t'])} {x.get('flight') or '-':9s} {x.get('hex')} RWY{x.get('rwy')} ({x.get('reason')})")
    g = d["ga"]
    print(f"go-arounds: matched {g['matched']}, current only {len(g['current_only'])}, shadow only {len(g['shadow_only'])}")
    for x in g["current_only"]:
        print(f"  go-around current only {hm(x['t'])} {x.get('flight') or '-':9s} {x.get('hex')} RWY{x.get('rwy')}")
    for x in g["shadow_only"]:
        print(f"  go-around shadow only  {hm(x['t'])} {x.get('flight') or '-':9s} {x.get('hex')} RWY{x.get('rwy')} {x.get('kind')}")
    for c, s in g["outcome"]:
        print(f"  outcome differs {hm(c['t'])} {c.get('flight') or '-':9s} current {(c.get('outcome') or {}).get('status')}, "
              f"shadow {(s.get('outcome') or {}).get('status')}")
    for c, s in g["missed"]:
        print(f"  missed differs  {hm(c['t'])} {c.get('flight') or '-':9s} current {bool(c.get('missed'))}, shadow {bool(s.get('missed'))}")
    p = d["dep"]
    print(f"departures: current {p['current']}, shadow {p['shadow']}")
    for x in p["current_only"]:
        print(f"  departure current only {hm(x['t'])} {x.get('flight') or '-':9s} {x.get('hex')} RWY{x.get('rwy')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
