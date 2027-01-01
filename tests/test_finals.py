#!/usr/bin/env python3
"""Tests for finals.py (each final decided by how it ends), on synthetic
traces along RJFF's 16 final. Run: python3 tests/test_finals.py"""
import importlib.util
import contextlib
import math
import os
import sys
import tomllib
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import finals  # noqa: E402

sys.path.insert(0, os.path.join(HERE, ".."))     # the modules toganomon.py imports
spec = importlib.util.spec_from_file_location("toganomon", os.path.join(HERE, "..", "toganomon.py"))
tg = importlib.util.module_from_spec(spec)


@contextlib.contextmanager
def paths(tmp, history=""):
    """The traces and the history (tmp/history/) of a test run in tmp."""
    old = tg.airport.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT
    os.makedirs(os.path.join(tmp, history), exist_ok=True)
    tg.airport.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT = tmp, os.path.join(tmp, history, "go_arounds.json"), None
    try:
        yield
    finally:
        tg.airport.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT = old
spec.loader.exec_module(tg)
import history  # noqa: E402
import gates  # noqa: E402
import common  # noqa: E402
import tracks  # noqa: E402
with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as _f:
    RJFF = tg.parse_config(tomllib.load(_f))
tg.configure(RJFF)


def setUpModule():
    # Every test file loads its own copy of toganomon.py, but they share
    # its modules (airport, stats): configure again before this file's tests.
    tg.configure(RJFF)


RW = tg.airport.RUNWAYS[0]
HALF_KM = (RW["length_m"] or 3000) / 2000.0
T0 = 1_800_000_000.0


def doc(points):
    return {"icao": "abcdef", "timestamp": T0, "trace": points}


def pt(dt, past_km, alt, rate=-700, gs=140.0, trk=None, cross_km=0.0, cat=None):
    """A point past_km past the 16 threshold (negative: before it), cross_km
    to the right of the centre line; alt "ground" or ft."""
    along = past_km - HALF_KM
    r = math.radians(RW["true_track"])
    ux, uy = math.sin(r), math.cos(r)
    x, y = along * ux + cross_km * uy, along * uy - cross_km * ux
    lat = RW["lat"] + y / 111.2
    lon = RW["lon"] + x / (111.2 * math.cos(math.radians(RW["lat"])))
    trk = RW["true_track"] if trk is None else trk
    return [dt, lat, lon, alt, gs, trk, 0, rate, {"category": cat} if cat else None, "adsb_icao", alt, rate]


def approach(dt0, from_km, to_km, step_km=0.35, **kw):
    """Points down the 3-degree path from from_km to to_km before the threshold, 5 s apart."""
    out, k, dt = [], from_km, dt0
    while k >= to_km - 1e-9:
        out.append(pt(dt, -k, round(finals.glide_ft(k)), **kw))
        k, dt = k - step_km, dt + 5
    return out


def climb(dt0, past0, alt0, n=12, **kw):
    """n points climbing 150 ft every 5 s along the runway heading."""
    return [pt(dt0 + 5 * i, past0 + 0.4 * i, alt0 + 150 * i, rate=1800, **kw) for i in range(n)]


def eps_of(points):
    return finals.episodes(doc(points), 0.0)


class Shadow(unittest.TestCase):
    """live_run and toganomon's update_finals: one record per
    decided episode however many runs see it."""

    def go_around(self):
        a = [pt(10 * i, -40.0 + 0.1 * i, 3000, rate=0, trk=0) for i in range(150)] + approach(1500, 15.0, 0.1)
        return a + climb(a[-1][0] + 5, 0.1, 120)

    def test_window_doc(self):
        d = doc(self.go_around())
        sub = finals.window_doc(d, T0 + 600, 300)
        self.assertTrue(all(T0 + 300 <= T0 + p[0] <= T0 + 600 for p in sub["trace"]))
        self.assertIsNone(finals.window_doc(d, T0 - 10, 300))

    def test_one_record_over_many_runs(self):
        pts = self.go_around()
        d, emitted, out = doc(pts), {}, []
        now = T0 + 60
        while now <= T0 + pts[-1][0] + 2 * 1800 + 120:     # until it has left the window twice
            out += finals.live_run({"abcdef": d}, 0.0, now, emitted)
            now += 60
        self.assertEqual([(r["outcome"], r["key"], r["look_s"]) for r in out],
                         [("go_around", "abcdef|16|%d" % round(out[0]["t"]), finals.LOOK_S)])
        self.assertEqual(emitted, {})           # dropped after 2 windows

    def test_one_record_when_the_time_crosses_a_second(self):
        # The same point's time differs by milliseconds between trace_full
        # and the trace_recent joined to it (live: JAL327, JAL331 written
        # twice); round() of the decision time then crossed a second.
        a = approach(0, 15.0, 0.6)                  # lost 0.6 km out: landed (lost_low)
        last = a[-1][0]
        base = T0 + 0.4995 - ((T0 + last) % 1.0)
        d1 = dict(doc(a), timestamp=base)
        d2 = dict(doc(a), timestamp=base + 0.007)   # .4995 -> .5065: the next second
        now = base + last + 300
        emitted = {}
        first = finals.live_run({"abcdef": d1}, 0.0, now, emitted, look_s=180)
        self.assertEqual([r["outcome"] for r in first], ["landed"])
        self.assertNotEqual(finals.key(dict(first[0], t=first[0]["t"] + 0.007))[2], finals.key(first[0])[2])
        self.assertEqual(finals.live_run({"abcdef": d2}, 0.0, now + 60, emitted, look_s=180), [])
        self.assertEqual(len(emitted), 1)

    def test_emitted_as(self):
        em = {"abcdef|16|1000": 1000.4, "abcdef|34|2000": 2000.0}
        self.assertEqual(finals.emitted_as(em, ("abcdef", "16", 1001), 1000.6), "abcdef|16|1000")
        self.assertIsNone(finals.emitted_as(em, ("abcdef", "16", 1003), 1003.0))   # beyond 2 s: another one
        self.assertIsNone(finals.emitted_as(em, ("abcdef", "34", 1000), 1000.4))   # another runway end
        self.assertIsNone(finals.emitted_as(em, ("123456", "16", 1000), 1000.4))   # another aircraft
        self.assertEqual(finals.emitted_as({"abcdef|16|1000": 1000}, ("abcdef", "16", 1000), 1000.0),
                         "abcdef|16|1000")      # an older state kept whole seconds

    def test_look_s_decides_a_lost_landing_sooner(self):
        a = approach(0, 15.0, 0.6)                  # lost 0.6 km out, never seen again
        d, end = doc(a), T0 + a[-1][0]
        for look in (600, 180):
            emitted, got = {}, None
            now = end + 60
            while got is None and now < end + 900:
                new = finals.live_run({"abcdef": d}, 0.0, now, emitted, look_s=look)
                got = (now, new[0]) if new else None
                now += 60
            self.assertEqual((got[1]["outcome"], got[1]["look_s"]), ("landed", look))
            self.assertLessEqual(got[0] - end, look + 60)

    def test_update_finals_decides_once(self):
        import tempfile
        pts = self.go_around()
        d = doc(pts)
        end = T0 + pts[-1][0]
        last = pts[-1]
        snap = lambda now: {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 900}]}
        state = {"finals": []}                  # a running state (a new one rebuilds: test_rebuild)
        rows = []
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            for now in (end + 60, end + 120, end + 180):
                new, _, rebuilt = tg.update_finals(state, snap(now), 0.0, tmp, loader=lambda hx: d,
                                                   recent_loader=lambda hx: None)
                rows += [(r["outcome"], r["rwy"], now, rebuilt) for r in new]
        self.assertEqual(rows, [("go_around", "16", end + 60, False)])
        self.assertIn("abcdef", state["finals_near"])
        self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])

    def test_rebuild(self):
        """A state without finals rebuilds the last day from every trace_full
        file, once (and says so: its go-arounds are not logged again)."""
        import json
        import tempfile
        pts = self.go_around()
        end = T0 + pts[-1][0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            os.makedirs(os.path.join(tmp, "ef"))
            with open(os.path.join(tmp, "ef", "trace_full_abcdef.json"), "w") as f:
                json.dump(doc(pts), f)
            # far away now: only the rebuild can find it; written before (a
            # live run before 1.0), it is still the state's
            ga_t = next(e["t"] for e in finals.episodes(doc(pts), 0.0, now=end + 3600) if e["outcome"] == "go_around")
            state = {"finals_emitted": {"abcdef|16|%d" % round(ga_t): ga_t}}
            far = {"now": end + 4 * 3600, "aircraft": []}
            self.assertTrue(tg.update_finals(state, far, 0.0, tmp)[2])
            self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])
            self.assertFalse(tg.update_finals(state, dict(far, now=far["now"] + 60), 0.0, tmp)[2])
            self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])


