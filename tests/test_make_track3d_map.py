#!/usr/bin/env python3
"""Tests for tools/make_track3d_map.py (skipped without Pillow, python3-pil)."""
import contextlib
import importlib.util
import io
import os
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import PIL  # noqa: F401
except ImportError:
    raise unittest.SkipTest("Pillow (python3-pil) is not installed")
spec = importlib.util.spec_from_file_location("mm", os.path.join(HERE, "..", "tools", "make_track3d_map.py"))
mm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mm)

ARP = (35.0, 135.0)
D = 0.05                           # degrees


class TestDraw(unittest.TestCase):
    def test_island_and_coast(self):
        # an island: anticlockwise ring (land on the left)
        island = [(ARP[0] - D, ARP[1] - D), (ARP[0] - D, ARP[1] + D), (ARP[0] + D, ARP[1] + D),
                  (ARP[0] + D, ARP[1] - D), (ARP[0] - D, ARP[1] - D)]
        img = mm.draw([island], ARP, 20.0, 200)
        self.assertEqual(img.getpixel((100, 100)), mm.LAND)     # the island
        self.assertEqual(img.getpixel((5, 5)), mm.SEA)          # around it

    def test_mainland_edge_and_a_wrong_vote(self):
        # a coast south of the centre, drawn east to west: land on the left (south)
        coast = [(ARP[0] - 0.05, ARP[1] + 0.3), (ARP[0] - 0.05, ARP[1] - 0.3)]
        # a tiny stray way inside the land, the wrong way round: its one sea
        # vote must not turn the land into sea
        stray = [(ARP[0] - 0.1, ARP[1] - 0.001), (ARP[0] - 0.1, ARP[1] + 0.001)]
        img = mm.draw([coast, stray], ARP, 20.0, 200)
        self.assertEqual(img.getpixel((100, 20)), mm.SEA)       # north
        self.assertEqual(img.getpixel((100, 190)), mm.LAND)     # south

    @staticmethod
    def line(lon0, lon1, n=300):
        # a coast at 0.05 degrees south of the centre, east to west (land
        # south), with many points as OSM has (one vote per few pixels)
        return [(ARP[0] - 0.05, lon0 + (lon1 - lon0) * i / n) for i in range(n + 1)]

    def test_gap_in_the_coast_is_a_conflict(self):
        # a closed coast: land south, sea north; one region each, no conflict
        coast = self.line(ARP[1] + 0.3, ARP[1] - 0.3)
        st = {}
        mm.draw([coast], ARP, 20.0, 2000, st)
        self.assertEqual(st["conflict"][0], 0)
        # the coast stops short of the west edge: land and sea are one region
        broken = self.line(ARP[1] + 0.3, ARP[1] - 0.1)
        st = {}
        mm.draw([broken], ARP, 20.0, 2000, st)
        minority, total = st["conflict"]
        self.assertGreaterEqual(minority, mm.CONFLICT_MIN_VOTES)
        self.assertGreaterEqual(minority, mm.CONFLICT_SHARE * total)

    def test_main_stops_on_a_gap_or_a_remark(self):
        import json
        import tempfile

        def run(doc):
            with tempfile.TemporaryDirectory() as t:
                src = os.path.join(t, "coast.json")
                with open(src, "w") as f:
                    json.dump(doc, f)
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    rc = mm.main(["--icao", "ZZZZ", "--arp", str(ARP[0]), str(ARP[1]), "--layer", "20:2000",
                                  "--coast", src, "-o", t])
                return rc, err.getvalue(), sorted(os.listdir(t))

        way = lambda pts: {"type": "way", "geometry": [{"lat": a, "lon": o} for a, o in pts]}
        good = {"elements": [way(self.line(ARP[1] + 0.3, ARP[1] - 0.3))]}
        rc, _, files = run(good)
        self.assertEqual(rc, 0)
        self.assertIn("track3d-map-ZZZZ.json", files)
        gap = {"osm3s": {"timestamp_osm_base": "2026-12-08T05:05:05Z"},
               "elements": [way(self.line(ARP[1] + 0.3, ARP[1] - 0.1))]}
        rc, err, files = run(gap)
        self.assertEqual(rc, 1)
        self.assertIn("do not close", err)
        self.assertIn("2026-12-08T05:05:05Z", err)
        self.assertEqual(files, ["coast.json"])               # nothing written
        rc, err, files = run(dict(good, remark="runtime error: Query timed out"))
        self.assertEqual(rc, 1)
        self.assertIn("timed out", err)
        self.assertEqual(files, ["coast.json"])

    def test_chords(self):
        pts = [(0, 0), (1, 0), (2, 0), (5, 0), (5.5, 0)]
        self.assertEqual(mm.chords(pts, 4), [((0, 0), (5, 0))])
        self.assertEqual(mm.chords(pts, 1), [((0, 0), (1, 0)), ((1, 0), (2, 0)), ((2, 0), (5, 0))])
        self.assertEqual(mm.chords([(0, 0)], 4), [])

    def test_ways_of(self):
        doc = {"elements": [{"type": "way", "geometry": [{"lat": 1, "lon": 2}, {"lat": 3, "lon": 4}]},
                            {"type": "node", "lat": 1, "lon": 2}, {"type": "way", "geometry": [{"lat": 1}]}]}
        self.assertEqual(mm.ways_of(doc), [[(1, 2), (3, 4)]])


class FetchRetry(unittest.TestCase):
    class Resp:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    def opener(self, *outcomes):
        calls = []

        def urlopen(req, timeout):
            calls.append(req)
            o = outcomes[len(calls) - 1]
            if isinstance(o, Exception):
                raise o
            return self.Resp(o)
        return urlopen, calls

    def http(self, code):
        return mm.urllib.error.HTTPError(mm.OVERPASS, code, "x", {}, None)

    def test_busy_then_answer(self):
        urlopen, calls = self.opener(self.http(502), mm.urllib.error.URLError("timed out"), b'{"elements": []}')
        waits = []
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mm.fetch(ARP, 10, urlopen, waits.append), {"elements": []})
        self.assertEqual((len(calls), waits), (3, [30, 60]))

    def test_gives_up_and_other_errors(self):
        urlopen, calls = self.opener(*[self.http(504)] * 4)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(mm.urllib.error.HTTPError):
            mm.fetch(ARP, 10, urlopen, lambda s: None)
        self.assertEqual(len(calls), 4)
        urlopen, calls = self.opener(self.http(400))
        with self.assertRaises(mm.urllib.error.HTTPError):
            mm.fetch(ARP, 10, urlopen, lambda s: None)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
