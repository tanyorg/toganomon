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
    """A tracks day file record at the reference point, along = north."""
    return {"frame": {"rwy": "36", "center": ARP, "true_track": 0.0, "length_m": 3000},
            "p": [[t, a, 0.0, h, None, None, mlat, None] for t, a, h in points]}


class TestModel(unittest.TestCase):
    def test_horizon(self):
        self.assertEqual(dc.lost_share(0, 5, 1000, []), 0.0)          # near: seen
        self.assertEqual(dc.lost_share(0, 150, 1000, []), 1.0)        # far and low: below the horizon
        self.assertEqual(dc.lost_share(0, 150, 30000, []), 0.0)       # far and high: seen

    def test_ridge_hides_low_aircraft_in_its_sector_only(self):
        ridge = [(80.0, 100.0, 4.0)]
        self.assertEqual(dc.lost_share(20, 0, 1000, ridge), 1.0)      # east, low: behind it
        self.assertEqual(dc.lost_share(20, 0, 20000, ridge), 0.0)     # east, high: above it
        self.assertEqual(dc.lost_share(-20, 0, 1000, ridge), 0.0)     # west: no ridge
        self.assertEqual(dc.lost_share(0, 20, 1000, [(350.0, 10.0, 4.0)]), 1.0)   # sector across north

    def test_cells_use_adsb_positions_only(self):
        dc.tg.ARP_LAT, dc.tg.ARP_LON = ARP
        c = dc.demo_cells([rec([(0, 0.5, 500), (10, 0.5, 500)])], [])
        self.assertEqual(c, {(0, 0, 0): [10.0, 0.0, 1]})
        self.assertEqual(dc.demo_cells([rec([(0, 0.5, 500), (10, 0.5, 500)], mlat=1)], []), {})
        # a gap of any length is joined; nothing beyond the radius
        c = dc.demo_cells([rec([(0, 0.5, 500), (2000, 0.5, 500), (2100, 100.5, 500)])], [], radius_km=60)
        self.assertEqual(c[(0, 0, 0)][2], 1)
        self.assertAlmostEqual(sum(v[0] + v[1] for v in c.values()), 2000 + 60, delta=3)
        self.assertFalse(any(k[1] * 2 > 60 for k in c))


class TestPage(unittest.TestCase):
    def test_patches_the_page_data_not_the_text_in_the_script(self):
        data = {"format": "toganomon-track", "version": 1, "records": [{"t": 1796100000}],
                "map": {"arp": ARP, "layers": []}, "coverage": None}
        page = ('<script>var s = \'<script type="application/json" id="t3-data">${data}<\\/script>\';\n</script>\n'
                f'<script type="application/json" id="t3-data">{json.dumps(data)}</script>\n<script>boot</script>\n')
        tr = [rec([(t, 0.5, 500) for t in range(0, 101, 10)])] * 3
        with tempfile.TemporaryDirectory() as d:
            src, out, tracks = (os.path.join(d, n) for n in ("in.html", "out.html", "tracks-2026-12-03.jsonl"))
            with open(src, "w") as f:
                f.write(page)
            with open(tracks, "w") as f:
                f.write("".join(json.dumps(r) + "\n" for r in tr) + "bad\n")
            argv = sys.argv
            sys.argv = ["demo_coverage.py", "--page", src, "--tracks", tracks, "-o", out]
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    dc.main()
            finally:
                sys.argv = argv
            with open(out) as f:
                got = f.read()
        self.assertTrue(got.startswith(page.split("\n")[0]))           # the script text left as it was
        back = json.loads(dc.DATA_RE.findall(got)[-1][1])
        cov = back["coverage"]
        self.assertEqual((cov["v"], cov["days"], cov["note"], back["coverageOn"]),
                         (dc.tg.COV_VERSION, ["2026-12-03", "2026-12-03"], "imaginary receiver (demo)", True))
        self.assertEqual(cov["cells"], [[0, 0, 0, 300.0, 0.0, 3]])
        self.assertTrue(got.endswith("<script>boot</script>\n"))


if __name__ == "__main__":
    unittest.main()
