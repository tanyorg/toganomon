# Tuning an airport's gates from recorded traffic

> [!WARNING]
> **Experimental.** This tool is new and has been tried on five airports
> only (RJFF with one receiver; RJBB, RJTT, KLAX and KJFK with adsb.lol data). Its options, its output and the way it recommends a gate
> may change without notice, also in a patch release. Check every
> recommendation by hand before it goes into `airports.json`.

`tune_airport.py` replays recorded readsb traces with toganomon's own
detection and recommends the airport's `airports.json` entry: the true
track and centre of each runway gate, and its width. It is a tool for
whoever adds or checks an airport; the Docker setup does not need it.
Python 3.11 or later, standard library only.

```sh
tools/tune/tune_airport.py RJTT data/2026.11.16 data/2026.11.17 data/2026.11.19 data/2026.11.20 \
    --airports draft.json --metar metar-archive.txt --source "adsb.lol, ODbL" --out rjtt.json
```

Give it as many days as you have: each directory is read on its own (the
memory needed is that of one day), the passes of all of them make one
recommendation, and each day gets a line of its own. You do not need to
pick the days: the report says when a runway had too little traffic
(`more data needed`) and which runway ends were never seen in use; add
days until those are gone (days with the other wind direction).

| argument | what |
|---|---|
| `ICAO` | the airport; its entry comes from `airports.json` (or `--airports draft.json`, e.g. from `tools/make_airports.py`) |
| `TRACES ...` | one or more directories with `trace_full_*.json` at any depth: readsb's `traces` directory (`--write-json-globe-index`, the last 24 hours), a day of globe history (`YYYY/MM/DD/traces/`, readsb `--write-globe-history`), or a day from `extract_traces.py` |
| `--metar` | METAR archive, `<ISO time>\t<METAR>` per line (`fetch_wx.py --archive` writes it), for the QNH correction of the gate heights |
| `--answer` | a toganomon movements log of the same receiver and time, to compare the replay with |
| `--out` | write the recommended entry as JSON, with `checked` saying when, from which days and how many passes |
| `--source` | where the traces come from, for `checked` (e.g. `adsb.lol, ODbL`) |
| `--min-passes` | passes a gate needs before its track and centre are changed (30) |

The window is the traces' span less the first two hours (aircraft already
in flight when the traces start) and the last ten minutes (`trace_full`
lags the live traffic).

## What it prints

```
RJTT: 4 day(s), 5795 traces, QNH from 1117 METARs
  16L/34R: 1305 passes below 500 ft, track 150.0 (+0.0), offset -0.00 km, spread 0.01 km -> true_track 150.0, gate_cross_km 1.0
  04/22: 702 passes below 500 ft, track 35.0 (+0.1), offset +0.00 km, spread 0.00 km -> true_track 35.0, gate_cross_km 1.0
  ...
  2026-11-16: 577 arr, 553 dep (MLAT 11/1), 6 go-around(s), 4 low without a movement (arr/dep: 04 2/0, 05 0/307, 16L 1/2, 16R 0/1, 22 2/0, 34L 365/4, 34R 207/239)
  2026-11-19: 573 arr, 545 dep (MLAT 2/0), 4 go-around(s), 6 low without a movement (arr/dep: 04 4/2, 16L 0/245, 16R 0/294, 22 371/3, 23 198/1)
  ...
    go-around 2026-11-16T02:47:40Z SFJ78 850fb6 RWY34L
  ...
```

With one day only (here 2026-11-16, north wind) it would also say:

```
  more data needed: 04/22 had fewer than 30 passes: add days when these runways are in use (another wind direction)
  not seen in use: 22, 23
```

- **passes / track / offset**: the aircraft low and straight along the
  gate, their median true track and how far right (+) of the gate's centre
  line they fly. Measured on the passes below 500 ft and the take-off and
  landing rolls (the runway itself: higher up, a departure may already be
  turning); with a receiver that does not hear that low, on the passes
  below 1500 ft as `toganomon.py --check-runways` does.
