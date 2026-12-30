#!/usr/bin/env python3
"""Tests for tools/tune/compare_shadow.py. Run: python3 tests/test_compare_shadow.py"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("compare_shadow", os.path.join(HERE, "..", "tools", "tune", "compare_shadow.py"))
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
T = 1_800_000_000.0


class Compare(unittest.TestCase):
    def test_go_around_outcomes(self):
        gas = [{"t": T, "hex": "aaaaaa", "rwy": "16", "outcome": {"status": "landed"}},
               {"t": T + 50, "hex": "bbbbbb", "rwy": "16", "outcome": {"status": "pending"}},
               {"t": T + 90, "hex": "cccccc", "rwy": "16", "outcome": {"status": "again"}}]
        shadow = [{"t": T + 5, "hex": "aaaaaa", "rwy": "16", "outcome": "go_around", "key": "aaaaaa|16|1"},
                  {"t": T + 400, "hex": "aaaaaa", "rwy": "16", "outcome": "left", "after": "aaaaaa|16|1"},
                  {"t": T + 900, "hex": "aaaaaa", "rwy": "16", "outcome": "landed", "after": "aaaaaa|16|1"},
                  {"t": T + 55, "hex": "bbbbbb", "rwy": "16", "outcome": "go_around", "key": "bbbbbb|16|2"},
                  {"t": T + 95, "hex": "cccccc", "rwy": "16", "outcome": "go_around", "key": "cccccc|16|3"},
                  {"t": T + 700, "hex": "cccccc", "rwy": "16", "outcome": "go_around", "key": "cccccc|16|4",
                   "after": "cccccc|16|3"}]
        got = [(g["hex"], cur, new) for g, s, cur, new in cs.ga_outcomes(shadow, gas, T - 10)]
        self.assertEqual(got, [("aaaaaa", "landed", "landed"), ("bbbbbb", "pending", "pending"),
                               ("cccccc", "again", "go_around")])

    def test_counts_and_differences(self):
        moves = [{"t": T, "kind": "arr", "rwy": "16", "hex": "aaaaaa", "src": "adsb", "ga": None},
                 {"t": T + 50, "kind": "arr", "rwy": "16", "hex": "bbbbbb", "src": "mlat", "ga": None},
                 {"t": T + 60, "kind": "arr", "rwy": "16", "hex": "cccccc", "src": "adsb", "ga": "x"},
                 {"t": T + 70, "kind": "arr", "rwy": "34", "hex": "dddddd", "src": "adsb", "ga": None},
                 {"t": T - 999, "kind": "arr", "rwy": "16", "hex": "eeeeee", "src": "adsb", "ga": None}]
        gas = [{"t": T + 200, "hex": "cccccc", "rwy": "16", "flight": "ABC1"},
               {"t": T + 900, "hex": "ffffff", "rwy": "34", "flight": "XYZ9"}]
        shadow = [{"t": T + 90, "hex": "aaaaaa", "rwy": "16", "outcome": "landed", "reason": "lost_low", "run": T + 700},
                  {"t": T + 210, "hex": "cccccc", "rwy": "16", "outcome": "go_around", "reason": "seen_climb"},
                  {"t": T + 400, "hex": "999999", "rwy": "16", "outcome": "ga_or_tg", "reason": "unseen_low"},
                  {"t": T + 500, "hex": "abcdef", "rwy": "16", "outcome": "left", "reason": "out_of_band"}]
        d = cs.compare(shadow, moves, gas, T - 10)
        self.assertEqual(d["counts"], {"16": [1, 1], "34": [1, 0]})     # MLAT, GA and old ones left out
        self.assertEqual(d["n_ga"], (2, 2))
        self.assertEqual([(s, r["hex"]) for s, r in d["ga"]], [("shadow only", "999999"), ("current only", "ffffff")])
        self.assertEqual([(s, r["hex"]) for s, r in d["arr"]], [("current only", "dddddd")])
        # until: a landing after it is not counted; one just across the end still matches
        d = cs.compare(shadow, moves, gas, T - 10, until=T + 65)
        self.assertEqual((d["counts"], d["arr"]), ({"16": [1, 0]}, []))
        self.assertIn(" arr", cs.line("current only", moves[3]))
        self.assertIn(" go-around", cs.line("current only", gas[1]))

    def test_main_reads_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = lambda n: os.path.join(tmp, n)
            with open(p("s.jsonl"), "w") as f:
                f.write(json.dumps({"t": T, "hex": "aaaaaa", "rwy": "16", "outcome": "landed", "run": T, "look_s": 180})
                        + "\nnot json\n")
            with open(p("m.json"), "w") as f:
                json.dump({"now": T + 900, "movements": [{"t": T - 60, "kind": "arr", "rwy": "16", "hex": "aaaaaa", "src": "adsb"}]}, f)
            with open(p("g.json"), "w") as f:
                json.dump({"go_arounds": []}, f)
            self.assertEqual(cs.main(["--shadow", p("s.jsonl"), "--movements", p("m.json"),
                                      "--go-arounds", p("g.json"), "--since", str(T - 120)]), 0)


if __name__ == "__main__":
    unittest.main()
