"""Small helpers toganomon.py and its modules share: writing a file whole,
a number test, readsb's hex, a movement's position source, and the
aircraft database (tar1090-db) lookups. Nothing here reads toganomon's settings."""

import gzip
import json
import os
import re
import tempfile
import zlib

# The state keeps the last WINDOW_S of aircraft, movements and finals.
WINDOW_S = 24 * 3600
# readsb's hex: 24-bit address, ~ for a non-ICAO one. Anything else never
# becomes part of a file name.
HEX_RE = re.compile(r"~?[0-9a-f]{6}")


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


def move_src(m):
    """A recorded movement's position source: "adsb" or "mlat" (older ones: "adsb")."""
    return m[8] if len(m) > 8 and m[8] == "mlat" else "adsb"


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


def _isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)
