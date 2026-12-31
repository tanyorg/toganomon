#!/usr/bin/env python3
"""Unit tests for toganomon.py (stdlib only, synthetic traces).

Run: python3 -m unittest discover -s tests   (or python3 tests/test_toganomon.py)
The RJFF example configuration is the fixture, so it is checked too.
"""
import calendar
import gzip
import importlib.util
import json
import math
import os
import sys
import tempfile
import time
import tomllib
import unittest
import zlib

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon", os.path.join(HERE, "..", "toganomon.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
import history  # noqa: E402
import gates  # noqa: E402
import airport  # noqa: E402
import common  # noqa: E402
sys.path.insert(0, os.path.join(HERE, ".."))
import finals  # noqa: E402
sys.path.insert(0, os.path.join(HERE, "..", "tools", "tune"))
import legacy012 as legacy  # noqa: E402  (0.12's go-arounds, kept for the tools)
RJFF_TOML = os.path.join(HERE, "..", "examples", "rjff.toml")
with open(RJFF_TOML, "rb") as _f:
    RJFF = cs.parse_config(tomllib.load(_f))
cs.configure(RJFF)


def setUpModule():
    # Every test file loads its own copy of toganomon.py, but they share
    # its modules (airport, stats): configure again before this file's tests.
    cs.configure(RJFF)


# true tracks of RJFF's runway 16/34 (airports.json)
H16 = RJFF["runways"][0]["true_track"]
H34 = (H16 + 180.0) % 360.0

T0 = 1_800_000_000.0


def snap(now, *aircraft):
    return {"now": now, "aircraft": list(aircraft)}


def summary(st, now, events=None):
    """summary.json of a state (its finals events, events_of when not given)."""
    st.setdefault("aircraft", {})
    st.setdefault("started", T0)
    return history.summary_from(st, events_of(st, now) if events is None else list(events), now)


def events_of(st, now, rebuild=True):
    """finals.events of a state whose finals are made from its gate passes
    (finals_rows; rebuild False: its own "finals")."""
    moves = st.get("movements", [])
    if rebuild:
        st["finals"] = finals_rows(moves, now)
    return finals.events(st.get("finals", []), moves, st.get("airframes") or {}, now)


def finals_rows(moves, now):
    """The state's "finals" for gate passes [t, kind, rwy, hex, flight, gs,
    cat]: an arrival followed by a departure of the same aircraft within
    600 s is a go-around (at the departure, gate_t the arrival), an
    arrival without one a landing; each after the go-around before it."""
    rows, last = [], None
    for i, m in enumerate(moves):
        if m[1] != "arr" or common.move_src(m) == "mlat":      # MLAT is never judged
            continue
        nxt = next((d for d in moves[i + 1:] if d[1] == "dep" and d[3] == m[3] and 0 < d[0] - m[0] <= 600), None)
        t = nxt[0] if nxt else m[0]
        r = {"key": "%s|%s|%d" % (m[3], m[2], round(t)), "hex": m[3], "rwy": m[2], "t": t, "gate_t": m[0],
             "outcome": "go_around" if nxt else "landed", "reason": "seen_climb" if nxt else "lost_low",
             "flight": m[4] if len(m) > 4 else None, "gs": m[5] if len(m) > 5 else None,
             "category": m[6] if len(m) > 6 else None, "start": m[0] - 300, "release": t + 60}
        if last is not None:
            r["after"] = last
        last = r["key"] if nxt else None
        rows.append(r)
    return finals.finals_doc(None, rows, [], now)["finals"]


class Update(unittest.TestCase):
    def test_counts_recent_and_skips_old(self):
        st = cs.update(cs.load_state("/nonexistent", T0), snap(
            T0,
            {"hex": "aaaaaa", "seen": 1, "lat": 33.5, "lon": 130.4, "seen_pos": 2},
            {"hex": "bbbbbb", "seen": 30},
            {"hex": "cccccc", "seen": 61},
        ))
        s = summary(st, T0)
        self.assertEqual((s["total"], s["with_pos"]), (2, 1))
        self.assertEqual(s["started"], T0)

    def test_stale_position_is_not_counted(self):
        st = cs.update(cs.load_state("/nonexistent", T0), snap(
            T0, {"hex": "aaaaaa", "seen": 1, "lat": 33.5, "lon": 130.4, "seen_pos": 90}))
        self.assertEqual(summary(st, T0)["with_pos"], 0)

    def test_same_aircraft_counted_once(self):
        st = cs.load_state("/nonexistent", T0)
        for i in range(5):
            cs.update(st, snap(T0 + 60 * i, {"hex": "aaaaaa", "seen": 0}))
        self.assertEqual(summary(st, T0 + 240)["total"], 1)

    def test_prunes_after_24h(self):
        st = cs.load_state("/nonexistent", T0)
        cs.update(st, snap(T0, {"hex": "aaaaaa", "seen": 0, "lat": 1, "lon": 1, "seen_pos": 0}))
        cs.update(st, snap(T0 + common.WINDOW_S - 1, {"hex": "bbbbbb", "seen": 0}))
        self.assertEqual(summary(st, T0 + common.WINDOW_S - 1)["total"], 2)
        cs.update(st, snap(T0 + common.WINDOW_S + 1, {"hex": "bbbbbb", "seen": 0}))
        s = summary(st, T0 + common.WINDOW_S + 1)
        self.assertEqual((s["total"], s["with_pos"]), (1, 0))

    def test_position_seen_earlier_in_window_still_counts(self):
        st = cs.load_state("/nonexistent", T0)
        cs.update(st, snap(T0, {"hex": "aaaaaa", "seen": 0, "lat": 1, "lon": 1, "seen_pos": 0}))
        cs.update(st, snap(T0 + 3600, {"hex": "aaaaaa", "seen": 0}))
        self.assertEqual(summary(st, T0 + 3600)["with_pos"], 1)

    def test_ignores_malformed_entries(self):
        st = cs.update(cs.load_state("/nonexistent", T0), snap(
            T0, {"seen": 0}, {"hex": "aaaaaa"}, {"hex": 5, "seen": 0}))
        self.assertEqual(summary(st, T0)["total"], 0)


def gate_point(dt, along, cross, alt, track, rate):
    """Trace point at (along, cross) km in the runway frame (inverse of runway_frame)."""
    rw = cs.airport.RUNWAYS[0]
    ux, uy = math.sin(math.radians(rw["true_track"])), math.cos(math.radians(rw["true_track"]))
    x, y = along * ux + cross * uy, along * uy - cross * ux
    lat = rw["lat"] + y / 111.2
    lon = rw["lon"] + x / (111.2 * math.cos(math.radians(rw["lat"])))
    return [dt, lat, lon, alt, 140.0, track, 0, rate, None, "adsb_icao", alt, rate]


def pass_trace(t0, along_from, along_to, alt_from, alt_to, track, rate, cross=0.0, n=20):
    pts = []
    for i in range(n):
        f = i / (n - 1)
        pts.append(gate_point(i * 5.0, along_from + (along_to - along_from) * f, cross,
                              round(alt_from + (alt_to - alt_from) * f), track, rate))
    return {"icao": "abcdef", "timestamp": t0, "trace": pts}