class RebuildQnh(unittest.TestCase):
    """A rebuilt day reads each point with the QNH in force then
    ([paths] metar_archive), and only fully covered finals teach the drift."""

    def archive(self, tmp, reports):
        import time as _t
        d = os.path.join(tmp, "wx")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "metar-%s.txt" % _t.strftime("%Y-%m", _t.gmtime(T0))), "w") as f:
            for fetched, text in reports:
                f.write("%s\t%s\n" % (_t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(fetched)), text))
        return d

    def metar(self, t, q):
        import time as _t
        return "RJFF %sZ 34010KT 9999 FEW030 05/01 Q%d" % (_t.strftime("%d%H%M", _t.gmtime(t)), q)

    def test_qnh_by_the_time(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = self.archive(tmp, [(T0 - 3600 + 300, self.metar(T0 - 3600, 1003)),
                                   (T0 + 300, self.metar(T0, 1010))])
            rows = tg.airport.load_qnh_archive(d, T0 - 1800, T0 + 1800)
        self.assertEqual(rows, [(T0 - 3600, 1003.0), (T0, 1010.0)])
        self.assertIsNone(tg.airport.qnh_at(rows, T0 - 3601))              # before the first report
        self.assertEqual(tg.airport.qnh_at(rows, T0 - 1), 1003.0)
        self.assertEqual(tg.airport.qnh_at(rows, T0 + 600), 1010.0)
        self.assertIsNone(tg.airport.qnh_at(rows, T0 + tg.airport.QNH_MAX_AGE_S + 1))   # too old
        self.assertEqual(tg.airport.load_qnh_archive(None, T0, T0), [])
        self.assertEqual(tg.airport.load_qnh_archive("/nonexistent", T0, T0), [])

    def test_requnh_doc(self):
        off = tg.qnh_offset_ft(1013.0) - tg.airport.ELEVATION_FT
        rows = [(T0 - 600, 1003.0)]
        d = doc([[0, 33.5, 130.4, 1000], [10, 33.5, 130.4, "ground"]])
        out, covered = tg.requnh_doc(d, rows, off, T0 - 60)
        self.assertTrue(covered)
        self.assertAlmostEqual(out["trace"][0][3], 1000 + (1003.0 - 1013.0) * tg.airport.FT_PER_HPA)
        self.assertEqual(out["trace"][1][3], "ground")
        self.assertEqual(d["trace"][0][3], 1000)                            # the doc itself is not changed
        self.assertFalse(tg.requnh_doc(d, [], off, T0 - 60)[1])              # no report: not covered
        self.assertEqual(tg.requnh_doc(d, [], off, T0 - 60)[0]["trace"][0][3], 1000)

    def test_rebuild_learns_only_with_the_archive(self):
        import json
        import tempfile
        a = approach(0, 15.0, 0.6)                  # a long final, lost at the runway: landed
        end = T0 + a[-1][0]
        results = {}
        for name in ("archive", "none"):
            with tempfile.TemporaryDirectory() as tmp, paths(tmp):
                os.makedirs(os.path.join(tmp, "ef"))
                with open(os.path.join(tmp, "ef", "trace_full_abcdef.json"), "w") as f:
                    json.dump(doc(a), f)
                old = tg.METAR_ARCHIVE
                tg.METAR_ARCHIVE = self.archive(tmp, [(T0 - 900, self.metar(T0 - 1200, 1013))]) \
                    if name == "archive" else None
                try:
                    now = end + 3600
                    tg.update_finals({}, {"now": now, "aircraft": []}, 0.0, tmp)
                finally:
                    tg.METAR_ARCHIVE = old
                path = os.path.join(tmp, tg.FINALS_DRIFT_FILE)
                drift = {}
                if os.path.exists(path):
                    with open(path) as f:
                        drift = json.load(f)
                results[name] = len(drift.get("samples", {}).get("16", []))
        self.assertEqual(results, {"archive": 1, "none": 0})


class AfterGoAround(unittest.TestCase):
    """link_after: the next final of the same aircraft is a go-around's outcome."""

    def ep(self, hx, outcome, t, rwy="16"):
        return {"hex": hx, "rwy": rwy, "outcome": outcome, "t": T0 + t}

    def test_landing_after_a_go_around(self):
        ga, other, land = self.ep("a", "go_around", 0), self.ep("b", "landed", 300), self.ep("a", "landed", 900)
        finals.link_after([land, other, ga])
        self.assertEqual(land["after"], finals.key_str(ga))
        self.assertNotIn("after", other)
        self.assertNotIn("after", ga)

    def test_landing_on_the_other_runway_end(self):
        # the runway changes while an aircraft goes round (RJFF 2026-11-19:
        # TWB207, TWB235, ABL515 and ANA1278 went around on 16 and landed on
        # 34): the landing is still the go-around's outcome, whatever the end
        ga, land = self.ep("a", "go_around", 0, rwy="16"), self.ep("a", "landed", 1300, rwy="34")
        finals.link_after([ga, land])
        self.assertEqual(land["after"], finals.key_str(ga))

    def test_repeated_approaches_chain(self):
        # a flight inspection's low approaches (CKSTR12): each one after the last
        eps = [self.ep("c", "go_around", 600 * i) for i in range(4)] + [self.ep("c", "landed", 2700)]
        finals.link_after(eps)
        self.assertEqual([e.get("after") for e in eps], [None] + [finals.key_str(e) for e in eps[:4]])

    def test_left_passes_the_link_on(self):
        ga, left, land = self.ep("a", "go_around", 0), self.ep("a", "left", 400), self.ep("a", "landed", 1200)
        finals.link_after([ga, left, land])
        self.assertEqual((left["after"], land["after"]), (finals.key_str(ga), finals.key_str(ga)))

    def test_too_late_or_landed_first_is_no_outcome(self):
        ga, late = self.ep("a", "go_around", 0), self.ep("a", "landed", finals.AFTER_S + 60)
        finals.link_after([ga, late])
        self.assertNotIn("after", late)
        land, next_day = self.ep("b", "landed", 0), self.ep("b", "landed", 600)
        finals.link_after([land, next_day])
        self.assertNotIn("after", next_day)

    def test_carried_between_runs_and_dropped(self):
        last = {}
        ga = self.ep("a", "go_around", 0)
        finals.link_after([ga], last, now=T0 + 60)
        land = self.ep("a", "landed", 1500)
        finals.link_after([land], last, now=T0 + 1600)
        self.assertEqual((land["after"], last), (finals.key_str(ga), {}))
        finals.link_after([self.ep("x", "go_around", 0)], last, now=T0 + 60)
        finals.link_after([], last, now=T0 + finals.AFTER_S + 120)
        self.assertEqual(last, {})

    def test_live_run_links_the_second_approach(self):
        # go around, fly a 12-minute circuit, land (lost low): over live runs
        a = approach(0, 15.0, 0.6)
        up = climb(a[-1][0] + 5, 0.6, 200)
        t2 = up[-1][0] + 720
        b = approach(t2, 15.0, 0.6)
        d, end = doc(a + up + b), T0 + b[-1][0]
        emitted, last, out = {}, {}, []
        now = T0 + 60
        while now <= end + 400:
            out += finals.live_run({"abcdef": d}, 0.0, now, emitted, look_s=180, last_ga=last)
            now += 60
        self.assertEqual([(r["outcome"], r.get("after")) for r in out],
                         [("go_around", None), ("landed", out[0]["key"])])


class GlideDrift(unittest.TestCase):
    """approach_angle, drift_add and drift_angles: each runway end's glide
    angle learned from long landed finals, like ntpd's drift."""

    def steep(self, deg, dt0=0, from_km=14.0):
        out, k, dt = [], from_km, dt0
        while k >= 0.6 - 1e-9:
            out.append(pt(dt, -k, round(finals.glide_ft(k, deg))))
            k, dt = k - 0.35, dt + 5
        return out

    def test_glide_ft_default_and_angle(self):
        self.assertAlmostEqual(finals.glide_ft(10.0), finals.glide_ft(10.0, 3.0), delta=3)
        self.assertGreater(finals.glide_ft(10.0, 3.45), finals.glide_ft(10.0) + 250)

    def test_approach_angle_of_a_long_landed_final(self):
        for deg in (3.0, 3.45):
            pts = self.steep(deg)
            d = doc(pts)
            es = finals.episodes(d, 0.0, now=T0 + pts[-1][0] + 900)
            self.assertEqual(es[0]["outcome"], "landed")
            self.assertAlmostEqual(finals.approach_angle(d, es[0], 0.0), deg, delta=0.05)

    def test_short_final_gives_no_angle(self):
        pts = self.steep(3.0, from_km=8.0)
        d = doc(pts)
        es = finals.episodes(d, 0.0, now=T0 + pts[-1][0] + 900)
        self.assertIsNone(finals.approach_angle(d, es[0], 0.0))

    def fill(self, drift, end, t, deg, n=None):
        for i in range(finals.DRIFT_MIN_N if n is None else n):
            finals.drift_add(drift, end, t + i, deg)

    def days(self, drift, t, n, fixed=None):
        """drift_angles once a day for n days from t: [(angles, logs)]"""
        return [finals.drift_angles(drift, t + d * 86400, fixed) for d in range(n)]

    def test_drift_waits_for_enough_finals_then_slews(self):
        drift = {}
        self.fill(drift, "16", T0, 3.45, finals.DRIFT_MIN_N - 1)
        self.assertEqual(finals.drift_angles(drift, T0 + 100)[0], {})
        finals.drift_add(drift, "16", T0 + 200, 3.45)
        self.assertEqual(finals.drift_angles(drift, T0 + 300)[0], {})        # once a day
        got = [round(a["16"]["deg"], 2) for a, _ in self.days(drift, T0 + 86400, 6)]
        self.assertEqual(got, [3.1, 3.2, 3.3, 3.4, 3.45, 3.45])               # DRIFT_SLEW_DEG a day
        self.assertEqual(drift["settled"]["16"], 3.45)

    def test_first_learning_is_no_panic(self):
        drift = {}
        self.fill(drift, "16R", T0, 3.8)
        got = [a["16R"]["deg"] for a, _ in self.days(drift, T0 + 100, 6)]
        self.assertEqual([round(x, 2) for x in got], [3.1, 3.2, 3.3, 3.4, 3.5, 3.6])  # never stopped by panic

    def test_panic_once_settled(self):
        drift = {}
        self.fill(drift, "34", T0, 3.0)
        a, _ = finals.drift_angles(drift, T0 + 100)
        self.assertEqual(drift["settled"]["34"], 3.0)
        # heights 300 ft off (a broken QNH correction) read 3.87 deg
        later = T0 + (finals.DRIFT_DAYS + 1) * 86400
        self.fill(drift, "34", later, 3.87, 60)
        a, logs = finals.drift_angles(drift, later + 100)
        self.assertEqual(a["34"]["deg"], 3.0)
        self.assertTrue(any("not followed" in line for line in logs))
        # it comes back: followed again, no warning
        back = later + (finals.DRIFT_DAYS + 1) * 86400
        self.fill(drift, "34", back, 3.05)
        a, logs = finals.drift_angles(drift, back + 100)
        self.assertEqual(a["34"]["deg"], 3.05)
        self.assertFalse(any("not followed" in line for line in logs))

    def test_slow_change_is_caught_too(self):
        drift = {}
        self.fill(drift, "16", T0, 2.93)
        finals.drift_angles(drift, T0 + 100)
        got = []
        for d in range(1, 8):           # heights creeping up: each week's median 0.15 deg higher
            t = T0 + d * (finals.DRIFT_DAYS + 1) * 86400
            self.fill(drift, "16", t, 2.93 + 0.15 * d)
            a, logs = finals.drift_angles(drift, t + 100)
            got.append((round(a["16"]["deg"], 2), any("not followed" in line for line in logs)))
        self.assertEqual(got[:2], [(3.03, False), (3.13, False)])     # slewing after it
        self.assertEqual(got[2], (3.13, True))      # 0.45 from where it settled: held there
        self.assertTrue(all(w for _, w in got[2:]))

    def test_drift_held_in_range_and_warns(self):
        drift = {}
        out = []
        for d in range(10):                                     # new finals every day
            self.fill(drift, "34", T0 + d * 86400, 4.5)
            out.append(finals.drift_angles(drift, T0 + d * 86400 + 100))
        self.assertEqual(out[-1][0]["34"]["deg"], finals.DRIFT_RANGE_DEG[1])
        self.assertTrue(any("outside" in line for line in out[0][1]))

    def test_log_each_tenth_of_a_degree(self):
        drift = {}
        self.fill(drift, "16", T0, 3.25)
        logs = [line for _, ls in self.days(drift, T0 + 100, 4) for line in ls]
        self.assertEqual([line.split(" deg")[0][-12:] for line in logs], ["3.00 -> 3.10", "3.10 -> 3.20"])

    def test_old_samples_drop_and_fixed_wins(self):
        drift = {}
        self.fill(drift, "16", T0, 3.1)
        finals.drift_angles(drift, T0 + 100)
        g, _ = finals.drift_angles(drift, T0 + 100 + (finals.DRIFT_DAYS + 1) * 86400)
        self.assertEqual(drift["samples"]["16"], [])
        self.assertEqual(g["16"]["deg"], 3.1)                # kept until enough new ones come
        g, _ = finals.drift_angles(drift, T0 + 200, fixed={"16": 3.45})
        self.assertEqual((g["16"]["deg"], g["16"]["src"]), (3.45, "fixed"))

    def test_live_run_records_the_angle_used_and_measured(self):
        pts = self.steep(3.45)
        d, end = doc(pts), T0 + pts[-1][0]
        emitted, out, now = {}, [], end + 60
        while not out and now < end + 900:
            out = finals.live_run({"abcdef": d}, 0.0, now, emitted,
                                    glide={"16": {"deg": 3.45, "src": "drift"}})
            now += 60
        r = out[0]
        self.assertEqual((r["outcome"], r["glide_deg"], r["glide_src"]), ("landed", 3.45, "drift"))
        self.assertAlmostEqual(r["approach_deg"], 3.45, delta=0.05)
        emitted, out, now = {}, [], end + 60
        while not out and now < end + 900:
            out = finals.live_run({"abcdef": d}, 0.0, now, emitted)
            now += 60
        self.assertEqual((out[0]["glide_deg"], out[0]["glide_src"]), (3.0, "default"))

    def test_update_finals_keeps_the_drift(self):
        import json
        import tempfile
        pts = self.steep(3.3)
        d = doc(pts)
        last = pts[-1]
        end = T0 + last[0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp, history="keep"):
            path = os.path.join(tmp, "keep", "glide-drift.json")         # beside the history
            with open(path, "w") as f:
                json.dump({"samples": {"34": [[T0, 3.0]]}}, f)
            state, written = {}, []
            for now in range(int(end) + 60, int(end) + 900, 60):
                snap = {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 200}]}
                before = os.stat(path).st_mtime_ns
                os.utime(path, ns=(before - 10**9, before - 10**9))
                tg.update_finals(state, snap, 0.0, tmp, loader=lambda hx: d, recent_loader=lambda hx: None)
                written.append(os.stat(path).st_mtime_ns != before - 10**9)
            with open(path) as f:
                drift = json.load(f)
        # written when the landing added its sample (and the first time, in
        # the compact form), not on the runs that changed nothing
        self.assertLessEqual(sum(written), 2)
        self.assertFalse(written[-1])
        self.assertEqual(drift["samples"]["34"], [[T0, 3.0]])
        self.assertEqual(len(drift["samples"]["16"]), 1)
        self.assertAlmostEqual(drift["samples"]["16"][0][1], 3.3, delta=0.05)


