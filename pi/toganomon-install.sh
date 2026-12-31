#!/bin/sh
# Install toganomon on a Raspberry Pi, as laid out in docs/RASPBERRY-PI.md.
#
#   sudo git clone https://github.com/tanyorg/toganomon.git /usr/local/src/toganomon
#   sudo sh /usr/local/src/toganomon/pi/toganomon-install.sh ICAO [--no-routes]
#
# readsb and tar1090 come first (the guide's chapter 1). Run it again after
# a git pull to install the new version: /etc/toganomon.toml and
# /etc/cron.d/toganomon are kept as they are (the airport is then taken
# from the configuration, and ICAO may be left out). For an airport not in
# airports.json, write /etc/toganomon.toml first (the guide, chapter 2) and
# run it without ICAO.
#
# Every path is written out in full below, on purpose.
set -eu

usage() {
    sed -n '2,13s/^# \{0,1\}//p' "$0"
}

say() {
    echo "toganomon-install: $*"
}

die() {
    echo "toganomon-install: $*" >&2
    exit 1
}

icao=
routes=yes
for a in "$@"; do
    case $a in
        --no-routes) routes=no ;;
        -h|--help) usage; exit 0 ;;
        -*) usage >&2; exit 2 ;;
        *) [ -z "$icao" ] || { usage >&2; exit 2; }
           icao=$(echo "$a" | tr '[:lower:]' '[:upper:]') ;;
    esac
done

# ---- What must be there first ------------------------------------------

[ "$(id -u)" -eq 0 ] || die "run it as root: sudo sh $0 ICAO"
[ -f /usr/local/src/toganomon/toganomon.py ] \
    || die "the clone must be at /usr/local/src/toganomon (the web server serves the console from there)"
cd /usr/local/src/toganomon

if [ -f /etc/toganomon.toml ]; then
    conf_icao=$(sed -n 's/^icao *= *"\([A-Za-z0-9]*\)".*/\1/p' /etc/toganomon.toml | head -1)
    [ -n "$conf_icao" ] || die "/etc/toganomon.toml has no icao = \"...\" line"
    if [ -n "$icao" ] && [ "$icao" != "$conf_icao" ]; then
        die "/etc/toganomon.toml is for $conf_icao, not $icao: edit it (and /etc/cron.d/toganomon) by hand, or remove both first"
    fi
    icao=$conf_icao
    say "the airport is $icao (from /etc/toganomon.toml)"
fi
[ -n "$icao" ] || { usage >&2; exit 2; }

python3 -c 'import tomllib' 2>/dev/null || die "python3 3.11 or newer is needed (tomllib)"
if [ -f /etc/toganomon.toml ]; then
    # Read it as toganomon does (--check-config): an airport not in
    # airports.json needs its reference point and runways there. Stop now,
    # before anything changes, only for the configuration itself (exit 2):
    # the rest is checked again at the end, once everything is installed.
    rc=0
    out=$(python3 -B /usr/local/src/toganomon/toganomon.py -c /etc/toganomon.toml --check-config) || rc=$?
    if [ "$rc" -eq 2 ]; then
        printf '%s\n' "$out" >&2
        die "fix /etc/toganomon.toml (above) and run it again"
    fi
else
    python3 - "$icao" <<'PY' || die "$icao is not in airports.json: write /etc/toganomon.toml first (docs/RASPBERRY-PI.md, chapter 2)"
import json, sys
sys.exit(0 if sys.argv[1] in json.load(open("airports.json"))["airports"] else 1)
PY
fi

[ -x /usr/bin/readsb ] || die "readsb is not installed: chapter 1 of docs/RASPBERRY-PI.md"
grep -qs -e '^[^#]*--write-json-globe-index' /etc/default/readsb \
    || die "readsb does not write traces: add --write-json-globe-index to JSON_OPTIONS in /etc/default/readsb and restart it"
systemctl is-active --quiet readsb || die "readsb is not running: sudo systemctl status readsb"
[ -d /usr/local/share/tar1090 ] || die "tar1090 is not installed: chapter 1 of docs/RASPBERRY-PI.md"
command -v lighttpd >/dev/null && [ -d /etc/lighttpd/conf-available ] \
    || die "lighttpd is not installed (it comes with tar1090)"
[ -d /etc/cron.d ] || die "cron is not installed"
if [ "$routes" = yes ]; then
    command -v git >/dev/null || die "git is needed for the routes (or use --no-routes)"
fi
if [ -d /usr/local/share/tar1090/git-db/db ]; then
    db=yes
else
    db=no
    say "note: no tar1090 aircraft database; registrations and types stay empty"
fi

# ---- Programs, user, directories ----------------------------------------

