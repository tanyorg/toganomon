"""toganomon's ground: the airport, its runways and readsb's traces.

The airport's reference point, elevation and runways, the frame of a
runway (km along and across it), the readsb trace files and their points,
and the QNH correction. toganomon.py calls configure() with the parsed
configuration before anything here is used; the other parts read the
settings as airport.RUNWAYS and so on (configure() rebinds them)."""

import gzip
import io
import json
import math
import os
import sys
import time
import zlib

from common import HEX_RE

KM_PER_DEG = 111.2
# QNH correction: pressure altitude + (QNH - STD_HPA) * FT_PER_HPA ~ altitude
# above mean sea level. 27 ft/hPa is the usual near-sea-level figure.
STD_HPA = 1013.25
FT_PER_HPA = 27.0
# A point without a track (an MLAT position has none) gets the bearing from
# the nearest earlier position at least TRACK_FILL_MIN_KM away and at most
# TRACK_FILL_MAX_S back (fill_tracks): RJTT 2026-11-20 JAL692, an E190 seen
# only by MLAT, went around at 675 ft and was never in a gate. (Since 2026-12
# MLAT movements are only listed, never a go-around: [candidates] mlat.)
TRACK_FILL_MIN_KM = 0.3
TRACK_FILL_MAX_S = 60
# One trace, read and unpacked, at most (a point every second all day is
# about 17 MB); a larger one is treated as damaged.
TRACE_MAX_BYTES = 32 << 20

# Set by configure().
ICAO = None
ARP_LAT = ARP_LON = None
ELEVATION_FT = 0.0
RUNWAYS = []            # [{"ends": (a, b), "true_track", "lat", "lon", "gate_along_km", "gate_cross_km", "length_m"}]
RUNWAY_HDG = {}         # designator -> true track
TRACES_DIR = None
_UNKNOWN_RWY = set()    # designators already warned about (once per run)


def configure(cfg):
    """The airport, its runways and the traces directory from a parsed
    configuration (toganomon.parse_config)."""
    global ICAO, ARP_LAT, ARP_LON, ELEVATION_FT, RUNWAYS, RUNWAY_HDG, TRACES_DIR
    ICAO = cfg["airport"]["icao"]
    ARP_LAT, ARP_LON = cfg["airport"]["arp"]
    ELEVATION_FT = cfg["airport"]["elevation_ft"]
    RUNWAYS = cfg["runways"]
    RUNWAY_HDG = {}
    for rw in RUNWAYS:
        RUNWAY_HDG[rw["ends"][0]] = rw["true_track"]
        RUNWAY_HDG[rw["ends"][1]] = (rw["true_track"] + 180.0) % 360.0
    TRACES_DIR = cfg["paths"]["traces"]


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


def good_hex(hx):
    return isinstance(hx, str) and HEX_RE.fullmatch(hx) is not None


def trace_path(hx, kind):
    """readsb's trace file of hx; None for a hex not in readsb's form."""
    if not good_hex(hx) or kind not in ("full", "recent"):
        return None
    return os.path.join(TRACES_DIR, hx[-2:], f"trace_{kind}_{hx}.json")


def qnh_offset_ft(qnh):
    """Feet to add to a pressure altitude to get altitude on QNH (0 without QNH)."""
    return 0.0 if qnh is None else (qnh - STD_HPA) * FT_PER_HPA
