# Operating toganomon

For the Docker setup of the [README](../README.md). Without Docker, see [INSTALL.md](INSTALL.md).

## The containers and volumes

The Docker layout is three containers sharing volumes. ultrafeeder takes
the Beast data and writes `aircraft.json` and the per-aircraft traces to a
tmpfs volume; toganomon reads them once a minute (read-only), keeps its
history and logs on `toganomon-state` and writes the JSON the console
shows to `toganomon-web`; nginx serves the console, that JSON and tar1090.

## Troubleshooting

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

### Versions

The console's header shows the version: a release as `v1.0.0`, `main`
between releases as `v1.0.0+dev`, a pre-release as `v1.0.0-beta.1`.
From 1.0 the numbers follow [Semantic Versioning](https://semver.org/)
for two things: the files toganomon writes (those under [Output](#output):
the JSON, the history file and the logs' fields) and the keys of
`toganomon.toml`. The state file is its own and may change at any version.

- A patch (1.0.1) only fixes bugs.
- A minor version (1.1.0) may add fields and keys, and may retune the
  detection's thresholds, so the same traffic can come out a little
  differently.
- A field or key removed, or given another meaning, takes a major
  version (2.0.0).
- The console's look, its windows and its URLs are not part of this: a
  page of your own that reads the JSON keeps working, one that reaches
  into the console's HTML may not.

Until 1.0 a minor version (0.12.0) could change the detection or the JSON.

### Upgrading from 0.12

1.0 judges each approach by how it ends instead of pairing an arrival
with a departure. The files stay where they were, and the history
carries over.

- **First, keep a copy of the state** (the way back needs it):
  Docker: `docker compose cp toganomon:/var/lib/toganomon ./toganomon-state-0.12`;
  without Docker, copy `[paths] state`'s directory and the history file.
- **Docker**: the usual `git pull`, `docker compose up -d --build` and
  `docker compose restart web` ([Updating](#updating)).
- **Raspberry Pi**: `git pull` and the install script again
  ([RASPBERRY-PI.md chapter 7](RASPBERRY-PI.md#7-updating)). The
  programs now live in `/usr/local/lib/toganomon`, linked from
  `/usr/local/bin`.
- **Without Docker**: [INSTALL.md section 9](INSTALL.md#9-upgrading-and-removing):
  all the `.py` files go to `/usr/local/lib/toganomon`, and
  `/usr/local/bin/toganomon.py` becomes a link to it.
- **The first run** rebuilds the last 24 hours' finals from the traces,
  with the QNH in force at each point from `[paths] metar_archive`. The
  go-arounds 0.12 already recorded keep their ids (links to them stay);
  the ones 1.0 finds get a `key` and the reason beside them.
- **Configuration**: `[go_around] window_s` and `missed_approach` are no
  longer used. An older file with them still works; `--check-config`
  lists them as keys to remove. The finals have their own section,
  `[finals]` ([INSTALL.md](INSTALL.md#finals-defaults)).
- **Statistics**: from 1.0 a go-around is counted once, as a go-around,
  and its approach and climb not as an arrival and a departure. Day
  files written before, and `--stats-backfill` (it reads the movements
  log, the gate passes), still count them the 0.12 way.
- **The way back**: check out `v0.12.8`, put the copy of the state back,
  and run the same update commands.

The go-around history and the state are on the `toganomon-state` volume and
survive updates. ultrafeeder is pinned to the build this was tested with
(`latest-build-993`): toganomon reads files inside it (the traces and
tar1090-db), so a newer build is tried before its tag is raised here. To
try one yourself, change its tag in `docker/compose.yaml`. nginx
(`stable-alpine`) and the worker's Python (`3.15-alpine`) follow their
fixes; `docker compose pull --ignore-buildable` (the worker is built here,
not pulled) fetches them.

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
  `unknown`: the state (the movements an outcome is judged from) was lost
  before it settled, and no landing had been seen; a landing seen before
  is kept.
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
- `stats/stats-YYYY-MM-DD.json` (`[stats] keep_days`, default 35; UTC
  day): the day's arrivals and departures in 5-minute bins by runway
  (`counts.adsb` / `counts.mlat`, `{arr|dep: {runway: [288 counts]}}`),
  `airlines` (`{code: [[bin, arr, dep, arr MLAT, dep MLAT], ...]}`, code
  the callsign's first three letters, `?` none, `*` not an airline's),
  `go_arounds` (`t`, `hex`, `flight`, `rwy`), `last_run`, the last run
  that added to it, and `written`, for each UTC hour (24) the last run
  that added to that hour (`null`: none; the STATS page's CREATED / UPDATED
  time). Read by the STATS page.
- `stats/days.json`: `keep_days`, `bin_s` and the UTC days with a day file.
- `tracks/days.json`: `keep_days` and the UTC days with a day file, for
  TRACK 3D's day list (rewritten only when it changes).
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

## Tests

```sh
python3 -m unittest discover -s tests
node tests/web_test.js
node tests/console_test.js
node tests/track3d_test.js
```

`tests/test_make_track3d_map.py` is skipped without Pillow.

GitHub Actions runs the same tests on every push and pull request
(`.github/workflows/tests.yml`: Python 3.11, 3.13 and 3.15 with Pillow, Node 22,
and `tools/stamp_console.py --check`); it keeps no artifacts or caches.

After changing a file in `console/` or `web/`, run `tools/stamp_console.py`:
it sets the `?v=` of that file in `console/index.html`, so browsers load it
again (the tests fail until it is run).

`tools/tune/regress.py` replays recorded days and checks the known
go-arounds ([tools/tune/README.md](../tools/tune/README.md#checking-the-detection-against-known-cases)).
