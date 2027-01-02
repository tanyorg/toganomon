# Design notes

Why toganomon works the way it does. The other documents say how to use
it; this one is for whoever changes it. Most rules here were born from a
case that went wrong: the case comes with the rule, and the numbers come
with the traffic they were measured on.

Where a reason is not known, the note says so rather than guess.

Last reviewed: 2027-01-02 (1.0.0-beta.1: the detection on finals, the console redesigned, the code in modules).

## How to read this note

```
Airport (one per instance: a reference point, an elevation, its runways)
  └─ Runway end
       ├─ Final (one approach down a band around the end's glide path,
       │    decided by how it ends: landed, go-around, touch-and-go,
       │    go-around or touch-and-go unseen, left, or still open)
       │    └─ Go-around (probable: a final that climbed again without being
       │         seen to land; a missed approach when it never reached the gate)
       │          └─ Outcome (the aircraft's next final: landed, again,
       │               not landed within an hour, or unknown)
       └─ Gate (a box around the runway's extended centreline, below a height)
            └─ Gate pass (an arrival or a departure: a departure outside any
                 final, an arrival's time, MLAT movements)
```

Candidate feeds both: a prefilter (within 15 km, below 6000 ft, kept
for 5 minutes), not a judgement. Coverage is separate: where this receiver
loses aircraft, from ADS-B positions only.

- To change a number, read §5 first (what does not change), then §2
  (where the number came from) and §7 (how to check the change).
- To change a judgement, read §4 first (the case that made the rule),
  then §1 (what the words mean).
- To change how the console looks, read §8.

## 1. What the words mean, and what they do not

**Airport.** One airport per instance: a reference point, an elevation
and its runways (`airports.json`, or `[airport]` and `[[runway]]` in the
configuration). Everything is measured from there, in the frame of a
runway: km along and across its centreline, height above the airport.

**Gate.** A box around a runway's extended centreline, below a height,
for aircraft tracking along the runway. It is the only way toganomon
sees a movement: no ATC data, no flight plans, no schedules.
- Not a fix or a procedure: an aircraft that lands without passing
  through it (a circling approach, a receiver that loses it low) makes no
  movement.

**Gate pass.** One pass through a gate: an *arrival* (descending, below
the arrival height) or a *departure* (climbing below the departure
height, confirmed by a real climb).
- Not a flight, and since 1.0 not the judge of an arrival either: an
  arrival is a final that landed, and the gate pass gives it the time
  0.12 counted it at (`gate_t`). A departure is a gate pass no final owns
  (a go-around's climb belongs to its final).
- Recorded once per aircraft and kind within 20 minutes unless the other
  kind came in between, and kept as they are in the movements log.
- An MLAT movement is listed, never counted (see 3).

**Final.** One approach of one aircraft to one runway end: from where it
comes down a band around the end's glide path (800 ft above, 600 ft
below, wider farther out; 3 degrees by default, learned per end, see 2)
to how it ends. It ends *landed* (seen on the ground, slow past the
threshold, or lost low inside the gate and not seen climbing within
`look_s`), *go-around* (climbing from its lowest point without touching
the ground), *touch-and-go* (ground, then a climb), *go-around or
touch-and-go* (it climbed after a time unseen over the runway or low:
this receiver cannot tell), *left* (out of the band, past the runway
without climbing, lost below the path or before the gate), or *open*
(not decided yet).
- Not a fix or a procedure, and not a flight plan: the band is drawn
  from the runway alone.
- The core of the design: *did not land* is decided by a climb that was
  seen, never by data that is missing (see 4, "Why finals").

**Candidate.** An aircraft near and low enough (within 15 km of the
reference point, below 6000 ft) that its readsb trace is read. A
prefilter, not a judgement: the traces are one file per aircraft, and
reading every one each minute would cost a file and a JSON parse per
aircraft heard, for aircraft that cannot be in a gate. An aircraft stays
a candidate for 5 minutes after it was one (see 2).

