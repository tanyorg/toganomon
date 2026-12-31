#!/usr/bin/env python3
"""toganomon: airport arrivals, departures and probable go-arounds from
readsb traces.

Run every minute (cron or a systemd timer):

    toganomon.py [-c /etc/toganomon.toml]
    toganomon.py [-c ...] --check-runways   # configured runways vs real traffic

Each run reads readsb's aircraft.json, records the ICAO address (hex) of
every aircraft heard in the last SEEN_S seconds, drops addresses not heard
for WINDOW_S, and writes a small JSON summary:

    {"now": <readsb time>, "window_s": 86400, "total": N, "with_pos": M,
     "started": <first run time>, "arrivals": A, "departures": D,
     "runway": "<designator>" | null, "runway_t": <time of the last movement>,
     "runways": {"arr": [<designator>, ...], "dep": [...]},
     "go_arounds": G, "last_go_around": {"t", "flight"} | null}

"with_pos" counts aircraft that reported a position at least once in the
window; "total" also includes Mode S-only aircraft. "runway" is the runway
of the last movement; "runways" the runways in use, several at an airport
that lands on some and takes off from others (runways_in_use). Arrivals,
departures and the runways leave out the arrival and the climb that make
up a go-around (counted_movements): a go-around is counted once, as a
go-around.

Departures and arrivals come from readsb's per-aircraft traces (a point every
few seconds, `--write-json-globe-index`; trace_recent of every aircraft near
and low now or within CANDIDATE_KEEP_S): a point inside a runway gate (a box
around the extended centreline, tracking along the runway) that is
descending below the arrival altitude is an arrival, climbing below the
departure altitude a departure, but only once the altitude has really risen
DEP_CONFIRM_FT within DEP_CONFIRM_S (the baro rate alone flips positive in
gusts on final). One aircraft counts at most once per kind
within DEDUP_S unless the other kind came in between (so arrival, go-around,
arrival again all count). The runway is the one the last movement used. On
the first run (no movements in the state yet) the last 24 hours are rebuilt
from trace_full_* files.

A probable go-around is an arrival followed by a departure of the same
aircraft on the same runway within the go-around window; a real turnaround
takes far longer. Arrivals slower than min_gs_kt or of excluded emitter
categories (rotorcraft, A7) are not paired, nor a departure after the
aircraft was on the ground slower than min_gs_kt (it landed; a rotorcraft
that sends a wrong category is caught here). A missed approach above the
gate (detect_missed: down a final, then up again, without an arrival)
counts as a go-around too. Each new go-around is appended
to the optional log as one tab-separated line (UTC time, callsign, runway,
hex). Each new movement (arrival or departure) can likewise be appended to
the optional movements log, the long-term record of how many aircraft used
which runway (the state keeps only the last 24 hours). With aircraft_db (a
tar1090-db directory) each go-around also gets the registration and type,
looked up once. The movements JSON (next to the summary unless [paths]
movements says otherwise; "" turns it off) lists the last 24 hours of
movements, newest first, for the console's MOVEMENTS window (with the
registration and type when aircraft_db is set): arrivals, departures and
one row per go-around (public_movements). The movements log keeps every
gate pass, a go-around's arrival and climb included.

Every go-around is also kept forever in the history file and published as
the go-arounds JSON for the web view, with the METAR wind at detection time
(and its runway components), what happened next (landed / again / not
landed within OUTCOME_WAIT_S) and a thinned track in runway coordinates
(km along / across the centreline of the go-around's runway, from the
runway's centre). The track keeps growing from trace_full until the entry
is settled, which waits for trace_full to reach the end of the track (readsb
rewrites it only every several minutes). A settled go-around older than 30
days (TRACK_INLINE_S) is published without its track ("track": null and
"track_file"); its track is in <go_arounds base>-tracks-YYYY-MM.json (UTC
month) next to the go-arounds JSON, as {"tracks": {id: track}}, written
only when it changes. The history file always keeps every track.

Altitudes in ADS-B are pressure altitudes (1013.25 hPa datum). With a METAR
file configured, the gates compare them after a QNH correction, so a deep low
does not lift every approach above the gate. Without one (or with a stale
METAR) the raw pressure altitude is used. The gate and candidate altitudes
are heights above the airport elevation.

If the history exists but cannot be read, it is left untouched and neither it
nor the go-arounds JSON is written until someone fixes it; go-arounds of the
last 24 hours stay in the state and reach the history once it is readable
again.

Everything airport-specific comes from the TOML configuration (see
examples/rjff.toml); the configuration path can also be given with
TOGANOMON_CONFIG. An airport listed in airports.json needs only its ICAO
code: the reference point, elevation and runway gates come from there
unless the configuration gives them.

Every movement's track can also be saved for the console's TRACK 3D view
(save_tracks): [tracks] keep_days > 0 appends each arrival and departure,
once trace_full covers its window (for an aircraft no longer received:
trace_full and trace_recent together reach its last position), as one JSON
line to
<tracks>/tracks-YYYY-MM-DD.jsonl (UTC day of the movement; [paths] tracks,
default tracks/ next to the summary, "" turns it off). Points are in the
frame of the runway used, "along" positive in the direction of travel, so
no latitude or longitude is written. The climb of a go-around carries
"ga": {"arr_t"}, the time of its arrival. Day files older than keep_days
are deleted; tracks/days.json lists the days there are, for the console's
day picker ({"keep_days", "days": [oldest, ..., newest]}). With [tracks] coverage = true, update_coverage also sums from
those files where the receiver lost aircraft (tracks/coverage.json).

Daily statistics for the console's STATS page (update_stats):
<stats>/stats-YYYY-MM-DD.json per UTC day ([paths] stats, default stats/
next to tracks/, else next to the summary; "" turns it off): the arrivals and departures in
5-minute bins by runway (MLAT ones apart), the movements by airline (the
first three letters of an airline callsign) in the same bins, the
go-arounds, and for each UTC hour when it was last written (so a page can
tell when a day was complete). Each run
adds the movements and go-arounds that are new since the last one, so a
day file grows through its day and is left alone after it. Day files
older than [stats] keep_days (35; 0 keeps them all) are deleted;
stats/days.json lists the days there are. tools/stats_backfill.py
writes the day files again from the movements log and the go-around
history.

--check-runways measures every configured runway against the traffic in
trace_full_*: the true track and the centreline offset of the passes
through its gate, low and straight. Use it to check a new airports.json
entry or a hand-written [[runway]].
"""
import argparse
import glob
import gzip
import hashlib
import io
import importlib.util
import json
import math
import os
import sys
import calendar
import fcntl
import re
import statistics
import tempfile
import time
import tomllib
import zlib

DEFAULT_CONFIG = os.environ.get("TOGANOMON_CONFIG", "/etc/toganomon.toml")
WINDOW_S = 24 * 3600
SEEN_S = 60
# Refuse to count from an aircraft.json that readsb stopped updating.
STALE_S = 120
DEDUP_S = 20 * 60
# A go-around within this long after the previous one of the same airframe
# and callsign is its 2nd (3rd, ...) in the public history.
SAME_AIRFRAME_S = 2 * 3600
# A departure point counts only when the altitude really rises by
# DEP_CONFIRM_FT within DEP_CONFIRM_S after it: in gusts the baro rate of an
# aircraft on final flips above +rate_fpm for single points (JFS91
# 2026-11-20, +320..+832 fpm while descending to land).
DEP_CONFIRM_S = 30
DEP_CONFIRM_FT = 200
# A departure's callsign and category are taken from the first points within
# DEP_IDENT_S after the gate pass, not before it: a departing aircraft is
# often first received in the gate itself, its callsign a few seconds later,
# and one tracked since its arrival may still carry the arriving flight's
# callsign until the new one is broadcast.
DEP_IDENT_S = 60
# a departure this near (s) a missed approach of the same aircraft is its
# climb come into the gate (ga_movement_keys)
MISSED_DEP_S = 60
# No arrival within this after a point on the ground: on the take-off roll
# the baro rate can read a few hundred ft/min down while the aircraft is
# already on the runway in the gate, and the climb after it would then
# look like a go-around (RJBB, 2026-11-16/20, with receivers that hear the
# ground).
GROUND_ARR_S = 120
# A point without a track (an MLAT position has none) gets the bearing from
# the nearest earlier position at least TRACK_FILL_MIN_KM away and at most
# TRACK_FILL_MAX_S back (fill_tracks): RJTT 2026-11-20 JAL692, an E190 seen
# only by MLAT, went around at 675 ft and was never in a gate. (Since 2026-12
# MLAT movements are only listed, never a go-around: [candidates] mlat.)
TRACK_FILL_MIN_KM = 0.3
TRACK_FILL_MAX_S = 60
# Missed approach above the gate (detect_missed): on a final means beyond
# the runway end by MA_THRESHOLD_KM (a take-off is on the runway), having
# come down at least MA_DESCENT_FT in the last MA_DESCENT_S (not a level
# segment of the approach); one per aircraft within MA_MERGE_S (a climb
# that dips once is still one missed approach). A go-around found from the
# movements within GA_WINDOW_S of it is the same one.
MA_THRESHOLD_KM = 0.3
MA_DESCENT_FT = 300
MA_DESCENT_S = 120
MA_MERGE_S = 300
# An aircraft that was a candidate (near and low) stays one this long, so its
# trace_recent is still read after it climbed out of the candidate box: a
# fast departure goes from the runway to above max_alt_ft between two runs.
# trace_recent covers about the last 5 minutes.
CANDIDATE_KEEP_S = 5 * 60
# History: wait this long for the aircraft to land before calling it "not
# landed"; keep the track from TRACK_BEFORE_S before the approach to
# TRACK_AFTER_S after landing (or TRACK_MAX_AFTER_S after the go-around),
# one point per TRACK_STEP_S.
OUTCOME_WAIT_S = 60 * 60
TRACK_BEFORE_S = 5 * 60
TRACK_AFTER_S = 60
TRACK_MAX_AFTER_S = 30 * 60
TRACK_STEP_S = 10
# readsb rewrites trace_full only every few minutes (often more than 10 min
# apart). A go-around is settled (its trace no longer re-read, its outcome no
# longer re-judged) SETTLE_S after the end of its track once trace_full
# reaches that end, or SETTLE_MAX_S after it if trace_full never does (the
# aircraft was lost before landing).
SETTLE_S = 10 * 60
SETTLE_MAX_S = 60 * 60
# Runways in use (summary "runways"): the runway ends with a movement in the
# last RUNWAYS_RECENT_S, arrivals and departures apart, busiest first. An end
# with fewer than RUNWAYS_MIN_SHARE of the busiest end's movements of the
# same kind is left out: a stray pass (KJFK: low flights along the shore
# across the 13R approach, 1 or 2 in half an hour next to 15 or more on 04)
# or the last one before a runway change. RJTT lands on 22 and 23 and takes
# off from 16L and 16R at once (2 of 13 arrivals on 23 still count). Of the
# two ends of one runway only the one used last counts for a kind (after a
# change of direction, not "16/34"); arrivals on one end and departures from
# the other stay.
RUNWAYS_RECENT_S = 30 * 60
RUNWAYS_MIN_SHARE = 0.15
# Use the current METAR only for a go-around detected this recently.
METAR_FRESH_S = 15 * 60
# QNH correction: pressure altitude + (QNH - 1013.25) * FT_PER_HPA ~ altitude
# above mean sea level. 27 ft/hPa is the usual near-sea-level figure. Ignore
# a METAR older than QNH_MAX_AGE_S or a value outside QNH_RANGE_HPA.
STD_HPA = 1013.25
FT_PER_HPA = 27.0
QNH_MAX_AGE_S = 3 * 3600
QNH_RANGE_HPA = (900.0, 1100.0)
HPA_PER_INHG = 33.8639
KM_PER_DEG = 111.2

# Defaults for every configuration key; [[runway]] has no default.
DEFAULTS = {
    "airport": {"icao": None, "arp": None, "elevation_ft": None},
    "gate": {"arr_alt_ft": 1000, "dep_alt_ft": 2000, "track_tol_deg": 20.0, "rate_fpm": 200},
    # missed_approach: also count a missed approach flown above the gate
    # (see detect_missed); ma_* are its limits.
    "go_around": {"window_s": 600, "min_gs_kt": 60, "exclude_categories": ["A7"],
                  "missed_approach": True, "ma_max_ft": 2000, "ma_climb_ft": 500,
                  "ma_within_s": 240, "ma_final_km": 15.0},
    # max_alt_ft well above the departure gate: a departure first heard in
    # the climb can be some 3000 ft higher at the next run.
    # mlat: list movements seen by MLAT (readsb type "mlat"), marked "mlat".
    # They are never counted in the summary's arrivals / departures and never
    # make a go-around: MLAT positions are coarse, late and can jump at low
    # height. false leaves MLAT out altogether.
    "candidates": {"radius_km": 15.0, "max_alt_ft": 6000, "mlat": True},
    # keep_days: days of saved movement tracks (save_tracks); 0 saves none.
    # coverage: also sum where the receiver loses aircraft (update_coverage).
    # Off by default: the picture shows where the receiver is.
    "tracks": {"keep_days": 7, "coverage": False},
    # keep_days: days of daily statistics (update_stats) kept; 0 keeps them all.
    "stats": {"keep_days": 35},
    # shadow: also decide each final by how it ends (finals.py) and log the
    # decided episodes to finals-shadow.jsonl next to the state; nothing
    # else changes. window_s: the recent trace recomputed every run;
    # look_s: how long a final lost low waits for a climb before it is a
    # landing (finals.LOOK_S).
    # glide_drift: learn each runway end's glide angle from the long finals
    # that landed (finals.drift_angles, kept in glide-drift.json next to the
    # state); glide_deg: angles set by hand, runway end -> degrees, which win.
    "finals": {"shadow": False, "window_s": 1800, "look_s": 180, "glide_drift": True, "glide_deg": {}},
    # ignore: callsign beginnings that are usual here though not an
    # airline's ICAO callsign (three letters, then the number): "JL" leaves
    # out JL3550 and every JL followed by a digit (catch.json, update_catch).
    # chime: the reasons a newly caught aircraft chimes for in the console
    # (written to catch.json; the screen lists every reason).
    "catch": {"ignore": [], "chime": ["MIL"]},
    # flight_links: buttons on an open go-around (go-arounds.json "links"):
    # {label, url}, the url with {flight} {hex} {reg} {date} filled in.
    "web": {"flight_links": [{"label": "FLIGHTAWARE ↗",
                              "url": "https://www.flightaware.com/live/flight/{flight}"}]},
    "paths": {
        "aircraft": "/run/readsb/aircraft.json",
        "traces": "/run/readsb/traces",
        "state": "/var/lib/toganomon/state.json",
        "history": "/var/lib/toganomon/go_arounds.json",
        "summary": "/var/www/html/toganomon/summary.json",
        "go_arounds": "/var/www/html/toganomon/go-arounds.json",
        "metar": None,
        "log": None,
        "movements_log": None,
        "movements": None,          # default: movements.json next to the summary
        "aircraft_db": None,
        "airports": None,
        "tracks": None,             # default: tracks/ next to the summary
        "stats": None,              # default: stats/ next to tracks/ (else next to the summary)
        "catch": None,              # default: catch.json next to the summary
    },
}
RUNWAY_DEFAULTS = {"gate_along_km": 6.0, "gate_cross_km": 1.0, "length_m": None}
# Where airports.json (airport data by ICAO code) is looked for when
# [paths] airports is not set: next to this script, then the shared copy.
AIRPORTS_SEARCH = [os.path.join(os.path.dirname(os.path.realpath(__file__)), "airports.json"),
                   "/usr/local/share/toganomon/airports.json"]

# Set by configure(); module-level so the detection functions stay simple.
ICAO = None
ARP_LAT = ARP_LON = None
ELEVATION_FT = 0.0
RUNWAYS = []            # [{"ends": (a, b), "true_track", "lat", "lon", "gate_along_km", "gate_cross_km", "length_m"}]
RUNWAY_HDG = {}         # designator -> true track
GATE_ARR_ALT_FT = GATE_DEP_ALT_FT = TRACK_TOL_DEG = RATE_FPM = None
GA_WINDOW_S = GA_MIN_GS_KT = None
MA_ENABLE, MA_MAX_FT, MA_CLIMB_FT, MA_WITHIN_S, MA_FINAL_KM = True, 2000, 500, 240, 15.0
GA_EXCLUDE_CATEGORIES = set()
CANDIDATE_KM = CANDIDATE_ALT_FT = None
MLAT_ON = True
AIRCRAFT_JSON = TRACES_DIR = STATE_PATH = GA_HISTORY = OUT_PATH = GA_OUT = METAR_PATH = GA_LOG = None
MOVES_LOG = AIRCRAFT_DB = None
TRACKS_DIR, TRACKS_KEEP_DAYS = None, 0
STATS_DIR, STATS_KEEP_DAYS = None, 35
COVERAGE_ON = False
FINALS_SHADOW, FINALS_WINDOW_S, FINALS_LOOK_S = False, 1800, 180
FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG = True, {}
FINALS_DRIFT_FILE = "glide-drift.json"
FINALS_JSON_FILE = "finals.json"
# how near and low an aircraft is kept for the shadow episodes (a final
# begins MA_FINAL_KM before the threshold, up to some 3500 ft)
FINALS_KM_PAST_FINAL = 5.0
FINALS_SHADOW_FILE = "finals-shadow.jsonl"
CATCH_IGNORE, CATCH_PATH, CATCH_CHIME = [], None, ["MIL"]
FLIGHT_LINKS = DEFAULTS["web"]["flight_links"]


class ConfigError(ValueError):
    pass


def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{what} must be a number")
    return float(v)


def load_airports(path=None):
    """airports.json -> {ICAO: entry}. path None: the first of AIRPORTS_SEARCH
    that exists, or {} when there is none. Raises ConfigError on a file that
    is there but unreadable, or on an explicit path that is missing."""
    paths = [path] if path else [p for p in AIRPORTS_SEARCH if os.path.exists(p)][:1]
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            airports = doc["airports"]
            if not isinstance(airports, dict):
                raise ValueError("airports is not an object")
            return airports
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise ConfigError(f"airports file {p}: {e}") from e
    return {}


def _runway(r, i, arp):
    unknown = set(r) - {"ends", "true_track", "center"} - set(RUNWAY_DEFAULTS)
    if unknown:
        raise ConfigError(f"unknown key(s) in [[runway]] #{i + 1}: {', '.join(sorted(unknown))}")
    ends = r.get("ends")
    if not (isinstance(ends, list) and len(ends) == 2 and all(isinstance(e, str) and e for e in ends)):
        raise ConfigError(f'[[runway]] #{i + 1}: ends = ["16", "34"] is required')
    center = r.get("center", arp)
    if not isinstance(center, list) or len(center) != 2:
        raise ConfigError(f"[[runway]] #{i + 1}: center = [lat, lon]")
    rw = dict(RUNWAY_DEFAULTS)
    rw.update({k: v for k, v in r.items() if k in RUNWAY_DEFAULTS})
    return {
        "ends": tuple(ends), "true_track": _num(r.get("true_track"), "true_track") % 360.0,
        "lat": _num(center[0], "center lat"), "lon": _num(center[1], "center lon"),
        "gate_along_km": _num(rw["gate_along_km"], "gate_along_km"),
        "gate_cross_km": _num(rw["gate_cross_km"], "gate_cross_km"),
        "length_m": None if rw["length_m"] is None else _num(rw["length_m"], "length_m"),
    }