class FinalsDoc(unittest.TestCase):
    """finals_doc and gate_time: finals.json, the last day's finals."""

    def r(self, hx, outcome, t, after=None, final_t=None):
        d = {"key": "%s|16|%d" % (hx, T0 + t), "hex": hx, "rwy": "16", "outcome": outcome, "t": T0 + t,
             "final_t": T0 + (final_t if final_t is not None else t)}
        if after:
            d["after"] = after
        return d

    def test_next_series_and_final(self):
        g1 = self.r("c", "go_around", 0)
        left = self.r("c", "left", 300, after=g1["key"])
        g2 = self.r("c", "go_around", 600, after=g1["key"])
        land = self.r("c", "landed", 1200, after=g2["key"], final_t=1400)
        other = self.r("d", "go_around", 100)
        doc = finals.finals_doc(None, [land, g2, left, g1, other], [], T0 + 1300)
        by = {x["key"]: x for x in doc["finals"]}
        self.assertEqual(doc["schema"], 2)
        self.assertEqual([x["t"] for x in doc["finals"]], sorted(x["t"] for x in doc["finals"]))
        self.assertEqual(by[g1["key"]]["next"], g2["key"])           # the left one passes it on
        self.assertEqual(by[g2["key"]]["next"], land["key"])
        self.assertIsNone(by[other["key"]]["next"])
        self.assertEqual([(by[k]["series"], by[k]["series_n"]) for k in (g1["key"], g2["key"])],
                         [(g1["key"], 1), (g1["key"], 2)])
        self.assertFalse(by[land["key"]]["final"])                   # waits for final_t
        self.assertTrue(by[g1["key"]]["final"])
        doc2 = finals.finals_doc(doc, [], [], T0 + 1500)
        self.assertTrue({x["key"]: x for x in doc2["finals"]}[land["key"]]["final"])

    def test_keeps_a_day_and_open_ones_last(self):
        old, new = self.r("a", "landed", 0), self.r("b", "landed", 90000)
        doc = finals.finals_doc(finals.finals_doc(None, [old], [], T0 + 10), [new], [{"hex": "e", "rwy": "16",
                                "outcome": "open", "t": T0 + 89990}], T0 + 90010)
        self.assertEqual([(x["hex"], x["final"]) for x in doc["finals"]], [("b", True), ("e", False)])

    def test_gate_time_is_the_current_arrival_time(self):
        a = approach(0, 15.0, 0.6)
        d = doc(a)
        es = finals.episodes(d, 0.0, now=T0 + a[-1][0] + 900)
        arr = [m for m in gates.detect_movements(d) if m[1] == "arr"]
        self.assertEqual(finals.gate_time(d, es[0], 0.0), arr[0][0])

    def test_no_gate_time_when_given_up_before_the_gate(self):
        far = finals.gate_km("16") + 1.5          # given up outside the gate
        a = approach(0, 15.0, far)
        pts = a + climb(a[-1][0] + 5, -far, round(finals.glide_ft(far)))
        d = doc(pts)
        es = [e for e in finals.episodes(d, 0.0, now=T0 + pts[-1][0] + 900) if e["outcome"] == "go_around"]
        self.assertTrue(es)
        self.assertIsNone(finals.gate_time(d, es[0], 0.0))

    def test_lost_before_the_gate_is_no_landing(self):
        far = finals.gate_km("16") + 2.0
        a = approach(0, 15.0, far)
        es = finals.episodes(doc(a), 0.0, now=T0 + a[-1][0] + 900)
        self.assertEqual((es[0]["outcome"], es[0]["reason"]), ("left", "lost_before_gate"))
        a = approach(0, 15.0, 0.6)
        es = finals.episodes(doc(a), 0.0, now=T0 + a[-1][0] + 900)
        self.assertEqual((es[0]["outcome"], es[0]["reason"]), ("landed", "lost_low"))

    def test_gate_time_and_live_run_opens(self):
        a = approach(0, 15.0, 0.6)
        d, end = doc(a), T0 + a[-1][0]
        es = finals.episodes(d, 0.0, now=end + 900)
        gt = finals.gate_time(d, es[0], 0.0)
        self.assertIsNotNone(gt)
        self.assertLess(gt, end)
        opens = []
        out = finals.live_run({"abcdef": d}, 0.0, end + 30, {}, opens=opens)
        self.assertEqual((out, [o["outcome"] for o in opens]), ([], ["open"]))

    def test_update_finals_keeps_the_finals(self):
        import tempfile
        a = approach(0, 15.0, 0.6)
        d, last = doc(a), a[-1]
        end = T0 + last[0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            state = {}
            for now in range(int(end) + 60, int(end) + 900, 60):
                snap = {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 200}]}
                fj = tg.update_finals(state, snap, 0.0, tmp, loader=lambda hx: d, recent_loader=lambda hx: None)[1]
            self.assertEqual(fj["finals"], state["finals"])
            self.assertFalse(os.path.exists(os.path.join(tmp, "finals.json")))
        self.assertEqual([(x["outcome"], x["final"]) for x in fj["finals"]], [("landed", True)])
        self.assertIsNotNone(fj["finals"][0]["gate_t"])


