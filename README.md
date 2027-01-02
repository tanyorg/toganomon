# toganomon

**Airport observability from ADS-B traces.**

ADS-B の航跡から、空港の離着陸・使用滑走路・ゴーアラウンドを観測するソフトウェアです。

tar1090 shows aircraft.\
toganomon shows airport operations.

[![toganomon demo at RJFF (Fukuoka): TOUR NEAR RJFF following arrivals and departures around the airport](https://i.ytimg.com/vi/1jWjAuVo03U/maxresdefault.jpg)](https://youtu.be/1jWjAuVo03U)

▶ **Video:** [toganomon at RJFF (Fukuoka), TOUR NEAR RJFF, shown as RJFF 2 in the recording, following live traffic (recorded demo)](https://youtu.be/1jWjAuVo03U)

From [readsb](https://github.com/wiedehopf/readsb)'s ADS-B traces it detects
arrivals, departures, the runways in use, missed approaches and probable
go-arounds, shows them in a browser console with the METAR wind on the
runways, and replays them in 3D. It is for people who run an ADS-B
receiver and want to understand what happened at an airport, not just
where aircraft were.

> **toganomon** — named after TOGA (Take-Off/Go-Around), the thrust setting
> a pilot selects to go around, plus *-nomon* for monitor. Part of the same
> family as [gnomon](https://github.com/tanyorg/gnomon) (GNSS/NMEA and PPS
> monitors) and [aisnomon](https://github.com/tanyorg/aisnomon) (AIS
> reception monitor).

![toganomon console at Fukuoka (RJFF) on the 3D ground: SFJ50 climbing out of runway 16 shown live in TRACK 3D with the other aircraft's lines and labels, and the RWY/WIND, LAST 24H, MOVEMENTS, FLIGHT, GO-AROUNDS (ABL453's go-around) and TRACKED AIRCRAFT windows](docs/console.webp)

**Demo:** [TRACK 3D of a go-around at RJFF](https://tanyorg.github.io/toganomon/demo/),
the page **SAVE** writes, opened in your browser:

- ABL453, 2026-12-03: the approach, the go-around, the circuit and the
  landing.
- Real data: the ADS-B track, and the receiver's COVERAGE cut to within
  12 km of the track.
- The holes over the sea to the north are where the ADS-B track had
  gaps on the approach, most likely where the receiver lost the aircraft.

It runs in Docker on a Linux host, or on a **Raspberry Pi** without
Docker: [docs/RASPBERRY-PI.md](docs/RASPBERRY-PI.md) ([all the ways](#ways-to-run-it)).

## Design principles

- **You cannot see an anomaly where you cannot see normal traffic.**
  Every judgement rests on what your receiver actually heard, and
  **COVERAGE** maps where the saved ADS-B tracks had gaps around the
  airport (an estimate of where it loses aircraft), so you know where its
  silence means nothing.
- **"Probable", and it says so.** A go-around is inferred from ADS-B
  alone, without ATC audio or any official source. Each approach is
  judged by how it ends, and the rules are written down: a climb that was
  seen is a go-around (OVER RWY through the runway gate, ON FINAL when
  given up before it), a climb after a point on the ground a
  touch-and-go, and a climb after the touchdown zone went unheard one or
  the other, said so. They are kept as known cases: 34 at RJFF, 31 go-arounds (22 through the
  gate, 9 given up on the final), one gusty final that must not count and
  two days with none. A change to the detection is replayed against them
  ([tools/tune/regress.py](tools/tune/README.md#checking-the-detection-against-known-cases));
  13 of them come from public adsb.lol data, so anyone can rerun those.
- **ADS-B only for judging, and for passing on.** Movements seen only by
  MLAT are listed apart (in purple, +n MLAT on STATS) but never counted or judged a
  go-around; MLAT results are the MLAT network's, so nothing toganomon
  writes for sharing (SAVE) holds them.
- **Your receiver stays yours.** The stack feeds no aggregator and sends
  no callsign or position anywhere (it only fetches METAR/TAF from NOAA and,
  once a day, the route data); routes are looked up on your own server, and
  the console is meant for your LAN only.

## What it does

- **Go-arounds and missed approaches** at one airport, each kept with the
  METAR wind and its runway components, what happened next (landed, went
  around again, did not land), the registration and type, and the track:
  OVER RWY (through the runway gate) or ON FINAL (given up before it).
  Touch-and-goes are kept apart, and so are the climbs this receiver
  cannot tell (it did not hear the touchdown zone).
- **The airport's day at a glance**: arrivals and departures over the
  last 24 hours, every movement with its callsign, route, type and
  registration, and the wind drifting across the runways.
- **Runways in use**: inferred from where the last half hour's arrivals
  and departures passed, not an ATC clearance or the airport's official
  status.
- **TRACK 3D**: a movement, a go-around or the whole live sky in 3D or in
  2D, with the land and sea; **TOUR** flies from aircraft to aircraft, and
  **SAVE** writes one offline HTML file to share.
- **CATCH**: aircraft out of the ordinary (military, helicopters, mistyped
  or non-airline callsigns), with a chime for the military ones; **WATCH**
  looks out for a flight or a registration you are waiting for.
- **One page of windows** over the tar1090 map or over the 3D sky; it works
  on an iPad or iPhone too.
- **pocket**, the observatory in your pocket: `/pocket.html` puts the
  essentials (the wind on the runways, METAR and TAF, the last 24 hours,
  the aircraft heard now, the latest movements and go-around, CATCH) on one
  phone screen, with TRACK 3D
  a tap away. Not a cut-down console: the parts a glance needs.

The full tour of the windows and their controls:
**[docs/CONSOLE.md](docs/CONSOLE.md)**.

## Supported airports

- **Run live with a receiver:** Fukuoka (**RJFF**), every day since
  November 2026.
- **Tuned on recorded traces, not run live yet:** Kansai (**RJBB**),
  Haneda (**RJTT**), Los Angeles (**KLAX**) and New York JFK (**KJFK**),
  four days of adsb.lol data each.

Ground maps for TRACK 3D are also available for 121 airports in Japan
([maps-jp-20261215](https://github.com/tanyorg/toganomon/releases/tag/maps-jp-20261215)),
drawn from public data (OurAirports, OpenStreetMap). They are not
airports supported by toganomon: use them as a reference when you set up
your own airport (see [docs/AIRPORTS.md](docs/AIRPORTS.md)).

An airport needs only its ICAO code; to add yours (pull requests welcome),
see **[docs/AIRPORTS.md](docs/AIRPORTS.md)**.

## Ways to run it

| You have | Start with |
|---|---|
| A Linux host with Docker | [Quick start](#quick-start-docker) below: the receiver, toganomon and the console in one stack |
| **A Raspberry Pi** (Pi OS Lite, no Docker) | **[docs/RASPBERRY-PI.md](docs/RASPBERRY-PI.md)**: readsb, then one install script; what changes every minute stays in RAM, about 60 MB a day goes to the SD card |
| readsb already running, no Docker | [docs/INSTALL.md](docs/INSTALL.md) |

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

In `.env`, set at least `TOGANOMON_ICAO`, `FEEDER_LAT`, `FEEDER_LON`,
`FEEDER_ALT_M` and `FEEDER_TZ`, and `BEAST_HOST` (the example's
`192.0.2.10` is a placeholder) unless the RTL-SDR is on this host;
[Configuration](#configuration) lists them all.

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

Already running readsb and rather not add Docker? Install toganomon on it
directly: [docs/INSTALL.md](docs/INSTALL.md). Something wrong? See
[Troubleshooting](docs/OPERATIONS.md#troubleshooting).

## How it fits together

![ADS-B receiver → ultrafeeder (readsb + tar1090) → shared volumes → toganomon every minute (with METAR/TAF from NOAA) → JSON → nginx → browser](docs/architecture.svg)

toganomon itself is `toganomon.py` and its modules (Python 3.11 or later,
standard library only). It reads readsb's per-aircraft traces once a minute (it does not
decode radio itself), keeps its history and writes the JSON the console
shows. Without Docker the same pieces are a readsb with
`--write-json-globe-index`, cron and any web server
([docs/INSTALL.md](docs/INSTALL.md)); the `web/` go-around view works there on
its own, the full console expects the Docker layout (`docker/nginx.conf`).

## Configuration

`docker/.env`:

| key | meaning |
|---|---|
| `TOGANOMON_ICAO` | the airport, e.g. `RJFF` (in `airports.json`; for another, see [AIRPORTS.md](docs/AIRPORTS.md#an-airport-not-in-airportsjson)) |
| `FEEDER_LAT`, `FEEDER_LON`, `FEEDER_ALT_M` | receiver position for readsb (decimal degrees, metres) |
| `FEEDER_TZ` | time zone of the containers, e.g. `Asia/Tokyo` |
| `BEAST_HOST`, `BEAST_PORT` | where ultrafeeder takes Beast from (port 30005 on most receivers) |
| `WEB_PORT` | port of the console on this host (8080) |
| `TOGANOMON_ROUTES` | flight routes by callsign (1, on): once a day the container pulls [Virtual Radar Server's standing data](https://github.com/vradarserver/standing-data) (CC0) from GitHub, about 35 MB the first time; nothing is sent. 0 turns it off |
| `TOGANOMON_COVERAGE` | TRACK 3D COVERAGE (0, off); see [Turning on COVERAGE](docs/INSTALL.md#turning-on-coverage) |
| `TOGANOMON_FINALS_LOOK_S` | seconds a final lost low waits for a climb before it is a landing (180); see [`[finals]`](docs/INSTALL.md#finals-defaults) |
| `TRACE_HISTORY_DAYS` | days of readsb day traces kept for **TRACE** (2, the least that covers the previous UTC day; about 10 MB a day at RJFF). ultrafeeder removes older days whole, heatmap included |

The console shows times in the browser's zone; add `?tz=Asia/Tokyo` to the
URL for another. Every key of the detection (gate sizes and altitudes,
the finals, candidate radius, paths) is described in
[docs/INSTALL.md](docs/INSTALL.md); put them in your own `toganomon.toml`.

## Updating

```sh
cd toganomon && git pull
cd docker && docker compose pull --ignore-buildable && docker compose up -d --build
docker compose restart web
```

After the first run the container checks what a run needs (readsb's
files, the METAR, the places it writes): `docker compose logs toganomon |
grep check-config`.

Staying on a release, what the volumes keep and why `restart web`:
[docs/OPERATIONS.md](docs/OPERATIONS.md#updating). The console's header
shows the version: a release as `v0.8.0`, `main` between releases as
`v0.8.0+dev`. What a version number promises, and upgrading from 0.12:
[docs/OPERATIONS.md](docs/OPERATIONS.md#versions).

## Documentation

| | |
|---|---|
| [docs/CONSOLE.md](docs/CONSOLE.md) | the windows, TRACK 3D, COVERAGE, the map |
| [docs/INSTALL.md](docs/INSTALL.md) | without Docker; every configuration key; turning on COVERAGE |
| [docs/RASPBERRY-PI.md](docs/RASPBERRY-PI.md) | step by step on a Raspberry Pi, keeping writes off the SD card |
| [docs/AIRPORTS.md](docs/AIRPORTS.md) | adding or checking an airport |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | troubleshooting, updating, the JSON and log files, tests |
| [docs/DESIGN.md](docs/DESIGN.md) | why it works the way it does: the words, the numbers, the cases behind the rules |
| [docker/README.md](docker/README.md) | the Docker files; bringing a go-around history along |
| [tools/tune/README.md](tools/tune/README.md) | tuning gates from recorded traces; checking the detection against known cases |

## Known limitations

- Only what your receiver hears can be judged: where the ground and low
  altitudes are not received, movements and go-arounds can be missed.
- An approach given up higher than 2000 ft on the final, or off the
  extended centreline (a circling or curved approach), is not counted.
- Where the touchdown zone is not received, a go-around and a
  touch-and-go cannot be told apart: such a climb is kept as one or the
  other (`ga_or_tg`).
- An approach lost low over the runway end counts as a landing only once
  it has not been seen climbing for `[finals] look_s` (180 s); until
  then MOVEMENTS shows its arrival as not decided yet.
- Aircraft with no ADS-B position (MLAT only) are listed, never judged.

## License

MIT. `console/lib/three-0.147.0/` is three.js r147 (MIT, its `LICENSE`
there). The ground maps in `maps/`, and any made by
`tools/make_track3d_map.py`, are OpenStreetMap data (ODbL). The flight routes written by `tools/make_routes.py` are
Virtual Radar Server's standing data (CC0 1.0).