# The programs and the modules toganomon.py imports live together in
# /usr/local/lib/toganomon; /usr/local/bin has links to the two programs.
install -d -m 0755 /usr/local/lib/toganomon
install -m 0644 ./*.py /usr/local/lib/toganomon/
chmod 0755 /usr/local/lib/toganomon/toganomon.py /usr/local/lib/toganomon/fetch_wx.py
ln -sf /usr/local/lib/toganomon/toganomon.py /usr/local/bin/toganomon.py
ln -sf /usr/local/lib/toganomon/fetch_wx.py /usr/local/bin/fetch_wx.py
if [ -f /usr/local/bin/finals.py ] && [ ! -L /usr/local/bin/finals.py ]; then
    rm -f /usr/local/bin/finals.py   # where 1.0.0-dev put it
fi
install -D -m 0644 airports.json /usr/local/share/toganomon/airports.json
say "installed $(cd /usr/local/lib/toganomon && echo *.py) in /usr/local/lib/toganomon (toganomon.py and fetch_wx.py linked from /usr/local/bin), airports.json"

if id toganomon >/dev/null 2>&1; then
    say "user toganomon is there"
else
    useradd --system --no-create-home --shell /usr/sbin/nologin toganomon
    say "made user toganomon"
fi
install -d -o toganomon -g toganomon -m 0755 /var/lib/toganomon

# What is rewritten every minute goes to /run (RAM), made again at every boot.
printf '%s\n' 'd /run/toganomon 0755 toganomon toganomon -' 'd /var/log/toganomon 0755 toganomon toganomon -' \
    > /etc/tmpfiles.d/toganomon.conf
systemd-tmpfiles --create /etc/tmpfiles.d/toganomon.conf
say "made /run/toganomon (RAM) and /var/log/toganomon"

# ---- Configuration (kept when it is there) ---------------------------------

if [ -f /etc/toganomon.toml ]; then
    say "kept /etc/toganomon.toml"
else
    if [ "$db" = yes ]; then
        dbline='aircraft_db = "/usr/local/share/tar1090/git-db/db"'
    else
        dbline='# aircraft_db = "/usr/local/share/tar1090/git-db/db"'
    fi
    cat > /etc/toganomon.toml <<EOF
[airport]
icao = "$icao"

[paths]
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "/run/toganomon/state.json"
summary = "/run/toganomon/summary.json"
go_arounds = "/run/toganomon/go-arounds.json"
movements = "/run/toganomon/movements.json"
metar = "/run/toganomon/metar.txt"
history = "/var/lib/toganomon/go_arounds.json"
log = "/var/lib/toganomon/events.log"
movements_log = "/var/lib/toganomon/movements.log"
tracks = "/var/lib/toganomon/tracks"
$dbline
EOF
    chmod 0644 /etc/toganomon.toml
    say "wrote /etc/toganomon.toml ($icao)"
fi

# ---- The ground map for TRACK 3D (a map already there is kept) ------------

if [ -f maps/track3d-map-"$icao".json ]; then
    for f in maps/track3d-map-"$icao".json maps/track3d-map-"$icao"-*.png; do
        [ -e /var/lib/toganomon/"${f#maps/}" ] || install -o toganomon -g toganomon -m 0644 "$f" /var/lib/toganomon/
    done
    say "map for $icao in /var/lib/toganomon"
else
    say "note: no bundled map for $icao; TRACK 3D draws no ground (docs/INSTALL.md: Ground map)"
fi

# ---- The console on lighttpd ----------------------------------------------

cat > /etc/lighttpd/conf-available/89-toganomon.conf <<'EOF'
# toganomon console: the same URLs as docker/nginx.conf
# (written by pi/toganomon-install.sh; it is written again on every run)
server.document-root := "/usr/local/src/toganomon/console"

alias.url += (
  "/toganomon/tracks/" => "/var/lib/toganomon/tracks/",
  "/toganomon/stats/" => "/var/lib/toganomon/stats/",
  "/toganomon/routes/" => "/var/lib/toganomon/routes/",
  "/toganomon/track3d-map-" => "/var/lib/toganomon/track3d-map-",
  "/toganomon/" => "/run/toganomon/",
  "/web/" => "/usr/local/src/toganomon/web/"
)

$HTTP["url"] =~ "^/(index\.html)?$" {
  setenv.add-response-header += ( "Cache-Control" => "no-cache" )
}
# the map images carry ?v= of their content: a week in the browser's cache
$HTTP["url"] =~ "^/toganomon/track3d-map-.*\.png$" {
  setenv.add-response-header += ( "Cache-Control" => "max-age=604800" )
}
else $HTTP["url"] =~ "^/toganomon/" {
  setenv.add-response-header += ( "Cache-Control" => "no-store" )
}
EOF
ln -sfn ../conf-available/89-toganomon.conf /etc/lighttpd/conf-enabled/89-toganomon.conf
if ! lighttpd -tt -f /etc/lighttpd/lighttpd.conf; then
    rm -f /etc/lighttpd/conf-enabled/89-toganomon.conf
    die "lighttpd does not take the configuration (shown above); the console is left off"
fi
systemctl restart lighttpd
say "console on lighttpd at / (tar1090 stays at /tar1090/)"

# ---- Keeping the state over a shutdown ------------------------------------

cat > /etc/systemd/system/toganomon-state.service <<'EOF'
[Unit]
Description=Carry toganomon's state (kept in RAM) over a clean shutdown
After=local-fs.target systemd-tmpfiles-setup.service
Before=cron.service

[Service]
Type=oneshot
RemainAfterExit=yes
# not root: both directories are toganomon's, so a planted symlink gains nothing
User=toganomon
Group=toganomon
# at boot: back into RAM, and off the SD card (a later power cut must not bring it back)
ExecStart=/bin/sh -c 'f=/var/lib/toganomon/state.json; if [ -f "$f" ]; then install -m 0600 "$f" /run/toganomon/state.json && rm -f "$f"; fi'
# at shutdown, after cron has stopped: onto the SD card
ExecStop=/bin/sh -c 'f=/run/toganomon/state.json; if [ -f "$f" ]; then install -m 0600 "$f" /var/lib/toganomon/state.json; fi'

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now --quiet toganomon-state.service
say "toganomon-state.service enabled"

# ---- Flight routes ----------------------------------------------------------

if [ "$routes" = yes ]; then
    install -m 0755 tools/make_routes.py /usr/local/bin/make_routes.py
    if [ -d /var/lib/toganomon/standing-data/.git ]; then
        say "routes: updating the standing data"
        runuser -u toganomon -- /usr/local/bin/make_routes.py --update \
            --src /var/lib/toganomon/standing-data --out /var/lib/toganomon/routes
    else
        say "routes: fetching the standing data (about a minute on a Pi 3B)"
        runuser -u toganomon -- git clone -q --depth 1 --filter=blob:none --sparse \
            https://github.com/vradarserver/standing-data.git /var/lib/toganomon/standing-data
        runuser -u toganomon -- git -C /var/lib/toganomon/standing-data sparse-checkout set routes/schema-01 airports/schema-01
        runuser -u toganomon -- /usr/local/bin/make_routes.py \
            --src /var/lib/toganomon/standing-data --out /var/lib/toganomon/routes
    fi
fi

# ---- The first run, then cron ---------------------------------------------

say "first run: METAR, TAF, toganomon"
runuser -u toganomon -- /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx "$icao" metar /run/toganomon/metar.txt \
    || say "note: no METAR now; cron tries again every 10 minutes"
runuser -u toganomon -- /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx "$icao" taf /run/toganomon/taf.txt \
    || say "note: no TAF now; cron tries again every 30 minutes"
runuser -u toganomon -- /usr/local/bin/toganomon.py -c /etc/toganomon.toml

if [ -f /etc/cron.d/toganomon ]; then
    say "kept /etc/cron.d/toganomon"
else
    cat > /etc/cron.d/toganomon <<EOF
* * * * * toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml >> /var/log/toganomon/toganomon.log 2>&1
*/10 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx $icao metar /run/toganomon/metar.txt >> /var/log/toganomon/wx.log 2>&1
*/30 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx $icao taf /run/toganomon/taf.txt >> /var/log/toganomon/wx.log 2>&1
EOF
    say "wrote /etc/cron.d/toganomon"