LINK_FIELDS = ("flight", "hex", "reg", "date")
LINK_MAX = 10


def _flight_links(links):
    """[web] flight_links checked: a list of {label, url} (at most LINK_MAX),
    url http(s) with only {flight} {hex} {reg} {date} in braces."""
    if not isinstance(links, list) or len(links) > LINK_MAX:
        raise ConfigError(f"[web] flight_links must be a list of at most {LINK_MAX} {{label, url}} tables")
    out = []
    for i, x in enumerate(links):
        if not isinstance(x, dict) or set(x) != {"label", "url"} \
                or not all(isinstance(x[k], str) and x[k] for k in ("label", "url")):
            raise ConfigError(f"[web] flight_links #{i + 1}: give label and url (text), nothing else")
        if len(x["label"]) > 40 or not re.match(r"https?://[^\s]+$", x["url"]):
            raise ConfigError(f"[web] flight_links #{i + 1}: label up to 40 characters, url http(s)://...")
        bad = set(re.findall(r"\{([^}]*)\}", x["url"])) - set(LINK_FIELDS)
        if bad:
            raise ConfigError(f"[web] flight_links #{i + 1}: unknown {{{', '.join(sorted(bad))}}} "
                              f"(use {', '.join('{' + f + '}' for f in LINK_FIELDS)})")
        out.append({"label": x["label"], "url": x["url"]})
    return out


CATCH_IGNORE_MAX = 100
CATCH_IGNORE_RE = re.compile(r"^[A-Z0-9]{1,8}$")


def _catch_chime(items):
    """[catch] chime: reasons in CATCH_REASONS (upper-cased); [] = none."""
    if not isinstance(items, list):
        raise ConfigError(f"[catch] chime must be a list of reasons: {', '.join(CATCH_REASONS)}")
    out = []
    for i, x in enumerate(items):
        v = x.strip().upper() if isinstance(x, str) else None
        if v not in CATCH_REASONS:
            raise ConfigError(f"[catch] chime #{i + 1}: one of {', '.join(CATCH_REASONS)}")
        if v not in out:
            out.append(v)
    return out


def _catch_ignore(items):
    """[catch] ignore: callsign beginnings (letters and digits, upper-cased)."""
    if not isinstance(items, list) or len(items) > CATCH_IGNORE_MAX:
        raise ConfigError(f"[catch] ignore must be a list of at most {CATCH_IGNORE_MAX} callsign beginnings")
    out = []
    for i, x in enumerate(items):
        v = x.strip().upper() if isinstance(x, str) else None
        if not v or not CATCH_IGNORE_RE.match(v):
            raise ConfigError(f'[catch] ignore #{i + 1}: give the beginning of a callsign, 1-8 letters or digits ("JL")')
        if v not in out:
            out.append(v)
    return out


def parse_config(doc, airports=None):
    """TOML document (dict) -> complete configuration; raises ConfigError.

    What [airport] and [[runway]] leave out (arp, elevation_ft, the runways)
    comes from the airport's entry in airports.json: a dict {ICAO: entry},
    or None to load it from [paths] airports / AIRPORTS_SEARCH when needed.
    """
    cfg = {k: dict(v) for k, v in DEFAULTS.items()}
    for section, values in doc.items():
        if section == "runway":
            continue
        if section not in DEFAULTS or not isinstance(values, dict):
            raise ConfigError(f"unknown section [{section}]")
        unknown = set(values) - set(DEFAULTS[section])
        if unknown:
            raise ConfigError(f"unknown key(s) in [{section}]: {', '.join(sorted(unknown))}")
        cfg[section].update(values)
    a = cfg["airport"]
    if not isinstance(a["icao"], str) or not a["icao"]:
        raise ConfigError("[airport] icao is required")
    if not isinstance(cfg["candidates"]["mlat"], bool):
        raise ConfigError("[candidates] mlat must be true or false")
    kd = cfg["tracks"]["keep_days"]
    if not isinstance(kd, int) or isinstance(kd, bool) or not 0 <= kd <= 3660:
        raise ConfigError("[tracks] keep_days must be a whole number of days (0 = save no tracks)")
    if not isinstance(cfg["tracks"]["coverage"], bool):
        raise ConfigError("[tracks] coverage must be true or false")
    if not isinstance(cfg["finals"]["shadow"], bool):
        raise ConfigError("[finals] shadow must be true or false")
    w = cfg["finals"]["window_s"]
    if not isinstance(w, int) or isinstance(w, bool) or not 900 <= w <= 7200:
        raise ConfigError("[finals] window_s must be a whole number of seconds, 900 to 7200")
    if not isinstance(cfg["finals"]["glide_drift"], bool):
        raise ConfigError("[finals] glide_drift must be true or false")
    gd = cfg["finals"]["glide_deg"]
    if not isinstance(gd, dict) or not all(
            isinstance(k, str) and k and isinstance(v, (int, float)) and not isinstance(v, bool) and 2.0 <= v <= 6.0
            for k, v in gd.items()):
        raise ConfigError('[finals] glide_deg: runway end = degrees (2.0 to 6.0), e.g. { "16R" = 3.45 }')
    cfg["finals"]["glide_deg"] = {k: float(v) for k, v in gd.items()}
    ls = cfg["finals"]["look_s"]
    if not isinstance(ls, int) or isinstance(ls, bool) or not 60 <= ls <= 900:
        raise ConfigError("[finals] look_s must be a whole number of seconds, 60 to 900")
    kd = cfg["stats"]["keep_days"]
    if not isinstance(kd, int) or isinstance(kd, bool) or not 0 <= kd <= 36600:
        raise ConfigError("[stats] keep_days must be a whole number of days (0 = keep them all)")
    cfg["web"]["flight_links"] = _flight_links(cfg["web"]["flight_links"])
    cfg["catch"]["ignore"] = _catch_ignore(cfg["catch"]["ignore"])
    cfg["catch"]["chime"] = _catch_chime(cfg["catch"]["chime"])
    runways = doc.get("runway")
    if runways is not None and (not isinstance(runways, list) or not runways):
        raise ConfigError("[[runway]]: give at least one, or none to use airports.json")
    entry = None
    if a["arp"] is None or runways is None or a["elevation_ft"] is None:
        if airports is None:
            try:
                airports = load_airports(cfg["paths"]["airports"])
            except ConfigError:
                if a["arp"] is None or runways is None:
                    raise
                airports = {}        # only the elevation was wanted; 0 then
        entry = airports.get(a["icao"])
        if entry is not None and not isinstance(entry, dict):
            raise ConfigError(f"airports.json: {a['icao']} is not an object")
        if entry is None and (a["arp"] is None or runways is None):
            raise ConfigError(f"{a['icao']} is not in airports.json: give [airport] arp and [[runway]]")
    if a["arp"] is None:
        a["arp"] = entry.get("arp")
    if not isinstance(a["arp"], list) or len(a["arp"]) != 2:
        raise ConfigError("[airport] arp = [lat, lon] is required")
    a["arp"] = [_num(a["arp"][0], "arp lat"), _num(a["arp"][1], "arp lon")]
    if a["elevation_ft"] is None:
        a["elevation_ft"] = entry.get("elevation_ft", 0) if entry else 0
    a["elevation_ft"] = _num(a["elevation_ft"], "elevation_ft")
    if runways is None:
        runways = entry.get("runways")
        if not isinstance(runways, list) or not runways:
            raise ConfigError(f"airports.json: {a['icao']} has no runways")
        # "members" (the runways of a group) is only for people reading the file.
        runways = [{k: v for k, v in r.items() if k != "members"} if isinstance(r, dict) else r for r in runways]
    cfg["runways"] = []
    seen = set()
    for i, r in enumerate(runways):
        if not isinstance(r, dict):
            raise ConfigError(f"[[runway]] #{i + 1} is not a table")
        rw = _runway(r, i, a["arp"])
        if seen & set(rw["ends"]):
            raise ConfigError(f"[[runway]] #{i + 1}: designator used twice")
        seen |= set(rw["ends"])
        cfg["runways"].append(rw)
    p = cfg["paths"]
    if p["movements"] is None:
        # next to the summary unless set; "" turns it off
        p["movements"] = os.path.join(os.path.dirname(p["summary"]), "movements.json")
    elif p["movements"] == "":
        p["movements"] = None
    if p["tracks"] is None:
        p["tracks"] = os.path.join(os.path.dirname(p["summary"]), "tracks")
    elif p["tracks"] == "":
        p["tracks"] = None
    if p["stats"] is None:
        # beside the saved tracks, which are kept on disk (a Pi has the summary in RAM)
        p["stats"] = os.path.join(os.path.dirname(p["tracks"] or p["summary"]), "stats")
    elif p["stats"] == "":
        p["stats"] = None
    if p["catch"] is None:
        p["catch"] = os.path.join(os.path.dirname(p["summary"]), "catch.json")
    elif p["catch"] == "":
        p["catch"] = None
    return cfg


def load_config(path):
    try:
        with open(path, "rb") as f:
            return parse_config(tomllib.load(f))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e


def configure(cfg):
    """Install a parsed configuration as the module settings."""
    global ICAO, ARP_LAT, ARP_LON, ELEVATION_FT, RUNWAYS, RUNWAY_HDG, GATE_ARR_ALT_FT, GATE_DEP_ALT_FT, TRACK_TOL_DEG
    global RATE_FPM, GA_WINDOW_S, GA_MIN_GS_KT, GA_EXCLUDE_CATEGORIES, CANDIDATE_KM, CANDIDATE_ALT_FT
    global MA_ENABLE, MA_MAX_FT, MA_CLIMB_FT, MA_WITHIN_S, MA_FINAL_KM
    global AIRCRAFT_JSON, TRACES_DIR, STATE_PATH, GA_HISTORY, OUT_PATH, GA_OUT, METAR_PATH, GA_LOG
    global MOVES_LOG, MOVES_OUT, AIRCRAFT_DB, MLAT_ON, TRACKS_DIR, TRACKS_KEEP_DAYS, COVERAGE_ON, FLIGHT_LINKS
    global STATS_DIR, STATS_KEEP_DAYS, CATCH_IGNORE, CATCH_PATH, CATCH_CHIME
    global FINALS_SHADOW, FINALS_WINDOW_S, FINALS_LOOK_S, FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG
    ICAO = cfg["airport"]["icao"]
    ARP_LAT, ARP_LON = cfg["airport"]["arp"]
    ELEVATION_FT = cfg["airport"]["elevation_ft"]
    RUNWAYS = cfg["runways"]
    RUNWAY_HDG = {}
    for rw in RUNWAYS:
        RUNWAY_HDG[rw["ends"][0]] = rw["true_track"]
        RUNWAY_HDG[rw["ends"][1]] = (rw["true_track"] + 180.0) % 360.0
    g, ga, c, p = cfg["gate"], cfg["go_around"], cfg["candidates"], cfg["paths"]
    GATE_ARR_ALT_FT, GATE_DEP_ALT_FT = g["arr_alt_ft"], g["dep_alt_ft"]
    TRACK_TOL_DEG, RATE_FPM = g["track_tol_deg"], g["rate_fpm"]
    GA_WINDOW_S, GA_MIN_GS_KT = ga["window_s"], ga["min_gs_kt"]
    GA_EXCLUDE_CATEGORIES = set(ga["exclude_categories"])
    MA_ENABLE, MA_MAX_FT, MA_CLIMB_FT = bool(ga["missed_approach"]), ga["ma_max_ft"], ga["ma_climb_ft"]
    MA_WITHIN_S, MA_FINAL_KM = ga["ma_within_s"], ga["ma_final_km"]
    CANDIDATE_KM, CANDIDATE_ALT_FT = c["radius_km"], c["max_alt_ft"]
    MLAT_ON = bool(c.get("mlat", True))
    AIRCRAFT_JSON, TRACES_DIR, STATE_PATH = p["aircraft"], p["traces"], p["state"]
    GA_HISTORY, OUT_PATH, GA_OUT = p["history"], p["summary"], p["go_arounds"]
    METAR_PATH, GA_LOG, MOVES_LOG = p["metar"], p["log"], p["movements_log"]
    AIRCRAFT_DB, MOVES_OUT = p["aircraft_db"], p["movements"]
    TRACKS_DIR, TRACKS_KEEP_DAYS = p["tracks"], cfg["tracks"]["keep_days"]
    COVERAGE_ON = cfg["tracks"]["coverage"]
    STATS_DIR, STATS_KEEP_DAYS = p["stats"], cfg["stats"]["keep_days"]
    FLIGHT_LINKS = cfg["web"]["flight_links"]
    CATCH_IGNORE, CATCH_PATH = cfg["catch"]["ignore"], p["catch"]
    CATCH_CHIME = cfg["catch"]["chime"]
    FINALS_SHADOW, FINALS_WINDOW_S = cfg["finals"]["shadow"], cfg["finals"]["window_s"]
    FINALS_LOOK_S = cfg["finals"]["look_s"]
    FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG = cfg["finals"]["glide_drift"], dict(cfg["finals"]["glide_deg"])


def write_atomic(path, text, mode=0o644):
    # Temp file in the same dir + rename, so readers never see a partial file.
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def lock_run(state_path):
    """An exclusive lock on state_path + ".lock", so a run started by cron
    while the last one is still going (the first run rebuilds 24 hours) does
    not race it for the state. The open file, or None if another run holds
    it; the lock goes with the process."""
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    f = open(os.open(state_path + ".lock", os.O_RDWR | os.O_CREAT, 0o600), "r+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f


def _read_state(path):
    """The state in path, or None if it is missing or cannot be used."""
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict) and isinstance(state.get("aircraft"), dict) \
                and isinstance(state.get("started"), (int, float)):
            if not isinstance(state.get("movements", []), list):
                del state["movements"]      # rebuilt from the traces on this run
            if not isinstance(state.get("go_arounds", []), list):
                del state["go_arounds"]
            return state
    except (OSError, ValueError):
        pass
    return None


def load_state(path, now, found=None):
    """The state in path, else in the copy save_state kept (path + ".1"),
    else a new one (the last 24 hours are then rebuilt from the traces).
    found, a dict, gets "path": the file it came from, or None."""
    for p in (path, path + ".1"):
        state = _read_state(p)
        if state is not None:
            if p != path:
                print(f"[{time.strftime('%Y-%m-%d %X')}] cannot use {path}; read {p}", file=sys.stderr)
            break
    else:
        p, state = None, {"started": now, "aircraft": {}}
    if found is not None:
        found["path"] = p
    return state


def save_state(path, state, keep):
    """Write the state; with keep (the state was read from path itself), the
    file it replaces stays as path + ".1", for load_state when path cannot
    be used. A state read from the copy or rebuilt never replaces it."""
    if keep and os.path.exists(path):
        os.replace(path, path + ".1")
    write_atomic(path, json.dumps(state, separators=(",", ":")), 0o600)


def update(state, snapshot):
    """Merge one aircraft.json snapshot into state and prune old entries.

    state["aircraft"] maps hex -> {"t": last heard, "p": last position or None}.
    """
    now = snapshot["now"]
    ac = state["aircraft"]
    for a in snapshot.get("aircraft", []):
        hx = a.get("hex")
        seen = a.get("seen")
        if not isinstance(hx, str) or not isinstance(seen, (int, float)) or seen > SEEN_S:
            continue
        entry = ac.setdefault(hx, {"t": 0, "p": None})
        entry["t"] = max(entry["t"], now - seen)
        seen_pos = a.get("seen_pos")
        if "lat" in a and isinstance(seen_pos, (int, float)) and seen_pos <= SEEN_S:
            entry["p"] = max(entry["p"] or 0, now - seen_pos)
    cutoff = now - WINDOW_S
    for hx in [h for h, e in ac.items() if e["t"] < cutoff]:
        del ac[hx]
    return state


_UNKNOWN_RWY = set()     # designators already warned about (once per run)


def runway_of(designator):
    """The configured runway with this designator at either end; the first
    one for None, and also (with a warning on stderr) for a designator no
    runway has, e.g. a movement recorded before the runways were changed."""
    rw = next((rw for rw in RUNWAYS if designator in rw["ends"]), None)
    if rw:
        return rw
    if designator is not None and designator not in _UNKNOWN_RWY:
        _UNKNOWN_RWY.add(designator)
        print(f"[{time.strftime('%Y-%m-%d %X')}] runway {designator} is not configured; "
              f"using {'/'.join(RUNWAYS[0]['ends'])}", file=sys.stderr)
    return RUNWAYS[0]


def runway_frame(lat, lon, rw=None):
    """(along, cross) in km from the runway's centre (default: the first
    runway); along is positive towards the first end's true track."""
    rw = rw or RUNWAYS[0]
    x = (lon - rw["lon"]) * KM_PER_DEG * math.cos(math.radians(rw["lat"]))
    y = (lat - rw["lat"]) * KM_PER_DEG
    ux, uy = math.sin(math.radians(rw["true_track"])), math.cos(math.radians(rw["true_track"]))
    return x * ux + y * uy, x * uy - y * ux


def arp_distance_km(lat, lon):
    x = (lon - ARP_LON) * KM_PER_DEG * math.cos(math.radians(ARP_LAT))
    y = (lat - ARP_LAT) * KM_PER_DEG
    return math.hypot(x, y)


def _angdiff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def is_mlat(p):
    """A readsb trace point whose position came from MLAT (its type, p[9])."""
    return isinstance(p, list) and len(p) > 9 and p[9] == "mlat"


def move_src(m):
    """A recorded movement's position source: "adsb" or "mlat" (older ones: "adsb")."""
    return m[8] if len(m) > 8 and m[8] == "mlat" else "adsb"


def fill_tracks(trace):
    """trace (readsb trace points) with a track on the points that have none
    (p[5] None, as MLAT positions): the bearing from the nearest earlier
    position TRACK_FILL_MIN_KM or more away within TRACK_FILL_MAX_S. Such a
    point is copied; the others are returned as they are."""
    num = (int, float)
    out, recent = [], []        # recent: [(t, lat, lon)] of the last TRACK_FILL_MAX_S
    for p in trace or []:
        ok = (isinstance(p, list) and len(p) > 5
              and all(isinstance(v, num) and not isinstance(v, bool) for v in p[:3]))
        if not ok:
            out.append(p)
            continue
        t, lat, lon = p[0], p[1], p[2]
        recent = [r for r in recent if 0 <= t - r[0] <= TRACK_FILL_MAX_S]
        if p[5] is None:
            for _, lat0, lon0 in reversed(recent):
                x = (lon - lon0) * KM_PER_DEG * math.cos(math.radians(lat))
                y = (lat - lat0) * KM_PER_DEG
                if math.hypot(x, y) >= TRACK_FILL_MIN_KM:
                    p = list(p)
                    p[5] = round(math.degrees(math.atan2(x, y)) % 360.0, 1)
                    break
        recent.append((t, lat, lon))
        out.append(p)
    return out


