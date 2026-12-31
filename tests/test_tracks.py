#!/usr/bin/env python3
"""Tests for the saved movement tracks of toganomon.py (save_tracks and
friends; stdlib only), on a made-up airport configured in this module's own
copy of toganomon.py."""
import importlib.util
import json
import math
import os
import sys
import tempfile
import tomllib
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon_tracks", os.path.join(HERE, "..", "toganomon.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
import history  # noqa: E402
import common  # noqa: E402
import tracks  # noqa: E402


def run(state, now, out_dir, done, qnh=None, loader=None, recent=None):
    """save_tracks with the done keys given (and updated) as a dict; recent:
    the trace_recent doc (default none)."""
    state["tracks_done"] = done
    res = cs.save_tracks(state, now, out_dir, qnh, loader, lambda h: recent)
    assert state["tracks_done"] is done
    return res


LAT0, LON0 = 35.0, 135.0           # made-up airport
TRUE_TRACK = 150.0                  # first end "15", second "33"
CONFIG = f"""
[airport]
icao = "ZZZZ"
arp = [{LAT0}, {LON0}]
elevation_ft = 100
[[runway]]
ends = ["15", "33"]
true_track = {TRUE_TRACK}
center = [{LAT0}, {LON0}]
length_m = 3000
"""
T = 1796100000                      # 2026-12-01 04:40 UTC


def latlon(along_km, cross_km, track=TRUE_TRACK):
    """Point at along / cross (+ right) km from the centre for a runway track."""
    ux, uy = math.sin(math.radians(track)), math.cos(math.radians(track))
    x = along_km * ux + cross_km * uy
    y = along_km * uy - cross_km * ux
    return LAT0 + y / cs.airport.KM_PER_DEG, LON0 + x / (cs.airport.KM_PER_DEG * math.cos(math.radians(LAT0)))


def trace(points, t_base=T - 3600):
    """trace_full doc from (t, along, cross, alt, extra) in the first end's frame."""
    out = []
    for t, a, c, alt, *rest in points:
        lat, lon = latlon(a, c)
        obj = rest[0] if rest else None
        typ = rest[1] if len(rest) > 1 else "adsb_icao"
        out.append([t - t_base, lat, lon, alt, 140.0, TRUE_TRACK, 0, -700, obj, typ, None, None, None, None])
    return {"icao": "abc123", "timestamp": t_base, "trace": out}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "c.toml")
        with open(path, "w") as f:
            f.write(CONFIG)
        cs.configure(cs.load_config(path))
        self.out = os.path.join(self.tmp.name, "tracks")

    def tearDown(self):
        self.tmp.cleanup()

    def lines(self):
        path = tracks.track_day_file(self.out, T)
        with open(path) as f:
            return [json.loads(x) for x in f]


