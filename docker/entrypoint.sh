#!/bin/sh
# toganomon container loop: toganomon.py once a minute, the METAR every
# 10 minutes and the TAF every 30 minutes (fetch_wx.py), and the flight
# routes at start and once a day (make_routes.py, in the background).
#
# Configuration: mount your own file at /etc/toganomon.toml, or set
# TOGANOMON_ICAO (an airport in airports.json) and a minimal one is written
# to /var/lib/toganomon/toganomon.toml with the container paths below.
# For an airport not in airports.json, mount an airports file in its format
# (tools/make_airports.py drafts one) at /etc/toganomon-airports.json: the
# written configuration then takes the airport from there.
#
# Environment:
#   TOGANOMON_ICAO   airport, e.g. RJFF (needed without /etc/toganomon.toml)
#   TOGANOMON_COVERAGE  1 = [tracks] coverage = true in that configuration
#                    (TRACK 3D COVERAGE; default 0)
#   TOGANOMON_FINALS_SHADOW  1 = [finals] shadow = true in that configuration
#                    (log each final decided by how it ends, next to the
#                    state; nothing else changes; default 0)
#   TOGANOMON_FINALS_LOOK_S  [finals] look_s: seconds a final lost low waits
#                    for a climb before it is a landing (60-900; default 600)
#   TOGANOMON_CATCH_IGNORE  callsign beginnings usual here, comma separated,
#                    e.g. JL,OC: [catch] ignore in that configuration
#                    (CATCH; default none)
#   TOGANOMON_CATCH_CHIME  the reasons a newly caught aircraft chimes for,
#                    comma separated (MIL, HELI, TYPO, CALLSIGN): [catch]
#                    chime in that configuration (default: toganomon's, MIL)
#   AIRCRAFT_DB      tar1090-db directory (default: ultrafeeder's copy)
#   FETCH_WX         0 = do not fetch METAR/TAF (default 1)
#   TOGANOMON_ROUTES 0 = no flight routes (default 1): otherwise a sparse
#                    clone of github.com/vradarserver/standing-data (CC0,
#                    about 35 MB, in the state volume) is pulled once a day
#                    and the console's routes written to /srv/toganomon/routes/
set -u

STATE=/var/lib/toganomon
OUT=/srv/toganomon
AIRCRAFT_DB=${AIRCRAFT_DB:-/var/globe_history/tar1090-update/git-db/db}
FETCH_WX=${FETCH_WX:-1}
ROUTES=${TOGANOMON_ROUTES:-1}
SD=/var/lib/toganomon/standing-data
SD_URL=https://github.com/vradarserver/standing-data.git

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

# TOGANOMON_CATCH_IGNORE ("JL, OC") as a TOML list's insides ("JL", "OC");
# fails on anything but letters, digits, commas and spaces (toganomon.py
# checks each entry when it reads the configuration)
catch_list() {
    case $1 in
        *[!A-Za-z0-9,\ ]*) return 1 ;;
    esac
    printf '%s\n' "$1" | tr ',' '\n' | sed -e 's/^ *//' -e 's/ *$//' -e '/^$/d' -e 's/.*/"&"/' | paste -s -d, - | sed 's/,/, /g'
}

if [ -f /etc/toganomon.toml ]; then
    CONFIG=/etc/toganomon.toml
    ICAO=$(sed -n 's/^[[:space:]]*icao[[:space:]]*=[[:space:]]*"\([A-Za-z0-9]*\)".*/\1/p' "$CONFIG" | head -n 1)
else
    ICAO=${TOGANOMON_ICAO:-}
    if [ -z "$ICAO" ]; then
        log "set TOGANOMON_ICAO or mount /etc/toganomon.toml" >&2
        exit 2
    fi
    CONFIG=$STATE/toganomon.toml
    if [ "${TOGANOMON_COVERAGE:-0}" = 1 ]; then COVERAGE=true; else COVERAGE=false; fi
    if [ "${TOGANOMON_FINALS_SHADOW:-0}" = 1 ]; then FINALS_SHADOW=true; else FINALS_SHADOW=false; fi
    FINALS_LOOK_S=${TOGANOMON_FINALS_LOOK_S:-180}
    case $FINALS_LOOK_S in
        ''|*[!0-9]*) log 'TOGANOMON_FINALS_LOOK_S: whole seconds, 60 to 900' >&2; exit 2 ;;
    esac
    if ! CATCH_IGNORE=$(catch_list "${TOGANOMON_CATCH_IGNORE:-}"); then
        log 'TOGANOMON_CATCH_IGNORE: callsign beginnings, letters and digits, separated by commas ("JL,OC")' >&2
        exit 2
    fi
    if [ -n "${TOGANOMON_CATCH_CHIME:-}" ]; then
        if ! CATCH_CHIME=$(catch_list "$TOGANOMON_CATCH_CHIME"); then
            log 'TOGANOMON_CATCH_CHIME: reasons separated by commas ("MIL,HELI")' >&2
            exit 2
        fi
        CATCH_CHIME="chime = [$CATCH_CHIME]"
    else
        CATCH_CHIME='# chime: toganomon'"'"'s default (MIL)'
    fi
    if [ -f /etc/toganomon-airports.json ]; then
        AIRPORTS='airports = "/etc/toganomon-airports.json"'
    else
        AIRPORTS='# airports: /app/airports.json, in the image'
    fi
    cat > "$CONFIG" <<EOF