**Go-around.** Always *probable*. A final that ended in a go-around, a
touch-and-go, or one of the two unseen; a *missed approach* when it was
given up before the arrival gate (no `gate_t`).
- Not confirmed by anyone: inferred from ADS-B alone, so the console and
  the JSON say "probable". A go-around ordered by ATC, a training
  approach and a missed approach all look the same.
- Counted once, as a go-around: the summary, MOVEMENTS (one G/A row) and,
  since 1.0, the STATS days leave out its arrival and its climb. Arrival,
  go-around, arrival again: 1 arrival, 0 departures, 1 go-around.
- The movements log still keeps every gate pass (there: 2 arrivals,
  1 departure). STATS days before 1.0 counted every gate pass, so they
  read higher by the go-arounds of the day.

**Outcome.** What the aircraft did after a go-around: its next final
within an hour. *Landed*, *again* (another go-around; repeated ones are
a series, ×2, ×3), *not landed* within an hour, or *unknown* when the
state was lost before it could be judged. A final that left passes the
link on to the next one. Re-judged every run until it settles; never
changed afterwards.

**Coverage.** The gaps in the saved ADS-B tracks, summed per cell: the
share of time with no position. It estimates where this receiver loses
aircraft.
- Not a range plot: a cell only exists where aircraft fly, and it says
  nothing about where no one flew.
- A gap is not always the receiver's: the aircraft's antenna shadowed in
  a turn, a transponder fault, the path flown, or data lost on the way
  leave gaps too. Describe it as "where the ADS-B tracks had gaps", not
  as the receiver's range.
- Only tracks with ADS-B positions count: an MLAT-only track says nothing
  about this receiver.

## 2. Where the numbers come from

Defaults live at the top of the module that uses them (`gates.py`,
`finals.py`, `history.py`, `tracks.py`, ...) and in the
configuration's `[gate]`, `[go_around]`, `[finals]` and `[candidates]`. All were set on RJFF traffic
(one receiver, runway 16/34) and then replayed on recorded days of RJBB,
RJTT, KLAX and KJFK (`tools/tune/`).

