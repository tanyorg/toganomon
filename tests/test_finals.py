#!/usr/bin/env python3
"""Tests for finals.py (final-outcome prototype, stage 1), on synthetic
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

spec = importlib.util.spec_from_file_location("toganomon", os.path.join(HERE, "..", "toganomon.py"))
tg = importlib.util.module_from_spec(spec)
sys.modules["toganomon"] = tg         # as when imported: update_finals_shadow passes itself on


@contextlib.contextmanager
def paths(tmp, history=""):
    """The traces and the history (tmp/history/) of a test run in tmp."""
    old = tg.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT
    os.makedirs(os.path.join(tmp, history), exist_ok=True)
    tg.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT = tmp, os.path.join(tmp, history, "go_arounds.json"), None
    try:
        yield
    finally:
        tg.TRACES_DIR, tg.GA_HISTORY, tg.GA_OUT = old
spec.loader.exec_module(tg)
with open(os.path.join(HERE, "..", "examples", "rjff.toml"), "rb") as _f:
    tg.configure(tg.parse_config(tomllib.load(_f)))
RW = tg.RUNWAYS[0]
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
        self.assertIsNone(finals.percentile([], 50))
        self.assertEqual(finals.percentile([5], 90), 5)
        self.assertEqual(finals.percentile([1, 2, 3, 4], 50), 2.5)
        self.assertEqual(finals.percentile([3, 1, 2], 100), 3)


class ArrivalEnd(unittest.TestCase):
    def test_lost_before_the_threshold(self):
        d = doc([point(0, -3.0, 900), point(5, -2.0, 600), point(10, -0.8, 170),
                 point(4000, -50.0, 3000)])       # heard again much later: a new flight
        r = finals.arrival_end(tg, d, T0, "16", 0.0)
        self.assertEqual(r["end"], "lost")
        self.assertEqual(r["ft"], 170)
        self.assertAlmostEqual(r["km"], -0.8, places=3)

    def test_trace_ends(self):
        r = finals.arrival_end(tg, doc([point(0, -2.0, 600), point(5, -1.0, 200)]), T0, "16", 10.0)
        self.assertEqual((r["end"], r["ft"]), ("lost", 210))

    def test_ground_point(self):
        g = point(10, 0.5, "ground")
        r = finals.arrival_end(tg, doc([point(0, -1.0, 200), point(5, 0.1, 20), g]), T0, "16", 0.0)
        self.assertEqual((r["end"], r["ft"]), ("ground", 20))
        self.assertAlmostEqual(r["km"], 0.1, places=3)

    def test_still_airborne(self):
        pts = [point(i * 30, -3.0, 1000) for i in range(25)]
        self.assertEqual(finals.arrival_end(tg, doc(pts), T0, "16", 0.0)["end"], "airborne")

    def test_points_before_the_arrival_are_ignored(self):
        d = doc([point(0, -10.0, 3000), point(200, -1.0, 180)])
        r = finals.arrival_end(tg, d, T0 + 200, "16", 0.0)
        self.assertEqual((r["end"], r["ft"]), ("lost", 180))

    def test_other_end(self):
        # the same point is far past the 34 threshold
        r = finals.arrival_end(tg, doc([point(0, -0.8, 170)]), T0, "34", 0.0)
        self.assertAlmostEqual(r["km"], 2 * HALF_KM + 0.8, places=3)


class Summarize(unittest.TestCase):
    def test_floor_and_usable(self):
        rows = [("16", lost(100 + i)) for i in range(150)] + [("34", lost(400))] * 20
        s = finals.summarize(rows)
        self.assertEqual(s["16"]["n"], 150)
        self.assertAlmostEqual(s["16"]["ft"][50], 174.5)
        self.assertTrue(s["16"]["usable"])
        self.assertFalse(s["34"]["usable"])
        self.assertIn("only 20 arrivals", s["34"]["why"][0])

    def test_floor_out_of_range_is_not_used(self):
        s = finals.summarize([("16", lost(2500))] * 200)
        self.assertFalse(s["16"]["usable"])
        self.assertIn("outside", s["16"]["why"][0])

    def test_ground_receiver_is_usable_without_a_floor(self):
        rows = [("16", {"end": "ground", "ft": 20, "km": 0.3})] * 190 + [("16", lost(3000))] * 10
        s = finals.summarize(rows)
        self.assertEqual((s["16"]["ground"], s["16"]["lost"]), (190, 10))
        self.assertTrue(s["16"]["usable"])

    def test_lost_without_a_point_counts_but_has_no_floor(self):
        s = finals.summarize([("16", {"end": "lost", "ft": None, "km": None})], min_n=1)
        self.assertEqual(s["16"]["lost"], 1)
        self.assertIsNone(s["16"]["ft"][50])
        self.assertFalse(s["16"]["usable"])


class Drift(unittest.TestCase):
    def test_moved_floor_is_reported(self):
        a = finals.summarize([("16", lost(170))] * 5 + [("34", lost(300))] * 5, min_n=1)
        b = finals.summarize([("16", lost(400))] * 5 + [("34", lost(350))] * 5, min_n=1)
        self.assertEqual(finals.drift(a, b), [("16", 170, 400)])
        self.assertEqual(finals.drift(a, a), [])

    def test_ground_receiver_has_no_drift(self):
        g = [("16", {"end": "ground", "ft": 20, "km": 0.3})] * 9
        a = finals.summarize(g + [("16", lost(100))], min_n=1)
        b = finals.summarize(g + [("16", lost(900))], min_n=1)
        self.assertTrue(finals.sees_ground(a["16"]))
        self.assertEqual(finals.drift(a, b), [])


# ---------- stage 2: episodes ----------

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
    return finals.episodes(tg, doc(points), 0.0)


class Shadow(unittest.TestCase):
    """shadow_run and toganomon's update_finals_shadow: one record per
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
            out += finals.shadow_run(tg, {"abcdef": d}, 0.0, now, emitted)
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
        first = finals.shadow_run(tg, {"abcdef": d1}, 0.0, now, emitted, look_s=180)
        self.assertEqual([r["outcome"] for r in first], ["landed"])
        self.assertNotEqual(finals.key(dict(first[0], t=first[0]["t"] + 0.007))[2], finals.key(first[0])[2])
        self.assertEqual(finals.shadow_run(tg, {"abcdef": d2}, 0.0, now + 60, emitted, look_s=180), [])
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
                new = finals.shadow_run(tg, {"abcdef": d}, 0.0, now, emitted, look_s=look)
                got = (now, new[0]) if new else None
                now += 60
            self.assertEqual((got[1]["outcome"], got[1]["look_s"]), ("landed", look))
            self.assertLessEqual(got[0] - end, look + 60)

    def test_update_finals_shadow_writes_once(self):
        import json
        import tempfile
        pts = self.go_around()
        d = doc(pts)
        end = T0 + pts[-1][0]
        last = pts[-1]
        snap = lambda now: {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 900}]}
        state = {"finals": []}                  # a running state (a new one rebuilds: test_rebuild)
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            out = os.path.join(tmp, "finals-shadow.jsonl")
            for now in (end + 60, end + 120, end + 180):
                tg.update_finals_shadow(state, snap(now), 0.0, out, loader=lambda hx: d, recent_loader=lambda hx: None)
            with open(out) as f:
                rows = [json.loads(line) for line in f]
        self.assertEqual([(r["outcome"], r["rwy"], r["run"]) for r in rows], [("go_around", "16", end + 60)])
        self.assertIn("abcdef", state["finals_near"])
        self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])

    def test_rebuild(self):
        """A state without finals rebuilds the last day from every trace_full
        file, once, and does not log that day to the shadow file again."""
        import json
        import tempfile
        pts = self.go_around()
        end = T0 + pts[-1][0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            os.makedirs(os.path.join(tmp, "ef"))
            with open(os.path.join(tmp, "ef", "trace_full_abcdef.json"), "w") as f:
                json.dump(doc(pts), f)
            out = os.path.join(tmp, "finals-shadow.jsonl")
            # far away now: only the rebuild can find it; written before (a
            # shadow before 1.0), it is still the state's
            ga_t = next(e["t"] for e in finals.episodes(tg, doc(pts), 0.0, now=end + 3600) if e["outcome"] == "go_around")
            state = {"finals_emitted": {"abcdef|16|%d" % round(ga_t): ga_t}}
            far = {"now": end + 4 * 3600, "aircraft": []}
            tg.update_finals_shadow(state, far, 0.0, out)
            self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])
            self.assertFalse(os.path.exists(out))
            tg.update_finals_shadow(state, dict(far, now=far["now"] + 60), 0.0, out)
            self.assertEqual([r["outcome"] for r in state["finals"]], ["go_around"])
            self.assertFalse(os.path.exists(out))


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

    def test_shadow_links_the_second_approach(self):
        # go around, fly a 12-minute circuit, land (lost low): over live runs
        a = approach(0, 15.0, 0.6)
        up = climb(a[-1][0] + 5, 0.6, 200)
        t2 = up[-1][0] + 720
        b = approach(t2, 15.0, 0.6)
        d, end = doc(a + up + b), T0 + b[-1][0]
        emitted, last, out = {}, {}, []
        now = T0 + 60
        while now <= end + 400:
            out += finals.shadow_run(tg, {"abcdef": d}, 0.0, now, emitted, look_s=180, last_ga=last)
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
            es = finals.episodes(tg, d, 0.0, now=T0 + pts[-1][0] + 900)
            self.assertEqual(es[0]["outcome"], "landed")
            self.assertAlmostEqual(finals.approach_angle(tg, d, es[0], 0.0), deg, delta=0.05)

    def test_short_final_gives_no_angle(self):
        pts = self.steep(3.0, from_km=8.0)
        d = doc(pts)
        es = finals.episodes(tg, d, 0.0, now=T0 + pts[-1][0] + 900)
        self.assertIsNone(finals.approach_angle(tg, d, es[0], 0.0))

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

    def test_shadow_records_the_angle_used_and_measured(self):
        pts = self.steep(3.45)
        d, end = doc(pts), T0 + pts[-1][0]
        emitted, out, now = {}, [], end + 60
        while not out and now < end + 900:
            out = finals.shadow_run(tg, {"abcdef": d}, 0.0, now, emitted,
                                    glide={"16": {"deg": 3.45, "src": "drift"}})
            now += 60
        r = out[0]
        self.assertEqual((r["outcome"], r["glide_deg"], r["glide_src"]), ("landed", 3.45, "drift"))
        self.assertAlmostEqual(r["approach_deg"], 3.45, delta=0.05)
        emitted, out, now = {}, [], end + 60
        while not out and now < end + 900:
            out = finals.shadow_run(tg, {"abcdef": d}, 0.0, now, emitted)
            now += 60
        self.assertEqual((out[0]["glide_deg"], out[0]["glide_src"]), (3.0, "default"))

    def test_update_finals_shadow_keeps_the_drift(self):
        import json
        import tempfile
        pts = self.steep(3.3)
        d = doc(pts)
        last = pts[-1]
        end = T0 + last[0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp, history="keep"):
            out = os.path.join(tmp, "finals-shadow.jsonl")
            with open(os.path.join(tmp, "glide-drift.json"), "w") as f:      # where 0.12's shadow kept it
                json.dump({"samples": {"34": [[T0, 3.0]]}}, f)
            state = {}
            for now in range(int(end) + 60, int(end) + 900, 60):
                snap = {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 200}]}
                tg.update_finals_shadow(state, snap, 0.0, out, loader=lambda hx: d, recent_loader=lambda hx: None)
            with open(os.path.join(tmp, "keep", "glide-drift.json")) as f:  # beside the history now
                drift = json.load(f)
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
        es = finals.episodes(tg, d, 0.0, now=T0 + a[-1][0] + 900)
        arr = [m for m in tg.detect_movements(d) if m[1] == "arr"]
        self.assertEqual(finals.gate_time(tg, d, es[0], 0.0), arr[0][0])

    def test_no_gate_time_when_given_up_before_the_gate(self):
        far = finals.gate_km(tg, "16") + 1.5          # given up outside the gate
        a = approach(0, 15.0, far)
        pts = a + climb(a[-1][0] + 5, -far, round(finals.glide_ft(far)))
        d = doc(pts)
        es = [e for e in finals.episodes(tg, d, 0.0, now=T0 + pts[-1][0] + 900) if e["outcome"] == "go_around"]
        self.assertTrue(es)
        self.assertIsNone(finals.gate_time(tg, d, es[0], 0.0))

    def test_lost_before_the_gate_is_no_landing(self):
        far = finals.gate_km(tg, "16") + 2.0
        a = approach(0, 15.0, far)
        es = finals.episodes(tg, doc(a), 0.0, now=T0 + a[-1][0] + 900)
        self.assertEqual((es[0]["outcome"], es[0]["reason"]), ("left", "lost_before_gate"))
        a = approach(0, 15.0, 0.6)
        es = finals.episodes(tg, doc(a), 0.0, now=T0 + a[-1][0] + 900)
        self.assertEqual((es[0]["outcome"], es[0]["reason"]), ("landed", "lost_low"))

    def test_gate_time_and_shadow_opens(self):
        a = approach(0, 15.0, 0.6)
        d, end = doc(a), T0 + a[-1][0]
        es = finals.episodes(tg, d, 0.0, now=end + 900)
        gt = finals.gate_time(tg, d, es[0], 0.0)
        self.assertIsNotNone(gt)
        self.assertLess(gt, end)
        opens = []
        out = finals.shadow_run(tg, {"abcdef": d}, 0.0, end + 30, {}, opens=opens)
        self.assertEqual((out, [o["outcome"] for o in opens]), ([], ["open"]))

    def test_update_finals_shadow_writes_finals_json(self):
        import json
        import tempfile
        a = approach(0, 15.0, 0.6)
        d, last = doc(a), a[-1]
        end = T0 + last[0]
        with tempfile.TemporaryDirectory() as tmp, paths(tmp):
            out = os.path.join(tmp, "finals-shadow.jsonl")
            state = {}
            for now in range(int(end) + 60, int(end) + 900, 60):
                snap = {"now": now, "aircraft": [{"hex": "abcdef", "lat": last[1], "lon": last[2], "alt_baro": 200}]}
                tg.update_finals_shadow(state, snap, 0.0, out, loader=lambda hx: d, recent_loader=lambda hx: None)
            with open(os.path.join(tmp, "finals.json")) as f:
                fj = json.load(f)
        self.assertEqual([(x["outcome"], x["final"]) for x in fj["finals"]], [("landed", True)])
        self.assertIsNotNone(fj["finals"][0]["gate_t"])