- **a group** (an entry with `members`: parallel runways in one gate, as
  RJFF's 16L/34R and 16R/34L): its centre stays half way between them,
  where it belongs. The passes lean to the busier runway (KJFK's 04/22:
  +0.45 km), so only the track is taken over, and the gate is widened if
  the passes on that side do not fit in it.
- **spread**: 95% of the passes are this close to the median offset. A gate
  narrower than spread + 0.2 km is widened; a much wider one is only noted
  (a group of parallel runways needs its width). Beside a parallel runway
  (within 5 degrees) passes are only looked for up to half way to it, and
  the gate is never widened beyond that.
- **->**: the recommendation, from the gates with enough passes.
- **one line per day**: arrivals and departures per runway end (arr/dep)
  with the recommended entry, the go-arounds and the low aircraft without
  a movement. Arrivals and departures should roughly balance over a day.
  The counts include the movements seen only by MLAT (how many: `MLAT
  arr/dep`), as they show the gate's fit too; as in toganomon itself, MLAT
  never makes a go-around.
- **low near the airport without a movement**: aircraft within 8 km of the
  reference point and 1500 ft of its elevation that made no arrival or
  departure: helicopters, light aircraft beside the airport, or a gate
  that misses real traffic (look at these hexes when the count is large).
- **second approaches**: aircraft that came within 1500 ft of the
  airport's elevation on a runway's extended centreline (up to 15 km from
  the runway's centre, inside the gate's width), climbed at least 1000 ft
  and came low there again within an hour, without touching the ground:
  go-arounds found another way, to look for the ones detection missed.
  Each line says whether a go-around of the same aircraft was detected
  within 10 minutes and whether the lowest point was inside a gate (one
  outside is an early go-around, or a light aircraft doing circuits).
  Rotorcraft and aircraft slower than `min_gs_kt` are left out.
- **more data needed / not seen in use**: what the days did not show. Add
  days until these are gone.
- **answer**: with `--answer`, the replay against what toganomon logged
  live (same kind, runway and hex within 2 minutes).

## Before an entry goes into airports.json

Look at the replay, not only at the recommendation. A gate can fit the
traffic well and still count the wrong aircraft. For each airport:

1. **Arrivals and departures balance.** Over a whole day the two counts
   on the day's line should be close (RJTT: 577 / 553). A large gap means
   the gate misses one kind, or counts something else as it.
2. **Each runway end is used as expected.** In the `arr/dep` part of the
   day's line, arrival ends and departure ends should match the airport's
   published runway use (RJTT in a south wind: arrivals on 22 and 23,
   departures from 16L and 16R). An end with a few arrivals that nothing
   explains is suspect.
3. **The runways in use agree with the wind.** Compare the ends used with
   the METAR wind of those hours (the `--metar` archive): an end used for
   arrivals with a tailwind of more than about 5 kt, hour after hour, is
   suspect. The tool does not check this yet; look at it by hand.
4. **Low aircraft without a movement are explained.** Look at the hexes
   behind a large `low without a movement`: helicopters and light aircraft
   beside the airport are expected; airliners mean a gate misses them.
5. **Suspicious tracks are looked at.** For the hexes of points 2 to 4,
   and the `second approaches` not found as go-arounds, look at the trace
   (or a flight tracker) before trusting the entry.

Known traps found this way:

- KJFK 13R: two aircraft flying at about 100 ft along the shore across
  the 13R approach counted as arrivals 10 to 19 times a day (point 2: a
  few 13R arrivals whatever the wind).
- A helicopter that landed and lifted off 8 minutes later looked like a
  go-around (KJFK 2026-11-15); departures after a landing no longer count.
- Looking for second approaches in a circle around the reference point
  picked up LGA and Hawthorne traffic near KJFK and KLAX; they are looked
  for on the finals only.

Write what was checked, and on which days, in the entry's `checked`
(`--out` drafts it).

## Caveats

- One day may use one direction only: a runway end without traffic keeps
  its entry. Use days with both wind directions.
- Offset or curved approaches pull the measured centre towards the
  approach path; check the offset against the airport's charts before
  moving a centre by much.
- A low flight across the far end of a gate along the runway's track can
  count as an arrival (at KJFK two aircraft flying at about 100 ft along
  the shore across the 13R approach, 10 to 19 times a day). Look at the
  hexes when a runway end has a few arrivals that its wind does not explain.
- Gate heights depend on how low the receiver hears; the recommendation
  covers the track, centre and width only.

## Checking the detection against known cases

`regress.py` replays recorded days with toganomon's detection (`finals.py`
since 1.0: each final decided by how it ends) and checks the known cases
in `cases.jsonl`: go-arounds that must be found (with their runway, and
`pair`, through the arrival gate, or `missed`, given up before it),
aircraft that must not get one (a false go-around once seen), and days
with none. Run it after every change to the detection. All 34 RJFF cases
passed with it on 2026-12-31, as they did with 0.12's detection.

```sh
tools/tune/regress.py --data adsblol=data --data own=/archive/globe-history \
    --metar metar-2026-11.txt --metar metar-2026-12.txt --save before.json
# ... change toganomon.py ...
tools/tune/regress.py --data adsblol=data --data own=/archive/globe-history \
    --metar metar-2026-11.txt --metar metar-2026-12.txt --against before.json
```

```
PASS RJFF 2026-11-19 TWB207: go-around 10:18Z RWY16 missed
PASS RJFF 2026-11-20 JFS91: none
SKIP RJFF 2026-11-24 own: no traces (4 case(s))
...
29 passed, 0 failed, 2 skipped
changes since before.json: 1
  RJFF adsblol 2026-11-19: movements 16 205/207 34 3/3 -> 16 206/207 34 3/3
```

Each case names its `source`, the traces it was checked with, and
`--data NAME=DIR` says where those are on your disk; a case without its
traces is skipped. A day is `DIR/YYYY/MM/DD/traces` (readsb's globe
history), `DIR/YYYY/MM/DD` or `DIR/YYYY.MM.DD` (`extract_traces.py`).

