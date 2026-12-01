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
