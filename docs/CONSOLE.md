# Using the console

The console is one page of floating windows over the tar1090 map, or over
TRACK 3D's live sky. This is the full tour; the [README](../README.md) says
what toganomon is and how to start it.

- [What counts as a go-around](#what-counts-as-a-go-around)
- [The page](#the-page): windows, the ground, the header, routes, the chime
- [The windows](#the-windows): RWY/WIND, LAST 24H, GO-AROUNDS, MOVEMENTS,
  TRACKED AIRCRAFT, CATCH, FLIGHT
- [TRACK 3D](#track-3d): views, the live sky, WIND, playback, SAVE, MLAT, COVERAGE
- [pocket (a phone)](#pocket-a-phone): one screen, its 3D, its cards on a
  page of your own
- [The map is tar1090](#the-map-is-tar1090)

## What counts as a go-around

- **Finals.** Every approach is followed down a band around the runway
  end's glide path (3 degrees by default, then learned per end from the
  traffic), from where it starts down to how it ends: landed, go-around,
  touch-and-go, go-around or touch-and-go (this receiver could not see
  which), or left. Not landing is decided by a climb that was seen, never
  by data that is missing.
- **Go-arounds.** A final that climbs again from its lowest point without
  touching the ground: 200 ft within 30 s near the runway, or 500 ft
  within 4 minutes from 2000 ft or lower. Seen on the ground first, it is
  a touch-and-go; climbing after a time unseen low over the runway, a
  go-around or touch-and-go. All three are listed as go-arounds, once
  each: their arrival and climb are not counted again.
- **OVER RWY and ON FINAL.** A go-around that passed the arrival gate
  first is OVER RWY; one given up before the gate (a missed approach) is
  ON FINAL.
- **Arrivals.** A final that landed: seen on the ground, slow past the
  threshold, or lost low inside the gate and not seen climbing within
  3 minutes (`[finals] look_s`). Its time is when it passed the gate.
  While a final past the gate is not decided yet, MOVEMENTS shows its ARR
  blinking; it then stays lit, or turns into G/A in the same place.
- Each go-around is kept with the METAR wind and its head/cross
  components, what happened next (landed / went around again / did not
  land), the registration and type, and a thinned track.

### What it cannot see

- An approach given up higher than 2000 ft, or flown outside the band
  (a circling or curved approach, or more than 800 ft above the glide
  path), is not counted. A missed approach above the gate is counted when
  it came down the band low enough (e.g. TWB207 on 2026-11-19, 7 km short
  of RJFF RWY16 at about 1000 ft).
- What is not received cannot be judged. Where the ground and low
  altitudes are not received, a landing is decided by the aircraft being
  lost low and not seen climbing; a departure may first be seen already
  climbing.
- A go-around is "probable": it is inferred from ADS-B alone, without ATC
  audio or any official source.
- Aircraft that send no ADS-B position are only listed: if readsb also
  gets MLAT results, their arrivals and departures appear as MLAT, but an
  MLAT position is too coarse and late at low height to judge a final, so
  they are never counted or judged (`[candidates] mlat` in
  [INSTALL.md](INSTALL.md)).

## The page

### Windows

The buttons in the header open and close them. Drag a window by its title
bar; GO-AROUNDS, MOVEMENTS, TRACKED AIRCRAFT, TRACK 3D and FLIGHT resize
by the grip in the bottom-right corner (a finger works too, on an iPad).
Which windows are open, where and how big, is remembered in the browser
(localStorage).

### The ground: tar1090, 3D MAP or Cockpit

**tar1090 | 3D MAP | Cockpit** in the header picks what lies under the
windows: the tar1090 map, or TRACK 3D full size (MAP ONLY) showing SKY,
every aircraft live (press 3D MAP again, or MOVEMENTS' × LIVE MAP, to
come back to it). tar1090 or 3D MAP is remembered in the browser. With
3D MAP a TRACKED AIRCRAFT row shows that aircraft live, and the windows
stay below TRACK 3D's top row.

**Cockpit** (a trial) puts the eye in the aircraft shown live. With none
shown it rides arrivals and departures in turn (RIDE, AUTO at the top
of the view); that needs the routes (see FLIGHT) and the airport.

- The view faces the aircraft's reported track and tilts with its climb
  or descent (the flight path angle). The horizon stays level: ADS-B
  carries no attitude, so the aircraft's bank and pitch are not shown.
- A drag looks round (all the way round, up and down 60°); a double click
  looks ahead again.
- The aircraft itself, its line and its label are not drawn; HEIGHT is ×1
  while in the cockpit and as before afterwards.
- Another aircraft picked (TRACKED AIRCRAFT, the list) takes the cockpit
  with it.
- Out again: Cockpit or 3D MAP pressed, Esc, another view (a saved
  movement, SKY), or the aircraft not heard for a few seconds. It is then
  3D MAP, behind the aircraft, and a TOUR that was on goes on.
- RIDE picks as TOUR NEAR RJFF does (arrivals first, then departures, the
  nearest first), only aircraft moving in the air (50 kt or faster). It
  goes over to the next when the one ridden is not heard for 8 seconds,
  reports a ground speed under 50 kt for 10 seconds (landed; a missing
  ground speed does not count as slow), or a departure leaves
  TOUR NEAR RJFF's distance; an arrival is ridden while it is heard, a
  go-around too. With no arrival or departure it rides one picked as
  TOUR SKY picks (moving, not one of the last few unless there is no
  other) for 40 seconds, or
  until an arrival or departure comes. Each one starts looking ahead.
  With no aircraft heard at all, the eye stays and turns to the airport
  until one comes. An aircraft picked
  (TRACKED AIRCRAFT, the list) ends RIDE and stays the one ridden.
- A recorded track (a past movement, a go-around with its landing, or a
  file saved with SAVE) can be ridden too: **COCKPIT** next to PLAY, or
  Cockpit in the header while one is shown. The eye is at the aircraft
  where the replay is and faces the way the track goes; it plays at ×1
  (any speed may be picked; the one before comes back on the way out),
  from the start when it was at the end. The time bar still moves it.
  Where nothing was received the track's straight line is flown, as the
  replay always draws it. Out with COCKPIT again, Esc, or another track.

### The header

The airport, with 3D MAP or Cockpit as the ground the compass (north as
seen on the screen, in TRACK 3D's window's top left otherwise), toganomon's
version, UTC and local clocks (each with its date,
YYYY-MM-DD, so a screenshot or recording shows its day), and the METAR and
TAF decoded (wind with its gust, visibility, the weather when there is
some (WX), cloud (SKY: the ceiling, the lowest broken or overcast layer,
else the first layer), temperature/dew point, QNH; the TAF's validity,
wind and the change group in force or next). What got worse since the
METAR before is in amber until the next one: the visibility lower, the
ceiling lower (or one now), a weather not there before or stronger;
better, QNH and temperature are not marked, and the wind is RWY/WIND's to
show. The report before is `metar.txt.prev`, which fetch_wx.py writes
(without it nothing is marked). The METAR's age turns amber after 90
minutes, red after 180; an expired TAF is marked. A click on them shows the raw reports, the TAF one change group a
line.

### Routes

With the routes on (Docker: `TOGANOMON_ROUTES`, on by default; without
Docker see [INSTALL.md](INSTALL.md)), a flight's route by its callsign
shows in MOVEMENTS' ROUTE column, under the callsign in TRACKED AIRCRAFT
and in TRACK 3D's labels: RJTT→RJFF, the stops too.

- They are timetable data (Virtual Radar Server's standing data), so a
  flight can fly something else.
- A route that is contradicted gets an amber **?** before it, the route
  itself in its usual colour, so a route cut short still shows it (in TRACKED AIRCRAFT
  and TRACK 3D by the position or heading, in MOVEMENTS by the row: an
  arrival whose route does not come here), one that cannot be checked (no
  position) is dimmed; otherwise it is shown as is, which means only that
  nothing contradicts it.
- In MOVEMENTS the **?** has a column of its own between the callsign and
  the route, so the routes start in one line, and the route column takes
  what is left of the window's width: widen the window to see a route
  through several airports whole.
- **ICAO / IATA** (in TRACK 3D) switches the codes on the whole page.
- Looked up on your own server: no callsign is sent anywhere.

### The chime

Each event sounds its initial in Morse, sent twice (as a navaid's ident:
a first letter missed is caught the second time), on one pitch (880 Hz,
a dot 80 ms):

| Event | Sound | |
|---|---|---|
| a new go-around | GG | `--. --.` |
| an aircraft newly caught for MIL, or a watched flight first heard (CATCH, below) | CC | `-.-. -.-.` |
| the runways in use change (RWY in LAST 24H) | RR | `.-. .-.` |

RR sounds as a change begins and as it ends: at RJFF, 16 then ARR 16 ·
DEP 34 rings (34 comes in), and so does the next step, to 34 alone or back
to 16; not when the page has just opened, nor after a quiet hour on the
same runway. Two at once play one after the other. All after the first
click on the page, as browsers require; `?chime=0` turns them off.

## The windows

### RWY/WIND

The runways where they are, the ones in use (arrivals blue, departures
green), the METAR wind drifting across them, its gust, variable sector and
the components on the runways in use. Each recorded movement is shown on
its runway once, with its callsign; a go-around and a missed approach in
amber.

### LAST 24H

Arrivals, departures, the runways in use (arrivals and departures apart
where they use different ones), go-arounds (each counted once, as a
go-around, not as an arrival and a departure), and the last go-around when
there was none in 24 hours. Movements seen only by MLAT are not counted:
the STATS page shows them as +n MLAT under its ARR and DEP. **DETAIL ↗** by
the airport's name opens the STATS page in a new tab. The time of the data
is in the airport name's tooltip; it shows under the tiles, in red, only
when the data is more than 3 minutes old (UPDATED). The aircraft the
receiver saw in 24 hours are in TRACKED AIRCRAFT's title (24H SEEN).

### STATS (a page of its own)

`stats.html`, opened by DETAIL ↗ in LAST 24H: one day, 00:00 to 24:00 in
the browser's time zone (`?tz=` another one, `?date=YYYY-MM-DD` a day).
Today's grows every minute; ◀ ▶ and the list pick another day. Top
right, today's numbers say when they were last added to (`UPDATED
2026-12-18 11:09:01 JST`); a day that is over says when it was complete
(`CREATED ...`: the last time a movement or go-around of that day was
written, a few minutes after midnight, or when `--stats-backfill` made it).
**CLOSE** closes the tab, when the browser allows it: one opened by
DETAIL ↗ yes, one opened by hand (the address typed, a bookmark) not, and
then the page says so.

- **Tiles**: arrivals and departures (ADS-B; the MLAT ones as `+n MLAT`
  under them, as in LAST 24H), their total, go-arounds with the rate per
  100 arrivals, the airlines and aircraft types seen and the runway
  changes.
- **MOVEMENTS**: arrivals and departures in 5-minute bins, stacked; a
  dashed line at the time now.
- **RUNWAYS**: a band shaded (white, then greys) by the runway used through the day, the
  arrivals and departures on each, and the changes. A 5-minute bin goes to
  the runway with the most movements in it (a tie keeps the one before),
  and a change is where that runway is not the last one: an arrival on
  the other runway during a quiet spell shows as two changes.
- **AIRLINES**: movements by the first three letters of the callsign
  (MLAT ones included), the most first, with a bar of the arrivals (blue)
  and departures (green) end to end. Callsigns that are not an
  airline's (a registration such as `JA123A`) and movements without a
  callsign are listed apart at the end.
- **TYPES**: the same by ICAO type designator (`B738`, `A21N`, `B78X`),
  as tar1090-db has the aircraft (`aircraft_db`); aircraft it does not
  know are UNKNOWN TYPE at the end. Days written without `aircraft_db`
  say *no type data*; a day of which only part was counted by type (the
  day `aircraft_db` was set) says so under the table.
- **GO-AROUNDS**: time, flight and runway; the flight opens that
  go-around in the console: in the console the page was opened from (by
  DETAIL ↗) while it is open, its GO-AROUNDS window (that tab, moved to
  `#ga=<id>` by its name: shown, not reloaded); else in a new tab. Not in
  a SAVE file.

**SAVE** writes the day shown as one HTML file that opens without the
server (the numbers only: no positions). It shows the day and **SAVED**
where the day picker is, and CREATED / UPDATED as when it was saved. The page reads
`/toganomon/stats/` (toganomon.py's daily statistics, `[stats]` in
[INSTALL.md](INSTALL.md#stats-defaults)); days before toganomon wrote
them can be made from the movements log with `--stats-backfill`.

### GO-AROUNDS

Every go-around; each opens to a north-up track figure (kept for all of
them), with **3D ▸** while its day of saved tracks is there: the whole
go-around in TRACK 3D (for one given up on the final, the arrival that
holds it: an arrival saves its track from 5 minutes before a missed
approach of the same aircraft in the 45 minutes before it), and buttons to flight sites (FlightAware by
default; `[web] flight_links`, see [INSTALL.md](INSTALL.md)). Older ones
are grouped by age (TODAY, YESTERDAY, 2-7 and 8-30 DAYS AGO, then by
month), each group headed by its count, runways and outcomes.
`index.html?ga=<id>` (or `#ga=<id>` on the page already open) opens this
window on that go-around (`<id>` is `hex-seconds`, the `id` in go-arounds.json; a second
or so off still finds it), as the STATS page links to it.

### MOVEMENTS

The arrivals, departures and go-arounds of the last 24 hours (ALL / ARR /
DEP / G/A) with callsign, type, registration and where the position came
from (ADS-B, or MLAT in purple); a row shows that flight's track on the
map, a go-around's ▸ opens it in GO-AROUNDS. The list is rolling (not since midnight),
with a line for each day. A blue bar and badge mark an arrival (ARR), a
green one a departure (DEP); the ADS-B ones match LAST 24H's counts, the
MLAT ones STATS' +n MLAT. An arrival not decided yet has its ARR blinking
(see [What counts as a go-around](#what-counts-as-a-go-around)). An
aircraft that went around has its callsign in amber on its G/A row and
on its rows for an hour after it, so its next landing is easy to find.

Click a row to see that flight on the map, centred on the airport:

- **LIVE** while it is still on its way (up to 15 minutes after a
  departure, 3 after an arrival): the aircraft is selected on the live
  map and its track keeps growing.
- **TRACE** afterwards: tar1090's history view of that part of the
  flight (15 minutes of approach before an arrival, 15 minutes of climb
  after a departure), loaded once.

The line above the list says which flight is shown; **× LIVE MAP** (or
the same row again) goes back to the live map. A **G/A** mark opens that go-around in GO-AROUNDS. While TRACK 3D is
open, a row also shows that movement there.

### TRACKED AIRCRAFT (✈️)

Every aircraft received now (their number in the title, then **24H SEEN**:
the aircraft received in the last 24 hours, from LAST 24H), with callsign, type, squawk, altitude (an arrow
when climbing or descending beyond 250 ft/min) and ground speed, sorted by any of them;
the type comes from the aircraft database through catch.json (a new aircraft
shows ---- until catch.json is next written, within a minute; always ---- without
`aircraft_db`);
MLAT positions in purple, no position (Mode S only) dimmed. An aircraft
just found (an ADS-B position, not heard in the last ten minutes) is shown
at the top for a few seconds, blinking, then slides to its place; MLAT and
no-position aircraft never do, and nothing does when the page opens. A row selects
the aircraft on the map; its **3D** shows it live in TRACK 3D. An aircraft
caught now or watched (CATCH) has its callsign in amber and 🕸️ after it
(pointed at: why; clicked: the CATCH window). One that went around and has
not landed yet (its outcome PENDING) has **G/A** in amber after it, until
it lands, goes around again or an hour passes (clicked: that go-around in
GO-AROUNDS). `GoAroundView.pendingWatch` gives the same to a page of your
own.

### CATCH (🕸️)

Aircraft out of the ordinary, the last 24 hours, the last caught first: when
they were caught (first and last), callsign (the hex without one), type and
why. The number on the button is how many. Why:

- **MIL**: military in the aircraft database.
- **HELI**: a helicopter (ADS-B category A7).
- **TYPO**: a callsign that looks mistyped, with what it was probably
  meant to be (`TYPO → ANA1142` for `ANAA1142`); a usual airline's three
  letters alone (`IBX`) too.
- **CALLSIGN**: not an airline's callsign (registrations, military and
  other operators' callsigns).

Only aircraft with an ADS-B position are judged, never MLAT. A row of one
caught now shows it as a TRACKED AIRCRAFT row does (on the map, or live
in 3D with the 3D ground); one no longer caught is dimmed. The usual
callsigns of an airport that are not an airline's are set in the
configuration ([INSTALL.md](INSTALL.md#catch-defaults)). The window is
closed until its button is first pressed.

A row is one aircraft (its hex), not one flight: an aircraft caught again
under another callsign within the 24 hours keeps its row, with the latest
callsign, and its times span both flights.

A row's **×** puts it away: off the list and out of the numbers (the
button's and the window's) until that aircraft is caught again, when it
comes back as it was. What was put away is kept in that browser
(localStorage), not shared with other browsers; a row gone after 24 hours
is forgotten there too.
A row put away that comes back after it was not heard for a while (an
aircraft that landed, put away, then heard again as it departs) chimes as
a newly caught one would; one put away while still heard comes back
without a chime, as toganomon moves its last time every minute.

An aircraft newly caught for MIL (the configuration's `[catch] chime`)
sounds CC in Morse, unlike a go-around's GG ([the chime](#the-chime)); one
already caught when the page opened, or caught again within the 24
hours, does not. `?chime=0` silences them.

**WATCH**, the input at the top of the window: a flight (`ANA1217`) or a
registration (`JA85AN`) to look out for, such as a friend's flight; several
at once separated by commas or spaces, ten at most. Each must match
exactly: the callsign, or the registration with hyphens ignored (`HS-VZE`
= `HSVZE`); case is ignored. A tag for each: dashed while waiting, pink
while heard (callsign and registration; clicked: shown as a row is),
dimmed once no longer heard; × removes it. Heard for the first time, it
sounds CATCH's CC (once; not again when it comes back), and its
TRACKED AIRCRAFT row is pink with 🕸️. Matched against every aircraft
received, MLAT and no position included. What is typed in is kept only
in that page: nothing is written anywhere, another browser does not see
it, and a reload forgets it. The registration comes from the aircraft
database (aircraft.json, or catch.json's when readsb has none).

### FLIGHT (🎯)

The aircraft shown on the 3D ground: its callsign, route, registration and
type (live too, from `catch.json`), height, speed and the events; an
aircraft caught (CATCH) shown live has 🕸️ and why under them. Shown with the 3D ground, it puts
TRACK 3D's side panel in a window of its own: the callsign, route,
registration and type, the readout and the events (scrolling); it shows
while an aircraft is shown and hides in SKY.

## TRACK 3D

TRACK 3D (🧭) shows a movement, a go-around or the live sky in 3D (or in
2D, a plan view), with the land and sea (bundled for the airports in `airports.json`, or a map you made); it can lie
under the other windows as the page's ground.

The airport is drawn on the ground as on an ATC radar video map: every
runway, its extended centreline 10 NM out from each end with a tick every
nautical mile, and the airport's code at the reference point (ICAO or
IATA, as the **ICAO / IATA** button says; the IATA code comes with the
flight routes). The lines keep their width at any scale, so the airport is
found on the widest view too. A movement shown adds its runway's name and
kilometre marks (every 5 km, out to 20 km); the live sky has none.
Close parallel runways that share one gate in `airports.json` are drawn
as one line between them.

### Picking a movement

One movement is shown in the frame of its runway: the approach or the
climb (15 minutes of it, as in TRACE); for a go-around the whole loop (the
approach, the climb and the aircraft's next arrival within an hour, the
go-around part in amber), the runway, a compass and, if there is one, a
land/sea map. Pick a day and a movement, or click a MOVEMENTS row.
The day list shows NOW while live (pick it to go back to live) and the
days with saved tracks, in the page's time zone, with how long they are
kept (`[tracks] keep_days`); with an older toganomon (no
`tracks/days.json`) it is a date field. The movement list starts with
SKY: ALL AIRCRAFT, back to live as well; both halves of a go-around (the
approach and the climb) are marked [G/A]. A missed approach passed no gate
and has no row of its own: the arrival whose track holds it is marked
[MISSED hh:mm] (from go-arounds.json). A saved movement shown leaves MAP
ONLY (its time strip is needed) and live takes it again, unless MAP ONLY
was pressed meanwhile.
Its buttons are in the top row, by the pickers.

### Views and buttons

- **3D / 2D** is one key: it names the view in use and switches to the
  other. Drag to turn the view, wheel to zoom. Both start north up. 2D is a plan view, one scale over the whole screen and
  every aircraft straight above where it is: there a drag moves the map,
  a right drag turns it, and a faint cross marks the middle, where 3D
  will look. 3D and 2D each keep their own scale while the page is open,
  looking at the same place.
- **ICAO / IATA** switches the codes on the whole page: the routes, the
  airport's code on the ground and the FLIGHT window, live or saved.
- **FOLLOW** keeps the aircraft in the middle.
- **HEIGHT ×** stretches heights only.
- **MAP ONLY** (or m) gives the window to the view.

### The live sky (SKY)

From the picker's first entry or the 3D ground. Every aircraft heard
draws a thin line coloured by height, kept while it is heard (since the
page opened, up to 6 hours: every lap of a holding stack) and fading after
15 minutes; a new callsign, a take-off or 10 minutes unheard starts a new
one. Point at or click the dot at an aircraft's head (while it is heard;
its line alone does not answer) to show it live, with its track so far on
this flight from readsb's traces.

- **LABELS** puts callsign, route and height on every aircraft.
- **SKY: ALL AIRCRAFT** in the movement list (or Esc) lets go of the
  aircraft shown, back to every aircraft with the camera where it is.
- **TOUR** moves the camera for you, in one of three modes (a drag, a
  click or Esc stops it). Each mode keeps its own HEIGHT (at first ×3 for
  SKY, ×1 for the others; a change made during it is remembered by the
  browser); OFF brings back the one before.
  - **SKY** follows an aircraft picked at random (ADS-B positions only,
    not MLAT), the camera gliding over and slowly turning round it,
    another every 40 seconds. One with something going on is four times
    as likely as one cruising level and straight: climbing or descending
    at 500 ft/min or more, below 10,000 ft, or turning at 0.5°/s or more.
  - **AROUND**, **NEAR** and **LANDING** with the airport's code
    (AROUND RJFF, or AROUND FUK with IATA codes) turn slowly round the
    airport from about 50 km.
    In AROUND, when an aircraft lands or takes off (as WIND has it: in the air
    within 10 NM, at most 3,000 ft and along a runway; or rolling at 50 kt
    or more on a runway), the camera glides over to it, the nearest
    first, and follows it; 8 seconds after it has slowed on the runway or
    climbed away, it goes back to the airport. In NEAR it goes over to the
    airport's flights by their routes: an arrival 5–60 km out, the
    nearest first, followed for as long as it is heard (15 minutes at
    most); else a departure 2–40 km out (3 minutes at most); else one picked as SKY picks. ADS-B positions only.
    In LANDING it goes over to the arrival to land next: of the arrivals by
    their routes up to 60 km out (from the runway on), the one with the
    least way to go. One on a final (its track within 20° of the runway's,
    within 1.5 km of the extended centreline) is reckoned to the
    threshold; any other to the final's entry 10 NM out on the centreline
    and 10 NM on, so one on a downwind abeam the field comes after one on
    a 10 km final. The runway in use is the one an arrival was last seen
    on a final for (until then, whichever is shorter). One seen on a
    final by ADS-B is an arrival whatever its route says (none, one that
    does not fit, or to elsewhere), if it is no higher than a 3° glide
    path plus 2,000 ft (not one passing high over the line) and not
    climbing faster than 250 ft/min. An arrival not
    heard for up to 30 seconds still counts where it was last heard (low
    on a final, positions come seldom); the one followed is let go only
    when it has not been heard for 30 seconds. It follows the arrival as NEAR does;
    with none, one picked as SKY picks.
  - **FIXED** keeps the camera where it is when picked and only turns it,
    to the flights NEAR would pick, with a narrower view for one far off. A
    box shows the camera's latitude, longitude and height above the sea;
    type others and GO to look from there (a hilltop, say; the ground is
    flat, so the hill itself is not drawn). The height goes from the
    airport's elevation up to 15,000 m: lower would be under the ground.
- **AIRPORTS** (off at first; the browser remembers it) draws the other
  airports on the map, to see which are in your receiver's reach: their
  runways as thin lines (a dot for one without runway data) and their
  codes, ICAO or IATA as the ICAO / IATA button says. Military fields too.
  Only for looking: a click does nothing, and toganomon still watches
  your one airport. It shows when the map's `.json` lists them
  (`tools/map_airports.py`, from OurAirports); with that list your own
  airport's runways are drawn as they are (RJFF: 16L/34R and 16R/34L, two
  lines), though it judges a close pair as one (16/34).
- **WIND** (off at first; the browser remembers it like COVERAGE) puts a
  white ring, lying flat, round each aircraft landing or taking off: in
  the air, within 10 NM of the airport, at most 3,000 ft above it and
  flying along a runway within 30°. The ring beats twice ("lub-dub"),
  faster and wider the harder the METAR wind is on that runway, at the
  gust speed when there is one:

  | Level | Crosswind | or tailwind | A beat every |
  |---|---|---|---|
  | 0 | under 10 kt | under 5 kt | no ring |
  | 1 | 10 kt | 5 kt | 2.0 s |
  | 2 | 15 kt | 10 kt | 1.2 s |
  | 3 | 20 kt | | 0.8 s |
  | 4 | 25 kt | | 0.7 s |

  Level 4 is rare on purpose. The ring has no colour of its own (colour is
  the height). With the system's reduce-motion setting the ring stands
  still, thicker by level. A variable wind (VRB) gives no ring. Level
  2 has been seen with a real wind at RJFF (gusts near 20 kt, 2026-12-17)
  and the thresholds were kept; levels 3 and 4 not yet, so they may still
  change.

### The height strip and playback

The strip below is the height over time with the selected altitude
(dotted), the position source and the events; click it or the track to
move the time cursor, **▶** plays it (×1 to ×50). The track is coloured by
phase; MLAT parts are dashed, gaps of over 60 s with no position are a
thin dotted line (NO POS).

### SAVE

**SAVE** downloads the movement as one HTML file (about 1.3 MB) that opens
offline in a browser (on an iPhone or iPad, in an app that shows local
HTML files: the Files app and Safari do not run it). It holds the map, the
ADS-B positions only (MLAT results are the MLAT network's and not yours to
pass on) and, if COVERAGE is on, the coverage: that shows where your
receiver is, so to share a file, save it with COVERAGE off or cut the
coverage to the track with `tools/demo_coverage.py`, as the demo does.

### MLAT

**MLAT** (lit: shown) turned off leaves out what MLAT placed, for a
screenshot to share (MLAT
results are the MLAT network's and not yours to pass on; their counts and
the MLAT labels in the lists are fine): the sky's aircraft whose position
is MLAT's, a track's MLAT parts (the ADS-B parts on either side are joined
by NO POS) and the movements seen only by MLAT. Only the view changes:
toganomon, MOVEMENTS, TRACKED AIRCRAFT and STATS go on as before, and
turned on again it shows them all (the sky's lines start afresh). On by
default; the browser remembers it like COVERAGE.

### When tracks are saved

Movements are saved by `toganomon.py` once readsb's `trace_full` covers
them, a few minutes after the window ends, or 5 minutes after the aircraft
was last received (an arrival on the ground out of sight) (`[tracks]`). A
go-around shows its approach and climb together exactly when toganomon
counted it as one; a missed approach above the gate has no arrival or
departure, so no track.

### COVERAGE

With `[tracks] coverage = true` (off by default), **COVERAGE** draws the
gaps in the saved ADS-B tracks, an estimate of where your receiver lost
aircraft: boxes of 2 km × 2 km × 1000 ft around the
airport where the saved tracks had no ADS-B position for 60 s or more, the
more often the more opaque, below the height you pick in its list (OFF,
≤1,000 FT up to ALL; the browser remembers it).

- Only the saved tracks count: arrivals and departures at this airport,
  15 minutes of each. Overflights and traffic of other airports are not in
  them, so cells away from the airport's routes stay empty or thin; a cell
  is drawn only once 3 or more tracks went through it.
- Only aircraft that send ADS-B count. MLAT positions are not used for it.
- The same, flat, can go on tar1090's map.
- How to turn it on (installed or Docker, tar1090 included):
  [Turning on COVERAGE](INSTALL.md#turning-on-coverage).

**Keep these pictures to yourself:** the pattern of holes shows where the
receiver is (terrain and buildings around it), even though no position is
stored.

### How heavy is the live view?

On an ordinary laptop (Ryzen 7 5700U with its built-in Radeon, 16 GB,
Edge), 500 aircraft with 15 minutes of lines each (450,000 points, a point
a second as the lines were then) kept 60 fps with LABELS on or off, and
turning the view with the mouse stayed smooth. The lines are now thinned
(a point every 15 s when straight and level), so the same points hold far
longer lines. `../console/track3d-bench.html?n=500&labels=1` measures it on
your own computer with made-up aircraft; nothing is fetched or sent.

## pocket (a phone)

`pocket.html` (`http://<host>:8080/pocket.html` with Docker) is the
console for a phone: what a glance needs on one screen, nothing to open or
move. From the top:

- the airport, UTC and the browser's time (one clock when the browser is
  on UTC; `?tz=` as for the console), and **3D**;
- the latest go-around, for 30 minutes after it;
- METAR and TAF decoded as in the header; a tap shows the raw reports;
- RWY/WIND, and beside it LAST 24H (its four tiles) with TRACKED AIRCRAFT
  under it: lowest first, the callsign and route, the altitude and its
  arrow; MLAT in purple, no position dimmed, caught now (CATCH) in pink with
  🕸️, **G/A** in amber until it lands. The rows the card cannot show whole
  are left out;
- the last five movements: time, ARR/DEP/G/A (blue, green, amber), runway,
  callsign, route, type and registration (an MLAT one's callsign in purple;
  without routes, a source column instead of the route); as MOVEMENTS, an
  arrival not decided yet has its ARR blinking and an aircraft that went
  around has its callsign in amber from its G/A row on;
- CATCH: the console's table, the rest of the screen high (it scrolls
  inside); the **×** puts a row away as on the console (the same key in the
  browser), until the aircraft is caught again. One newly caught for a
  reason that chimes (MIL by default) plays CC in Morse;
- at the foot, toganomon-pocket and its version, and the way to the console.

The same files as the console, read every 30 s (the weather every 5
minutes). When they have not changed for over 3 minutes (toganomon or the
web server stopped, or the phone lost the way to it), a red **STALE DATA**
with their age (`4m`) follows the clocks until they move again. TRACKED
reads aircraft.json every 5 s. A new go-around and a runway change chime as on the console (after the first tap,
as browsers require; `?chime=0` turns them off).

**3D** opens `pocket-3d.html`: TRACK 3D alone, its view most of the
screen high, on the live sky; the movement picker, the side panel and the
time strip are below it. A drag inside the view turns it; scroll the page
outside it. **POCKET**, in the same corner as **3D**, goes back.

On an iPhone, Safari's *Add to Home Screen* keeps it one tap away (named
"pocket").

### pocket's cards on a page of your own

`pocket.js` fills the elements of `pocket.html` by id (`pkIcao`, `pkUtc`,
`pkZone`, `pkLocal`, `pkGa`, `pkWx`, `pkMetar`, `pkTaf`, `pkRaw`, `pkWind`,
`pkStats`, `pkMv`, `pkVer`; with tracked.js and catch.js loaded also `pkTk`,
`pkTkN`, `pkCatch`, `pkCatchCap`), so a page of your own can keep them and put
its own cards around them; a page without TRACKED's or CATCH's element
does without that card. `Pocket.start` takes:

```js
Pocket.start({
    timeZone: 'Asia/Tokyo',          // default ?tz= or the browser's
    urls: {                          // default: the files under /toganomon/
        goArounds: 'go-arounds.json', movements: 'movements.json',
        summary: 'summary.json', metar: 'metar.txt', taf: 'taf.txt',
        aircraft: '/tar1090/data/aircraft.json', catch: 'catch.json',
    },
    chime: () => GoAroundView.chime(),   // what a new go-around plays
    chimeRunway: () => GoAroundView.chime(null, 'runway'),   // and a runway change
    chimeCatch: () => GoAroundView.chime(null, 'catch'),     // and CATCH's CC
    catchHideKey: 'toganomon.catch.hidden',  // where the × is kept (the console's)
    name: 'my-pocket', version: '1.0',   // the foot; name: null leaves #pkVer to the page
    rows: 5,                         // MOVEMENTS shown, 1 to 50 (default 5)
    routes: { base: '/routes/' },    // optional, with routes.js loaded: a ROUTE
    icao: 'RJFF',                    //   column (the whole route); default: the
                                     //   airport of go-arounds.json
    onStale: s => {},                // the data's age instead of STALE DATA:
                                     //   { stale, age } after each read and every 10 s
});
```

`Pocket.staleOf(nowSec, fileNow, limitS)` and `Pocket.ageText(s)` judge and
word the age of a file of your own the same way (`limitS` 180 by default).
`Pocket.tkRows(aircraft, { infoOf, isCaught, gaOf })` gives TRACKED's rows
as data (lowest first; name, type, altitude, arrow, caught, G/A) for a
layout of your own.

## The map is tar1090

toganomon only tells it which aircraft, day, time span and zoom to show;
tar1090 draws the rest:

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