class Events(unittest.TestCase):
    """events: movements.json made from the finals and the gate passes."""

    def test_events_window(self):
        now = T0 + 90000
        rows = [{"hex": "abc", "rwy": "16", "outcome": "landed", "t": T0, "start": T0 - 200, "final": True},
                {"hex": "abc", "rwy": "16", "outcome": "landed", "t": T0 + 80000, "start": T0 + 79800,
                 "final": True}]
        moves = [[T0 + 100, "dep", "34", "abc"], [T0 + 85000, "dep", "34", "abc"], "junk", [None, "dep"]]
        ev = finals.events(rows, moves, {}, now)
        self.assertEqual([(e["kind"], e["t"]) for e in ev], [("dep", T0 + 85000), ("arr", T0 + 80000)])

    def test_open_past_the_gate(self):
        """An open final past the gate is an arrival for now; one before it is not."""
        now = T0 + 600
        rows = [{"hex": "abc", "rwy": "16", "outcome": "open", "t": T0 + 560, "start": T0, "gate_t": T0 + 540},
                {"hex": "def", "rwy": "16", "outcome": "open", "t": T0 + 590, "start": T0 + 100, "gate_t": None}]
        ev = finals.events(rows, [[T0 + 545, "arr", "16", "abc"]], {}, now)
        self.assertEqual([(e["kind"], e["hex"], e["t"], e["decided"]) for e in ev], [("arr", "abc", T0 + 540, False)])
        self.assertEqual(history.summary_from({"aircraft": {}, "started": T0}, ev, now)["arrivals"], 1)

    def test_one_final_keeps_its_gate_t(self):
        """The rows of one final share hex and gate_t whether it is open, landed
        or a go-around (none for a go-around given up before the gate)."""
        now = T0 + 900
        base = {"hex": "abc", "rwy": "16", "start": T0, "gate_t": T0 + 540}
        for outcome, t in (("open", T0 + 560), ("landed", T0 + 620), ("go_around", T0 + 600)):
            ev = finals.events([dict(base, outcome=outcome, t=t, final=outcome != "open")], [], {}, now)
            self.assertEqual([(e["hex"], e["gate_t"]) for e in ev], [("abc", T0 + 540)], outcome)
        ev = finals.events([dict(base, outcome="go_around", t=T0 + 500, gate_t=None)], [], {}, now)
        self.assertEqual([(e["kind"], e["gate_t"], e["final"]) for e in ev], [("ga", None, True)])

    def test_drift_add_once(self):
        drift = {}
        for _ in range(2):
            finals.drift_add(drift, "16", T0 + 0.4, 3.01)
        self.assertEqual(drift["samples"]["16"], [[T0, 3.01]])


