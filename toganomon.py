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
up a go-around: a go-around is counted once, as a go-around.

Departures and arrivals come from readsb's per-aircraft traces (a point every
few seconds, `--write-json-globe-index`; trace_recent of every aircraft near
and low now or within CANDIDATE_KEEP_S): a point inside a runway gate (a box
around the extended centreline, tracking along the runway) that is
descending below the arrival altitude is an arrival, climbing below the
departure altitude a departure, but only once the altitude has really risen
DEP_CONFIRM_FT within DEP_CONFIRM_S (the baro rate alone flips positive in
gusts on final). One aircraft passes a gate at most once per kind
within DEDUP_S unless the other kind came in between. The runway is the
one the last movement used. On the first run (no movements in the state
yet) the last 24 hours are rebuilt from trace_full_* files.

Each approach down a runway end's glide path is one final, decided by how
it ends (finals.py): landed, a probable go-around (it climbed again without
being seen to land), a touch-and-go, left, or still open. An arrival is a
final that landed, timed by its gate pass; a departure is a gate pass that
no final owns (a go-around's climb belongs to its final). Slower than
min_gs_kt or of excluded emitter categories (rotorcraft, A7) is never a
go-around. Each new go-around is appended
to the optional log as one tab-separated line (UTC time, callsign, runway,
hex). Each new movement (arrival or departure) can likewise be appended to
the optional movements log, the long-term record of how many aircraft used
which runway (the state keeps only the last 24 hours). With aircraft_db (a
tar1090-db directory) each go-around also gets the registration and type,
looked up once. The movements JSON (next to the summary unless [paths]
movements says otherwise; "" turns it off) lists the last 24 hours of
movements, newest first, for the console's MOVEMENTS window (with the
registration and type when aircraft_db is set): arrivals, departures and
one row per go-around (public_movements_from). The movements log keeps every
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
import importlib.util
import json
import math
import os
import sys
import fcntl
import re
import statistics
import time
import tomllib

try:
    # the modules beside toganomon.py (MODULES); Python looks in the
    # directory the script really is in, a link to it followed
    from common import WINDOW_S, _isnum, write_atomic
    import airport
    from airport import (arp_distance_km, good_hex, load_trace, parse_metar_qnh, qnh_offset_ft, runway_frame,
                         trace_path)
    import stats
    from stats import (aircraft_types, prune_stats, read_logged, stats_days, stats_from_log, stats_moves,
                       stats_path, stats_read, update_stats, update_stats_catch, write_stats_days)
    import gates
    from gates import update_movements
    import finals
    from tracks import (_read_json, lost_trace, prune_track_files, remove_coverage, save_tracks, update_coverage,
                        write_track_days)
    import history
    from history import (add_aircraft, load_history, movement_key, movement_lines, public_history,
                         public_movements_from, read_text, split_tracks, summary_from, update_airframes,
                         update_history, write_ga_log, write_track_files)
    from catch import CATCH_REASONS, aircraft_db_lookup, catch_known, update_catch
except ImportError as _e:
    sys.exit(f"toganomon: cannot import {_e.name or 'a module'} ({_e}): copy all of toganomon's .py files "
             f"into {os.path.dirname(os.path.realpath(__file__))}")