class ListsFrom(unittest.TestCase):
    """lists_from: go-arounds.json and movements.json made from finals.json."""

    def test_lists(self):
        now = T0 + 3500
        g1 = {"key": "abc|16|%d" % (T0 + 100), "hex": "abc", "rwy": "16", "outcome": "go_around", "t": T0 + 100,
              "start": T0, "release": T0 + 300, "gate_t": T0 + 60, "low_ft": 158, "low_km": 0.7, "gs": 127,
              "flight": "XYZ1", "final": True, "series": "abc|16|%d" % (T0 + 100), "series_n": 1}
        land = {"key": "abc|16|%d" % (T0 + 1000), "hex": "abc", "rwy": "16", "outcome": "landed", "t": T0 + 1000,
                "start": T0 + 800, "release": T0 + 1000, "gate_t": T0 + 950, "after": g1["key"], "final": True}
        g1["next"] = land["key"]
        hi = {"key": "def|34|%d" % (T0 + 200), "hex": "def", "rwy": "34", "outcome": "go_around", "t": T0 + 200,
              "start": T0 + 50, "release": T0 + 400, "gate_t": None, "low_ft": 1500, "low_km": 6.0, "final": True,
              "next": None}
        fdoc = {"finals": [g1, hi, land, {"hex": "zzz", "rwy": "16", "outcome": "open", "t": T0 + 3400}]}
        moves = [                               # the state's gate passes: [t, kind, rwy, hex, flight, gs, cat, _, src]
            [T0 + 950, "arr", "16", "abc", "XYZ1", 130, "A3"],   # an arrival: the finals give it
            [T0 + 250, "dep", "34", "def", None, 150, "A3"],     # inside its final (the climb): dropped
            [T0 + 3000, "dep", "16", "ggg", "ABC2", 160, "A3"],
            [T0 + 3100, "arr", "16", "mmm", "MLT3", 120, "A2", None, "mlat"]]
        frames = {"abc": ["JA000X", "A20N"]}
        cur_gas = {"airport": {"icao": "RJFF"}, "links": [], "go_arounds": [
            {"t": T0 + 95, "hex": "abc", "wind": {"dir": 140}, "qnh": 1025.0}]}
        gdoc, mdoc = finals.lists_from(tg, fdoc, moves, frames, cur_gas, now)
        self.assertEqual((gdoc["schema"], gdoc["airport"]), (2, {"icao": "RJFF"}))
        by = {g["hex"]: g for g in gdoc["go_arounds"]}
        self.assertEqual((by["abc"]["outcome"]["status"], by["abc"]["missed"], by["abc"]["climb_after_s"],
                          by["abc"]["wind"], by["abc"]["reg"]), ("landed", None, 40, {"dir": 140}, "JA000X"))
        self.assertEqual((by["def"]["outcome"]["status"], by["def"]["missed"]), ("pending", {"low_ft": 1500, "km": 6.0}))
        kinds = sorted((m["kind"], m["hex"], m["src"]) for m in mdoc["movements"])
        self.assertEqual(kinds, [("arr", "abc", "adsb"), ("arr", "mmm", "mlat"), ("dep", "ggg", "adsb"),
                                 ("ga", "abc", "adsb"), ("ga", "def", "adsb")])
        arr = next(m for m in mdoc["movements"] if m["kind"] == "arr" and m["hex"] == "abc")
        self.assertEqual((arr["gate_t"], arr["decided"]), (T0 + 950, True))
        later = finals.lists_from(tg, fdoc, moves, frames, cur_gas, T0 + 200 + finals.AFTER_S + 10)[0]
        self.assertEqual({g["hex"]: g["outcome"]["status"] for g in later["go_arounds"]}["def"], "not_landed")
        dep = next(m for m in mdoc["movements"] if m["kind"] == "dep")
        self.assertEqual((dep["flight"], dep["gs"], dep["reg"], dep["ga"]), ("ABC2", 160, None, None))
        mlat = next(m for m in mdoc["movements"] if m["src"] == "mlat")
        self.assertEqual((mlat["kind"], mlat["flight"]), ("arr", "MLT3"))

    def test_events_window(self):
        now = T0 + 90000
        rows = [{"hex": "abc", "rwy": "16", "outcome": "landed", "t": T0, "start": T0 - 200, "final": True},
                {"hex": "abc", "rwy": "16", "outcome": "landed", "t": T0 + 80000, "start": T0 + 79800,
                 "final": True}]
        moves = [[T0 + 100, "dep", "34", "abc"], [T0 + 85000, "dep", "34", "abc"], "junk", [None, "dep"]]
        ev = finals.events(tg, rows, moves, {}, now)
        self.assertEqual([(e["kind"], e["t"]) for e in ev], [("dep", T0 + 85000), ("arr", T0 + 80000)])

    def test_open_past_the_gate(self):
        """An open final past the gate is an arrival for now; one before it is not."""
        now = T0 + 600
        rows = [{"hex": "abc", "rwy": "16", "outcome": "open", "t": T0 + 560, "start": T0, "gate_t": T0 + 540},
                {"hex": "def", "rwy": "16", "outcome": "open", "t": T0 + 590, "start": T0 + 100, "gate_t": None}]
        ev = finals.events(tg, rows, [[T0 + 545, "arr", "16", "abc"]], {}, now)
        self.assertEqual([(e["kind"], e["hex"], e["t"], e["decided"]) for e in ev], [("arr", "abc", T0 + 540, False)])
        self.assertEqual(tg.summary_from({"aircraft": {}, "started": T0}, ev, now)["arrivals"], 1)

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
        sm = tg.summary_from(state, evs, now)
        self.assertEqual((sm["arrivals"], sm["departures"], sm["arrivals_mlat"], sm["departures_mlat"]), (1, 1, 1, 0))
        self.assertEqual((sm["go_arounds"], sm["last_go_around"]), (1, {"t": T0 + 100, "flight": "XYZ1"}))
        self.assertEqual((sm["runway"], sm["runway_t"], sm["total"], sm["with_pos"]), ("16", T0 + 3000, 2, 1))
        self.assertEqual(tg.public_movements_from(evs, now), {"now": now, "window_s": tg.WINDOW_S, "movements": evs})