| Number | Default | Why |
|---|---|---|
| Arrival gate | below 1000 ft | Set on the first RJFF traces (2026-11-12/13). Arrivals are heard down to the runway at both ends of RJFF, so a low gate misses none. |
| Departure gate | below 2000 ft | Departures from RJFF 16 are first heard anywhere from the ground to about 1400 ft. On the 2026-11-14 traces a 1000 ft gate missed 3 of 219 departures, and with a QNH of 1030 would miss about 30 %. At 2000 ft the counts stay 213/219 for every QNH tried. |
| QNH correction | (QNH − 1013.25) × 27 ft, METAR at most 3 h old | ADS-B altitudes are pressure altitudes. In a deep low they read high (about +900 ft at 980 hPa) and lift approaches above the gate on exactly the stormy days that bring go-arounds. |
| Departure confirmed by | +200 ft within 30 s | In gusts the baro rate on final flips positive for single points: JFS91, RJFF 2026-11-20 (290/15G25KT), made a false go-around. The real go-arounds then known climbed 625 ft or more in 30 s. |
| Final band | 800 ft above, 600 ft below the glide path | Wide enough for a final flown a little high or low and for the receiver's height error, narrow enough that an aircraft levelling off below the path or crossing it is not on a final. A final opens when it has come down 200 ft inside the band, heading for the runway (within 45°). |
| Look | 180 s (`[finals] look_s`) | A final lost low inside the gate is a landing once this has passed without a climb seen. Replays of five receivers (RJFF and adsb.lol's RJBB, RJTT, KLAX, KJFK) lost no go-around from 120 s to 600 s and lost some at 60 s; 180 s keeps a minute above that. |
| Glide angle | 3.0°, then learned per runway end | Like ntpd's drift: once a day an end with 30 or more long landed finals in 7 days moves towards their median, at most 0.1° a day, kept within 2.5–3.8°. Once there it settles; a median 0.4° or more from the settled angle is reported every day, not followed (a glide path does not move; heights that seem to are the receiver or the QNH correction). RJFF 16 settled at 2.97° on its first day (its approach chart: 3.0°). `glide_deg` sets an angle by hand. |
| Go-around ground speed | at least 60 kt | Leaves out helicopters and light aircraft flying low along the runway. Deliberately low: turboprops entered the gate at 94 kt in light wind. |
| Emitter category A7 | never a go-around, no final | Rotorcraft. A rotorcraft sending a wrong category is caught by the speed. |
| Missed approach | a final given up before the gate: lowest at 2000 ft or below within 15 km, then up 500 ft within 4 min | Approaches given up before the gate made no arrival: AAR132 RJFF 2026-11-24 (lowest about 1050 ft, 7.5 km out), TWB207 and TWB235 (its second approach) 2026-11-19, JAL323 2026-11-17, all confirmed on FlightAware. A final that climbs out of the band like this is a go-around; one never through the gate has no `gate_t` and is listed as missed. |
| Same aircraft, same kind | once per 20 minutes, unless the other kind came in between | One pass can break into two (a gap in the trace, a rate that flips). On the last 24 hours of RJFF traces to 2026-12-09 (941 aircraft) 1 minute counts 7 arrivals twice; 2 minutes to 1 hour all give the same counts. 20 minutes is well inside that plateau. |
| Candidate kept | 5 minutes | A fast departure goes from the runway to above the candidate height between two runs: ANA260 RJFF 2026-11-19, and 215 arrivals vs 179 departures in a day. trace_recent covers about the last 5 minutes. |
| Runways in use | ends with a movement in 30 min; an end below 15 % of the busiest left out | KJFK's low shore flights across the 13R approach. On RJTT 2026-11-20 this reads ARR 22/23 · DEP 16R/16L, where the last movement's runway flipped between the four. |
| Outcome wait | the next final within 60 minutes | Set at the start (2026-11-13) because a go-around can end in a diversion. The data since bears it out: of the 31 go-arounds in the live history at RJFF to 2026-12-09, 28 landed and 3 went around again, most within 8–24 minutes; the longest took 44 minutes (ABL509, 2026-11-28, holding in 29020G31KT, then landing on the same runway). Since 1.0 the outcome is the aircraft's next final, which says *again* and *landed* the same way. ANA271 (RJFF 2026-12-26) had none within the hour: it diverted to RJTT, and *not landed* is all the receiver can say. |
| Gate track tolerance | 20° | Set on the first RJFF traces (2026-11-12/13): points below 1000 ft near the airport tracked within a few degrees of the runway. On the last 24 hours of traces to 2026-12-09, 15–20° give the same counts; 10° loses 4 departures, 5° loses 6 arrivals and 11 departures; 30–45° add 1–2 departures that turn early. |
| Gate vertical rate | 200 fpm | Only the sign and a clear rate are needed. On the same traces 50–500 fpm give the same counts; 800 fpm loses a fifth of the arrivals (a 3° final descends at about 700–800 fpm). |
| Coverage cell | 2 km × 2 km × 1000 ft, north-up from the reference point | Chosen by eye on RJFF (2026-12-03), as a first try: larger cells filled the sky with boxes, smaller ones left a mottled picture with too few tracks in each. Not measured; a different receiver or airport may want another size. |
| Coverage gap | no position for 60 s or more (gaps over 10 min not counted) | ADS-B aircraft report a position every second or two; even in readsb's thinned traces the median interval is 6.4 s, and only 1.2 % of intervals reach 60 s (the last 24 hours of RJFF traces to 2026-12-09, 130,000 intervals). So 60 s without a position is not the transponder's normal pace: most often the receiver lost the aircraft (other causes: **Coverage** in section 1). Over 10 minutes the aircraft left and came back. |
| Coverage cell shown | from 3 tracks | A fast aircraft spends only seconds in a 2 km cell, so a limit by time hid the cells far out and high up; counting tracks keeps them. |

## 3. Where the data stops

Two lines run through everything toganomon reads and writes: MLAT is
listed but never judged or passed on, and nothing it writes for sharing
says where the receiver is.

### MLAT: listed, never counted, never judged

A movement seen only by MLAT is listed (MLAT ONLY, `src` `"mlat"`) and
never counted in the summary, never part of a go-around or a missed
approach (since 2026-12-01). Two reasons, either enough on its own:

- **Quality.** MLAT positions are coarse and late at low height: at RJFF
  on 2026-12-01 a quarter of those below 3000 ft were over 10 s old, with
  jumps of kilometres. A go-around is decided by a few hundred feet in
  half a minute. An MLAT position also jitters in flight, so TOUR (the
  console's camera tour) does not follow an MLAT aircraft (its line would
  be ragged).
- **Whose data it is.** MLAT results are computed by the MLAT network
  from many feeders' receivers, for the feeders' personal, non-commercial
  use, without redistribution. They are not this receiver's to pass on.

What it costs: an MLAT-only go-around is no longer found. RJTT
2026-11-20, JAL692, an E190 seen only by MLAT, went around at 675 ft; it
was found before 2026-12-01 and is now only listed.

What follows from the second reason, for everything meant to leave the
machine:
- **SAVE** writes ADS-B positions only.
- A go-around's **track** in go-arounds.json (the GO-AROUNDS view, and an
  image made from it) holds ADS-B positions only; a stretch of MLAT ones
  shows as a gap.
