# Running toganomon on a Raspberry Pi

A step-by-step install on Raspberry Pi OS Lite, without Docker: readsb,
toganomon and the console, laid out so that what changes every minute
stays in RAM and the SD card only gets the records.

> [!WARNING]
> **Do not expose the Pi to the internet.** The console has no login, and
> tar1090 gives away roughly where your receiver is. Keep it on your LAN,
> or reach it over a VPN.

Checked on:

| | |
|---|---|
| Hardware | Raspberry Pi 3 Model B (1 GB), 16 GB SD card |
| OS | Raspberry Pi OS Lite (64-bit), Debian 13 trixie |
| ADS-B | net-only: Beast from another receiver on the LAN |
| Versions | readsb 3.16.22, tar1090 3.14.1827, lighttpd 1.4.79 |
| Date | 2026-12-07: chapter 1 on a fresh image; after removing everything, chapters 1, 2 and 10 again as written on the same card |

A newer Pi should do as well, but was not tried; a Pi with an SDR attached
is covered in short, not checked here (see [With an SDR on the Pi](#with-an-sdr-on-the-pi)).

How it runs on a Pi 3B (measured): a normal run every minute takes 0.5–2 s
and the worker peaks at about 110 MB; rebuilding the last 24 hours from
traces (the first run with 24 hours of traces) took 46 s.

## Before you start

You need:

- Raspberry Pi OS Lite (64-bit), up to date
  (`sudo apt-get update && sudo apt-get full-upgrade`), booted and on the
  network with internet access (wired or Wi-Fi, as you like).
- SSH login from another computer as a user that can `sudo`. Key
  authentication is recommended.
- The clock set (Raspberry Pi OS keeps it with NTP): toganomon compares
  times in the traces.
- ADS-B data: another receiver's Beast output (TCP 30005) on your LAN, or
  an SDR on the Pi.

`<pi>` below is the Pi's name or address as your computer reaches it,
e.g. `toganomon.local` (the hostname you gave it, with `.local`) or its IP
address.

Check:

```sh
uname -m                                   # aarch64
grep PRETTY /etc/os-release                # Debian GNU/Linux 13 (trixie)
timedatectl | grep synchronized            # System clock synchronized: yes
```

The examples use a receiver at `192.0.2.10`: use your own. The airport is
given to the install script in [chapter 2](#2-toganomon).

## 1. readsb and tar1090

wiedehopf's install script builds readsb and installs tar1090 (the map)
and lighttpd (the web server). On a Pi 3B it took under 5 minutes.

```sh
wget -O /tmp/readsb-install.sh https://github.com/wiedehopf/adsb-scripts/raw/master/readsb-install.sh
less /tmp/readsb-install.sh                # read it first
sudo bash /tmp/readsb-install.sh
```

Without an SDR the script ends with `ERROR: readsb service didn't start.`
and `FATAL: rtlsdr: no supported devices found.` in the log. That is
expected: the next step fixes it.

### Reading another receiver (net-only)

Edit `/etc/default/readsb` (`sudo vi /etc/default/readsb`). Put `#` before
the four option lines the script wrote, so they stay for reference, and add:

```sh
RECEIVER_OPTIONS="--device-type none --net-connector=192.0.2.10,30005,beast_in"
DECODER_OPTIONS="--max-range 450 --write-json-every 1"
NET_OPTIONS="--net --net-ri-port 0 --net-ro-port 30002 --net-sbs-port 30003 --net-bi-port 30004,30104 --net-bo-port 30005"
JSON_OPTIONS="--json-location-accuracy 2 --range-outline-hours 24 --write-json-globe-index"
```

`--write-json-globe-index` is the one toganomon needs: it makes readsb
write the per-aircraft traces. Net-only needs no receiver position.

```sh
sudo systemctl restart readsb
```

### With an SDR on the Pi

Not checked here. The install script sets readsb up for an RTL-SDR as it
is; see [readsb](https://github.com/wiedehopf/readsb) for the position and
the gain. For toganomon add only `--write-json-globe-index` to
`JSON_OPTIONS` in `/etc/default/readsb`, then
`sudo systemctl restart readsb`.

### MLAT

If your readsb also receives MLAT results (from an aggregator's
mlat-client), toganomon lists those movements, marked MLAT, but never
counts them or makes a go-around from them, and keeps their positions
out of the saved tracks. Nothing to set; `[candidates] mlat = false`
leaves them out altogether (see [INSTALL.md](INSTALL.md)). Feeding MLAT
results into readsb depends on the aggregator and is not covered here.

### Check

```sh
systemctl is-active readsb                       # active
sudo journalctl -u readsb -n 5 --no-pager        # net-only: "Connection established: 192.0.2.10 port 30005"
ls -l /run/readsb/aircraft.json                  # rewritten every second
ls /run/readsb/traces | head -3                  # 00 01 02
```

After 5 minutes `find /run/readsb/traces -name 'trace_full_*' | wc -l` is
more than 0, and `http://<pi>/tar1090/` shows the aircraft.

## 2. toganomon

The clone stays at `/usr/local/src/toganomon`: the console is served from
it. Then the install script, with the airport's ICAO code (one in
[`airports.json`](../airports.json): RJFF, RJBB, RJTT, KLAX, KJFK; for
another, see [AIRPORTS.md](AIRPORTS.md)):

```sh
sudo git clone https://github.com/tanyorg/toganomon.git /usr/local/src/toganomon
less /usr/local/src/toganomon/pi/toganomon-install.sh      # read it first
sudo sh /usr/local/src/toganomon/pi/toganomon-install.sh RJFF
```

It first checks what has to be there (readsb running and writing traces,
tar1090, lighttpd) and stops, changing nothing, if something is missing.
Then, telling each step as it goes:

- the programs to `/usr/local/bin`, a system user `toganomon`,
  `/var/lib/toganomon` for the records, `/run/toganomon` (RAM) for what
  changes every minute;
- `/etc/toganomon.toml` and `/etc/cron.d/toganomon` (toganomon every
  minute, the METAR every 10 and the TAF every 30 minutes);
- the airport's ground map for TRACK 3D;
- the console on lighttpd ([chapter 3](#3-the-console));
- the flight routes ([chapter 4](#4-flight-routes));
- `toganomon-state.service`, which keeps the state over a shutdown
  ([chapter 6](#6-keeping-writes-off-the-sd-card));
- a first run with the weather, then a check of the URLs.

Each step is in the [appendix](#appendix-what-the-install-script-does),
as commands to type by hand. On a Pi 3B the script takes about a minute,
most of it the routes. It ends:

```
Check:
  ok   /                                        the console
  ok   /toganomon/summary.json                  the summary
  ok   /toganomon/state.json                    the state, not served
  ok   /tar1090/                                tar1090
  ok   /toganomon/track3d-map-RJFF.json         the ground map
  ok   /toganomon/routes/index.json             the routes
toganomon-install: done: open http://<this Pi>/ in a browser
```

### Check

```sh
ls -l --time-style=+%T /run/toganomon/summary.json   # the time moves on every minute
cat /var/log/toganomon/toganomon.log                 # empty: errors only
```

Saved tracks (`/var/lib/toganomon/tracks/`) appear a few minutes after the
first arrival or departure, once readsb's `trace_full` covers it. The
daily statistics (`/var/lib/toganomon/stats/`, the STATS page) start with
the first one too.

### An airport not in airports.json

The script stops on an airport it does not know. Draft the airport's data
from [OurAirports](https://ourairports.com/data/) (public domain) on the Pi
itself: its reference point, elevation and runways, in the format of
`airports.json` (the two files are about 16 MB):

```sh
cd /tmp
wget https://davidmegginson.github.io/ourairports-data/airports.csv https://davidmegginson.github.io/ourairports-data/runways.csv
python3 /usr/local/src/toganomon/tools/make_airports.py airports.csv runways.csv <ICAO> > airports-<ICAO>.json
less airports-<ICAO>.json
sudo install -m 0644 airports-<ICAO>.json /etc/toganomon-airports.json
```

Look at what it drafted: `arp` (the reference point), `elevation_ft`,
and one entry per runway, or per group of parallel runways less than 1 km
apart, sharing one gate. Runways it left out (helipads, closed ones,
those without both threshold positions) are reported as it runs.

Then the configuration, pointing to that file, and the script without the
ICAO code: it takes the airport from the configuration and reads it as
toganomon does before changing anything.

```sh
sudo vi /etc/toganomon.toml
```

```toml
[airport]
icao = "<ICAO>"

[paths]
airports = "/etc/toganomon-airports.json"
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "/run/toganomon/state.json"
summary = "/run/toganomon/summary.json"
go_arounds = "/run/toganomon/go-arounds.json"
movements = "/run/toganomon/movements.json"
metar = "/run/toganomon/metar.txt"
metar_archive = "/var/lib/toganomon/wx"
history = "/var/lib/toganomon/go_arounds.json"
log = "/var/lib/toganomon/events.log"
movements_log = "/var/lib/toganomon/movements.log"
tracks = "/var/lib/toganomon/tracks"
aircraft_db = "/usr/local/share/tar1090/git-db/db"
```

```sh
sudo sh /usr/local/src/toganomon/pi/toganomon-install.sh
```

The draft is a start, not a checked entry. After some hours of traffic,
compare it with what the aircraft actually fly:

```sh
sudo -u toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml --check-runways
```

It measures the passes through each runway's gate and prints the measured
true track and centreline offset, with OK or CHECK. Correct a CHECK in
`/etc/toganomon-airports.json` (`sudo vi`); toganomon reads it again on its
next run. More on the entries: [AIRPORTS.md](AIRPORTS.md).

#### A ground map for it

There is no bundled ground map for such an airport: TRACK 3D draws its
tracks and live sky without the land until you make one. Make it on
another Linux computer (it took 0.4 GB of memory for Naha and 1.1 GB for
Fukuoka, more than a Pi 3B has to spare), from OpenStreetMap coastlines
(one query to the Overpass API, up to about 100 MB; a minute or two;
for many airports use the downloaded file instead, `--shp`: see
[INSTALL.md](INSTALL.md#ground-map-for-track-3d-optional)).
`<lat> <lon>` is the `arp` in `/etc/toganomon-airports.json`:

```sh
git clone https://github.com/tanyorg/toganomon.git
cd toganomon
sudo apt install python3-pil
mkdir map-out
python3 tools/make_track3d_map.py --icao <ICAO> --arp <lat> <lon> --fetch -o map-out
scp map-out/track3d-map-<ICAO>* <user>@<pi>:/tmp/     # <user>: your login on the Pi
```

It writes `track3d-map-<ICAO>.json` and two images (600 km and 100 km
square). Then on the Pi:

```sh
sudo install -o toganomon -g toganomon -m 0644 /tmp/track3d-map-<ICAO>* /var/lib/toganomon/
curl -s http://localhost/toganomon/track3d-map-<ICAO>.json | head -c 60; echo   # {"arp": ...
```

Reload the console: the land and sea are under TRACK 3D. The install
script keeps a map that is there. More (layers, Docker):
[INSTALL.md](INSTALL.md#ground-map-for-track-3d-optional).

## 3. The console

Open `http://<pi>/` in a browser: the header with the airport, the clocks
and the METAR, LAST 24H and MOVEMENTS filling up, tar1090's map under the
windows. **tar1090 | 3D** in the header switches the ground to TRACK 3D's
live sky over the land and sea. The full tour: [CONSOLE.md](CONSOLE.md).

The console takes the site's `/` on lighttpd (tar1090 stays at
`/tar1090/`): if lighttpd already serves something else at `/`, that page
is no longer reached. The setting is
`/etc/lighttpd/conf-available/89-toganomon.conf`; the script writes it
again on every run.

The bundled ground maps cover the airports in `airports.json`. A map you
made yourself (for another airport, see
[INSTALL.md](INSTALL.md#ground-map-for-track-3d-optional)) goes to
`/var/lib/toganomon/`, and the script leaves it as it is.

### COVERAGE (optional)

TRACK 3D's **COVERAGE** shows the gaps in the saved ADS-B tracks around
the airport (an estimate of where the receiver loses aircraft). It is
off by default, because its picture shows where the receiver is (the
holes come from the terrain and buildings around it): keep it to
yourself. To turn it on, add this at the end of `/etc/toganomon.toml`
(the install script keeps the file):

```sh
sudo vi /etc/toganomon.toml
```

```toml
[tracks]
keep_days = 30
coverage = true
```

toganomon reads the file on its next run (cron, every minute): no
restart. Within a minute `coverage.json`, `coverage.kml` and
`coverage-low.kml` appear in `/var/lib/toganomon/tracks/`; reload the
console, and **COVERAGE** is in TRACK 3D's top row (on the live sky too).
`keep_days` is how many days of tracks are kept (7 without it): more days
fill the picture in. It is summed from this airport's arrivals and
departures (15 minutes each), so it starts thin and grows over days.

The files are made again at most once an hour, so the card sees little
more (chapter 6). To lay them over tar1090's map too, see
[Turning on COVERAGE](INSTALL.md#turning-on-coverage), step 4 (installed
tar1090; the URL `/toganomon/tracks/` is right for this layout).
`coverage = false` turns it off and deletes the files at the next run.

## 4. Flight routes

A flight's route by its callsign (RJTT→RJFF) in MOVEMENTS, TRACKED
AIRCRAFT and TRACK 3D's labels, from
[Virtual Radar Server's standing data](https://github.com/vradarserver/standing-data)
(CC0). The script fetches the data to `/var/lib/toganomon/standing-data`
and builds the routes (on a Pi 3B: 10 s for the data, 33 s for 1,539
files); cron updates them once a day at 04:17, rewriting only the files
that changed. To leave them out, give `--no-routes`.

A route is timetable data: one the flight contradicts is marked (see
[CONSOLE.md](CONSOLE.md#routes)).

## 5. The first hour

What looks missing at first, and is not:

- **LAST 24H** counts from the start (it says SINCE): readsb only keeps
  what it received since it started.
- **TRACK 3D** has no movement of the day to pick until the first track
  is saved, a few minutes after the first arrival or departure. Its live
  sky (**tar1090 | 3D**, or a TRACKED AIRCRAFT row's **3D**) works at once.
- The **TAF** shows after the first fetch (the install script's first run, then
  on the hour and half hour).
- **GO-AROUNDS** says NO GO-AROUNDS YET: they are not frequent.

## 6. Keeping writes off the SD card

What the layout above keeps in RAM, and what goes to the card:

| In RAM (`/run`) | On the SD card (`/var/lib/toganomon`) |
|---|---|
| the state and the console's JSON, rewritten every minute | the go-around history, the movements log, the saved tracks, the weather archive: appended when something happens; the day's statistics (`stats/`, about 12 KB): rewritten when a movement is added; the routes: rewritten when the data changes; the map; COVERAGE, if on: at most once an hour |

Raspberry Pi OS does its part already: the journal is kept in RAM
(`Storage=volatile`) and swap is zram. Nothing more to set on the OS side.

Measured on the Pi 3B (RJFF, 2026-12-07, two hours of normal running):
**about 2.4 MB an hour written to the card, about 60 MB a day**, in about
7 writes a minute. To measure it yourself, take these twice, some hours
apart:

```sh
date +%s; cat /sys/block/mmcblk0/stat    # field 7: 512-byte sectors written since boot
cat /sys/fs/ext4/mmcblk0p2/lifetime_write_kbytes
```

### Keeping the state over a shutdown

The state (in RAM) holds the last 24 hours of movements, which LAST 24H
and a go-around's outcome are worked out from. `toganomon-state.service`,
set up by the install script, writes it to the card once at shutdown and
brings it back at boot, then deletes the copy on the card:

```sh
systemctl is-active toganomon-state.service      # active
```

After a clean shutdown and boot, LAST 24H goes on from before and a
go-around waiting for its outcome is still judged. After a power cut the
state starts empty: LAST 24H counts from then (it says SINCE), a landing
already seen is kept, and a go-around still waiting settles as OUTCOME
UNKNOWN rather than a wrong NOT LANDED.

[INSTALL.md](INSTALL.md) keeps the state on disk, for a host whose
traces outlive a restart of toganomon.

## 7. Updating

```sh
sudo git -C /usr/local/src/toganomon pull
sudo sh /usr/local/src/toganomon/pi/toganomon-install.sh
```

Run again, the script installs the new programs and keeps
`/etc/toganomon.toml` and `/etc/cron.d/toganomon` as they are (the
airport comes from the configuration). It checks the configuration first
and stops if it cannot be read, and ends with `--check-config` (one line
for each thing a run needs). The console is served from the
clone: reload the page. A ground map already in `/var/lib/toganomon` is
kept: to take a newer bundled one, delete
`/var/lib/toganomon/track3d-map-<ICAO>*` and run the script again. The
[releases](https://github.com/tanyorg/toganomon/releases) say what changed.

## 8. Switching off

Shut the Pi down before you cut the power (`sudo shutdown -h now`, wait
for the green LED to stop): a card being written to when the power goes
is how SD cards get corrupted. A clean shutdown also keeps the state
([Keeping the state over a shutdown](#keeping-the-state-over-a-shutdown)).

## 9. Troubleshooting

| What you see | Why, and what to do |
|---|---|
| The install script ends with `ERROR: readsb service didn't start.` | No SDR: expected before the net-only step of chapter 1 |
| `No journal files were opened due to insufficient permissions` | `journalctl` needs `sudo` |
| `fatal: could not create work tree dir ...: Permission denied` | the directory belongs to another user: check the path against the guide |
| `toganomon-install: ...` and it stops | what it says is missing (readsb, its traces, tar1090, lighttpd); nothing was changed: fix it and run it again |
| `<ICAO> is not in airports.json` | write the configuration first: [An airport not in airports.json](#an-airport-not-in-airportsjson) |
| `ICAO: parameter null or not set` | typing the appendix in a new shell: run `ICAO=...` again |
| TRACK 3D: `Live needs the airport's reference point` | an older toganomon: update ([chapter 7](#7-updating)) |
| The console's header stays empty | `curl -s http://localhost/toganomon/summary.json`; then `/var/log/toganomon/toganomon.log` |
| Anything else | `sudo -u toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml --check-config`: one line for each thing a run needs (the script ran it at its end too) |

More, for toganomon itself: [INSTALL.md](INSTALL.md#11-troubleshooting).

## 10. Removing it

```sh
cd ~
sudo sh /usr/local/src/toganomon/pi/toganomon-uninstall.sh
```

It lists what it will remove and waits for `y`. It removes the state
unit, the cron jobs, the lighttpd module, the programs, the clone and what
is in `/run` and `/var/log`, then lists anything named toganomon still
left. What you wrote or collected stays, for a later install to go on
with: the configuration (`/etc/toganomon.toml` and, for an airport not in
`airports.json`, `/etc/toganomon-airports.json`), the records
(`/var/lib/toganomon`) and the toganomon user that owns them. `--purge`
removes them too. Running it again is safe.

The install script, run again later, uses the kept `/etc/toganomon.toml`
(it stops if you give it another airport: remove the file first, or use
`--purge`) and goes on with the kept records and standing data.

readsb, tar1090 and lighttpd stay: other things may use them (a feeder,
another web page). If you set them up only for toganomon and want them
gone too, see their own projects: [tar1090](https://github.com/wiedehopf/tar1090)
has an uninstall script; readsb, installed by
[adsb-scripts](https://github.com/wiedehopf/adsb-scripts)' readsb-install.sh,
has none.

## Appendix: what the install script does

The same steps as `pi/toganomon-install.sh`, to type by hand or to read
what it does. The script also checks what must be there first, keeps an
existing configuration and cron file, and ends with a check of the URLs.

### Programs, user, configuration

First the airport, by its ICAO code. The commands below use it as
`$ICAO`: set it in the shell you type them in (an airport in
[`airports.json`](../airports.json): RJFF, RJBB, RJTT, KLAX, KJFK; for
another, see [AIRPORTS.md](AIRPORTS.md)):

```sh
ICAO=RJFF
```

A new login forgets it: if a command stops with
`ICAO: parameter null or not set`, set it again. That stop is on purpose
(`${ICAO:?}`): nothing is written with an empty airport.

```sh
sudo git clone https://github.com/tanyorg/toganomon.git /usr/local/src/toganomon
cd /usr/local/src/toganomon
sudo install -d -m 0755 /usr/local/lib/toganomon
sudo install -m 0644 ./*.py /usr/local/lib/toganomon/
sudo chmod 0755 /usr/local/lib/toganomon/toganomon.py /usr/local/lib/toganomon/fetch_wx.py
sudo ln -sf /usr/local/lib/toganomon/toganomon.py /usr/local/lib/toganomon/fetch_wx.py /usr/local/bin/
sudo install -D -m 0644 airports.json /usr/local/share/toganomon/airports.json

id toganomon 2>/dev/null || sudo useradd --system --no-create-home --shell /usr/sbin/nologin toganomon
sudo install -d -o toganomon -g toganomon -m 0755 /var/lib/toganomon
```

What is rewritten every minute goes to `/run/toganomon`, in RAM; `/run`
is emptied at every boot, so systemd makes the directory again:

```sh
printf '%s\n' 'd /run/toganomon 0755 toganomon toganomon -' 'd /var/log/toganomon 0755 toganomon toganomon -' \
  | sudo tee /etc/tmpfiles.d/toganomon.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/toganomon.conf
```

The configuration:

```sh
sudo tee /etc/toganomon.toml > /dev/null <<EOF
[airport]
icao = "${ICAO:?}"

[paths]
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "/run/toganomon/state.json"
summary = "/run/toganomon/summary.json"
go_arounds = "/run/toganomon/go-arounds.json"
movements = "/run/toganomon/movements.json"
metar = "/run/toganomon/metar.txt"
metar_archive = "/var/lib/toganomon/wx"
history = "/var/lib/toganomon/go_arounds.json"
log = "/var/lib/toganomon/events.log"
movements_log = "/var/lib/toganomon/movements.log"
tracks = "/var/lib/toganomon/tracks"
aircraft_db = "/usr/local/share/tar1090/git-db/db"
EOF
```

The first run by hand, with the weather (from NOAA):

```sh
sudo -u toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx "${ICAO:?}" metar /run/toganomon/metar.txt
sudo -u toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx "${ICAO:?}" taf /run/toganomon/taf.txt
sudo -u toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml
python3 -m json.tool /run/toganomon/summary.json
```

Then every minute, the METAR every 10 and the TAF every 30 minutes:

```sh
sudo tee /etc/cron.d/toganomon > /dev/null <<EOF
* * * * * toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml >> /var/log/toganomon/toganomon.log 2>&1
*/10 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx ${ICAO:?} metar /run/toganomon/metar.txt >> /var/log/toganomon/wx.log 2>&1
*/30 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx ${ICAO:?} taf /run/toganomon/taf.txt >> /var/log/toganomon/wx.log 2>&1
EOF
```

#### Check

```sh
cat /etc/cron.d/toganomon                            # your airport in the two fetch_wx.py lines
ls -l --time-style=+%T /run/toganomon/summary.json   # the time moves on every minute
cat /var/log/toganomon/toganomon.log                 # empty: errors only
```

Saved tracks (`/var/lib/toganomon/tracks/`) appear a few minutes after the
first arrival or departure, once readsb's `trace_full` covers it. The
daily statistics (`/var/lib/toganomon/stats/`, the STATS page) start with
the first one too.

### Ground map and console

The ground map TRACK 3D draws under the aircraft comes with the airports
in `airports.json` (in `maps/`). Copy the airport's map next to the
records; `-n` keeps a map you made yourself (for another airport, see
[INSTALL.md](INSTALL.md#ground-map-for-track-3d-optional)):

```sh
cd /usr/local/src/toganomon
sudo -u toganomon cp -n maps/track3d-map-"${ICAO:?}".json maps/track3d-map-"${ICAO:?}"-*.png /var/lib/toganomon/
```

lighttpd, installed with tar1090, serves the console straight from the
clone and the output directories, at the same URLs as the Docker setup:

```sh
sudo tee /etc/lighttpd/conf-available/89-toganomon.conf > /dev/null <<'EOF'
# toganomon console: the same URLs as docker/nginx.conf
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
sudo lighty-enable-mod toganomon
sudo lighttpd -tt -f /etc/lighttpd/lighttpd.conf && sudo systemctl restart lighttpd
```

The more specific aliases come first: lighttpd takes the first that
matches. tar1090 stays at `/tar1090/`. To undo:
`sudo lighty-disable-mod toganomon && sudo systemctl restart lighttpd`.

#### Check

```sh
curl -sI http://localhost/ | head -1                              # 200 OK
curl -s http://localhost/toganomon/summary.json | head -c 80; echo
curl -sI http://localhost/toganomon/state.json | head -1          # 403: the state is not served
curl -s http://localhost/toganomon/track3d-map-"${ICAO:?}".json | head -c 60; echo   # {"arp": ...
```

Open `http://<pi>/` in a browser: the header with the airport, the clocks
and the METAR, LAST 24H and MOVEMENTS filling up, tar1090's map under the
windows. **tar1090 | 3D** in the header switches the ground to TRACK 3D's
live sky over the land and sea. The full tour: [CONSOLE.md](CONSOLE.md).

### Flight routes

A flight's route by its callsign (RJTT→RJFF) in MOVEMENTS, TRACKED
AIRCRAFT and TRACK 3D's labels, from
[Virtual Radar Server's standing data](https://github.com/vradarserver/standing-data)
(CC0). The data goes next to the records, where the Docker setup keeps it
too:

```sh
cd /usr/local/src/toganomon
sudo install -m 0755 tools/make_routes.py /usr/local/bin/make_routes.py
sudo -u toganomon git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/vradarserver/standing-data.git /var/lib/toganomon/standing-data
sudo -u toganomon git -C /var/lib/toganomon/standing-data sparse-checkout set routes/schema-01 airports/schema-01
sudo -u toganomon /usr/local/bin/make_routes.py --src /var/lib/toganomon/standing-data --out /var/lib/toganomon/routes
```

On a Pi 3B the clone took 3 s, the sparse checkout 7 s (6 MB) and
`make_routes.py` 33 s (1,539 files). Then once a day; it pulls the data
and rewrites only the files that changed:

```sh
echo '17 4 * * * toganomon /usr/local/bin/make_routes.py --update --src /var/lib/toganomon/standing-data --out /var/lib/toganomon/routes >> /var/log/toganomon/routes.log 2>&1' \
  | sudo tee -a /etc/cron.d/toganomon
curl -s http://localhost/toganomon/routes/index.json; echo     # {"airlines": ..., "routes": ...}
```

Reload the console: MOVEMENTS gets a ROUTE column. A route is timetable
data: one the flight contradicts is marked (see
[CONSOLE.md](CONSOLE.md#routes)).

### The state unit

The state (in RAM) holds the last 24 hours of movements, which LAST 24H
and a go-around's outcome are worked out from. This unit writes it to the
card once at shutdown and brings it back at boot, then deletes the copy on
the card:

```sh
sudo tee /etc/systemd/system/toganomon-state.service > /dev/null <<'EOF'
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
sudo systemctl daemon-reload
sudo systemctl enable --now toganomon-state.service
systemctl is-active toganomon-state.service      # active
```