DEFAULT_CONFIG = os.environ.get("TOGANOMON_CONFIG", "/etc/toganomon.toml")
SEEN_S = 60
# Refuse to count from an aircraft.json that readsb stopped updating.
STALE_S = 120
# Defaults for every configuration key; [[runway]] has no default.
DEFAULTS = {
    "airport": {"icao": None, "arp": None, "elevation_ft": None},
    "gate": {"arr_alt_ft": 1000, "dep_alt_ft": 2000, "track_tol_deg": 20.0, "rate_fpm": 200},
    # min_gs_kt, exclude_categories: aircraft never given a go-around (too
    # slow, rotorcraft). ma_*: a final given up before the gate (finals.py:
    # within ma_final_km, at most ma_max_ft, climbing ma_climb_ft within
    # ma_within_s).
    "go_around": {"min_gs_kt": 60, "exclude_categories": ["A7"],
                  "ma_max_ft": 2000, "ma_climb_ft": 500, "ma_within_s": 240, "ma_final_km": 15.0},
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
    # The finals (finals.py: each final decided by how it ends) decide the
    # arrivals and the go-arounds. window_s: the recent trace recomputed every run;
    # look_s: how long a final lost low waits for a climb before it is a
    # landing (finals.LOOK_S).
    # glide_drift: learn each runway end's glide angle from the long finals
    # that landed (finals.drift_angles, kept in glide-drift.json next to the
    # history); glide_deg: angles set by hand, runway end -> degrees, which win.
    "finals": {"window_s": 1800, "look_s": 180, "glide_drift": True, "glide_deg": {}},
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
        "metar_archive": None,      # fetch_wx.py --archive's directory: the QNH of a rebuilt day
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
# The modules toganomon.py imports, from its own directory (check_config).
MODULES = ("common", "airport", "gates", "finals", "stats", "catch", "tracks", "history")
AIRPORTS_SEARCH = [os.path.join(os.path.dirname(os.path.realpath(__file__)), "airports.json"),
                   "/usr/local/share/toganomon/airports.json"]

AIRCRAFT_JSON = STATE_PATH = GA_HISTORY = OUT_PATH = GA_OUT = METAR_PATH = GA_LOG = None
METAR_ARCHIVE = None
MOVES_LOG = AIRCRAFT_DB = None
TRACKS_DIR, TRACKS_KEEP_DAYS = None, 0
STATS_DIR, STATS_KEEP_DAYS = None, 35
COVERAGE_ON = False
FINALS_WINDOW_S, FINALS_LOOK_S = 1800, 180
FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG = True, {}
FINALS_DRIFT_FILE = "glide-drift.json"
# how near and low an aircraft is kept for the finals (a final
# begins MA_FINAL_KM before the threshold, up to some 3500 ft)
FINALS_KM_PAST_FINAL = 5.0
CATCH_IGNORE, CATCH_PATH, CATCH_CHIME = [], None, ["MIL"]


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


# Keys of 0.12's configuration a 1.0 run no longer uses ([go_around]
# window_s and missed_approach drove its pairing): accepted and dropped, so
# an older file keeps working, and listed by --check-config
# (CONFIG_OBSOLETE: the ones set).
OBSOLETE_KEYS = {"go_around": ("window_s", "missed_approach")}
CONFIG_OBSOLETE = []


def parse_config(doc, airports=None):
    """TOML document (dict) -> complete configuration; raises ConfigError.

    What [airport] and [[runway]] leave out (arp, elevation_ft, the runways)
    comes from the airport's entry in airports.json: a dict {ICAO: entry},
    or None to load it from [paths] airports / AIRPORTS_SEARCH when needed.
    """
    cfg = {k: dict(v) for k, v in DEFAULTS.items()}
    obsolete = []
    for section, values in doc.items():
        if section == "runway":
            continue
        if section not in DEFAULTS or not isinstance(values, dict):
            raise ConfigError(f"unknown section [{section}]")
        old = OBSOLETE_KEYS.get(section, ())
        unknown = set(values) - set(DEFAULTS[section]) - set(old)
        if unknown:
            raise ConfigError(f"unknown key(s) in [{section}]: {', '.join(sorted(unknown))}")
        cfg[section].update({k: v for k, v in values.items() if k not in old})
        obsolete += [f"[{section}] {k}" for k in old if k in values]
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
    CONFIG_OBSOLETE[:] = obsolete
    return cfg


def load_config(path):
    try:
        with open(path, "rb") as f:
            return parse_config(tomllib.load(f))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e


def configure(cfg):
    """Install a parsed configuration as the module settings (and those of
    airport.py, gates.py, finals.py, history.py and stats.py)."""
    global AIRCRAFT_JSON, STATE_PATH, GA_HISTORY, OUT_PATH, GA_OUT, METAR_PATH, GA_LOG, METAR_ARCHIVE
    global MOVES_LOG, MOVES_OUT, AIRCRAFT_DB, TRACKS_DIR, TRACKS_KEEP_DAYS, COVERAGE_ON
    global STATS_DIR, STATS_KEEP_DAYS, CATCH_IGNORE, CATCH_PATH, CATCH_CHIME
    global FINALS_WINDOW_S, FINALS_LOOK_S, FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG
    airport.configure(cfg)
    gates.configure(cfg)
    finals.configure(cfg)
    history.configure(cfg)
    p = cfg["paths"]
    AIRCRAFT_JSON, STATE_PATH = p["aircraft"], p["state"]
    GA_HISTORY, OUT_PATH, GA_OUT = p["history"], p["summary"], p["go_arounds"]
    METAR_PATH, GA_LOG, MOVES_LOG = p["metar"], p["log"], p["movements_log"]
    METAR_ARCHIVE = p["metar_archive"]
    AIRCRAFT_DB, MOVES_OUT = p["aircraft_db"], p["movements"]
    TRACKS_DIR, TRACKS_KEEP_DAYS = p["tracks"], cfg["tracks"]["keep_days"]
    COVERAGE_ON = cfg["tracks"]["coverage"]
    STATS_DIR, STATS_KEEP_DAYS = p["stats"], cfg["stats"]["keep_days"]
    CATCH_IGNORE, CATCH_PATH = cfg["catch"]["ignore"], p["catch"]
    CATCH_CHIME = cfg["catch"]["chime"]
    FINALS_WINDOW_S = cfg["finals"]["window_s"]
    FINALS_LOOK_S = cfg["finals"]["look_s"]
    FINALS_GLIDE_DRIFT, FINALS_GLIDE_DEG = cfg["finals"]["glide_drift"], dict(cfg["finals"]["glide_deg"])
    stats.configure(airport.ICAO, gates.CANDIDATE_KEEP_S, CATCH_REASONS)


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
        if alt == "ground" and len(p) > 4 and isinstance(p[4], (int, float)) and p[4] >= gates.GA_MIN_GS_KT:
            alt = airport.ELEVATION_FT
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (t, lat, lon, alt)):
            continue
        along, cross = runway_frame(lat, lon, rw)
        inside = (abs(along) <= rw["gate_along_km"] and abs(cross) <= cross_km
                  and alt - airport.ELEVATION_FT <= max_alt_ft)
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
        paths = glob.glob(os.path.join(airport.TRACES_DIR, "*", "trace_full_*.json"))
    found = [[] for _ in airport.RUNWAYS]
    for path in paths:
        doc = load_trace(path)
        for i, rw in enumerate(airport.RUNWAYS):
            found[i].extend(runway_passes(doc, rw))
    out = []
    for rw, passes in zip(airport.RUNWAYS, found):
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
            lines.append(f"{airport.ICAO} {name}: true_track {r['true_track']:.1f}, no pass through the gate found")
            continue
        diff = (r["measured"] - r["true_track"] + 180.0) % 360.0 - 180.0
        side = "right" if r["offset_km"] >= 0 else "left"
        ok = abs(diff) <= CHECK_OK_DEG and abs(r["offset_km"]) <= CHECK_OK_KM
        lines.append(f"{airport.ICAO} {name}: true_track {r['true_track']:.1f}, measured {r['measured']:.1f} "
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
    out = [("OK", "configuration", f"{airport.ICAO}, {len(airport.RUNWAYS)} runway(s)")]
    if CONFIG_OBSOLETE:
        out.append(("WARN", "configuration", "no longer used since 1.0, can be removed: "
                                             + ", ".join(CONFIG_OBSOLETE)))
    # The modules are imported from the directory toganomon.py really is in
    # (a link to it is followed): one left behind when copying the programs
    # stops every run that needs it
    here = os.path.dirname(os.path.realpath(__file__))
    for name in MODULES:
        path = os.path.join(here, name + ".py")
        try:
            spec = importlib.util.spec_from_file_location(name + "_check", path)
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
            out.append(("OK", name + ".py", path))
        except (OSError, SyntaxError, ImportError) as e:
            out.append(("ERROR", name + ".py", f"cannot load {path} ({type(e).__name__}): "
                                       f"copy {name}.py next to toganomon.py"))
    try:
        with open(AIRCRAFT_JSON, encoding="utf-8") as f:
            age = now - json.load(f)["now"]
        out.append(("OK", "aircraft", f"{AIRCRAFT_JSON}: {age:.0f} s old") if age <= STALE_S else
                   ("ERROR", "aircraft", f"{AIRCRAFT_JSON}: {age:.0f} s old (more than {STALE_S} s): "
                                         "is readsb running and writing it?"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        out.append(("ERROR", "aircraft", f"cannot read {AIRCRAFT_JSON}: {e}"))
    if not os.path.isdir(airport.TRACES_DIR) or not os.access(airport.TRACES_DIR, os.R_OK | os.X_OK):
        out.append(("ERROR", "traces", f"cannot read the directory {airport.TRACES_DIR}"))
    elif not glob.glob(os.path.join(airport.TRACES_DIR, "*", "trace_full_*.json")):
        out.append(("WARN", "traces", f"no trace_full_*.json under {airport.TRACES_DIR} yet: "
                                      "readsb writes them with --write-json-globe-index"))
    else:
        out.append(("OK", "traces", airport.TRACES_DIR))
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
    if METAR_ARCHIVE:
        rows = airport.load_qnh_archive(METAR_ARCHIVE, now - 86400, now)
        out.append(("OK", "metar_archive", f"{len(rows)} QNH in the last 24 hours in {METAR_ARCHIVE}") if rows else
                   ("WARN", "metar_archive", f"no QNH of the last 24 hours in {METAR_ARCHIVE}: a rebuilt day "
                                             "is judged with the QNH now (is fetch_wx.py run with --archive?)"))
    if AIRCRAFT_DB:
        if glob.glob(os.path.join(AIRCRAFT_DB, "*.js")):
            out.append(("OK", "aircraft_db", AIRCRAFT_DB))
        else:
            out.append(("WARN", "aircraft_db", f"no database files (*.js) in {AIRCRAFT_DB}: "
                                               "registrations and types stay empty"))
    return out


def requnh_doc(doc, rows, alt_offset, since):
    """A trace doc with its pressure altitudes from since on moved from the
    QNH in alt_offset (QNH and airport elevation, as update_finals) to the
    QNH in force at each point (airport.qnh_at on load_qnh_archive's rows),
    for a rebuilt day: 24 hours read with one QNH would put the heights of
    another pressure on them. -> (the doc, True if every point from since
    on found its QNH)."""
    ts = doc.get("timestamp")
    trace = doc.get("trace")
    if not _isnum(ts) or not isinstance(trace, list):
        return doc, False
    now_ft = alt_offset + airport.ELEVATION_FT        # qnh_offset_ft of the QNH in alt_offset
    covered, out = True, []
    for p in trace:
        if isinstance(p, list) and len(p) > 3 and _isnum(p[0]) and ts + p[0] >= since and _isnum(p[3]):
            q = airport.qnh_at(rows, ts + p[0])
            if q is None:
                covered = False
            else:
                p = list(p)
                p[3] = p[3] + qnh_offset_ft(q) - now_ft
        out.append(p)
    return dict(doc, trace=out), covered


def update_finals(state, snapshot, alt_offset, state_dir, loader=None, recent_loader=None):
    """Recompute the finals (finals.py) of the aircraft near and low in the
    last FINALS_WINDOW_S from their traces (trace_full with trace_recent
    joined after it, else trace_recent alone), stateless but for which hex
    to look at (state["finals_near"]), which episodes were decided
    (state["finals_emitted"]), the last go-around of each aircraft not
    followed yet (state["finals_last_ga"], for "after") and the last day's
    finals (state["finals"], finals.finals_doc: open ones included). A
    state without them (the first run, or the state was lost) rebuilds
    them once from the last day of every trace_full file, as
    update_movements does the gate passes, with the QNH in force at each
    point from [paths] metar_archive (requnh_doc); a final of the rebuilt
    day whose points did not all find one is judged with the QNH now and
    not learned from (glide drift). The learned glide angles
    (glide-drift.json) are kept beside the go-around history, which
    outlives a reboot where the state may be in RAM (state_dir: where 0.12
    kept them, read from there once). The movements, the summary and the
    go-around history are made from the finals (finals.events,
    add_finals_history). Returns (the newly decided records, the finals
    document, whether this run rebuilt the day)."""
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
        if alt != "ground" and not (_isnum(alt) and alt + alt_offset <= gates.CANDIDATE_ALT_FT):
            continue
        if arp_distance_km(lat, lon) <= finals.MA_FINAL_KM + FINALS_KM_PAST_FINAL:
            near[hx] = now
    for hx in [h for h, t in near.items() if not _isnum(t) or now - t > FINALS_WINDOW_S]:
        del near[hx]
    rebuild = not isinstance(state.get("finals"), list)
    window_s, hexes = FINALS_WINDOW_S, list(near)
    if rebuild and airport.TRACES_DIR:
        window_s = WINDOW_S
        for path in glob.glob(os.path.join(airport.TRACES_DIR, "*", "trace_full_*.json")):
            hx = os.path.basename(path)[len("trace_full_"):-len(".json")]
            if good_hex(hx) and hx not in hexes:
                hexes.append(hx)
    docs = {}
    for hx in hexes:
        full, recent = loader(hx), recent_loader(hx)
        doc = (lost_trace(full, recent) if full and recent else None) or recent or full
        if isinstance(doc, dict):
            docs[hx] = dict(doc, icao=hx)
    learn = set(docs)           # the hexes whose finals may teach the glide drift
    if rebuild:
        rows = airport.load_qnh_archive(METAR_ARCHIVE, now - window_s, now)
        learn = set()
        for hx in list(docs):
            docs[hx], covered = requnh_doc(docs[hx], rows, alt_offset, now - window_s)
            if covered:
                learn.add(hx)
    emitted = state.get("finals_emitted")
    if not isinstance(emitted, dict) or rebuild:
        # a rebuilt day is all new to the state (written or not before)
        emitted = state["finals_emitted"] = {}
    last_ga = state.get("finals_last_ga")
    if not isinstance(last_ga, dict):
        last_ga = state["finals_last_ga"] = {}
    drift_path = os.path.join(os.path.dirname(GA_HISTORY) if GA_HISTORY else state_dir, FINALS_DRIFT_FILE)
    drift = _read_json(drift_path) if FINALS_GLIDE_DRIFT else None
    drift = drift if isinstance(drift, dict) else {}
    drift_was = json.dumps(drift, separators=(",", ":")) + "\n" if os.path.exists(drift_path) else None
    glide, logs = finals.drift_angles(drift, now, FINALS_GLIDE_DEG) if FINALS_GLIDE_DRIFT \
        else ({e: {"deg": d, "src": "fixed"} for e, d in FINALS_GLIDE_DEG.items()}, [])
    for line in logs:
        print(line, file=sys.stderr)
    opens = []
    new = finals.live_run(docs, alt_offset, now, emitted, window_s,
                            FINALS_LOOK_S, last_ga, glide, opens)
    if FINALS_GLIDE_DRIFT:
        for r in new:
            if "approach_deg" in r and r.get("hex") in learn:
                finals.drift_add(drift, r["rwy"], r["t"], r["approach_deg"])
        text = json.dumps(drift, separators=(",", ":")) + "\n"
        if text != drift_was:           # it lives beside the history (an SD card on a Pi)
            write_atomic(drift_path, text)
    fdoc = finals.finals_doc({"finals": state.get("finals") or []}, new, opens, now)
    state["finals"] = fdoc["finals"]
    return new, fdoc, rebuild




# The saved tracks and the coverage ([tracks]) are in tracks.py, the daily
# statistics ([stats]) in stats.py.


# The catch (aircraft out of the ordinary, [catch]) is in catch.py.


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
    update_movements(state, snapshot, qnh_offset_ft(qnh) - airport.ELEVATION_FT)
    # The finals (finals.py) decide the arrivals and the go-arounds. A run
    # that cannot work them out leaves the summary and the movements as the
    # last run wrote them (evs None) and says so.
    state.pop("go_arounds", None)       # 0.12's pairs, not kept since 1.0
    fdoc, fnew, frebuilt = None, [], False
    try:
        fnew, fdoc, frebuilt = update_finals(state, snapshot, qnh_offset_ft(qnh) - airport.ELEVATION_FT,
                                             os.path.dirname(STATE_PATH))
    except Exception as e:
        print(f"[{stamp}] finals: {type(e).__name__}: {e}", file=sys.stderr)
    evs = None
    if fdoc is not None:
        evs = finals.events(fdoc.get("finals", []), state.get("movements", []),
                            state.get("airframes") or {}, now)
    if MOVES_LOG:
        try:
            with open(MOVES_LOG, "a", encoding="utf-8") as log:
                log.writelines(movement_lines(state["movements"], known))
        except OSError as e:
            print(f"[{stamp}] cannot write {MOVES_LOG}: {e}", file=sys.stderr)
    # the go-arounds decided this run (a rebuilt day was logged then)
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
            write_track_files(split_tracks(pub, now, GA_OUT), state, os.path.dirname(GA_OUT))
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
            # what the finals decided this run, as the summary counts
            new_moves = stats_moves(fnew, new_moves, evs or [])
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
    if evs is not None:
        write_atomic(OUT_PATH, json.dumps(summary_from(state, evs, now)))
    if CATCH_PATH:
        try:
            write_atomic(CATCH_PATH, json.dumps(catch_doc, separators=(",", ":"), ensure_ascii=False))
        except OSError as e:
            print(f"[{stamp}] cannot write {CATCH_PATH}: {e}", file=sys.stderr)
            rc = 1
    if MOVES_OUT and evs is not None:
        try:
            write_atomic(MOVES_OUT, json.dumps(public_movements_from(evs, now), separators=(",", ":")))
        except OSError as e:
            print(f"[{stamp}] cannot write {MOVES_OUT}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
