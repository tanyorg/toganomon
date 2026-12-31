#!/usr/bin/env python3
"""Tests for the catch of toganomon.py (aircraft out of the ordinary:
catch_reasons, update_catch, catch.json and the day files' "catch" and "seen";
stdlib only), on a made-up airport configured in this module's own copy of
toganomon.py."""
import calendar
import gzip
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon_catch", os.path.join(HERE, "..", "toganomon.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
import common  # noqa: E402
import catch  # noqa: E402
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
KNOWN = {"ANA", "JJP", "IBX"}


def ac(hx="abc123", flight="ANA123", src="adsb", cat="A3", alt=20000):
    """An aircraft.json entry: an ADS-B position (src "mlat": MLAT, None: no position)."""
    a = {"hex": hx, "flight": flight + " " if flight is not None else None, "category": cat, "alt_baro": alt}
    if a["flight"] is None:
        del a["flight"]
    if src is not None:
        a.update(lat=34.0, lon=130.0, type="mlat" if src == "mlat" else "adsb_icao")
    return a


def write_db(d, name, doc):
    with open(os.path.join(d, name + ".js"), "wb") as f:
        f.write(gzip.compress(json.dumps(doc).encode()))


class Config(unittest.TestCase):
    def load(self, extra):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.toml")
            with open(p, "w") as f:
                f.write(CONFIG + extra)
            return cs.load_config(p)

    def test_default_ignore_and_path(self):
        cfg = self.load("")
        self.assertEqual(cfg["catch"]["ignore"], [])
        self.assertEqual(cfg["paths"]["catch"], os.path.join(os.path.dirname(cfg["paths"]["summary"]), "catch.json"))
        self.assertIsNone(self.load('[paths]\ncatch = ""\n')["paths"]["catch"])

    def test_ignore_upper_cased_once_each(self):
        self.assertEqual(self.load('[catch]\nignore = ["jl", "OC", " JL "]\n')["catch"]["ignore"], ["JL", "OC"])

    def test_chime_default_mil_and_set(self):
        self.assertEqual(self.load("")["catch"]["chime"], ["MIL"])
        self.assertEqual(self.load('[catch]\nchime = ["heli", "MIL", "MIL"]\n')["catch"]["chime"], ["HELI", "MIL"])
        self.assertEqual(self.load("[catch]\nchime = []\n")["catch"]["chime"], [])

    def test_bad_chime(self):
        for bad in ('"MIL"', '["MILITARY"]', "[1]"):
            with self.assertRaises(cs.ConfigError):
                self.load(f"[catch]\nchime = {bad}\n")

    def test_bad_ignore(self):
        for bad in ('"JL"', '[""]', '["J-L"]', '["ABCDEFGHI"]', "[1]"):
            with self.assertRaises(cs.ConfigError):
                self.load(f"[catch]\nignore = {bad}\n")