class Movements(unittest.TestCase):
    def test_frame_round_trip(self):
        p = gate_point(0, 3.0, -0.5, 0, 0, 0)
        along, cross = airport.runway_frame(p[1], p[2])
        self.assertAlmostEqual(along, 3.0, places=6)
        self.assertAlmostEqual(cross, -0.5, places=6)

    def test_arrival_runway_16(self):
        doc = pass_trace(T0, -5.5, 0.5, 950, 0, H16, -700)
        ev = gates.detect_movements(doc)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0][1:3], ("arr", "16"))

    def test_departure_runway_34(self):
        ev = gates.detect_movements(pass_trace(T0, 0.5, -5.5, 0, 950, H34, 2500))
        self.assertEqual([e[1:3] for e in ev], [("dep", "34")])

    def test_crosswind_crab_within_tolerance(self):
        ev = gates.detect_movements(pass_trace(T0, -5, 0, 900, 0, H16 + 15, -600))
        self.assertEqual([e[1:3] for e in ev], [("arr", "16")])

    def test_not_movements(self):
        cases = {
            "overflight above the gate": pass_trace(T0, -5, 5, 3000, 3000, H16, -500),
            "crossing the runway": pass_trace(T0, -1, 1, 800, 800, 70.0, -500),
            "parallel but 2 km off the centreline": pass_trace(T0, -5, 0, 900, 0, H16, -700, cross=2.0),
            "level flight": pass_trace(T0, -5, 0, 800, 800, H16, 0),
            "beyond the gate": pass_trace(T0, -12, -7, 900, 600, H16, -700),
        }
        for label, doc in cases.items():
            with self.subTest(label):
                self.assertEqual(gates.detect_movements(doc), [])

    def test_departure_gate_is_higher_than_the_arrival_gate(self):
        # departures from 16 are often first heard well above 1000 ft
        self.assertEqual(gates.classify_point(gate_point(0, 2.5, 0, 1500, 150.0, 2500)), ("dep", "16"))
        self.assertIsNone(gates.classify_point(gate_point(0, 2.5, 0, 2100, 150.0, 2500)))
        self.assertIsNone(gates.classify_point(gate_point(0, -3, 0, 1100, H16, -700)))
        self.assertEqual(gates.classify_point(gate_point(0, -3, 0, 1000, H16, -700)), ("arr", "16"))
        # the correction applies to both
        self.assertIsNone(gates.classify_point(gate_point(0, 2.5, 0, 1600, 150.0, 2500), 450.0))

    def test_ground_altitude_and_missing_rate(self):
        self.assertIsNone(gates.classify_point(gate_point(0, 0, 0, "ground", H16, -700)))
        p = gate_point(0, -2, 0, 500, H16, None)
        p[11] = -800  # geom_rate fallback
        self.assertEqual(gates.classify_point(p), ("arr", "16"))
        self.assertIsNone(gates.classify_point([0, None, None]))

    def test_go_around_counts_both(self):
        doc = pass_trace(T0, -5, -1, 900, 200, H16, -700)
        append_pass(doc, pass_trace(T0 + 100, -1, 4, 200, 900, H16, 1500))
        self.assertEqual([e[1] for e in gates.detect_movements(doc)], ["arr", "dep"])

    def test_gusty_final_is_not_a_departure(self):
        # JFS91 2026-11-20 (290/15G25KT): steady descent to land on 34, the
        # baro rate flipping to +320..+832 fpm on single points
        rates = [-640, 320, -1152, 512, -896, 832, -1856, 512, -576, -960]
        pts = [gate_point(i * 4.0, 4.0 - i * 0.4, 0, 700 - i * 30, H34, r) for i, r in enumerate(rates)]
        doc = {"icao": "87cde5", "timestamp": T0, "trace": pts}
        self.assertEqual([e[1:3] for e in gates.detect_movements(doc)], [("arr", "34")])

    def test_departure_needs_a_real_climb(self):
        # level at 1500 ft with a climbing rate: not a departure
        self.assertEqual(gates.detect_movements(pass_trace(T0, 0.5, 5, 1500, 1500, H16, 800)), [])
        # a climb at the very end of the trace is confirmed by a later run
        doc = pass_trace(T0, 0.5, 2, 300, 350, H16, 1500, n=3)
        self.assertEqual(gates.detect_movements(doc), [])
        append_pass(doc, pass_trace(T0 + 15, 2.5, 4, 600, 900, H16, 1500, n=3))
        self.assertEqual([e[1:3] for e in gates.detect_movements(doc)], [("dep", "16")])
        self.assertEqual(gates.detect_movements(doc)[0][0], T0)

    def test_take_off_roll_is_no_arrival(self):
        # on the runway: "ground", then baro altitude reading a little down while accelerating
        roll = [[float(i), *gate_point(0, -1.5 + 0.1 * i, 0.0, "ground", H16, 0)[1:3], "ground", 100.0, H16]
                for i in range(5)]
        roll += [gate_point(10 + i, -1.0 + 0.2 * i, 0.0, -225, H16, -320) for i in range(5)]
        climb = pass_trace(0, 0.0, 5.0, -200, 900, H16, 2400)
        doc = {"icao": "86e7e6", "timestamp": T0,
               "trace": roll + [[p[0] + 20] + p[1:] for p in climb["trace"]]}
        self.assertEqual([e[1] for e in gates.detect_movements(doc)], ["dep"])

    def test_touch_and_go_still_a_go_around(self):
        # descending to the runway (arrival), a "ground" point, then the climb: arrival came first
        arr = pass_trace(0, 5, 0, 900, -100, H16, -700)
        dep = pass_trace(0, 0, 5, -100, 900, H16, 2400)
        trace = arr["trace"] + [[100.0] + arr["trace"][-1][1:3] + ["ground"]] \
            + [[p[0] + 110] + p[1:] for p in dep["trace"]]
        doc = {"icao": "71c398", "timestamp": T0, "trace": trace}
        self.assertEqual([e[1] for e in gates.detect_movements(doc)], ["arr", "dep"])

    def test_departure_callsign_from_just_after_the_pass(self):
        def with_ident(p, flight, cat):
            p[8] = {"flight": flight, "category": cat}
            return p
        # first received in the gate; callsign and category arrive 10 s later
        doc = pass_trace(T0, 0.5, -5.5, 0, 950, H34, 2500)
        for p in doc["trace"][2:]:
            with_ident(p, "ANA246  ", "A5")
        self.assertEqual(gates.detect_movements(doc)[0][3:6:2], ("ANA246", "A5"))
        # tracked since its arrival: the old callsign gives way to the new one
        doc = pass_trace(T0, 0.5, -5.5, 0, 950, H34, 2500)
        doc["trace"].insert(0, with_ident(gate_point(-600, 8, 0, 3000, H34, 0), "ANA241  ", "A5"))
        for p in doc["trace"][4:]:
            with_ident(p, "ANA246  ", None)
        self.assertEqual(gates.detect_movements(doc)[0][3:6:2], ("ANA246", "A5"))
        # nothing new within DEP_IDENT_S: keep what was known
        doc = pass_trace(T0, 0.5, -5.5, 0, 950, H34, 2500)
        doc["trace"].insert(0, with_ident(gate_point(-600, 8, 0, 3000, H34, 0), "ANA241  ", "A5"))
        self.assertEqual(gates.detect_movements(doc)[0][3:6:2], ("ANA241", "A5"))
        # a steep climb is confirmed before the new callsign arrives: the
        # per-minute run waits up to DEP_IDENT_S for it, then takes what it has
        doc = pass_trace(T0, 0.5, -5.5, 0, 950, H34, 2500, n=3)
        doc["trace"].insert(0, with_ident(gate_point(-600, 8, 0, 3000, H34, 0), "JNA503  ", "A3"))
        self.assertEqual(gates.detect_movements(doc, now=T0 + 20), [])
        self.assertEqual(gates.detect_movements(doc, now=T0 + gates.DEP_IDENT_S)[0][3], "JNA503")
        doc["trace"].append(with_ident(gate_point(15, -6, 0, 1100, H34, 2500), "JNA504  ", "A3"))
        self.assertEqual(gates.detect_movements(doc, now=T0 + 20)[0][3], "JNA504")
        # an arrival keeps the callsign it had before the pass
        doc = pass_trace(T0, -5.5, 0.5, 950, 0, H16, -700)
        with_ident(doc["trace"][0], "JAL329  ", "A3")
        for p in doc["trace"][1:]:
            with_ident(p, "JAL330  ", "A3")
        self.assertEqual(gates.detect_movements(doc)[0][3], "JAL329")

    def test_record_dedup_prune_and_summary(self):
        st = cs.load_state("/nonexistent", T0)
        gates.record_movements(st, "aaaaaa", [(T0, "arr", "16")], T0)
        # same event seen again a minute later through trace_recent
        gates.record_movements(st, "aaaaaa", [(T0 + 5, "arr", "16")], T0 + 60)
        gates.record_movements(st, "aaaaaa", [(T0 + 3600, "dep", "34")], T0 + 3600)
        gates.record_movements(st, "bbbbbb", [(T0 + 60, "arr", "16")], T0 + 3600)
        s = summary(st, T0 + 3600)
        self.assertEqual((s["arrivals"], s["departures"], s["runway"], s["runway_t"]), (2, 1, "34", T0 + 3600))
        self.assertEqual(s["runways"], {"arr": [], "dep": ["34"]})
        gates.record_movements(st, "", [], T0 + common.WINDOW_S + 100)
        s = summary(st, T0 + common.WINDOW_S + 100)
        self.assertEqual((s["arrivals"], s["departures"]), (0, 1))

    def test_summary_without_movements(self):
        s = summary(cs.load_state("/nonexistent", T0), T0)
        self.assertEqual((s["arrivals"], s["departures"], s["runway"], s["runway_t"]), (0, 0, None, None))
        self.assertEqual(s["runways"], {"arr": [], "dep": []})

    def test_runways_in_use(self):
        # RJTT-like: arrivals on 22 and 23, departures from 16R and 16L at once
        now = T0 + 3600
        moves = [[now - 60 * i, "arr", "22", "a"] for i in range(11)]
        moves += [[now - 90, "arr", "23", "b"], [now - 1500, "arr", "23", "c"]]
        moves += [[now - 60 * i - 30, "dep", "16R", "d"] for i in range(6)]
        moves += [[now - 70 * i - 20, "dep", "16L", "e"] for i in range(5)]
        self.assertEqual(history.runways_in_use(moves, now), {"arr": ["22", "23"], "dep": ["16R", "16L"]})
        # a stray pass next to a busy runway, and older movements, are left out
        moves = [[now - 60 * i, "arr", "04", "a"] for i in range(15)] + [[now - 100, "arr", "13R", "b"]]
        moves += [[now - history.RUNWAYS_RECENT_S - 1, "dep", "31L", "c"]]
        self.assertEqual(history.runways_in_use(moves, now), {"arr": ["04"], "dep": []})
        # a quiet half hour: one movement each is enough; the latest first on a tie
        moves = [[now - 600, "arr", "27", "a"], [now - 300, "arr", "09", "b"]]
        self.assertEqual(history.runways_in_use(moves, now)["arr"], ["09", "27"])
        # a change of direction on one runway: the end used last only, per kind
        moves = [[now - 60 * i - 600, "arr", "34", "a"] for i in range(5)] + [[now - 120, "arr", "16", "b"]]
        moves += [[now - 200, "dep", "34", "c"]]
        self.assertEqual(history.runways_in_use(moves, now), {"arr": ["16"], "dep": ["34"]})

    def test_hex_in_file_names(self):
        # only readsb's form becomes part of a path: 6 hex digits, ~ for non-ICAO
        self.assertTrue(airport.trace_path("abcdef", "full").endswith(os.path.join("ef", "trace_full_abcdef.json")))
        self.assertTrue(airport.trace_path("~1a2b3c", "recent").endswith(os.path.join("3c", "trace_recent_~1a2b3c.json")))
        for bad in ("../../etc/passwd", "abcde", "ABCDEF", "abcdef/..", "abcdefa", "", None, 123):
            self.assertIsNone(airport.trace_path(bad, "full"), bad)
        self.assertIsNone(airport.trace_path("abcdef", "../x"))
        self.assertIsNone(airport.load_trace(None))
        at = {"lat": cs.airport.ARP_LAT, "lon": cs.airport.ARP_LON, "alt_baro": "ground"}
        snap = {"now": 0, "aircraft": [dict(at, hex="../../x"), dict(at, hex="86803b")]}
        self.assertEqual(gates.candidates(snap), ["86803b"])

    def test_backfill_then_recent(self):
        with tempfile.TemporaryDirectory() as d:
            old = cs.airport.TRACES_DIR
            cs.airport.TRACES_DIR = d
            try:
                os.makedirs(os.path.join(d, "ef"))
                full = pass_trace(T0, -5, 0, 900, 0, H16, -700)
                with open(os.path.join(d, "ef", "trace_full_abcdef.json"), "wb") as f:
                    f.write(gzip.compress(json.dumps(full).encode()))
                recent = pass_trace(T0 + 7200, 0, -5, 0, 900, H34, 2000)
                with open(os.path.join(d, "ef", "trace_recent_abcdef.json"), "w") as f:
                    json.dump(recent, f)
                p = gate_point(0, -1, 0, 300, H34, 2000)
                snapshot = {"now": T0 + 7300, "aircraft": [
                    {"hex": "abcdef", "seen": 0, "lat": p[1], "lon": p[2], "alt_baro": 300},
                    {"hex": "123456", "seen": 0, "lat": 35.0, "lon": 139.0, "alt_baro": 1000},
                ]}
                self.assertEqual(gates.candidates(snapshot), ["abcdef"])
                st = gates.update_movements(cs.load_state("/nonexistent", T0), snapshot)
                s = summary(st, T0 + 7300)
                self.assertEqual((s["arrivals"], s["departures"], s["runway"]), (1, 1, "34"))
                # second run must not backfill or double count
                gates.update_movements(st, snapshot)
                self.assertEqual(len(st["movements"]), 2)
            finally:
                cs.airport.TRACES_DIR = old


class Candidates(unittest.TestCase):
    def test_fast_departure_is_read_after_leaving_the_box(self):
        # ANA260 2026-11-19: on the ground at one run, above max_alt_ft at the
        # next; the departure is only in trace_recent read after that.
        with tempfile.TemporaryDirectory() as d:
            old = cs.airport.TRACES_DIR
            cs.airport.TRACES_DIR = d
            try:
                os.makedirs(os.path.join(d, "7c"))
                st = cs.load_state("/nonexistent", T0)
                st["movements"] = []
                p = gate_point(0, -1, 0, 300, H34, 0)
                ground = {"now": T0, "aircraft": [{"hex": "86837c", "seen": 0, "lat": p[1], "lon": p[2],
                                                   "alt_baro": "ground"}]}
                gates.update_movements(st, ground)
                self.assertEqual(st["candidates"], {"86837c": T0})
                doc = pass_trace(T0 + 10, 0, -5, 300, 2000, H34, 3500)
                for q in doc["trace"]:
                    q[8] = {"flight": "ANA260  "}       # else held back until DEP_IDENT_S
                with open(os.path.join(d, "7c", "trace_recent_86837c.json"), "w") as f:
                    json.dump(doc, f)
                high = {"now": T0 + 60, "aircraft": [{"hex": "86837c", "seen": 0, "lat": p[1], "lon": p[2],
                                                      "alt_baro": 7000}]}
                self.assertEqual(gates.candidates(high), [])
                gates.update_movements(st, high)
                self.assertEqual([(m[1], m[2]) for m in st["movements"]], [("dep", "34")])
                # dropped CANDIDATE_KEEP_S after it was last a candidate
                gates.update_movements(st, dict(high, now=T0 + gates.CANDIDATE_KEEP_S + 1))
                self.assertEqual(st["candidates"], {})
            finally:
                cs.airport.TRACES_DIR = old

    def test_departure_first_heard_in_the_climb(self):
        # 86803b 2026-11-19: first heard at 1275 ft, at 3150 ft 8.3 km out at
        # the next run; never near and low before
        p = gate_point(0, 8.3, 0, 3150, H16, 2400)
        snap = {"now": T0, "aircraft": [{"hex": "86803b", "seen": 0, "lat": p[1], "lon": p[2], "alt_baro": 3150}]}
        self.assertEqual(gates.candidates(snap), ["86803b"])

    def test_bad_candidates_in_state_are_reset(self):
        st = {"started": T0, "aircraft": {}, "movements": [], "candidates": ["x"]}
        gates.update_movements(st, {"now": T0, "aircraft": []})
        self.assertEqual(st["candidates"], {})


def append_pass(doc, later):
    """Append a pass that starts at later["timestamp"] to doc (dt is relative to doc)."""
    off = later["timestamp"] - doc["timestamp"]
    doc["trace"] += [[p[0] + off] + p[1:] for p in later["trace"]]
    return doc


def with_flight(doc, flight):
    doc["trace"][0][8] = {"flight": flight + "  "}
    return doc