def classify_point(p, alt_offset=0.0):
    """Trace point -> ("arr" | "dep", runway designator) inside a gate, else None.

    readsb trace point: [dt, lat, lon, alt, gs, track, flags, baro_rate,
    details, type, alt_geom, geom_rate, ...]; alt is "ground" or feet
    (pressure altitude). alt_offset (ft) is added before the gate check.
    """
    if len(p) < 8:
        return None
    lat, lon, alt, track, rate = p[1], p[2], p[3], p[5], p[7]
    # No baro rate (some transponders send only the geometric one): the
    # geometric rate stands in. The gate only needs the sign and a clear
    # RATE_FPM, which both rates give on a final or a climb-out.
    if rate is None and len(p) > 11:
        rate = p[11]
    num = (int, float)
    if not all(isinstance(v, num) and not isinstance(v, bool) for v in (lat, lon, alt, track, rate)):
        return None
    alt += alt_offset
    if alt > max(GATE_ARR_ALT_FT, GATE_DEP_ALT_FT):
        return None
    for rw in RUNWAYS:
        along, cross = runway_frame(lat, lon, rw)
        if abs(along) > rw["gate_along_km"] or abs(cross) > rw["gate_cross_km"]:
            continue
        if _angdiff(track, rw["true_track"]) <= TRACK_TOL_DEG:
            rwy = rw["ends"][0]
        elif _angdiff(track, rw["true_track"] + 180.0) <= TRACK_TOL_DEG:
            rwy = rw["ends"][1]
        else:
            continue
        if rate <= -RATE_FPM and alt <= GATE_ARR_ALT_FT:
            return "arr", rwy
        if rate >= RATE_FPM and alt <= GATE_DEP_ALT_FT:
            return "dep", rwy
    return None


OTHER = {"arr": "dep", "dep": "arr"}


def _flight(p):
    d = p[8] if len(p) > 8 else None
    f = d.get("flight") if isinstance(d, dict) else None
    return (f.strip() or None) if isinstance(f, str) else None


def _category(p):
    d = p[8] if len(p) > 8 else None
    c = d.get("category") if isinstance(d, dict) else None
    return c if isinstance(c, str) and c else None


def _gs(p):
    v = p[4] if len(p) > 4 else None
    return round(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _climb_confirmed(pts, i):
    """True when a point within DEP_CONFIRM_S after pts[i] is at least
    DEP_CONFIRM_FT above it (both pressure altitudes, so no QNH needed)."""
    alt0 = pts[i][3]
    for p in pts[i + 1:]:
        if p[0] - pts[i][0] > DEP_CONFIRM_S:
            break
        alt = p[3] if len(p) > 3 else None
        if isinstance(alt, (int, float)) and not isinstance(alt, bool) and alt - alt0 >= DEP_CONFIRM_FT:
            return True
    return False


def detect_movements(doc, alt_offset=0.0, now=None):
    """readsb trace document -> [(time, kind, runway, callsign, ground speed kt,
    emitter category, landed, source)]; callsign, speed and category may be
    None; source is "mlat" when the point in the gate was an MLAT position,
    else "adsb" (MLAT points are left out when MLAT_ON is false).
    landed (departures only, else False): the aircraft was on the ground
    slower than GA_MIN_GS_KT since its last arrival, so the departure is a
    new flight, not a go-around (KJFK 2026-11-15: a helicopter that sent
    category A1 landed and lifted off 8 minutes later). A touch-and-go
    stays faster on the runway.

    One event per pass: the same kind again within DEDUP_S is the same pass,
    unless the other kind came in between. With now (the per-minute run), a
    departure whose callsign has not been broadcast since the pass is held
    back until DEP_IDENT_S after it: a steep climb confirms it in seconds,
    before the new callsign, and a recorded movement is not rewritten.
    """
    t0 = doc.get("timestamp")
    out, last, flight, cat = [], {}, None, None
    if not isinstance(t0, (int, float)):
        return out
    pts = [p for p in fill_tracks(doc.get("trace"))
           if isinstance(p, list) and p and isinstance(p[0], (int, float))
           and not (not MLAT_ON and is_mlat(p))]
    last_ground = None
    landed = False
    for i, p in enumerate(pts):
        flight = _flight(p) or flight
        cat = _category(p) or cat
        if len(p) > 3 and p[3] == "ground":
            last_ground = t0 + p[0]
            gs = _gs(p)
            landed = landed or (gs is not None and gs < GA_MIN_GS_KT)
        hit = classify_point(p, alt_offset)
        if not hit:
            continue
        if hit[0] == "dep" and not _climb_confirmed(pts, i):
            continue
        t = t0 + p[0]
        if hit[0] == "arr" and last_ground is not None and t - last_ground <= GROUND_ARR_S:
            continue
        if t - last.get(hit[0], -1e18) < DEDUP_S:
            continue
        ident_flight, ident_cat = flight, cat
        if hit[0] == "dep":
            ident_flight, ident_cat, fresh = _ident_after(pts, i, flight, cat)
            if not fresh and now is not None and now - t < DEP_IDENT_S:
                continue
        last[hit[0]] = t
        last.pop(OTHER[hit[0]], None)
        out.append((t, hit[0], hit[1], ident_flight, _gs(p), ident_cat, hit[0] == "dep" and landed,
                    "mlat" if is_mlat(p) else "adsb"))
        if hit[0] == "arr":
            landed = False
    return out


def _finals(p, aligned=True):
    """[(runway designator, km before the runway's centre)] of the finals the
    point is on: beyond the runway end, inside the gate's width, and (aligned)
    flying towards the runway within TRACK_TOL_DEG. aligned=False leaves the
    track out: the approach side of each runway end."""
    out = []
    for rw in RUNWAYS:
        along, cross = runway_frame(p[1], p[2], rw)
        if abs(cross) > rw["gate_cross_km"]:
            continue
        end_km = (rw["length_m"] or 3000) / 2000.0 + MA_THRESHOLD_KM
        for rwy, hdg, before in ((rw["ends"][0], rw["true_track"], -along),
                                 (rw["ends"][1], rw["true_track"] + 180.0, along)):
            if end_km <= before <= MA_FINAL_KM and (not aligned or _angdiff(p[5], hdg) <= TRACK_TOL_DEG):
                out.append((rwy, before))
    return out


def detect_missed(doc, alt_offset=0.0):
    """readsb trace document -> missed approaches flown above the gate:
    [(time of the climb, runway, callsign, ground speed kt at the lowest
    point, emitter category, {"low_t", "low_ft" (above the airport), "km"
    (before the runway's centre)})].

    Coming down a final (MA_DESCENT_FT within MA_DESCENT_S) to MA_MAX_FT
    or lower, then MA_CLIMB_FT above the lowest point within MA_WITHIN_S
    without touching the ground. An approach given up before the gate
    (RJFF 2026-11-24 AAR132, its second approach: lowest about 1050 ft,
    7.5 km out) makes no arrival, so detect_movements cannot see it; a
    go-around inside the gate usually shows here too and find_go_arounds
    keeps one of the two. alt_offset as for detect_movements (so the
    heights are above the airport).

    The lowest point may be off the runway track (inside the final's width,
    beyond the runway end); the climb from such a point must then be along
    the same final (RJFF 2026-12-26 JAL323: onto the 34 final outside the
    gate, down to about 700 ft still 20-27 deg off the track, up once aligned).
    """
    t0 = doc.get("timestamp")
    out, flight, cat = [], None, None
    if not MA_ENABLE or not isinstance(t0, (int, float)):
        return out
    low = None          # [t, ft, runway, km, gs] of the lowest point so far
    recent = []         # [(t, ft)] of the last MA_DESCENT_S
    prev = None
    for p in fill_tracks(doc.get("trace")):
        if not (isinstance(p, list) and p and isinstance(p[0], (int, float))):
            continue
        if is_mlat(p):
            continue        # a go-around only from ADS-B
        flight = _flight(p) or flight
        cat = _category(p) or cat
        t = t0 + p[0]
        if len(p) > 3 and p[3] == "ground":
            low, recent, prev = None, [], None
            continue
        num = (int, float)
        if len(p) < 6 or not all(isinstance(v, num) and not isinstance(v, bool) for v in (p[1], p[2], p[3], p[4], p[5])):
            continue
        ft = p[3] + alt_offset
        recent = [r for r in recent if t - r[0] <= MA_DESCENT_S] + [(t, ft)]
        if low is not None and t - low[0] > MA_WITHIN_S:
            low = None
        low_ok = ft <= MA_MAX_FT and p[4] >= GA_MIN_GS_KT
        on = _finals(p) if low_ok else []
        side = on or (_finals(p, aligned=False) if low_ok else [])
        descending = prev is not None and prev >= ft
        if side and descending and (low is not None or max(r[1] for r in recent) >= ft + MA_DESCENT_FT) \
                and (low is None or ft <= low[1]):
            low = [t, ft, side[0][0], side[0][1], p[4], bool(on)]
        elif low is not None and ft >= low[1] + MA_CLIMB_FT \
                and (low[5] or any(r == low[2] for r, _ in _finals(p))):
            if not out or t - out[-1][0] > MA_MERGE_S:
                out.append((t, low[2], flight, round(low[4]), cat,
                            {"low_t": low[0], "low_ft": round(low[1]), "km": round(low[3], 1)}))
            low = None
        prev = ft
    return out


def record_missed(state, hx, events, now):
    """Add one aircraft's missed approaches to state["missed"] ([time, runway,
    hex, callsign, ground speed, category, info]), one per MA_MERGE_S, and
    prune it to WINDOW_S."""
    missed = state.get("missed")
    if not isinstance(missed, list):
        missed = state["missed"] = []
    for t, rwy, flight, gs, cat, info in events:
        if t < now - WINDOW_S or any(m[2] == hx and abs(m[0] - t) <= MA_MERGE_S for m in missed):
            continue
        missed.append([t, rwy, hx, flight, gs, cat, info])
    missed[:] = sorted((m for m in missed if m[0] >= now - WINDOW_S), key=lambda m: m[0])
    return state


def _ident_after(pts, i, flight, cat):
    """Callsign and category for a departure at pts[i]: the first ones
    broadcast within DEP_IDENT_S from the pass, else what was known before;
    and whether a callsign was broadcast since the pass."""
    new_flight = new_cat = None
    for p in pts[i:]:
        if p[0] - pts[i][0] > DEP_IDENT_S:
            break
        new_flight = new_flight or _flight(p)
        new_cat = new_cat or _category(p)
        if new_flight and new_cat:
            break
    return new_flight or flight, new_cat or cat, new_flight is not None


def _same_pass(moves, hx, kind, t):
    """True if an event of this aircraft and kind within DEDUP_S of t is already
    recorded with no event of the other kind in between."""
    mine = [m for m in moves if m[3] == hx]
    for m in mine:
        if m[1] != kind or abs(m[0] - t) >= DEDUP_S:
            continue
        lo, hi = min(m[0], t), max(m[0], t)
        if not any(o[1] == OTHER[kind] and lo < o[0] < hi for o in mine):
            return True
    return False


def record_movements(state, hx, events, now):
    """Add one aircraft's events, skipping ones already recorded, and prune.

    A movement is [time, kind, runway, hex, callsign, ground speed, category,
    landed, source] (callsign, speed and category may be None; source "adsb"
    or "mlat"; older states have only the first five, seven or eight).
    """
    moves = state.setdefault("movements", [])
    for e in events:
        t, kind, rwy = e[:3]
        flight, gs, cat, landed, src = (list(e[3:8]) + [None] * 5)[:5]
        if t < now - WINDOW_S or _same_pass(moves, hx, kind, t):
            continue
        moves.append([t, kind, rwy, hx, flight, gs, cat, bool(landed), "mlat" if src == "mlat" else "adsb"])
    cutoff = now - WINDOW_S
    moves[:] = sorted((m for m in moves if m[0] >= cutoff), key=lambda m: m[0])
    return state


# One trace, read and unpacked, at most (a point every second all day is
# about 17 MB); a larger one is treated as damaged.
TRACE_MAX_BYTES = 32 << 20


def load_trace(path):
    if path is None:
        return None
    try:
        with open(path, "rb") as f:
            raw = f.read(TRACE_MAX_BYTES + 1)
        if raw[:2] == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as g:
                raw = g.read(TRACE_MAX_BYTES + 1)
        if len(raw) > TRACE_MAX_BYTES:
            return None
        return json.loads(raw)
    except (OSError, ValueError, EOFError, zlib.error, RecursionError):   # damaged: as if not there
        return None


# --check-runways: a pass is a run of points without a gap over
# CHECK_GAP_S, inside the gate widened to CHECK_CROSS_KM each side, below
# CHECK_ALT_FT above the airport; it counts when it has CHECK_MIN_POINTS
# points, covers CHECK_MIN_KM and runs within CHECK_TOL_DEG of the runway.
CHECK_GAP_S = 60
CHECK_CROSS_KM = 2.0
CHECK_ALT_FT = 1500
CHECK_MIN_POINTS = 5
CHECK_MIN_KM = 2.0
CHECK_TOL_DEG = 20.0
CHECK_OK_DEG = 1.0
CHECK_OK_KM = 0.2


def runway_passes(doc, rw, max_alt_ft=None, cross_km=None):
    """[(true track folded to the first end, mean cross km)] of doc's passes
    through rw's gate, below max_alt_ft above the airport (default
    CHECK_ALT_FT). A point on the ground at take-off or landing speed counts
    as at the airport's elevation: the roll is the runway itself. cross_km
    (default CHECK_CROSS_KM): how far beside the centreline a pass may be;
    less than half the distance to a parallel runway keeps its traffic out."""
    max_alt_ft = CHECK_ALT_FT if max_alt_ft is None else max_alt_ft
    cross_km = CHECK_CROSS_KM if cross_km is None else cross_km
    base = doc.get("timestamp") if isinstance(doc, dict) else None
    trace = doc.get("trace") if isinstance(doc, dict) else None
    if not isinstance(base, (int, float)) or not isinstance(trace, list):
        return []
    runs, run, last_t = [], [], None
    for p in trace:
        if not (isinstance(p, list) and len(p) > 3):
            continue
        t, lat, lon, alt = p[0], p[1], p[2], p[3]
        if alt == "ground" and len(p) > 4 and isinstance(p[4], (int, float)) and p[4] >= GA_MIN_GS_KT:
            alt = ELEVATION_FT
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (t, lat, lon, alt)):
            continue
        along, cross = runway_frame(lat, lon, rw)
        inside = (abs(along) <= rw["gate_along_km"] and abs(cross) <= cross_km
                  and alt - ELEVATION_FT <= max_alt_ft)
        if not inside or (last_t is not None and t - last_t > CHECK_GAP_S):
            if len(run) >= CHECK_MIN_POINTS:
                runs.append(run)
            run = []
        if inside:
            run.append((along, cross))
        last_t = t
    if len(run) >= CHECK_MIN_POINTS:
        runs.append(run)
    out = []
    for run in runs:
        (a0, c0), (a1, c1) = run[0], run[-1]
        if math.hypot(a1 - a0, c1 - c0) < CHECK_MIN_KM:
            continue
        # angle off the configured axis, + = clockwise, folded to the first end
        off = math.degrees(math.atan2(c1 - c0, a1 - a0))
        if abs(off) > 90:
            off = off - 180 if off > 0 else off + 180
        if abs(off) > CHECK_TOL_DEG:
            continue
        out.append(((rw["true_track"] + off) % 360.0, sum(c for _, c in run) / len(run)))
    return out


def check_runways(paths=None):
    """[{"ends", "true_track", "passes", "measured", "offset_km"}] per
    configured runway; measured / offset_km are medians (None: no pass)."""
    if paths is None:
        paths = glob.glob(os.path.join(TRACES_DIR, "*", "trace_full_*.json"))
    found = [[] for _ in RUNWAYS]
    for path in paths:
        doc = load_trace(path)
        for i, rw in enumerate(RUNWAYS):
            found[i].extend(runway_passes(doc, rw))
    out = []
    for rw, passes in zip(RUNWAYS, found):
        measured = offset = None
        if passes:
            ref = rw["true_track"]
            measured = round((ref + statistics.median(
                (tr - ref + 180.0) % 360.0 - 180.0 for tr, _ in passes)) % 360.0, 1)
            offset = round(statistics.median(c for _, c in passes), 2)
        out.append({"ends": list(rw["ends"]), "true_track": rw["true_track"], "passes": len(passes),
                    "measured": measured, "offset_km": offset})
    return out


def check_report(results):
    lines = []
    for r in results:
        name = "/".join(r["ends"])
        if not r["passes"]:
            lines.append(f"{ICAO} {name}: true_track {r['true_track']:.1f}, no pass through the gate found")
            continue
        diff = (r["measured"] - r["true_track"] + 180.0) % 360.0 - 180.0
        side = "right" if r["offset_km"] >= 0 else "left"
        ok = abs(diff) <= CHECK_OK_DEG and abs(r["offset_km"]) <= CHECK_OK_KM
        lines.append(f"{ICAO} {name}: true_track {r['true_track']:.1f}, measured {r['measured']:.1f} "
                     f"({diff:+.1f}) from {r['passes']} passes, centreline {abs(r['offset_km']):.2f} km "
                     f"{side} of the centre (looking towards {r['ends'][0]}): {'OK' if ok else 'CHECK'}")
    return lines


def _writable(path, is_dir=False):
    """True if this user can write path (a file, or with is_dir a
    directory), or create it: the nearest directory that exists must take
    new entries. Nothing is written."""
    p = os.path.abspath(path)
    if os.path.exists(p):
        if is_dir or os.path.isdir(p):
            return os.access(p, os.W_OK | os.X_OK)
        return os.access(p, os.W_OK) and os.access(os.path.dirname(p), os.W_OK | os.X_OK)
    d = os.path.dirname(p)
    while d and not os.path.exists(d):
        d = os.path.dirname(d)
    return bool(d) and os.path.isdir(d) and os.access(d, os.W_OK | os.X_OK)