class TestCut(Base):
    def test_arrival_on_second_end_is_flipped(self):
        # landing on 33 flies towards the second end: along decreases in
        # the first end's frame; saved along must increase.
        doc = trace([(T - 120, 8.0, 0.5, 2000), (T - 60, 4.0, 0.5, 1000), (T, 1.0, 0.0, "ground")])
        m = [T, "arr", "33", "abc123", "ABC123", 140, "A3", True, "adsb"]
        t0, pts = tracks.cut_track(doc, m, -100)
        self.assertEqual(t0, T - 120)
        self.assertAlmostEqual(pts[0][1], -8.0, places=2)
        self.assertAlmostEqual(pts[0][2], -0.5, places=2)     # was right of 15 -> left of 33
        self.assertLess(pts[0][1], pts[1][1])
        self.assertEqual([p[3] for p in pts], [1900, 900, 0])  # minus the elevation; ground 0

    def test_first_end_keeps_sign(self):
        doc = trace([(T - 60, -4.0, 0.2, 1000), (T, -1.0, 0.0, 200)])
        m = [T, "arr", "15", "abc123"]
        _, pts = tracks.cut_track(doc, m, 0)
        self.assertAlmostEqual(pts[0][1], -4.0, places=2)
        self.assertAlmostEqual(pts[0][2], 0.2, places=2)

    def test_window_and_fields(self):
        doc = trace([(T - tracks.TRK_ARR_BEFORE_S - 10, -40, 0, 9000),
                     (T - 100, -6, 0, 1500, {"nav_altitude_mcp": 3000}),
                     (T - 50, -3, 0, 800, None, "mlat"),
                     (T + tracks.TRK_ARR_AFTER_S + 10, 2, 0, "ground")])
        _, pts = tracks.cut_track(doc, [T, "arr", "15", "abc123"], 0)
        self.assertEqual(len(pts), 2)                          # outside the window left out
        self.assertEqual(pts[0][4:], [140, -700, 0, 3000])
        self.assertEqual(pts[1][6:], [1, 3000])                # MLAT, selected altitude carried

    def test_mcp_before_window_is_carried(self):
        doc = trace([(T - tracks.TRK_ARR_BEFORE_S - 30, -40, 0, 9000, {"nav_altitude_mcp": 4000}),
                     (T - 60, -3, 0, 800)])
        _, pts = tracks.cut_track(doc, [T, "arr", "15", "abc123"], 0)
        self.assertEqual(pts[0][7], 4000)

    def test_bad_points_and_docs(self):
        doc = trace([(T - 60, -3, 0, 800)])
        doc["trace"] += [None, [], ["x", 1, 2, 3], [5.0, None, 1, 100], [10.0, 35.0, 135.0, None]]
        _, pts = tracks.cut_track(doc, [T, "arr", "15", "abc123"], 0)
        self.assertEqual(len(pts), 1)
        self.assertEqual(tracks.cut_track(None, [T, "arr", "15", "abc123"], 0), (None, []))
        self.assertEqual(tracks.cut_track({"timestamp": "x"}, [T, "arr", "15", "abc123"], 0), (None, []))


class TestRun(Base):
    def state(self, *moves):
        return {"movements": list(moves), "airframes": {"abc123": ["JA01AB", "B738"]}}

    def test_waits_for_trace_then_saves_once(self):
        m = [T, "arr", "15", "abc123", "ABC123", 140, "A3", True, "adsb"]
        short = trace([(T - 60, -3, 0, 800), (T + 60, 1, 0, "ground")])
        full = trace([(T - 60, -3, 0, 800), (T + tracks.TRK_ARR_AFTER_S, 2, 0, "ground")])
        done = {}
        now = T + tracks.TRK_ARR_AFTER_S + 30
        self.assertEqual(run(self.state(m), now - 60, self.out, done, loader=lambda h: full), ([], []))
        self.assertEqual(run(self.state(m), now, self.out, done, loader=lambda h: short), ([], []))
        saved, _ = run(self.state(m), now, self.out, done, qnh=1020, loader=lambda h: full)
        self.assertEqual(saved, ["abc123|arr|%d" % T])
        run(self.state(m), now + 60, self.out, done, loader=lambda h: full)
        rows = self.lines()
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["v"], r["kind"], r["rwy"], r["reg"], r["type"], r["src"], r["qnh"]),
                         (1, "arr", "15", "JA01AB", "B738", "adsb", 1020))
        self.assertEqual(r["frame"]["true_track"], TRUE_TRACK)
        self.assertEqual(r["frame"]["length_m"], 3000)
        # QNH 1020: +6.75 hPa * 27 ft, minus the 100 ft elevation
        self.assertEqual(r["p"][0][3], round(800 + 6.75 * 27 - 100))
        self.assertNotIn("lat", json.dumps(r))

    def test_second_end_frame_track(self):
        m = [T, "dep", "33", "abc123"]
        doc = trace([(T - 30, 1, 0, "ground"), (T + tracks.TRK_DEP_AFTER_S, -20, 0, 5000)])
        run(self.state(m), T + tracks.TRK_DEP_AFTER_S + 1, self.out, {}, loader=lambda h: doc)
        self.assertEqual(self.lines()[0]["frame"]["true_track"], (TRUE_TRACK + 180) % 360)

    def test_gives_up_on_a_lost_aircraft(self):
        m = [T, "dep", "15", "abc123"]
        lost = trace([(T - 30, -1, 0, "ground"), (T + 120, 6, 0, 3000)])
        done = {}
        end = T + tracks.TRK_DEP_AFTER_S
        self.assertEqual(run(self.state(m), end + 600, self.out, done, loader=lambda h: lost), ([], []))
        saved, _ = run(self.state(m), end + tracks.TRK_GIVE_UP_S, self.out, done, loader=lambda h: lost)
        self.assertEqual(len(saved), 1)
        self.assertEqual(len(self.lines()[0]["p"]), 2)

    def test_no_trace_is_dropped_after_give_up(self):
        m = [T, "arr", "15", "abc123"]
        done = {}
        _, dropped = run(self.state(m), T + tracks.TRK_ARR_AFTER_S + tracks.TRK_GIVE_UP_S, self.out, done, loader=lambda h: None)
        self.assertEqual(dropped, ["abc123|arr|%d" % T])
        self.assertFalse(os.path.exists(tracks.track_day_file(self.out, T)))

    def test_bad_movements_skipped(self):
        bad = [None, [], ["x", "arr", "15", "abc123"], [T, "taxi", "15", "abc123"], [T, "arr", "15", ""]]
        self.assertEqual(run({"movements": bad}, T + 99999, self.out, {}, loader=lambda h: None), ([], []))

    def test_done_is_pruned(self):
        done = {"old|arr|1": T - 3 * common.WINDOW_S, "new|arr|2": T - 100}
        run({"movements": []}, T, self.out, done)
        self.assertEqual(list(done), ["new|arr|2"])