- **MLAT** turned off leaves MLAT out of the view for a screenshot to share.
  Only the view: toganomon and the lists go on as before.
- **COVERAGE** is summed from ADS-B positions only (MLAT added 13 s of
  48,000 lost seconds at RJFF, 2026-12-03); a track with no ADS-B position
  says nothing about this receiver anyway.
- The **counts** of MLAT aircraft and the MLAT labels in the lists are
  fine to show: they say that MLAT was received, not where anything was.

### The receiver's place

A picture of what one receiver hears shows where it is: the holes in its
coverage come from the terrain and buildings around it, and tar1090
shows roughly where it is.
- Saved tracks are written in the frame of the runway used (km along and
  across, height), never in latitude and longitude.
- **COVERAGE is off by default.** Turned on, its pictures stay with the
  owner; SAVE takes coverage only when it is on, and the published demo
  cuts it to a corridor along the track (`tools/demo_coverage.py`).
- The stack sends no callsign or position anywhere. It fetches METAR and
  TAF from NOAA and, once a day, the route data; routes are looked up on
  the owner's own server.
- The documents tell the owner to keep the console and tar1090 on the
  LAN or behind a VPN: the console has no login.

## 4. What went wrong, and the rule it left

Each rule below came from a case. The go-around cases are kept in
[tools/tune/cases.jsonl](../tools/tune/cases.jsonl) and replayed by
`regress.py` before a change: 34 at RJFF so far, 31 go-arounds (9 of them
missed approaches), 1 false go-around that must stay gone, and 2 days that
must stay without any. These are not the live history's 31 go-arounds
(section 2): the cases also hold go-arounds found only by replaying days
after a rule was added, and the live history is not rewritten (TWB235
below). Cases from adsb.lol's public data can be replayed
by anyone; the others only on the maintainer's receiver.

### Why finals (1.0)

Until 0.12 a go-around was an arrival and a departure of the same
aircraft within 10 minutes, and every case below added a rule to that
pairing, until the rules were hard to see as a whole. 1.0 asks one
question instead: *was the aircraft on a final, and did it then not
land?* Each final is decided by how it ends, and *did not land* needs a
climb that was seen.

The reason is in one go-around. APJ282 (RJFF 2026-12-30) went around
with its lowest point 0.7 km before the threshold at 158 ft; ordinary
landings on the same runway that day disappeared at about 0.53 km and
156 ft. Where the data stops says nothing about landing or not: this
receiver hears no point on the ground at RJFF at all, while the
receivers in adsb.lol's data at other airports hear 96–99 % of landings
down to the ground. What a receiver cannot see is different everywhere;
a climb seen is the same everywhere.