class Reasons(unittest.TestCase):
    def reasons(self, a, info=None, ignore=()):
        return catch.catch_reasons(a, info, ignore, KNOWN)

    def test_an_airline_is_not_caught(self):
        self.assertEqual(self.reasons(ac()), ([], None))
        self.assertEqual(self.reasons(ac(flight="ANA1142A")), ([], None))     # a letter after the number

    def test_mil_and_heli(self):
        self.assertEqual(self.reasons(ac(), {"reg": "07-3604", "type": "B762", "mil": True}), (["MIL"], None))
        self.assertEqual(self.reasons(ac(flight="JA6812", cat="A7")), (["HELI", "CALLSIGN"], None))

    def test_callsign_shapes(self):
        self.assertEqual(self.reasons(ac(flight="GALOP62"), {"mil": True}), (["MIL", "CALLSIGN"], None))
        self.assertEqual(self.reasons(ac(flight="N550DR")), (["CALLSIGN"], None))
        self.assertEqual(self.reasons(ac(flight="JL3550")), (["CALLSIGN"], None))
        self.assertEqual(self.reasons(ac(flight="JL3550"), ignore=["JL"]), ([], None))
        self.assertEqual(self.reasons(ac(flight="JLXY12"), ignore=["JL"]), (["CALLSIGN"], None))   # not JL+digit

    def test_typos(self):
        self.assertEqual(self.reasons(ac(flight="ANAA1142")), (["TYPO"], "ANA1142"))
        self.assertEqual(self.reasons(ac(flight="AANA434")), (["TYPO"], "ANA434"))
        self.assertEqual(self.reasons(ac(flight="JJJP584")), (["TYPO"], "JJP584"))
        self.assertEqual(self.reasons(ac(flight="IBX")), (["TYPO"], None))
        self.assertEqual(self.reasons(ac(flight="XYZ")), (["CALLSIGN"], None))         # not a usual airline
        self.assertEqual(self.reasons(ac(flight="QQQQ123")), (["CALLSIGN"], None))     # QQQ is not usual

    def test_no_callsign_is_no_reason(self):
        for blank in (None, "", "@@@@@@@@", "00000000"):
            self.assertEqual(self.reasons(ac(flight=blank)), ([], None))
        # but the aircraft itself still is
        self.assertEqual(self.reasons(ac(flight="@@@@@@@@", cat="A7")), (["HELI"], None))

    def test_mlat_and_no_position_never_judged(self):
        for src in ("mlat", None):
            self.assertEqual(self.reasons(ac(flight="GALOP62", src=src, cat="A7"), {"mil": True}), ([], None))


class Db(unittest.TestCase):
    def test_mil_flag_and_aircraft_info_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            write_db(d, "8", {"7CC0A": ["07-3604", "B762", "10", "BOEING 767-200"],
                              "681B7": ["JA73NR", "B738", "00", "BOEING 737-800"], "00001": ["X"]})
            info = cs.aircraft_db_lookup(d)
            self.assertEqual(info("87cc0a"), {"reg": "07-3604", "type": "B762", "mil": True})
            self.assertEqual(info("8681b7")["mil"], False)
            self.assertEqual(info("800001"), {"reg": "X", "type": None, "mil": False})   # no flags
            self.assertIsNone(info("~12345"))                                           # not an ICAO address
            self.assertEqual(common.aircraft_info("87cc0a", d), {"reg": "07-3604", "type": "B762"})
        self.assertIsNone(cs.aircraft_db_lookup(None)("87cc0a"))