class SummaryFrom(unittest.TestCase):
    """summary.json and movements.json made from finals.events."""

    def test_counts(self):
        now = T0 + 3600
        state = {"aircraft": {"abc": {"p": now - 10}, "ggg": {"p": None}}, "started": T0 - 100}
        evs = [{"t": T0 + 3000, "kind": "dep", "rwy": "16", "hex": "ggg", "flight": "ABC2", "src": "adsb"},
               {"t": T0 + 2900, "kind": "arr", "rwy": "16", "hex": "mmm", "flight": "MLT3", "src": "mlat"},
               {"t": T0 + 1000, "kind": "arr", "rwy": "16", "hex": "abc", "flight": "XYZ1", "src": "adsb"},
               {"t": T0 + 100, "kind": "ga", "rwy": "16", "hex": "abc", "flight": "XYZ1", "src": "adsb"},
               {"t": T0 - 90000, "kind": "arr", "rwy": "34", "hex": "old", "flight": None, "src": "adsb"}]
        sm = history.summary_from(state, evs, now)
        self.assertEqual((sm["arrivals"], sm["departures"], sm["arrivals_mlat"], sm["departures_mlat"]), (1, 1, 1, 0))
        self.assertEqual((sm["go_arounds"], sm["last_go_around"]), (1, {"t": T0 + 100, "flight": "XYZ1"}))
        self.assertEqual((sm["runway"], sm["runway_t"], sm["total"], sm["with_pos"]), ("16", T0 + 3000, 2, 1))
        self.assertEqual(history.public_movements_from(evs, now), {"now": now, "window_s": common.WINDOW_S, "movements": evs})


