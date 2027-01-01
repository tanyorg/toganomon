# Installing and configuring toganomon

This is the manual install, for adding toganomon to a readsb you already
run, without Docker. Most people want the Docker quick start in the
[README](../README.md#quick-start-docker); the configuration keys below apply
there too (mount your own file at `/etc/toganomon.toml`).

## 1. Requirements

| What | Requirement |
|---|---|
| OS | Linux (tested on Debian 12 and Ubuntu 24.04) |
| Python | 3.11 or later, standard library only (`tomllib` sets the lower bound) |
| ADS-B decoder | [readsb](https://github.com/wiedehopf/readsb) (wiedehopf's). The receiver (SDR) need not be on the same host (net-only, below) |
| Web server | Optional, only to view the results in a browser (static files, section 8) |
| METAR | Optional: a file holding the raw METAR text. How you fetch it is up to you (section 5) |
| Aircraft database | Optional: [tar1090-db](https://github.com/wiedehopf/tar1090-db), for registration and type (installed with tar1090) |

Check:

```sh
python3 --version          # 3.11 or later
```

## 2. Preparing readsb

toganomon only reads two kinds of files that readsb writes; it never
talks to readsb.

| File | readsb option | Used for |
|---|---|---|
| `<json dir>/aircraft.json` | `--write-json <json dir>` | aircraft currently received (read on every run) |
| `<json dir>/traces/<xx>/trace_full_<hex>.json`, `trace_recent_<hex>.json` | `--write-json-globe-index` | per-aircraft tracks (arrivals, departures, go-arounds) |

wiedehopf's install script (`readsb-install.sh`) needs `curl` and `wget`. A
minimal Debian 12 has no curl, and the script then stops while installing
tar1090. Install both first:

```sh
sudo apt-get install -y curl wget
```

The readsb systemd unit already passes `--write-json /run/readsb`. Only add
`--write-json-globe-index` to `JSON_OPTIONS` in `/etc/default/readsb`:

```sh
JSON_OPTIONS="... --write-json /run/readsb --write-json-globe-index"
```

### Receiver on another host (net-only)

A host without an SDR produces the same files from another readsb's or
dump1090's Beast output (30005/tcp). The install script writes settings for
an rtlsdr device, so without one readsb keeps failing to start. Edit
`/etc/default/readsb`, then `sudo systemctl restart readsb`:

```sh
RECEIVER_OPTIONS="--device-type none --net-connector=192.0.2.10,30005,beast_in"
DECODER_OPTIONS="--max-range 450 --write-json-every 1"
NET_OPTIONS="--net --net-ri-port 0 --net-ro-port 30002 --net-sbs-port 30003 --net-bi-port 30004,30104 --net-bo-port 30005"
JSON_OPTIONS="--json-location-accuracy 2 --range-outline-hours 24 --write-json-globe-index"
```

Check:

```sh
ls -l /run/readsb/aircraft.json                       # updated every second
ls /run/readsb/traces | head                          # directories 00 .. ff
find /run/readsb/traces -name 'trace_full_*' | head
```

Note: readsb rewrites `trace_full_*` only every few minutes, sometimes more
than 10 minutes apart. This is why a go-around track starts short and grows
later (see `done` in section 7).

## 3. Installation

```sh
sudo install -d -m 0755 /usr/local/lib/toganomon
sudo install -m 0644 ./*.py /usr/local/lib/toganomon/     # toganomon.py and the modules it imports
sudo chmod 0755 /usr/local/lib/toganomon/toganomon.py /usr/local/lib/toganomon/fetch_wx.py
sudo ln -sf /usr/local/lib/toganomon/toganomon.py /usr/local/bin/toganomon.py
sudo install -D -m 0644 airports.json /usr/local/share/toganomon/airports.json
sudo install -m 0644 examples/rjff.toml /etc/toganomon.toml    # edit it as in section 4
```

The modules (`common.py`, `airport.py`, `gates.py`, `finals.py`,
`history.py`, `stats.py`, `catch.py`, `tracks.py`) are imported from the directory
`toganomon.py` really is in: keep them together, and link to
`toganomon.py` rather than copy it alone. `airports.json` is looked for
next to the script, then in
`/usr/local/share/toganomon/` (or set `[paths] airports`).

The user that runs it must be able to read readsb's files (readsb writes
them world-readable) and to write the outputs. It need not be root. A
dedicated user, for example:

```sh
sudo useradd --system --no-create-home --shell /usr/sbin/nologin toganomon
sudo install -d -o toganomon -g toganomon -m 0755 /var/lib/toganomon /var/www/html/toganomon /var/log/toganomon
```

An output directory is created on the first run when its parent is
writable (as root you need not create them). The state and the history are
written 0600, the public JSON files 0644.

## 4. Configuration (`/etc/toganomon.toml`)

This file is the only thing that differs between airports. An unknown
section or key is an error, so a misspelling does not go unnoticed. Omitted
keys take the defaults shown below.

### `[airport]` (required)

```toml
[airport]
icao = "RJFF"
# arp = [33.585899, 130.451004]  # aerodrome reference point (lat, lon), e.g. from AIP AD 2.2
# elevation_ft = 32              # aerodrome elevation; the gate altitudes are above it
```

For an airport in `airports.json`, `icao` is all it takes: `arp`,
`elevation_ft` and the runways come from its entry, and anything given
here wins over it. For another airport `arp` and `[[runway]]` are
required, and `elevation_ft` is 0 unless given.

### `[[runway]]` (one or more; optional for an airport in airports.json)

One per runway, or per group of closely spaced parallel runways (one gate
for both, ends without L/R).

```toml
[[runway]]
ends = ["16", "34"]              # the two designators
true_track = 150.3               # TRUE track when landing on the first of ends (not magnetic)
center = [33.586069, 130.4492]   # default: the ARP; with several runways, each one's centre
gate_along_km = 6.0              # from the centre, each way along the runway
gate_cross_km = 1.1              # from the extended centreline, each side
length_m = 2800                  # for display only
```

- `true_track`: the magnetic heading (designator × 10) is off by the
  variation, about 7° in Japan. Take the true bearing from the AIP, or from
  the two threshold positions (`tools/make_airports.py` does this with
  OurAirports data).
- The gate is a box around the extended centreline. Points inside it,
  flying along the runway and below the `[gate]` altitudes, are examined.
- Given `[[runway]]` entries replace the runways of `airports.json`
  entirely.
- Check them with `--check-runways` (section 7).

### `[gate]` (defaults)

```toml
[gate]
arr_alt_ft = 1000           # descending below this -> arrival
dep_alt_ft = 2000           # climbing below this -> departure
track_tol_deg = 20.0        # tolerance against the runway direction
rate_fpm = 200              # vertical rate that counts as descending / climbing
```

The altitudes are heights above the airport elevation. They are compared
with ADS-B pressure altitudes, corrected with the QNH when a METAR is
available (section 5).

A departure point also needs a real climb: the altitude must rise 200 ft
within the next 30 s. A single noisy vertical rate on a gusty final then
cannot fake a departure, and with it a go-around. These two values are
constants in the script, not configuration.

### `[go_around]` (defaults)

```toml
[go_around]
min_gs_kt = 60              # slower finals never make a go-around
exclude_categories = ["A7"] # emitter categories that never do (A7 = rotorcraft)
ma_max_ft = 2000            # a final given up before the gate: down to this height above the airport or lower
ma_climb_ft = 500           # ... and climbing this much above its lowest point
ma_within_s = 240           # ... within this many seconds of it
ma_final_km = 15.0          # a final reaches this far from the runway's centre
```

`window_s` and `missed_approach` drove 0.12's detection (an arrival and a
departure paired); 1.0 no longer uses them. An older configuration with
them still works, and `--check-config` lists them as keys to remove.

### `[candidates]` (defaults)

```toml
[candidates]
radius_km = 15.0            # only read the tracks of aircraft within this distance of the airport
max_alt_ft = 6000           # ... and at or below this height above the airport (and for 5 minutes after)
mlat = true                 # list movements seen only by MLAT (never counted, never a go-around)
```

Keep `max_alt_ft` well above the departure gate altitude. A departure first
received while climbing can be some 3000 ft higher at the next run, one
minute later.

`mlat` matters when readsb also gets MLAT results (an aircraft that sends
Mode S but no ADS-B position). MLAT positions are coarser and come every
few seconds, and at low height they can be tens of seconds old or jump by
kilometres (RJFF, 2026-12-01: a quarter of the MLAT positions below 3000 ft
were over 10 s old). So toganomon never counts them or makes a go-around
from them:

- `true` (default): such arrivals and departures are listed (`"src": "mlat"`,
  MLAT in the MOVEMENTS window) but not counted in the summary's arrivals
  and departures (`arrivals_mlat` / `departures_mlat` instead, MLAT ONLY in
  LAST 24H).
- `false`: MLAT is left out altogether.

Before 2026-12 MLAT was used like ADS-B, also for go-arounds.

### `[tracks]` (defaults)

```toml
[tracks]
keep_days = 7               # days of saved movement tracks (TRACK 3D); 0 = save none
coverage = false            # TRACK 3D COVERAGE: gaps in the saved ADS-B tracks
```

Each arrival and departure is appended to `tracks/tracks-YYYY-MM-DD.jsonl`
(next to `summary` unless `[paths] tracks` says otherwise; UTC day of the
movement) once readsb's `trace_full` covers its window, so a few minutes
late. An aircraft no longer received (an arrival on the ground, out of the
receiver's sight) is saved 5 minutes after its last position, from
`trace_full` and the newer points of `trace_recent` (readsb may not rewrite
`trace_full` of such an aircraft for half an hour); otherwise what there is
is saved after an hour. Day files
older than `keep_days` are deleted, and `tracks/days.json` lists the days
there are (TRACK 3D's day list). About 2 MB a day at an airport of some
300 movements.

`coverage = true` also sums the gaps in the saved ADS-B tracks (an
estimate of where the receiver lost aircraft): cells of 2 km × 2 km
(north-up, from the airport's reference point) × 1000 ft (above the
airport), with the seconds of ADS-B positions and of gaps of 60 s or
more between them (on the straight line between the two positions), and
the number of tracks through each cell (cells fewer than 3 tracks went
through are left out). Only ADS-B positions are used: MLAT positions are
skipped (they come from the MLAT network, whose terms do not allow
passing them on), and tracks without any ADS-B position are left out.
The saved tracks are this airport's arrivals and departures only, 15
minutes of each: overflights and other airports' traffic are not
counted, so the picture is good along the airport's routes and thin away
from them. Each UTC day gets `tracks/coverage-YYYY-MM-DD.json` (made
again when its day file changes, a few days per run when catching up);
their sum, `tracks/coverage.json`, is written at most once an hour and
read by the console, with `tracks/coverage.kml` (every height) and
`tracks/coverage-low.kml` (below 5000 ft): each column of cells
flattened to a square, from 15 % lost, for a map. Turning it off deletes
these files. No receiver position is read or written, but the picture
shows where the receiver is. Step by step, tar1090 included: [Turning on
COVERAGE](#turning-on-coverage).


### `[finals]` (defaults)

```toml
[finals]
window_s = 1800             # the recent trace recomputed every run (900-7200 s)
look_s = 180                # a final lost low waits this long for a climb (60-900 s)
glide_drift = true          # learn each runway end's glide angle (see below)
glide_deg = {}              # angles set by hand, e.g. { "16R" = 3.45 }; they win
```

toganomon decides each final by how it ends (`finals.py`): landed,
go-around, touch-and-go, go-around or touch-and-go when the receiver did
not see the touchdown zone, left the final, or not decided yet. Every run
recomputes the finals of the aircraft near and low in the last `window_s`
from their traces.

A final the receiver loses low (most landings: the last points are a
little before the runway) is a landing once `look_s` has passed without
it being seen again climbing; one seen climbing is decided at once. A
shorter `look_s` decides landings sooner; replays of several receivers
lost no go-around down to 120 s and lost some at 60 s. The default, 180 s,
keeps a minute above that.
Docker: `TOGANOMON_FINALS_LOOK_S`.

A final is an aircraft coming down a band around each runway end's glide
path, 3 degrees by default. With `glide_drift` the angle of each end is
learned from the long finals that landed, like ntpd's drift: once a day,
an end with 30 or more of them in the last 7 days takes their median
(kept between 2.5 and 3.8 degrees), stored in `glide-drift.json` next to
the go-around history (it must outlive a reboot; before 1.0 it was next to
the state, and is read from there once). The angle in use moves towards that median by at most 0.1
degree a day; once it has reached it, it settles there, and a median 0.4
degree or more from the settled angle is not followed but logged every
day: a runway's glide path does not move, so heights that seem to (a
receiver or QNH correction going wrong) are reported, not learned. A
change of 0.1 degree or more, and an end held at the edge of that range,
are logged too. Nothing needs setting for most airports; to fix
an end's angle (say, from its approach chart), set it in `glide_deg`.
Each final says the angle its runway end was judged with (`glide_deg`,
`glide_src`: fixed, drift or default) and, for a long final that landed,
the angle it measured (`approach_deg`).

The last day's finals are kept in the state (a new or lost state rebuilds
them once from the last day of the traces, as the movements are), one
entry each, the ones still open last. Each
says how it ended and why, when that became final (`final`, `final_t`),
the time it was counted as an arrival in the gate
(`gate_t`, the gate's own test; none for a go-around given up before the
gate, which the lists call a missed approach) and, for a go-around, the final that came next (`next`) and
its place among repeated ones (`series`, `series_n`). The movements, the
summary and the go-around history are made from the finals: a landed final is an arrival, a go-around one row; a final still
open past the gate is an arrival for now (`"decided": false`), as the gate
would count it; its arrival or go-around row keeps the same `gate_t`. A go-around's outcome is its next final (landed, again,
not landed within an hour). A go-around the 0.12 detection already put in
the history is taken over (it keeps its id). Each go-around also says how
the final ended and why (`kind`, `reason`), how low it came (`low_ft`,
`low_km`) and its place among repeated ones (`series_n`). The STATS day
files count the same way: a landing when the finals decide it (at its
gate time), a go-around once, not as an arrival and a departure as 0.12
counted it; days counted before 1.0, and days `--stats-backfill` rebuilds
from the movements log (the gate passes), keep 0.12's way.


### `[stats]` (defaults)

```toml
[stats]
keep_days = 35              # days of daily statistics (the STATS page); 0 = keep them all
```

The console's STATS page reads one file per UTC day,
`stats/stats-YYYY-MM-DD.json`, next to `tracks/` (where the records are
kept on disk) unless `[paths] stats` says otherwise. Each run adds the
movements and go-arounds that are new since the last run: arrivals and
departures in 5-minute bins by runway (MLAT ones apart), the movements
of each airline in the same bins, with `aircraft_db` set those of each
aircraft type too, and the go-arounds. A day file is
written through its day and left alone after it, about 12 KB at an
airport of some 400 movements a day. Older day files than `keep_days`
are deleted (0 keeps them all) and `stats/days.json` lists the days.

The day files start when this toganomon starts writing them. With
`[paths] movements_log` set (as in Docker and on the Pi), the days before
can be made from that log and the go-around history (go-arounds on the
days the log has only):

```sh
toganomon.py -c /etc/toganomon.toml --stats-backfill            # the days that have no file
toganomon.py -c /etc/toganomon.toml --stats-backfill --force    # all of them again, today's included
```

A day file a run starts also gets `catch` (the aircraft caught that
day: [`[catch]`](#catch-defaults)) and `seen` (how many aircraft were heard
with an ADS-B position and a callsign, by airline and type, each aircraft
once a day). The log cannot give these again: a backfill keeps them from
the file it replaces, and the days it makes anew have none.

### `[catch]` (defaults)

```toml
[catch]
ignore = []                 # callsign beginnings that are usual here; e.g. ["JL", "OC"]
chime = ["MIL"]             # reasons a newly caught aircraft chimes for; [] = none
```

toganomon catches aircraft out of the ordinary, for the console's CATCH
window (🕸️). Each run judges every aircraft heard with an ADS-B position
(never MLAT, never one without a position) and writes `catch.json` next to
`summary` (`[paths] catch`; `""` turns the file off):

- `MIL`: the aircraft database flags it as military (needs `aircraft_db`).
- `HELI`: its ADS-B emitter category is A7 (rotorcraft).
- `TYPO`: its callsign looks mistyped: one character too many in a usual
  airline's callsign (`ANAA1142` for `ANA1142`), or the airline's three
  letters without a number (`IBX`). A usual airline is one in the STATS
  day files on 3 days or more.
- `CALLSIGN`: any other callsign that is not an airline's ICAO callsign
  (three letters, then the flight number): a registration, a military or
  other operator's callsign, an IATA-style one.

A missing callsign (blank, only `@` or only `0`) is never a reason by
itself. Some airports have usual traffic whose callsigns are not of that
shape, for instance regional flights that send the IATA two-letter code:
list their beginnings in `ignore` (letters and digits, 1-8 each, at most
100). `"JL"` leaves out `JL3550` and every other `JL` followed by a
digit, not `JLXY12`. At RJFF: `ignore = ["JL", "OC", "JC"]`. The list is yours
to keep: toganomon has no list of its own for any country.

`chime` picks the reasons that sound in the console when an aircraft is
newly caught (CC in Morse, unlike a go-around's GG):
MIL by default, as TYPO and CALLSIGN are frequent enough to tire of. The
window lists every reason either way. It goes to the console in
`catch.json`; `?chime=0` on the console's URL silences every chime.

With Docker, set `TOGANOMON_CATCH_IGNORE=JL,OC,JC` (and
`TOGANOMON_CATCH_CHIME`, if not MIL) in `.env` instead
([docker/README.md](../docker/README.md)).

`catch.json` has the registration and type of every aircraft heard now
(from `aircraft_db`; the console shows them in FLIGHT) and why each is
caught, and the aircraft caught in the last 24 hours (first and last
time caught, callsign, registration, type, the reasons, the highest
altitude). It has no positions.

Run it as the user toganomon runs as. Docker: `docker exec toganomon
python3 /app/toganomon.py -c /var/lib/toganomon/toganomon.toml
--stats-backfill` (`-c /etc/toganomon.toml` with your own configuration
mounted). It takes the run lock, so the minute's run is skipped while it
writes.
### `[web]` (defaults)

```toml
[web]
flight_links = [
  { label = "FLIGHTAWARE ↗", url = "https://www.flightaware.com/live/flight/{flight}" },
]
```

The buttons on an open go-around in the console's GO-AROUNDS and the web
view, after **3D ▸**, in this order (at most 10; `[]` for none). In `url`,
`{flight}` (callsign), `{hex}` (ICAO address), `{reg}` (registration;
needs `aircraft_db`) and `{date}` (UTC day of the go-around,
`YYYY-MM-DD`) are filled in, URL-encoded; a button whose field is not
known for that go-around is left out. Only `http(s)://` URLs. They reach
the browser in `go-arounds.json` (`"links"`), so the console, the web view
and Docker all follow this one setting. Other sites, for example (check
the URLs before use):

```toml
{ label = "ADSBX ↗", url = "https://globe.adsbexchange.com/?icao={hex}&showTrace={date}" },
{ label = "AIRPLANES.LIVE ↗", url = "https://globe.airplanes.live/?icao={hex}&showTrace={date}" },
{ label = "JETPHOTOS ↗", url = "https://www.jetphotos.com/registration/{reg}" },
```

`examples/rjff.toml` has more.

### `[paths]` (defaults)

```toml
[paths]
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "/var/lib/toganomon/state.json"           # internal; .1 (one run back) and .lock beside it
history = "/var/lib/toganomon/go_arounds.json"    # every go-around, kept forever; do not delete
summary = "/var/www/html/toganomon/summary.json"
go_arounds = "/var/www/html/toganomon/go-arounds.json"
# metar = "/path/to/metar.txt"                          # section 5
# metar_archive = "/var/lib/toganomon/wx"              # section 5: fetch_wx.py --archive DIR
# log = "/var/log/toganomon/events.log"            # one line per go-around
# movements_log = "/var/log/toganomon/movements.log" # one line per arrival / departure
# movements = "/var/www/html/toganomon/movements.json" # default: next to summary; "" = off
# aircraft_db = "/usr/local/share/tar1090/git-db/db"     # tar1090-db: registration and type
# airports = "/usr/local/share/toganomon/airports.json"  # default: next to the script, then this
# tracks = "/var/www/html/toganomon/tracks"             # default: tracks/ next to summary; "" = off
# stats = "/var/www/html/toganomon/stats"               # default: stats/ next to tracks/ (else summary); "" = off
# catch = "/var/www/html/toganomon/catch.json"          # default: next to summary; "" = off
```

Keep `state` and `history` on persistent storage (not `/run` or a tmpfs).
(On a host whose readsb traces are in RAM and gone after a boot anyway, the
state may be too: [RASPBERRY-PI.md](RASPBERRY-PI.md#6-keeping-writes-off-the-sd-card).)

- `movements_log`: one tab-separated line per arrival or departure (UTC
  time, `arr`/`dep`, runway, hex, callsign, ground speed in kt, emitter
  category, position source `adsb`/`mlat`; lines from before 2026-12 end
  at the category: read them as `adsb`). It is the long-term record of traffic, e.g. for go-arounds per
  100 arrivals. It is only ever appended to; after the state is lost the
  rebuilt 24 hours are appended again, so dedupe by kind and hex within a
  few minutes (the rebuilt time may differ), as `--stats-backfill` does.
- `movements`: the arrivals, departures and go-arounds of the last 24
  hours, newest first, as JSON for the console's MOVEMENTS window
  (registration and type with `aircraft_db`; a go-around is one row of
  kind `ga`, not its arrival and climb). Written next to `summary` unless
  set; `movements = ""` turns it off.
- `aircraft_db`: the `db` directory of tar1090-db (gzipped JSON files named
  by hex prefix). tar1090's installer puts it at
  `/usr/local/share/tar1090/git-db/db` and keeps it up to date. Each
  go-around gets `reg` and `type` looked up once; while the directory
  cannot be read the lookup is retried on later runs. Without it they are
  null. The STATS day files count the movements by type only with it: a
  day file started without it stays without types (`--stats-backfill
  --force` makes them again with types, as the database has the aircraft
  now).

### Checking the configuration

```sh
sudo -u <user> /usr/local/bin/toganomon.py -c /etc/toganomon.toml --check-config; echo $?
```

Run it as the user cron runs toganomon as: the places it writes are
checked for that user. It writes nothing, and says on one line each
(`OK`, `WARN` or `ERROR`) whether the configuration reads, the modules
(every `.py` file of the release) are next to `toganomon.py`, `aircraft.json`
is fresh (readsb is running), there are traces, each place in `[paths]`
can be written, the history can be read, the METAR gives a recent QNH and
the aircraft database has files.

| Exit code | Meaning |
|---|---|
| 0 | OK (warnings only, if any) |
| 1 | an `ERROR` line: something a run needs is missing |
| 2 | configuration error (the message says where) |

Run it after installing and after every upgrade. In Docker it runs once
after the container's first run, in `docker logs` (`check-config: ...`);
the Raspberry Pi script runs it too.

## 5. METAR (optional)

Point `[paths] metar` at a text file holding one raw METAR. It is used for:

- QNH correction: the gate altitudes are corrected with the QNH, so that an
  approach in a deep low does not pass above the gate. A METAR more than
  3 hours old, or a QNH outside 900–1100 hPa, is not used.
- Wind: the wind at each go-around, with its headwind and crosswind
  components for that runway.

Example file (the METAR itself):

```
RJFF 190730Z 21008KT 170V250 9999 -SHRA FEW020 BKN035 10/07 Q1015
```

The source and the way to fetch it are up to you; keeping up with the
half-hourly reports is enough. Replace the file atomically (write a
temporary file, then rename it) so that a half-written file is never read.
The console marks what got worse since the report before when it finds
that one as `metar.txt.prev` next to it; `fetch_wx.py` writes it when the
report changes.

`[paths] metar_archive` is the directory `fetch_wx.py --archive DIR` keeps
every report in. When toganomon rebuilds the last 24 hours (its first run,
or the state was lost), it reads each point's height with the QNH in force
at that time from there; without it, the whole day is read with the QNH
now, and the finals of that day do not teach the glide angle
([finals] glide_drift). `--check-config` says how many reports of the last
24 hours it finds there.

## 6. Running it periodically

Run it once a minute. With cron and the dedicated user from section 3:

```
# /etc/cron.d/toganomon
* * * * * toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml >> /var/log/toganomon/toganomon.log 2>&1
```

A systemd timer or anything else that runs it every minute works too.
Errors go to stderr, one line each; keep them in a log and rotate it your
own way.

## 7. First run and checks

- On the first run (no state) the arrivals and departures of the last 24
  hours are rebuilt from `trace_full_*`. If readsb does not hold 24 hours
  of traces, fewer are found. The same happens if both the state and its
  copy one run back (`state.json.1`) are lost or broken.
  The statistics still count each movement once: a rebuilt one already in
  `movements_log` (the same hex and kind within 5 minutes) is not added
  again, and one detected after the last run before the loss is.
- Only one run works at a time (a lock on `state.json.lock`): if cron starts
  one while the last is still going, as the first run may take more than a
  minute, it exits at once with `the last run is still going, skipped`.
- After a few minutes look at the summary:

  ```sh
  python3 -m json.tool /var/www/html/toganomon/summary.json
  ```

  If `arrivals` and `departures` grow and `runway` shows the runway in use,
  detection works. If they stay 0 for hours, review `true_track`, `center`,
  the gate size and the gate altitudes.
- Check the runways against the traffic of the last 24 hours (once readsb
  has some; it only reads `trace_full_*` and writes nothing):

  ```sh
  sudo -u toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml --check-runways
  ```

  ```
  RJFF 16/34: true_track 150.3, measured 150.4 (+0.1) from 253 passes, centreline 0.11 km left of the centre (looking towards 16): OK
  ```

  A pass is an aircraft low (below 1500 ft above the airport) and straight
  along the runway through its gate. CHECK means the measured true track is
  more than 1° off, or the traffic runs more than 0.2 km beside the
  centre: correct `true_track` or `center`. With a `true_track` of 157.0
  (the magnetic heading) the same airport shows `measured 150.4 (-6.6)`.
  Exit code 1: a runway had no pass at all.
- Go-arounds are listed in `go-arounds.json`, newest first. The `outcome`
  of each (landed / went around again / did not land within 60 minutes,
  `{"status": "not_landed", "within_s": 3600}`; `unknown` when the state was
  lost before it settled) and its `track` are updated until the entry is settled (`done: true`). That
  is usually 20–30 minutes later, or 1–2 hours when it did not land.

## 8. Web view (optional)

Detection and the records need no web server; it is only for viewing the
list and the track figures in a browser. The view loads `go-arounds.json`
with `fetch()`, so opening `index.html` as a `file://` URL does not work: it
must be served over HTTP. Any static file server will do:

- With tar1090 installed, lighttpd is already running with
  `/var/www/html` as its document root; put the files below it.
- Just to try it: `cd /var/www/html/toganomon && python3 -m http.server 8080`

Put the files of `web/` next to `go-arounds.json` (the page, its script and style, and
the icons: `favicon.svg`, and PNG copies for Safari made by `tools/make_favicon_png.sh`):

```sh
sudo install -m 0644 web/index.html web/goaround.js web/goaround.css \
    web/favicon.svg web/favicon-32.png web/apple-touch-icon.png /var/www/html/toganomon/
```

Open `http://<host>/toganomon/`. `?tz=Asia/Tokyo` sets the display time
zone (default: the browser's), `?url=<json>` points to a JSON elsewhere.

To embed the view in your own page, see "Web view" in the README.

### Ground map for TRACK 3D (optional)

The airports in `airports.json` come with one in [`maps/`](../maps/): copy
the airport's three files next to `summary.json`, where the console looks
for them (Docker does this by itself):

```sh
sudo cp -n maps/track3d-map-RJFF.json maps/track3d-map-RJFF-*.png /var/www/html/toganomon/
```

Without a map, TRACK 3D draws a grid. For an airport in Japan, take its
map from `toganomon-maps-jp-20261215.zip` on the
[releases page](https://github.com/tanyorg/toganomon/releases) (121
airports, about 17 MB; copy its three files as below). For another
airport, `tools/make_track3d_map.py` draws a
land/sea map from OpenStreetMap coastlines (one Overpass API query, about
100 MB and a minute for 600 km around an airport by the sea; needs Pillow,
`apt install python3-pil`; about 1 GB of memory for that size, so it need not run on
the receiver's host: any computer will do, then copy the files over):

```sh
tools/make_track3d_map.py --icao RJFF --arp 33.585899 130.451004 --fetch -o /var/www/html/toganomon
```

The output directory must be there already (`mkdir` it first when you
write elsewhere, e.g. `-o map-out` on another computer).

`--fetch` is for one airport now and then: overpass-api.de is a shared
public server and bans addresses that ask it for much (maps for some
thirty Japanese airports in two days were enough). For more than a few,
download the coastlines of
[osmdata.openstreetmap.de](https://osmdata.openstreetmap.de/data/coastlines.html)
once (`coastlines-split-4326.zip`, about 900 MB, the whole world, updated
daily) and give it with `--shp`; it is read as it is, without unzipping
(about a minute and 0.7 GB of memory for RJFF), and asks no one:

```sh
curl -z coastlines-split-4326.zip -R -O https://osmdata.openstreetmap.de/download/coastlines-split-4326.zip
tools/make_track3d_map.py --icao RJFF --arp 33.585899 130.451004 --shp coastlines-split-4326.zip -o /var/www/html/toganomon
```

`curl -z` downloads it again only when it changed there.

It writes nothing and says why when the coastlines it got do not close:
Overpass ran out of time, or a coastline was half edited in OpenStreetMap
when it was asked (on 2026-12-08 such a copy turned all of Honshu into sea
around RJAA, and the same query 40 minutes later was fine). Run it again
later. `--coast FILE` (a saved Overpass answer) must be for the same
`--arp` and the widest `--layer`. osmdata's file keeps its previous copy
when a coastline cannot be repaired, so this is rare with `--shp`.

`--arp` is the aerodrome reference point (`[airport] arp`, or the airport's
`arp` in `airports.json`). It writes `track3d-map-RJFF.json` and two images
(600 km and 100 km square; `--layer HALF_KM:PIXELS` changes them) next to
`summary.json`, where the console looks for them. The map data is ©
OpenStreetMap contributors (ODbL); the view shows the attribution. In
Docker, write them to a directory and copy them into the output volume:
`docker cp track3d-map-RJFF.json toganomon:/srv/toganomon/` and the same
for the two PNG files. A map copied in this way wins over a bundled one;
an earlier bundled map left there is replaced by the new image's at start.

TRACK 3D's **AIRPORTS** needs the airports on the map in its `.json`.
`tools/map_airports.py` adds them from [OurAirports](https://ourairports.com/data/)
(public domain; download `airports.csv` and `runways.csv` into a
directory) without drawing the images again; `make_track3d_map.py
--ourairports DIR` does it while drawing:

```sh
tools/map_airports.py /var/www/html/toganomon/track3d-map-RJFF.json --ourairports oa
```

Every airport inside the map with a four-letter code (ICAO, or the GPS
code that military fields often carry instead) goes in: large, medium
and small ones with their runways, no heliports or closed airports.
Around a busy area, `--min-runway-m 1500` leaves out the airports whose
longest runway is shorter. Run it again on newer OurAirports files to
bring the list up to date.

### Flight routes (optional)

The console shows a flight's route by its callsign (RJTT→RJFF, the stops
too): MOVEMENTS' ROUTE column, under the callsign in TRACKED AIRCRAFT and
in TRACK 3D's labels. `tools/make_routes.py` writes the files from
[Virtual Radar Server's standing data](https://github.com/vradarserver/standing-data)
(CC0 1.0), into `routes/` next to `summary.json`, where the console looks
for them. Only routes and airports are read, so a sparse checkout is
enough (about 35 MB; the files written are about 17 MB):

```sh
sudo git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/vradarserver/standing-data.git /var/lib/standing-data
sudo git -C /var/lib/standing-data sparse-checkout set routes/schema-01 airports/schema-01
sudo install -m 0755 tools/make_routes.py /usr/local/bin/make_routes.py
sudo make_routes.py --src /var/lib/standing-data --out /var/www/html/toganomon/routes
```

Then once a day from cron (`--update` pulls the data first; it takes a few
seconds and about 100 MB of memory):

```
17 4 * * *   root  /usr/local/bin/make_routes.py --update --src /var/lib/standing-data --out /var/www/html/toganomon/routes >> /var/log/make-routes.log 2>&1
```

`--codes iata` shows IATA codes (FUK) by default instead of ICAO (RJFF);
a viewer can switch with the ICAO / IATA button either way. Docker does
all this by itself (`TOGANOMON_ROUTES`, on by default).

### Turning on COVERAGE

COVERAGE shows the gaps in the saved ADS-B tracks (this airport's
arrivals and departures, 15 minutes each), an estimate of where your
receiver loses aircraft, in TRACK 3D and, if you like, on tar1090's map.
It is off by default because **its pictures show where the receiver is**
(the holes come from the terrain and buildings around it): keep them to
yourself. If readsb gets MLAT results, check the MLAT network's terms
before you share anything that shows them.

**1. Turn it on**

- Installed: in `/etc/toganomon.toml` (tracks must be saved, `keep_days`
  above 0; 30 days gives a fuller picture than the default 7)

  ```toml
  [tracks]
  keep_days = 30
  coverage = true
  ```

- Docker: in `.env`, then `docker compose up -d toganomon`

  ```sh
  TOGANOMON_COVERAGE=1
  ```

**2. Check the files.** Within a minute (catching up a few days per run)
`coverage.json`, `coverage.kml` and `coverage-low.kml` appear in the
tracks directory (`tracks/` next to `summary.json`; in Docker
`http://<host>:<WEB_PORT>/toganomon/tracks/coverage.json`). They are made
again at most once an hour.

**3. TRACK 3D.** Reload the console and open a movement: **COVERAGE**
appears in TRACK 3D's top row (it is not shown while there is no
`coverage.json`). Pick a height in its list (**ALL** for every cell; **OFF**
hides them).

**4. tar1090's map (optional).** tar1090 can lay a KML file over its map
with `add_kml_overlay(url, name, opacity)` in its `config.js`. These three
lines add both files and leave the low one off at first (each browser
then remembers what you pick); the URL is where your web server serves
the tracks directory, on the same host and port as tar1090:

```js
add_kml_overlay('/toganomon/tracks/coverage.kml', 'lost_all', 0.6);
add_kml_overlay('/toganomon/tracks/coverage-low.kml', 'lost_low', 0.6);
custom_layers.forEach(l => { if (l.get('name') === 'lost_low') l.setVisible(false); });
```

- Installed tar1090: append them to
  `/usr/local/share/tar1090/html/config.js` (keep a copy first; tar1090's
  updates keep this file):

  ```sh
  sudo cp -p /usr/local/share/tar1090/html/config.js /usr/local/share/tar1090/html/config.js.orig
  sudo vi /usr/local/share/tar1090/html/config.js     # add the three lines at the end
  ```

  To undo, copy `config.js.orig` back.
- Docker: ultrafeeder writes tar1090's `config.js` at every start, so an
  edit inside the container is lost. Uncomment `TAR1090_CONFIGJS_APPEND`
  in `.env` (`.env.example` has the three lines on one line, with the
  `/toganomon/tracks/` URL of this compose), then
  `docker compose up -d ultrafeeder` (this restarts readsb).

Reload tar1090 and pick the layers in its layer menu under **Custom**
(`custom_lost_all`, `custom_lost_low`). A newer file shows after a reload.

**Turning it off:** `coverage = false` (Docker: `TOGANOMON_COVERAGE=0`)
deletes the coverage files at the next run; take the lines out of
tar1090's `config.js` (Docker: comment out `TAR1090_CONFIGJS_APPEND`).

## 9. Upgrading and removing

- Upgrade: install the release's `.py` files into `/usr/local/lib/toganomon`
  again (all of them: the modules go with `toganomon.py`) and replace
  `airports.json`, then run
  `--check-config` ([Checking the configuration](#checking-the-configuration)).
  The state and the history carry over.
- Remove: the cron line, the link `/usr/local/bin/toganomon.py`,
  `/usr/local/lib/toganomon/`,
  `/usr/local/share/toganomon/`, `/etc/toganomon.toml` and the files in `[paths]`.

## 10. Known limitations

See "Known limitations" in the README.

## 11. Troubleshooting

| Symptom | Look at |
|---|---|
| anything below | first `--check-config` ([Checking the configuration](#checking-the-configuration)): one line for each thing a run needs |
| `cannot read .../aircraft.json` | readsb's `--write-json` directory, `[paths] aircraft`, permissions |
| `... is stale, skipped` | readsb stopped, or nothing is received |
| `configuration: ...` | an error in the configuration file (the message says where) |
| arrivals and departures stay 0 | `--write-json-globe-index` missing, the `[paths] traces` location, `true_track` and the gate settings |
| `the last run is still going, skipped` | normal now and then (the first run, a slow disk); every minute means a run that hangs: look for it with `ps` |
| `cannot use .../state.json; read .../state.json.1` | the state was broken or missing; the copy one run back was used, nothing to do |
| `cannot write .../events.log: ...; not logged there:` (`[paths] log`) | the log's directory or permissions; the go-arounds are counted all the same, and the lines not written follow on stderr |
| `runway NN is not configured; using ...` | a movement recorded before the runways in `airports.json` or `[airport]` were changed; it goes once the movement is older than 24 hours |
| `cannot read ...go_arounds.json; history not updated until it is fixed` | the history file is corrupt. It is not updated until fixed; the last 24 hours remain in the state and are added once it is fixed |