class TestLostAndGoAround(Base):
    def test_lost_aircraft_saved_from_full_and_recent(self):
        m = [T, "arr", "15", "abc123"]
        # trace_full not rewritten since T - 300; trace_recent has the rest
        # up to T + 30, when the aircraft went out of sight on the ground
        full = trace([(T - 800, -30, 0, 5000), (T - 300, -15, 0, 2500)])
        recent = trace([(T - 400, -20, 0, 3000), (T - 100, -5, 0, 1000), (T + 30, 1, 0, "ground")], t_base=T - 500)
        st = {"movements": [m], "aircraft": {"abc123": {"t": T + 30, "p": T + 30}}}
        now = T + 30 + tracks.TRK_LOST_S
        self.assertEqual(run(st, now - 1, self.out, {}, loader=lambda h: full, recent=recent), ([], []))
        self.assertEqual(run(st, now, self.out, {}, loader=lambda h: full, recent=None), ([], []))
        saved, _ = run(st, now, self.out, {}, loader=lambda h: full, recent=recent)
        self.assertEqual(len(saved), 1)
        p = self.lines()[0]["p"]
        self.assertEqual([round(x[0]) for x in p], [0, 500, 700, 830])      # full's two, recent's newer two
        self.assertEqual(p[-1][3], 0)

    def test_lost_but_recent_does_not_reach_or_join(self):
        m = [T, "arr", "15", "abc123"]
        full = trace([(T - 800, -30, 0, 5000), (T - 300, -15, 0, 2500)])
        st = {"movements": [m], "aircraft": {"abc123": {"t": T + 30, "p": T + 30}}}
        now = T + 30 + tracks.TRK_LOST_S + 60
        short = trace([(T - 200, -8, 0, 1500)], t_base=T - 500)                 # ends before the last position
        gap = trace([(T - 100, -5, 0, 1000), (T + 30, 1, 0, "ground")], t_base=T - 500)   # starts 200 s after full
        for recent in (short, gap):
            self.assertEqual(run(st, now, self.out, {}, loader=lambda h: full, recent=recent), ([], []))

    def test_lost_trace_join(self):
        full = trace([(T - 100, -5, 0, 1000), (T - 50, -3, 0, 600)])
        recent = trace([(T - 50, -3, 0, 600), (T - 20, -1, 0, 300)], t_base=T - 60)
        j = cs.lost_trace(full, recent)
        self.assertEqual([round(full["timestamp"] + p[0] - T) for p in j["trace"]], [-100, -50, -20])
        self.assertIsNone(cs.lost_trace(full, None))
        self.assertIsNone(cs.lost_trace(full, {"timestamp": "x", "trace": []}))
        self.assertEqual(len(cs.lost_trace({"timestamp": T, "trace": []}, recent)["trace"]), 2)

    def test_still_heard_waits(self):
        m = [T, "dep", "15", "abc123"]
        doc = trace([(T - 30, -1, 0, "ground"), (T + 120, 6, 0, 3000)])
        now = T + tracks.TRK_DEP_AFTER_S + 60
        st = {"movements": [m], "aircraft": {"abc123": {"t": now - 5, "p": now - 5}}}
        self.assertEqual(run(st, now, self.out, {}, loader=lambda h: doc), ([], []))

    def test_go_around_climb_is_marked(self):
        arr = [T, "arr", "15", "abc123", "ABC123", 140, "A3", False, "adsb"]
        dep = [T + 200, "dep", "15", "abc123", "ABC123", 150, "A3", False, "adsb"]
        doc = trace([(T - 60, -3, 0, 800), (T + 60, 1, 0, 300), (T + 200, 3, 0, 1500),
                     (T + 200 + tracks.TRK_DEP_AFTER_S, 30, 0, 6000)])
        # the go-around's final owns its climb's gate pass (finals_track_marks)
        st = {"movements": [arr, dep], "finals": [{"outcome": "go_around", "hex": "abc123", "t": T + 190,
                                                   "gate_t": T, "start": T - 300, "release": T + 260}]}
        run(st, T + 200 + tracks.TRK_DEP_AFTER_S + 1, self.out, {}, loader=lambda h: doc)
        rows = {r["kind"]: r for r in self.lines()}
        self.assertEqual(rows["dep"]["ga"], {"arr_t": T})
        self.assertIsNone(rows["arr"]["ga"])

    def test_arrival_after_a_missed_approach_reaches_back_to_it(self):
        # missed approach 20 min before landing: beyond the usual 15 min
        miss = T - 20 * 60
        arr = [T, "arr", "15", "abc123", "ABC123", 140, "A3", True, "adsb"]
        doc = trace([(miss - tracks.TRK_MISSED_BEFORE_S - 30, -30, 0, 4000),     # before the reach: left out
                     (miss - 60, -8, 0, 1500), (miss, -6, 0, 900), (miss + 60, -2, 0, 2500),
                     (T - 60, -3, 0, 800), (T + tracks.TRK_ARR_AFTER_S, 2, 0, "ground")])
        # go-arounds given up before the gate (no gate_t): missed approaches
        gas = [{"outcome": "go_around", "t": miss, "gate_t": None, "hex": "abc123"},
               {"outcome": "go_around", "t": T - 50 * 60, "gate_t": None, "hex": "abc123"},   # too long before
               {"outcome": "go_around", "t": miss, "gate_t": None, "hex": "def456"}]          # another aircraft
        st = {"movements": [arr], "finals": gas}
        run(st, T + tracks.TRK_ARR_AFTER_S + 1, self.out, {}, loader=lambda h: doc)
        r = self.lines()[0]
        self.assertEqual(r["t0"], int(miss - 60))
        self.assertEqual(len(r["p"]), 5)

    def test_missed_before(self):
        g = lambda t, hx="abc123", missed=True: {"t": t, "hex": hx, "missed": {"km": 6} if missed else None}
        gas = [g(T - 50 * 60), g(T - 30 * 60), g(T - 10 * 60), g(T - 20 * 60, missed=False), g(T - 40 * 60, "def456"), g(T + 60)]
        self.assertEqual(tracks.missed_before(gas, "abc123", T), T - 30 * 60)
        self.assertIsNone(tracks.missed_before(gas, "def456", T + 60 * 60))
        self.assertIsNone(tracks.missed_before(None, "abc123", T))
        self.assertEqual(tracks.track_window([T, "arr", "15", "x"], T - 20 * 60)[0], T - 25 * 60)
        self.assertEqual(tracks.track_window([T, "arr", "15", "x"], T - 5 * 60)[0], T - tracks.TRK_ARR_BEFORE_S)
        self.assertEqual(tracks.track_window([T, "dep", "15", "x"], T - 20 * 60)[0], T - tracks.TRK_DEP_BEFORE_S)