class FinalsHistory(unittest.TestCase):
    """The go-around history from the state's finals (1.0, stage 4)."""

    def rows(self, nxt="landed"):
        ga = {"key": "abc|16|%d" % (T0 + 100), "hex": "abc", "rwy": "16", "outcome": "go_around", "t": T0 + 100,
              "reason": "seen_climb", "gate_t": T0 + 60, "low_ft": 158, "low_km": 0.7, "flight": "XYZ1",
              "series": "abc|16|%d" % (T0 + 100), "series_n": 1}
        land = {"key": "abc|16|%d" % (T0 + 1000), "hex": "abc", "rwy": "16", "outcome": nxt, "t": T0 + 1000,
                "gate_t": T0 + 950, "after": ga["key"]}
        return finals.finals_doc(None, [ga, land], [], T0 + 1200)["finals"]

    def run_history(self, hist, rows, now):
        state = {"finals": rows, "movements": [], "go_arounds": [{"hex": "zzz", "t": T0, "rwy": "16"}]}
        return history.update_history(hist, state, now, trace_loader=lambda hx: None)

    def test_new(self):
        h = self.run_history([], self.rows(), T0 + 1200)
        self.assertEqual([(x["id"], x["kind"], x["arr_t"], x["climb_after_s"], x["missed"]) for x in h],
                         [("abc-%d" % (T0 + 100), "go_around", T0 + 60, 40, None)])  # not 0.12's zzz
        self.assertEqual(h[0]["outcome"], {"status": "landed", "t": T0 + 1000, "rwy": "16"})
        again = self.run_history([], self.rows("go_around"), T0 + 1200)
        self.assertEqual([x["outcome"]["status"] for x in again], ["again", "pending"])
        self.assertEqual(again[1]["series_n"], 2)

    def test_takes_over_012(self):
        old = {"id": "abc-%d" % (T0 + 95), "t": T0 + 95, "hex": "abc", "rwy": "16", "outcome": {"status": "pending"},
               "track": [], "track_from": None, "done": False, "wind": {"dir": 140}}
        h = self.run_history([old], self.rows(), T0 + 1200)
        self.assertEqual([(x["id"], x["key"], x["wind"]) for x in h], [("abc-%d" % (T0 + 95), "abc|16|%d" % (T0 + 100),
                                                                       {"dir": 140})])
        self.assertEqual(h[0]["outcome"]["status"], "landed")

    def test_finals_gone(self):
        h = self.run_history([], self.rows(), T0 + 1200)
        h[0]["outcome"] = {"status": "pending"}
        h = self.run_history(h, [], T0 + 100 + history.OUTCOME_WAIT_S + 1)
        self.assertEqual(h[0]["outcome"], {"status": "unknown"})


class StatsAndTracks(unittest.TestCase):
    """STATS and the track marks from the finals (1.0, stage 4)."""

    def test_stats_moves(self):
        new = [{"outcome": "landed", "t": T0 + 1000, "gate_t": T0 + 950, "rwy": "16", "hex": "abc", "flight": "XYZ1"},
               {"outcome": "go_around", "t": T0 + 100, "gate_t": T0 + 60, "rwy": "16", "hex": "abc"},
               {"outcome": "left", "t": T0 + 200, "rwy": "16", "hex": "lll"}]
        passes = [[T0 + 950, "arr", "16", "abc"],                   # the landing's: counted from the finals
                  [T0 + 120, "dep", "16", "abc"],                   # a go-around's climb: not a departure
                  [T0 + 3000, "dep", "16", "ggg"],
                  [T0 + 3100, "arr", "16", "mmm", None, None, None, None, "mlat"]]
        evs = [{"kind": "dep", "hex": "ggg", "t": T0 + 3000, "src": "adsb"},
               {"kind": "arr", "hex": "mmm", "t": T0 + 3100, "src": "mlat"},
               {"kind": "arr", "hex": "abc", "t": T0 + 1000, "src": "adsb"}]
        got = tg.stats_moves(new, passes, evs)
        self.assertEqual([(m[0], m[1], m[3], common.move_src(m)) for m in got],
                         [(T0 + 950, "arr", "abc", "adsb"), (T0 + 3000, "dep", "ggg", "adsb"),
                          (T0 + 3100, "arr", "mmm", "mlat")])

    def test_track_marks(self):
        state = {"movements": [[T0 + 120, "dep", "16", "abc"], [T0 + 5000, "dep", "16", "abc"]],
                 "finals": [{"outcome": "go_around", "hex": "abc", "t": T0 + 100, "gate_t": T0 + 60,
                             "start": T0, "release": T0 + 300},
                            {"outcome": "go_around", "hex": "def", "t": T0 + 400, "gate_t": None},
                            {"outcome": "landed", "hex": "abc", "t": T0 + 1000, "gate_t": T0 + 950}],
                 "go_arounds": [{"hex": "zzz", "t": T0}]}
        self.assertEqual(tracks.finals_track_marks(state),
                         [{"hex": "abc", "t": T0 + 120, "arr_t": T0 + 60, "missed": None},
                          {"hex": "def", "t": T0 + 400, "arr_t": None, "missed": True}])
        self.assertEqual(tracks.finals_track_marks({"go_arounds": [{"hex": "zzz", "t": T0}]}), [])