class DamagedTrace(unittest.TestCase):
    def test_is_as_if_not_there(self):
        good = gzip.compress(json.dumps({"icao": "abc123", "timestamp": 1.0, "trace": []}).encode())
        broken = good[:10] + b"\xff" * 8 + good[18:]
        with self.assertRaises(zlib.error):
            gzip.decompress(broken)
        orig = cs.airport.TRACES_DIR
        with tempfile.TemporaryDirectory() as d:
            cs.airport.TRACES_DIR = d
            try:
                for raw in (broken, good[:-12], gzip.compress(b"[" * 200000)):
                    for kind in ("full", "recent"):
                        p = airport.trace_path("abc123", kind)
                        os.makedirs(os.path.dirname(p), exist_ok=True)
                        with open(p, "wb") as f:
                            f.write(raw)
                    self.assertIsNone(airport.load_trace(p))
                    snap = {"now": 1000.0, "aircraft": []}
                    gates.update_movements({}, snap)                       # the first run reads all the full traces
                    gates.update_movements({"movements": [], "candidates": {"abc123": 1000.0}}, snap)
            finally:
                cs.airport.TRACES_DIR = orig


class TraceSize(unittest.TestCase):
    """A trace larger than TRACE_MAX_BYTES, read or unpacked, is as if damaged."""

    def test_limits(self):
        orig = cs.airport.TRACE_MAX_BYTES
        cs.airport.TRACE_MAX_BYTES = 1000
        try:
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "trace_full_abc123.json")
                small = json.dumps({"icao": "abc123", "trace": []}).encode()
                bomb = gzip.compress(b" " * 5000 + small)          # 5 KB unpacked from a few dozen bytes
                self.assertLess(len(bomb), cs.airport.TRACE_MAX_BYTES)
                for raw, ok in ((small, True), (gzip.compress(small), True),
                                (bomb, False), (b" " * 2000 + small, False)):
                    with open(p, "wb") as f:
                        f.write(raw)
                    got = airport.load_trace(p)
                    self.assertEqual(got is not None, ok, raw[:20])
        finally:
            cs.airport.TRACE_MAX_BYTES = orig