# Written by entrypoint.sh at container start; mount /etc/toganomon.toml to
# use your own instead.
[airport]
icao = "$ICAO"

[tracks]
coverage = $COVERAGE

[finals]
shadow = $FINALS_SHADOW
look_s = $FINALS_LOOK_S

[catch]
ignore = [$CATCH_IGNORE]
$CATCH_CHIME

[paths]
$AIRPORTS
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "$STATE/state.json"
history = "$STATE/go_arounds.json"
summary = "$OUT/summary.json"
go_arounds = "$OUT/go-arounds.json"
metar = "$OUT/metar.txt"
log = "$STATE/events.log"
movements_log = "$STATE/movements.log"
aircraft_db = "$AIRCRAFT_DB"
EOF
fi
log "toganomon: airport ${ICAO:-?}, config $CONFIG"
# Read the configuration as toganomon does, once, so that an airport it
# cannot find stops the start with a clear message, not every minute.
if ! python3 -B - "$CONFIG" <<'PY'
import sys
sys.path.insert(0, "/app")
import toganomon
try:
    toganomon.load_config(sys.argv[1])
except toganomon.ConfigError as e:
    sys.exit(f"toganomon: {e}")
PY
then
    log "toganomon: the configuration above is not usable: for an airport not in airports.json, mount /etc/toganomon-airports.json (docs/AIRPORTS.md)" >&2
    exit 2
fi

wx() {
    [ "$FETCH_WX" = 1 ] && [ -n "$ICAO" ] || return 0
    python3 /app/fetch_wx.py --archive "$STATE/wx" "$ICAO" "$1" "$OUT/$1.txt"
}

# the routes (tools/make_routes.py): clone once, then pull and rebuild;
# a failed clone is removed and tried again the next day
make_routes() {
    python3 /app/make_routes.py "$@" --src "$SD" --out "$OUT/routes" 2>&1 \
        | while IFS= read -r line; do log "routes: $line"; done
}
routes() {
    [ "$ROUTES" = 1 ] || return 0
    if [ -d "$SD/.git" ]; then
        make_routes --update
        return 0
    fi
    rm -rf /var/lib/toganomon/standing-data
    log "routes: cloning $SD_URL (sparse, about 35 MB)"
    if git clone -q --depth 1 --filter=blob:none --sparse "$SD_URL" "$SD" \
            && git -C "$SD" sparse-checkout set routes/schema-01 airports/schema-01; then
        make_routes
    else
        log "routes: clone failed; trying again tomorrow" >&2
        rm -rf /var/lib/toganomon/standing-data
    fi
}

# the airport's bundled TRACK 3D ground map (maps/), unless one is there
# already: a map made with tools/make_track3d_map.py and copied in wins.
# One there that is an earlier bundled map (its .json listed in
# maps/bundled-maps.sha256) is replaced by this image's.
bundled_copy() {
    if cp /app/maps/track3d-map-"$ICAO"-*.png /app/maps/track3d-map-"$ICAO".json "$OUT/"; then
        log "map: bundled track3d-map-$ICAO$1"
    else
        log "map: could not copy the bundled track3d-map-$ICAO" >&2
    fi
}
MAP="track3d-map-$ICAO.json"
if [ -n "$ICAO" ] && [ -f "/app/maps/$MAP" ]; then
    if [ ! -e "$OUT/$MAP" ]; then
        bundled_copy ""
    elif ! cmp -s "$OUT/$MAP" "/app/maps/$MAP" && [ -f /app/maps/bundled-maps.sha256 ]; then
        old=$(sha256sum < "$OUT/$MAP" | cut -d ' ' -f 1)
        if grep -q "^$old  $MAP\$" /app/maps/bundled-maps.sha256; then
            bundled_copy " (an earlier bundled one replaced)"
        fi
    fi
fi

n=0
while :; do
    if [ $((n % 1440)) -eq 0 ]; then routes & fi
    [ $((n % 10)) -eq 0 ] && wx metar
    [ $((n % 30)) -eq 0 ] && wx taf
    python3 /app/toganomon.py -c "$CONFIG" || log "toganomon.py exited $?" >&2
    if [ "$n" -eq 0 ]; then
        # once, after the first run (readsb and the METAR have had a minute):
        # what a run needs, in the container's log (docker logs)
        python3 /app/toganomon.py -c "$CONFIG" --check-config 2>&1 \
            | while IFS= read -r line; do log "check-config: $line"; done
    fi
    n=$((n + 1))
    sleep 60
done