class LiveWindow(unittest.TestCase):
    """A stateless live run recomputes every minute from the last 30 minutes:
    a decided episode must keep its key from one run to the next."""
    WINDOW, STEP = 1800, 60

    def keys_by_run(self, points):
        d = doc(points)
        ts, end = d["timestamp"], d["timestamp"] + points[-1][0]
        runs, now = [], ts + 60
        while now <= end + self.WINDOW + 120:          # until the episode has left the window
            sub = dict(d, trace=[p for p in d["trace"] if now - self.WINDOW <= ts + p[0] <= now])
            if sub["trace"]:
                runs.append({finals.key(e) for e in finals.episodes(sub, 0.0, now=now)} - {None})
            now += self.STEP
        return runs

    def assert_one_key(self, points, outcome):
        whole = [e for e in finals.episodes(doc(points), 0.0, now=doc(points)["timestamp"] + 86400)
                 if e["outcome"] == outcome]
        self.assertEqual(len(whole), 1)
        seen = set().union(*self.keys_by_run(points))
        self.assertEqual(seen, {finals.key(whole[0])})

    def long_approach(self):
        # in the band from 15 km, 25 minutes of level flight before it:
        # the 30-minute window cuts the start off in later runs
        level = [pt(10 * i, -40.0 + 0.1 * i, 3000, rate=0, trk=0) for i in range(150)]
        return level + approach(1500, 15.0, 0.1)

    def test_go_around_key_is_stable(self):
        a = self.long_approach()
        self.assert_one_key(a + climb(a[-1][0] + 5, 0.1, 120), "go_around")

    def test_landing_key_is_stable(self):
        a = self.long_approach()
        t = a[-1][0]
        self.assert_one_key(a + [pt(t + 5, 0.5, "ground", gs=120), pt(t + 10, 1.0, "ground", gs=50)], "landed")

    def test_lost_low_key_is_stable(self):
        self.assert_one_key(self.long_approach(), "landed")

    def test_start_is_no_key(self):
        # the reason for the key: the start moves when the window cuts it
        a = self.long_approach()
        pts = a + climb(a[-1][0] + 5, 0.1, 120)
        d = doc(pts)
        ts = d["timestamp"]
        now, starts = ts + pts[-1][0] + 60, set()
        for back in (240, 180):                     # two windows, both holding the climb
            cut = ts + a[-1][0] - back
            sub = dict(d, trace=[p for p in d["trace"] if cut <= ts + p[0] <= now])
            starts |= {round(e["start"]) for e in finals.episodes(sub, 0.0, now=now) if e["outcome"] == "go_around"}
        self.assertEqual(len(starts), 2)