def check_config(now=None):
    """--check-config, after configure: [(level, item, message)] with level
    "OK", "WARN" or "ERROR", for what a run needs (readsb's files, the
    places it writes, the history, the METAR, the aircraft database).
    Reads only; the places are checked for the user running it."""
    now = time.time() if now is None else now
    out = [("OK", "configuration", f"{ICAO}, {len(RUNWAYS)} runway(s)")]
    # finals.py is imported from the directory toganomon.py runs from: one
    # left behind when copying the programs stops every run that needs it
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "finals.py")
    try:
        spec = importlib.util.spec_from_file_location("finals_check", path)
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
        out.append(("OK", "finals", path))
    except (OSError, SyntaxError, ImportError) as e:
        out.append(("ERROR", "finals", f"cannot load {path} ({type(e).__name__}): "
                                       "copy finals.py next to toganomon.py"))
    try:
        with open(AIRCRAFT_JSON, encoding="utf-8") as f:
            age = now - json.load(f)["now"]
        out.append(("OK", "aircraft", f"{AIRCRAFT_JSON}: {age:.0f} s old") if age <= STALE_S else
                   ("ERROR", "aircraft", f"{AIRCRAFT_JSON}: {age:.0f} s old (more than {STALE_S} s): "
                                         "is readsb running and writing it?"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        out.append(("ERROR", "aircraft", f"cannot read {AIRCRAFT_JSON}: {e}"))
    if not os.path.isdir(TRACES_DIR) or not os.access(TRACES_DIR, os.R_OK | os.X_OK):
        out.append(("ERROR", "traces", f"cannot read the directory {TRACES_DIR}"))
    elif not glob.glob(os.path.join(TRACES_DIR, "*", "trace_full_*.json")):
        out.append(("WARN", "traces", f"no trace_full_*.json under {TRACES_DIR} yet: "
                                      "readsb writes them with --write-json-globe-index"))
    else:
        out.append(("OK", "traces", TRACES_DIR))
    places = [("state", STATE_PATH, False), ("history", GA_HISTORY, False), ("summary", OUT_PATH, False),
              ("go_arounds", GA_OUT, False), ("movements", MOVES_OUT, False), ("catch", CATCH_PATH, False),
              ("log", GA_LOG, False), ("movements_log", MOVES_LOG, False),
              ("tracks", TRACKS_DIR, True), ("stats", STATS_DIR, True)]
    for item, path, is_dir in places:
        if path:
            out.append(("OK", item, path) if _writable(path, is_dir) else
                       ("ERROR", item, f"cannot write {path} as this user"))
    if load_history(GA_HISTORY) is None:
        out.append(("ERROR", "history", f"{GA_HISTORY} cannot be read: no run writes the history "
                                        "until it is fixed"))
    if METAR_PATH:
        text = read_text(METAR_PATH)
        qnh = parse_metar_qnh(text, now)
        out.append(("OK", "metar", f"QNH {qnh:g} hPa") if qnh is not None else
                   ("WARN", "metar", f"no recent QNH in {METAR_PATH}: the gates are not corrected "
                                     "(is fetch_wx.py running?)"))
    if AIRCRAFT_DB:
        if glob.glob(os.path.join(AIRCRAFT_DB, "*.js")):
            out.append(("OK", "aircraft_db", AIRCRAFT_DB))
        else:
            out.append(("WARN", "aircraft_db", f"no database files (*.js) in {AIRCRAFT_DB}: "
                                               "registrations and types stay empty"))
    return out


# readsb's hex: 24-bit address, ~ for a non-ICAO one. Anything else never
# becomes part of a file name.
HEX_RE = re.compile(r"~?[0-9a-f]{6}")


def good_hex(hx):
    return isinstance(hx, str) and HEX_RE.fullmatch(hx) is not None


def trace_path(hx, kind):
    """readsb's trace file of hx; None for a hex not in readsb's form."""
    if not good_hex(hx) or kind not in ("full", "recent"):
        return None
    return os.path.join(TRACES_DIR, hx[-2:], f"trace_{kind}_{hx}.json")


def candidates(snapshot, alt_offset=0.0):
    """Hex of aircraft near the airport and low enough to be in a movement."""
    out = []
    for a in snapshot.get("aircraft", []):
        hx, lat, lon, alt = a.get("hex"), a.get("lat"), a.get("lon"), a.get("alt_baro")
        if not good_hex(hx) or not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            continue
        if not MLAT_ON and a.get("type") == "mlat":
            continue
        if not (alt == "ground" or (isinstance(alt, (int, float)) and alt + alt_offset <= CANDIDATE_ALT_FT)):
            continue
        if arp_distance_km(lat, lon) <= CANDIDATE_KM:
            out.append(hx)
    return out


def update_movements(state, snapshot, alt_offset=0.0):
    """alt_offset is applied to every trace, also when rebuilding the window
    (one QNH for the last 24 hours: good enough for a one-off backfill)."""
    now = snapshot["now"]
    if "movements" not in state:
        # First run: rebuild the window from the long traces.
        state["movements"] = []
        for path in glob.glob(os.path.join(TRACES_DIR, "*", "trace_full_*.json")):
            doc = load_trace(path)
            if doc and isinstance(doc.get("icao"), str):
                record_movements(state, doc["icao"], detect_movements(doc, alt_offset), now)
                record_missed(state, doc["icao"], detect_missed(doc, alt_offset), now)
    keep = state.get("candidates")
    if not isinstance(keep, dict):
        keep = state["candidates"] = {}
    for hx in candidates(snapshot, alt_offset):
        keep[hx] = now
    for hx in [h for h, t in keep.items() if not isinstance(t, (int, float)) or now - t > CANDIDATE_KEEP_S]:
        del keep[hx]
    for hx in sorted(keep):
        doc = load_trace(trace_path(hx, "recent"))
        if doc:
            record_movements(state, hx, detect_movements(doc, alt_offset, now), now)
            record_missed(state, hx, detect_missed(doc, alt_offset), now)
    record_missed(state, "", [], now)
    return record_movements(state, "", [], now)


def update_finals_shadow(state, snapshot, alt_offset, out_path,
                         loader=None, recent_loader=None):
    """[finals] shadow: recompute the episodes (finals.py) of the aircraft
    near and low in the last FINALS_WINDOW_S from their traces (trace_full
    with trace_recent joined after it, else trace_recent alone) and append
    the newly decided ones to out_path as JSON lines. Keeps only which hex
    to look at (state["finals_near"]) and which episodes were written
    (state["finals_emitted"]) and the last go-around of each aircraft not
    followed yet (state["finals_last_ga"], for "after"), and the last day's
    finals (state["finals"], finals.finals_doc: open ones included), also
    written to finals.json beside out_path for the tools. A state without
    them (the first run, or the state was lost) rebuilds them once from the
    last day of every trace_full file, as update_movements does the gate
    passes. The learned glide angles (glide-drift.json) are kept beside the
    go-around history, which outlives a reboot where the state may be in
    RAM. The movements, the summary and the go-around history are made
    from the finals (finals.events, add_finals_history).
    Returns (the new records, the finals.json document, whether this run
    rebuilt the day)."""
    import finals
    loader = loader or (lambda hx: load_trace(trace_path(hx, "full")))
    recent_loader = recent_loader or (lambda hx: load_trace(trace_path(hx, "recent")))
    now = snapshot["now"]
    near = state.get("finals_near")
    if not isinstance(near, dict):
        near = state["finals_near"] = {}
    for a in snapshot.get("aircraft", []):
        hx, lat, lon, alt = a.get("hex"), a.get("lat"), a.get("lon"), a.get("alt_baro")
        if not good_hex(hx) or not _isnum(lat) or not _isnum(lon):
            continue
        if alt != "ground" and not (_isnum(alt) and alt + alt_offset <= CANDIDATE_ALT_FT):
            continue
        if arp_distance_km(lat, lon) <= MA_FINAL_KM + FINALS_KM_PAST_FINAL:
            near[hx] = now
    for hx in [h for h, t in near.items() if not _isnum(t) or now - t > FINALS_WINDOW_S]:
        del near[hx]
    rebuild = not isinstance(state.get("finals"), list)
    window_s, hexes = FINALS_WINDOW_S, list(near)
    if rebuild and TRACES_DIR:
        window_s = WINDOW_S
        for path in glob.glob(os.path.join(TRACES_DIR, "*", "trace_full_*.json")):
            hx = os.path.basename(path)[len("trace_full_"):-len(".json")]
            if good_hex(hx) and hx not in hexes:
                hexes.append(hx)
    docs = {}
    for hx in hexes:
        full, recent = loader(hx), recent_loader(hx)
        doc = (lost_trace(full, recent) if full and recent else None) or recent or full
        if isinstance(doc, dict):
            docs[hx] = dict(doc, icao=hx)
    emitted = state.get("finals_emitted")
    if not isinstance(emitted, dict) or rebuild:
        # a rebuilt day is all new to the state (written or not before)
        emitted = state["finals_emitted"] = {}
    last_ga = state.get("finals_last_ga")
    if not isinstance(last_ga, dict):
        last_ga = state["finals_last_ga"] = {}
    drift_path = os.path.join(os.path.dirname(GA_HISTORY or out_path), FINALS_DRIFT_FILE)
    old_path = os.path.join(os.path.dirname(out_path), FINALS_DRIFT_FILE)
    drift = None
    if FINALS_GLIDE_DRIFT:
        # before 1.0 it was kept beside the state: read it from there once
        drift = _read_json(drift_path if os.path.exists(drift_path) or not os.path.exists(old_path) else old_path)
    drift = drift if isinstance(drift, dict) else {}
    glide, logs = finals.drift_angles(drift, now, FINALS_GLIDE_DEG) if FINALS_GLIDE_DRIFT \
        else ({e: {"deg": d, "src": "fixed"} for e, d in FINALS_GLIDE_DEG.items()}, [])
    for line in logs:
        print(line, file=sys.stderr)
    opens = []
    new = finals.shadow_run(sys.modules[__name__], docs, alt_offset, now, emitted, window_s,
                            FINALS_LOOK_S, last_ga, glide, opens)
    if FINALS_GLIDE_DRIFT:
        for r in new:
            if "approach_deg" in r:
                finals.drift_add(drift, r["rwy"], r["t"], r["approach_deg"])
        write_atomic(drift_path, json.dumps(drift, separators=(",", ":")) + "\n")
    # finals.json: the last day's finals (shadow: next to the state, not served)
    fj_path = os.path.join(os.path.dirname(out_path), FINALS_JSON_FILE)
    fdoc = finals.finals_doc({"finals": state.get("finals") or []}, new, opens, now)
    state["finals"] = fdoc["finals"]
    write_atomic(fj_path, json.dumps(fdoc, separators=(",", ":"), ensure_ascii=False) + "\n")
    if new and not rebuild:     # a rebuilt day was written when it was decided
        with open(out_path, "a", encoding="utf-8") as f:
            for r in new:
                f.write(json.dumps(dict(r, run=now), separators=(",", ":"), ensure_ascii=False) + "\n")
    return new, fdoc, rebuild


def _ga_capable(m):
    """False for an arrival known to be too slow or from a rotorcraft."""
    gs = m[5] if len(m) > 5 else None
    cat = m[6] if len(m) > 6 else None
    return not ((gs is not None and gs < GA_MIN_GS_KT) or cat in GA_EXCLUDE_CATEGORIES)


def find_go_arounds(moves, missed=()):
    """Arrival -> departure pairs of one aircraft on one runway within GA_WINDOW_S,
    unless the aircraft landed in between (the departure's landed flag); and
    the missed approaches (state["missed"]) that no such pair of the same
    aircraft is within GA_WINDOW_S of.

    Returns [{"t": departure time, "arr_t", "hex", "flight", "rwy", "gs"
    (arrival ground speed), "category"}], sorted by time; a missed approach
    has "t" its climb, "arr_t" its lowest point and "missed": {"low_ft", "km"}.
    """
    out, last_arr = [], {}
    for m in sorted(moves, key=lambda m: m[0]):
        if move_src(m) == "mlat":
            continue        # an MLAT movement is never part of a go-around
        t, kind, rwy, hx = m[:4]
        flight = m[4] if len(m) > 4 else None
        if kind == "arr":
            last_arr[hx] = m
            continue
        a = last_arr.pop(hx, None)
        landed = len(m) > 7 and m[7]
        if a and a[2] == rwy and 0 < t - a[0] <= GA_WINDOW_S and _ga_capable(a) and not landed:
            cat = (m[6] if len(m) > 6 else None) or (a[6] if len(a) > 6 else None)
            out.append({"t": t, "arr_t": a[0], "hex": hx,
                        "flight": flight or (a[4] if len(a) > 4 else None), "rwy": rwy,
                        "gs": a[5] if len(a) > 5 else None, "category": cat})
    pairs = list(out)
    for t, rwy, hx, flight, gs, cat, info in missed:
        if not _ga_capable([None] * 5 + [gs, cat]):
            continue
        if any(g["hex"] == hx and abs(g["t"] - t) <= GA_WINDOW_S for g in pairs):
            continue
        out.append({"t": t, "arr_t": info["low_t"], "hex": hx, "flight": flight, "rwy": rwy, "gs": gs,
                    "category": cat, "missed": {"low_ft": info["low_ft"], "km": info["km"]}})
    out.sort(key=lambda g: g["t"])
    return out


def flight_from_trace(hx, t):
    """Last callsign broadcast up to time t, from the long trace (or None)."""
    doc = load_trace(trace_path(hx, "full"))
    if not doc or not isinstance(doc.get("timestamp"), (int, float)):
        return None
    flight = None
    for p in doc.get("trace") or []:
        if isinstance(p, list) and p and isinstance(p[0], (int, float)) and doc["timestamp"] + p[0] <= t + 60:
            flight = _flight(p) or flight
    return flight


def log_line(ga):
    """One tab-separated log line: UTC time, callsign ("-" if unknown), runway, hex."""
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ga["t"]))
    return f"{when}\t{ga.get('flight') or '-'}\t{ga['rwy']}\t{ga['hex']}\n"


def movement_key(m):
    return (m[0], m[1], m[3])


def movement_lines(moves, known):
    """Log lines for the movements whose key is not in known, oldest first.
    One tab-separated line each: UTC time, arr/dep, runway, hex, callsign,
    ground speed (kt), emitter category, position source (adsb / mlat);
    "-" for an unknown value. Lines written before the source was added
    have seven fields: read them as adsb."""
    out = []
    for m in sorted(moves, key=lambda m: m[0]):
        if movement_key(m) in known:
            continue
        t, kind, rwy, hx = m[:4]
        flight, gs, cat = (list(m[4:7]) + [None] * 3)[:3]
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        out.append("\t".join([when, kind, rwy, hx, flight or "-",
                              str(round(gs)) if isinstance(gs, (int, float)) else "-", cat or "-",
                              move_src(m)]) + "\n")
    return out


def update_go_arounds(state, now):
    """Record go-arounds not seen before; returns the new ones (the caller
    logs them: see write_ga_log)."""
    known = state.setdefault("go_arounds", [])
    new = []
    for ga in find_go_arounds(state.get("movements", []), state.get("missed", [])):
        if any(k["hex"] == ga["hex"] and abs(k["t"] - ga["t"]) < 60 for k in known):
            continue
        if not ga["flight"]:
            ga["flight"] = flight_from_trace(ga["hex"], ga["t"])
        known.append(ga)
        new.append(ga)
    known[:] = [k for k in known if k["t"] >= now - WINDOW_S]
    return new


def write_ga_log(path, new, stamp):
    """Append the log lines of the new go-arounds to path. They are in the
    state already, so a line that cannot be written is not tried again:
    it goes to stderr instead, not lost without a word."""
    lines = [log_line(ga) for ga in new]
    if not lines:
        return True
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.writelines(lines)
        return True
    except OSError as e:
        print(f"[{stamp}] cannot write {path}: {e}; not logged there:", file=sys.stderr)
        sys.stderr.writelines(lines)
        return False


def parse_metar_wind(text):
    """METAR text -> {"raw", "dir" (true deg or None for VRB), "spd", "gust", "unit"} or None."""
    if not isinstance(text, str):
        return None
    raw = " ".join(text.split())
    for tok in raw.split():
        if tok.endswith(("KT", "MPS")) and len(tok) >= 7:
            unit = "kt" if tok.endswith("KT") else "m/s"
            body = tok[:-2] if unit == "kt" else tok[:-3]
            d, rest = body[:3], body[3:]
            spd, _, gust = rest.partition("G")
            if not (d == "VRB" or d.isdigit()) or not spd.isdigit() or (gust and not gust.isdigit()):
                continue
            return {"raw": raw, "dir": None if d == "VRB" else int(d), "spd": int(spd),
                    "gust": int(gust) if gust else None, "unit": unit}
    return None


def metar_obs_time(text, now):
    """Epoch of the METAR's ddhhmmZ group, in the month closest to now (or None)."""
    m = re.search(r"\b(\d{2})(\d{2})(\d{2})Z\b", text or "")
    if not m:
        return None
    day, hour, minute = (int(g) for g in m.groups())
    y, mon = time.gmtime(now)[:2]
    best = None
    for off in (-1, 0, 1):
        yy, mm = y + (mon - 1 + off) // 12, (mon - 1 + off) % 12 + 1
        if not 1 <= day <= calendar.monthrange(yy, mm)[1] or hour > 23 or minute > 59:
            continue
        t = calendar.timegm((yy, mm, day, hour, minute, 0))
        if best is None or abs(t - now) < abs(best - now):
            best = t
    return best


def parse_metar_qnh(text, now):
    """QNH in hPa from Qnnnn or Annnn (inHg), or None if absent, stale or implausible."""
    if not isinstance(text, str):
        return None
    obs = metar_obs_time(text, now)
    if obs is None or abs(now - obs) > QNH_MAX_AGE_S:
        return None
    m = re.search(r"\b([QA])(\d{4})\b", text)
    if not m:
        return None
    qnh = float(m.group(2)) if m.group(1) == "Q" else round(int(m.group(2)) / 100 * HPA_PER_INHG, 1)
    lo, hi = QNH_RANGE_HPA
    return qnh if lo <= qnh <= hi else None


def qnh_offset_ft(qnh):
    """Feet to add to a pressure altitude to get altitude on QNH (0 without QNH)."""
    return 0.0 if qnh is None else (qnh - STD_HPA) * FT_PER_HPA


def wind_components(wind, rwy):
    """Head (+) / tail (-) and cross components of the steady wind on a runway.

    METAR wind is true, like RUNWAY_HDG. Returns None for VRB or no wind.
    """
    if not wind or wind.get("dir") is None or rwy not in RUNWAY_HDG:
        return None
    a = math.radians(wind["dir"] - RUNWAY_HDG[rwy])
    cross = wind["spd"] * math.sin(a)
    return {"head": round(wind["spd"] * math.cos(a)), "cross": abs(round(cross)),
            "from": "R" if cross > 0.5 else "L" if cross < -0.5 else None}


def extract_track(doc, t_from, t_to, rwy=None):
    """Thinned track [[s from t_from, along km, cross km, alt ft]] from a trace
    doc, in the frame of the runway with designator rwy (default: the first).
    ADS-B positions only: an MLAT one is left out (a go-around's track is
    published in go-arounds.json and may be passed on), so a stretch of them
    shows as a gap."""
    rw = runway_of(rwy)
    out, last = [], None
    t0 = doc.get("timestamp") if doc else None
    if not isinstance(t0, (int, float)):
        return out
    for p in doc.get("trace") or []:
        if not isinstance(p, list) or len(p) < 4 or not isinstance(p[0], (int, float)):
            continue
        t = t0 + p[0]
        if t < t_from or t > t_to or not isinstance(p[1], (int, float)) or not isinstance(p[2], (int, float)):
            continue
        if is_mlat(p):
            continue
        if last is not None and t - last < TRACK_STEP_S:
            continue
        last = t
        alt = 0 if p[3] == "ground" else p[3] if isinstance(p[3], (int, float)) else None
        along, cross = runway_frame(p[1], p[2], rw)
        out.append([round(t - t_from), round(along, 2), round(cross, 2), alt])
    return out