class FinalsHistory(unittest.TestCase):
    """The go-around history from the state's finals (1.0, stage 4)."""

    def rows(self, nxt="landed"):
        ga = {"key": "abc|16|%d" % (T0 + 100), "hex": "abc", "rwy": "16", "outcome": "go_around", "t": T0 + 100,
              "reason": "seen_climb", "gate_t": T0 + 60, "low_ft": 158, "low_km": 0.7, "flight": "XYZ1",
              "series": "abc|16|%d" % (T0 + 100), "series_n": 1}
        land = {"key": "abc|16|%d" % (T0 + 1000), "hex": "abc", "rwy": "16", "outcome": nxt, "t": T0 + 1000,
                "gate_t": T0 + 950, "after": ga["key"]}
        return finals.finals_doc(None, [ga, land], [], T0 + 1200)["finals"]

    def run_history(self, history, rows, now):
        state = {"finals": rows, "movements": [], "go_arounds": [{"hex": "zzz", "t": T0, "rwy": "16"}]}
        return tg.update_history(history, state, now, trace_loader=lambda hx: None)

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
        h = self.run_history(h, [], T0 + 100 + tg.OUTCOME_WAIT_S + 1)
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
        self.assertEqual([(m[0], m[1], m[3], tg.move_src(m)) for m in got],
                         [(T0 + 950, "arr", "abc", "adsb"), (T0 + 3000, "dep", "ggg", "adsb"),
                          (T0 + 3100, "arr", "mmm", "mlat")])

    def test_track_marks(self):
        state = {"movements": [[T0 + 120, "dep", "16", "abc"], [T0 + 5000, "dep", "16", "abc"]],
                 "finals": [{"outcome": "go_around", "hex": "abc", "t": T0 + 100, "gate_t": T0 + 60,
                             "start": T0, "release": T0 + 300},
                            {"outcome": "go_around", "hex": "def", "t": T0 + 400, "gate_t": None},
                            {"outcome": "landed", "hex": "abc", "t": T0 + 1000, "gate_t": T0 + 950}],
                 "go_arounds": [{"hex": "zzz", "t": T0}]}
        self.assertEqual(tg.finals_track_marks(state),
                         [{"hex": "abc", "t": T0 + 120, "arr_t": T0 + 60, "missed": None},
                          {"hex": "def", "t": T0 + 400, "arr_t": None, "missed": True}])
        self.assertEqual(tg.finals_track_marks({"go_arounds": [{"hex": "zzz", "t": T0}]}), [{"hex": "zzz", "t": T0}])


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
                runs.append({finals.key(e) for e in finals.episodes(tg, sub, 0.0, now=now)} - {None})
            now += self.STEP
        return runs

    def assert_one_key(self, points, outcome):
        whole = [e for e in finals.episodes(tg, doc(points), 0.0, now=doc(points)["timestamp"] + 86400)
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
            starts |= {round(e["start"]) for e in finals.episodes(tg, sub, 0.0, now=now) if e["outcome"] == "go_around"}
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
        e, = finals.episodes(tg, doc(a), 0.0, now=end + finals.LOOK_S - 1)
        self.assertEqual(e["outcome"], "open")
        e, = finals.episodes(tg, doc(a), 0.0, now=end + finals.LOOK_S)    # the data went on: lost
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
        self.assertEqual(finals.go_arounds(tg, [e]), [e])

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
        self.assertGreater(e["low_ft"], tg.GATE_ARR_ALT_FT)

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
        saved = list(tg.RUNWAYS)
        tg.RUNWAYS.insert(0, other)                 # listed first, as 24R at RJBB
        try:
            pts, k = [], 13.0
            for i in range(40):
                cross = max(0.0, 0.9 - 0.05 * i)            # 0.3 km from 16X's line, then onto 16's
                pts.append(pt(5 * i, -k, round(finals.glide_ft(k)), cross_km=cross))
                k -= 0.33
            e, = eps_of(pts + [pt(205, 0.5, "ground", gs=40)])
        finally:
            tg.RUNWAYS[:] = saved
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