class Episodes(unittest.TestCase):
    def test_landed_on_the_ground(self):
        a = approach(0, 10.0, 0.1)
        t = a[-1][0]
        e, = eps_of(a + [pt(t + 5, 0.5, "ground", gs=120), pt(t + 10, 1.0, "ground", gs=90),
                         pt(t + 20, 1.6, "ground", gs=30)])
        self.assertEqual((e["outcome"], e["reason"], e["rwy"]), ("landed", "ground", "16"))
        self.assertEqual(e["t"], T0 + t + 5)            # the first ground point
        self.assertLess(e["start"], T0 + 60)            # opened back at the start of the run

    def test_landed_by_loss_is_final_later(self):
        a = approach(0, 10.0, 0.8)
        e, = eps_of(a + [pt(a[-1][0] + 4000, -40.0, 3000)])    # heard again much later
        self.assertEqual((e["outcome"], e["reason"]), ("landed", "lost_low"))
        self.assertEqual(e["final_t"], e["t"] + finals.LOOK_S)
        e, = eps_of(a)                  # the points stop in the band: maybe heard again
        self.assertEqual((e["outcome"], e["reason"]), ("open", "trace_ends"))
        end = T0 + a[-1][0]
        e, = finals.episodes(doc(a), 0.0, now=end + finals.LOOK_S - 1)
        self.assertEqual(e["outcome"], "open")
        e, = finals.episodes(doc(a), 0.0, now=end + finals.LOOK_S)    # the data went on: lost
        self.assertEqual((e["outcome"], e["reason"]), ("landed", "lost_low"))

    def test_lost_far_below_the_path_is_not_a_landing(self):
        # down to 200 ft 9 km out (a helicopter to a heliport under the final)
        a = approach(0, 12.0, 10.0) + [pt(60 + 5 * i, -(9.8 - 0.05 * i), 1900 - 170 * i, rate=-1500) for i in range(11)]
        e, = eps_of(a + [pt(4000, -40.0, 3000)])
        self.assertEqual((e["outcome"], e["reason"]), ("left", "lost_below_path"))

    def test_short_gap_on_the_way_down(self):
        a = approach(0, 10.0, 3.0)
        b = approach(a[-1][0] + 65, 2.0, 0.1)                   # 65 s unheard, then lower
        t = b[-1][0]
        e, = eps_of(a + b + [pt(t + 5, 0.5, "ground", gs=40)])
        self.assertEqual(e["outcome"], "landed")

    def test_long_gap_ends_the_final(self):
        a = approach(0, 10.0, 0.8)
        t = a[-1][0] + 520                                      # 9 minutes unheard, then low and up
        es = eps_of(a + [pt(t, -0.3, 100, rate=500)] + climb(t + 5, 0.1, 200))
        self.assertEqual([(e["outcome"], e["reason"]) for e in es], [("landed", "lost_low")])

    def test_go_around_seen(self):
        a = approach(0, 10.0, 0.2)
        e, = eps_of(a + climb(a[-1][0] + 5, 0.3, 150))
        self.assertEqual((e["outcome"], e["reason"]), ("go_around", "seen_climb"))
        self.assertLessEqual(e["low_ft"], 100)
        self.assertTrue(finals.owned([e], e["t"] + 30))         # its climb is not a departure
        self.assertEqual(finals.go_arounds([e]), [e])

    def test_touch_and_go(self):
        a = approach(0, 10.0, 0.1)
        t = a[-1][0]
        g = [pt(t + 5, 0.5, "ground", gs=125), pt(t + 10, 1.0, "ground", gs=120)]
        e, = eps_of(a + g + climb(t + 15, 1.4, 100))
        self.assertEqual((e["outcome"], e["reason"]), ("touch_and_go", "ground_then_climb"))

    def test_lost_low_then_seen_climbing(self):
        a = approach(0, 10.0, 0.8)
        e, = eps_of(a + climb(a[-1][0] + 70, 3.5, 1200))
        self.assertEqual((e["outcome"], e["reason"]), ("ga_or_tg", "unseen_low"))

    def test_unseen_over_the_threshold(self):
        # lost 4 km out at 700 ft, seen again past the threshold low and
        # climbing (RJBB 2026-11-20 AAR1145): it may have touched down
        a = approach(0, 10.0, 4.0)
        t = a[-1][0] + 90
        e, = eps_of(a + [pt(t, 1.5, 270, rate=1500)] + climb(t + 5, 1.9, 450))
        self.assertEqual((e["outcome"], e["reason"]), ("ga_or_tg", "unseen_over_runway"))

    def test_joins_the_band_late(self):
        # comes down outside the band, turns onto the final at about 1000 ft
        # 4.5 km out and climbs away at once (RJTT 2026-11-19 CPA548, RWY22)
        side = [pt(5 * i, -(7.0 - 0.25 * i), 1600 - 60 * i, trk=RW["true_track"] - 40, cross_km=-(3.0 - 0.27 * i))
                for i in range(10)]
        on = [pt(50 + 5 * i, -(4.5 - 0.3 * i), 990, rate=0) for i in range(3)]
        e, = eps_of(side + on + climb(65, -3.6, 1100, n=10))
        self.assertEqual(e["outcome"], "go_around")

    def test_missed_approach_above_the_gate(self):
        a = approach(0, 12.0, 6.0)                              # down to about 1100 ft, 6 km out
        e, = eps_of(a + climb(a[-1][0] + 5, -5.8, 1150, n=8))
        self.assertEqual(e["outcome"], "go_around")
        self.assertGreater(e["low_ft"], tg.gates.GATE_ARR_ALT_FT)

    def test_small_climb_far_out_is_no_go_around(self):
        # turning onto the final at about 1000 ft far out, up 200 ft and down
        # again (RJFF 2026-11-29 TVJ810, a visual approach to 34)
        a = approach(0, 12.0, 6.0) + [pt(200, -5.5, 990)]     # down to 990 ft, 5.5 km out
        bump = [pt(205, -5.4, 1150, rate=1400), pt(210, -5.3, 1230, rate=1400)]
        b = approach(215, 5.1, 0.1)
        e, = eps_of(a + bump + b + [pt(b[-1][0] + 5, 0.5, "ground", gs=40)])
        self.assertEqual(e["outcome"], "landed")

    def test_repeated_approaches_are_episodes_each(self):
        a = approach(0, 10.0, 0.2)
        c = climb(a[-1][0] + 5, 0.3, 150)
        b = approach(c[-1][0] + 400, 10.0, 0.2)
        c2 = climb(b[-1][0] + 5, 0.3, 150)
        es = eps_of(a + c + b + c2)
        self.assertEqual([e["outcome"] for e in es], ["go_around", "go_around"])
        self.assertLessEqual(es[0]["release"], es[1]["start"])

    def test_broke_off_high(self):
        a = approach(0, 12.0, 8.0)
        t = a[-1][0]
        away = [pt(t + 5 * i, -8.0, 1500, rate=0, trk=RW["true_track"] + 90, cross_km=0.4 * i) for i in range(1, 12)]
        e, = eps_of(a + away)
        self.assertEqual((e["outcome"], e["reason"]), ("left", "out_of_band"))

    def test_not_a_final(self):
        across = [pt(5 * i, -5.0, 3000, rate=0, trk=RW["true_track"] + 90, cross_km=-3 + 0.4 * i) for i in range(15)]
        self.assertEqual(eps_of(across), [])
        roll = [pt(0, 0.3, "ground", gs=60), pt(10, 1.0, "ground", gs=130)]
        self.assertEqual(eps_of(roll + climb(20, 1.6, 100)), [])     # a departure

    def test_follows_a_parallel_final(self):
        # a second runway 1.2 km to the right: far out both bands hold the
        # aircraft; it starts nearer the second one's centre line, then lines
        # up on the first (RJBB 24L/24R)
        r = math.radians(RW["true_track"])
        other = dict(RW, ends=("16X", "34X"), lat=RW["lat"] - 1.2 * math.sin(r) / 111.2,
                     lon=RW["lon"] + 1.2 * math.cos(r) / (111.2 * math.cos(math.radians(RW["lat"]))))
        saved = list(tg.airport.RUNWAYS)
        tg.airport.RUNWAYS.insert(0, other)                 # listed first, as 24R at RJBB
        try:
            pts, k = [], 13.0
            for i in range(40):
                cross = max(0.0, 0.9 - 0.05 * i)            # 0.3 km from 16X's line, then onto 16's
                pts.append(pt(5 * i, -k, round(finals.glide_ft(k)), cross_km=cross))
                k -= 0.33
            e, = eps_of(pts + [pt(205, 0.5, "ground", gs=40)])
        finally:
            tg.airport.RUNWAYS[:] = saved
        self.assertEqual((e["outcome"], e["rwy"]), ("landed", "16"))

    def test_low_crossing_far_out_is_no_final(self):
        # a light aircraft along the coast at 450 ft, 12 km out, then up
        # 500 ft (KJFK 2026-11-15 C8154)
        pts = [pt(5 * i, -(14.0 - 0.25 * i), 450) for i in range(10)] + climb(50, -11.5, 450)
        self.assertEqual(eps_of(pts), [])

    def test_rotorcraft_is_no_final(self):
        # helicopters set down anywhere (KJFK 2026-11-15 N84BL): no episode
        a = approach(0, 10.0, 0.2, cat="A7")
        self.assertEqual(eps_of(a + climb(a[-1][0] + 5, 0.3, 150, cat="A7")), [])

    def test_slow_past_threshold_is_landed(self):
        # a transponder that never says "ground" and keeps an altitude
        # (KLAX 2026-11-13 N57111: 225 ft at 10 kt; its lowest point was past
        # the threshold): down once slow
        a = approach(0, 10.0, 0.2)
        t = a[-1][0]
        roll = [pt(t + 5 * i, 0.3 + 0.15 * i, 60, rate=0, gs=gs)
                for i, gs in enumerate((130, 110, 90, 70, 55, 40, 25, 15))]
        es = eps_of(a + roll + [pt(t + 60 + 30 * i, 1.5, 60, rate=0, gs=10) for i in range(30)])
        self.assertEqual([(e["outcome"], e["reason"]) for e in es], [("landed", "slow_past_threshold")])
        self.assertEqual(es[0]["t"], T0 + roll[4][0])

    def test_fast_roll_then_climb_is_still_touch_and_go(self):
        a = approach(0, 10.0, 0.2)
        t = a[-1][0]
        roll = [pt(t + 5 * i, 0.3 + 0.3 * i, "ground", rate=0, gs=120) for i in range(4)]
        es = eps_of(a + roll + climb(t + 25, 1.6, 100))
        self.assertEqual(es[0]["outcome"], "touch_and_go")

    def test_mlat_points_are_not_judged(self):
        a = approach(0, 10.0, 0.2)
        for p in a:
            p[9] = "mlat"
        self.assertEqual(eps_of(a + climb(a[-1][0] + 5, 0.3, 150)), [])


if __name__ == "__main__":
    unittest.main()