def track_span(h):
    """(start, end) of the track kept for a history entry."""
    start = (h.get("arr_t") or h["t"]) - TRACK_BEFORE_S
    end = h["outcome"]["t"] + TRACK_AFTER_S if h["outcome"].get("t") else h["t"] + TRACK_MAX_AFTER_S
    return start, end


def load_history(path):
    """The history list; [] if the file does not exist yet, None if it exists
    but cannot be used (the caller must then not overwrite it)."""
    try:
        with open(path, encoding="utf-8") as f:
            h = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return None
    return h if isinstance(h, list) else None


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def update_history(history, state, now, metar_text=None, trace_loader=None, qnh=None):
    """Add new go-arounds to the history, settle outcomes and grow tracks.

    qnh is the value the gate was corrected with (kept for later checks).
    An outcome is judged from the state's movements. A go-around from
    before the state started (the state was lost: a Raspberry Pi keeping
    it in RAM, rebooted) may have landed with no trace of it left, so the
    lack of an arrival proves nothing there: an outcome already found is
    kept, and a pending one settles as "unknown", not "not_landed"."""
    load = trace_loader or (lambda hx: load_trace(trace_path(hx, "full")))
    docs = {}       # one read per aircraft and run, as save_tracks

    def trace_loader(hx):
        if hx not in docs:
            docs[hx] = load(hx)
        return docs[hx]
    ids = {h["id"] for h in history}
    rows = state.get("finals") if isinstance(state.get("finals"), list) else None
    if rows is not None:
        add_finals_history(history, rows, now, metar_text, qnh)
    for ga in [] if rows is not None else state.get("go_arounds", []):
        gid = f"{ga['hex']}-{int(ga['t'])}"
        if gid in ids:
            continue
        wind = parse_metar_wind(metar_text) if now - ga["t"] <= METAR_FRESH_S else None
        history.append({
            "id": gid, "t": ga["t"], "arr_t": ga.get("arr_t"), "hex": ga["hex"],
            "flight": ga.get("flight"), "rwy": ga["rwy"],
            "climb_after_s": round(ga["t"] - ga["arr_t"]) if ga.get("arr_t") else None,
            "wind": wind, "wind_rwy": wind_components(wind, ga["rwy"]), "qnh": qnh,
            "gs": ga.get("gs"), "category": ga.get("category"), "missed": ga.get("missed"),
            "outcome": {"status": "pending"}, "track": [], "track_from": None, "done": False,
        })
        ids.add(gid)
    moves = state.get("movements", [])
    started = state.get("started")
    import finals
    by_key = {r["key"]: r for r in rows or [] if isinstance(r, dict) and r.get("key")}
    for h in history:
        if h.get("done"):
            # Settled before trace_full reached the end of the track (before
            # 2026-11-16; "track_full" absent): one more try while readsb
            # still keeps the trace (WINDOW_S).
            if "track_full" not in h:
                start, end = track_span(h)
                doc = trace_loader(h["hex"]) if now - end <= WINDOW_S else None
                full = (trace_end(doc) or 0) >= end
                if full:
                    track = extract_track(doc, start, end, h["rwy"])
                    if len(track) > len(h.get("track") or []):
                        h["track"], h["track_from"] = track, start
                h["track_full"] = full
            continue
        if h.get("key") and rows is not None:
            # 1.0: from the finals: the go-around's next final
            r = by_key.get(h["key"])
            if r is not None:
                h["outcome"] = finals.ga_outcome(r, by_key, now)
                h["series"], h["series_n"] = r.get("series"), r.get("series_n")
            elif h["outcome"].get("status") == "pending" and now - h["t"] > OUTCOME_WAIT_S:
                h["outcome"] = {"status": "unknown"}     # its finals are gone (the state was lost)
            settle_track(h, now, trace_loader)
            continue
        # Re-judged every run until settled: an arrival that looked like a
        # landing can still turn into a second go-around.
        later = sorted(m for m in moves if m[3] == h["hex"] and m[1] == "arr" and h["t"] < m[0] <= h["t"] + OUTCOME_WAIT_S)
        covered = not isinstance(started, (int, float)) or h["t"] >= started
        if later:
            again = any(o["hex"] == h["hex"] and o.get("arr_t") == later[0][0] for o in history)
            h["outcome"] = {"status": "again" if again else "landed", "t": later[0][0], "rwy": later[0][2]}
        elif not covered and h["outcome"].get("status") in ("landed", "again"):
            pass                                    # found before the state was lost
        elif now - h["t"] > OUTCOME_WAIT_S:
            h["outcome"] = ({"status": "not_landed", "within_s": OUTCOME_WAIT_S} if covered
                            else {"status": "unknown"})
        else:
            h["outcome"] = {"status": "pending"}
        settle_track(h, now, trace_loader)
    history.sort(key=lambda h: h["t"])
    return history


def settle_track(h, now, trace_loader):
    """Grow go-around h's track from its trace; settled (done) once the
    outcome is known and the track is complete or SETTLE_MAX_S has passed."""
    start, end = track_span(h)
    doc = trace_loader(h["hex"])
    track = extract_track(doc, start, end, h["rwy"]) if doc else []
    if len(track) >= len(h.get("track") or []):
        h["track"], h["track_from"] = track, start
    full = (trace_end(doc) or 0) >= end
    if h["outcome"]["status"] != "pending" and now >= end + (SETTLE_S if full else SETTLE_MAX_S):
        h["done"], h["track_full"] = True, full


def add_finals_history(history, rows, now, metar_text=None, qnh=None):
    """Add the finals' go-arounds (rows: the state's "finals") not in the
    history yet. One the 0.12 detection already put there (the same
    aircraft within finals.LIST_MATCH_S, no key) is taken over: it keeps
    its id (links to it stay) and gets the finals' key and fields."""
    import finals
    keys = {h.get("key") for h in history if h.get("key")}
    for r in rows:
        if not (isinstance(r, dict) and r.get("key") and r.get("outcome") in finals.GA_KINDS) or r["key"] in keys:
            continue
        e = finals.history_entry(r)
        old = next((h for h in history if not h.get("key") and h.get("hex") == r["hex"]
                    and _isnum(h.get("t")) and abs(h["t"] - r["t"]) <= finals.LIST_MATCH_S), None)
        if old is not None:
            old.update({f: e[f] for f in finals.HISTORY_FIELDS})
            old["kind"] = e["kind"]
        else:
            wind = parse_metar_wind(metar_text) if now - r["t"] <= METAR_FRESH_S else None
            history.append(dict(e, wind=wind, wind_rwy=wind_components(wind, r["rwy"]), qnh=qnh,
                                outcome={"status": "pending"}, track=[], track_from=None, done=False))
        keys.add(r["key"])


def _db_file(db_dir, name, cache):
    if name not in cache:
        try:
            with open(os.path.join(db_dir, name + ".js"), "rb") as f:
                raw = f.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            doc = json.loads(raw)
            cache[name] = doc if isinstance(doc, dict) else None
        except (OSError, ValueError, EOFError, zlib.error, RecursionError):   # damaged: as if not there
            cache[name] = None
    return cache[name]


def aircraft_info(hx, db_dir, cache=None):
    """hex -> {"reg", "type"} from a tar1090-db directory (files named by a hex
    prefix, gzipped JSON {rest of hex: [reg, type, flags, ...]}, a file's
    "children" naming the longer prefixes split off into files of their own);
    None when the directory cannot be read, {"reg": None, "type": None} when
    the aircraft is not in it."""
    info = aircraft_db_info(hx, db_dir, cache)
    return None if info is None else {"reg": info["reg"], "type": info["type"]}


def aircraft_db_info(hx, db_dir, cache=None):
    """aircraft_info with "mil" too: True when the database flags the
    aircraft as military (the first character of its flags is "1")."""
    cache = {} if cache is None else cache
    hx = hx.upper()
    level = 1
    doc = _db_file(db_dir, hx[:1], cache)
    while doc is not None and hx[:level + 1] in (doc.get("children") or []) and level < len(hx):
        level += 1
        doc = _db_file(db_dir, hx[:level], cache)
    if doc is None:
        return None
    e = doc.get(hx[level:])
    str_or_none = lambda v: v if isinstance(v, str) and v else None
    if not isinstance(e, list):
        return {"reg": None, "type": None, "mil": False}
    flags = e[2] if len(e) > 2 and isinstance(e[2], str) else ""
    return {"reg": str_or_none(e[0] if e else None), "type": str_or_none(e[1] if len(e) > 1 else None),
            "mil": flags[:1] == "1"}


def add_aircraft(history, db_dir):
    """Registration and type for entries that have none yet (looked up once;
    an entry stays without them while the database cannot be read)."""
    cache = {}
    for h in history:
        if "reg" not in h:
            info = aircraft_info(h["hex"], db_dir, cache)
            if info is not None:
                h.update(info)


def airframe_nth(history):
    """id -> 1 for a flight's first go-around, 2 for one of the same airframe
    and callsign within SAME_AIRFRAME_S after its previous go-around, and so
    on (the same airframe on its next flight starts again at 1)."""
    out, last = {}, {}
    for h in sorted(history, key=lambda h: h["t"]):
        key = (h.get("hex"), h.get("flight"))
        prev = last.get(key) if h.get("hex") else None
        n = prev[1] + 1 if prev and h["t"] - prev[0] <= SAME_AIRFRAME_S else 1
        last[key] = (h["t"], n)
        out[h.get("id")] = n
    return out


def airport_info():
    """The airport and runways, for drawing tracks (runway frame) in the web view."""
    return {"icao": ICAO, "arp": [ARP_LAT, ARP_LON], "runways": [
        {"ends": list(rw["ends"]), "true_track": rw["true_track"], "center": [rw["lat"], rw["lon"]],
         "length_m": rw["length_m"]} for rw in RUNWAYS]}


# Go-arounds older than this (and settled) leave their track out of GA_OUT:
# it is most of an entry's size. The tracks go to one file per UTC month next
# to GA_OUT (track_files), read by the web view when such an entry is opened.
TRACK_INLINE_S = 30 * 86400


def track_file_name(t):
    """The track file of a go-around at t: '<GA_OUT base>-tracks-YYYY-MM.json' (UTC month)."""
    base, ext = os.path.splitext(os.path.basename(GA_OUT or "go-arounds.json"))
    return f"{base}-tracks-{time.strftime('%Y-%m', time.gmtime(t))}{ext or '.json'}"


def split_tracks(pub, now):
    """Move the tracks of settled go-arounds older than TRACK_INLINE_S out of
    the GA_OUT payload pub (changed in place): such an entry gets track None
    and track_file. Returns {file name: {"tracks": {id: track}}}."""
    files = {}
    for g in pub["go_arounds"]:
        if g.get("done") and g["t"] < now - TRACK_INLINE_S and g.get("track") is not None:
            name = track_file_name(g["t"])
            files.setdefault(name, {"tracks": {}})["tracks"][g["id"]] = g["track"]
            g["track"] = None
            g["track_file"] = name
    return files


def write_track_files(files, state, out_dir):
    """Write each track file whose content changed since it was last written
    (sha1 in state["track_files"]) or that is missing; returns the names written."""
    known = state.get("track_files")
    if not isinstance(known, dict):
        known = state["track_files"] = {}
    written = []
    for name, doc in sorted(files.items()):
        text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        sig = hashlib.sha1(text.encode()).hexdigest()
        path = os.path.join(out_dir, name)
        if known.get(name) == sig and os.path.exists(path):
            continue
        write_atomic(path, text)
        known[name] = sig
        written.append(name)
    for name in [n for n in known if n not in files]:
        del known[name]
    return written


def public_history(history, now):
    """GA_OUT payload: newest first, without internal fields."""
    keep = ("id", "t", "arr_t", "hex", "flight", "reg", "type", "rwy", "climb_after_s", "wind",
            "wind_rwy", "qnh", "gs", "category", "missed", "outcome", "track", "track_from", "done",
            "kind", "reason", "low_ft", "low_km", "series_n")
    nth = airframe_nth(history)
    return {"now": now, "airport": airport_info(), "links": FLIGHT_LINKS,
            "go_arounds": [dict({k: h.get(k) for k in keep}, nth=nth[h.get("id")]) for h in reversed(history)]}


def update_airframes(state, db_dir):
    """Registration and type of every aircraft in the movements, kept in the
    state as hex -> [reg, type] so each is looked up once; dropped with the
    aircraft's last movement. Unchanged while the database cannot be read."""
    known = state.get("airframes")
    if not isinstance(known, dict):
        known = state["airframes"] = {}
    hexes = {m[3] for m in state.get("movements", []) if len(m) > 3 and m[3]}
    cache = {}
    for hx in sorted(hexes - known.keys()):
        info = aircraft_info(hx, db_dir, cache)
        if info is not None:            # else retried on the next run
            known[hx] = [info["reg"], info["type"]]
    for hx in [h for h in known if h not in hexes]:
        del known[hx]


def ga_movement_keys(gas, moves=()):
    """(hex, kind, t) of the arrival and the climb that make up each
    go-around through the gate. A missed approach, given up short of the
    gate, has no arrival; its climb may still come into the gate and make a
    departure (KAL777 RJFF 2026-12-20: lowest 6.9 km out, a departure 4 s
    before its go-around): a departure of the same aircraft within
    MISSED_DEP_S of it is its climb (moves: the movements list)."""
    keys = set()
    for g in gas:
        if g.get("missed"):
            t = g.get("t")
            if _isnum(t):
                for m in moves:
                    if (isinstance(m, list) and len(m) >= 4 and m[1] == "dep" and m[3] == g.get("hex")
                            and _isnum(m[0]) and abs(m[0] - t) <= MISSED_DEP_S):
                        keys.add((m[3], "dep", m[0]))
            continue
        keys.add((g.get("hex"), "dep", g.get("t")))
        if g.get("arr_t") is not None:
            keys.add((g.get("hex"), "arr", g.get("arr_t")))
    return keys


def counted_movements(state, cutoff):
    """The movements since cutoff that are real arrivals and departures:
    not the arrival and the climb of a go-around (summary, runways in use)."""
    keys = ga_movement_keys(state.get("go_arounds", []), state.get("movements", []))
    return [m for m in state.get("movements", []) if m[0] >= cutoff and (m[3], m[1], m[0]) not in keys]


def public_movements(state, history, now):
    """Movements JSON for the console: the last WINDOW_S, newest first, each
    with the registration and type (null when unknown). A go-around is one
    row of kind "ga" at its time (instead of its arrival and climb): "ga" its
    id (null without a history), "final" true when it was given up above the
    gate (a missed approach), the arrival's ground speed. Arrivals and
    departures have "ga" null. "src": "adsb" or "mlat", where the position
    in the gate came from."""
    cutoff = now - WINDOW_S
    gas = [h for h in (history if history is not None else state.get("go_arounds", []))
           if isinstance(h.get("t"), (int, float)) and h["t"] >= cutoff]
    keys = ga_movement_keys(gas, state.get("movements", []))
    frames = state.get("airframes") or {}
    out = []
    for m in state.get("movements", []):
        if m[0] < cutoff or (m[3], m[1], m[0]) in keys:
            continue
        t, kind, rwy, hx = m[:4]
        flight, gs, cat = (list(m[4:7]) + [None] * 3)[:3]
        reg, typ = (frames.get(hx) or [None, None])[:2]
        out.append({"t": t, "kind": kind, "rwy": rwy, "hex": hx, "flight": flight, "gs": gs,
                    "category": cat, "reg": reg, "type": typ, "ga": None, "src": move_src(m)})
    for g in gas:
        reg, typ = (frames.get(g.get("hex")) or [None, None])[:2]
        out.append({"t": g["t"], "kind": "ga", "rwy": g.get("rwy"), "hex": g.get("hex"), "flight": g.get("flight"),
                    "gs": g.get("gs"), "category": g.get("category"), "reg": g.get("reg") or reg,
                    "type": g.get("type") or typ, "ga": g.get("id"), "final": bool(g.get("missed")),
                    "src": "adsb"})
    out.sort(key=lambda r: r["t"], reverse=True)
    return {"now": now, "window_s": WINDOW_S, "movements": out}


def public_movements_from(events, now):
    """Movements JSON for the console from finals.events: the same rows
    as public_movements (a go-around one "ga" row, "final" true when it was
    given up before the gate), arrivals with "gate_t", "decided" and
    "reason" too."""
    return {"now": now, "window_s": WINDOW_S, "movements": events}


def summary_from(state, events, now):
    """summary.json from finals.events: the counts are ADS-B only (MLAT
    apart), a go-around is counted once and its arrival and climb not."""
    ac = state["aircraft"].values()
    cutoff = now - WINDOW_S
    evs = sorted((e for e in events if e["t"] >= cutoff), key=lambda e: e["t"])
    moves = [[e["t"], e["kind"], e["rwy"], e["hex"]] for e in evs
             if e["kind"] in ("arr", "dep") and e.get("src") != "mlat"]
    mlat = [e for e in evs if e["kind"] in ("arr", "dep") and e.get("src") == "mlat"]
    gas = [e for e in evs if e["kind"] == "ga"]
    return {
        "now": now,
        "window_s": WINDOW_S,
        "total": len(ac),
        "with_pos": sum(1 for e in ac if e["p"] is not None and e["p"] >= cutoff),
        "started": state["started"],
        "arrivals": sum(1 for m in moves if m[1] == "arr"),
        "departures": sum(1 for m in moves if m[1] == "dep"),
        "arrivals_mlat": sum(1 for e in mlat if e["kind"] == "arr"),
        "departures_mlat": sum(1 for e in mlat if e["kind"] == "dep"),
        "runway": moves[-1][2] if moves else None,
        "runway_t": moves[-1][0] if moves else None,
        "runways": runways_in_use(moves, now),
        "go_arounds": len(gas),
        "last_go_around": {"t": gas[-1]["t"], "flight": gas[-1]["flight"]} if gas else None,
    }


def runways_in_use(moves, now):
    """{"arr": [...], "dep": [...]}: the runway ends in use (RUNWAYS_RECENT_S,
    RUNWAYS_MIN_SHARE), busiest first, the latest first on a tie."""
    out = {}
    for kind in ("arr", "dep"):
        count, last = {}, {}
        for m in moves:
            if m[1] == kind and now - m[0] <= RUNWAYS_RECENT_S:
                count[m[2]] = count.get(m[2], 0) + 1
                last[m[2]] = max(last.get(m[2], m[0]), m[0])
        for rw in RUNWAYS:
            a, b = rw["ends"]
            if a in last and b in last:
                del count[a if last[a] < last[b] else b]
        top = max(count.values(), default=0)
        ends = [r for r in count if count[r] >= top * RUNWAYS_MIN_SHARE]
        out[kind] = sorted(ends, key=lambda r: (-count[r], -last[r]))
    return out


