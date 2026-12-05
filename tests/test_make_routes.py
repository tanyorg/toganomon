#!/usr/bin/env python3
"""Tests for tools/make_routes.py. Run: python3 tests/test_make_routes.py"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("mr", os.path.join(HERE, "..", "tools", "make_routes.py"))
mr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mr)

BOM = "﻿"


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class MakeRoutes(unittest.TestCase):
    def src(self, d):
        put(os.path.join(d, "routes", "schema-01", "J", "JAL-all.csv"), BOM +
            "Callsign,Code,Number,AirlineCode,AirportCodes\n"
            "JAL300,JAL,300,JAL,RJFF-RJTT\n"
            "JAL0301,JAL,0301,JAL,RJTT-RJFF\n"
            "JAL9,JAL,9,JAL,RJFF\n"                      # one airport: not a route
            "JALX,JAL,X1,JAL,RJFF-RJTT\n")               # not a number
        put(os.path.join(d, "routes", "schema-01", "A", "ANA-all.csv"), BOM +
            "Callsign,Code,Number,AirlineCode,AirportCodes\n"
            "ANA1643,ANA,1643,ANA,RJOO-RJOM-RJOO\n")
        put(os.path.join(d, "airports", "schema-01", "R", "RJ.csv"), BOM +
            "Code,Name,ICAO,IATA,Location,CountryISO2,Latitude,Longitude,AltitudeFeet\n"
            "RJFF,Fukuoka Airport,RJFF,FUK,Fukuoka,JP,33.585899,130.451004,32\n"
            "RJTT,Tokyo Haneda,RJTT,HND,Tokyo,JP,35.552299,139.779999,35\n"
            "RJOO,Osaka Itami,RJOO,ITM,Osaka,JP,34.7855,135.438,50\n"
            "RJOM,Matsuyama,RJOM,,Matsuyama,JP,33.827202,132.699997,25\n"
            "RJCC,New Chitose,RJCC,CTS,Sapporo,JP,42.775,141.692,82\n")    # in no route

    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "sd"), os.path.join(d, "out")
            self.src(src)
            put(os.path.join(out, "OLD.json"), "{}")              # an airline gone
            put(os.path.join(out, "notes.txt"), "kept")
            n, airlines, written, removed = mr.build(src, out)
            self.assertEqual((n, airlines, removed), (3, 2, 1))
            with open(os.path.join(out, "JAL.json")) as f:
                self.assertEqual(json.load(f), {"300": "RJFF-RJTT", "301": "RJTT-RJFF"})
            with open(os.path.join(out, "ANA.json")) as f:
                self.assertEqual(json.load(f), {"1643": "RJOO-RJOM-RJOO"})
            with open(os.path.join(out, "airports.json")) as f:
                ap = json.load(f)
            self.assertEqual(sorted(ap), ["RJFF", "RJOM", "RJOO", "RJTT"])
            self.assertEqual(ap["RJFF"], ["FUK", 33.5859, 130.451])
            self.assertEqual(ap["RJOM"][0], None)                  # no IATA code
            self.assertFalse(os.path.exists(os.path.join(out, "OLD.json")))
            self.assertTrue(os.path.exists(os.path.join(out, "notes.txt")))
            with open(os.path.join(out, "index.json")) as f:
                self.assertEqual({k: v for k, v in json.load(f).items() if k != "updated"},
                                 {"routes": 3, "airlines": 2, "codes": "icao"})
            # a second run changes nothing; another default code changes index.json only
            self.assertEqual(mr.build(src, out)[2:], (0, 0))
            self.assertEqual(mr.build(src, out, "iata")[2:], (1, 0))

    def test_no_routes_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                mr.build(d, os.path.join(d, "out"))
            self.assertFalse(os.path.exists(os.path.join(d, "out")))

    def test_norm_number(self):
        self.assertEqual([mr.norm_number(x) for x in ("003", "300", "0", "12A", "x1", "")],
                         ["3", "300", "0", "12A", None, None])


if __name__ == "__main__":
    unittest.main()