All the cases below still pass with finals (34 of 34, `regress.py`).
The rules they left in the gate (the departure's climb, the callsign at
the pass, the candidate kept) still apply to gate passes; the pairing
rules went with the pairing.

### What the side-by-side comparison found (1.0)

Before finals replaced the pairing, both ran on the same days (33 RJFF
days on this receiver, adsb.lol's RJBB, RJTT, KLAX and KJFK) and every
difference was classified. Most were 0.12's mistakes or holes in the
data; the rest made a rule of the finals.

| Case | What happened | Rule |
|---|---|---|
| AAR132, RJFF 2026-11-24 | 0.12 settled its first go-around as *landed*: the next arrival in the gate was taken as the landing, though that approach went around again. | The outcome is the aircraft's next final, by how that final ended: *again*. |
| AAR1145, RJBB (adsb.lol) | Unseen for a while over the runway, then climbing: no departure pass, so 0.12 found no go-around. | A climb after a time unseen over the runway or low is a go-around or a touch-and-go: this receiver cannot tell which. |
| Finals lost 5–13 km out, RJBB, RJTT, KLAX, KJFK (adsb.lol) | At 974–2,507 ft, where a day's data ends: the first finals counted them as landings, since no climb followed. | A final lost low is a landing only inside the arrival gate; one lost before it has *left* (`lost_before_gate`): a reception lost is not a landing. |
| N69F, KJFK | Landed, took off again 9 minutes later: read as a go-around of the same final. | A final unseen for longer than `look_s` closes, unless it comes back climbing. |
| RJBB 24L/24R | Parallel finals: 140–160 a day taken for the wrong runway and *left*. | A final opens in the band nearest its centreline and moves to the parallel one it settles on (1–14 a day left). |
| Arrival times, RJFF | Timed by the gate box and height alone, 484 of 6,776 arrivals came 3–19 s before 0.12's. | `gate_t` uses the gate's own test (track, descent): the same time as before, to the second, at all five airports but two KJFK arrivals. |

### A go-around that was not one

| Case | What happened | Rule |
|---|---|---|
| JFS91, RJFF 2026-11-20, 290/15G25KT | On a gusty final the baro rate flipped above +200 fpm for single points: a departure right after the arrival, so a go-around. | A departure needs a real climb: +200 ft within 30 s. Kept in the cases as "none". |
| JAL790, APJ219, APJ117, RJBB (adsb.lol) | On the take-off roll the baro rate read a few hundred ft/min down in the gate: an arrival, then the departure, so a go-around. | No arrival within 2 minutes after a point on the ground. |
| A Sikorsky S-76, KJFK 2026-11-15 | Sent category A1, not A7; arrived at 61 kt, landed out of coverage and lifted off 8 minutes later. | A departure after the aircraft was on the ground slower than 60 kt is a new flight, never paired. A touch-and-go stays faster and still counts. |
| Shore flights across 13R, KJFK | Two aircraft at about 100 ft along the shore made 10 to 19 "arrivals" a day on 13R. | Runways in use leave out an end with under 15 % of the busiest end's movements. The arrivals themselves are still counted: a gate cannot tell. |

### A go-around that was missed

| Case | What happened | Rule |
|---|---|---|
| RJFF 16 departures, 2026-11-14 | First heard anywhere from the ground to about 1400 ft: a 1000 ft departure gate missed some, and would miss about 30 % with a high QNH. | The departure gate is 2000 ft. |
| Deep lows | Pressure altitudes read high and lift approaches above the gate on the stormy days that bring go-arounds. | Gates are compared after a QNH correction from the METAR. |
| ANA260, RJFF 2026-11-19 | On the ground at one run, at about 3700 ft at the next: its departure trace was never read (215 arrivals vs 179 departures that day). | A candidate stays one for 5 minutes. |
| AAR132 2026-11-24, TWB207 and JAL323, RJFF | Approaches given up on the final before the gate made no arrival, so no go-around. Confirmed on FlightAware. | Missed approaches above the gate are go-arounds too (since 2026-11-25). |
| JAL323, RJFF 2026-12-26 | Turned onto the 34 final outside the gate and came down to about 700 ft 5.6 km out still 20–27° off the runway track, then climbed once aligned: no arrival, and no low point on a final, so it was logged as a departure. | A missed approach's lowest point may be off the runway track (inside the final's width, beyond the runway end); the climb from it must then be along the same final (since 2026-12-26). |
| TWB235, RJFF 2026-11-19 | Went around over runway 16, then gave up its second approach above the gate and finally landed on 34, 41 minutes after the first. The live history, written before missed approaches were found, says the first go-around ended *landed*; the replay finds the second. | The history is not rewritten when a rule changes: the cases file is the corrected record. |
| JAL692, RJTT 2026-11-20 | An E190 seen only by MLAT went around at 675 ft; found once MLAT positions got a track. | Given up on purpose since 2026-12-01: MLAT never makes a go-around (see 3). |

