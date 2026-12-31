#!/usr/bin/env python3
"""Tests for the daily statistics of toganomon.py (update_stats and
friends, --stats-backfill; stdlib only), on a made-up airport configured in
this module's own copy of toganomon.py."""
import calendar
import gzip
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon_stats", os.path.join(HERE, "..", "toganomon.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
import stats  # noqa: E402

CONFIG = """
[airport]
icao = "ZZZZ"
arp = [35.0, 135.0]
elevation_ft = 100
[[runway]]
ends = ["15", "33"]
true_track = 150.0
center = [35.0, 135.0]
length_m = 3000
"""
DAY0 = calendar.timegm((2026, 12, 1, 0, 0, 0))
DAY1 = DAY0 + 86400


def mv(t, kind="arr", rwy="15", hx="abc123", flight="ANA123", src=None):
    """A movements-list entry: [t, kind, rwy, hex, flight, gs, cat, landed(, src)]."""
    m = [t, kind, rwy, hx, flight, 140, "A3", True]
    return m + [src] if src else m


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp.name, "c.toml")
        self.write_config("")
        self.out = os.path.join(self.tmp.name, "stats")

    def write_config(self, extra):
        with open(self.cfg_path, "w") as f:
            f.write(CONFIG + extra)
        cs.configure(cs.load_config(self.cfg_path))

    def tearDown(self):
        self.tmp.cleanup()

    def doc(self, day):
        with open(cs.stats_path(self.out, day)) as f:
            return json.load(f)


class Airline(unittest.TestCase):
    def test_airline_of(self):
        self.assertEqual(stats.airline_of("ANA247"), "ANA")
        self.assertEqual(stats.airline_of(" jal305 "), "JAL")
        self.assertEqual(stats.airline_of("APJ12A"), "APJ")
        self.assertEqual(stats.airline_of("JA123A"), "*")       # a registration
        self.assertEqual(stats.airline_of("N123AB"), "*")
        self.assertEqual(stats.airline_of("ANA"), "*")
        for none in (None, "", "-", "  "):
            self.assertEqual(stats.airline_of(none), "?")