- `adsblol`: adsb.lol's daily globe history cut with `extract_traces.py`;
  anyone can fetch the day and check these.
- `own`: the maintainer's receiver; only the maintainer has these. They are
  in the file because the answers (callsign, hex, time, runway) are no
  secret and show the format; no position is stored.

A failed case makes the exit status 1. `--save` and `--against` go further:
they keep each day's movement counts and go-arounds and list every change,
also where no case says anything (a change is for a person to judge, not a
failure). Add a case when a go-around is confirmed (on FlightAware, or by
ear) or a false one is fixed, with `basis` saying how it is known.

## How far down the receiver sees (experimental)

`visibility.py` is stage 1 of a planned rework of the go-around detection
(each final judged by how it ends; `finals.py`, not used by toganomon.py
yet). It replays trace days with the current detection and, for each
runway end, says how the ordinary arrivals were last seen: a ground point,
lost (no point for 60 s), or still airborne after 10 minutes; and for the
lost ones, the height above the airport and the distance past the
threshold where they were lost (10th, 50th and 90th percentile), then the
median week by week.

```sh
tools/tune/visibility.py RJFF --data ~/archive/globe-history \
    --metar metar-2026-11.txt --metar metar-2026-12.txt [--json FILE]
```

```
RJFF: 33 days, 7096 arrivals, QNH yes
  end        n  ground   lost  air   lost ft p10/50/90   m past thr p10/50/90  usable
  16      5547       0   5547    0         101/162/225         -948/-829/-667  yes
  34      1549       0   1549    0         144/219/346       -1744/-1020/-947  yes
```

Most receivers never see a landing aircraft on the ground: it drops out of
sight a little before the threshold, at a height set by the receiver and
the runway end (above: a home receiver some kilometres away; adsb.lol's
feeders for the same days lose them at about 400-500 ft). Receivers near a
large airport see the ground instead (KLAX, RJBB, RJTT: 97-99% ground
points). A runway end is `usable` with at least 100 arrivals and either
mostly ground points or a median floor between -200 and 1500 ft; a median
that moves by more than 100 ft from one week to the next is marked MOVED
(the antenna or the receiver may have changed). Counts and percentiles
only: no position is printed.

## Each final by how it ends (experimental)

`compare_finals.py` is stage 2 of the same rework. `finals.episodes()`
opens an episode when an aircraft comes down a runway end's descent-path
band and closes it by how it ends: landed (a slow ground point, or lost in
the band and not seen climbing within 10 minutes), go-around (a climb from
the lowest point with no ground point), touch-and-go (a ground point, then
a climb), ga_or_tg (lost low, seen again climbing: the receiver cannot
tell), left (out of the band first, or lost far below the glide path) or
open (undecided where the data ends). The episode owns its climb, so it is
never also a departure. The tool replays trace days with the current
detection and with the episodes side by side, and lists what differs:

```sh
tools/tune/compare_finals.py RJFF --data ~/archive/globe-history \
    --metar metar-2026-11.txt --metar metar-2026-12.txt \
    [--cases tools/tune/cases.jsonl --source own=DIR --source adsblol=DIR] [--save FILE]
```

```
2026-12-03: go-arounds current 1 new 1; 16 arr 207/208 (+0 open) dep 206/206 34 arr 6/6 (+0 open) dep 5/5; episodes go_around 1 landed 214
```

A difference is for a person to judge, not a failure. Callsigns, hex,
times and runway ends only: no position is printed.

## The live shadow against the current detection (experimental)

With `[finals] shadow = true` (Docker: `TOGANOMON_FINALS_SHADOW=1`) every
run logs the newly decided finals to `finals-shadow.jsonl` next to the
state. `compare_shadow.py` sets that log against the console's
`movements.json` and `go-arounds.json` of the same host:

```sh
docker cp toganomon:/var/lib/toganomon/finals-shadow.jsonl .
docker cp toganomon:/srv/toganomon/movements.json .
docker cp toganomon:/srv/toganomon/go-arounds.json .
tools/tune/compare_shadow.py --shadow finals-shadow.jsonl \
    --movements movements.json --go-arounds go-arounds.json
```

It counts, per runway end, the current ADS-B arrivals that were not
go-arounds against the shadow's landed episodes, and lists the go-arounds
and arrivals only one side has (same hex within 300 s is one event).

## compare_lists.py: the lists made from finals.json against the current ones

With `[finals] shadow`, toganomon also writes `go-arounds-shadow.json` and
`movements-shadow.json` next to the state: the console's two lists made
from `finals.json`, in the readers' own shape. `compare_lists.py` puts them
beside the current `go-arounds.json` and `movements.json`: the arrivals,
go-arounds and departures only one side has, the go-arounds whose outcome
or missed differs, and how the arrival times compare (`t`, and `gate_t`,
the current detection's arrival time). Callsigns, hex, times and runway
ends only.

    tools/tune/compare_lists.py --movements movements.json --go-arounds go-arounds.json \
        --shadow-movements movements-shadow.json --shadow-go-arounds go-arounds-shadow.json

