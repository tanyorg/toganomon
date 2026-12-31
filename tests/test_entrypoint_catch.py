#!/usr/bin/env python3
"""Tests for docker/entrypoint.sh's TOGANOMON_CATCH_IGNORE: catch_list and
the [catch] section it writes, read back by toganomon.py.
Run: python3 tests/test_entrypoint_catch.py"""
import importlib.util
import os
import re
import subprocess
import sys
import tomllib
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ENTRY = os.path.join(ROOT, "docker", "entrypoint.sh")
sys.path.insert(0, ROOT)     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon_ep", os.path.join(ROOT, "toganomon.py"))
toganomon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(toganomon)


def catch_list(value):
    """Run the entrypoint's catch_list on value: (exit status, output)."""
    with open(ENTRY, encoding="utf-8") as f:
        fn = re.search(r"\ncatch_list\(\) \{.*?\n\}\n", f.read(), re.S).group(0)
    r = subprocess.run(["sh", "-c", fn + 'catch_list "$1"', "sh", value], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def chime_line(value):
    """The [catch] chime line the entrypoint writes for TOGANOMON_CATCH_CHIME=value: (status, line)."""
    with open(ENTRY, encoding="utf-8") as f:
        text = f.read()
    fn = re.search(r"\ncatch_list\(\) \{.*?\n\}\n", text, re.S).group(0)
    blk = re.search(r'    if \[ -n "\$\{TOGANOMON_CATCH_CHIME:-\}" \].*?\n    fi\n', text, re.S).group(0)
    r = subprocess.run(["sh", "-c", 'log() { echo "$*"; }\n' + fn + blk + 'echo "$CATCH_CHIME"'],
                       env={"TOGANOMON_CATCH_CHIME": value, "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


class CatchChime(unittest.TestCase):
    def test_set_or_default(self):
        self.assertEqual(chime_line("MIL,HELI"), (0, 'chime = ["MIL", "HELI"]'))
        self.assertTrue(chime_line("")[1].startswith("#"))       # toganomon's default
        self.assertEqual(chime_line("MIL;")[0], 2)


class CatchList(unittest.TestCase):
    def ignore(self, value):
        rc, out = catch_list(value)
        self.assertEqual(rc, 0)
        cfg = tomllib.loads(f'[airport]\nicao = "RJFF"\n[catch]\nignore = [{out}]\n')
        return toganomon.parse_config(cfg, toganomon.load_airports(os.path.join(ROOT, "airports.json")))["catch"]["ignore"]

    def test_a_list(self):
        self.assertEqual(catch_list("JL,OC"), (0, '"JL", "OC"'))
        self.assertEqual(self.ignore(" jl , OC,, "), ["JL", "OC"])

    def test_none(self):
        self.assertEqual(catch_list(""), (0, ""))
        self.assertEqual(self.ignore(""), [])

    def test_only_letters_digits_commas_spaces(self):
        for bad in ('JL"]\n[paths]', "JL;OC", "J-L", "JL\tOC"):
            self.assertEqual(catch_list(bad)[0], 1, bad)

    def test_a_bad_entry_is_toganomon_s_to_refuse(self):
        with self.assertRaises(toganomon.ConfigError):
            self.ignore("J L")


if __name__ == "__main__":
    unittest.main()