### Right event, wrong details

| Case | What happened | Rule |
|---|---|---|
| KAL788 logged as KAL787, RJFF | An aircraft tracked since its arrival still sent the arriving flight's callsign at the departure gate. | A departure takes the callsign and category sent within 60 s after the pass. |
| JNA504 logged as JNA503, RJFF | A steep climb confirmed the departure before the new callsign came, and a recorded movement is not rewritten. | A departure is held back until a callsign came after the pass, or for 60 s. |
| ESR943 and JAL329, RJFF 2026-11-15 | Their go-around tracks ended 7–10 minutes before the landing: settled before readsb rewrote trace_full. | A go-around settles only once trace_full reaches the end of its track (at most an hour). |

### Records that could be lost

No record was lost. The first two holes were closed before anything fell
through, on one wish: a history gathered over months should not vanish
because of one bad moment. The third happened, and was seen before the
map was used; the fourth happened on the test install and was found by
counting the day's arrivals two ways.

| Case | What happened | Rule |
|---|---|---|
| A history file that cannot be read (2026-11-14) | It was read as empty, so the next write would have replaced the history kept forever with only the newest entries. | An unreadable history is never written over: nothing is written until it is fixed; the last 24 hours wait in the state. |
| A Pi rebooted after a late go-around (thought through when installing on a Pi, 2026-12-07) | The state in RAM is lost; an hour later the go-around would settle as *not landed*, though its landing had been seen. | A landing already found is kept; a pending outcome settles as *unknown*, never as a false *not landed*. |
| The RJAA map, 2026-12-08 (this one happened) | The coastlines had a gap (an OSM edit half done), so all of Honshu was drawn as sea. | The map tool writes nothing when the coastlines do not close, and says why. |
| Moving from the shadow to finals, 2026-12-31 (this one happened, on the test install) | The day rebuilt from the traces skipped the finals of the last hour: the shadow had marked them written. 13 arrivals were missing from MOVEMENTS until the day was rebuilt again. | A rebuilt day starts from nothing marked: all of it is new to the state. |

### A day that must stay quiet

RJFF, 2026-12-06: thunderstorms and holding stacks all day, 190 arrivals
and no go-around. Kept in the cases as a day without any, so a rule that
finds go-arounds in bad weather alone fails the replay.

## 5. What does not change

These hold across releases. A change that breaks one is a different
program, and needs a reason stronger than convenience.

- **The standard library only, where it runs.** `toganomon.py`, its
  modules and `fetch_wx.py` need Python 3.11 or later and nothing else (3.11 for
  `tomllib`). Pillow is for the map tool only, run once per airport.
