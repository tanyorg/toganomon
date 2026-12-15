#!/usr/bin/env python3
"""Tests for the bundled map step of docker/entrypoint.sh and for
maps/bundled-maps.sha256.
Run: python3 tests/test_entrypoint_map.py"""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ENTRY = os.path.join(ROOT, "docker", "entrypoint.sh")


def map_step():
    """The entrypoint's bundled-map lines, from its comment to the end of its if."""
    with open(ENTRY, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"# the airport's bundled TRACK 3D ground map.*?\nfi\n", text, re.S)
    return m.group(0)


class EntrypointMap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = os.path.join(self.tmp, "app", "maps")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.app)
        os.makedirs(self.out)
        self.new = b'{"arp": [1, 2], "airports": {}}\n'
        self.old = b'{"arp": [1, 2]}\n'
        self.write(self.app, "track3d-map-ZZZZ.json", self.new)
        for k in ("300", "50"):
            self.write(self.app, f"track3d-map-ZZZZ-{k}.png", b"new png")
        sums = "".join(f"{hashlib.sha256(b).hexdigest()}  track3d-map-ZZZZ.json\n" for b in (self.old, self.new))
        self.write(self.app, "bundled-maps.sha256", ("# test\n" + sums).encode())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, d, name, data):
        with open(os.path.join(d, name), "wb") as f:
            f.write(data)

    def read(self, name):
        with open(os.path.join(self.out, name), "rb") as f:
            return f.read()

    def run_step(self):
        script = 'log() { echo "$*"; }\nICAO=ZZZZ\nOUT="%s"\n%s' % (
            self.out, map_step().replace("/app/maps", self.app))
        r = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True)
        return r.stdout + r.stderr

    def test_none_there_is_copied(self):
        log = self.run_step()
        self.assertEqual(self.read("track3d-map-ZZZZ.json"), self.new)
        self.assertEqual(self.read("track3d-map-ZZZZ-50.png"), b"new png")
        self.assertIn("map: bundled track3d-map-ZZZZ", log)

    def test_an_earlier_bundled_one_is_replaced(self):
        self.write(self.out, "track3d-map-ZZZZ.json", self.old)
        self.write(self.out, "track3d-map-ZZZZ-300.png", b"old png")
        log = self.run_step()
        self.assertEqual(self.read("track3d-map-ZZZZ.json"), self.new)
        self.assertEqual(self.read("track3d-map-ZZZZ-300.png"), b"new png")
        self.assertIn("replaced", log)

    def test_one_made_by_hand_is_kept(self):
        mine = b'{"arp": [1, 2], "mine": true}\n'
        self.write(self.out, "track3d-map-ZZZZ.json", mine)
        self.write(self.out, "track3d-map-ZZZZ-300.png", b"my png")
        log = self.run_step()
        self.assertEqual(self.read("track3d-map-ZZZZ.json"), mine)
        self.assertEqual(self.read("track3d-map-ZZZZ-300.png"), b"my png")
        self.assertEqual(log, "")

    def test_the_same_one_is_left_alone(self):
        self.write(self.out, "track3d-map-ZZZZ.json", self.new)
        self.assertEqual(self.run_step(), "")


class BundledHashes(unittest.TestCase):
    def test_every_bundled_map_is_listed(self):
        r = subprocess.run(["python3", os.path.join(ROOT, "tools", "bundled_map_hashes.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