def rec(points, center=(LAT0, LON0), true_track=0.0):
    """A tracks day file record; points (t, along, cross, h, mlat)."""
    return {"frame": {"rwy": "15", "center": list(center), "true_track": true_track, "length_m": 3000},
            "p": [[t, a, c, h, None, None, 1 if m else 0, None] for t, a, c, h, m in points]}


class TestCoverage(Base):
    def cells(self, *recs):
        cells = {}
        for r in recs:
            tracks.coverage_of_track(r, cells)
        return cells

    def test_frame_to_en(self):
        fr = {"center": [LAT0, LON0], "true_track": 90.0}
        e, n = tracks.frame_to_en(1.0, 0.5, fr)              # along east, cross (right) south
        self.assertAlmostEqual(e, 1.0)
        self.assertAlmostEqual(n, -0.5)
        e, n = tracks.frame_to_en(0, 0, {"center": [LAT0 + 1 / cs.airport.KM_PER_DEG, LON0], "true_track": 0.0})
        self.assertAlmostEqual(n, 1.0)

    def test_adsb_gap_and_cells(self):
        # true_track 0: along = north. 10 s steps, then a 90 s gap
        c = self.cells(rec([(0, 0.5, 0.5, 500, 0), (10, 0.5, 0.5, 500, 0), (100, 0.5, 0.5, 1500, 0)]))
        self.assertEqual((c[(0, 0, 0)][2], c[(0, 0, 1)][2]), (1, 1))    # one track, counted once per cell
        self.assertEqual(c[(0, 0, 0)][0], 10)
        gap = sum(v[1] for v in c.values())
        self.assertAlmostEqual(gap, 90)
        self.assertAlmostEqual(c[(0, 0, 0)][1], 45)       # the lower half of the climb
        self.assertAlmostEqual(c[(0, 0, 1)][1], 45)

    def test_negative_cells_and_ground(self):
        c = self.cells(rec([(0, -0.5, -0.5, -40, 0), (4, -0.5, -0.5, 0, 0)]))
        self.assertEqual(list(c), [(-1, -1, 0)])

    def test_mlat_points_are_not_used(self):
        # MLAT between two ADS-B positions 80 s apart: still a gap
        c = self.cells(rec([(0, 0.5, 0.5, 500, 0), (40, 0.5, 0.5, 500, 1), (80, 0.5, 0.5, 500, 0)]))
        self.assertEqual(c, {(0, 0, 0): [0, 80, 1]})
        # MLAT after the last ADS-B position: nothing more
        c = self.cells(rec([(0, 0.5, 0.5, 500, 0), (10, 0.5, 0.5, 500, 0), (20, 4.5, 0.5, 500, 1)]))
        self.assertEqual(c, {(0, 0, 0): [10, 0, 1]})
        # no ADS-B at all: not the receiver's doing
        self.assertEqual(self.cells(rec([(0, 0.5, 0.5, 500, 1), (10, 0.5, 0.5, 500, 1)])), {})

    def test_too_long_gap_and_bad_points(self):
        c = self.cells(rec([(0, 0.5, 0.5, 500, 0), (tracks.COV_GAP_MAX_S + 1, 0.5, 0.5, 500, 0)]))
        self.assertEqual(c, {})
        r = rec([(0, 0.5, 0.5, 500, 0), (5, 0.5, 0.5, 500, 0)])
        r["p"].insert(1, [3, "x", 0, 0, None, None, 0, None])
        r["p"].append("bad")
        self.assertEqual(self.cells(r)[(0, 0, 0)], [5, 0, 1])
        self.assertEqual(self.cells({"frame": None}, {"p": []}, None), {})

    def write_day(self, day, *recs):
        os.makedirs(self.out, exist_ok=True)
        with open(os.path.join(self.out, f"tracks-{day}.jsonl"), "w") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
            f.write("not json\n")

    def cov(self):
        with open(os.path.join(self.out, tracks.COV_FILE)) as f:
            return json.load(f)

    def test_update_without_the_tracks_dir_yet(self):
        # a new installation: the tracks directory appears with the first
        # saved track (at night, hours later); until then nothing to do
        missing = os.path.join(self.out, "tracks")
        self.assertFalse(cs.update_coverage(missing, T))
        self.assertFalse(os.path.exists(missing))

    def test_update_sums_days_and_filters_cells_with_few_tracks(self):
        long = rec([(t, 0.5, 0.5, 500, 0) for t in range(0, 101, 10)])          # 100 s
        short = rec([(0, 4.5, 0.5, 500, 0), (5, 4.5, 0.5, 500, 0)])                # 5 s
        self.write_day("2026-11-30", long, short, short)
        self.write_day("2026-12-01", long)
        self.assertTrue(cs.update_coverage(self.out, T))
        d = self.cov()
        self.assertEqual((d["days"], d["n_days"], d["complete"]), (["2026-11-30", "2026-12-01"], 2, True))
        # 3 tracks however short pass; 2 tracks however long do not
        self.assertEqual(tracks.COV_MIN_TRACKS, 3)
        self.assertEqual(d["cells"], [])
        self.write_day("2026-12-01", long, short)
        cs.update_coverage(self.out, T, force=True)
        self.assertEqual(self.cov()["cells"], [[0, 2, 0, 15.0, 0.0, 3]])   # along = north
        self.assertEqual(d["params"]["arp"], [LAT0, LON0])
        self.assertTrue(os.path.exists(os.path.join(self.out, "coverage-2026-11-30.json")))
        # within COV_EVERY_S: nothing; later or forced: again
        self.assertFalse(cs.update_coverage(self.out, T + 60))
        self.assertTrue(cs.update_coverage(self.out, T + tracks.COV_EVERY_S))

    def test_day_made_again_when_its_file_changes_and_dropped_with_it(self):
        one = rec([(t, 0.5, 0.5, 500, 0) for t in range(0, 151, 10)])
        self.write_day("2026-12-01", one)
        cs.update_coverage(self.out, T)
        self.assertEqual(self.cov()["cells"], [])
        self.write_day("2026-12-01", one, one, one)
        os.utime(os.path.join(self.out, "tracks-2026-12-01.jsonl"), (T + 5, T + 5))
        cs.update_coverage(self.out, T, force=True)
        self.assertEqual(self.cov()["cells"], [[0, 0, 0, 450.0, 0.0, 3]])
        os.unlink(os.path.join(self.out, "tracks-2026-12-01.jsonl"))
        cs.update_coverage(self.out, T, force=True)
        self.assertNotIn("coverage-2026-12-01.json", os.listdir(self.out))
        self.assertEqual((self.cov()["cells"], self.cov()["days"]), ([], None))

    def test_catches_up_a_few_days_per_run(self):
        one = rec([(t, 0.5, 0.5, 500, 0) for t in range(0, 151, 10)])
        for d in range(1, 6):
            self.write_day(f"2026-11-0{d}", one)
        cs.update_coverage(self.out, T)
        d = self.cov()
        self.assertEqual((d["n_days"], d["complete"], d["days"][1]), (tracks.COV_DAYS_PER_RUN, False, "2026-11-05"))
        self.assertTrue(cs.update_coverage(self.out, T + 60))     # incomplete: not held for an hour
        self.assertTrue(self.cov()["complete"])

    def test_kml(self):
        import xml.etree.ElementTree as ET
        rows = [[0, 0, 0, 80.0, 20.0, 3],      # column (0, 0): 20 % + 0 % above 5000 ft
                [0, 0, 6, 100.0, 0.0, 3],
                [-1, 2, 1, 10.0, 90.0, 4],     # 90 %
                [3, 3, 2, 95.0, 5.0, 3]]       # 5 %: not drawn
        ns = {"k": "http://www.opengis.net/kml/2.2"}
        low = ET.fromstring(tracks.coverage_kml(rows, 5000))
        marks = low.findall(".//k:Placemark", ns)
        self.assertEqual([m.find("k:styleUrl", ns).text for m in marks], ["#g3", "#g0"])
        ring = marks[1].find(".//k:coordinates", ns).text.split()
        self.assertEqual(len(ring), 5)
        lon, lat = map(float, ring[2].split(","))   # north-east corner of cell (0, 0)
        self.assertAlmostEqual(lat, LAT0 + 2 / cs.airport.KM_PER_DEG, places=5)
        self.assertAlmostEqual(lon, LON0 + 2 / (cs.airport.KM_PER_DEG * math.cos(math.radians(LAT0))), places=5)
        # all heights: column (0, 0) is 20 / 200 = 10 %, not drawn
        every = ET.fromstring(tracks.coverage_kml(rows))
        self.assertEqual(len(every.findall(".//k:Placemark", ns)), 1)

    def test_update_writes_kml_and_remove_deletes_it(self):
        self.write_day("2026-12-01", rec([(0, 0.5, 0.5, 500, 0), (5, 0.5, 0.5, 500, 0)]))
        cs.update_coverage(self.out, T)
        for name in ("coverage.kml", "coverage-low.kml"):
            self.assertTrue(os.path.exists(os.path.join(self.out, name)))
        cs.remove_coverage(self.out)
        self.assertEqual(os.listdir(self.out), ["tracks-2026-12-01.jsonl"])

    def test_remove(self):
        self.write_day("2026-12-01", rec([(0, 0.5, 0.5, 500, 0), (5, 0.5, 0.5, 500, 0)]))
        cs.update_coverage(self.out, T)
        cs.remove_coverage(self.out)
        self.assertEqual(os.listdir(self.out), ["tracks-2026-12-01.jsonl"])
        cs.remove_coverage(os.path.join(self.out, "none"))