- **A few files to install, in one directory.** `toganomon.py` (the
  configuration, one run, `--check-config`) and the modules it imports,
  split from it in 1.0: `common.py` (shared helpers), `airport.py` (the
  runways, the traces, the METAR), `gates.py` (gate passes, candidates),
  `finals.py` (each final by how it ends), `history.py` (the go-around
  history and the console's lists), `stats.py`, `catch.py` and
  `tracks.py`; with `fetch_wx.py`. Installing stays copying the release's
  `.py` files into one directory (`/usr/local/lib/toganomon` on a Pi,
  linked from `/usr/local/bin`; `/app` in Docker) and writing a
  configuration. `--check-config` says which module is missing, and
  `toganomon.py` copied alone stops with one line saying what to copy.
- **The console needs no build.** Plain scripts and style sheets, one
  `?v=` stamp per file (`tools/stamp_console.py`), three.js 0.147.0 kept in
  `console/lib/`. What is in the repository is what the browser gets.
- **What changes every minute stays in RAM on a Pi.** The state (with the
  last day's finals) and the JSON for the console live in `/run`; only the
  records (histories, logs, saved tracks, the learned glide angles) reach
  the SD card, about 60 MB a day with COVERAGE on. A lost state rebuilds
  its last day from readsb's traces.
- **When unsure, stop rather than write.** An aircraft.json readsb no
  longer updates is not counted; an unreadable history is not written over;
  an airport that cannot be found stops the container with the reason; a
  map whose coastlines do not close is not written.
- **Say what is not known.** A go-around is *probable*; a final this
  receiver could not see touch down is *go-around or touch-and-go*; an
  arrival still open past the gate is listed as not decided yet
  (`"decided": false`); an outcome that could not be judged is *unknown*,
  never a guess; a recorded movement or outcome is not rewritten
  afterwards.
- **Nothing leaves the machine but what the owner shares.** No account, no
  cloud, no feeding of any network by toganomon itself; it fetches only
  METAR/TAF and the route data (see 3).

## 6. What it does not do, on purpose

- **No go-around from MLAT** (see 3). The MLAT-only go-arounds it costs
  are accepted.
- **No voice and no datalink.** toganomon reads ADS-B positions only. The
  contents of radio communications (ATC voice, ACARS) are not its
  business: in Japan, the Radio Act (art. 59) forbids divulging or using
  communications not addressed to you.
- **No ATC, flight plan or schedule data.** Every movement and go-around
  is inferred from what the owner's receiver heard, and says so. Routes
  come from a public standing-data file by callsign, and a route the
  position contradicts is marked `?`.
- **Live data from the owner's receiver only.** Public archives (adsb.lol)
  are used to tune and test airports, not to run on them.
- **No login.** The console is for a LAN or a VPN; it does not try to be
  safe on the internet, and the documents say so.
- **No attitude in Cockpit.** Cockpit (in the console) faces the
  aircraft's reported track and tilts with its flight path angle (climb
  rate over ground speed), not with its heading and pitch, and keeps the
  horizon level: ADS-B carries no attitude, and a bank worked out from the
  turn rate would be made up. Live, the eye glides between positions;
  the positions are never interpolated. Over a recorded track it follows
  the replay, which interpolates between the saved positions as it always
  has. Only the view changes: what is detected and saved does not.
- **RIDE goes by what happens, not by a clock.** Cockpit's RIDE stays
  with an aircraft until it is no longer heard, has slowed after landing,
  or (a departure) has left the area; there is no time limit, so an
  approach or a climb is not cut short, and an arrival that goes around
  is kept. It picks from the same arrivals and departures as TOUR, ADS-B
  positions only. Only when there are none does it fill in with one
  picked as SKY picks, on TOUR's clock (40 s), so the view keeps flying
  instead of waiting. It is a view: nothing is detected or saved by it.
- **No go-around forecast.** A forecast from the TAF and the go-around
  rate per 100 arrivals would need months of arrivals with the weather at
  the time. A single bad-weather day with no go-around (RJFF 2026-12-06,
  see 4) shows that thunderstorms in the TAF alone say little.

## 7. How a change is checked

### Two questions, two tools

- **Does the gate fit the airport?** `tools/tune/tune_airport.py` replays
  recorded days and measures each runway's track, centre and width from
  the traffic. Geometry only: a gate can fit well and still count the
  wrong aircraft (KJFK 13R).
- **Is the judgement right?** `tools/tune/regress.py` replays the known
  cases (section 4) and says PASS or FAIL for each: go-arounds that must
  be found, a false one that must stay gone, days that must stay quiet.

They are apart because each hides the other's mistakes. A good fit says
nothing about helicopters or gusts; a passing case list says nothing about
an airport it has no case for.

### Before and after a change

- The unit tests (`python -m unittest discover -s tests`, the three
  `node tests/*_test.js`) and `tools/stamp_console.py --check` run before
  every commit, and again on GitHub Actions for every push.
- A change to the detection also runs `regress.py` before and after
  (`--save`, then `--against`), so a case that changes is seen.
- A new rule for the detection passes three checks: it names no flight,
  airport or weather; its reason is physics or how the receiver works,
  not one case; and every replay explains every difference it makes. A
  special case (a flight inspection's repeated approaches) is replayed to
  see what the design says, not designed for.
- A large change runs beside the old one before it replaces it: measure,
  compare side by side, classify every difference, and replace only when
  the known cases pass, nothing is lost that cannot be explained, and
  each runway end has enough arrivals and go-arounds behind it (1.0:
  replays of 33 RJFF days and five receivers, then a live shadow).
- A change that cannot be tested this way (how the console looks, a real
  day's sky) is checked by eye in the browser, on a live receiver.

### What "supported" means

An airport is listed in the README by what was checked:
- **Run live with a receiver:** RJFF, every day since November 2026.
- **Tuned on recorded traces, not run live yet:** RJBB, RJTT, KLAX, KJFK.

Nothing else is called supported. The ground maps for 121 airports in
Japan (release `maps-jp-20261215`) are drawn from public data (OurAirports,
OpenStreetMap) for owners to use as a reference when they set up their
own airport; a map is not support. An airport added by its owner from a
`make_airports.py` draft is the owner's to check, with `--check-runways`
and `tune_airport.py`.

## 8. How it looks, and why

The console is an instrument panel, not a web page. Each colour, button
and gap must have a reason that can be said; what has none is taken away.

### Colours

The ground is black (dark grey): text and colours stand out on it, and it
does not glare at night. Text is white, labels grey. A colour means one
thing wherever it appears. TRACK 3D's tracks and aircraft are coloured by
height with tar1090's colours (its default ColorByAlt hues), the same scale
as the tar1090 map under them: a scale, not one of the colours below, and
kept as it is.

| Colour | Means |
|---|---|
| Blue | an arrival; descending |
| Green | a departure; climbing |
| Amber | caution: a go-around (its mark, and the aircraft's callsign after it), the "?" before a route that does not fit, a report getting old |
| Red | data stopped (a report or the aircraft feed); a gust |
| Purple | MLAT: listed, never counted, never judged (§3) |
| Orange | the wind (RWY/WIND's arrow and sector) |

Anything else is white or grey. A colour that appears means something is
there to see; a screen in colour everywhere would hide it.

### Type

Values (times, heights, callsigns, counts) are monospaced, so digits line
up and a change can be followed down a column. Labels and headings use a
proportional face, so a heading and what it heads tell apart at a glance.

### Buttons

A button is a separate key with rounded corners, as on a flight deck, not
a joined bar. A key that is on, or the one chosen of several, is **white
on green** (`#238636`): the convention of the Boeing 787 flight deck,
where a selected key lights green. The green is darker than the
departures' green so the white text reads. A key that is off is dim.
This holds for the ground switch (tar1090 / 3D MAP / Cockpit), the
window buttons (an open window) and TRACK 3D's switches (FOLLOW, LABELS,
WIND, MLAT, AIRPORTS, TOUR, COVERAGE, COCKPIT). Two ways of looking at
the same thing are one key, not two to choose from: TRACK 3D's 3D / 2D
key names the view in use and switches it, so its state is read in one
place.

