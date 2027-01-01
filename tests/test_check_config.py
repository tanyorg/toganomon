#!/usr/bin/env python3
"""--check-config: what a run needs, checked without writing anything."""

import contextlib
import importlib.util
import io
import json
import os
import stat
import tempfile
import time
import sys
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon_cc", os.path.join(HERE, "..", "toganomon.py"))
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)

METAR = "RJFF {d:02d}{h:02d}{m:02d}Z 34008KT 9999 FEW020 12/03 Q1021"


class CheckConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.now = time.time()
        os.makedirs(os.path.join(self.d, "run", "traces", "ab"))
        with open(os.path.join(self.d, "run", "traces", "ab", "trace_full_abcdef.json"), "w") as f:
            f.write("{}")
        self.write_aircraft(self.now - 5)

    def tearDown(self):
        os.chmod(os.path.join(self.d), stat.S_IRWXU)
        self.tmp.cleanup()

    def write_aircraft(self, t):
        with open(os.path.join(self.d, "run", "aircraft.json"), "w") as f:
            json.dump({"now": t, "aircraft": []}, f)

    def config(self, **paths):
        with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as f:
            doc = tomllib.load(f)
        p = os.path.join
        doc["paths"] = dict({
            "aircraft": p(self.d, "run", "aircraft.json"), "traces": p(self.d, "run", "traces"),
            "state": p(self.d, "lib", "state.json"), "history": p(self.d, "lib", "go_arounds.json"),
            "summary": p(self.d, "www", "summary.json"), "go_arounds": p(self.d, "www", "go-arounds.json"),
        }, **paths)
        tg.configure(tg.parse_config(doc))

    def levels(self, now=None):
        return {item: level for level, item, _ in tg.check_config(self.now if now is None else now)}

    def test_obsolete_keys(self):
        with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as f:
            doc = tomllib.load(f)
        doc["go_around"]["window_s"] = 600
        doc["go_around"]["missed_approach"] = False
        cfg = tg.parse_config(doc)
        self.assertNotIn("window_s", cfg["go_around"])          # accepted and dropped
        got = [m for lv, i, m in tg.check_config(self.now) if lv == "WARN" and i == "configuration"]
        self.assertEqual(got, ["no longer used since 1.0, can be removed: [go_around] window_s, "
                               "[go_around] missed_approach"])
        self.config()                           # a newer file: none
        self.assertEqual(tg.CONFIG_OBSOLETE, [])

    def test_all_ok(self):
        self.config()
        got = tg.check_config(self.now)
        self.assertEqual({lv for lv, _, _ in got}, {"OK"})
        self.assertEqual([i for _, i, _ in got][:len(tg.MODULES) + 2],
                         ["configuration"] + [m + ".py" for m in tg.MODULES] + ["aircraft"])
        self.assertFalse(os.path.exists(os.path.join(self.d, "lib")))      # nothing written

    def test_finals_next_to_toganomon(self):
        # A copy of toganomon.py without finals.py beside it: ERROR.
        lone = os.path.join(self.d, "lone")
        os.makedirs(lone)
        with open(os.path.join(HERE, "..", "toganomon.py")) as f, open(os.path.join(lone, "toganomon.py"), "w") as g:
            g.write(f.read())
        sp = importlib.util.spec_from_file_location("toganomon_lone", os.path.join(lone, "toganomon.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as f:
            doc = tomllib.load(f)
        doc["paths"] = {"aircraft": os.path.join(self.d, "run", "aircraft.json"),
                        "traces": os.path.join(self.d, "run", "traces"),
                        "airports": os.path.join(HERE, "..", "airports.json")}
        m.configure(m.parse_config(doc))
        got = {i: lv for lv, i, _ in m.check_config(self.now)}
        self.assertEqual(got["finals.py"], "ERROR")
        self.config()
        self.assertEqual(self.levels()["finals.py"], "OK")

    def test_lone_script_says_what_to_copy(self):
        # Run as a script with no module beside it: stops at once, saying so.
        import subprocess
        lone = os.path.join(self.d, "lone2")
        os.makedirs(lone)
        with open(os.path.join(HERE, "..", "toganomon.py")) as f, open(os.path.join(lone, "toganomon.py"), "w") as g:
            g.write(f.read())
        r = subprocess.run([sys.executable, "-I", os.path.join(lone, "toganomon.py"), "--check-config"],
                           capture_output=True, text=True, cwd=self.d)
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot import common", r.stderr)
        self.assertIn("copy all of toganomon's .py files into " + os.path.realpath(lone), r.stderr)

    def test_modules_through_a_link(self):
        # Installed as on a Pi: the files in a lib directory, a link to
        # toganomon.py elsewhere; the modules are found beside the real file.
        lib, bindir = os.path.join(self.d, "lib-tg"), os.path.join(self.d, "bin")
        os.makedirs(lib)
        os.makedirs(bindir)
        for name in ("toganomon",) + tg.MODULES:
            with open(os.path.join(HERE, "..", name + ".py")) as f, open(os.path.join(lib, name + ".py"), "w") as g:
                g.write(f.read())
        os.symlink(os.path.join(lib, "toganomon.py"), os.path.join(bindir, "toganomon.py"))
        sp = importlib.util.spec_from_file_location("toganomon_link", os.path.join(bindir, "toganomon.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as f:
            doc = tomllib.load(f)
        doc["paths"] = {"aircraft": os.path.join(self.d, "run", "aircraft.json"),
                        "traces": os.path.join(self.d, "run", "traces"),
                        "airports": os.path.join(HERE, "..", "airports.json")}
        m.configure(m.parse_config(doc))
        got = {i: (lv, msg) for lv, i, msg in m.check_config(self.now)}
        for name in tg.MODULES:
            self.assertEqual(got[name + ".py"], ("OK", os.path.join(lib, name + ".py")))

    def test_stale_or_missing_aircraft(self):
        self.config()
        self.write_aircraft(self.now - 600)
        self.assertEqual(self.levels()["aircraft"], "ERROR")
        os.remove(os.path.join(self.d, "run", "aircraft.json"))
        self.assertEqual(self.levels()["aircraft"], "ERROR")

    def test_traces(self):
        self.config(traces=os.path.join(self.d, "nowhere"))
        self.assertEqual(self.levels()["traces"], "ERROR")
        os.makedirs(os.path.join(self.d, "empty"))
        self.config(traces=os.path.join(self.d, "empty"))
        self.assertEqual(self.levels()["traces"], "WARN")

    def test_a_place_that_cannot_be_written(self):
        if os.geteuid() == 0:
            self.skipTest("root writes anywhere")
        ro = os.path.join(self.d, "ro")
        os.makedirs(ro)
        os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)
        try:
            self.config(state=os.path.join(ro, "lib", "state.json"), stats=os.path.join(ro, "stats"))
            lv = self.levels()
            self.assertEqual((lv["state"], lv["stats"], lv["summary"]), ("ERROR", "ERROR", "OK"))
        finally:
            os.chmod(ro, stat.S_IRWXU)

    def test_unreadable_history(self):
        os.makedirs(os.path.join(self.d, "lib"))
        with open(os.path.join(self.d, "lib", "go_arounds.json"), "w") as f:
            f.write("{not json")
        self.config()
        self.assertIn(("ERROR", "history"), [(lv, i) for lv, i, _ in tg.check_config(self.now)])

    def test_metar(self):
        path = os.path.join(self.d, "metar.txt")
        g = time.gmtime(self.now - 600)
        with open(path, "w") as f:
            f.write(METAR.format(d=g.tm_mday, h=g.tm_hour, m=g.tm_min))
        self.config(metar=path)
        self.assertEqual(self.levels()["metar"], "OK")
        g = time.gmtime(self.now - 6 * 3600)
        with open(path, "w") as f:
            f.write(METAR.format(d=g.tm_mday, h=g.tm_hour, m=g.tm_min))
        self.assertEqual(self.levels()["metar"], "WARN")

    def test_metar_archive(self):
        d = os.path.join(self.d, "wx")
        self.config(metar_archive=d)
        self.assertEqual(self.levels()["metar_archive"], "WARN")        # no directory yet
        os.makedirs(d)
        t = self.now - 1800
        g = time.gmtime(t)
        with open(os.path.join(d, "metar-%s.txt" % time.strftime("%Y-%m", g)), "w") as f:
            f.write("%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", g),
                                  METAR.format(d=g.tm_mday, h=g.tm_hour, m=g.tm_min)))
        self.assertEqual(self.levels()["metar_archive"], "OK")
        self.config()
        self.assertNotIn("metar_archive", self.levels())

    def test_aircraft_db(self):
        db = os.path.join(self.d, "db")
        os.makedirs(db)
        self.config(aircraft_db=db)
        self.assertEqual(self.levels()["aircraft_db"], "WARN")
        with open(os.path.join(db, "8.js"), "w") as f:
            f.write("{}")
        self.assertEqual(self.levels()["aircraft_db"], "OK")

    def run_main(self, toml_text):
        path = os.path.join(self.d, "c.toml")
        with open(path, "w") as f:
            f.write(toml_text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = tg.main(["-c", path, "--check-config"])
        return rc, out.getvalue()

    def test_exit_codes(self):
        rc, out = self.run_main('[airport]\nicao = "RJFF"\nnot_a_key = 1\n')
        self.assertEqual(rc, 2)
        self.assertTrue(out.startswith("ERROR configuration:"))
        p = os.path.join
        good = ('[airport]\nicao = "RJFF"\n[paths]\n'
                f'aircraft = "{p(self.d, "run", "aircraft.json")}"\ntraces = "{p(self.d, "run", "traces")}"\n'
                f'state = "{p(self.d, "lib", "state.json")}"\nhistory = "{p(self.d, "lib", "h.json")}"\n'
                f'summary = "{p(self.d, "www", "summary.json")}"\ngo_arounds = "{p(self.d, "www", "g.json")}"\n')
        rc, out = self.run_main(good)
        self.assertEqual(rc, 0, out)
        self.assertTrue(all(line.startswith("OK") for line in out.splitlines()), out)
        self.write_aircraft(self.now - 600)
        rc, out = self.run_main(good)
        self.assertEqual(rc, 1)
        self.assertIn("ERROR aircraft:", out)


if __name__ == "__main__":
    unittest.main()