# Saved movement tracks (TRACK 3D). Window around the movement time: the
# same as the console's TRACE in MOVEMENTS.
TRK_ARR_BEFORE_S, TRK_ARR_AFTER_S = 15 * 60, 3 * 60
TRK_DEP_BEFORE_S, TRK_DEP_AFTER_S = 3 * 60, 15 * 60
# an arrival after a missed approach of the same aircraft (go-arounds with
# "missed") at most TRK_MISSED_REACH_S before it: its track starts
# TRK_MISSED_BEFORE_S before the missed approach (it is the only record
# that holds it; a missed approach passes no gate)
TRK_MISSED_REACH_S, TRK_MISSED_BEFORE_S = 45 * 60, 5 * 60
# readsb rewrites trace_full only every few minutes: wait for it to reach
# the end of the window, but save what there is this long after the end.
TRK_GIVE_UP_S = 60 * 60
# An aircraft no longer received (often: an arrival on the ground, out of
# the receiver's sight) gets no more points, and readsb may not rewrite its
# trace_full for half an hour. Once its last position is TRK_LOST_S old,
# trace_full with trace_recent's newer points (lost_trace) is complete when
# it reaches that position: save it without waiting.
TRK_LOST_S = 5 * 60
TRK_END_SLACK_S = 10
TRK_JOIN_S = 60          # trace_recent must start before trace_full ends + this
TRK_VERSION = 1
TRK_FILE_RE = re.compile(r"^tracks-(\d{4})-(\d{2})-(\d{2})\.jsonl$")


def track_key(m):
    return f"{m[3]}|{m[1]}|{int(m[0])}"


def track_window(m, missed_t=None):
    """(from, to) of movement m's saved track. missed_t: the time of a
    missed approach of the aircraft before the arrival (missed_before)."""
    if m[1] == "dep":
        return m[0] - TRK_DEP_BEFORE_S, m[0] + TRK_DEP_AFTER_S
    t_from = m[0] - TRK_ARR_BEFORE_S
    if _isnum(missed_t) and m[0] - TRK_MISSED_REACH_S <= missed_t < m[0]:
        t_from = min(t_from, missed_t - TRK_MISSED_BEFORE_S)
    return t_from, m[0] + TRK_ARR_AFTER_S


def missed_before(go_arounds, hx, t):
    """The time of the first missed approach of aircraft hx in the
    TRK_MISSED_REACH_S before arrival time t, or None."""
    ts = [g["t"] for g in go_arounds or []
          if isinstance(g, dict) and g.get("missed") and g.get("hex") == hx and _isnum(g.get("t"))
          and t - TRK_MISSED_REACH_S <= g["t"] < t]
    return min(ts) if ts else None


def _isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def trace_end(doc):
    """Time of the last point of a trace doc, or None."""
    base = doc.get("timestamp") if isinstance(doc, dict) else None
    tr = doc.get("trace") if isinstance(doc, dict) else None
    if not _isnum(base) or not isinstance(tr, list):
        return None
    for p in reversed(tr):
        if isinstance(p, list) and p and _isnum(p[0]):
            return base + p[0]
    return None


def lost_trace(full, recent):
    """trace_full doc with the points of a trace_recent doc after its end,
    or None when they do not join (a gap of more than TRK_JOIN_S) or either
    is unusable."""
    def parts(doc):
        base = doc.get("timestamp") if isinstance(doc, dict) else None
        tr = doc.get("trace") if isinstance(doc, dict) else None
        if not _isnum(base) or not isinstance(tr, list):
            return None, []
        return base, [p for p in tr if isinstance(p, list) and p and _isnum(p[0])]
    fb, fp = parts(full)
    rb, rp = parts(recent)
    if fb is None or rb is None or not rp:
        return None
    f_end = fb + fp[-1][0] if fp else None
    if f_end is not None and rb + rp[0][0] > f_end + TRK_JOIN_S:
        return None
    tail = [[rb + p[0] - fb] + p[1:] for p in rp if f_end is None or rb + p[0] > f_end + 0.5]
    return {"timestamp": fb, "trace": fp + tail}


def cut_track(doc, m, alt_offset, missed_t=None):
    """(t0, points) of movement m from a trace_full doc, in the frame of its
    runway with along positive in the direction of travel:
    [s from t0, along km, cross km (+ right), height ft above the airport
    (0 on the ground), gs kt, vertical rate fpm, 1 if MLAT else 0, selected
    altitude ft (nav_altitude_mcp as sent, carried over; None until then)]."""
    t_from, t_to = track_window(m, missed_t)
    rw = runway_of(m[2])
    sign = 1.0 if rw["ends"][0] == m[2] else -1.0
    base = doc.get("timestamp") if isinstance(doc, dict) else None
    tr = doc.get("trace") if isinstance(doc, dict) else None
    if not _isnum(base) or not isinstance(tr, list):
        return None, []
    pts, mcp, t0 = [], None, None
    for p in tr:
        if not isinstance(p, list) or len(p) < 4:
            continue
        dt, lat, lon, alt = p[0], p[1], p[2], p[3]
        if len(p) > 8 and isinstance(p[8], dict) and _isnum(p[8].get("nav_altitude_mcp")):
            mcp = p[8]["nav_altitude_mcp"]
        if not (_isnum(dt) and _isnum(lat) and _isnum(lon)):
            continue
        t = base + dt
        if t < t_from or t > t_to:
            continue
        if alt == "ground":
            h = 0
        elif _isnum(alt):
            h = round(alt + alt_offset)
        else:
            continue
        along, cross = runway_frame(lat, lon, rw)
        gs = p[4] if len(p) > 4 and _isnum(p[4]) else None
        vs = p[7] if len(p) > 7 and _isnum(p[7]) else None
        if t0 is None:
            t0 = int(t)
        pts.append([round(t - t0, 1), round(along * sign, 3), round(cross * sign, 3), h,
                    None if gs is None else round(gs), None if vs is None else round(vs),
                    1 if is_mlat(p) else 0, mcp])
    return t0, pts


def track_record(m, t0, pts, airframes, qnh, ga_arr_t=None):
    """One line of a tracks day file (version 1). ga_arr_t: the departure is
    the climb of a go-around (find_go_arounds) whose arrival was at that time."""
    rw = runway_of(m[2])
    reg, typ = (list(airframes.get(m[3]) or []) + [None, None])[:2]
    return {
        "v": TRK_VERSION, "t": m[0], "kind": m[1], "rwy": m[2], "hex": m[3],
        "flight": m[4] if len(m) > 4 else None, "reg": reg, "type": typ,
        "cat": m[6] if len(m) > 6 else None, "src": move_src(m),
        "landed": bool(m[7]) if len(m) > 7 else None,
        "elev_ft": ELEVATION_FT, "qnh": qnh,
        "frame": {"rwy": m[2], "center": [round(rw["lat"], 6), round(rw["lon"], 6)],
                  "true_track": (rw["true_track"] + (0.0 if rw["ends"][0] == m[2] else 180.0)) % 360.0,
                  "length_m": rw.get("length_m")},
        "t0": t0, "p": pts,
        "ga": None if ga_arr_t is None else {"arr_t": ga_arr_t},
    }


def track_day_file(out_dir, t):
    d = time.gmtime(t)
    return os.path.join(out_dir, f"tracks-{d.tm_year:04d}-{d.tm_mon:02d}-{d.tm_mday:02d}.jsonl")


def append_line(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line.encode("utf-8"))
    finally:
        os.close(fd)


def prune_track_files(out_dir, now, keep_days):
    """Delete day files whose UTC day is more than keep_days before today."""
    removed = []
    try:
        names = os.listdir(out_dir)
    except OSError:
        return removed
    today = calendar.timegm(time.gmtime(now)[:3] + (0, 0, 0))
    for name in names:
        mt = TRK_FILE_RE.match(name)
        if not mt:
            continue
        try:
            day = calendar.timegm((int(mt[1]), int(mt[2]), int(mt[3]), 0, 0, 0))
        except (ValueError, OverflowError):
            continue
        if day < today - keep_days * 86400:
            try:
                os.unlink(os.path.join(out_dir, name))
                removed.append(name)
            except OSError:
                pass
    return removed


TRK_DAYS_FILE = "days.json"


def write_track_days(out_dir, keep_days):
    """tracks/days.json: {"keep_days", "days": the UTC days with a day
    file, oldest first}, for the console's day picker. Written only when
    it changes (a Pi's SD card). Returns True if it was written."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return False
    days = []
    for m in map(TRK_FILE_RE.match, names):
        # a real date only: the picker could not show "2026-13-01"
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= calendar.monthrange(int(m[1]), int(m[2]))[1]:
            days.append(f"{m[1]}-{m[2]}-{m[3]}")
    days.sort()
    text = json.dumps({"keep_days": keep_days, "days": days}, separators=(",", ":")) + "\n"
    path = os.path.join(out_dir, TRK_DAYS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    write_atomic(path, text)
    return True


# ---------- coverage ([tracks] coverage = true) ----------
# Where the receiver loses aircraft, from the saved tracks. Each track is cut
# into pieces of at most COV_STEP_S, each counted in a cell: COV_CELL_KM
# square, north-up from the airport's reference point, COV_CELL_FT high
# above the airport. Only the ADS-B positions are used (MLAT results belong
# to the MLAT networks: personal use, no redistribution). A piece is
#   ADS-B  between two positions less than COV_GAP_S apart,
#   gap    between two positions COV_GAP_S or more apart (on the straight
#          line between them; up to COV_GAP_MAX_S).
# A track without any ADS-B position (an aircraft that sends none) is left out.
# Each cell also counts the tracks that went through it: a fast aircraft
# spends only seconds in a cell, so a time limit would hide the cells far out.
# One summary per UTC day (coverage-YYYY-MM-DD.json, made again when its
# tracks file changes) and their sum over the days kept (coverage.json, at
# most every COV_EVERY_S, with coverage.kml and coverage-low.kml for a map),
# all in the tracks directory. No receiver position
# is read or written, but the picture shows where the receiver is.
COV_VERSION = 3
COV_CELL_KM = 2.0
COV_CELL_FT = 1000
COV_GAP_S = 60
COV_GAP_MAX_S = 600
COV_STEP_S = 5
COV_MIN_TRACKS = 3       # cells fewer tracks went through are left out
COV_EVERY_S = 3600
COV_DAYS_PER_RUN = 3     # day summaries made per run: the first runs catch up a few days at a time
COV_FILE = "coverage.json"
# The same as 2D polygons for a map (tar1090: add_kml_overlay in config.js):
# every height, and below COV_LOW_FT. A column of cells is summed; drawn from
# COV_KML_MIN lost, more opaque at each of COV_KML_LEVELS.
COV_KML = (("coverage.kml", None), ("coverage-low.kml", 5000))
COV_KML_MIN = 0.15
COV_KML_LEVELS = (0.15, 0.3, 0.5, 0.75)
COV_DAY_RE = re.compile(r"^coverage-(\d{4})-(\d{2})-(\d{2})\.json$")


def cov_params():
    """What a summary was made with; another value makes it again."""
    return {"v": COV_VERSION, "cell_km": COV_CELL_KM, "cell_ft": COV_CELL_FT, "gap_s": COV_GAP_S,
            "gap_max_s": COV_GAP_MAX_S, "step_s": COV_STEP_S,
            "arp": [ARP_LAT, ARP_LON]}


def frame_to_en(a, c, frame):
    """(along, cross) km in a track's runway frame -> (east, north) km from
    the airport's reference point (flat earth, as the console's reframe)."""
    t = math.radians(frame["true_track"])
    x = a * math.sin(t) + c * math.cos(t)
    y = a * math.cos(t) - c * math.sin(t)
    lat, lon = frame["center"]
    x += (lon - ARP_LON) * KM_PER_DEG * math.cos(math.radians((lat + ARP_LAT) / 2))
    y += (lat - ARP_LAT) * KM_PER_DEG
    return x, y


def coverage_of_track(rec, cells):
    """Add one saved track (a tracks day file record) to cells:
    {(i east, j north, k height): [ADS-B s, gap s, tracks]}; its ADS-B
    positions only."""
    fr = rec.get("frame") if isinstance(rec, dict) else None
    pts = rec.get("p") if isinstance(rec, dict) else None
    if not isinstance(fr, dict) or not isinstance(pts, list) or not _isnum(fr.get("true_track")):
        return
    ctr = fr.get("center")
    if not isinstance(ctr, list) or len(ctr) != 2 or not all(_isnum(v) for v in ctr):
        return
    ps = []
    for p in pts:
        if not isinstance(p, list) or len(p) < 7 or not all(_isnum(v) for v in p[:4]):
            continue
        if p[6] == 1:
            continue
        e, n = frame_to_en(p[1], p[2], fr)
        ps.append((p[0], e, n, max(0.0, p[3])))
    # an aircraft without ADS-B (MLAT only all the way) says nothing about
    # the receiver: no positions, nothing added
    ps.sort(key=lambda x: x[0])
    seen = set()
    for p, q in zip(ps, ps[1:]):
        dt = q[0] - p[0]
        if dt <= 0 or dt > COV_GAP_MAX_S:
            continue
        kind = 1 if dt >= COV_GAP_S else 0
        steps = max(1, math.ceil(dt / COV_STEP_S))
        w = dt / steps
        for s in range(steps):
            f = (s + 0.5) / steps
            key = (math.floor((p[1] + (q[1] - p[1]) * f) / COV_CELL_KM),
                   math.floor((p[2] + (q[2] - p[2]) * f) / COV_CELL_KM),
                   math.floor((p[3] + (q[3] - p[3]) * f) / COV_CELL_FT))
            c = cells.setdefault(key, [0.0, 0.0, 0])
            c[kind] += w
            if key not in seen:
                seen.add(key)
                c[2] += 1


def coverage_of_day(path):
    """cells of one tracks day file (bad lines skipped)."""
    cells = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            coverage_of_track(rec, cells)
    return cells


def _cov_rows(cells, min_tracks=0):
    return [[i, j, k, round(a, 1), round(g, 1), int(n)]
            for (i, j, k), (a, g, n) in sorted(cells.items()) if n >= min_tracks]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def update_coverage(out_dir, now, force=False):
    """Make the day summaries that are missing or out of date (at most
    COV_DAYS_PER_RUN per run, newest day first) and, at most every
    COV_EVERY_S (at once while days are missing), coverage.json: the sum over
    every tracks day file there, cells with at least COV_MIN_TRACKS only:
    {"v", "t", "params", "days": [first, last], "n_days", "complete",
     "cells": [[i, j, k, adsb_s, gap_s, tracks], ...]}
    (cell i east, j north from the reference point; k height band above
    the airport). Returns True if coverage.json was written. No out_dir yet
    (a new installation before its first track is saved): nothing to sum."""
    if not os.path.isdir(out_dir):
        return False
    params = cov_params()
    out = os.path.join(out_dir, COV_FILE)
    old = _read_json(out)
    if (not force and isinstance(old, dict) and old.get("params") == params and old.get("complete")
            and _isnum(old.get("t")) and 0 <= now - old["t"] < COV_EVERY_S):
        return False
    names = set(os.listdir(out_dir))
    days = sorted((f"{m[1]}-{m[2]}-{m[3]}" for m in map(TRK_FILE_RE.match, names) if m), reverse=True)
    for name in names:
        m = COV_DAY_RE.match(name)
        if m and f"tracks-{m[1]}-{m[2]}-{m[3]}.jsonl" not in names:
            try:
                os.unlink(os.path.join(out_dir, name))
            except OSError:
                pass
    total, used, made = {}, [], 0
    for day in days:
        src = os.path.join(out_dir, f"tracks-{day}.jsonl")
        dst = os.path.join(out_dir, f"coverage-{day}.json")
        try:
            st = os.stat(src)
        except OSError:
            continue
        sig = [st.st_size, int(st.st_mtime)]
        doc = _read_json(dst)
        if isinstance(doc, dict) and doc.get("params") == params and doc.get("src") == sig \
                and isinstance(doc.get("cells"), list):
            rows = doc["cells"]
        elif made < COV_DAYS_PER_RUN:
            made += 1
            try:
                rows = _cov_rows(coverage_of_day(src))
            except OSError:
                continue
            write_atomic(dst, json.dumps({"day": day, "params": params, "src": sig, "cells": rows},
                                         separators=(",", ":")))
        else:
            continue
        used.append(day)
        for r in rows:
            if isinstance(r, list) and len(r) == 6 and all(_isnum(v) for v in r):
                acc = total.setdefault((int(r[0]), int(r[1]), int(r[2])), [0.0, 0.0, 0])
                for x in range(3):
                    acc[x] += r[3 + x]
    doc = {"v": COV_VERSION, "t": now, "params": params,
           "days": [min(used), max(used)] if used else None, "n_days": len(used),
           "complete": len(used) == len(days), "cells": _cov_rows(total, COV_MIN_TRACKS)}
    write_atomic(out, json.dumps(doc, separators=(",", ":")))
    for name, max_ft in COV_KML:
        write_atomic(os.path.join(out_dir, name), coverage_kml(doc["cells"], max_ft))
    return True


def coverage_kml(cells, max_ft=None):
    """KML text: one square per column of cells (rows of coverage.json,
    bands below max_ft) whose lost share (gap over all time) is
    COV_KML_MIN or more."""
    cols = {}
    for i, j, k, a, g, _n in cells:
        if max_ft is not None and k * COV_CELL_FT >= max_ft:
            continue
        c = cols.setdefault((i, j), [0.0, 0.0])
        c[0] += a
        c[1] += g
    kx = KM_PER_DEG * math.cos(math.radians(ARP_LAT))

    def ll(e, n):
        return f"{ARP_LON + e / kx:.5f},{ARP_LAT + n / KM_PER_DEG:.5f}"

    alpha = ("30", "50", "78", "a0")
    styles = "".join(
        f'<Style id="g{lv}"><LineStyle><width>0</width></LineStyle>'
        f'<PolyStyle><color>{alpha[lv]}727bff</color><outline>0</outline></PolyStyle></Style>'
        for lv in range(len(COV_KML_LEVELS)))
    marks = []
    for (i, j), (a, g) in sorted(cols.items()):
        tot = a + g
        if tot <= 0 or g / tot < COV_KML_MIN:
            continue
        lost = g / tot
        lv = sum(1 for x in COV_KML_LEVELS[1:] if lost >= x)
        e0, n0, e1, n1 = i * COV_CELL_KM, j * COV_CELL_KM, (i + 1) * COV_CELL_KM, (j + 1) * COV_CELL_KM
        ring = " ".join(ll(e, n) for e, n in ((e0, n0), (e1, n0), (e1, n1), (e0, n1), (e0, n0)))
        marks.append(f'<Placemark><description>lost {lost:.0%}</description>'
                     f'<styleUrl>#g{lv}</styleUrl>'
                     f'<Polygon><outerBoundaryIs><LinearRing><coordinates>{ring}</coordinates>'
                     f'</LinearRing></outerBoundaryIs></Polygon></Placemark>')
    name = "lost" + ("" if max_ft is None else f" below {max_ft} ft")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            f'<name>toganomon coverage: {name}</name>{styles}{"".join(marks)}</Document></kml>\n')


def remove_coverage(out_dir):
    """Coverage off: delete what update_coverage wrote, so the console
    shows no coverage."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return
    for name in names:
        if name == COV_FILE or COV_DAY_RE.match(name) or name in dict(COV_KML):
            try:
                os.unlink(os.path.join(out_dir, name))
            except OSError:
                pass


