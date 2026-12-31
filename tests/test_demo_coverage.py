#!/usr/bin/env python3
"""Tests for tools/demo_coverage.py."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dc", os.path.join(HERE, "..", "tools", "demo_coverage.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

ARP = [35.0, 135.0]


def rec(points, mlat=0):
    """A saved record at the reference point, along = north."""
    return {"frame": {"rwy": "36", "center": ARP, "true_track": 0.0, "length_m": 3000}, "t": 1796100000,
            "p": [[t, a, 0.0, h, None, None, mlat, None] for t, a, h in points]}


class TestCorridor(unittest.TestCase):
    def setUp(self):
        dc.tg.airport.ARP_LAT, dc.tg.airport.ARP_LON = ARP

    def test_path_joins_gaps_and_skips_mlat(self):
        path = dc.track_path([rec([(0, 0.0, 500), (300, 10.0, 500)])])
        self.assertEqual(len(path), 21)                     # every 0.5 km, across the gap
        self.assertAlmostEqual(path[-1][1], 10.0)
        self.assertEqual(dc.track_path([rec([(0, 0.0, 500), (10, 1.0, 500)], mlat=1)]), [])

    def test_cells_near_the_track_only_any_height(self):
        path = dc.track_path([rec([(0, 0.0, 500), (60, 10.0, 500)])])
        cells = [[0, 2, 0, 10, 0, 3], [0, 2, 30, 10, 0, 3],     # on the track, low and high
                 [3, 2, 0, 10, 0, 3],                           # 7 km east: inside 8 km
                 [6, 2, 0, 10, 0, 3], [0, 12, 0, 10, 0, 3]]     # 13 km east, 20 km north: outside
        self.assertEqual(dc.corridor_cells(cells, path, 8), cells[:3])
        self.assertEqual(dc.corridor_cells(cells, [], 8), [])


class TestPage(unittest.TestCase):
    def test_patches_the_page_data_not_the_text_in_the_script(self):
        data = {"format": "toganomon-track", "version": 1, "coverage": None,
                "records": [rec([(0, 0.0, 500), (60, 10.0, 500)])]}
        page = ('<script>var s = \'<script type="application/json" id="t3-data">${data}<\\/script>\';\n</script>\n'
                f'<script type="application/json" id="t3-data">{json.dumps(data)}</script>\n<script>boot</script>\n')
        cov = {"v": dc.tracks.COV_VERSION, "t": 1, "params": {"arp": ARP}, "days": ["2026-12-01", "2026-12-03"],
               "n_days": 3, "complete": True, "cells": [[0, 2, 0, 10, 5, 3], [20, 20, 0, 10, 5, 3]]}
        with tempfile.TemporaryDirectory() as d:
            src, out, cf = (os.path.join(d, n) for n in ("in.html", "out.html", "coverage.json"))
            with open(src, "w") as f:
                f.write(page)
            with open(cf, "w") as f:
                json.dump(cov, f)
            argv = sys.argv
            sys.argv = ["demo_coverage.py", "--page", src, "--coverage", cf, "-o", out]
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    dc.main()
            finally:
                sys.argv = argv
            with open(out) as f:
                got = f.read()
        self.assertTrue(got.startswith(page.split("\n")[0]))           # the script text left as it was
        back = json.loads(dc.DATA_RE.findall(got)[-1][1])
        c = back["coverage"]
        self.assertEqual((c["cells"], c["days"], c["note"], back["coverageOn"]),
                         ([[0, 2, 0, 10, 5, 3]], ["2026-12-01", "2026-12-03"], "only along this track", True))
        self.assertEqual(back["coverageMax"], 45000)                    # opens at ALL
        self.assertTrue(got.endswith("<script>boot</script>\n"))


if __name__ == "__main__":
    unittest.main()