class TestLinksOut(Base):
    def test_public_history_has_the_links(self):
        self.assertEqual(history.public_history([], 0)["links"], cs.DEFAULTS["web"]["flight_links"])


class TestFiles(unittest.TestCase):
    def test_prune(self):
        with tempfile.TemporaryDirectory() as d:
            names = ["tracks-2026-10-31.jsonl", "tracks-2026-11-01.jsonl", "tracks-2026-12-01.jsonl",
                     "tracks-2026-13-01.jsonl", "notes.txt"]
            for n in names:
                open(os.path.join(d, n), "w").close()
            removed = cs.prune_track_files(d, T, 30)      # T is 2026-12-01: keep from 11-01
            self.assertEqual(removed, ["tracks-2026-10-31.jsonl"])
            self.assertEqual(sorted(os.listdir(d)), sorted(names[1:]))

    def test_days_json(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ["tracks-2026-12-02.jsonl", "tracks-2026-11-30.jsonl", "tracks-2026-13-01.jsonl",
                      "tracks-2026-02-30.jsonl", "coverage-2026-12-02.json", "notes.txt"]:
                open(os.path.join(d, n), "w").close()
            path = os.path.join(d, "days.json")
            self.assertTrue(cs.write_track_days(d, 30))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"keep_days": 30, "days": ["2026-11-30", "2026-12-02"]})
            mtime = os.stat(path).st_mtime_ns
            self.assertFalse(cs.write_track_days(d, 30))        # unchanged: not written again
            self.assertEqual(os.stat(path).st_mtime_ns, mtime)
            self.assertTrue(cs.write_track_days(d, 7))           # keep_days changed
        self.assertFalse(cs.write_track_days("/nonexistent-toganomon-dir", 7))

    def test_day_file_is_utc(self):
        self.assertTrue(tracks.track_day_file("/x", 1796169599).endswith("tracks-2026-12-01.jsonl"))   # 23:59:59 UTC
        self.assertTrue(tracks.track_day_file("/x", 1796169600).endswith("tracks-2026-12-02.jsonl"))