class DayFile(Base):
    def test_bins_sources_and_airlines(self):
        d = stats.stats_new("2026-12-01")
        self.assertEqual((d["t0"], d["bin_s"], d["icao"]), (DAY0, 300, "ZZZZ"))
        stats.stats_add_movement(d, DAY0 + 10, "arr", "15", "ANA1", "adsb")
        stats.stats_add_movement(d, DAY0 + 299, "arr", "15", "ANA2", "adsb")
        stats.stats_add_movement(d, DAY0 + 300, "dep", "33", "JA123A", "adsb")
        stats.stats_add_movement(d, DAY0 + 86399, "arr", "15", None, "mlat")
        stats.stats_add_movement(d, DAY1, "arr", "15", "ANA3", "adsb")       # the next day: not here
        stats.stats_add_movement(d, DAY0 + 5, "taxi", "15", "ANA4", "adsb")  # not a movement
        arr = d["counts"]["adsb"]["arr"]["15"]
        self.assertEqual((len(arr), arr[0], sum(arr)), (288, 2, 2))
        self.assertEqual(d["counts"]["adsb"]["dep"]["33"][1], 1)
        self.assertEqual(d["counts"]["mlat"]["arr"]["15"][287], 1)
        self.assertEqual(d["airlines"], {"ANA": [[0, 2, 0, 0, 0]], "*": [[1, 0, 1, 0, 0]], "?": [[287, 0, 0, 1, 0]]})
        stats.stats_add_movement(d, DAY0 + 20, "dep", "15", "ANA5", "mlat")   # an earlier bin row kept in order
        stats.stats_add_movement(d, DAY0 + 4000, "arr", "15", "ANA6", "adsb")
        self.assertEqual(d["airlines"]["ANA"], [[0, 2, 0, 0, 1], [13, 1, 0, 0, 0]])

    def test_written_on_an_older_file(self):
        d = stats.stats_new("2026-12-01")
        del d["written"]                                    # a file from before written
        stats.stats_add_movement(d, DAY0 + 7200, "arr", "15", "ANA1", "adsb", stamp=DAY0 + 7300)
        stats.stats_add_movement(d, DAY0 + 7200, "taxi", "15", "ANA1", "adsb", stamp=DAY0 + 9999)   # not counted
        self.assertEqual(d["written"][2], DAY0 + 7300)
        self.assertEqual(sum(x is not None for x in d["written"]), 1)

    def test_types_counted_only_in_a_file_that_counts_them(self):
        d = stats.stats_new("2026-12-01", types=True)
        stats.stats_add_movement(d, DAY0 + 10, "arr", "15", "ANA1", "adsb", typ="B738")
        stats.stats_add_movement(d, DAY0 + 20, "dep", "33", "ANA2", "mlat", typ="B738")
        stats.stats_add_movement(d, DAY0 + 400, "arr", "15", "JAL1", "adsb")
        self.assertEqual(d["types"], {"B738": [[0, 1, 0, 0, 1]], "?": [[1, 1, 0, 0, 0]]})
        old = stats.stats_new("2026-12-01")
        self.assertNotIn("types", old)
        stats.stats_add_movement(old, DAY0 + 10, "arr", "15", "ANA1", "adsb", typ="B738")
        self.assertNotIn("types", old)

    def test_update_stats_types_in_new_files_only(self):
        type_of = {"abc123": "A21N"}.get
        cs.update_stats(self.out, [mv(DAY0 + 100)], [], DAY0 + 200)          # no aircraft_db
        cs.update_stats(self.out, [mv(DAY0 + 300), mv(DAY1 + 100, hx="zzz")], [], DAY1 + 200, type_of=type_of)
        self.assertNotIn("types", self.doc("2026-12-01"))                   # started without them
        self.assertEqual(self.doc("2026-12-02")["types"], {"?": [[0, 1, 0, 0, 0]]})
        cs.update_stats(self.out, [mv(DAY1 + 400)], [], DAY1 + 500, type_of=type_of)
        self.assertEqual(self.doc("2026-12-02")["types"]["A21N"], [[1, 1, 0, 0, 0]])

    def test_aircraft_types(self):
        self.assertIsNone(cs.aircraft_types(None))
        db = os.path.join(self.tmp.name, "db")
        os.mkdir(db)
        with open(os.path.join(db, "A.js"), "wb") as f:
            f.write(gzip.compress(json.dumps({"BC123": ["JA01AA", " b738 "], "BC124": ["JA02AA", ""]}).encode()))
        type_of = cs.aircraft_types(db)
        self.assertEqual([type_of("abc123"), type_of("abc124"), type_of("abc999"), type_of("")],
                         ["B738", None, None, None])
        self.assertIsNone(cs.aircraft_types(os.path.join(self.tmp.name, "none"))("abc123"))

    def test_go_arounds_once(self):
        d = stats.stats_new("2026-12-01")
        self.assertTrue(stats.stats_add_go_around(d, {"t": DAY0 + 500, "hex": "abc123", "flight": "ANA1", "rwy": "15"}))
        self.assertFalse(stats.stats_add_go_around(d, {"t": DAY0 + 530, "hex": "abc123", "flight": "ANA1", "rwy": "15"}))
        self.assertTrue(stats.stats_add_go_around(d, {"t": DAY0 + 100, "hex": "def456", "flight": "", "rwy": "33"}))
        self.assertFalse(stats.stats_add_go_around(d, {"t": None, "hex": "x"}))
        self.assertEqual([(g["hex"], g["flight"]) for g in d["go_arounds"]], [("def456", None), ("abc123", "ANA1")])


