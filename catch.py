"""toganomon's catch: the aircraft out of the ordinary ([catch]).

Each run looks at the aircraft heard with an ADS-B position and lists
those caught for a reason (CATCH_REASONS) for CATCH_KEEP_S, for the
console's CATCH window and its chime. The day files of stats.py tell the
usual airlines (TYPO)."""

from common import HEX_RE, _isnum, aircraft_db_info
from stats import AIRLINE_CALLSIGN_RE, airline_of, stats_day, stats_days, stats_path, stats_read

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