class TestConfig(unittest.TestCase):
    def parse(self, extra=""):
        return cs.parse_config(tomllib.loads(CONFIG + extra), airports={})

    def test_defaults(self):
        cfg = self.parse("[paths]\nsummary = \"/srv/x/summary.json\"\n")
        self.assertEqual(cfg["tracks"]["keep_days"], 7)
        self.assertIs(cfg["tracks"]["coverage"], False)
        self.assertEqual(cfg["paths"]["tracks"], "/srv/x/tracks")

    def test_off_and_own_dir(self):
        self.assertIsNone(self.parse("[paths]\ntracks = \"\"\n")["paths"]["tracks"])
        cfg = self.parse("[tracks]\nkeep_days = 30\n[paths]\ntracks = \"/var/www/t\"\n")
        self.assertEqual((cfg["tracks"]["keep_days"], cfg["paths"]["tracks"]), (30, "/var/www/t"))

    def test_bad_keep_days(self):
        for v in ("-1", "1.5", "true", "\"7\""):
            with self.assertRaises(cs.ConfigError, msg=v):
                self.parse(f"[tracks]\nkeep_days = {v}\n")
        with self.assertRaises(cs.ConfigError):
            self.parse("[tracks]\nkeep = 7\n")

    def test_flight_links(self):
        self.assertEqual(self.parse()["web"]["flight_links"][0]["label"], "FLIGHTAWARE ↗")
        cfg = self.parse('[web]\nflight_links = [{ label = "ADSBX", url = "https://globe.adsbexchange.com/?icao={hex}&showTrace={date}" }]\n')
        self.assertEqual(cfg["web"]["flight_links"], [{"label": "ADSBX", "url": "https://globe.adsbexchange.com/?icao={hex}&showTrace={date}"}])
        self.assertEqual(self.parse("[web]\nflight_links = []\n")["web"]["flight_links"], [])
        for bad in ('[{ label = "X", url = "ftp://x/{flight}" }]', '[{ label = "X", url = "https://x/{callsign}" }]',
                    '[{ label = "X" }]', '[{ label = "X", url = "https://x/", extra = 1 }]', '"https://x/"',
                    '[{ label = "' + "L" * 41 + '", url = "https://x/" }]'):
            with self.assertRaises(cs.ConfigError, msg=bad):
                self.parse(f"[web]\nflight_links = {bad}\n")

    def test_coverage_flag(self):
        self.assertIs(self.parse("[tracks]\ncoverage = true\n")["tracks"]["coverage"], True)
        with self.assertRaises(cs.ConfigError):
            self.parse("[tracks]\ncoverage = 1\n")

    def test_finals_shadow(self):
        self.assertEqual(self.parse()["finals"], {"shadow": False, "window_s": 1800, "look_s": 180,
                                                  "glide_drift": True, "glide_deg": {}})
        cfg = self.parse('[finals]\nshadow = true\nwindow_s = 3600\nlook_s = 180\nglide_drift = false\n'
                         'glide_deg = { "16R" = 3.45, "34" = 3 }\n')
        self.assertEqual(cfg["finals"], {"shadow": True, "window_s": 3600, "look_s": 180,
                                         "glide_drift": False, "glide_deg": {"16R": 3.45, "34": 3.0}})
        for bad in ("shadow = 1", "window_s = 600", "window_s = 1800.0", "window_s = true", "other = 1",
                    "look_s = 30", "look_s = 1200", "look_s = 180.0", "glide_drift = 1",
                    'glide_deg = { "16" = 7.0 }', 'glide_deg = { "16" = "3.0" }', "glide_deg = 3.0"):
            with self.assertRaises(cs.ConfigError, msg=bad):
                self.parse(f"[finals]\n{bad}\n")


class TestUnknownRunway(Base):
    def test_movement_on_unknown_runway_is_skipped(self):
        m = [T, "arr", "09", "abc123"]
        doc = trace([(T - 60, -3, 0, 800), (T + tracks.TRK_ARR_AFTER_S, 2, 0, "ground")])
        self.assertEqual(run({"movements": [m]}, T + 99999, self.out, {}, loader=lambda h: doc), ([], []))


if __name__ == "__main__":
    unittest.main()
