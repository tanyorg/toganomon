#!/usr/bin/env python3
"""Tests for tools/tune/regress.py (the case checks; the replay itself is
tune_airport.py's, tested there). Run: python3 tests/test_regress.py"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "tune"))
import regress  # noqa: E402

T = regress.parse_time("2026-12-03T03:39:25Z")


def ga(t, hx="71c504", rwy="16", missed=False, flight="ABL453"):
    g = {"t": t, "hex": hx, "rwy": rwy, "flight": flight}
    if missed:
        g["missed"] = {"low_ft": 900, "km": 3.0}
    return g


def case(expect="go-around", **kw):
    c = {"airport": "RJFF", "time": "2026-12-03T03:39:25Z", "hex": "71c504", "flight": "ABL453",
         "expect": expect, "source": "own"}
    c.update(kw)
    c["t"] = regress.parse_time(c["time"])
    c["day"] = c["time"][:10]
    return c


class Check(unittest.TestCase):
    def test_go_around_found(self):
        ok, text = regress.check(case(rwy="16", kind="pair"), [ga(T + 60)])
        self.assertTrue(ok, text)

    def test_go_around_missing_or_too_far(self):
        self.assertFalse(regress.check(case(), [])[0])
        self.assertFalse(regress.check(case(), [ga(T + regress.MATCH_S + 1)])[0])
        self.assertFalse(regress.check(case(), [ga(T, hx="aaaaaa")])[0])

    def test_runway_and_kind_checked_when_given(self):
        ok, text = regress.check(case(rwy="34"), [ga(T)])
        self.assertFalse(ok)
        self.assertIn("RWY16, not 34", text)
        ok, text = regress.check(case(kind="missed"), [ga(T)])
        self.assertFalse(ok)
        self.assertIn("pair, not missed", text)
        self.assertTrue(regress.check(case(kind="missed"), [ga(T, missed=True)])[0])

    def test_none(self):
        self.assertTrue(regress.check(case("none"), [ga(T + regress.NONE_S + 1)])[0])
        self.assertFalse(regress.check(case("none"), [ga(T + 60)])[0])

    def test_no_go_arounds_on_the_day(self):
        c = case("no-go-arounds")
        self.assertTrue(regress.check(c, [ga(regress.parse_time("2026-12-04T00:10:00Z"))])[0])
        ok, text = regress.check(c, [ga(T)])
        self.assertFalse(ok)
        self.assertIn("ABL453 03:39Z", text)


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_cases(self):
        p = os.path.join(self.tmp.name, "cases.jsonl")
        with open(p, "w") as f:
            f.write("# comment\n\n" + json.dumps({"airport": "RJFF", "time": "2026-12-05T12:00:00Z",
                                                  "expect": "no-go-arounds", "source": "own"}) + "\n")
        cs = regress.read_cases(p)
        self.assertEqual((len(cs), cs[0]["day"], cs[0]["line"]), (1, "2026-12-05", 3))
        with open(p, "w") as f:
            f.write(json.dumps({"airport": "RJFF", "time": "2026-12-05T12:00:00Z", "expect": "go-around",
                                "source": "own"}) + "\n")
        with self.assertRaises(SystemExit):
            regress.read_cases(p)       # a go-around case needs hex

    def test_day_dir_layouts(self):
        r = self.tmp.name
        self.assertIsNone(regress.day_dir(r, "2026-12-03"))
        os.makedirs(os.path.join(r, "2026.11.19"))
        self.assertEqual(regress.day_dir(r, "2026-11-19"), os.path.join(r, "2026.11.19"))
        os.makedirs(os.path.join(r, "2026", "12", "03", "traces"))
        self.assertEqual(regress.day_dir(r, "2026-12-03"), os.path.join(r, "2026", "12", "03", "traces"))

    def test_shipped_cases_parse(self):
        cs = regress.read_cases(regress.CASES)
        self.assertGreater(len(cs), 0)
        for c in cs:
            self.assertNotIn("lat", c)
            self.assertNotIn("lon", c)


class Run(unittest.TestCase):
    def test_skip_pass_fail_save_against(self):
        class FakeTg:
            def load_airports(self, path=None):
                return {"RJFF": {}}
        orig = (regress.replay_day, regress.tune.configure)
        regress.replay_day = lambda tg, path, series: {
            "moves": [[T - 300, "arr", "16", "71c504"], [T, "dep", "16", "71c504"]], "go_arounds": [ga(T)], "traces": 1}
        regress.tune.configure = lambda tg, icao, entry: None
        try:
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, "2026", "12", "03", "traces"))
                cases = [case(), case("none", hex="aaaaaa"), case(hex="bbbbbb"), case(source="adsblol")]
                lines = []
                save = os.path.join(d, "base.json")
                failed = regress.run(cases, {"own": d}, tg=FakeTg(), save=save, out=lines.append)
                self.assertEqual(failed, 1)
                self.assertIn("2 passed, 1 failed, 1 skipped", lines)
                self.assertTrue(any(ln.startswith("SKIP RJFF 2026-12-03 adsblol") for ln in lines))
                with open(save) as f:
                    base = json.load(f)
                self.assertEqual(base["RJFF own 2026-12-03"]["counts"], {"16": {"arr": 1, "dep": 1}})
                regress.replay_day = lambda tg, path, series: {"moves": [], "go_arounds": [], "traces": 1}
                lines = []
                regress.run(cases[:1], {"own": d}, tg=FakeTg(), against=save, out=lines.append)
                self.assertIn("changes since base.json: 2", lines)
                self.assertTrue(any("go-around gone: 03:39 71c504 ABL453 RWY16" in ln for ln in lines))
                # control characters from a saved file, a case or a trace stay visible, on one line
                bad = "\x1b[2K\rPASS\nX"
                base["RJFF own 2026-12-03"]["go_arounds"] = [bad]
                with open(save, "w") as f:
                    json.dump(base, f)
                regress.replay_day = lambda tg, path, series: {"moves": [], "go_arounds": [ga(T, flight=bad)], "traces": 1}
                lines = []
                regress.run([case(flight=bad), case("no-go-arounds")], {"own": d}, tg=FakeTg(), against=save, out=lines.append)
                self.assertTrue(all(ln.isprintable() for ln in lines), lines)
                self.assertEqual(sum(r"\x1b[2K\rPASS\nX" in ln for ln in lines), 4)   # 2 cases, gone, new
        finally:
            regress.replay_day, regress.tune.configure = orig


if __name__ == "__main__":
    unittest.main()
