#!/usr/bin/env python3
"""Tests for tools/tune/floor.py (the receiver's floor per runway end), on
synthetic traces along RJFF's 16 final. Run: python3 tests/test_floor.py"""
import importlib.util
import math
import os
import sys
import tomllib
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
sys.path.insert(0, os.path.join(HERE, "..", "tools", "tune"))
import floor  # noqa: E402

spec = importlib.util.spec_from_file_location("toganomon", os.path.join(HERE, "..", "toganomon.py"))
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)
with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as _f:
    RJFF = tg.parse_config(tomllib.load(_f))
tg.configure(RJFF)


def setUpModule():
    # Every test file loads its own copy of toganomon.py, but they share
    # its modules (airport): configure again before this file's tests.
    tg.configure(RJFF)


RW = tg.airport.RUNWAYS[0]
HALF_KM = (RW["length_m"] or 3000) / 2000.0
T0 = 1_800_000_000.0


def point(dt, past_km, alt):
    """A point on the 16 final, past_km past the 16 threshold (negative: before it)."""
    along = past_km - HALF_KM
    ux, uy = math.sin(math.radians(RW["true_track"])), math.cos(math.radians(RW["true_track"]))
    x, y = along * ux, along * uy
    lat = RW["lat"] + y / 111.2
    lon = RW["lon"] + x / (111.2 * math.cos(math.radians(RW["lat"])))
    return [dt, lat, lon, alt, 140.0, RW["true_track"], 0, -700, None, "adsb_icao", alt, -700]


def doc(points):
    return {"icao": "abcdef", "timestamp": T0, "trace": points}


def lost(ft, km=-0.8):
    return {"end": "lost", "ft": ft, "km": km}


class Percentile(unittest.TestCase):
    def test_values(self):
        self.assertIsNone(floor.percentile([], 50))
        self.assertEqual(floor.percentile([5], 90), 5)
        self.assertEqual(floor.percentile([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(floor.percentile([3, 1, 2], 100), 3)


class ArrivalEnd(unittest.TestCase):
    def test_lost_before_the_threshold(self):
        d = doc([point(0, -3.0, 900), point(5, -2.0, 600), point(10, -0.8, 170),
                 point(4000, -50.0, 3000)])       # heard again much later: a new flight
        r = floor.arrival_end(d, T0, "16", 0.0)
        self.assertEqual(r["end"], "lost")
        self.assertEqual(r["ft"], 170)
        self.assertAlmostEqual(r["km"], -0.8, places=3)

    def test_trace_ends(self):
        r = floor.arrival_end(doc([point(0, -2.0, 600), point(5, -1.0, 200)]), T0, "16", 10.0)
        self.assertEqual((r["end"], r["ft"]), ("lost", 210))

    def test_ground_point(self):
        g = point(10, 0.5, "ground")
        r = floor.arrival_end(doc([point(0, -1.0, 200), point(5, 0.1, 20), g]), T0, "16", 0.0)
        self.assertEqual((r["end"], r["ft"]), ("ground", 20))
        self.assertAlmostEqual(r["km"], 0.1, places=3)

    def test_still_airborne(self):
        pts = [point(i * 30, -3.0, 1000) for i in range(25)]
        self.assertEqual(floor.arrival_end(doc(pts), T0, "16", 0.0)["end"], "airborne")

    def test_points_before_the_arrival_are_ignored(self):
        d = doc([point(0, -10.0, 3000), point(200, -1.0, 180)])
        r = floor.arrival_end(d, T0 + 200, "16", 0.0)
        self.assertEqual((r["end"], r["ft"]), ("lost", 180))

    def test_other_end(self):
        # the same point is far past the 34 threshold
        r = floor.arrival_end(doc([point(0, -0.8, 170)]), T0, "34", 0.0)
        self.assertAlmostEqual(r["km"], 2 * HALF_KM + 0.8, places=3)


class Summarize(unittest.TestCase):
    def test_floor_and_usable(self):
        rows = [("16", lost(100 + i)) for i in range(150)] + [("34", lost(400))] * 20
        s = floor.summarize(rows)
        self.assertEqual(s["16"]["n"], 150)
        self.assertAlmostEqual(s["16"]["ft"][50], 174.5)
        self.assertTrue(s["16"]["usable"])
        self.assertFalse(s["34"]["usable"])
        self.assertIn("only 20 arrivals", s["34"]["why"][0])

    def test_floor_out_of_range_is_not_used(self):
        s = floor.summarize([("16", lost(2500))] * 200)
        self.assertFalse(s["16"]["usable"])
        self.assertIn("outside", s["16"]["why"][0])

    def test_ground_receiver_is_usable_without_a_floor(self):
        rows = [("16", {"end": "ground", "ft": 20, "km": 0.3})] * 190 + [("16", lost(3000))] * 10
        s = floor.summarize(rows)
        self.assertEqual((s["16"]["ground"], s["16"]["lost"]), (190, 10))
        self.assertTrue(s["16"]["usable"])

    def test_lost_without_a_point_counts_but_has_no_floor(self):
        s = floor.summarize([("16", {"end": "lost", "ft": None, "km": None})], min_n=1)
        self.assertEqual(s["16"]["lost"], 1)
        self.assertIsNone(s["16"]["ft"][50])
        self.assertFalse(s["16"]["usable"])


class Drift(unittest.TestCase):
    def test_moved_floor_is_reported(self):
        a = floor.summarize([("16", lost(170))] * 5 + [("34", lost(300))] * 5, min_n=1)
        b = floor.summarize([("16", lost(400))] * 5 + [("34", lost(350))] * 5, min_n=1)
        self.assertEqual(floor.drift(a, b), [("16", 170, 400)])
        self.assertEqual(floor.drift(a, a), [])

    def test_ground_receiver_has_no_drift(self):
        g = [("16", {"end": "ground", "ft": 20, "km": 0.3})] * 9
        a = floor.summarize(g + [("16", lost(100))], min_n=1)
        b = floor.summarize(g + [("16", lost(900))], min_n=1)
        self.assertTrue(floor.sees_ground(a["16"]))
        self.assertEqual(floor.drift(a, b), [])


# ---------- stage 2: episodes ----------


if __name__ == "__main__":
    unittest.main()
