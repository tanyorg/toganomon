#!/usr/bin/env python3
"""Tests for tools/tune/compare_lists.py. Run: python3 tests/test_compare_lists.py"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("compare_lists", os.path.join(HERE, "..", "tools", "tune", "compare_lists.py"))
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)
T = 1_800_000_000.0


class CompareLists(unittest.TestCase):
    def data(self):
        cm = [{"t": T, "kind": "arr", "hex": "a", "rwy": "16", "src": "adsb"},
              {"t": T + 100, "kind": "arr", "hex": "b", "rwy": "16", "src": "adsb"},
              {"t": T + 200, "kind": "arr", "hex": "m", "rwy": "16", "src": "mlat"},
              {"t": T + 300, "kind": "dep", "hex": "d", "rwy": "16", "src": "adsb"}]
        sm = [{"t": T + 60, "kind": "arr", "hex": "a", "rwy": "16", "src": "adsb", "gate_t": T},
              {"t": T + 300, "kind": "dep", "hex": "d", "rwy": "16", "src": "adsb"}]
        cg = [{"t": T + 50, "hex": "g", "rwy": "16", "outcome": {"status": "landed"}, "missed": None}]
        sg = [{"t": T + 55, "hex": "g", "rwy": "16", "outcome": {"status": "pending"}, "missed": {"low_ft": 1200}}]
        return cm, cg, sm, sg

    def test_compare(self):
        d = cl.compare(*self.data(), T - 10, T + 1000)
        self.assertEqual((d["arr"]["current"], d["arr"]["shadow"]), (2, 1))           # MLAT left out
        self.assertEqual([x["hex"] for x in d["arr"]["current_only"]], ["b"])
        self.assertEqual((d["arr"]["dt"], d["arr"]["gate_dt"]), ([60], [0]))
        self.assertEqual((d["ga"]["matched"], len(d["ga"]["outcome"]), len(d["ga"]["missed"])), (1, 1, 1))
        self.assertEqual((d["dep"]["current_only"], d["dep"]["shadow_only"]), ([], []))

    def test_edge_cut_by_gate_time(self):
        cm = [{"t": T, "kind": "arr", "hex": "a", "rwy": "16", "src": "adsb"}]
        sm = [{"t": T + 60, "kind": "arr", "hex": "a", "rwy": "16", "src": "adsb", "gate_t": T}]
        d = cl.compare(cm, [], sm, [], T - 100, T + 30)       # the shadow's t is past until, its gate_t is not
        self.assertEqual((d["arr"]["current_only"], d["arr"]["shadow_only"], d["arr"]["dt"]), ([], [], [60]))

    def test_main(self):
        cm, cg, sm, sg = self.data()
        with tempfile.TemporaryDirectory() as tmp:
            p = lambda n: os.path.join(tmp, n)
            for name, key, rows in (("m", "movements", cm), ("g", "go_arounds", cg),
                                    ("sm", "movements", sm), ("sg", "go_arounds", sg)):
                with open(p(name), "w") as f:
                    json.dump({"now": T + 2000, key: rows}, f)
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(cl.main(["--movements", p("m"), "--go-arounds", p("g"),
                                          "--shadow-movements", p("sm"), "--shadow-go-arounds", p("sg")]), 0)
            # the window starts at the first made arrival's gate time: the current one at T pairs
            self.assertIn("arrivals (ADS-B): current 2, shadow 1", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
