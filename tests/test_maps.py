#!/usr/bin/env python3
"""Tests for the bundled TRACK 3D ground maps in maps/.
Run: python3 tests/test_maps.py"""
import glob
import hashlib
import json
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MAPS = os.path.join(ROOT, "maps")


def airports():
    with open(os.path.join(ROOT, "airports.json"), encoding="utf-8") as f:
        d = json.load(f)
    return d.get("airports", d)


class BundledMaps(unittest.TestCase):
    def metas(self):
        out = {}
        for p in sorted(glob.glob(os.path.join(MAPS, "track3d-map-*.json"))):
            icao = re.fullmatch(r"track3d-map-([A-Z0-9]+)\.json", os.path.basename(p)).group(1)
            with open(p, encoding="utf-8") as f:
                out[icao] = json.load(f)
        return out

    def test_every_bundled_airport_has_a_map(self):
        self.assertEqual(sorted(self.metas()), sorted(airports()))

    def test_map_is_centred_on_the_airports_arp(self):
        a = airports()
        for icao, meta in self.metas().items():
            self.assertEqual(meta["arp"], a[icao]["arp"], icao)

    def test_images_are_there_and_their_version_is_their_content(self):
        for icao, meta in self.metas().items():
            self.assertTrue(meta["layers"], icao)
            self.assertIn("OpenStreetMap", meta.get("attribution", ""), icao)
            for layer in meta["layers"]:
                name, _, v = layer["image"].partition("?v=")
                self.assertTrue(name.startswith(f"track3d-map-{icao}-") and name.endswith(".png"), name)
                with open(os.path.join(MAPS, name), "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:10], v, name)

    def test_the_airports_on_it_are_listed_own_first(self):
        for icao, meta in self.metas().items():
            a = meta.get("airports")
            self.assertTrue(a and a["list"], icao)
            self.assertIn("OurAirports", a["source"], icao)
            self.assertEqual((a["home"], a["list"][0]["icao"]), (icao, icao), icao)
            self.assertTrue(a["list"][0]["rwy"], icao)

    def test_nothing_else_in_the_directory(self):
        named = {"README.md", "bundled-maps.sha256"}
        for icao, meta in self.metas().items():
            named.add(f"track3d-map-{icao}.json")
            named.update(l["image"].partition("?v=")[0] for l in meta["layers"])
        self.assertEqual(sorted(os.listdir(MAPS)), sorted(named))


if __name__ == "__main__":
    unittest.main()