class GoAround(unittest.TestCase):
    def go_around_doc(self, t0=T0):
        doc = pass_trace(t0, -5, -1, 900, 200, H16, -700)
        append_pass(doc, pass_trace(t0 + 100, -1, 4, 200, 900, H16, 1500))
        return with_flight(doc, "HGB308")

    def test_events_carry_the_callsign(self):
        ev = gates.detect_movements(self.go_around_doc())
        self.assertEqual([(e[1], e[3]) for e in ev], [("arr", "HGB308"), ("dep", "HGB308")])

    def test_events_carry_speed_and_category(self):
        doc = self.go_around_doc()
        doc["trace"][0][8]["category"] = "A3"
        ev = gates.detect_movements(doc)
        self.assertEqual([(e[4], e[5]) for e in ev], [(140, "A3"), (140, "A3")])
        st = cs.load_state("/nonexistent", T0)
        gates.record_movements(st, "abcdef", ev, T0 + 300)
        self.assertEqual(st["movements"][0][3:], ["abcdef", "HGB308", 140, "A3", False, "adsb"])

    def landing_doc(self, ground_gs):
        # descending to the runway (arrival), on the ground at ground_gs, lifting off 8 minutes later
        arr = pass_trace(0, 5, 0, 900, -100, H16, -700)
        dep = pass_trace(0, 0, 5, -100, 900, H16, 2400)
        ground = [[100.0 + 20 * i] + arr["trace"][-1][1:3] + ["ground", ground_gs, H16] for i in range(20)]
        trace = arr["trace"] + ground + [[p[0] + 480] + p[1:] for p in dep["trace"]]
        return {"icao": "aa416f", "timestamp": T0, "trace": trace}

    def test_landed_and_lifted_off_is_no_go_around(self):
        # KJFK 2026-11-15: a helicopter sending category A1 landed, then left 8 minutes later
        ev = gates.detect_movements(self.landing_doc(45.0))
        self.assertEqual([(e[1], e[6]) for e in ev], [("arr", False), ("dep", True)])
        st = cs.load_state("/nonexistent", T0)
        gates.record_movements(st, "aa416f", ev, T0 + 900)
        self.assertEqual(legacy.find_go_arounds(cs, st["movements"]), [])

    def test_touch_and_go_fast_on_the_runway_is_a_go_around(self):
        ev = gates.detect_movements(self.landing_doc(110.0))
        self.assertEqual([(e[1], e[6]) for e in ev], [("arr", False), ("dep", False)])
        st = cs.load_state("/nonexistent", T0)
        gates.record_movements(st, "aa416f", ev, T0 + 900)
        self.assertEqual([g["hex"] for g in legacy.find_go_arounds(cs, st["movements"])], ["aa416f"])

    def test_taxi_before_the_flight_does_not_count(self):
        # slow on the ground before an earlier departure: the landed flag starts again at each arrival
        taxi = [[float(i), *gate_point(0, -1.5, 0.0, "ground", H16, 0)[1:3], "ground", 15.0, H16] for i in range(5)]
        doc = self.go_around_doc(T0 + 3600)
        doc["trace"] = taxi + [[p[0] + 3600] + p[1:] for p in doc["trace"]]
        doc["timestamp"] = T0
        ev = gates.detect_movements(doc)
        self.assertEqual([(e[1], e[6]) for e in ev], [("arr", False), ("dep", False)])

    def test_slow_or_rotorcraft_arrivals_are_not_go_arounds(self):
        moves = [
            [T0, "arr", "16", "aaaaaa", "JA01", 55, None], [T0 + 90, "dep", "16", "aaaaaa", "JA01", 65, None],
            [T0, "arr", "16", "eeeeee", "AHX1", 75, None], [T0 + 90, "dep", "16", "eeeeee", "AHX1", 90, None],
            [T0, "arr", "16", "bbbbbb", "JA02", 120, "A7"], [T0 + 90, "dep", "16", "bbbbbb", "JA02", 120, "A7"],
            [T0, "arr", "16", "cccccc", "ANA1", 135, "A3"], [T0 + 90, "dep", "16", "cccccc", "ANA1", 150, None],
            [T0, "arr", "16", "dddddd", "JAL2", None, None], [T0 + 90, "dep", "16", "dddddd", "JAL2", None, None],
        ]
        got = legacy.find_go_arounds(cs, moves)
        self.assertEqual(sorted((g["hex"], g["gs"], g["category"]) for g in got),
                         [("cccccc", 135, "A3"), ("dddddd", None, None), ("eeeeee", 75, None)])

    def test_second_approach_after_go_around_counts(self):
        doc = self.go_around_doc()
        append_pass(doc, pass_trace(T0 + 700, -5, 0, 900, 0, H16, -700))
        self.assertEqual([e[1] for e in gates.detect_movements(doc)], ["arr", "dep", "arr"])
        # the same three seen again by a later run are not added twice
        st = cs.load_state("/nonexistent", T0)
        for _ in range(2):
            gates.record_movements(st, "abcdef", gates.detect_movements(doc), T0 + 900)
        self.assertEqual([m[1] for m in st["movements"]], ["arr", "dep", "arr"])

    def test_find_go_arounds(self):
        moves = [
            [T0, "arr", "34", "aaaaaa", "HGB308"], [T0 + 65, "dep", "34", "aaaaaa", "HGB308"],
            [T0, "arr", "16", "bbbbbb", None], [T0 + 2400, "dep", "16", "bbbbbb", None],   # turnaround
            [T0, "arr", "16", "cccccc", None], [T0 + 120, "dep", "34", "cccccc", None],    # other runway
            [T0 + 30, "dep", "16", "dddddd", None],                                       # departure only
            [T0, "arr", "16", "eeeeee"], [T0 + 200, "dep", "16", "eeeeee"],              # old 4-field rows
        ]
        got = legacy.find_go_arounds(cs, moves)
        self.assertEqual([(g["hex"], g["flight"], g["rwy"], g["t"]) for g in got],
                         [("aaaaaa", "HGB308", "34", T0 + 65), ("eeeeee", None, "16", T0 + 200)])

    def test_movement_lines(self):
        t = 1794556800.0                                  # 2026-11-13T08:00:00Z
        moves = [[t + 60, "dep", "16", "86d200", "ANA256", 150.4, "A3"],
                 [t, "arr", "16", "86d200", "ANA256", 140, "A3"],
                 [t + 30, "arr", "34", "abcdef", None, None, None],
                 [t + 90, "arr", "34", "123456"]]        # an older state: five or four fields
        known = {history.movement_key(moves[1])}
        self.assertEqual(history.movement_lines(moves, known), [
            "2026-11-13T08:00:30Z\tarr\t34\tabcdef\t-\t-\t-\tadsb\n",
            "2026-11-13T08:01:00Z\tdep\t16\t86d200\tANA256\t150\tA3\tadsb\n",
            "2026-11-13T08:01:30Z\tarr\t34\t123456\t-\t-\t-\tadsb\n",
        ])
        self.assertEqual(history.movement_lines(moves, {history.movement_key(m) for m in moves}), [])

    def test_log_line(self):
        t = calendar.timegm((2026, 11, 14, 2, 25, 0))
        self.assertEqual(history.log_line({"t": t, "hex": "86d200", "flight": "ANA256", "rwy": "16"}),
                         "2026-11-14T02:25:00Z\tANA256\t16\t86d200\n")
        self.assertEqual(history.log_line({"t": t, "hex": "86d200", "flight": None, "rwy": "16"}),
                         "2026-11-14T02:25:00Z\t-\t16\t86d200\n")

    def test_logged_once_and_summarised(self):
        st = cs.load_state("/nonexistent", T0)
        gates.record_movements(st, "abcdef", gates.detect_movements(self.go_around_doc()), T0 + 300)
        ga = events_of(st, T0 + 360)
        lines = history.log_line(next(r for r in st["finals"] if r["outcome"] == "go_around")).splitlines()
        self.assertTrue(lines[0].endswith("\tHGB308\t16\tabcdef"))
        s = summary(st, T0 + 360, ga)
        self.assertEqual(s["go_arounds"], 1)
        self.assertEqual(s["last_go_around"]["flight"], "HGB308")
        # the go-around's arrival and climb are not counted as such
        self.assertEqual((s["arrivals"], s["departures"]), (0, 0))
        self.assertEqual(s["runways"], {"arr": [], "dep": []})
        # gone after 24 hours
        later = T0 + common.WINDOW_S + 400
        gates.record_movements(st, "", [], later)
        s = summary(st, later, events_of(st, later))
        self.assertEqual((s["go_arounds"], s["last_go_around"]), (0, None))

    def test_ga_log_written_or_told_on_stderr(self):
        import io
        ga = {"t": T0, "hex": "abcdef", "flight": "HGB308", "rwy": "16"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ga.log")
            self.assertTrue(history.write_ga_log(p, [], "now"))
            self.assertFalse(os.path.exists(p))                 # nothing new, not even opened
            self.assertTrue(history.write_ga_log(p, [ga], "now"))
            with open(p) as f:
                self.assertEqual(f.read(), history.log_line(ga))
            err, sys.stderr = sys.stderr, io.StringIO()
            try:
                ok = history.write_ga_log(os.path.join(d, "no", "ga.log"), [ga], "now")
                out = sys.stderr.getvalue()
            finally:
                sys.stderr = err
            self.assertFalse(ok)
            self.assertIn("cannot write", out)
            self.assertTrue(out.endswith(history.log_line(ga)))     # the line itself, not lost

def path(t0, legs, hx="71c510", flight="AAR132"):
    """A trace along RJFF's 16 final from (along km, alt ft) waypoints, one
    point every 5 s; legs [(seconds, along, alt)], the first at 0 s."""
    pts = []
    for (s0, a0, h0), (s1, a1, h1) in zip(legs, legs[1:]):
        for i in range(int((s1 - s0) / 5)):
            f = i * 5 / (s1 - s0)
            rate = (h1 - h0) / (s1 - s0) * 60
            pts.append(gate_point(s0 + i * 5, a0 + (a1 - a0) * f, 0.0, round(h0 + (h1 - h0) * f), H16, rate))
    s, a, h = legs[-1]
    pts.append(gate_point(s, a, 0.0, h, H16, 0))
    pts[0][8] = {"flight": flight, "category": "A3"}
    return {"icao": hx, "timestamp": t0, "trace": pts}


def mlat(doc):
    """doc as MLAT positions: no track, no geometric altitude or rate."""
    for p in doc["trace"]:
        p[5], p[9], p[10], p[11] = None, "mlat", None, None
    return doc


class MlatMode(unittest.TestCase):
    """[candidates] mlat: true (default) lists MLAT movements, false ignores MLAT."""

    def setUp(self):
        saved = cs.gates.MLAT_ON
        self.addCleanup(setattr, cs, "MLAT_ON", saved)

    def doc(self, mlat=True):
        doc = pass_trace(T0, -5, -1, 900, 200, H16, -700)
        append_pass(doc, pass_trace(T0 + 100, -1, 4, 200, 900, H16, 1500))
        doc = with_flight(doc, "ANA4701")
        if mlat:
            for p in doc["trace"]:
                p[9] = "mlat"
        return doc

    def run_doc(self, doc):
        st = {"movements": [], "aircraft": {}, "started": T0}
        gates.record_movements(st, "86dd00", gates.detect_movements(doc), T0 + 300)
        return st

    def test_on_lists_mlat_but_never_counts_it_or_makes_a_go_around(self):
        cs.gates.MLAT_ON = True
        st = self.run_doc(self.doc())
        self.assertEqual([(m[1], m[8]) for m in st["movements"]], [("arr", "mlat"), ("dep", "mlat")])
        ev = events_of(st, T0 + 300)
        s = summary(st, T0 + 300, ev)
        self.assertEqual((s["arrivals"], s["departures"], s["arrivals_mlat"], s["departures_mlat"], s["go_arounds"]),
                         (0, 0, 1, 1, 0))
        rows = history.public_movements_from(ev, T0 + 300)["movements"]
        self.assertEqual([(r["kind"], r["src"]) for r in rows], [("dep", "mlat"), ("arr", "mlat")])
        self.assertTrue(history.movement_lines(st["movements"], set())[0].endswith("\tmlat\n"))
        # MLAT is never judged: no final of its own
        self.assertEqual(finals.episodes(self.doc(), 0.0, now=T0 + 900), [])
        # ADS-B is untouched
        st = self.run_doc(self.doc(mlat=False))
        ev = events_of(st, T0 + 300)
        self.assertEqual((summary(st, T0 + 300, ev)["arrivals_mlat"], ev[0]["src"]), (0, "adsb"))

    def test_off_ignores_mlat(self):
        cs.gates.MLAT_ON = False
        self.assertEqual(gates.detect_movements(self.doc()), [])
        snap = {"now": T0, "aircraft": [
            {"hex": "86dd00", "type": "mlat", "lat": cs.airport.ARP_LAT, "lon": cs.airport.ARP_LON, "alt_baro": 1000},
            {"hex": "8681b7", "type": "adsb_icao", "lat": cs.airport.ARP_LAT, "lon": cs.airport.ARP_LON, "alt_baro": 1000}]}
        self.assertEqual(gates.candidates(snap), ["8681b7"])
        cs.gates.MLAT_ON = True
        self.assertEqual(sorted(gates.candidates(snap)), ["8681b7", "86dd00"])

    def test_older_movements_read_as_adsb(self):
        self.assertEqual(common.move_src([T0, "arr", "16", "abcdef", None, None, None, False]), "adsb")
        self.assertEqual(common.move_src([T0, "arr", "16", "abcdef"]), "adsb")

    def test_config_value(self):
        self.assertIs(cs.parse_config({"airport": {"icao": "RJFF"}})["candidates"]["mlat"], True)
        cfg = cs.parse_config({"airport": {"icao": "RJFF"}, "candidates": {"mlat": False}})
        self.assertIs(cfg["candidates"]["mlat"], False)
        for bad in ("movements", "all", "on", 1):
            with self.assertRaises(cs.ConfigError):
                cs.parse_config({"airport": {"icao": "RJFF"}, "candidates": {"mlat": bad}})


class MlatTrack(unittest.TestCase):
    def test_fill_tracks(self):
        doc = mlat(pass_trace(T0, -5.5, 0.5, 950, 0, H16, -700))
        got = airport.fill_tracks(doc["trace"])
        self.assertIsNone(got[0][5])            # nothing before it
        for p in got[1:]:
            self.assertAlmostEqual(p[5], H16, delta=0.5)
        self.assertIsNone(doc["trace"][1][5])   # the input is not changed

    def test_kept_or_left_empty(self):
        a = gate_point(0, -5.0, 0, 900, H16, -700)
        self.assertIs(airport.fill_tracks([a])[0], a)
        # too close (0.1 km), too long ago (70 s), and malformed points
        near = [gate_point(0, -5.0, 0, 900, None, -700), gate_point(5, -4.9, 0, 880, None, -700)]
        old = [gate_point(0, -5.0, 0, 900, None, -700), gate_point(70, -3.0, 0, 500, None, -700)]
        self.assertIsNone(airport.fill_tracks(near)[1][5])
        self.assertIsNone(airport.fill_tracks(old)[1][5])
        self.assertEqual(airport.fill_tracks([[1, "x"], None]), [[1, "x"], None])
        self.assertEqual(airport.fill_tracks(None), [])

    def test_mlat_go_around_is_listed_not_found(self):
        # RJTT 2026-11-20 JAL692 in RJFF's frame: MLAT only, down the 16 final to
        # 300 ft 2.5 km out and climbing out over the runway. The movements are
        # found (filled tracks), but MLAT never makes a go-around (since 2026-12).
        doc = mlat(path(T0, [(0, -12.0, 2500), (150, -2.5, 300), (200, -1.0, 250), (260, 2.0, 1500)]))
        st = {}
        gates.record_movements(st, doc["icao"], gates.detect_movements(doc), T0 + 300)
        self.assertEqual([(m[1], m[2], m[8]) for m in st["movements"]], [("arr", "16", "mlat"), ("dep", "16", "mlat")])
        self.assertEqual(finals.go_arounds(finals.episodes(doc, 0.0, now=T0 + 900)), [])

    def test_mlat_missed_approach_is_not_found(self):
        doc = mlat(path(T0, [(0, -15.0, 2500), (120, -7.5, 1050), (200, -5.0, 2700)]))
        self.assertEqual(legacy.detect_missed(cs, doc), [])


class MissedApproach(unittest.TestCase):
    def tearDown(self):
        cs.configure(RJFF)

    def test_given_up_before_the_gate(self):
        # RJFF 2026-11-24 AAR132, its second approach: down the 16 final to about
        # 1050 ft 7.5 km out, then up to 2700 ft; no arrival, a go-around given
        # up before the gate (0.12's detect_missed, kept for the tools, agrees)
        doc = path(T0, [(0, -15.0, 2500), (120, -7.5, 1050), (200, -5.0, 2700)])
        self.assertEqual(gates.detect_movements(doc), [])
        ev = legacy.detect_missed(cs, doc)
        t, rwy, flight, gs, cat, info = ev[0]
        self.assertEqual((rwy, flight, cat, info["low_ft"], info["km"]), ("16", "AAR132", "A3", 1050, 7.5))
        ga, = finals.go_arounds(finals.episodes(doc, 0.0, now=T0 + 900))
        self.assertEqual((ga["rwy"], ga["flight"]), ("16", "AAR132"))
        self.assertIsNone(finals.gate_time(doc, ga, 0.0))

    def test_joined_off_the_track_then_climbed_aligned(self):
        # RJFF 2026-12-26 JAL323: base turn outside the gate onto the 34 final, down
        # to about 700 ft 5.6 km out still 20-27 deg off the runway track, then up
        # once aligned. No arrival (not aligned while coming down), so only here.
        def leg(t, a0, c0, h0, a1, c1, h1, trk, n):
            return [gate_point(t + i * 5, a0 + (a1 - a0) * i / n, c0 + (c1 - c0) * i / n,
                               round(h0 + (h1 - h0) * i / n), trk, (h1 - h0) / (n * 5) * 60) for i in range(n)]
        down = leg(0, 6.9, 1.8, 1450, 5.6, 0.0, 705, H34 + 25, 14) + [gate_point(70, 5.6, 0.0, 705, H34 + 22, -500)]
        up = leg(80, 5.4, 0.0, 780, 3.3, 0.0, 1980, H34, 6) + [gate_point(110, 3.3, 0.0, 1980, H34, 1200)]
        doc = {"icao": "846444", "timestamp": T0, "trace": down + up}
        doc["trace"][0][8] = {"flight": "JAL323", "category": "A5"}
        ev = legacy.detect_missed(cs, doc)
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0][1], ev[0][2], ev[0][5]["low_ft"]), ("34", "JAL323", 705))
        # the same descent, then climbing away across the final: no missed approach
        away = leg(80, 5.6, -0.1, 780, 5.6, -2.0, 1980, H34 + 70, 6) + [gate_point(110, 5.6, -2.2, 1980, H34 + 70, 1200)]
        self.assertEqual(legacy.detect_missed(cs, {"icao": "846444", "timestamp": T0, "trace": down + away}), [])

    def test_a_dip_in_the_climb_is_one_missed_approach(self):
        # TWB235 2026-11-19: up 500 ft, down a little, up again
        doc = path(T0, [(0, -15.0, 2500), (120, -8.5, 1200), (150, -7.5, 1800), (180, -6.5, 1650), (240, -4.0, 2600)])
        self.assertEqual(len(legacy.detect_missed(cs, doc)), 1)

    def test_not_a_missed_approach(self):
        cases = {
            # straight in and landed
            "landed": path(T0, [(0, -15.0, 2500), (200, -2.0, 100)]),
            # level at 2000 ft on the final, then down: no climb
            "level": path(T0, [(0, -15.0, 2000), (60, -12.0, 2000), (200, -2.0, 100)]),
            # joining the final from above 2000 ft and climbing back: never down to 2000 ft
            "high": path(T0, [(0, -15.0, 3500), (60, -12.0, 2100), (120, -10.0, 3000)]),
            # up only 400 ft
            "small": path(T0, [(0, -15.0, 2500), (120, -7.5, 1050), (160, -6.5, 1450)]),
        }
        for name, doc in cases.items():
            with self.subTest(name):
                self.assertEqual(legacy.detect_missed(cs, doc), [])

    def test_take_off_is_not_on_a_final(self):
        # off the runway at its far end region and climbing over the other end's final, outbound
        doc = pass_trace(T0, -1, 5, 100, 1500, H16, 2400)
        self.assertEqual(legacy.detect_missed(cs, doc), [])
        doc = pass_trace(T0, 1, -5, 1200, 100, H34, -700)
        doc["trace"] += [gate_point(p[0] + 100, -5 - i * 0.5, 0.0, 100 + i * 200, H34, 2400)
                         for i, p in enumerate(pass_trace(0, 0, 1, 0, 0, H34, 0)["trace"][:6])]
        self.assertEqual(legacy.detect_missed(cs, doc), [])

    def test_a_go_around_in_the_gate_counts_once(self):
        # low on the final to 300 ft 2.5 km out, then the climb through the gate
        doc = path(T0, [(0, -12.0, 2500), (150, -2.5, 300), (200, -1.0, 250), (260, 2.0, 1500)])
        ga, = finals.go_arounds(finals.episodes(doc, 0.0, now=T0 + 900))
        self.assertIsNotNone(finals.gate_time(doc, ga, 0.0))      # through the gate: not missed

    def test_rotorcraft_and_off(self):
        doc = path(T0, [(0, -15.0, 2500), (120, -7.5, 1050), (200, -5.0, 2700)])
        doc["trace"][0][8]["category"] = "A7"
        self.assertEqual(finals.go_arounds(finals.episodes(doc, 0.0, now=T0 + 900)), [])

    def test_history_and_public(self):
        doc = path(T0, [(0, -15.0, 2500), (120, -7.5, 1050), (200, -5.0, 2700)])
        ga, = finals.go_arounds(finals.episodes(doc, 0.0, now=T0 + 900))
        row = dict(ga, key="71c510|16|%d" % round(ga["t"]), gate_t=finals.gate_time(doc, ga, 0.0))
        h = history.update_history([], {"movements": [], "finals": [row]}, T0 + 300, None, lambda hx: doc)
        self.assertEqual(h[0]["missed"], {"low_ft": ga["low_ft"], "km": ga["low_km"]})
        self.assertIsNone(h[0]["climb_after_s"])
        pub = history.public_history(h, T0 + 300)["go_arounds"][0]
        self.assertEqual((pub["missed"], pub["kind"]), (h[0]["missed"], "go_around"))

    def test_a_missed_approach_climb_into_the_gate_is_no_departure(self):
        # KAL777 RJFF 2026-12-20: given up 6.9 km out, its climb came into the
        # gate and made a departure 4 s before the go-around
        ga = {"t": T0 + 4, "hex": "71c711", "flight": "KAL777", "rwy": "16", "missed": {"low_ft": 1027, "km": 6.9}}
        moves = [[T0, "dep", "16", "71c711", "KAL777"],
                 [T0 + legacy.MISSED_DEP_S + 10, "dep", "16", "71c711", "KAL777"],    # later: a departure of its own
                 [T0 + 1, "dep", "16", "aaaaaa", "ANA1"]]                         # another aircraft
        self.assertEqual(legacy.ga_movement_keys(cs, [ga], moves), {("71c711", "dep", T0)})     # 0.12's, for the tools
        self.assertEqual(legacy.ga_movement_keys(cs, [ga]), set())
        # 1.0: the climb is inside the go-around's final, so it is no departure
        row = {"key": "71c711|16|%d" % (T0 + 4), "hex": "71c711", "rwy": "16", "outcome": "go_around",
               "t": T0 + 4, "gate_t": None, "start": T0 - 300, "release": T0 + 60, "flight": "KAL777"}
        rows = finals.events([row], moves, {}, T0 + 300)
        self.assertEqual(sorted((r["kind"], r["hex"], r["t"]) for r in rows),
                         sorted([("ga", "71c711", T0 + 4), ("dep", "71c711", T0 + legacy.MISSED_DEP_S + 10),
                                 ("dep", "aaaaaa", T0 + 1)]))

    def test_config(self):
        cfg = cs.parse_config({"airport": {"icao": "RJFF"}, "go_around": {"missed_approach": False, "ma_max_ft": 2500}})
        self.assertEqual(cfg["go_around"]["ma_max_ft"], 2500)
        self.assertNotIn("missed_approach", cfg["go_around"])   # 0.12's switch: accepted, dropped