class Update(Base):
    def test_adds_new_ones_to_their_days(self):
        w = cs.update_stats(self.out, [mv(DAY0 + 100), mv(DAY1 + 100, "dep", "33")], [], DAY1 + 200)
        self.assertEqual(w, ["2026-12-01", "2026-12-02"])
        self.assertEqual(self.doc("2026-12-01")["last_run"], DAY1 + 200)
        # the next run: one new movement and a go-around
        w = cs.update_stats(self.out, [mv(DAY1 + 250, hx="def456")],
                            [{"t": DAY1 + 240, "hex": "def456", "flight": "ANA9", "rwy": "15"}], DAY1 + 300)
        self.assertEqual(w, ["2026-12-02"])
        d = self.doc("2026-12-02")
        self.assertEqual(sum(d["counts"]["adsb"]["arr"]["15"]), 1)
        self.assertEqual(sum(d["counts"]["adsb"]["dep"]["33"]), 1)
        self.assertEqual(len(d["go_arounds"]), 1)
        self.assertEqual(self.doc("2026-12-01")["last_run"], DAY1 + 200)     # left alone
        # written: the last run that added to each UTC hour
        w = self.doc("2026-12-02")["written"]
        self.assertEqual((w[0], w[1], len(w)), (DAY1 + 300, None, 24))
        self.assertEqual(self.doc("2026-12-01")["written"][0], DAY1 + 200)
        self.assertEqual(cs.update_stats(self.out, [], [], DAY1 + 360), [])

    def test_a_rebuilt_state_adds_only_after_last_run(self):
        cs.update_stats(self.out, [mv(DAY0 + 100), mv(DAY0 + 200, hx="b")], [], DAY0 + 300)
        ga = {"t": DAY0 + 150, "hex": "b", "flight": "X", "rwy": "15"}
        cs.update_stats(self.out, [], [ga], DAY0 + 310)
        # a rebuilt state has the same movements and go-around again, and one more
        moves = [mv(DAY0 + 100), mv(DAY0 + 200, hx="b"), mv(DAY0 + 400, hx="c")]
        cs.update_stats(self.out, moves, [ga], DAY0 + 500, rebuilt=True)
        d = self.doc("2026-12-01")
        self.assertEqual(sum(d["counts"]["adsb"]["arr"]["15"]), 3)
        self.assertEqual(len(d["go_arounds"]), 1)

    def test_a_rebuilt_state_checks_the_log_not_last_run(self):
        # before the state was lost: a and b counted (and logged) by the run at 300
        cs.update_stats(self.out, [mv(DAY0 + 100, hx="a"), mv(DAY0 + 200, hx="b")], [], DAY0 + 300)
        logged = stats.logged_index(["2026-12-01T00:01:40Z\tarr\t15\ta\t-\t-\t-\tadsb\n",
                                  "2026-12-01T00:03:20Z\tarr\t15\tb\t-\t-\t-\tadsb\n"])
        # rebuilt: a and b again (b's time a few seconds off), c at 250, which
        # the run at 300 had not detected yet, and d, new
        moves = [mv(DAY0 + 100, hx="a"), mv(DAY0 + 203, hx="b"), mv(DAY0 + 250, hx="c"),
                 mv(DAY0 + 400, hx="d")]
        cs.update_stats(self.out, moves, [], DAY0 + 500, rebuilt=True, logged=logged)
        self.assertEqual(sum(self.doc("2026-12-01")["counts"]["adsb"]["arr"]["15"]), 4)

    def test_logged_has(self):
        idx = stats.logged_index(["2026-12-01T00:10:00Z\tarr\t15\tabc\t-\t-\t-\tadsb\n",
                               "2026-11-30T00:10:00Z\tdep\t33\tabc\t-\t-\t-\tadsb\n", "garbage\n"],
                              since=DAY0)
        self.assertEqual(idx, {("abc", "arr"): [DAY0 + 600]})
        self.assertTrue(stats.logged_has(idx, DAY0 + 600 + stats.LOG_MATCH_S, "arr", "abc"))
        self.assertFalse(stats.logged_has(idx, DAY0 + 601 + stats.LOG_MATCH_S, "arr", "abc"))
        self.assertFalse(stats.logged_has(idx, DAY0 + 600, "dep", "abc"))
        self.assertFalse(stats.logged_has(idx, DAY0 + 600, "arr", "def"))
        self.assertIsNone(cs.read_logged(os.path.join(self.tmp.name, "none.log"), DAY0))

    def test_a_day_file_not_readable_starts_again(self):
        os.makedirs(self.out)
        with open(cs.stats_path(self.out, "2026-12-01"), "w") as f:
            f.write("{broken")
        cs.update_stats(self.out, [mv(DAY0 + 100)], [], DAY0 + 200)
        self.assertEqual(sum(self.doc("2026-12-01")["counts"]["adsb"]["arr"]["15"]), 1)


