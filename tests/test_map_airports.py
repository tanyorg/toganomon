#!/usr/bin/env python3
"""Unit tests for tools/map_airports.py (stdlib only, made-up airports)."""
import csv
import importlib.util
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("map_airports", os.path.join(HERE, "..", "tools", "map_airports.py"))
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

ARP = [35.0, 135.0]


def ap(ident, lat, lon, type_="medium_airport", icao="", gps="", iata=""):
    return {"ident": ident, "type": type_, "latitude_deg": str(lat), "longitude_deg": str(lon),
            "icao_code": icao, "gps_code": gps, "iata_code": iata}


def rw(ident, le, he, ends, length_ft="6000", closed="0"):
    return {"airport_ident": ident, "le_ident": le, "he_ident": he, "length_ft": length_ft, "closed": closed,
            "le_latitude_deg": str(ends[0]), "le_longitude_deg": str(ends[1]),
            "he_latitude_deg": str(ends[2]), "he_longitude_deg": str(ends[3])}


AIRPORTS = [
    ap("ZZHM", 35.0, 135.0, "large_airport", icao="ZZHM", iata="HOM"),
    ap("ZZNR", 35.3, 135.0, icao="ZZNR", iata="NER"),            # 33 km north
    ap("ZZML", 34.5, 135.0, gps="ZZML"),                          # military: gps_code only
    ap("ZZFR", 38.0, 135.0, icao="ZZFR"),                         # 333 km: off a 300 km map
    ap("JP-01", 35.1, 135.1, "heliport", gps="ZZHE"),
    ap("JP-02", 35.1, 135.2, "small_airport"),                    # no code
    ap("ZZCL", 35.2, 135.2, "closed", icao="ZZCL"),
    ap("ZZSH", 35.0, 135.5, "small_airport", gps="ZZSH"),         # short runway
    ap("ZZNO", 34.9, 135.1, "small_airport", gps="ZZNO"),         # no runway data
]
RUNWAYS = [
    rw("ZZHM", "16L", "34R", [35.01, 134.99, 34.99, 135.01]),
    rw("ZZHM", "16R", "34L", [35.01, 134.988, 34.99, 135.008]),
    rw("ZZNR", "09", "27", [35.3, 134.99, 35.3, 135.01]),
    rw("ZZNR", "H1", "H1", [35.3, 135.0, 35.3, 135.0]),           # helipad
    rw("ZZNR", "18", "36", [35.31, 135.0, 35.29, 135.0], closed="1"),
    rw("ZZML", "12", "30", [34.5, 134.99, 34.49, 135.01]),
    rw("ZZSH", "05", "23", [35.0, 135.49, 35.0, 135.51], length_ft="2000"),
    rw("ZZSH", "14", "32", ["", "", "", ""], length_ft="1500"),  # no thresholds
]


class Pieces(unittest.TestCase):
    def test_code_from_icao_else_gps(self):
        self.assertEqual(mp.code_of({"icao_code": "RJFF", "gps_code": "XXXX"}), "RJFF")
        self.assertEqual(mp.code_of({"icao_code": "", "gps_code": "rjfz"}), "RJFZ")
        self.assertEqual(mp.code_of({"icao_code": "RJT2", "gps_code": "JP-1"}), "")
        self.assertEqual(mp.code_of({}), "")

    def test_runway(self):
        self.assertEqual(mp.runway_of(RUNWAYS[0]), ["16L/34R", 35.01, 134.99, 34.99, 135.01])
        self.assertIsNone(mp.runway_of(RUNWAYS[3]))      # helipad
        self.assertIsNone(mp.runway_of(RUNWAYS[4]))      # closed
        self.assertIsNone(mp.runway_of(RUNWAYS[7]))      # no thresholds

    def test_inside_the_square(self):
        self.assertTrue(mp.inside(35.0 + 299 / 111.2, 135.0, ARP, 300))
        self.assertFalse(mp.inside(35.0 + 301 / 111.2, 135.0, ARP, 300))


class OnMap(unittest.TestCase):
    def test_list(self):
        lst = mp.airports_on_map(AIRPORTS, RUNWAYS, ARP, 300, "ZZHM")
        self.assertEqual([e["icao"] for e in lst], ["ZZHM", "ZZNO", "ZZNR", "ZZSH", "ZZML"])
        home = lst[0]
        self.assertEqual(home["iata"], "HOM")
        self.assertEqual([r[0] for r in home["rwy"]], ["16L/34R", "16R/34L"])   # both, as they are
        by = {e["icao"]: e for e in lst}
        self.assertEqual(by["ZZNR"]["rwy"], [["09/27", 35.3, 134.99, 35.3, 135.01]])
        self.assertIsNone(by["ZZML"]["iata"])
        self.assertEqual(by["ZZNO"]["rwy"], [])                                  # a point

    def test_min_runway(self):
        lst = mp.airports_on_map(AIRPORTS, RUNWAYS, ARP, 300, "ZZHM", min_runway_m=1000)
        self.assertEqual([e["icao"] for e in lst], ["ZZHM", "ZZNR", "ZZML"])

    def test_home_always_in(self):
        far = [ap("ZZFR", 38.0, 135.0, "heliport", icao="ZZFR")]
        self.assertEqual([e["icao"] for e in mp.airports_on_map(far, [], ARP, 300, "ZZFR")], ["ZZFR"])


class Tool(unittest.TestCase):
    def test_writes_into_the_map(self):
        with tempfile.TemporaryDirectory() as d:
            for name, rows in (("airports.csv", AIRPORTS), ("runways.csv", RUNWAYS)):
                with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
            path = os.path.join(d, "track3d-map-ZZHM.json")
            meta = {"arp": ARP, "layers": [{"half_km": 300, "image": "a.png?v=1"}, {"half_km": 50, "image": "b.png?v=2"}],
                    "attribution": "© OpenStreetMap contributors"}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            self.assertEqual(mp.main([path, "--ourairports", d]), 0)
            with open(path, encoding="utf-8") as f:
                out = json.load(f)
            self.assertEqual(out["layers"], meta["layers"])
            self.assertEqual(out["airports"]["home"], "ZZHM")
            self.assertIn("OurAirports", out["airports"]["source"])
            self.assertEqual(len(out["airports"]["list"]), 5)
            self.assertEqual(mp.main([path, "--ourairports", os.path.join(d, "none")]), 1)


if __name__ == "__main__":
    unittest.main()