fi
if [ "$routes" = yes ] && ! grep -qs make_routes /etc/cron.d/toganomon; then
    echo '17 4 * * * toganomon /usr/local/bin/make_routes.py --update --src /var/lib/toganomon/standing-data --out /var/lib/toganomon/routes >> /var/log/toganomon/routes.log 2>&1' \
        >> /etc/cron.d/toganomon
    say "routes: daily update added to /etc/cron.d/toganomon"
fi

# ---- Check -----------------------------------------------------------------

fails=0
check() {    # URL, expected HTTP status, what it is
    got=$(curl -s -o /dev/null -w '%{http_code}' "http://localhost$1" || true)
    if [ "$got" = "$2" ]; then
        printf '  ok   %-40s %s\n' "$1" "$3"
    else
        printf '  NG   %-40s %s: HTTP %s, expected %s\n' "$1" "$3" "$got" "$2"
        fails=$((fails + 1))
    fi
}
echo "Check:"
rc=0
out=$(runuser -u toganomon -- /usr/local/bin/toganomon.py -c /etc/toganomon.toml --check-config) || rc=$?
printf '%s\n' "$out" | sed 's/^/  /'
[ "$rc" -eq 0 ] || fails=$((fails + 1))
check / 200 "the console"
check /toganomon/summary.json 200 "the summary"
check /toganomon/state.json 403 "the state, not served"
check /tar1090/ 200 "tar1090"
if [ -f /var/lib/toganomon/track3d-map-"$icao".json ]; then
    check /toganomon/track3d-map-"$icao".json 200 "the ground map"
fi
if [ "$routes" = yes ]; then
    check /toganomon/routes/index.json 200 "the routes"
fi
if [ "$fails" -ne 0 ]; then
    die "$fails check(s) failed: see docs/RASPBERRY-PI.md, Troubleshooting"
fi
say "done: open http://<this Pi>/ in a browser"