class DaysAndPrune(Base):
    def make(self, *days):
        os.makedirs(self.out, exist_ok=True)
        for d in days:
            with open(cs.stats_path(self.out, d), "w") as f:
                json.dump(stats.stats_new(d), f)

    def test_days_json_and_prune(self):
        self.make("2026-12-01", "2026-12-10", "2026-12-11")
        with open(os.path.join(self.out, "stats-2026-13-01.json"), "w") as f:
            f.write("{}")
        now = calendar.timegm((2026, 12, 11, 12, 0, 0))
        self.assertTrue(cs.write_stats_days(self.out, 0))
        self.assertFalse(cs.write_stats_days(self.out, 0))          # unchanged: not written
        with open(os.path.join(self.out, "days.json")) as f:
            self.assertEqual(json.load(f), {"keep_days": 0, "bin_s": 300,
                                            "days": ["2026-12-01", "2026-12-10", "2026-12-11"]})
        self.assertEqual(cs.prune_stats(self.out, now, 0), [])     # 0 keeps them all
        self.assertEqual(cs.prune_stats(self.out, now, 1), ["stats-2026-12-01.json"])
        self.assertEqual(cs.stats_days(self.out), ["2026-12-10", "2026-12-11"])


class Config(Base):
    def test_default_and_off(self):
        cfg = cs.load_config(self.cfg_path)
        self.assertEqual(cfg["stats"]["keep_days"], 35)
        self.assertEqual(cfg["paths"]["stats"], os.path.join(os.path.dirname(cfg["paths"]["summary"]), "stats"))
        self.write_config('[paths]\ntracks = "/var/lib/x/tracks"\n')
        self.assertEqual(cs.STATS_DIR, "/var/lib/x/stats")          # beside the tracks
        self.write_config('[paths]\nstats = ""\n[stats]\nkeep_days = 0\n')
        self.assertIsNone(cs.STATS_DIR)
        self.assertEqual(cs.STATS_KEEP_DAYS, 0)

    def test_bad_keep_days(self):
        for bad in ("-1", "true", "1.5", '"35"'):
            with open(self.cfg_path, "w") as f:
                f.write(CONFIG + f"[stats]\nkeep_days = {bad}\n")
            with self.assertRaises(cs.ConfigError):
                cs.load_config(self.cfg_path)