def finals_track_marks(state):
    """The go-arounds save_tracks marks the tracks with, in the 0.12 form
    ({hex, t, arr_t, missed}): from the state's finals (1.0) a go-around
    through the gate at the time of its climb's gate pass (the departure
    inside its final), one given up before it (missed) at its own time;
    without finals, state["go_arounds"]."""
    rows = state.get("finals")
    if not isinstance(rows, list):
        return state.get("go_arounds", [])
    import finals
    deps = [m for m in state.get("movements", []) if isinstance(m, list) and len(m) >= 4 and m[1] == "dep"
            and _isnum(m[0])]
    out = []
    for r in rows:
        if not (isinstance(r, dict) and r.get("outcome") in finals.GA_KINDS and _isnum(r.get("t"))):
            continue
        if not _isnum(r.get("gate_t")):
            out.append({"hex": r["hex"], "t": r["t"], "arr_t": None, "missed": True})
            continue
        a, b = r.get("start", r["t"]), r.get("release", r["t"])
        climb = next((m for m in deps if m[3] == r["hex"] and _isnum(a) and _isnum(b) and a <= m[0] <= b), None)
        if climb is not None:
            out.append({"hex": r["hex"], "t": climb[0], "arr_t": r["gate_t"], "missed": None})
    return out


def save_tracks(state, now, out_dir, qnh=None, loader=None, recent_loader=None):
    """Append the track of each movement whose window has ended to its day
    file once it is complete: trace_full covers the window, or the aircraft
    has not been received for TRK_LOST_S and trace_full with trace_recent
    (lost_trace) reaches its last position, or TRK_GIVE_UP_S has passed
    (what there is). Returns (saved,
    dropped) keys (dropped: no point in the window). state["tracks_done"]
    (key -> movement time) remembers what is done for WINDOW_S. The climb of
    a go-around (finals_track_marks) is marked with its arrival's time."""
    loader = loader or (lambda hx: load_trace(trace_path(hx, "full")))
    recent_loader = recent_loader or (lambda hx: load_trace(trace_path(hx, "recent")))
    done = state.get("tracks_done")
    if not isinstance(done, dict):
        done = state["tracks_done"] = {}
    alt_offset = qnh_offset_ft(qnh) - ELEVATION_FT
    airframes = state.get("airframes") if isinstance(state.get("airframes"), dict) else {}
    heard = state.get("aircraft") if isinstance(state.get("aircraft"), dict) else {}
    gas = finals_track_marks(state)
    ga_climbs = {}
    for g in gas:
        if isinstance(g, dict) and _isnum(g.get("t")) and _isnum(g.get("arr_t")) and not g.get("missed"):
            ga_climbs[(g.get("hex"), int(g["t"]))] = g["arr_t"]
    saved, dropped, docs = [], [], {}
    for m in state.get("movements", []):
        if not (isinstance(m, list) and len(m) >= 4 and _isnum(m[0]) and m[1] in ("arr", "dep")
                and isinstance(m[3], str) and m[3] and any(m[2] in rw["ends"] for rw in RUNWAYS)):
            continue
        key = track_key(m)
        if key in done:
            continue
        t_to = track_window(m)[1]
        if now < t_to:
            continue
        if m[3] not in docs:
            docs[m[3]] = loader(m[3])
        doc = docs[m[3]]
        end = trace_end(doc)
        if (end is None or end < t_to) and now < t_to + TRK_GIVE_UP_S:
            last = heard[m[3]].get("p") if isinstance(heard.get(m[3]), dict) else None
            if not (_isnum(last) and now - last >= TRK_LOST_S):
                continue
            joined = lost_trace(doc, recent_loader(m[3]))
            j_end = trace_end(joined) if joined else None
            if j_end is None or j_end < last - TRK_END_SLACK_S:
                continue
            doc = joined
        missed_t = missed_before(gas, m[3], m[0]) if m[1] == "arr" else None
        t0, pts = cut_track(doc, m, alt_offset, missed_t) if doc else (None, [])
        if pts:
            ga = ga_climbs.get((m[3], int(m[0]))) if m[1] == "dep" else None
            append_line(track_day_file(out_dir, m[0]), track_record(m, t0, pts, airframes, qnh, ga))
            saved.append(key)
        else:
            dropped.append(key)
        done[key] = m[0]
    for k in [k for k, t in done.items() if not _isnum(t) or t < now - 2 * WINDOW_S]:
        del done[k]
    return saved, dropped


# ---------- daily statistics ([stats]) ----------
# One file per UTC day for the console's STATS page: the movements counted
# in STATS_BIN_S bins by runway, by airline, and the go-arounds of the day.

STATS_VERSION = 1
STATS_BIN_S = 300
STATS_FILE_RE = re.compile(r"^stats-(\d{4})-(\d{2})-(\d{2})\.json$")
STATS_DAYS_FILE = "days.json"
# an airline's ICAO callsign: three letters, then the flight number
AIRLINE_CALLSIGN_RE = re.compile(r"^([A-Z]{3})[0-9][0-9A-Z]{0,4}$")


def airline_of(flight):
    """The airline of a callsign: its first three letters ("ANA" of
    "ANA247"); "?" for no callsign, "*" for one that is not an airline's
    (a registration as "JA123A")."""
    f = (flight or "").strip().upper()
    if not f or f == "-":
        return "?"
    m = AIRLINE_CALLSIGN_RE.match(f)
    return m[1] if m else "*"


def stats_day(t):
    """"YYYY-MM-DD", the UTC day of an epoch."""
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def stats_new(day, types=False, catch=False):
    """An empty day file for "YYYY-MM-DD"; with types (aircraft_db is set)
    it counts the aircraft types too. A file started without them never
    gets them: a day counted by type from its middle would mislead. With
    catch (a live run) it also has "catch", the aircraft caught that
    day, and "seen", the aircraft heard (update_stats_catch); the same
    holds for those."""
    y, m, d = (int(x) for x in day.split("-"))
    doc = {"v": STATS_VERSION, "icao": ICAO, "day": day, "t0": calendar.timegm((y, m, d, 0, 0, 0)),
           "bin_s": STATS_BIN_S, "last_run": None, "written": [None] * 24,
           "counts": {"adsb": {}, "mlat": {}}, "airlines": {}, "go_arounds": []}
    if types:
        doc["types"] = {}
    if catch:
        doc["catch"] = []
        doc["seen"] = {"n": 0, "airlines": {}, "types": {}}
    return doc