class Wind(unittest.TestCase):
    def test_parse_metar_wind(self):
        w = airport.parse_metar_wind("RJFF 130800Z 33018G28KT 290V360 9999 FEW030 18/10 Q1021\n")
        self.assertEqual((w["dir"], w["spd"], w["gust"], w["unit"]), (330, 18, 28, "kt"))
        self.assertTrue(w["raw"].startswith("RJFF 130800Z"))
        self.assertEqual(airport.parse_metar_wind("RJFF 130800Z VRB02KT CAVOK 18/10 Q1021")["dir"], None)
        self.assertEqual(airport.parse_metar_wind("RJFF 130800Z 00000KT CAVOK")["spd"], 0)
        self.assertIsNone(airport.parse_metar_wind("RJFF 130800Z 9999 FEW030"))
        self.assertIsNone(airport.parse_metar_wind(None))

    def test_wind_components(self):
        # 18 kt from 330 on runway 34 (330.3 true): all headwind
        self.assertEqual(airport.wind_components({"dir": 330, "spd": 18}, "34"), {"head": 18, "cross": 0, "from": None})
        # same wind on 16: all tailwind
        self.assertEqual(airport.wind_components({"dir": 330, "spd": 18}, "16")["head"], -18)
        # 90 deg right of runway 34's track
        self.assertEqual(airport.wind_components({"dir": 60, "spd": 10}, "34"), {"head": 0, "cross": 10, "from": "R"})
        self.assertEqual(airport.wind_components({"dir": 240, "spd": 10}, "34")["from"], "L")
        self.assertIsNone(airport.wind_components({"dir": None, "spd": 3}, "34"))
        self.assertIsNone(airport.wind_components(None, "16"))