class Backfill(Base):
    def setUp(self):
        super().setUp()
        d = self.tmp.name
        self.log = os.path.join(d, "movements.log")
        self.hist = os.path.join(d, "go_arounds.json")
        self.write_config(f'[paths]\nsummary = "{d}/summary.json"\nstate = "{d}/state.json"\n'
                          f'movements_log = "{self.log}"\nhistory = "{self.hist}"\n[stats]\nkeep_days = 0\n')
        with open(self.log, "w") as f:
            f.write("2026-12-01T00:02:00Z\tarr\t15\tabc123\tANA1\t140\tA3\n"           # 7 fields: adsb
                    "2026-12-01T00:07:00Z\tdep\t33\tdef456\t-\t150\tA3\tmlat\n"
                    "garbage\n"
                    "2026-12-02T23:59:59Z\tarr\t15\tabc123\tJAL5\t140\tA3\tadsb\n")
        with open(self.hist, "w") as f:
            json.dump([{"t": DAY0 + 600, "hex": "abc123", "flight": "ANA1", "rwy": "15"},
                       {"t": DAY0 - 86400, "hex": "abc123", "flight": "ANA1", "rwy": "15"}], f)   # before the log

    def backfill(self, force, now):
        out, sys.stdout = sys.stdout, io.StringIO()
        try:
            return cs.stats_backfill(force, now)
        finally:
            sys.stdout = out

    def test_parse_movement_line(self):
        self.assertEqual(stats.parse_movement_line("2026-12-01T00:00:10Z\tarr\t15\tabc\t-\t-\t-\n"),
                         (DAY0 + 10, "arr", "15", "abc", None, "adsb"))
        self.assertIsNone(stats.parse_movement_line("2026-12-01\tarr\t15\tabc\t-\t-\t-\n"))
        self.assertIsNone(stats.parse_movement_line("2026-12-01T00:00:10Z\tga\t15\tabc\t-\t-\t-\n"))

    def test_writes_missing_days_and_force_replaces(self):
        self.assertEqual(self.backfill(False, DAY1 + 3600), 0)
        out = cs.STATS_DIR
        self.assertEqual(cs.stats_days(out), ["2026-12-01", "2026-12-02"])
        with open(cs.stats_path(out, "2026-12-01")) as f:
            d = json.load(f)
        self.assertEqual((d["counts"]["adsb"]["arr"]["15"][0], d["counts"]["mlat"]["dep"]["33"][1]), (1, 1))
        self.assertEqual((len(d["go_arounds"]), d["last_run"]), (1, DAY1 + 3600))
        self.assertEqual(d["written"], [DAY1 + 3600] + [None] * 23)     # the backfill wrote hour 0
        self.assertEqual(d["airlines"], {"ANA": [[0, 1, 0, 0, 0]], "?": [[1, 0, 0, 0, 1]]})
        # a live day file is kept without --force, replaced with it
        cs.update_stats(out, [mv(DAY1 + 7200, flight="SKY1")], [], DAY1 + 7300)
        self.backfill(False, DAY1 + 7400)
        with open(cs.stats_path(out, "2026-12-02")) as f:
            self.assertIn("SKY", json.load(f)["airlines"])
        self.backfill(True, DAY1 + 7500)
        with open(cs.stats_path(out, "2026-12-02")) as f:
            d = json.load(f)
        self.assertEqual((sorted(d["airlines"]), d["last_run"]), (["JAL"], DAY1 + 7500))
        with open(os.path.join(out, "days.json")) as f:
            self.assertEqual(json.load(f)["days"], ["2026-12-01", "2026-12-02"])

    def test_the_rebuilt_24_hours_in_the_log_count_once(self):
        with open(self.log, "a") as f:      # logged again by a rebuilt state, a second off
            f.write("2026-12-01T00:02:01Z\tarr\t15\tabc123\tANA1\t140\tA3\tadsb\n"
                    "2026-12-01T00:30:00Z\tarr\t15\tabc123\tANA1\t140\tA3\tadsb\n")   # its next arrival
        docs = cs.stats_from_log(open(self.log).readlines(), [])
        self.assertEqual(sum(docs["2026-12-01"]["counts"]["adsb"]["arr"]["15"]), 2)

    def test_types_with_aircraft_db(self):
        d = self.tmp.name
        db = os.path.join(d, "db")
        os.mkdir(db)
        with open(os.path.join(db, "A.js"), "wb") as f:
            f.write(gzip.compress(json.dumps({"BC123": ["JA01AA", "B738"]}).encode()))
        self.write_config(f'[paths]\nsummary = "{d}/summary.json"\nstate = "{d}/state.json"\n'
                          f'movements_log = "{self.log}"\nhistory = "{self.hist}"\naircraft_db = "{db}"\n'
                          '[stats]\nkeep_days = 0\n')
        self.assertEqual(self.backfill(False, DAY1 + 3600), 0)
        with open(cs.stats_path(cs.STATS_DIR, "2026-12-01")) as f:
            self.assertEqual(json.load(f)["types"], {"B738": [[0, 1, 0, 0, 0]], "?": [[1, 0, 0, 0, 1]]})

    def test_needs_the_movements_log(self):
        self.write_config("")
        err, sys.stderr = sys.stderr, io.StringIO()
        try:
            self.assertEqual(cs.stats_backfill(False, DAY1), 2)
        finally:
            sys.stderr = err


if __name__ == "__main__":
    unittest.main()