class UpdateCatch(unittest.TestCase):
    def run_catch(self, state, aircraft, now, info=None):
        snap = {"now": now, "aircraft": aircraft}
        return cs.update_catch(state, snap, now, info or (lambda hx: None), KNOWN, ["JL"])

    def test_caught_kept_a_day_and_aircraft_info(self):
        info = {"87cc0a": {"reg": "07-3604", "type": "B762", "mil": True},
                "8681b7": {"reg": "JA73NR", "type": "B738", "mil": False}}.get
        state = {}
        doc, seen, touched = self.run_catch(state, [ac("87cc0a", "GALOP62", alt=22700), ac("8681b7", "SKY1"),
                                                  ac("aaaaaa", "JL3550"), ac("bbbbbb", "N550DR", src="mlat")],
                                          DAY0 + 100, info)
        self.assertEqual(doc["aircraft"], {"87cc0a": {"r": "07-3604", "t": "B762", "reasons": ["MIL", "CALLSIGN"]},
                                           "8681b7": {"r": "JA73NR", "t": "B738"}})
        self.assertEqual([c["hex"] for c in doc["caught"]], ["87cc0a"])
        self.assertEqual([c["hex"] for c in touched], ["87cc0a"])
        self.assertEqual(sorted(seen, key=str), sorted([("*", "B762"), ("SKY", "B738"), ("*", None)], key=str))
        # later: higher, then gone; kept CATCH_KEEP_S after it was last caught
        doc, seen, _ = self.run_catch(state, [ac("87cc0a", "GALOP62", alt=23000)], DAY0 + 700, info)
        c = doc["caught"][0]
        self.assertEqual((c["t0"], c["t1"], c["alt_max"], c["flight"], c["reg"]), (DAY0 + 100, DAY0 + 700, 23000, "GALOP62", "07-3604"))
        self.assertEqual(seen, [])                                      # once a day
        doc, _, _ = self.run_catch(state, [], DAY0 + 700 + catch.CATCH_KEEP_S, info)
        self.assertEqual(len(doc["caught"]), 1)
        doc, _, _ = self.run_catch(state, [], DAY0 + 701 + catch.CATCH_KEEP_S, info)
        self.assertEqual(doc["caught"], [])
        self.assertNotIn("lat", json.dumps(doc))                          # no positions

    def test_caught_last_caught_first(self):
        state = {}
        self.run_catch(state, [ac("aaaaa1", "N550DR")], DAY0)
        self.run_catch(state, [ac("aaaaa2", "B652Q")], DAY0 + 60)
        self.run_catch(state, [ac("aaaaa3", "P4999")], DAY0 + 120)
        # the first one caught again: on top; the other two caught now: the newer first caught first
        doc, _, _ = self.run_catch(state, [ac("aaaaa1", "N550DR")], DAY0 + 180)
        self.assertEqual([c["hex"] for c in doc["caught"]], ["aaaaa1", "aaaaa3", "aaaaa2"])
        doc, _, _ = self.run_catch(state, [ac("aaaaa2", "B652Q"), ac("aaaaa3", "P4999")], DAY0 + 240)
        self.assertEqual([c["hex"] for c in doc["caught"]], ["aaaaa3", "aaaaa2", "aaaaa1"])

    def test_reasons_add_up_and_typo_fix_kept(self):
        state = {}
        self.run_catch(state, [ac("cccccc", "ANAA1142")], DAY0)
        doc, _, _ = self.run_catch(state, [ac("cccccc", "ANAA1142", cat="A7")], DAY0 + 60)
        c = doc["caught"][0]
        self.assertEqual((c["reasons"], c["fix"]), (["HELI", "TYPO"], "ANA1142"))
        self.assertEqual(doc["aircraft"]["cccccc"], {"reasons": ["HELI", "TYPO"], "fix": "ANA1142"})

    def test_seen_starts_again_each_day(self):
        state = {}
        _, seen, _ = self.run_catch(state, [ac()], DAY0 + 10)
        self.assertEqual(seen, [("ANA", None)])
        _, seen, _ = self.run_catch(state, [ac()], DAY0 + 86400 + 10)
        self.assertEqual(seen, [("ANA", None)])
        self.assertEqual(state["catch"]["seen"], {"day": "2026-12-02", "hex": ["abc123"]})


class DayFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        cs.configure(cs.parse_config(__import__("tomllib").loads(CONFIG)))

    def tearDown(self):
        self.tmp.cleanup()

    def doc(self, day):
        with open(cs.stats_path(self.out, day)) as f:
            return json.load(f)

    def test_catch_and_seen_in_todays_file(self):
        c = {"hex": "87cc0a", "t0": DAY0 - 600, "t1": DAY0 + 60, "flight": "GALOP62", "reg": "07-3604",
             "type": "B762", "reasons": ["MIL", "CALLSIGN"], "alt_max": 22700}
        self.assertTrue(cs.update_stats_catch(self.out, DAY0 + 60, [c], [("*", "B762"), ("ANA", None)], types=True))
        d = self.doc("2026-12-01")
        self.assertEqual(d["catch"], [{"hex": "87cc0a", "t0": DAY0, "t1": DAY0 + 60, "flight": "GALOP62",
                                     "reg": "07-3604", "type": "B762", "alt_max": 22700, "reasons": ["MIL", "CALLSIGN"]}])
        self.assertEqual(d["seen"], {"n": 2, "airlines": {"*": 1, "ANA": 1}, "types": {"B762": 1, "?": 1}})
        self.assertEqual((d["last_run"], d["types"]), (None, {}))     # last_run is the movements'
        c = dict(c, t1=DAY0 + 120, reasons=["HELI"], alt_max=23000)
        cs.update_stats_catch(self.out, DAY0 + 120, [c], [])
        d = self.doc("2026-12-01")
        self.assertEqual(len(d["catch"]), 1)
        self.assertEqual((d["catch"][0]["t1"], d["catch"][0]["reasons"], d["catch"][0]["alt_max"]),
                         (DAY0 + 120, ["MIL", "HELI", "CALLSIGN"], 23000))
        self.assertFalse(cs.update_stats_catch(self.out, DAY0 + 180, [], []))

    def test_a_file_without_them_never_gets_them(self):
        cs.update_stats(self.out, [], [], DAY0)        # nothing: no file
        doc = stats.stats_new("2026-12-01")                # as a backfill writes it
        common.write_atomic(cs.stats_path(self.out, "2026-12-01"), json.dumps(doc))
        c = {"hex": "87cc0a", "t0": DAY0, "t1": DAY0, "reasons": ["MIL"]}
        self.assertFalse(cs.update_stats_catch(self.out, DAY0 + 60, [c], [("ANA", None)]))
        self.assertNotIn("catch", self.doc("2026-12-01"))

    def test_a_live_movement_starts_the_day_with_them(self):
        cs.update_stats(self.out, [[DAY0 + 60, "arr", "15", "abc123", "ANA1", 140, "A3", True]], [], DAY0 + 70)
        d = self.doc("2026-12-01")
        self.assertEqual((d["catch"], d["seen"]["n"]), ([], 0))

    def test_known_airlines_need_three_days(self):
        for i, names in enumerate((["ANA", "SKY"], ["ANA"], ["ANA", "SKY"])):
            day = stats.stats_day(DAY0 + i * 86400)
            doc = stats.stats_new(day, catch=True)
            doc["airlines"] = {n: [] for n in names[:1]}
            doc["seen"]["airlines"] = {n: 1 for n in names}
            common.write_atomic(cs.stats_path(self.out, day), json.dumps(doc))
        self.assertEqual(catch.catch_known_airlines(self.out), {"ANA"})
        state = {}
        self.assertEqual(cs.catch_known(state, DAY0, self.out), {"ANA"})
        self.assertEqual(state["catch"]["known"], {"day": "2026-12-01", "airlines": ["ANA"]})
        self.assertEqual(catch.catch_known_airlines(None), set())


class Main(unittest.TestCase):
    def test_a_run_writes_catch_json(self):
        with tempfile.TemporaryDirectory() as d:
            now = time.time()
            with open(os.path.join(d, "aircraft.json"), "w") as f:
                json.dump({"now": now, "aircraft": [ac("87cc0a", "GALOP62"), ac("abc123", "ANA1")]}, f)
            with open(os.path.join(d, "go_arounds.json"), "w") as f:
                f.write("[]")
            cfg = os.path.join(d, "c.toml")
            with open(cfg, "w") as f:
                f.write(CONFIG + f'[catch]\nignore = ["JL"]\n[paths]\naircraft = "{d}/aircraft.json"\n'
                        f'state = "{d}/state.json"\nsummary = "{d}/summary.json"\nhistory = "{d}/go_arounds.json"\n'
                        f'go_arounds = "{d}/go-arounds.json"\ntraces = "{d}/traces"\n')
            err, sys.stderr = sys.stderr, open(os.devnull, "w")
            try:
                rc = cs.main(["-c", cfg])
            finally:
                sys.stderr.close()
                sys.stderr = err
            self.assertEqual(rc, 0)
            with open(os.path.join(d, "catch.json")) as f:
                doc = json.load(f)
            self.assertEqual([c["hex"] for c in doc["caught"]], ["87cc0a"])
            self.assertEqual(doc["caught"][0]["reasons"], ["CALLSIGN"])     # no aircraft_db: no MIL
            self.assertEqual(doc["chime"], ["MIL"])                          # the default
            day = stats.stats_day(now)
            with open(os.path.join(d, "stats", f"stats-{day}.json")) as f:
                st = json.load(f)
            self.assertEqual((st["seen"]["n"], [e["hex"] for e in st["catch"]]), (2, ["87cc0a"]))


if __name__ == "__main__":
    unittest.main()