class History(unittest.TestCase):
    def ga_state(self, extra_moves=()):
        moves = [[T0, "arr", "34", "789288", "HGB308"], [T0 + 65, "dep", "34", "789288", "HGB308"]]
        moves += [list(m) for m in extra_moves]
        return {"started": T0, "aircraft": {}, "movements": moves, "finals": finals_rows(moves, T0 + 120)}

    def test_trace_read_once_per_aircraft_and_run(self):
        st = self.ga_state()
        # a second go-around of the same aircraft 20 minutes later
        g = st["finals"][0]
        st["finals"].append(dict(g, t=g["t"] + 1200, key="789288|34|%d" % (g["t"] + 1200)))
        reads = []
        h = history.update_history([], st, T0 + 1500, None, lambda hx: reads.append(hx) or self.doc(T0 + 1500))
        self.assertEqual(len(h), 2)
        self.assertEqual(reads, ["789288"])

    def doc(self, t_to=T0 + 3600):
        pts = [gate_point(dt, -5 + dt / 600, 0, 900, H34, -500) for dt in range(-600, int(t_to - T0), 5)]
        return {"icao": "789288", "timestamp": T0, "trace": pts}

    def test_new_entry_with_fresh_metar(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 120, "RJFF 130400Z 33018G28KT 9999", lambda hx: self.doc(T0 + 120))
        self.assertEqual(len(h), 1)
        e = h[0]
        self.assertEqual((e["id"], e["flight"], e["rwy"], e["climb_after_s"]), (f"789288-{int(T0 + 65)}", "HGB308", "34", 65))
        self.assertEqual(e["wind"]["gust"], 28)
        self.assertEqual(e["wind_rwy"]["head"], 18)
        self.assertEqual(e["outcome"], {"status": "pending"})
        self.assertIsNone(e["qnh"])
        self.assertFalse(e["done"])
        # track starts TRACK_BEFORE_S before the approach and is thinned
        self.assertEqual(e["track_from"], T0 - history.TRACK_BEFORE_S)
        self.assertEqual(e["track"][0][0], 0)
        self.assertTrue(all(b[0] - a[0] >= history.TRACK_STEP_S for a, b in zip(e["track"], e["track"][1:])))

    def test_speed_and_category_are_kept(self):
        moves = [[T0, "arr", "34", "789288", "HGB308", 132, "A3"], [T0 + 65, "dep", "34", "789288", "HGB308", 140, "A3"]]
        st = {"started": T0, "aircraft": {}, "movements": moves, "finals": finals_rows(moves, T0 + 120)}
        h = history.update_history([], st, T0 + 120, None, lambda hx: None)
        self.assertEqual((h[0]["gs"], h[0]["category"]), (132, "A3"))
        self.assertEqual(history.public_history(h, T0 + 120)["go_arounds"][0]["gs"], 132)

    def test_qnh_used_by_the_gate_is_kept(self):
        h = history.update_history([], self.ga_state(), T0 + 120, None, lambda hx: None, qnh=982.0)
        self.assertEqual(h[0]["qnh"], 982.0)
        self.assertEqual(history.public_history(h, T0 + 120)["go_arounds"][0]["qnh"], 982.0)

    def test_done_is_public(self):
        # consumers (e.g. a follow-up post) wait for the settled outcome and track
        h = history.update_history([], self.ga_state(), T0 + 120, None, lambda hx: None)
        self.assertIs(history.public_history(h, T0 + 120)["go_arounds"][0]["done"], False)
        h[0]["done"] = True
        self.assertIs(history.public_history(h, T0 + 120)["go_arounds"][0]["done"], True)

    def test_old_go_around_gets_no_metar(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 65 + history.METAR_FRESH_S + 1, "RJFF 130400Z 33018KT", lambda hx: None)
        self.assertIsNone(h[0]["wind"])
        self.assertIsNone(h[0]["wind_rwy"])

    def test_landed_then_settled(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        h = history.update_history([], st, T0 + 700, None, lambda hx: self.doc(T0 + 300))  # trace_full lags
        self.assertEqual(h[0]["outcome"], {"status": "landed", "t": T0 + 600, "rwy": "34"})
        self.assertFalse(h[0]["done"])
        n = len(h[0]["track"])
        history.update_history(h, st, T0 + 600 + history.TRACK_AFTER_S + history.SETTLE_S, None, lambda hx: self.doc())
        self.assertTrue(h[0]["done"])
        self.assertGreater(len(h[0]["track"]), n)
        # settled entries are left alone
        frozen = json.dumps(h)
        history.update_history(h, {"movements": []}, T0 + 99999, None, lambda hx: None)
        self.assertEqual(json.dumps(h), frozen)

    def test_lagging_trace_full_delays_settling(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        end = T0 + 600 + history.TRACK_AFTER_S
        h = history.update_history([], st, end + history.SETTLE_S, None, lambda hx: self.doc(T0 + 300))
        self.assertFalse(h[0]["done"])                 # trace_full stops before the landing
        n = len(h[0]["track"])
        history.update_history(h, st, end + history.SETTLE_S + 300, None, lambda hx: self.doc())
        self.assertTrue(h[0]["done"])                  # rewritten: settled with the whole track
        self.assertTrue(h[0]["track_full"])
        self.assertGreater(len(h[0]["track"]), n)

    def test_trace_that_never_reaches_the_end_settles_late(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        end = T0 + 600 + history.TRACK_AFTER_S
        h = history.update_history([], st, end + history.SETTLE_MAX_S - 1, None, lambda hx: self.doc(T0 + 300))
        self.assertFalse(h[0]["done"])
        history.update_history(h, st, end + history.SETTLE_MAX_S, None, lambda hx: self.doc(T0 + 300))
        self.assertTrue(h[0]["done"])
        self.assertFalse(h[0]["track_full"])

    def test_short_track_settled_by_the_old_rule_is_repaired_once(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        end = T0 + 600 + history.TRACK_AFTER_S
        h = history.update_history([], st, T0 + 700, None, lambda hx: self.doc(T0 + 300))
        h[0]["done"] = True                            # as settled before track_full existed
        n = len(h[0]["track"])
        history.update_history(h, st, end + 3600, None, lambda hx: self.doc())
        self.assertGreater(len(h[0]["track"]), n)
        self.assertTrue(h[0]["track_full"])

        def no_read(hx):
            raise AssertionError("trace read again")
        history.update_history(h, st, end + 7200, None, no_read)

    def test_old_short_track_is_left_when_the_trace_is_gone(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        h = history.update_history([], st, T0 + 700, None, lambda hx: self.doc(T0 + 300))
        h[0]["done"] = True
        track = list(h[0]["track"])

        def no_read(hx):
            raise AssertionError("trace read after WINDOW_S")
        history.update_history(h, st, T0 + 600 + history.TRACK_AFTER_S + common.WINDOW_S + 1, None, no_read)
        self.assertEqual((h[0]["track"], h[0]["track_full"]), (track, False))

    def test_second_go_around(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"], [T0 + 660, "dep", "34", "789288", "HGB308"]])
        h = history.update_history([], st, T0 + 700, None, lambda hx: None)
        self.assertEqual([e["outcome"]["status"] for e in h], ["again", "pending"])

    def test_landing_that_turns_into_a_go_around_is_rejudged(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        h = history.update_history([], st, T0 + 620, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"]["status"], "landed")
        st["movements"].append([T0 + 660, "dep", "34", "789288", "HGB308"])
        st["finals"] = finals_rows(st["movements"], T0 + 700)      # that final ends in a climb after all
        history.update_history(h, st, T0 + 700, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"]["status"], "again")

    def test_not_landed_after_an_hour(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 65 + history.OUTCOME_WAIT_S + 1, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"], {"status": "not_landed", "within_s": history.OUTCOME_WAIT_S})

    def test_state_lost_keeps_a_landing_already_found(self):
        st = self.ga_state([[T0 + 600, "arr", "34", "789288", "HGB308"]])
        h = history.update_history([], st, T0 + 620, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"]["status"], "landed")
        # rebooted before it settled: a new state, no movements from before
        new = {"started": T0 + 7200, "aircraft": {}, "movements": [], "go_arounds": []}
        history.update_history(h, new, T0 + 7260, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"], {"status": "landed", "t": T0 + 600, "rwy": "34"})
        self.assertTrue(h[0]["done"])

    def test_state_lost_while_pending_is_unknown_not_not_landed(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 120, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"]["status"], "pending")
        new = {"started": T0 + 7200, "aircraft": {}, "movements": [], "go_arounds": []}
        history.update_history(h, new, T0 + 7260, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"], {"status": "unknown"})

    def test_state_lost_but_the_landing_rebuilt_from_traces_counts(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 120, None, lambda hx: None)
        # the state rebuilt from readsb's traces (Docker: they outlived it)
        moves = st["movements"] + [[T0 + 900, "arr", "34", "789288", "HGB308"]]
        new = {"started": T0 + 3000, "aircraft": {}, "movements": moves[2:], "finals": finals_rows(moves, T0 + 3000)}
        history.update_history(h, new, T0 + 3060, None, lambda hx: None)
        self.assertEqual(h[0]["outcome"]["status"], "landed")

    def test_history_outlives_the_24h_state(self):
        st = self.ga_state()
        h = history.update_history([], st, T0 + 120, None, lambda hx: None)
        history.update_history(h, {"movements": [], "go_arounds": []}, T0 + 3 * 86400, None, lambda hx: None)
        self.assertEqual(len(h), 1)
        history.update_history(h, st, T0 + 3 * 86400, None, lambda hx: None)
        self.assertEqual(len(h), 1)   # not added twice

    def test_public_history_newest_first(self):
        hist = [{"id": "a", "t": 1, "done": True, "track_full": True}, {"id": "b", "t": 2, "done": False}]
        out = history.public_history(hist, 5)
        self.assertEqual([g["id"] for g in out["go_arounds"]], ["b", "a"])
        self.assertNotIn("track_full", out["go_arounds"][1])   # internal

    def test_second_go_around_of_the_same_airframe(self):
        hist = [{"id": "a", "hex": "aaaaaa", "t": T0}, {"id": "b", "hex": "bbbbbb", "t": T0 + 60},
                {"id": "c", "hex": "aaaaaa", "t": T0 + 1200}, {"id": "d", "hex": "aaaaaa", "t": T0 + 3000},
                {"id": "e", "hex": "aaaaaa", "t": T0 + 3000 + history.SAME_AIRFRAME_S + 1}]
        self.assertEqual(history.airframe_nth(hist), {"a": 1, "b": 1, "c": 2, "d": 3, "e": 1})
        out = history.public_history(hist, T0)["go_arounds"]
        self.assertEqual([(g["id"], g["nth"]) for g in out], [("e", 1), ("d", 3), ("c", 2), ("b", 1), ("a", 1)])
        # the same airframe on another flight starts again at 1
        hist = [{"id": "a", "hex": "aaaaaa", "flight": "ANA1077", "t": T0},
                {"id": "b", "hex": "aaaaaa", "flight": "ANA1278", "t": T0 + 1800},
                {"id": "c", "hex": "aaaaaa", "flight": "ANA1278", "t": T0 + 2400}]
        self.assertEqual(history.airframe_nth(hist), {"a": 1, "b": 1, "c": 2})

    def test_extract_track_ground_and_bounds(self):
        C_LAT, C_LON = cs.airport.RUNWAYS[0]["lat"], cs.airport.RUNWAYS[0]["lon"]     # the track's origin
        doc = {"timestamp": T0, "trace": [
            [0, C_LAT, C_LON, "ground"], [3, C_LAT, C_LON, 100],
            [20, C_LAT, C_LON, 200], [40, None, None, 300], [500, C_LAT, C_LON, 400]]}
        self.assertEqual(history.extract_track(doc, T0, T0 + 100), [[0, 0.0, 0.0, 0], [20, 0.0, 0.0, 200]])
        self.assertEqual(history.extract_track(None, T0, T0 + 1), [])

    def test_extract_track_leaves_out_mlat(self):
        C_LAT, C_LON = cs.airport.RUNWAYS[0]["lat"], cs.airport.RUNWAYS[0]["lon"]
        p = lambda dt, alt, kind: [dt, C_LAT, C_LON, alt, 140.0, 0.0, 0, 0, None, kind]
        doc = {"timestamp": T0, "trace": [p(0, 300, "adsb_icao"), p(15, 400, "mlat"), p(30, 500, "adsb_icao")]}
        self.assertEqual([q[0] for q in history.extract_track(doc, T0, T0 + 100)], [0, 30])


def write_db(d, name, doc, gz=True):
    raw = json.dumps(doc).encode()
    with open(os.path.join(d, name + ".js"), "wb") as f:
        f.write(gzip.compress(raw) if gz else raw)


class AircraftDb(unittest.TestCase):
    def db(self, d):
        # tar1090-db layout: "8" splits "87" off into a file of its own
        write_db(d, "8", {"children": ["87"], "681B7": ["JA73NR", "B738", "00", "BOEING 737-800"]})
        write_db(d, "87", {"CDE5": ["58-1219", "KC2", "10", "KAWASAKI C-2"], "0001": ["", None]}, gz=False)
        return d

    def test_lookup(self):
        with tempfile.TemporaryDirectory() as d:
            self.db(d)
            self.assertEqual(common.aircraft_info("8681b7", d), {"reg": "JA73NR", "type": "B738"})
            self.assertEqual(common.aircraft_info("87cde5", d), {"reg": "58-1219", "type": "KC2"})
            self.assertEqual(common.aircraft_info("870001", d), {"reg": None, "type": None})
            self.assertEqual(common.aircraft_info("8affff", d), {"reg": None, "type": None})
            self.assertIsNone(common.aircraft_info("abcdef", d))   # no "A" file

    def test_damaged_file_is_as_if_not_there(self):
        good = gzip.compress(json.dumps({"681B7": ["JA73NR", "B738", "00"]}).encode())
        broken = good[:10] + b"\xff" * 8 + good[18:]
        with self.assertRaises(zlib.error):
            gzip.decompress(broken)
        for raw in (broken, gzip.compress(b"[" * 200000)):
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "8.js"), "wb") as f:
                    f.write(raw)
                self.assertIsNone(common.aircraft_info("8681b7", d))

    def test_added_once_and_kept_public(self):
        with tempfile.TemporaryDirectory() as d:
            hist = [{"id": "x", "hex": "8681b7", "t": T0}, {"id": "y", "hex": "abcdef", "t": T0 + 1}]
            history.add_aircraft(hist, d)                      # empty directory: retried later
            self.assertNotIn("reg", hist[0])
            self.db(d)
            history.add_aircraft(hist, d)
            self.assertEqual((hist[0]["reg"], hist[0]["type"]), ("JA73NR", "B738"))
            self.assertNotIn("reg", hist[1])
            hist[0]["reg"] = "kept"
            history.add_aircraft(hist, d)                      # looked up once
            self.assertEqual(hist[0]["reg"], "kept")
            out = history.public_history(hist, T0)["go_arounds"]
            self.assertEqual([(g["reg"], g["type"]) for g in out], [(None, None), ("kept", "B738")])

    def test_config_key(self):
        with open(RJFF_TOML, "rb") as f:
            doc = tomllib.load(f)
        doc.setdefault("paths", {})["aircraft_db"] = "/usr/local/share/tar1090/git-db/db"
        self.assertEqual(cs.parse_config(doc)["paths"]["aircraft_db"], "/usr/local/share/tar1090/git-db/db")


class MovementsOut(unittest.TestCase):
    def state(self):
        return {"movements": [
            [T0, "arr", "16", "8681b7", "ANA240", 140, "A3"],
            [T0 + 120, "dep", "16", "8681b7", "ANA240", 150, "A3"],     # its go-around
            [T0 + 600, "arr", "16", "abcdef", None],                    # older 5-field entry
            [T0 + 900, "dep", "34", "87cde5", "CJ01", 160, "A5"],
        ]}

    def test_newest_first_with_airframe_and_go_around(self):
        with tempfile.TemporaryDirectory() as d:
            AircraftDb().db(d)
            st = self.state()
            history.update_airframes(st, d)
            self.assertEqual(st["airframes"], {"8681b7": ["JA73NR", "B738"], "87cde5": ["58-1219", "KC2"]})
            doc = history.public_movements_from(events_of(st, T0 + 1000), T0 + 1000)
        self.assertEqual(doc["window_s"], common.WINDOW_S)
        m = doc["movements"]
        # the go-around's arrival and climb are one "ga" row at its time
        self.assertEqual([(x["t"], x["kind"]) for x in m], [(T0 + 900, "dep"), (T0 + 600, "arr"), (T0 + 120, "ga")])
        self.assertEqual(m[0], {"t": T0 + 900, "kind": "dep", "rwy": "34", "hex": "87cde5", "flight": "CJ01",
                                "gs": 160, "category": "A5", "reg": "58-1219", "type": "KC2", "ga": None,
                                "src": "adsb"})
        self.assertEqual((m[1]["flight"], m[1]["reg"], m[1]["ga"], m[1]["decided"]), (None, None, None, True))
        self.assertEqual(m[2], {"t": T0 + 120, "kind": "ga", "rwy": "16", "hex": "8681b7", "flight": "ANA240",
                                "gs": 140, "category": "A3", "reg": "JA73NR", "type": "B738",
                                "ga": "8681b7-1800000120", "final": False, "src": "adsb",
                                "gate_t": T0, "key": "8681b7|16|1800000120"})

    def test_missed_approach_row(self):
        # given up before the gate: no movements of its own, one "ga" row
        row = {"key": "8681b7|16|%d" % (T0 + 300), "hex": "8681b7", "rwy": "16", "outcome": "go_around",
               "t": T0 + 300, "gate_t": None, "start": T0, "release": T0 + 360, "flight": "SKY508"}
        st = {"movements": [[T0 + 900, "arr", "16", "8681b7", "SKY508", 131, "A3"]],
              "airframes": {"8681b7": ["JA738A", "B38M"]}, "aircraft": {}, "started": T0}
        st["finals"] = [row] + finals_rows(st["movements"], T0 + 1000)
        ev = events_of(st, T0 + 1000, rebuild=False)
        m = history.public_movements_from(ev, T0 + 1000)["movements"]
        self.assertEqual([(x["t"], x["kind"]) for x in m], [(T0 + 900, "arr"), (T0 + 300, "ga")])
        self.assertEqual((m[1]["final"], m[1]["ga"], m[1]["reg"]), (True, "8681b7-1800000300", "JA738A"))
        s = summary(st, T0 + 1000, ev)
        self.assertEqual((s["arrivals"], s["go_arounds"]), (1, 1))     # the landing still counts

    def test_airframes_follow_the_movements(self):
        with tempfile.TemporaryDirectory() as d:
            st = self.state()
            history.update_airframes(st, d)                    # empty directory: nothing yet, retried
            self.assertEqual(st["airframes"], {})
            AircraftDb().db(d)
            history.update_airframes(st, d)
            st["airframes"]["8681b7"] = ["kept", "B738"]
            st["movements"] = st["movements"][:2]         # the others left the window
            history.update_airframes(st, d)
        self.assertEqual(st["airframes"], {"8681b7": ["kept", "B738"]})

    def test_window_and_no_history(self):
        now = T0 + common.WINDOW_S + 300
        doc = history.public_movements_from(events_of(self.state(), now), now)
        self.assertEqual([x["t"] for x in doc["movements"]], [T0 + 900, T0 + 600])
        self.assertEqual(history.public_movements_from(events_of({}, T0), T0)["movements"], [])

    def test_config_key(self):
        with open(RJFF_TOML, "rb") as f:
            doc = tomllib.load(f)
        paths = doc.setdefault("paths", {})
        paths["summary"] = "/srv/out/summary.json"
        self.assertEqual(cs.parse_config(doc)["paths"]["movements"], "/srv/out/movements.json")   # next to it
        paths["movements"] = "/srv/toganomon/movements.json"
        self.assertEqual(cs.parse_config(doc)["paths"]["movements"], "/srv/toganomon/movements.json")
        paths["movements"] = ""
        self.assertIsNone(cs.parse_config(doc)["paths"]["movements"])                             # off

def metar_at(t, rest):
    """METAR text observed at epoch t."""
    return time.strftime("RJFF %d%H%MZ ", time.gmtime(t)) + rest


class Qnh(unittest.TestCase):
    def test_parse_q_and_a(self):
        self.assertEqual(airport.parse_metar_qnh(metar_at(T0, "14013KT 9999 17/13 Q1016"), T0 + 600), 1016.0)
        self.assertEqual(airport.parse_metar_qnh(metar_at(T0, "14013KT 9999 17/13 A2992"), T0), 1013.2)
        self.assertEqual(airport.parse_metar_qnh(metar_at(T0, "14013KT 9999 Q0968 TEMPO 4000"), T0), 968.0)

    def test_unusable(self):
        cases = {
            "no metar": None,
            "no QNH group": metar_at(T0, "14013KT 9999 17/13"),
            "no observation time": "RJFF 14013KT 9999 Q1016",
            "too old": metar_at(T0, "14013KT Q1016"),
            "implausible": metar_at(T0, "14013KT Q0850"),
        }
        for label, text in cases.items():
            with self.subTest(label):
                now = T0 + airport.QNH_MAX_AGE_S + 1 if label == "too old" else T0
                self.assertIsNone(airport.parse_metar_qnh(text, now))

    def test_observation_time_across_a_month_end(self):
        # 31st 23:50Z read just after midnight on the 1st (2027-02-01)
        now = calendar.timegm((2027, 2, 1, 0, 10, 0))
        self.assertEqual(airport.metar_obs_time("RJFF 312350Z 00000KT", now), now - 20 * 60)

    def test_offset(self):
        self.assertEqual(airport.qnh_offset_ft(None), 0.0)
        self.assertAlmostEqual(airport.qnh_offset_ft(980.0), -897.75)
        self.assertAlmostEqual(airport.qnh_offset_ft(1030.0), 452.25)

    def test_deep_low_needs_the_correction(self):
        # 980 hPa: on short final at 300-500 ft the aircraft reports ~1200-1400 ft
        doc = pass_trace(T0, -5, 0, 1400, 1150, H16, -700)
        self.assertEqual(gates.detect_movements(doc), [])
        ev = gates.detect_movements(doc, airport.qnh_offset_ft(980.0))
        self.assertEqual([e[1:3] for e in ev], [("arr", "16")])

    def test_candidates_use_the_offset(self):
        # 500 ft above the limit by pressure altitude, below it after the correction (-891 ft)
        s = snap(T0, {"hex": "abcdef", "lat": cs.airport.ARP_LAT, "lon": cs.airport.ARP_LON, "alt_baro": cs.gates.CANDIDATE_ALT_FT + 500})
        self.assertEqual(gates.candidates(s), [])
        self.assertEqual(gates.candidates(s, airport.qnh_offset_ft(980.0)), ["abcdef"])


class RunwayOf(unittest.TestCase):
    def test_unknown_designator_falls_back_with_a_warning(self):
        import io
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            cs.airport._UNKNOWN_RWY.clear()
            self.assertIs(airport.runway_of("34"), airport.runway_of("16"))
            self.assertIs(airport.runway_of(None), cs.airport.RUNWAYS[0])
            self.assertEqual(sys.stderr.getvalue(), "")
            self.assertIs(airport.runway_of("09"), cs.airport.RUNWAYS[0])
            airport.runway_of("09")
            out = sys.stderr.getvalue()
        finally:
            sys.stderr = err
            cs.airport._UNKNOWN_RWY.clear()
        self.assertEqual(out.count("runway 09 is not configured"), 1)


class HistoryFile(unittest.TestCase):
    def test_missing_is_empty_corrupt_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "go_arounds.json")
            self.assertEqual(history.load_history(p), [])
            for bad in ("{not json", '{"a": 1}'):
                with open(p, "w") as f:
                    f.write(bad)
                self.assertIsNone(history.load_history(p))

    def run_main(self, d, history_text):
        paths = {
            "AIRCRAFT_JSON": os.path.join(d, "aircraft.json"),
            "STATE_PATH": os.path.join(d, "state.json"),
            "OUT_PATH": os.path.join(d, "summary.json"),
            "TRACES_DIR": os.path.join(d, "traces"),
            "GA_LOG": os.path.join(d, "ga.log"),
            "MOVES_LOG": os.path.join(d, "movements.log"),
            "GA_HISTORY": os.path.join(d, "go_arounds.json"),
            "GA_OUT": os.path.join(d, "go-arounds.json"),
            "METAR_PATH": os.path.join(d, "metar.txt"),
        }
        now = time.time()
        with open(paths["AIRCRAFT_JSON"], "w") as f:
            json.dump(snap(now, {"hex": "aaaaaa", "seen": 0}), f)
        with open(paths["GA_HISTORY"], "w") as f:
            f.write(history_text)
        keys = {"AIRCRAFT_JSON": "aircraft", "STATE_PATH": "state", "OUT_PATH": "summary", "TRACES_DIR": "traces",
                "GA_LOG": "log", "MOVES_LOG": "movements_log", "GA_HISTORY": "history", "GA_OUT": "go_arounds", "METAR_PATH": "metar"}
        with open(RJFF_TOML) as f:
            text = f.read().split("[paths]")[0]
        cfg = os.path.join(d, "test.toml")
        with open(cfg, "w") as f:
            f.write(text + "[paths]\n" + "".join(f'{keys[k]} = "{v}"\n' for k, v in paths.items()))
        err = sys.stderr
        try:
            sys.stderr = open(os.devnull, "w")
            rc = cs.main(["-c", cfg])
        finally:
            sys.stderr.close()
            sys.stderr = err
            cs.configure(RJFF)
        return rc, paths

    def test_a_rebuilt_state_gives_the_stats_the_log_before_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            t = int(time.time()) - 600
            with open(os.path.join(d, "movements.log"), "w") as f:
                f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) + "\tarr\t34\tbbbbbb\t-\t-\t-\tadsb\n")
            seen = []
            real = cs.update_stats
            cs.update_stats = lambda *a, **k: seen.append((k["rebuilt"], k["logged"])) or []
            try:
                self.run_main(d, "[]")          # no state: rebuilt
                self.run_main(d, "[]")          # its own state
            finally:
                cs.update_stats = real
            self.assertEqual(seen, [(True, {("bbbbbb", "arr"): [t]}), (False, None)])

    def test_state_copy_kept_and_used(self):
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "state.json")
            found = {}
            st = cs.load_state(sp, T0, found)
            self.assertEqual((st, found["path"]), ({"started": T0, "aircraft": {}}, None))
            cs.save_state(sp, {"started": T0, "aircraft": {"a": {"t": 1, "p": None}}}, False)
            self.assertFalse(os.path.exists(sp + ".1"))
            st = cs.load_state(sp, T0, found)
            self.assertEqual(found["path"], sp)
            cs.save_state(sp, {"started": T0, "aircraft": {"b": {"t": 2, "p": None}}}, True)
            with open(sp + ".1") as f:
                self.assertEqual(list(json.load(f)["aircraft"]), ["a"])     # the one before
            self.assertEqual(os.stat(sp + ".1").st_mode & 0o777, 0o600)
            with open(sp, "w") as f:
                f.write('{"started": 1, "aircr')                             # broken
            import io
            err, sys.stderr = sys.stderr, io.StringIO()
            try:
                st = cs.load_state(sp, T0, found)
            finally:
                sys.stderr = err
            self.assertEqual((list(st["aircraft"]), found["path"]), (["a"], sp + ".1"))
            # read from the copy: the broken file is not kept over the copy
            cs.save_state(sp, st, found["path"] == sp)
            with open(sp + ".1") as f:
                self.assertEqual(list(json.load(f)["aircraft"]), ["a"])
            self.assertEqual(cs._read_state(sp)["aircraft"], st["aircraft"])

    def test_lock_run_lets_one_run_at_a_time(self):
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "sub", "state.json")
            first = cs.lock_run(sp)
            self.assertIsNotNone(first)
            self.assertIsNone(cs.lock_run(sp))
            self.assertEqual(os.stat(sp + ".lock").st_mode & 0o777, 0o600)
            first.close()
            again = cs.lock_run(sp)
            self.assertIsNotNone(again)
            again.close()

    def test_main_skips_while_the_last_run_holds_the_lock(self):
        with tempfile.TemporaryDirectory() as d:
            held = cs.lock_run(os.path.join(d, "state.json"))
            try:
                rc, paths = self.run_main(d, "[]")
            finally:
                held.close()
            self.assertEqual(rc, 0)
            self.assertFalse(os.path.exists(paths["STATE_PATH"]))     # nothing done

    def test_main_keeps_a_corrupt_history(self):
        with tempfile.TemporaryDirectory() as d:
            rc, paths = self.run_main(d, "[{truncated")
            self.assertEqual(rc, 1)
            with open(paths["GA_HISTORY"]) as f:
                self.assertEqual(f.read(), "[{truncated")
            self.assertFalse(os.path.exists(paths["GA_OUT"]))
            with open(paths["OUT_PATH"]) as f:
                self.assertEqual(json.load(f)["total"], 1)   # the rest still runs

    def test_main_moves_an_old_track_to_its_file(self):
        t = time.time() - 40 * 86400
        old = {"id": "aaaaaa-1", "t": t, "arr_t": t - 30, "hex": "aaaaaa", "flight": "TST1", "rwy": "34",
               "track": [[0, -10.0, 0.0, 1500]], "track_from": t - 300, "done": True,
               "outcome": {"status": "landed", "t": t + 600, "rwy": "34"}}
        with tempfile.TemporaryDirectory() as d:
            rc, paths = self.run_main(d, json.dumps([old]))
            self.assertEqual(rc, 0)
            with open(paths["GA_OUT"]) as f:
                g = json.load(f)["go_arounds"][0]
            name = time.strftime("go-arounds-tracks-%Y-%m.json", time.gmtime(t))
            self.assertEqual((g["track"], g["track_file"]), (None, name))
            with open(os.path.join(d, name)) as f:
                self.assertEqual(json.load(f), {"tracks": {"aaaaaa-1": old["track"]}})
            with open(paths["GA_HISTORY"]) as f:
                self.assertEqual(json.load(f)[0]["track"], old["track"])     # the history keeps it

    def test_main_with_a_good_history(self):
        with tempfile.TemporaryDirectory() as d:
            rc, paths = self.run_main(d, "[]")
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.exists(paths["MOVES_LOG"]))   # opened, nothing moved
            with open(paths["GA_OUT"]) as f:
                self.assertEqual(json.load(f)["go_arounds"], [])


class TrackFiles(unittest.TestCase):
    NOW = calendar.timegm((2026, 12, 1, 0, 30, 0))

    def pub(self):
        day = 86400
        g = lambda gid, t, done=True: {"id": gid, "t": t, "done": done, "track": [[0, 1.0, 0.0, 1000]]}
        return {"go_arounds": [
            g("new", self.NOW - 2 * day),
            g("old-open", self.NOW - 40 * day, done=False),
            g("oct31", calendar.timegm((2026, 10, 31, 20, 0, 0))),   # 11/01 05:00 JST: still October (UTC)
            g("sep", calendar.timegm((2026, 9, 10, 0, 0, 0))),
        ]}

    def test_split_old_settled_tracks_by_utc_month(self):
        pub = self.pub()
        files = history.split_tracks(pub, self.NOW, "/x/go-arounds.json")
        by = {g["id"]: g for g in pub["go_arounds"]}
        self.assertIsNotNone(by["new"]["track"])
        self.assertNotIn("track_file", by["new"])
        self.assertIsNotNone(by["old-open"]["track"])        # not settled: stays
        self.assertIsNone(by["oct31"]["track"])
        self.assertEqual(by["oct31"]["track_file"], "go-arounds-tracks-2026-10.json")
        self.assertEqual(by["sep"]["track_file"], "go-arounds-tracks-2026-09.json")
        self.assertEqual(sorted(files), ["go-arounds-tracks-2026-09.json", "go-arounds-tracks-2026-10.json"])
        self.assertEqual(files["go-arounds-tracks-2026-10.json"], {"tracks": {"oct31": [[0, 1.0, 0.0, 1000]]}})

    def test_write_only_what_changed(self):
        with tempfile.TemporaryDirectory() as d:
            st = {}
            files = {"a.json": {"tracks": {"x": [[0]]}}, "b.json": {"tracks": {"y": [[1]]}}}
            self.assertEqual(history.write_track_files(files, st, d), ["a.json", "b.json"])
            self.assertEqual(history.write_track_files(files, st, d), [])
            files["b.json"]["tracks"]["z"] = [[2]]
            self.assertEqual(history.write_track_files(files, st, d), ["b.json"])
            os.remove(os.path.join(d, "a.json"))
            self.assertEqual(history.write_track_files(files, st, d), ["a.json"])     # missing: written again
            with open(os.path.join(d, "b.json")) as f:
                self.assertEqual(json.load(f), {"tracks": {"y": [[1]], "z": [[2]]}})
            del files["a.json"]
            history.write_track_files(files, st, d)
            self.assertEqual(sorted(st["track_files"]), ["b.json"])


class StateFile(unittest.TestCase):
    def test_corrupt_state_starts_fresh(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "state.json")
            with open(p, "w") as f:
                f.write("{not json")
            self.assertEqual(cs.load_state(p, T0), {"started": T0, "aircraft": {}})

    def test_round_trip_keeps_started(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "state.json")
            st = cs.update(cs.load_state(p, T0), snap(T0, {"hex": "aaaaaa", "seen": 0}))
            common.write_atomic(p, json.dumps(st), 0o600)
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)
            again = cs.load_state(p, T0 + 600)
            self.assertEqual(again["started"], T0)
            self.assertIn("aaaaaa", again["aircraft"])
            self.assertEqual([f for f in os.listdir(os.path.dirname(p))], ["state.json"])


class Config(unittest.TestCase):
    BASE = {"airport": {"icao": "XXXX", "arp": [10.0, 20.0]}, "runway": [{"ends": ["09", "27"], "true_track": 90}]}

    def parse(self, **changes):
        doc = json.loads(json.dumps(self.BASE))
        doc.update(changes)
        return cs.parse_config(doc)

    def test_defaults_and_runway_centre(self):
        c = self.parse()
        self.assertEqual(c["gate"]["arr_alt_ft"], 1000)
        self.assertIsNone(c["paths"]["metar"])
        rw = c["runways"][0]
        self.assertEqual((rw["ends"], rw["true_track"], rw["lat"], rw["lon"], rw["gate_along_km"]),
                         (("09", "27"), 90.0, 10.0, 20.0, 6.0))

    def test_rjff_example(self):
        # icao only: the rest comes from the bundled airports.json
        self.assertEqual(RJFF["airport"]["icao"], "RJFF")
        self.assertEqual(RJFF["airport"]["elevation_ft"], 32.0)
        self.assertEqual([r["ends"] for r in RJFF["runways"]], [("16", "34")])
        self.assertEqual(cs.airport.RUNWAY_HDG, {"16": 150.3, "34": 330.3})
        self.assertEqual(RJFF["runways"][0]["gate_cross_km"], 1.1)

    AIRPORTS = {"XXXX": {"arp": [10.0, 20.0], "elevation_ft": 2182, "members": "ignored",
                         "runways": [{"ends": ["18", "36"], "true_track": 172.3, "center": [10.1, 20.0],
                                      "gate_cross_km": 1.2, "members": ["18L/36R", "18R/36L"]}]}}

    def test_airport_from_airports_json(self):
        c = cs.parse_config({"airport": {"icao": "XXXX"}}, self.AIRPORTS)
        self.assertEqual((c["airport"]["arp"], c["airport"]["elevation_ft"]), ([10.0, 20.0], 2182.0))
        rw, = c["runways"]
        self.assertEqual((rw["ends"], rw["true_track"], rw["lat"], rw["gate_cross_km"], rw["gate_along_km"]),
                         (("18", "36"), 172.3, 10.1, 1.2, 6.0))

    def test_configuration_overrides_airports_json(self):
        c = cs.parse_config(self.BASE, self.AIRPORTS)
        self.assertEqual([r["ends"] for r in c["runways"]], [("09", "27")])
        self.assertEqual(c["airport"]["elevation_ft"], 2182.0)       # not given: from the entry
        c = cs.parse_config(dict(self.BASE, airport={"icao": "XXXX", "elevation_ft": 0}), self.AIRPORTS)
        self.assertEqual((c["airport"]["elevation_ft"], c["airport"]["arp"]), (0.0, [10.0, 20.0]))
        # an airport not in airports.json needs everything, but elevation defaults to 0
        c = cs.parse_config(dict(self.BASE, airport={"icao": "YYYY", "arp": [1, 2]}), self.AIRPORTS)
        self.assertEqual(c["airport"]["elevation_ft"], 0.0)
        for doc in ({"airport": {"icao": "YYYY"}}, {"airport": {"icao": "YYYY", "arp": [1, 2]}},
                    {"airport": {"icao": "XXXX"}, "runway": []}):
            with self.subTest(doc), self.assertRaises(cs.ConfigError):
                cs.parse_config(doc, self.AIRPORTS)
        with self.assertRaises(cs.ConfigError):
            cs.parse_config({"airport": {"icao": "XXXX"}}, {"XXXX": {"arp": [1, 2], "runways": []}})

    def test_load_airports(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "airports.json")
            with open(p, "w") as f:
                json.dump({"airports": self.AIRPORTS}, f)
            self.assertEqual(cs.load_airports(p), self.AIRPORTS)
            c = cs.parse_config({"airport": {"icao": "XXXX"}, "paths": {"airports": p}})
            self.assertEqual(c["airport"]["elevation_ft"], 2182.0)
            for bad in ("{", '{"x": 1}', '{"airports": []}'):
                with open(p, "w") as f:
                    f.write(bad)
                with self.subTest(bad), self.assertRaises(cs.ConfigError):
                    cs.load_airports(p)
            # a broken file is an error only when the airport data is needed
            self.assertEqual(cs.parse_config(dict(self.BASE, paths={"airports": p}))["airport"]["elevation_ft"], 0.0)
            with self.assertRaises(cs.ConfigError):
                cs.load_airports(os.path.join(d, "missing.json"))
            search = cs.AIRPORTS_SEARCH
            try:
                cs.AIRPORTS_SEARCH = [os.path.join(d, "none.json")]
                self.assertEqual(cs.load_airports(), {})
            finally:
                cs.AIRPORTS_SEARCH = search

    def test_bundled_airports_json_is_valid(self):
        for icao in cs.load_airports():
            with self.subTest(icao):
                c = cs.parse_config({"airport": {"icao": icao}})
                self.assertTrue(c["runways"])

    def test_errors(self):
        bad = [
            {"airport": {"arp": [1, 2]}},
            {"airport": {"icao": "X", "arp": [1]}},
            {"runway": []},
            {"runway": [{"ends": ["09"], "true_track": 90}]},
            {"runway": [{"ends": ["09", "27"]}]},
            {"runway": [{"ends": ["09", "27"], "true_track": 90}, {"ends": ["27", "09"], "true_track": 270}]},
            {"runway": [{"ends": ["09", "27"], "true_track": 90, "width": 45}]},
            {"gate": {"arr_alt": 900}},
            {"weather": {}},
        ]
        for b in bad:
            with self.subTest(b), self.assertRaises(cs.ConfigError):
                self.parse(**b)

    def test_load_config_reports_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.toml")
            with open(p, "w") as f:
                f.write("[airport\n")
            with self.assertRaises(cs.ConfigError) as e:
                cs.load_config(p)
            self.assertIn(p, str(e.exception))
            with self.assertRaises(cs.ConfigError):
                cs.load_config(os.path.join(d, "missing.toml"))


class Elevation(unittest.TestCase):
    def test_main_measures_the_gates_above_the_airport(self):
        seen = []
        update = cs.update_movements            # the name main calls
        def spy(state, snapshot, alt_offset=0.0):
            seen.append(alt_offset)
            update(state, snapshot, alt_offset)
        cs.update_movements = spy
        try:
            with tempfile.TemporaryDirectory() as d:
                HistoryFile().run_main(d, "[]")
        finally:
            cs.update_movements = update
        self.assertEqual(seen, [-32.0])        # no usable METAR: just the elevation


class CheckRunways(unittest.TestCase):
    def run_check(self, docs):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, doc in enumerate(docs):
                p = os.path.join(d, f"trace_full_{i:06x}.json")
                with open(p, "wb") as f:
                    f.write(gzip.compress(json.dumps(doc).encode()))
                paths.append(p)
            return cs.check_runways(paths)

    def skewed(self, t0, deg, cross, along_from, along_to, n=20):
        """A pass deg off the configured axis, centred cross km to the right."""
        doc = pass_trace(t0, along_from, along_to, 900, 300, 150, -700, n=n)
        for p, i in zip(doc["trace"], range(n)):
            along = along_from + (along_to - along_from) * i / (n - 1)
            x = cross + along * math.tan(math.radians(deg))
            q = gate_point(p[0], along, x, p[3], p[5], p[7])
            p[1], p[2] = q[1], q[2]
        return doc

    def test_matching_runway(self):
        r, = self.run_check([pass_trace(T0, 5, -1, 900, 100, 150, -700), pass_trace(T0, -1, 5, 100, 900, 330, 900)])
        self.assertEqual((r["passes"], r["measured"], r["offset_km"]), (2, 150.3, 0.0))
        self.assertIn(": OK", cs.check_report([r])[0])

    def test_misaligned_runway_is_reported(self):
        r, = self.run_check([self.skewed(T0, 6.0, -0.3, 5, -1), self.skewed(T0, 6.0, -0.3, -1, 5)])
        self.assertEqual(r["passes"], 2)
        self.assertAlmostEqual(r["measured"], 156.3, delta=0.15)
        self.assertAlmostEqual(r["offset_km"], -0.3 + 2 * math.tan(math.radians(6)), delta=0.02)
        line = cs.check_report([r])[0]
        self.assertIn("(+6.0)", line)
        self.assertTrue(line.endswith("CHECK"))

    def test_what_is_not_a_pass(self):
        docs = [
            pass_trace(T0, 5, 4, 900, 800, 150, -700),                 # too short
            pass_trace(T0, 5, -1, 3000, 2500, 150, -700),              # too high
            pass_trace(T0, 5, -1, 900, 100, 150, -700, n=4),           # too few points
            self.skewed(T0, 40.0, 0.0, 2, -2),                         # crossing, not along
            {"timestamp": T0, "trace": "bad"}, None,
        ]
        r, = self.run_check(docs)
        self.assertEqual(r["passes"], 0)
        self.assertIn("no pass", cs.check_report([r])[0])

    def test_gap_splits_a_pass(self):
        doc = pass_trace(T0, 5, -1, 900, 100, 150, -700)
        for p in doc["trace"][10:]:
            p[0] += 120
        r, = self.run_check([doc])
        self.assertEqual(r["passes"], 2)


class TwoRunways(unittest.TestCase):
    """A crossing runway 09/27 1.5 km north of the ARP, next to RJFF's 16/34."""

    def setUp(self):
        doc = {"airport": {"icao": "TEST", "arp": list(RJFF["airport"]["arp"])},
               "runway": [{"ends": ["16", "34"], "true_track": 157},
                          {"ends": ["09", "27"], "true_track": 90,
                           "center": [RJFF["airport"]["arp"][0] + 1.5 / 111.2, RJFF["airport"]["arp"][1]]}]}
        cs.configure(cs.parse_config(doc))

    def tearDown(self):
        cs.configure(RJFF)

    def point(self, rw, along, cross, alt, track, rate):
        ux, uy = math.sin(math.radians(rw["true_track"])), math.cos(math.radians(rw["true_track"]))
        x, y = along * ux + cross * uy, along * uy - cross * ux
        lat = rw["lat"] + y / 111.2
        lon = rw["lon"] + x / (111.2 * math.cos(math.radians(rw["lat"])))
        return [0, lat, lon, alt, 140, track, 0, rate]

    def test_each_runway_has_its_own_gate_and_designators(self):
        r1, r2 = cs.airport.RUNWAYS
        self.assertEqual(gates.classify_point(self.point(r2, 3, 0, 800, 90, -700)), ("arr", "09"))
        self.assertEqual(gates.classify_point(self.point(r2, -3, 0, 800, 270, 900)), ("dep", "27"))
        self.assertEqual(gates.classify_point(self.point(r1, 3, 0, 800, 337, 900)), ("dep", "34"))
        # on 09/27's centreline but flying 16's track: neither
        self.assertIsNone(gates.classify_point(self.point(r2, 4, 0, 800, 157, -700)))
        self.assertEqual(cs.airport.RUNWAY_HDG["27"], 270.0)

    def test_track_and_metadata_use_the_go_around_runway(self):
        r2 = cs.airport.RUNWAYS[1]
        doc = {"timestamp": T0, "trace": [self.point(r2, 2, 0.5, 600, 90, -700)]}
        (_, along, cross, _), = history.extract_track(doc, T0 - 1, T0 + 1, "27")
        self.assertEqual((along, cross), (2.0, 0.5))
        info = history.public_history([], T0)["airport"]
        self.assertEqual([r["ends"] for r in info["runways"]], [["16", "34"], ["09", "27"]])
        self.assertAlmostEqual(info["runways"][1]["center"][0], r2["lat"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