def stats_stamp(doc, t, stamp):
    """Note in written that the UTC hour of t got something at stamp (a run's
    time): a page tells when a part of the day was last written from it."""
    if stamp is None:
        return
    h = int((t - doc["t0"]) // 3600)
    w = doc.get("written")
    if not isinstance(w, list) or len(w) != 24:
        w = doc["written"] = [None] * 24
    if 0 <= h < 24:
        w[h] = stamp


def _stats_row(table, key, i, kind, src):
    """Count one movement in table[key]: the row of bin i [bin, arr, dep,
    arr MLAT, dep MLAT] (bins with none have no row)."""
    rows = table.setdefault(key, [])
    row = next((r for r in reversed(rows) if r[0] == i), None)
    if row is None:
        row = [i, 0, 0, 0, 0]
        rows.append(row)
        rows.sort(key=lambda r: r[0])
    row[(1 if kind == "arr" else 2) + (2 if src == "mlat" else 0)] += 1


def stats_add_movement(doc, t, kind, rwy, flight, src, stamp=None, typ=None):
    """Count one movement in its day file: its bin, under its source,
    kind and runway; under its airline, the row of its bin [bin, arr, dep,
    arr MLAT, dep MLAT] (bins with none have no row), so a page can sum
    the airlines of any part of the day (a day in another time zone); and
    the same under its aircraft type (typ, "?" when unknown) in a file that
    counts types."""
    if kind not in ("arr", "dep") or not rwy:
        return
    i = int((t - doc["t0"]) // doc["bin_s"])
    n = 86400 // doc["bin_s"]
    if not 0 <= i < n:
        return
    src = "mlat" if src == "mlat" else "adsb"
    bins = doc["counts"].setdefault(src, {}).setdefault(kind, {}).setdefault(str(rwy), [0] * n)
    bins[i] += 1
    _stats_row(doc["airlines"], airline_of(flight), i, kind, src)
    if isinstance(doc.get("types"), dict):
        _stats_row(doc["types"], typ or "?", i, kind, src)
    stats_stamp(doc, t, stamp)


def aircraft_types(db_dir):
    """hex -> ICAO type designator (or None) from the tar1090-db directory,
    each file read once; None when there is no aircraft_db (no types)."""
    if not db_dir:
        return None
    cache = {}

    def type_of(hx):
        info = aircraft_info(hx, db_dir, cache) if hx else None
        typ = info and info.get("type")
        return typ.strip().upper() if isinstance(typ, str) and typ.strip() else None
    return type_of


def stats_add_go_around(doc, ga, stamp=None):
    """Add a go-around ({t, hex, flight, rwy}) unless the day has it (the
    same aircraft within a minute). True if added."""
    t, hx = ga.get("t"), ga.get("hex")
    if not _isnum(t) or not hx:
        return False
    if any(g["hex"] == hx and abs(g["t"] - t) < 60 for g in doc["go_arounds"]):
        return False
    doc["go_arounds"].append({"t": round(t, 1), "hex": hx, "flight": ga.get("flight") or None,
                              "rwy": ga.get("rwy")})
    doc["go_arounds"].sort(key=lambda g: g["t"])
    stats_stamp(doc, t, stamp)
    return True


def stats_read(path):
    """A day file, or None if there is none or it is not one."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("v") != STATS_VERSION or not isinstance(doc.get("counts"), dict):
        return None
    return doc


def stats_path(out_dir, day):
    return os.path.join(out_dir, f"stats-{day}.json")


def stats_moves(new, new_passes, events):
    """The movements to count this run (1.0): the landings the finals
    decided (new: their new records), at their gate time as a gate pass
    would count them, and of the new gate passes the departures no final
    owns and the MLAT ones (as in events). A go-around is counted once, as
    a go-around (update_stats' gas), not as an arrival and a departure."""
    out = [[r.get("gate_t") if _isnum(r.get("gate_t")) else r["t"], "arr", r["rwy"], r["hex"], r.get("flight"),
            r.get("gs"), r.get("category"), None, "adsb"]
           for r in new if r.get("outcome") == "landed"]
    shown = {(e["hex"], e["kind"], round(e["t"], 1)) for e in events if e["kind"] in ("arr", "dep")
             and (e["kind"] == "dep" or e.get("src") == "mlat")}
    out += [m for m in new_passes if (m[3], m[1], round(m[0], 1)) in shown]
    return sorted(out, key=lambda m: m[0])


def update_stats(out_dir, moves, gas, now, rebuilt=False, type_of=None, logged=None):
    """Add the new movements (movements-list entries) and go-arounds to
    their day files and stamp the files written with last_run = now.
    rebuilt: a rebuilt state, whose movements are all "new". With logged
    (logged_index of the movements log before this run) one already in
    the log is not added again, so one detected late, after the last run
    before the state was lost, still counts. Without it only those after
    the day file's last_run are added (a file without one gets them all).
    type_of (aircraft_types): a new day file counts the types.
    Returns the days written."""
    by_day = {}
    for m in moves:
        by_day.setdefault(stats_day(m[0]), [[], []])[0].append(m)
    for g in gas:
        if _isnum(g.get("t")):
            by_day.setdefault(stats_day(g["t"]), [[], []])[1].append(g)
    written = []
    for day, (ms, gs) in sorted(by_day.items()):
        path = stats_path(out_dir, day)
        doc = stats_read(path) or stats_new(day, types=type_of is not None, catch=True)
        after = doc.get("last_run") if rebuilt and logged is None else None
        changed = False
        for m in sorted(ms, key=lambda m: m[0]):
            if _isnum(after) and m[0] <= after:
                continue
            if rebuilt and logged is not None and logged_has(logged, m[0], m[1], m[3]):
                continue
            typ = type_of(m[3]) if type_of and len(m) > 3 else None
            stats_add_movement(doc, m[0], m[1], m[2], m[4] if len(m) > 4 else None, move_src(m), now, typ)
            changed = True
        for g in gs:
            changed = stats_add_go_around(doc, g, now) or changed
        if changed:
            doc["last_run"] = now
            write_atomic(path, json.dumps(doc, separators=(",", ":")))
            written.append(day)
    return written


def stats_days(out_dir):
    """The real days ("YYYY-MM-DD") with a day file in out_dir, oldest first."""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return []
    days = []
    for m in map(STATS_FILE_RE.match, names):
        if m and 1 <= int(m[2]) <= 12 and 1 <= int(m[3]) <= calendar.monthrange(int(m[1]), int(m[2]))[1]:
            days.append(f"{m[1]}-{m[2]}-{m[3]}")
    return sorted(days)


def prune_stats(out_dir, now, keep_days):
    """Delete the day files more than keep_days before today (UTC); 0
    keeps them all. Returns the names removed."""
    if keep_days <= 0:
        return []
    cut = stats_day(calendar.timegm(time.gmtime(now)[:3] + (0, 0, 0)) - keep_days * 86400)
    removed = []
    for day in stats_days(out_dir):
        if day < cut:
            try:
                os.unlink(stats_path(out_dir, day))
                removed.append(f"stats-{day}.json")
            except OSError:
                pass
    return removed


def write_stats_days(out_dir, keep_days):
    """stats/days.json: {"keep_days", "bin_s", "days"}; written only when it
    changes. True if written."""
    text = json.dumps({"keep_days": keep_days, "bin_s": STATS_BIN_S, "days": stats_days(out_dir)},
                      separators=(",", ":")) + "\n"
    path = os.path.join(out_dir, STATS_DAYS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    write_atomic(path, text)
    return True


def parse_movement_line(line):
    """One movements log line (movement_lines) -> (t, kind, rwy, hex,
    flight, src), or None for a line that is not one."""
    f = line.rstrip("\n").split("\t")
    if len(f) < 7:
        return None
    try:
        t = calendar.timegm(time.strptime(f[0], "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return None
    if f[1] not in ("arr", "dep"):
        return None
    return (t, f[1], f[2], f[3], None if f[4] == "-" else f[4], "mlat" if len(f) > 7 and f[7] == "mlat" else "adsb")


# A movement rebuilt from the traces may not have the time the live run
# gave it: the same aircraft and kind this close is the same movement.
LOG_MATCH_S = CANDIDATE_KEEP_S


def logged_index(lines, since=None):
    """{(hex, kind): [times]} of the movements log lines (from since on)."""
    idx = {}
    for line in lines:
        mv = parse_movement_line(line)
        if mv is not None and (since is None or mv[0] >= since):
            idx.setdefault((mv[3], mv[1]), []).append(mv[0])
    return idx


def logged_has(idx, t, kind, hx):
    """True if idx (logged_index) has this movement (LOG_MATCH_S)."""
    return any(abs(u - t) <= LOG_MATCH_S for u in idx.get((hx, kind), ()))


def read_logged(path, since):
    """logged_index of the movements log at path, or None if it cannot be
    read (a missing log too: the day files may still have its movements)."""
    try:
        with open(path, encoding="utf-8") as f:
            return logged_index(f, since)
    except OSError:
        return None


# ---------- the catch: aircraft out of the ordinary ----------
# What is caught, and why (catch_reasons), for the aircraft heard with an
# ADS-B position: MLAT and aircraft without a position are never judged.
#   MIL       the aircraft database flags it as military
#   HELI      ADS-B emitter category A7 (rotorcraft)
#   TYPO      a callsign that looks mistyped: one letter too many in a
#             usual airline's callsign (ANAA1142 for ANA1142), or that
#             airline's three letters without a number (IBX)
#   CALLSIGN  any other callsign that is not an airline's ICAO callsign
#             (three letters, then the number), unless [catch] ignore has
#             its beginning
# A missing callsign (blank, only "@" or only "0") is never a reason.
CATCH_REASONS = ("MIL", "HELI", "TYPO", "CALLSIGN")
CATCH_KEEP_S = 86400              # a caught aircraft is listed this long after it was last caught
CATCH_HELI_CATEGORY = "A7"
CATCH_KNOWN_DAYS = 3              # an airline in this many day files is a usual one (TYPO)


def catch_callsign(flight):
    """The callsign, upper-cased, without spaces; None for none or a blank
    one (only "@" or only "0")."""
    f = flight.strip().upper() if isinstance(flight, str) else ""
    if not f or set(f) <= {"@"} or set(f) <= {"0"}:
        return None
    return f


def catch_ignored(cs, ignore):
    """True when cs begins with one of ignore followed by a digit (or ends
    there): "JL" ignores JL3550, not JLX123."""
    return any(cs.startswith(p) and (len(cs) == len(p) or cs[len(p)].isdigit()) for p in ignore)


def catch_typo(cs, known):
    """Whether cs (not an airline's callsign) looks mistyped, and what it
    was probably meant to be: (True, "ANA1142") for ANAA1142, (True, None)
    for a usual airline's three letters alone (IBX), (False, None) else.
    known: the usual airlines (three letters)."""
    if len(cs) == 3 and cs in known:
        return True, None
    for i in range(len(cs)):
        d = cs[:i] + cs[i + 1:]
        m = AIRLINE_CALLSIGN_RE.match(d)
        if m and m[1] in known:
            return True, d
    return False, None


def catch_adsb(a):
    """True for an aircraft.json entry with an ADS-B position (not MLAT)."""
    return _isnum(a.get("lat")) and _isnum(a.get("lon")) and a.get("type") != "mlat"


def catch_reasons(a, info, ignore=(), known=()):
    """Why an aircraft.json entry is caught: (reasons in CATCH_REASONS
    order, the TYPO's probable callsign or None). info: aircraft_db_info
    or None. Nothing for one without an ADS-B position."""
    if not catch_adsb(a):
        return [], None
    reasons, fix = [], None
    if info and info.get("mil"):
        reasons.append("MIL")
    if a.get("category") == CATCH_HELI_CATEGORY:
        reasons.append("HELI")
    cs = catch_callsign(a.get("flight"))
    if cs and not AIRLINE_CALLSIGN_RE.match(cs) and not catch_ignored(cs, ignore):
        typo, fix = catch_typo(cs, known)
        reasons.append("TYPO" if typo else "CALLSIGN")
    return reasons, fix


def aircraft_db_lookup(db_dir):
    """hex -> aircraft_db_info (None without one), each file read once; a
    function that always gives None when there is no aircraft_db."""
    if not db_dir:
        return lambda hx: None
    cache = {}

    def info_of(hx):
        if not isinstance(hx, str) or not HEX_RE.fullmatch(hx.lower()) or hx.startswith("~"):
            return None
        return aircraft_db_info(hx, db_dir, cache)
    return info_of


def catch_known_airlines(out_dir):
    """The usual airlines: those in the day files (movements' airlines or
    the aircraft seen) on CATCH_KNOWN_DAYS days or more."""
    days = {}
    for day in stats_days(out_dir) if out_dir else []:
        doc = stats_read(stats_path(out_dir, day))
        if doc is None:
            continue
        names = set(doc.get("airlines") or {})
        seen = doc.get("seen")
        if isinstance(seen, dict) and isinstance(seen.get("airlines"), dict):
            names |= set(seen["airlines"])
        for a in names:
            if isinstance(a, str) and len(a) == 3 and a.isalpha():
                days[a] = days.get(a, 0) + 1
    return {a for a, n in days.items() if n >= CATCH_KNOWN_DAYS}


def catch_known(state, now, out_dir):
    """catch_known_airlines, worked out once a day (kept in the state)."""
    st = state.setdefault("catch", {})
    k = st.get("known")
    day = stats_day(now)
    if not isinstance(k, dict) or k.get("day") != day or not isinstance(k.get("airlines"), list):
        k = st["known"] = {"day": day, "airlines": sorted(catch_known_airlines(out_dir))}
    return set(k["airlines"])


def update_catch(state, snapshot, now, info_of, known=(), ignore=(), chime=("MIL",)):
    """Judge every aircraft in the snapshot (catch_reasons). Returns (catch.json
    document, the aircraft seen for the first time today [(airline, type)],
    the caught entries updated now).

    catch.json: {"now", "keep_s", "chime" (the reasons to chime for), "aircraft": {hex: {"r", "t", "reasons", "fix"}}
    (registration and type from the database, the reasons the aircraft is
    caught now; only what there is), "caught": [...]}: each aircraft caught
    within CATCH_KEEP_S, last caught first: {hex, t0, t1 (first and last caught),
    flight, reg, type, reasons (every one it was caught for), fix, alt_max}.
    No positions. state["catch"] keeps the caught ones and today's heard."""
    st = state.setdefault("catch", {})
    caught = st.get("caught")
    if not isinstance(caught, dict):
        caught = st["caught"] = {}
    day = stats_day(now)
    seen = st.get("seen")
    if not isinstance(seen, dict) or seen.get("day") != day or not isinstance(seen.get("hex"), list):
        seen = st["seen"] = {"day": day, "hex": []}
    heard = set(seen["hex"])
    aircraft, new_seen, touched = {}, [], []
    for a in snapshot.get("aircraft", []):
        hx = a.get("hex") if isinstance(a, dict) else None
        if not isinstance(hx, str) or not hx:
            continue
        hx = hx.lower()
        info = info_of(hx)
        reasons, fix = catch_reasons(a, info, ignore, known)
        cs = catch_callsign(a.get("flight"))
        if catch_adsb(a) and cs and hx not in heard:
            heard.add(hx)
            seen["hex"].append(hx)
            new_seen.append((airline_of(cs), (info or {}).get("type")))
        entry = {}
        if info and info.get("reg"):
            entry["r"] = info["reg"]
        if info and info.get("type"):
            entry["t"] = info["type"]
        if reasons:
            entry["reasons"] = reasons
            if fix:
                entry["fix"] = fix
            c = caught.get(hx)
            if not isinstance(c, dict) or now - c.get("t1", 0) > CATCH_KEEP_S:
                c = caught[hx] = {"hex": hx, "t0": round(now, 1), "reasons": []}
            c["t1"] = round(now, 1)
            had = set(c.get("reasons") or [])
            c["reasons"] = [r for r in CATCH_REASONS if r in had or r in reasons]
            if cs:
                c["flight"] = cs
            if fix:
                c["fix"] = fix
            if info:
                c["reg"], c["type"] = info.get("reg"), info.get("type")
            alt = a.get("alt_baro")
            if _isnum(alt):
                c["alt_max"] = max(alt, c["alt_max"]) if _isnum(c.get("alt_max")) else alt
            touched.append(c)
        if entry:
            aircraft[hx] = entry
    for hx in [h for h, c in caught.items() if not isinstance(c, dict) or now - c.get("t1", 0) > CATCH_KEEP_S]:
        del caught[hx]
    doc = {"now": now, "keep_s": CATCH_KEEP_S, "chime": list(chime), "aircraft": aircraft,
           "caught": sorted(caught.values(), key=lambda c: (c["t1"], c["t0"]), reverse=True)}
    return doc, new_seen, touched


def stats_add_catch(doc, touched, new_seen):
    """Add to a day file what was caught (one entry per aircraft, its
    times within the day) and the aircraft seen; only in a file that has
    "catch" and "seen" (stats_new). True if anything changed."""
    changed = False
    seen = doc.get("seen")
    if isinstance(seen, dict) and new_seen:
        for airline, typ in new_seen:
            seen["n"] = seen.get("n", 0) + 1
            seen.setdefault("airlines", {})
            seen["airlines"][airline] = seen["airlines"].get(airline, 0) + 1
            seen.setdefault("types", {})
            seen["types"][typ or "?"] = seen["types"].get(typ or "?", 0) + 1
        changed = True
    got = doc.get("catch")
    if isinstance(got, list):
        for c in touched:
            e = next((x for x in got if x.get("hex") == c["hex"]), None)
            if e is None:
                e = {"hex": c["hex"], "t0": max(c["t0"], doc["t0"])}
                got.append(e)
            e["t1"] = c["t1"]
            for k in ("flight", "reg", "type", "fix", "alt_max"):
                if c.get(k) is not None:
                    e[k] = c[k]
            had = set(e.get("reasons") or [])
            e["reasons"] = [r for r in CATCH_REASONS if r in had or r in c["reasons"]]
            changed = True
        got.sort(key=lambda x: x["t0"])
    return changed


def update_stats_catch(out_dir, now, touched, new_seen, types=False):
    """stats_add_catch to today's day file (made if there is none, counting
    the types with types). last_run is left alone: it tells how far the
    movements are counted. True if the file was written."""
    if not touched and not new_seen:
        return False
    day = stats_day(now)
    path = stats_path(out_dir, day)
    doc = stats_read(path) or stats_new(day, types=types, catch=True)
    if not stats_add_catch(doc, touched, new_seen):
        return False
    write_atomic(path, json.dumps(doc, separators=(",", ":")))
    return True


def stats_from_log(lines, history, stamp=None, type_of=None):
    """Day files built from the movements log lines and the go-around
    history (on the days the log has): {day: doc}, last_run unset; the
    hours with something written at stamp. type_of (aircraft_types): the
    files count the types too (as the database has them now). The 24
    hours a rebuilt state logs again are counted once."""
    docs = {}
    seen = {}
    for line in lines:
        mv = parse_movement_line(line)
        if mv is None:
            continue
        t, kind, rwy, hx, flight, src = mv
        if logged_has(seen, t, kind, hx):
            continue
        seen.setdefault((hx, kind), []).append(t)
        day = stats_day(t)
        doc = docs.get(day) or docs.setdefault(day, stats_new(day, types=type_of is not None))
        stats_add_movement(doc, t, kind, rwy, flight, src, stamp, type_of(hx) if type_of else None)
    # go-arounds only on days the log has: a day before it would show
    # go-arounds without the arrivals they are counted against
    for g in history or []:
        if isinstance(g, dict) and _isnum(g.get("t")) and stats_day(g["t"]) in docs:
            stats_add_go_around(docs[stats_day(g["t"])], g, stamp)
    return docs


def stats_backfill(force, now=None):
    """--stats-backfill: day files from the movements log and the go-around
    history; a day that has one is left alone unless force. Run under the
    run lock, so no run adds to a file being written. Each file written
    gets last_run = now: the next run adds only what is new after it."""
    now = time.time() if now is None else now
    if not STATS_DIR:
        print("[paths] stats is off", file=sys.stderr)
        return 2
    if not MOVES_LOG:
        print("[paths] movements_log is not set: there is nothing to build the statistics from", file=sys.stderr)
        return 2
    try:
        with open(MOVES_LOG, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as e:
        print(f"cannot read {MOVES_LOG}: {e}", file=sys.stderr)
        return 1
    history = load_history(GA_HISTORY)
    if history is None:
        print(f"cannot read {GA_HISTORY}", file=sys.stderr)
        return 1
    docs = stats_from_log(lines, history, now, aircraft_types(AIRCRAFT_DB))
    have = set(stats_days(STATS_DIR))
    wrote = kept = 0
    for day, doc in sorted(docs.items()):
        if day in have and not force:
            kept += 1
            continue
        # what the movements log cannot give again: the catch and the aircraft seen
        old = stats_read(stats_path(STATS_DIR, day)) if day in have else None
        for k in ("catch", "seen"):
            if old is not None and k in old:
                doc[k] = old[k]
        doc["last_run"] = now
        write_atomic(stats_path(STATS_DIR, day), json.dumps(doc, separators=(",", ":")))
        wrote += 1
    removed = prune_stats(STATS_DIR, now, STATS_KEEP_DAYS)
    write_stats_days(STATS_DIR, STATS_KEEP_DAYS)
    print(f"{STATS_DIR}: {wrote} day(s) written, {kept} kept (there already; --force replaces them), "
          f"{len(removed)} older than keep_days removed")
    return 0


def summary(state, now):
    cutoff = now - WINDOW_S
    ac = state["aircraft"].values()
    moves = counted_movements(state, cutoff)
    # the counts are ADS-B only; MLAT ones apart
    mlat = [m for m in moves if move_src(m) == "mlat"]
    moves = [m for m in moves if move_src(m) != "mlat"]
    gas = sorted((g for g in state.get("go_arounds", []) if g["t"] >= cutoff), key=lambda g: g["t"])
    return {
        "now": now,
        "window_s": WINDOW_S,
        "total": len(ac),
        "with_pos": sum(1 for e in ac if e["p"] is not None and e["p"] >= cutoff),
        "started": state["started"],
        "arrivals": sum(1 for m in moves if m[1] == "arr"),
        "departures": sum(1 for m in moves if m[1] == "dep"),
        "arrivals_mlat": sum(1 for m in mlat if m[1] == "arr"),
        "departures_mlat": sum(1 for m in mlat if m[1] == "dep"),
        "runway": moves[-1][2] if moves else None,
        "runway_t": moves[-1][0] if moves else None,
        "runways": runways_in_use(moves, now),
        "go_arounds": len(gas),
        "last_go_around": {"t": gas[-1]["t"], "flight": gas[-1]["flight"]} if gas else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Airport movements and probable go-arounds from readsb traces.")
    ap.add_argument("-c", "--config", default=DEFAULT_CONFIG, help=f"TOML configuration (default {DEFAULT_CONFIG})")
    ap.add_argument("--check-runways", action="store_true",
                    help="compare the configured runways with the traffic in trace_full_* and exit")
    ap.add_argument("--check-config", action="store_true",
                    help="check the configuration and what a run needs (readsb's files, the places it "
                         "writes, the history, the METAR), write nothing and exit: 2 for a configuration "
                         "error, 1 for another error, else 0")
    ap.add_argument("--stats-backfill", action="store_true",
                    help="write the daily statistics again from the movements log and the go-around history, and exit")
    ap.add_argument("--force", action="store_true",
                    help="with --stats-backfill: also replace the day files there are (today's included)")
    args = ap.parse_args(argv)
    try:
        configure(load_config(args.config))
    except ConfigError as e:
        if args.check_config:
            print(f"ERROR configuration: {e}")
        else:
            print(f"[{time.strftime('%Y-%m-%d %X')}] configuration: {e}", file=sys.stderr)
        return 2
    if args.check_config:
        results = check_config()
        print("\n".join(f"{level:5s} {item}: {msg}" for level, item, msg in results))
        return 1 if any(level == "ERROR" for level, _, _ in results) else 0
    if args.check_runways:
        results = check_runways()
        print("\n".join(check_report(results)))
        return 0 if all(r["passes"] for r in results) else 1
    lock = lock_run(STATE_PATH)       # kept open until main returns
    if lock is None:
        print(f"[{time.strftime('%Y-%m-%d %X')}] the last run is still going, skipped", file=sys.stderr)
        return 0
    if args.stats_backfill:
        return stats_backfill(args.force)
    try:
        with open(AIRCRAFT_JSON, encoding="utf-8") as f:
            snapshot = json.load(f)
        now = snapshot["now"]
    except (OSError, ValueError, KeyError) as e:
        print(f"[{time.strftime('%Y-%m-%d %X')}] cannot read {AIRCRAFT_JSON}: {e}", file=sys.stderr)
        return 1
    if time.time() - now > STALE_S:
        # Leave the old summary in place; a reader can tell it is stale by its "now".
        print(f"[{time.strftime('%Y-%m-%d %X')}] {AIRCRAFT_JSON} is stale, skipped", file=sys.stderr)
        return 1
    stamp = time.strftime('%Y-%m-%d %X')
    metar = read_text(METAR_PATH) if METAR_PATH else None
    qnh = parse_metar_qnh(metar, now)
    found = {}
    state = update(load_state(STATE_PATH, now, found), snapshot)
    # A rebuilt state (first run, or the state was lost) logs the rebuilt
    # 24 hours again: a reader may see a movement twice after that.
    rebuilt = found["path"] != STATE_PATH
    # what the log had before this run, for the statistics of a rebuilt state
    logged = read_logged(MOVES_LOG, now - WINDOW_S - 3600) if rebuilt and STATS_DIR and MOVES_LOG else None
    known = {movement_key(m) for m in state.get("movements", []) if isinstance(m, list) and len(m) >= 4}
    # The gates and the candidate altitude are heights above the airport.
    update_movements(state, snapshot, qnh_offset_ft(qnh) - ELEVATION_FT)
    # The finals (finals.py) decide the movements and the summary (1.0, stage 4).
    # Until the go-around history moves too, a run that cannot work them out
    # falls back to the gate passes as before (fdoc None).
    fdoc, fnew, frebuilt = None, [], False
    try:
        fnew, fdoc, frebuilt = update_finals_shadow(state, snapshot, qnh_offset_ft(qnh) - ELEVATION_FT,
                                       os.path.join(os.path.dirname(STATE_PATH), FINALS_SHADOW_FILE))
    except Exception as e:
        print(f"[{stamp}] finals: {type(e).__name__}: {e}", file=sys.stderr)
    evs = None
    if fdoc is not None:
        import finals
        evs = finals.events(sys.modules[__name__], fdoc.get("finals", []), state.get("movements", []),
                            state.get("airframes") or {}, now)
    if MOVES_LOG:
        try:
            with open(MOVES_LOG, "a", encoding="utf-8") as log:
                log.writelines(movement_lines(state["movements"], known))
        except OSError as e:
            print(f"[{stamp}] cannot write {MOVES_LOG}: {e}", file=sys.stderr)
    new_gas = update_go_arounds(state, now)
    if evs is not None:
        # 1.0: the go-arounds decided this run (a rebuilt day was logged then)
        new_gas = [] if frebuilt else [r for r in fnew if r.get("outcome") in finals.GA_KINDS]
    if GA_LOG:
        write_ga_log(GA_LOG, new_gas, stamp)
    history = load_history(GA_HISTORY)
    rc = 0
    history_text = None if history is None else json.dumps(history, separators=(",", ":"), ensure_ascii=False)
    if history is None:
        # Never replace a history we could not read: it is the only long-term record.
        print(f"[{stamp}] cannot read {GA_HISTORY}; history not updated until it is fixed", file=sys.stderr)
        rc = 1
    else:
        history = update_history(history, state, now, metar, qnh=qnh)
        if AIRCRAFT_DB:
            add_aircraft(history, AIRCRAFT_DB)
        if evs is not None:
            # a go-around row opens its history entry: one taken over from
            # 0.12 kept its id
            ids = {h["key"]: h["id"] for h in history if h.get("key")}
            for e in evs:
                if e["kind"] == "ga" and e.get("key") in ids:
                    e["ga"] = ids[e["key"]]
    if MOVES_OUT and AIRCRAFT_DB:
        update_airframes(state, AIRCRAFT_DB)
    # the catch: aircraft out of the ordinary (catch.json, the day files)
    catch_doc, catch_seen, catch_touched = update_catch(state, snapshot, now, aircraft_db_lookup(AIRCRAFT_DB),
                                                catch_known(state, now, STATS_DIR), CATCH_IGNORE, CATCH_CHIME)
    pub = None
    if history is not None:
        pub = public_history(history, now)
        try:
            write_track_files(split_tracks(pub, now), state, os.path.dirname(GA_OUT))
        except OSError as e:
            # keep the tracks in GA_OUT rather than point to files that are not there
            print(f"[{stamp}] cannot write track files: {e}", file=sys.stderr)
            pub = public_history(history, now)
    if TRACKS_DIR and TRACKS_KEEP_DAYS > 0:
        try:
            save_tracks(state, now, TRACKS_DIR, qnh)
            prune_track_files(TRACKS_DIR, now, TRACKS_KEEP_DAYS)
            write_track_days(TRACKS_DIR, TRACKS_KEEP_DAYS)
        except OSError as e:
            print(f"[{stamp}] cannot write under {TRACKS_DIR}: {e}", file=sys.stderr)
    if STATS_DIR:
        try:
            new_moves = [m for m in state.get("movements", [])
                         if isinstance(m, list) and len(m) >= 4 and movement_key(m) not in known]
            if evs is not None:
                # 1.0: what the finals decided this run, as the summary counts
                new_moves = stats_moves(fnew, new_moves, evs)
            update_stats(STATS_DIR, new_moves, new_gas, now, rebuilt=rebuilt or frebuilt,
                         type_of=aircraft_types(AIRCRAFT_DB), logged=None if frebuilt and not rebuilt else logged)
            update_stats_catch(STATS_DIR, now, catch_touched, catch_seen, types=bool(AIRCRAFT_DB))
            prune_stats(STATS_DIR, now, STATS_KEEP_DAYS)
            write_stats_days(STATS_DIR, STATS_KEEP_DAYS)
        except OSError as e:
            print(f"[{stamp}] cannot write under {STATS_DIR}: {e}", file=sys.stderr)
    if TRACKS_DIR:
        try:
            if COVERAGE_ON and TRACKS_KEEP_DAYS > 0:
                update_coverage(TRACKS_DIR, now)
            else:
                remove_coverage(TRACKS_DIR)
        except OSError as e:
            print(f"[{stamp}] cannot write the coverage under {TRACKS_DIR}: {e}", file=sys.stderr)
    save_state(STATE_PATH, state, found["path"] == STATE_PATH)
    if history is not None:
        text = json.dumps(history, separators=(",", ":"), ensure_ascii=False)
        if text != history_text or not os.path.exists(GA_HISTORY):
            write_atomic(GA_HISTORY, text, 0o600)
        write_atomic(GA_OUT, json.dumps(pub, separators=(",", ":"), ensure_ascii=False))
    write_atomic(OUT_PATH, json.dumps(summary(state, now) if evs is None else summary_from(state, evs, now)))
    if CATCH_PATH:
        try:
            write_atomic(CATCH_PATH, json.dumps(catch_doc, separators=(",", ":"), ensure_ascii=False))
        except OSError as e:
            print(f"[{stamp}] cannot write {CATCH_PATH}: {e}", file=sys.stderr)
            rc = 1
    if MOVES_OUT:
        try:
            doc = public_movements(state, history, now) if evs is None else public_movements_from(evs, now)
            write_atomic(MOVES_OUT, json.dumps(doc, separators=(",", ":")))
        except OSError as e:
            print(f"[{stamp}] cannot write {MOVES_OUT}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
