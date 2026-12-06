# toganomon

> **toganomon** — named after TOGA (Take-Off/Go-Around), the thrust setting
> a pilot selects to go around, plus *-nomon* for monitor.

Watches an airport from your ADS-B receiver: counts its arrivals and
departures, detects probable go-arounds and shows them in a browser over a
tar1090 map, with the METAR wind on the runways.

![toganomon console at Fukuoka (RJFF) on the 3D ground: SFJ50 climbing out of runway 16 shown live in TRACK 3D with the other aircraft's lines and labels, and the RWY/WIND, LAST 24H, MOVEMENTS, FLIGHT, GO-AROUNDS (ABL453's go-around) and TRACKED AIRCRAFT windows](docs/console.webp)

**Demo:** [TRACK 3D of a go-around at RJFF](https://tanyorg.github.io/toganomon/demo/)
(ABL453, 2026-12-03: the approach, the go-around and the circuit to the
landing), the page **SAVE** writes, opened in your browser. Real data: the
ADS-B track and the COVERAGE of the receiver here (2026-12-01 to 03),
the latter cut to within 12 km of the track (`tools/demo_coverage.py`):
the holes the approach went through over the sea to the north.

Status: extracted from a home receiver setup at Fukuoka (RJFF), where it has
run since November 2026.

Part of the same family as [gnomon](https://github.com/tanyorg/gnomon)
(GNSS/NMEA and PPS monitors) and [aisnomon](https://github.com/tanyorg/aisnomon)
(AIS reception monitor).

## What it does

- **Go-arounds.** An arrival through a runway gate (low, on the extended
  centreline, heading along the runway) followed by a departure of the same
  aircraft on the same runway within 10 minutes. A departure needs a real
  climb (200 ft within 30 s), so a gusty final does not fake one.
- **Missed approaches.** An approach given up before the gate counts too:
  the aircraft comes down a final to 2000 ft or lower and climbs 500 ft
  again within 4 minutes. It never passes the gate, so there is no
  arrival. The console calls both go-arounds and tells them apart as
  OVER RWY (through the gate) and ON FINAL (given up before it).
- Each go-around is kept with the METAR wind and its head/cross
  components, what happened next (landed / went around again / did not
  land), the registration and type, and a thinned track.
- **The console**, one page with floating windows over the tar1090 map
  or over TRACK 3D's live sky:
  - **RWY/WIND**: the runways where they are, the ones in use (arrivals
    blue, departures green), the METAR wind drifting across them, its
    gust, variable sector and the components on the runways in use. Each
    recorded movement is shown on its runway once, with its callsign; a
    go-around and a missed approach in amber.
  - **LAST 24H**: arrivals, departures, the runways in use (arrivals and
    departures apart where they use different ones), go-arounds (each
    counted once, as a go-around, not as an arrival and a departure), the
    last go-around when there was none in 24 hours, and the aircraft the
    receiver saw. Movements seen only by MLAT are not counted: they show
    as MLAT ONLY under the tiles.
  - **GO-AROUNDS**: every go-around; each opens to a north-up track figure
    (kept for all of them), with **3D ▸** while its day of saved tracks is
    there: the whole go-around in TRACK 3D, and buttons to flight sites
    (FlightAware by default; `[web] flight_links`, see docs/INSTALL.md).
    Older ones are grouped by age (TODAY, YESTERDAY, 2-7 and 8-30 DAYS AGO,
    then by month), each group headed by its count, runways and outcomes.
  - **MOVEMENTS**: the arrivals, departures and go-arounds of the last 24
    hours (ALL / ARR / DEP / G/A) with callsign, type, registration and
    where the position came from (ADS-B, or MLAT in purple); a row shows
    that flight's track on the map, a go-around's ▸ opens it in
    GO-AROUNDS.
  - **TRACKED AIRCRAFT** (✈️): every aircraft received now, with
    callsign, squawk, altitude (an arrow when climbing or descending) and
    ground speed, sorted by any of them; MLAT positions in purple, no
    position (Mode S only) dimmed. A row selects the aircraft on the map;
    its **3D** shows it live in TRACK 3D.
  - **TRACK 3D** (🧭): a movement, a go-around or the live sky in 3D (or
    in 2D, a plan view), with the land and sea if you made a map; it can
    lie under the other windows as the page's ground.
  - **FLIGHT** (🎯): the aircraft shown on the 3D ground: its callsign,
    route, registration and type, height, speed and the events.
  - The header: the airport, toganomon's version, UTC and local clocks,
    and the METAR and TAF decoded (wind with its gust, visibility, cloud,
    temperature/dew point, QNH; the TAF's validity, wind and the change
    group in force or next). The METAR's age turns amber after 90
    minutes, red after 180; an expired TAF is marked. A click on them
    shows the raw reports, the TAF one change group a line.
  - A chime when a new go-around appears (after the first click on the
    page, as browsers require; `?chime=0` turns it off).

It reads [readsb](https://github.com/wiedehopf/readsb)'s per-aircraft
traces; it does not decode radio itself.

## How it fits together

![ADS-B receiver → ultrafeeder (readsb + tar1090) → shared volumes → toganomon every minute (with METAR/TAF from NOAA) → JSON → nginx → browser](docs/architecture.svg)

The Docker layout is three containers sharing volumes. ultrafeeder takes
the Beast data and writes `aircraft.json` and the per-aircraft traces to a
tmpfs volume; toganomon reads them once a minute (read-only), keeps its
history and logs on `toganomon-state` and writes the JSON the console
shows to `toganomon-web`; nginx serves the console, that JSON and tar1090.
Without Docker the same pieces are a readsb with `--write-json-globe-index`,
cron and any web server ([docs/INSTALL.md](docs/INSTALL.md)).

## Quick start (Docker)

You need Docker with the compose plugin, and ADS-B data: either a receiver
that gives Beast output on TCP 30005 (readsb, dump1090-fa / PiAware, an
ultrafeeder you already run, ...) or an RTL-SDR on this host.

```sh
git clone https://github.com/tanyorg/toganomon.git
cd toganomon/docker
cp .env.example .env
vi .env                        # airport, receiver position, Beast source, port
docker compose up -d --build
```

Then open `http://<host>:8080/` (`WEB_PORT`).

> [!WARNING]
> **Do not expose the console to the internet.** It has no login, and the
> tar1090 it includes gives away **where your receiver is**: its
> `receiver.json` has the position, and tar1090 opened on its own shows
> the site marker, range rings and every aircraft's distance from it,
> i.e. roughly where you live. Keep it on your LAN, or reach it over a VPN. Do not
> forward `WEB_PORT` on your router, and do not count on a host firewall
> (ufw, firewalld) to close it: Docker publishes ports through its own
> iptables rules, which bypass them.

This starts three containers:

| service | does |
|---|---|
| `ultrafeeder` | [docker-adsb-ultrafeeder](https://github.com/sdr-enthusiasts/docker-adsb-ultrafeeder): readsb + tar1090. Takes Beast from `BEAST_HOST:BEAST_PORT` and writes the traces toganomon reads |
| `toganomon` | built from this repository: detection every minute, METAR every 10 and TAF every 30 minutes from NOAA |
| `web` | nginx: the console at `/`, the JSON at `/toganomon/`, tar1090 at `/tar1090/` |

- **Already running a receiver?** Point `BEAST_HOST` at it. The bundled
  readsb only reads its Beast output; nothing changes on your receiver,
  and the stack feeds no aggregator.
- **RTL-SDR on this host?** Add the device settings from ultrafeeder's
  README to the `ultrafeeder` service (keep `READSB_EXTRA_ARGS` and the two
  volumes) and drop `ULTRAFEEDER_CONFIG`.
- **Proxmox LXC?** Docker runs in an unprivileged container with
  `features: nesting=1,keyctl=1` (tested on Debian 12).
- **The first 24 hours** count only what was received since the start; the
  LAST 24H window says SINCE when. To bring the go-around list of another
  installation along, see [docker/README.md](docker/README.md).

### Troubleshooting

- `docker compose logs ultrafeeder` on the first start shows
  `loading state ..... FAILED!` (there is no saved state yet) and may show
  `curl: (23) ...` from `tar1090-update` before it fetches the aircraft
  database another way. Both are harmless.
- The console stays empty: check that ultrafeeder reached your receiver
  (`docker compose logs ultrafeeder | grep "Connection established"`) and
  that `BEAST_HOST:BEAST_PORT` is a Beast output (usually 30005).
- No wind and no METAR in the header: NOAA has no reports for the ICAO,
  or the host cannot reach `tgftp.nws.noaa.gov`
  (`docker compose logs toganomon`).
- Arrivals stay at 0 while aircraft land: the airport's gate may not fit
  your reception; run the `--check-runways` command below.

## Using the console

- **Windows.** The buttons in the header open and close them. Drag a
  window by its title bar; GO-AROUNDS, MOVEMENTS, TRACKED AIRCRAFT,
  TRACK 3D and FLIGHT resize by the grip in the bottom-right corner (a
  finger works too, on an iPad). Which windows are open, where and how
  big, is remembered in the browser (localStorage).
- **Routes.** With the routes on (Docker: `TOGANOMON_ROUTES`, on by
  default; without Docker see docs/INSTALL.md), a flight's route by its
  callsign shows in MOVEMENTS' ROUTE column, under the callsign in TRACKED
  AIRCRAFT and in TRACK 3D's labels: RJTT→RJFF, the stops too.
  They are timetable data (Virtual Radar Server's standing data), so a
  flight can fly something else. A route that is contradicted gets **?**
  in amber (in TRACKED AIRCRAFT and TRACK 3D by the position or heading,
  in MOVEMENTS by the row: an arrival whose route does not come here), one
  that cannot be checked (no position) is dimmed; otherwise it is shown as
  is, which means only that nothing contradicts it. **ICAO / IATA** switches the codes on the whole
  page. Looked up on your own server: no callsign is sent anywhere.
- **The ground.** **tar1090 | 3D** in the header picks what lies under
  the windows, remembered in the browser: the tar1090 map, or TRACK 3D
  full size (MAP ONLY) showing SKY, every aircraft live (press 3D again,
  or MOVEMENTS' × LIVE MAP, to come back to it). With 3D a TRACKED
  AIRCRAFT row shows that aircraft live, and the windows stay below
  TRACK 3D's top row. **FLIGHT** (🎯, shown with the 3D ground) puts
  TRACK 3D's side panel in a window of its own: the callsign, route,
  registration and type, the readout and the events (scrolling); it shows
  while an aircraft is shown and hides in SKY.
- **MOVEMENTS** lists the last 24 hours, rolling (not since midnight), with
  a line for each day. A blue bar and badge mark an arrival (ARR), a green
  one a departure (DEP); the ADS-B ones match LAST 24H's counts, the MLAT
  ones its MLAT ONLY line. Click a row to see that flight on the map,
  centred on the airport:
  - **LIVE** while it is still on its way (up to 15 minutes after a
    departure, 3 after an arrival): the aircraft is selected on the live
    map and its track keeps growing.
  - **TRACE** afterwards: tar1090's history view of that part of the
    flight (15 minutes of approach before an arrival, 15 minutes of climb
    after a departure), loaded once.

  The line above the list says which flight is shown; **× LIVE MAP** (or
  the same row again) goes back to the live map. A **G/A** mark opens that
  go-around in GO-AROUNDS. While TRACK 3D is open, a row also shows that
  movement there.
- **TRACK 3D** (🧭) shows one movement in 3D, in the frame of its runway:
  the approach or the climb (15 minutes of it, as in TRACE); for a
  go-around the whole loop (the approach, the climb and the aircraft's
  next arrival within an hour, the go-around part in amber), the runway, a compass and, if you made one, a land/sea map.
  Pick a UTC day and a movement, or click a MOVEMENTS row. Its buttons
  are in the top row, by the pickers:
  - **3D / 2D** switch the view: drag to turn it, wheel to zoom. Both
    start north up. 2D is a plan view, one scale over the whole screen and
    every aircraft straight above where it is: there a drag moves the map,
    a right drag turns it, and a faint cross marks the middle, where 3D
    will look. 3D and 2D each keep their own scale while the page is open,
    looking at the same place; a view's button pressed again resets it.
  - **FOLLOW** keeps the aircraft in the middle, **HEIGHT ×** stretches
    heights only, **MAP ONLY** (or m) gives the window to the view.
  - Live (SKY, from the picker's first entry or the 3D ground): every
    aircraft heard draws a thin line coloured by height, kept while it is
    heard (since the page opened, up to 6 hours: every lap of a holding
    stack) and fading after 15 minutes; a new callsign, a take-off or 10
    minutes unheard starts a new one. Click one to show it live, with its
    track so far on this flight from readsb's traces. **LABELS** puts callsign,
    route and height on every aircraft, **ICAO / IATA** switches the route
    codes, **× SKY** (or Esc) lets go of the aircraft shown, back to every
    aircraft with the camera where it is, and **TOUR** follows an aircraft
    picked at random (ADS-B positions only, not MLAT), the camera gliding
    over and slowly turning round it, another every 40 seconds (a drag, a
    click or Esc stops it).

  The strip below is the height over time with the selected
  altitude (dotted), the position source and the events; click it or the
  track to move the time cursor, **▶** plays it (×1 to ×50). The track is
  coloured by phase; MLAT parts are dashed, gaps of over 60 s with no
  position are a thin dotted line (NO POS). **SAVE** downloads the movement
  as one HTML file (about 1.3 MB) that opens offline in a browser (on an
  iPhone or iPad, in an app that shows local HTML files: the Files app and
  Safari do not run it). It holds the map, the ADS-B positions only (MLAT
  results are the MLAT network's and not yours to pass on) and, if
  COVERAGE is on, the coverage: that shows where your receiver is, so to
  share a file, save it with COVERAGE off or cut the coverage to the track
  with `tools/demo_coverage.py`, as the demo does.
  Movements are saved by `toganomon.py` once readsb's `trace_full` covers
  them, a few minutes after the window ends, or 5 minutes after the
  aircraft was last received (an arrival on the ground out of sight)
  (`[tracks]`). A go-around shows its approach and climb together exactly
  when toganomon counted it as one; a missed approach above the gate has
  no arrival or departure, so no track.
  With `[tracks] coverage = true` (off by default), **COVERAGE** draws
  where your receiver lost aircraft: boxes of 2 km × 2 km × 1000 ft
  around the airport where the saved tracks had no ADS-B position for 60 s
  or more, the more often the more opaque, below the
  height you pick. Only the saved tracks count: arrivals and departures
  at this airport, 15 minutes of each. Overflights and traffic of other
  airports are not in them, so cells away from the airport's routes stay
  empty or thin; a cell is drawn only once 3 or more tracks went through
  it. Only aircraft that send ADS-B count. The same, flat, can go on
  tar1090's map. How to turn it on (installed or Docker, tar1090
  included): [Turning on COVERAGE](docs/INSTALL.md#turning-on-coverage).
  **Keep these pictures to yourself:** the pattern of holes shows where
  the receiver is (terrain and buildings around it), even though no
  position is stored. MLAT positions are not used for it.
  How heavy is the live view? On an ordinary laptop (Ryzen 7 5700U with
  its built-in Radeon, 16 GB, Edge), 500 aircraft with 15 minutes of
  lines each (450,000 points, a point a second as the lines were then)
  kept 60 fps with LABELS on or off, and turning the view with the mouse
  stayed smooth. The lines are now thinned (a point every 15 s when
  straight and level), so the same points hold far longer lines.
  `console/track3d-bench.html?n=500&labels=1` measures it on your own
  computer with made-up aircraft; nothing is fetched or sent.
- **The map is tar1090.** toganomon only tells it which aircraft, day,
  time span and zoom to show; tar1090 draws the rest:
  - The track colour is the barometric altitude, as in the ALTITUDE bar at
    the bottom (orange near the ground, yellow and green through the
    climb, blue to magenta at cruise; grey on the ground). A thin, dark
    stretch is estimated: nothing was received there.
  - In a trace, times (UTC) label its two ends and where each flight
    starts and ends. The **K** button labels every point with altitude and
    time.
  - How far back a trace can go depends on ultrafeeder's globe history
    (`TRACE_HISTORY_DAYS`): a flight of the previous UTC day needs it.
  - The console makes the airport tar1090's site: its **H** button goes
    back to the airport, and the range rings and the distances in its
    list are from the airport, not from your receiver. tar1090 keeps that
    in the browser, also for `/tar1090/` opened on its own; open
    `/tar1090/?SiteClear` to go back to the receiver's position.

## Airport data

An airport in [`airports.json`](airports.json) needs only its ICAO code
(`TOGANOMON_ICAO`): the reference point, the elevation and the runway gates
come from there. It holds Fukuoka (RJFF), checked with a receiver there, and
Kansai (RJBB), Haneda (RJTT), Los Angeles (KLAX) and New York JFK (KJFK),
tuned on four days of adsb.lol traces each (not run live yet). More
airports are welcome as pull requests:

1. Draft the entry from [OurAirports](https://ourairports.com/data/)
   (public domain) with `tools/make_airports.py airports.csv runways.csv
   <ICAO>`. It takes the true track from the threshold positions and puts
   parallel runways less than 1 km apart into one gate.
2. Check it against real traffic: run `toganomon.py --check-runways` on a
   receiver that sees the airport's approaches (in Docker:
   `docker compose exec toganomon python3 /app/toganomon.py -c /var/lib/toganomon/toganomon.toml --check-runways`).
   It measures the passes through each gate (low, straight, along the
   runway) and prints the measured true track and centreline offset with
   OK or CHECK.
3. Put the result of the check in the entry's `checked`.

With recorded traces (a day of readsb's traces or globe history),
[`tools/tune/tune_airport.py`](tools/tune/README.md) replays them with
toganomon's detection and recommends the entry: track, centre and gate
width, with the arrivals, departures and go-arounds it then finds.
**It is experimental** (tried on RJFF, RJBB, RJTT, KLAX and KJFK only; it may change at any time):
check what it recommends by hand.

For an airport not in the file, write a configuration with its reference
point, elevation and runways as in [`examples/rjff.toml`](examples/rjff.toml)
and mount it at `/etc/toganomon.toml` (the commented line in
`docker/compose.yaml`).

## Configuration

`docker/.env`:

| key | meaning |
|---|---|
| `TOGANOMON_ICAO` | the airport, e.g. `RJFF` (must be in `airports.json`, or mount your own configuration) |
| `FEEDER_LAT`, `FEEDER_LON`, `FEEDER_ALT_M` | receiver position for readsb (decimal degrees, metres) |
| `FEEDER_TZ` | time zone of the containers, e.g. `Asia/Tokyo` |
| `BEAST_HOST`, `BEAST_PORT` | where ultrafeeder takes Beast from (port 30005 on most receivers) |
| `WEB_PORT` | port of the console on this host (8080) |
| `TOGANOMON_ROUTES` | flight routes by callsign (1, on): once a day the container pulls [Virtual Radar Server's standing data](https://github.com/vradarserver/standing-data) (CC0) from GitHub, about 35 MB the first time; nothing is sent. 0 turns it off |
| `TOGANOMON_COVERAGE` | TRACK 3D COVERAGE (0, off); see [Turning on COVERAGE](docs/INSTALL.md#turning-on-coverage) |
| `TRACE_HISTORY_DAYS` | days of readsb day traces kept for **TRACE** (2, the least that covers the previous UTC day; about 10 MB a day at RJFF). ultrafeeder removes older days whole, heatmap included |

The console shows times in the browser's zone; add `?tz=Asia/Tokyo` to the
URL for another. Every key of the detection (gate sizes and altitudes,
go-around window, candidate radius, paths) is described in
[docs/INSTALL.md](docs/INSTALL.md); put them in your own `toganomon.toml`.

## Updating

```sh
cd toganomon && git pull
cd docker && docker compose pull --ignore-buildable && docker compose up -d --build
docker compose restart web
```

`restart web` makes nginx read `nginx.conf` again: it is mounted as a
single file, and `git pull` replaces that file, so a running container
keeps the old one (`up -d` does not recreate it, `nginx -s reload` does not
help).

That follows `main`. To stay on a release instead, check out its tag, then
run the same `docker compose up -d --build` and `docker compose restart web`:

```sh
git fetch --tags
git checkout "$(git describe --tags --abbrev=0 origin/main)"   # the latest release
```

The [releases](https://github.com/tanyorg/toganomon/releases) say what changed.
The console's header shows the version: a release as `v0.8.0`, `main`
between releases as `v0.8.0+dev`.
Until 1.0, a new minor version (0.2.0) may change the detection or the JSON
output; a patch (0.1.1) only fixes bugs.

The go-around history and the state are on the `toganomon-state` volume and
survive updates. ultrafeeder is pinned to the build this was tested with
(`latest-build-993`): toganomon reads files inside it (the traces and
tar1090-db), so a newer build is tried before its tag is raised here. To
try one yourself, change its tag in `docker/compose.yaml`. nginx
(`stable-alpine`) and the worker's Python (`3.13-alpine`) follow their
fixes; `docker compose pull --ignore-buildable` (the worker is built here,
not pulled) fetches them.

## Without Docker

toganomon itself is one Python script (3.11 or later, standard library
only) run once a minute. To add it to a readsb you already run, without
Docker, follow [docs/INSTALL.md](docs/INSTALL.md): readsb needs
`--write-json-globe-index`, and the install uses cron and any web server.
The `web/` go-around view works there on its own; the full console expects
the Docker layout (`docker/nginx.conf`).

## Output

- `summary.json`: aircraft received in the last 24 h, arrivals, departures,
  the runways in use (the last half hour, arrivals and departures apart),
  go-arounds in the window. A go-around's arrival and climb are not
  counted as an arrival and a departure. Movements seen only by MLAT are
  not counted either: they are apart in `arrivals_mlat` and
  `departures_mlat` (`[candidates] mlat`).
- `go-arounds.json`: every go-around, newest first, with the airport and
  runway geometry for drawing the tracks. `done` turns true once the entry
  is settled: its outcome no longer changes (an arrival that looked like a
  landing can still become another go-around) and the track is complete.
  An `outcome` of `not_landed` carries `within_s`, the time waited for a
  landing (3600).
  A missed approach above the gate carries `missed`: `low_ft` (its lowest
  point above the airport) and `km` (how far before the runway's centre);
  its `arr_t` is that lowest point.
  `nth` is 2 (3, ...) when the same airframe with the same callsign went
  around within the previous 2 hours. `reg` and `type` (ICAO type
  designator) come from the tar1090 aircraft database; null when unknown.
  A settled go-around older than 30 days has `track` null and `track_file`:
  its track is in that file next to it.
- `go-arounds-tracks-YYYY-MM.json`: the tracks of those older go-arounds,
  one file per UTC month, as `{"tracks": {id: track}}`; written only when
  it changes. The web view reads one when such a go-around is opened.
- `movements.json`: the arrivals, departures and go-arounds of the last
  24 h, newest first, with registration and type (the MOVEMENTS window).
  A go-around is one row of `kind` `ga` at its time, with `ga` its id and
  `final` true when it was given up above the gate. `src` is `adsb` or
  `mlat`: where the position in the gate came from.
- `movements.log`: one tab-separated line per arrival or departure: UTC
  time, `arr`/`dep`, runway, hex, callsign, ground speed (kt), emitter
  category, position source (`adsb`/`mlat`; lines from before 2026-12 have
  no such field: read them as `adsb`). The long-term record of traffic,
  e.g. for go-arounds per 100 arrivals (count the `adsb` lines, as the
  go-arounds come from ADS-B only). It keeps every gate pass: a go-around
  through the gate is an `arr` and a `dep` line here.
- `events.log`: one line per go-around.
- `tracks/tracks-YYYY-MM-DD.jsonl` (`[tracks] keep_days`, default 7; UTC
  day of the movement): one JSON object per arrival or departure, the TRACK
  3D data. Points are in the frame of the runway used (km along, positive
  in the direction of travel, and across, positive to the right; height in
  ft above the airport after the QNH correction; ground speed, vertical
  rate, MLAT flag, selected altitude), so no latitude or longitude is
  written. The climb of a go-around carries `"ga": {"arr_t"}`, the time
  of its arrival. About 6 KB per movement.

In Docker, the JSON is served at `/toganomon/` and the logs are on the
`toganomon-state` volume.

## Known limitations

- A go-around is an aircraft that came down low through the gate and then
  climbed, or one that came down a final to 2000 ft or lower and climbed
  500 ft again (a missed approach above the gate, e.g. TWB207 on 2026-11-19,
  7 km short of RJFF RWY16 at about 1000 ft). An approach given up higher
  than that, or off the extended centreline (a circling or curved
  approach), is not counted.
- What is not received cannot be judged. Where the ground and low altitudes
  are not received, a departure may first be seen already climbing (which
  is why the candidate altitude is well above the departure gate).
- A go-around is "probable": it is inferred from ADS-B alone, without ATC
  audio or any official source.
- Aircraft that send no ADS-B position are only listed: if readsb also
  gets MLAT results, their arrivals and departures appear as MLAT, but an
  MLAT position is too coarse and late at low height to judge a go-around,
  so theirs are not detected (`[candidates] mlat` in
  [docs/INSTALL.md](docs/INSTALL.md)).

## Tests

```sh
python3 -m unittest discover -s tests
node tests/web_test.js
node tests/console_test.js
node tests/track3d_test.js
```

`tests/test_make_track3d_map.py` is skipped without Pillow.

After changing a file in `console/` or `web/`, run `tools/stamp_console.py`:
it sets the `?v=` of that file in `console/index.html`, so browsers load it
again (the tests fail until it is run).

## License

MIT. `console/lib/three-0.147.0/` is three.js r147 (MIT, its `LICENSE`
there). A ground map made by `tools/make_track3d_map.py` is OpenStreetMap
data (ODbL). The flight routes written by `tools/make_routes.py` are
Virtual Radar Server's standing data (CC0 1.0).
