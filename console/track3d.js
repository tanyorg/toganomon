// Track 3D: one movement's track (or a go-around's approach and climb) in a
// rotatable 3D view, with a time strip below and one time cursor shared by
// the view, the strip, the readout and the item list.
//
// Data: the day files of toganomon.py (save_tracks: tracks-YYYY-MM-DD.jsonl, one
// movement per line, runway frame, no latitude/longitude). Every record read
// goes through validateRecord: bad points are dropped, strings capped, sizes
// limited.
//
// SAVE writes the track shown as one HTML file that works offline (file://):
// three.js, this file and track3d.css inline, the records (format
// "toganomon-track", ADS-B positions only: MLAT results are the MLAT
// network's, not to be passed on), the ground map as data: URLs and, when
// COVERAGE is on, the coverage cells. Layers (addLayer) are never saved. The file mounts with
// { offline: data }: no fetch, no day picker, no SAVE.
//
//   const v = Track3D.mount(element, {
//       base: 'tracks/',          // where the day files are
//       timeZone: 'Asia/Tokyo',   // times shown (default UTC)
//       map: 'track3d-map-ZZZZ.json', // ground map layers (tools/make_track3d_map.py), optional
//       airport: { icao, runways },  // go-arounds.json's airport: drawn on the ground (airportLines)
//       coverage: 'tracks/coverage.json', // default base + 'coverage.json'; null: none
//       goArounds: 'go-arounds.json',  // optional: its missed approaches marked in the movement list
//   });
//   v.openMovement({ hex, kind, t })   // load its day, show it (with the
//                                      // other half of a go-around)
//   v.openDay('2026-12-01')            // list a day's movements (a day in timeZone; none: today)
//   v.setMap(url)                      // the ground map, when it is known only later
//   v.setArp([lat, lon])               // the reference point for live, when it is known only later
//                                      // (an openSky that found none opens then, unless something else was opened since)
//   v.setAirport({ icao, runways })    // the airport drawn on the ground, when it is known only later
//   v.mapOnly(on) / v.mapOnly()        // MAP ONLY on or off / is it
//   v.openSky()                        // live, every aircraft and none in front (SKY):
//                                      // the picker's first entry; a click on one shows it live
//   options for live: aircraft: 'data/aircraft.json', traces: 'data/traces/'
//   v.sideTo(element) / v.sideTo(null)  // the side panel (readout, detail,
//                                      // the list) in a window of the page's
//                                      // own (given class t3 t3-sidewin: it then
//                                      // heads with the callsign and route) / back
//   option info(hex)                   // the page's { reg, type, why } of an aircraft
//                                      // (catch.js): the registration and type when the
//                                      // live data has none; why (CATCH's reasons)
//                                      // under them while it is shown live
//   v.compassTo(element) / v.compassTo(null) // the compass in an element of
//                                      // the page's own (the header's compassSlot),
//                                      // sized by it / back to the view's top left
//   option onShow(rec)                 // what is shown changed: its record
//                                      // ({ hex, flight, kind, ... }) or null (SKY, nothing)
//   v.cockpit(true) / v.cockpit(false) // COCKPIT: the eye at the live aircraft, or at
//                                      // the replay of a recorded track shown (a past
//                                      // movement, a go-around, a SAVE file; played at
//                                      // x1, the speed before restored on the way out)
//                                      // (true: in, if one is live or a recorded track
//                                      // is shown); v.cockpit(true, { ride: true }):
//                                      // RIDE, the arrivals and departures in turn
//                                      // (live only); v.inCockpit()
//   option onCockpit(false)            // out of the cockpit by itself (the aircraft
//                                      // lost, Esc, COCKPIT pressed again, another
//                                      // track or view)
//   (readsb's), arp: [lat, lon] (else the map's or coverage's)
//   metar: 'metar.txt' (the airport's latest METAR, raw) for WIND; metarText:
//   a METAR used as it is instead, for tests and benches only (to try the
//   levels): a page never takes it from its URL, where a made-up wind
//   would pass for the real one in a shared link
//   routes: { base: '/routes/', codes: 'icao' } (console/routes.js loaded):
//   the route in the live labels and when pointed at, " ?" when the
//   aircraft is far off it (Routes.check); an ICAO / IATA button
//
// Layers add rows of timed items (shown in the strip, as markers on the
// track and in the list):
//   Track3D.addLayer({ id, rows: [{ key, label, color }],
//       load(ctx) -> Promise<[{ t, dur, row, tag, title, text, action }]> })
//   ctx: { hex, flight, reg, from, to } (unix seconds); action: { label, run(item) }.
// A layer may return items outside [from, to] (e.g. around the movement):
// they are listed (BEFORE / AFTER) but not marked on the strip or the track.
// An item with text gets a COPY button (date, time, title and text).
//
// Live (openLive): one aircraft of readsb's aircraft.json, anywhere, as a
// record of kind "fly" in a north-up frame at the airport's reference point
// (frame { center: ARP, true_track: 0 }; no runway). Its past comes from
// readsb's trace_full / trace_recent (readsb thins those: a point at turns,
// height changes and every so often, not every position heard); then the
// line grows from aircraft.json polled every second, one point for each
// new position (seen_pos), never interpolated. The part from liveFrom is
// drawn in its own colour (LIVE), the past as RECORDED. No new position for
// LIVE_FREEZE_S, or the aircraft gone from aircraft.json, freezes it; so
// does closing the window. SAVE works while live too (what is there so far).
// MLAT in the live part is a lighter purple (MLAT LIVE); layers are read
// again every LAYER_REFRESH_S while live, so new messages show. While live
// the movement picker lists the aircraft with a position instead (liveList).
// The other aircraft: thin lines coloured by height (as tar1090), from
// aircraft.json only (no traces read): the positions heard since the view
// opened, kept while the aircraft is heard (up to OTHERS_KEEP_S; a holding
// stack's every lap), thinned as tar1090 does (a point on a turn, a climb
// or a change of speed, else one each OTHERS_EVERY_S). A new callsign, a
// take-off or OTHERS_GAP_S without a position starts a new line (the
// flight before is not drawn on); that long without one drops it. Its dot
// and label go after LIVE_FREEZE_S without a position. Older than
// OTHERS_FRESH_S a line fades, down to OTHERS_FADE at OTHERS_FADED_S
// (skyUpdate). Pointing at one shows its
// callsign; a click makes it the one shown live. They are never saved.
// SKY: ALL AIRCRAFT in the list (or Esc) lets go of the one shown: every
// aircraft again, the camera (and 3D's and 2D's kept scales) left where it is.
// TOUR (live only; a select: OFF, SKY, the airport's code with a view's
// number, or FIXED) has three modes, each with its own HEIGHT x (TOUR_EXAG
// at first; a change made on one is remembered in the browser; OFF: back to
// the one before the tour).
// SKY follows an aircraft picked at random among those heard
// in the air by ADS-B (not MLAT: its positions jitter), the camera gliding over to it and slowly turning round it
// (3D), another every TOUR_S; one not picked again for the next
// TOUR_RECENT. One with something going on (climbing or descending, low,
// or turning) is TOUR_LIVELY times as likely as one cruising level and
// straight. AIRPORT (shown as the airport's code, ICAO or IATA as the
// routes, with the number of its view; to try them out) waits at the
// airport, turning slowly round the reference point at AIRPORT_VIEW_KM. In
// view 1, when an aircraft lands or takes off (airportWatch: in the air as
// WIND has it, or a take-off roll) the camera glides over to it, the
// nearest first, and goes back to the airport AIRPORT_TOUCH_S after a
// landing touches down or AIRPORT_LINGER_S after it is otherwise done; one
// is not picked again for AIRPORT_AGAIN_S. View 2 goes over to the flights
// of the airport by the routes (tourFlights, flightKind): an arrival within
// AIRPORT_ARR_KM, the nearest first, followed while it is heard (to where
// the receiver last hears it on short final; at most AIRPORT_ARR_S), else a
// departure within AIRPORT_DEP_KM, followed while it stays so (at most
// AIRPORT_FLIGHT_S), each AIRPORT_LINGER_S longer; with neither, one picked
// as SKY picks, for TOUR_S. A route its position contradicts counts as none.
// FIXED keeps the camera where it was when picked (or where its box puts
// it: latitude, longitude and height above the sea) and turns it only, to
// the flights view 2 picks, nearer with a narrower view (fixedFov); with
// none it keeps looking the way it was.
// A drag, a wheel, a click, Esc or any other choice stops any of them.
// LABELS on: each of them, and the one shown, carries its callsign and
// height all the time (off: only when pointed at); remembered in the browser like COVERAGE.
// COVERAGE on or off is remembered in the browser (localStorage).
// WIND (live, with the metar option and the airport): a white ring lying
// flat round each aircraft landing or taking off (in the air, within
// WIND_NM, at most WIND_FT up, along a runway within WIND_TRACK_DEG),
// beating "lub-dub" faster and wider with the level of the METAR wind on
// that runway: windLevel, the same levels as wind_log.py records (gust
// crosswind WIND_XW_KT, tailwind WIND_TW_KT; level 4 rare on purpose).
// No colour: colour is the height. With prefers-reduced-motion the ring
// stands still, thicker by level. Off at first; remembered like COVERAGE.
// MLAT off (for screenshots to share) leaves out what MLAT placed: the
// sky's aircraft whose position is MLAT's, a track's MLAT points and the
// movements seen by MLAT. Only the view: toganomon.py, the lists, the counts
// and the files are as before; remembered in the browser like COVERAGE.
// 2D is a plan view (an orthographic camera: one scale everywhere, an
// aircraft straight above its position whatever its height); there a drag
// moves the map, a right drag (two fingers) turns it, the wheel zooms.
// 3D and 2D each keep their own scale (and turn, and 3D its tilt) while
// the page is open: back in one, it is as you left it, looking at where
// the other looked; its button pressed again starts it afresh. 2D marks
// its middle (what 3D will look at) with a faint cross, unless FOLLOW.
// MAP ONLY (or the m key) gives the whole window to the view: the side
// panel and the time strip are hidden until it is pressed again (or Esc).
//   v.openLive({ hex, flight, reg, type })   needs the options aircraft and traces
//   v.append(points)  // record points [dt, a, c, h, gs, vs, mlat, mcp]
//   v.stopLive()
//   v.liveHex()       // the aircraft shown live (frozen too), or null
//
// Coverage (toganomon.py [tracks] coverage = true writes coverage.json):
// a COVERAGE button in the top row, shown only when the file is there, draws
// the cells where the receiver lost aircraft (no ADS-B position for GAP_S or
// more) as boxes, the more often the more opaque, up to a height.
//
// Needs THREE, THREE.OrbitControls and the fat lines (Line2, LineSegments2,
// LineGeometry, LineSegmentsGeometry, LineMaterial; three.js r147,
// examples/js, in lib/three-0.147.0/) loaded before mount(). Everything but mount() is DOM-free (tests/track3d_test.js).
(function (root) {
    'use strict';

    const VERSION = 1;
    const FORMAT = 'toganomon-track';
    // where this file was loaded from: SAVE fetches three.js and the CSS next to it
    const SELF = typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : '';
    const LIB_DIR = 'lib/three-0.147.0/';
    const LIB_FILES = ['three.min.js', 'OrbitControls.js', 'LineSegmentsGeometry.js', 'LineGeometry.js',
        'LineMaterial.js', 'LineSegments2.js', 'Line2.js'];
    const MAX_POINTS = 5000;          // per record
    const FLY_MAX_POINTS = 20000;     // per live record (one a second: 5.5 hours); the oldest go
    const LIVE_FREEZE_S = 120;        // no new position this long: the live view freezes
    const LIVE_POS_AGE_S = 2;         // aircraft.json seen_pos at most this: a new position
    const FLY_LEG_GAP_S = 1800;       // no position this long in a trace: a new leg (landed and left out of range)
    const RWY_TICKS_KM = 20;          // a movement shown: its runway's centreline and km marks out to this (the live sky draws none)
    const LAYER_REFRESH_S = 30;       // live view: layers (addLayer) read again this often
    const OTHERS_KEEP_S = 6 * 3600;   // live view: the other aircraft's lines, at most this long
    const OTHERS_GAP_S = 600;         // ... no position this long: the line is dropped (a new one if heard again)
    const OTHERS_EVERY_S = 15;        // ... thinned: a point at least this often, and on a change:
    const OTHERS_TURN = 5;            //     the track (deg), the speed (kt) or the height (ft)
    const OTHERS_SPEED = 10;
    const OTHERS_CLIMB = 200;
    const OTHERS_FRESH_S = 900;       // ... drawn full until this old, then fading
    const OTHERS_FADED_S = 3600;      // ... to OTHERS_FADE at this age (and no fainter)
    const OTHERS_FADE = 0.3;
    // The airport on the ground, as on an ATC radar video map: every runway,
    // its extended centreline AIRPORT_EXT_NM out from each end with a tick
    // every nautical mile, and the ICAO code at the reference point; lines
    // of AIRPORT_RWY_PX (runways) and AIRPORT_EXT_PX (the rest) screen pixels.
    const NM_KM = 1.852;
    const AIRPORT_EXT_NM = 10;
    const AIRPORT_TICK_KM = 0.4;      // a tick's length across the centreline
    const AIRPORT_RWY_PX = 5;         // a runway's line this wide on the screen
    const AIRPORT_EXT_PX = 2;         // ... its extended centreline and ticks
    const OWN_RWY_KM = 0.06;          // a movement's own runway drawn this wide where its real ones are known
    const APT_RWY_PX = 2;             // AIRPORTS: another airport's runway this wide on the screen,
    const APT_DOT_PX = 5;             //     one without runways a dot this big,
    const APT_LABEL_PX = 15;          //     its code this high, to the right of it
    const APT_MAX = 500;              //     at most this many airports read from a map
    const AIRPORT_LABEL_PX = 22;      // the code's size (a movement's RWY label: 17)
    const TOUR_S = 40;                // TOUR: this long on each aircraft
    const TOUR_RECENT = 6;            // ... not one of the last this many again
    const TOUR_TURN = 0.6;            // ... the camera round it (OrbitControls autoRotateSpeed: 2 is 30 s a turn)
    const TOUR_LIVELY = 4;            // ... this much likelier: an aircraft with something going on,
    const TOUR_RATE_FPM = 500;        //     climbing or descending at least this fast,
    const TOUR_LOW_FT = 10000;        //     or below this (arriving, departing),
    const TOUR_TURN_DPS = 0.5;        //     or turning at least this fast (track_rate, deg/s)
    // TOUR's AIRPORT mode (airportWatch): round the airport, over to each landing or take-off
    const AIRPORT_VIEW_KM = 50;       // ... the camera this far from the reference point
    const AIRPORT_ROLL_KT = 50;       // ... on the ground: a take-off or landing roll at least this fast,
    const AIRPORT_ROLL_KM = 5;        //     within this of the reference point
    const AIRPORT_LINGER_S = 8;       // ... this long after it (climbed away or lost): back to the airport
    const AIRPORT_TOUCH_S = 3;        // ... this long after a landing touches down: back to the airport
    const AIRPORT_AGAIN_S = 300;      // ... one followed is not picked again for this long
    const AIRPORT_AIR_S = 180;        // ... one on the ground is a take-off only if not in the air this long before
    const AIRPORT_VIEWS = 3;          // ... views at the airport: 1 its landings and take-offs, 2 its flights,
                                      //     3 the arrival to land next
    const AIRPORT_ARR_KM = [5, 60];   // view 2: an arrival this far (km) from the reference point,
    const AIRPORT_DEP_KM = [2, 40];   //     a departure this far,
    const AIRPORT_FLIGHT_S = 180;     //     a departure followed at most this long,
    const AIRPORT_ARR_S = 900;        //     an arrival at most this long: to where it is last heard,
    const AIRPORT_STALE_S = 5;        //     its position older than this: no longer heard,
    const AIRPORT2_TURN = 0.6;        //     the camera turning this fast (autoRotateSpeed; view 3 too)
    // view 3 (nextRank): the arrivals, as view 2's but from the runway on,
    // the one with the least way to go first
    const AIRPORT3_ARR_KM = [0, 60];  // ... this far (km) from the reference point
    const NEXT_FINAL_DEG = 20;        // ... on the final: its track within this of the runway's,
    const NEXT_FINAL_KM = 1.5;        //     this near the extended centreline, short of the far end:
                                      //     its way to go is to the threshold
    const NEXT_ENTRY_NM = 10;         // ... else to the final's entry this far out on the centreline,
                                      //     and this far again
    const NEXT_STALE_S = 30;          // ... one not heard this long still counts, where last heard
                                      //     (low on a final, positions come seldom)
    const NEXT_GP_DEG = 3;            // ... one seen on a final is an arrival whatever its route says,
    const NEXT_GP_MARGIN_FT = 2000;   //     if no higher than this glide path and this much over it
    const NEXT_CLIMB_FPM = 250;       //     (not one passing high over the line) and not climbing
                                      //     faster than this (a go-around, a departure)
    const AIRPORT_FOV = [42, 10];     // FIXED: the view's angle (deg) near and far (fixedFov),
    const AIRPORT_FOV_KM = [10, 40];  //     from and to this far
    const EYE_MAX_KM = 300;           //     its box: a place at most this far from the ground's centre,
    const EYE_MAX_M = 15000;          //     at most this high above the sea, and no lower than the
                                      //     airport (the ground is flat: eyeAltOk)
    const AIRPORT_TURN = 0.25;        // view 1: turning this fast (autoRotateSpeed),
    const AIRPORT_TILT_DEG = 25;      //     looking down this steeply
    // COCKPIT (cockpitAim, cockpitStep): the eye at the live aircraft, facing its track
    const COCKPIT_FOV = 70;           // ... the view's angle (deg)
    const COCKPIT_PITCH_MAX = 60;     // ... looking up and down at most this (deg) from the way it flies
    const COCKPIT_MIN_GS_KT = 50;     // ... slower: its track kept (taxiing, track unsteady)
    const COCKPIT_FPA_MAX = 15;       // ... its flight path angle at most this (deg)
    const COCKPIT_STALE_S = 5;        // ... its position older than this: not heard,
    const COCKPIT_LOST_S = 8;         //     this long: out of the cockpit
    const COCKPIT_DEG_PX = 0.25;      // ... a drag of a pixel turns the head this much (deg)
    const REPLAY_TRK_S = 6;           // ... over a recorded track: faces the way it goes this long each side (s)
    // COCKPIT RIDE (rideKeep, rideStep): over to the next arrival or departure
    // (none: one as SKY picks, for TOUR_S)
    const RIDE_MIN_GS_KT = 50;        // ... an aircraft this fast or more is moving,
    const RIDE_SLOW_S = 10;           //     slower this long: over to the next
    // tar1090's colours by height (its default ColorByAlt hues): [ft, hue]
    const ALT_HUES = [[0, 20], [2000, 32.5], [4000, 43], [6000, 54], [8000, 72], [9000, 85], [11000, 140], [40000, 300]];
    const COV_KEY = 'toganomon.track3d.coverage';            // 'on' / 'off'
    const COV_MAX_KEY = 'toganomon.track3d.coverage.max';    // the height picked (COV_HEIGHTS)
    const LABELS_KEY = 'toganomon.track3d.labels';
    const APT_KEY = 'toganomon.track3d.airports';    // AIRPORTS 'on' / 'off'
    const TOUR_EXAG_KEY = 'toganomon.track3d.tour.height.';  // + the TOUR choice: its HEIGHT x
    const TOUR_EXAG = { sky: 3, airport1: 1, airport2: 1, airport3: 1, fixed: 1 };  // ... at first
    const MLAT_KEY = 'toganomon.track3d.mlat';      // 'hide' while MLAT is off
    const LABEL_PX = 16;              // LABELS, this high on screen
    const FT_PER_HPA = 27.0;          // as toganomon.py qnh_offset_ft
    const STD_HPA = 1013.25;
    const MAX_RECORDS = 3000;         // per file
    const MAX_FILE_BYTES = 20e6;
    const MAX_STR = 40;
    const GAP_S = 60;                 // longer without a point: drawn as a gap (as in goaround.js)
    const GA_PAIR_S = 900;            // arrival -> departure of one go-around, at most
    const GA_LOOP_S = 3600;           // go-around climb -> the next arrival of the loop, at most
    const KM_PER_DEG = 111.2;
    // WIND (windLevel, windRunway, windRings): the levels as wind_log.py's
    const WIND_XW_KT = [10, 15, 20, 25];  // crosswind (at the gust) at or above: level 1-4 (4: rare on purpose)
    const WIND_TW_KT = [5, 10];           // tailwind (at the gust) at or above: level 1-2
    const WIND_NM = 10;                   // ringed: within this of the reference point,
    const WIND_FT = 3000;                 // at most this above the airport,
    const WIND_TRACK_DEG = 30;            // along a runway within this
    const WIND_PERIOD_S = [0, 2.0, 1.2, 0.8, 0.7];   // a beat this often, by level (0: no ring)
    const WIND_RMAX = [0, 1.9, 2.6, 3.4, 4.4];       // a ring at its widest, in marker sizes
    const WIND_DUB_S = 0.22;              // the beat's second ring after the first
    const WIND_KEY = 'toganomon.track3d.wind';       // 'on' / 'off'
    const WIND_METAR_S = 300;             // the METAR read again this often
    const FT_KM = 0.0003048;

    // ---------- validation ----------

    const isNum = v => typeof v === 'number' && Number.isFinite(v);
    const COV_MAX_CELLS = 50000;
    const COV_MIN_BAD = 0.15;         // share of lost time from which a cell is drawn
    const COV_LEVELS = [0.15, 0.3, 0.5, 0.75];
    const COV_HEIGHTS = [1000, 2000, 3000, 5000, 10000, 20000, 45000];
    const numOrNull = v => (isNum(v) ? v : null);
    function str(v, re) {
        if (typeof v !== 'string') return null;
        const s = v.trim().slice(0, MAX_STR);
        return s && (!re || re.test(s)) ? s : null;
    }

    function validFrame(f) {
        return !!f && typeof f === 'object' && Array.isArray(f.center) && isNum(f.center[0]) && isNum(f.center[1])
            && Math.abs(f.center[0]) <= 90 && Math.abs(f.center[1]) <= 180 && isNum(f.true_track);
    }

    // A record as written by toganomon.py (save_tracks), or a live one (kind
    // "fly", openLive; no runway, one point is enough), checked field by field;
    // null when it cannot be drawn.
    function validateRecord(r) {
        if (!r || typeof r !== 'object' || r.v !== VERSION) return null;
        const fly = r.kind === 'fly';
        if (!isNum(r.t) || !isNum(r.t0) || (r.kind !== 'arr' && r.kind !== 'dep' && !fly)) return null;
        const hex = str(r.hex, /^~?[0-9a-fA-F]{6}$/);
        const rwy = str(r.rwy, /^[0-9]{2}[LCR]?$/);
        const f = r.frame;
        if (!hex || (!rwy && !fly) || !validFrame(f)) return null;
        if (!Array.isArray(r.p)) return null;
        const p = [];
        for (const q of r.p.slice(-(fly ? FLY_MAX_POINTS : MAX_POINTS))) {
            if (!Array.isArray(q) || q.length < 4 || !isNum(q[0]) || !isNum(q[1]) || !isNum(q[2]) || !isNum(q[3])) continue;
            if (Math.abs(q[1]) > 500 || Math.abs(q[2]) > 500 || q[3] < -2000 || q[3] > 60000) continue;
            p.push([q[0], q[1], q[2], q[3], numOrNull(q[4]), numOrNull(q[5]), q[6] === 1 ? 1 : 0, numOrNull(q[7])]);
        }
        p.sort((a, b) => a[0] - b[0]);
        if (p.length < (fly ? 1 : 2)) return null;
        const len = numOrNull(f.length_m);
        return {
            key: `${hex.toLowerCase()}|${r.kind}|${Math.floor(r.t)}`,
            t: r.t, kind: r.kind, rwy, hex: hex.toLowerCase(),
            flight: str(r.flight), reg: str(r.reg), type: str(r.type), cat: str(r.cat),
            src: r.src === 'mlat' ? 'mlat' : 'adsb', landed: r.landed === true, liveFrom: fly ? numOrNull(r.live_from) : null,
            elev: isNum(r.elev_ft) ? r.elev_ft : 0, qnh: numOrNull(r.qnh),
            frame: { rwy: str(f.rwy, /^[0-9]{2}[LCR]?$/) || rwy, center: [f.center[0], f.center[1]], true_track: f.true_track,
                     length_m: len && len > 0 && len < 6000 ? len : null },
            t0: r.t0, p,
            gaArr: r.kind === 'dep' && r.ga && typeof r.ga === 'object' && isNum(r.ga.arr_t) ? r.ga.arr_t : null,
        };
    }

    // JSON Lines text -> { records (newest last, one per movement: a line
    // written twice keeps the later), bad (lines dropped) }.
    function parseLines(text) {
        const byKey = new Map();
        let bad = 0;
        for (const line of String(text).split('\n')) {
            if (!line.trim()) continue;
            let r = null;
            try { r = validateRecord(JSON.parse(line)); } catch (e) { r = null; }
            if (!r) { bad++; continue; }
            byKey.delete(r.key);
            byKey.set(r.key, r);
            if (byKey.size > MAX_RECORDS) break;
        }
        const records = [...byKey.values()].sort((a, b) => a.t - b.t);
        return { records, bad };
    }

    // A file saved with SAVE (or a day file) -> { records, bad }.
    function parseFile(text) {
        if (typeof text !== 'string' || text.length > MAX_FILE_BYTES) return { records: [], bad: 1 };
        const s = text.trimStart();
        if (s.startsWith('{"format"') || (s.startsWith('{') && s.indexOf('\n') < 0)) {
            let doc = null;
            try { doc = JSON.parse(s); } catch (e) { doc = null; }
            if (doc && doc.format === FORMAT && doc.version === VERSION && Array.isArray(doc.records)) {
                const lines = doc.records.slice(0, MAX_RECORDS).map(r => JSON.stringify(r)).join('\n');
                return parseLines(lines);
            }
        }
        return parseLines(text);
    }

    // The records SAVE writes (lines of version 1): ADS-B positions only; a
    // record left with fewer than 2 is dropped.
    function saveDoc(records) {
        return {
            format: FORMAT, version: VERSION,
            records: records.map(r => ({
                v: VERSION, t: r.t, kind: r.kind, rwy: r.rwy, hex: r.hex, flight: r.flight, reg: r.reg,
                type: r.type, cat: r.cat, src: r.src, landed: r.landed, elev_ft: r.elev, qnh: r.qnh,
                frame: r.frame, t0: r.t0, p: r.p.filter(q => q[6] !== 1), ga: r.gaArr === null ? null : { arr_t: r.gaArr },
                live_from: r.liveFrom === null || r.liveFrom === undefined ? null : r.liveFrom,
            })).filter(r => r.p.length >= 2),
        };
    }

    // MLAT off (screenshots to share): an aircraft.json aircraft whose
    // position is MLAT's (readsb mlat ["lat", ...] or type "mlat").
    function mlatPos(ac) {
        return !!ac && ((Array.isArray(ac.mlat) && ac.mlat.includes('lat')) || ac.type === 'mlat');
    }
    // aircraft.json without the aircraft placed by MLAT (the same doc when none)
    function noMlatDoc(doc) {
        if (!doc || !Array.isArray(doc.aircraft) || !doc.aircraft.some(mlatPos)) return doc;
        return Object.assign({}, doc, { aircraft: doc.aircraft.filter(a => !mlatPos(a)) });
    }
    // A validated record without its MLAT points: null for a movement seen
    // by MLAT (src "mlat") or one left with too few points (as saveDoc).
    function noMlatRecord(r) {
        if (!r) return null;
        const fly = r.kind === 'fly';
        if (!fly && r.src === 'mlat') return null;
        if (!r.p.some(q => q[6] === 1)) return r;
        const p = r.p.filter(q => q[6] !== 1);
        return p.length < (fly ? 1 : 2) ? null : Object.assign({}, r, { p });
    }

    // The offline page: { title, css, scripts: [text], license, data } -> HTML.
    // Nothing in it may close its <script> or <style> early (in the scripts,
    // "</script" and "<!--" occur in strings only, where "<\/" and "<\!" are
    // the same).
    function offlineHtml(page) {
        const js = t => String(t).replace(/<(\/script|!--)/gi, '<\\$1');
        const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
        const data = JSON.stringify(page.data).replace(/</g, '\\u003c');
        return '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            + '<meta name="viewport" content="width=device-width, initial-scale=1">'
            + `<title>${esc(page.title)}</title>\n`
            + `<!-- Saved from toganomon's Track 3D. Includes three.js r147:\n${String(page.license || '').replace(/--/g, '- -')}\n-->\n`
            + `<style>${String(page.css).replace(/<\/(style)/gi, '<\\/$1')}\n`
            + 'html, body { margin: 0; height: 100%; background: #0a0e13; }\n'
            + 'body { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }\n'
            + '#t3 { height: 100%; box-sizing: border-box; padding: 6px 8px; }</style>\n'
            + '</head><body><div id="t3"></div>\n'
            + page.scripts.map(t => `<script>${js(t)}\n</script>\n`).join('')
            + `<script type="application/json" id="t3-data">${data}</script>\n`
            + '<script>Track3D.mount(document.getElementById(\'t3\'), '
            + '{ offline: JSON.parse(document.getElementById(\'t3-data\').textContent) });</script>\n'
            + '</body></html>\n';
    }

    function saveName(records) {
        const r = records[0];
        const d = new Date(r.t * 1000).toISOString().replace(/[-:]/g, '').slice(0, 13);
        const kind = records.length > 1 ? 'ga' : r.kind === 'fly' ? 'live' : r.kind;
        const who = (r.flight || r.hex).replace(/[^0-9A-Za-z]/g, '');
        return `track-${d}Z-${who}-${kind}.html`;
    }

    // ---------- live (readsb's trace and aircraft.json) ----------

    // (north, east) km of a position from the reference point arp: the
    // record point's (a, c) in the frame { center: arp, true_track: 0 }
    // (flat earth, as reframe).
    function enOf(lat, lon, arp) {
        const mid = (lat + arp[0]) / 2 * Math.PI / 180;
        return [(lat - arp[0]) * KM_PER_DEG, (lon - arp[1]) * KM_PER_DEG * Math.cos(mid)];
    }

    // A record point's height: feet above the airport, on QNH (as
    // toganomon.py save_tracks); "ground" is 0; null when unknown.
    function heightOf(alt, ctx) {
        if (alt === 'ground') return 0;
        if (!isNum(alt)) return null;
        const qnh = isNum(ctx.qnh) ? (ctx.qnh - STD_HPA) * FT_PER_HPA : 0;
        return alt + qnh - (isNum(ctx.elev) ? ctx.elev : 0);
    }

    // The live record of one aircraft from readsb's trace files (trace_full,
    // trace_recent: { icao, timestamp, trace: [[dt, lat, lon, alt, gs, track,
    // flags, vrate, details, type, ...]] }): its last leg (flags & 2 starts
    // one, and so does a position after none for FLY_LEG_GAP_S: readsb
    // marks a leg when it sees the aircraft on the ground, not when it
    // landed and took off again out of range), stale points (flags & 1) and points without a position or a
    // height left out, MLAT (type "mlat") marked. ctx: { arp, elev, qnh,
    // hex, flight, reg, type }. Kind "fly", no points when the traces have
    // none (validateRecord wants one).
    function fromTrace(docs, ctx) {
        const raw = [];
        for (const d of docs || []) {
            if (!d || !isNum(d.timestamp) || !Array.isArray(d.trace)) continue;
            for (const q of d.trace) {
                if (!Array.isArray(q) || q.length < 8 || !isNum(q[0])) continue;
                raw.push({ t: Math.round((d.timestamp + q[0]) * 10) / 10, q });
            }
        }
        raw.sort((x, y) => x.t - y.t);
        const pts = [];
        for (const { t, q } of raw) {
            if (pts.length && t - pts[pts.length - 1].t < 0.05) continue;      // in both files
            pts.push({ t, q });
        }
        let start = 0, lastPos = null;
        pts.forEach((x, i) => {
            if (isNum(x.q[6]) && (x.q[6] & 2)) start = i;
            if (!isNum(x.q[1]) || !isNum(x.q[2])) return;
            if (lastPos !== null && x.t - lastPos >= FLY_LEG_GAP_S) start = i;
            lastPos = x.t;
        });
        const t0 = pts.length ? pts[start].t : null;
        const p = [];
        for (const { t, q } of pts.slice(start)) {
            const flags = isNum(q[6]) ? q[6] : 0;
            const h = heightOf(q[3], ctx);
            if ((flags & 1) || !isNum(q[1]) || !isNum(q[2]) || h === null) continue;
            const [a, c] = enOf(q[1], q[2], ctx.arp);
            const det = q[8] && typeof q[8] === 'object' ? q[8] : null;
            p.push([Math.round((t - t0) * 10) / 10, a, c, h, numOrNull(q[4]), numOrNull(q[7]), q[9] === 'mlat' ? 1 : 0,
                det && isNum(det.nav_altitude_mcp) ? det.nav_altitude_mcp : null]);
        }
        return flyRecord(ctx, t0, p);
    }

    function flyRecord(ctx, t0, p) {
        return {
            v: VERSION, kind: 'fly', t: t0, t0, hex: ctx.hex, flight: ctx.flight || null, reg: ctx.reg || null,
            type: ctx.type || null, src: 'adsb', landed: false, elev_ft: isNum(ctx.elev) ? ctx.elev : 0,
            qnh: isNum(ctx.qnh) ? ctx.qnh : null, frame: { rwy: null, center: [ctx.arp[0], ctx.arp[1]], true_track: 0 },
            p, live_from: null,
        };
    }

    // The point to add from one aircraft of aircraft.json (now: its "now"),
    // or null: only a position heard in the last LIVE_POS_AGE_S that is
    // newer than lastT (the last point's time, unix s). Its time is when it
    // was heard (now - seen_pos), relative to t0. Never made up in between.
    function livePoint(ac, lastT, t0, ctx, now) {
        if (!ac || !isNum(ac.lat) || !isNum(ac.lon) || !isNum(ac.seen_pos) || !isNum(now) || !isNum(t0)) return null;
        if (ac.seen_pos > LIVE_POS_AGE_S) return null;
        const t = Math.round((now - ac.seen_pos) * 10) / 10;
        if (isNum(lastT) && t <= lastT + 0.4) return null;
        const h = heightOf(ac.alt_baro, ctx);
        if (h === null) return null;
        const [a, c] = enOf(ac.lat, ac.lon, ctx.arp);
        const vs = isNum(ac.baro_rate) ? ac.baro_rate : numOrNull(ac.geom_rate);
        const mlat = Array.isArray(ac.mlat) && ac.mlat.includes('lat') ? 1 : 0;
        return [Math.round((t - t0) * 10) / 10, a, c, h, numOrNull(ac.gs), vs, mlat, numOrNull(ac.nav_altitude_mcp)];
    }

    // The aircraft of aircraft.json that can be shown live (those with a
    // position), by callsign (hex without one): [{ hex, flight, label }].
    function liveList(doc) {
        const out = [];
        for (const ac of doc && Array.isArray(doc.aircraft) ? doc.aircraft : []) {
            if (!ac || typeof ac.hex !== 'string' || !/^~?[0-9a-f]{6}$/i.test(ac.hex) || !isNum(ac.lat) || !isNum(ac.lon)) continue;
            const flight = str(ac.flight);
            const alt = ac.alt_baro === 'ground' ? 'GND' : isNum(ac.alt_baro) ? `${Math.round(ac.alt_baro).toLocaleString('en-US')} ft` : '—';
            const mlat = Array.isArray(ac.mlat) && ac.mlat.includes('lat');
            out.push({ hex: ac.hex.toLowerCase(), flight, label: `${flight || ac.hex.toUpperCase()} · ${alt}${mlat ? ' (MLAT)' : ''}` });
        }
        return out.sort((a, b) => (a.flight === null) - (b.flight === null)
            || (a.flight || a.hex).localeCompare(b.flight || b.hex));
    }

    // 'live' or 'frozen': frozen when the aircraft is gone from
    // aircraft.json or has had no new position for LIVE_FREEZE_S.
    function liveState(lastPosT, present, now) {
        if (!present || !isNum(lastPosT) || !isNum(now)) return 'frozen';
        return now - lastPosT >= LIVE_FREEZE_S ? 'frozen' : 'live';
    }

    // A colour for a height (feet), as tar1090 draws aircraft: the hue
    // from ALT_HUES, grey on the ground. -> [h (deg), s %, l %]
    function altHsl(ft) {
        if (!isNum(ft)) return [0, 0, 40];
        if (ft <= 0) return [0, 0, 45];
        let hue = ALT_HUES[ALT_HUES.length - 1][1];
        for (let i = 0; i < ALT_HUES.length - 1; i++) {
            const [a0, h0] = ALT_HUES[i], [a1, h1] = ALT_HUES[i + 1];
            if (ft <= a1) { hue = h0 + (h1 - h0) * (Math.max(ft, a0) - a0) / (a1 - a0); break; }
        }
        return [Math.round(hue * 10) / 10, 88, 55];
    }

    // ---------- WIND: a beating ring round each aircraft landing or taking off ----------
    // (windRunway also picks what TOUR's AIRPORT mode goes over to: airportWatch)

    // The wind of a METAR (its first wind group, before RMK or a trend) in
    // knots: { dir (true; null for VRB), spd, gust (null without) }, or null.
    function metarWind(metar) {
        if (typeof metar !== 'string') return null;
        for (const t of metar.trim().split(/\s+/)) {
            if (t === 'RMK' || t === 'NOSIG' || t === 'BECMG' || t === 'TEMPO') break;
            const m = t.match(/^(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?(KT|MPS)$/);
            if (!m) continue;
            const k = m[4] === 'MPS' ? 1.944 : 1;
            return { dir: m[1] === 'VRB' ? null : +m[1] % 360, spd: Math.round(+m[2] * k),
                gust: m[3] ? Math.round(+m[3] * k) : null };
        }
        return null;
    }

    // The level (0-4) of a wind on a runway flown at true track: from the
    // crosswind and tailwind at the gust speed (the steady speed without a
    // gust), as wind_log.py records it for every movement. null: no level
    // (no wind, or a variable one: VRB).
    function windLevel(wind, track) {
        if (!wind || wind.dir === null || !isNum(track)) return null;
        const v = isNum(wind.gust) ? wind.gust : wind.spd;
        const a = (wind.dir - track) * Math.PI / 180;
        const xw = Math.abs(Math.round(v * Math.sin(a))), tw = Math.max(0, -Math.round(v * Math.cos(a)));
        const n = (ks, x) => ks.filter(k => x >= k).length;
        return Math.max(n(WIND_XW_KT, xw), n(WIND_TW_KT, tw));
    }

    // The true track of the runway an aircraft of aircraft.json is landing
    // on or taking off from, or null: in the air within WIND_NM of the
    // reference point, at most WIND_FT above the airport, its track within
    // WIND_TRACK_DEG of a runway end's (runways: go-arounds.json's airport).
    function windRunway(ac, ctx, runways) {
        if (!ac || !isNum(ac.lat) || !isNum(ac.lon) || !isNum(ac.track) || !ctx || !Array.isArray(ctx.arp)) return null;
        const h = heightOf(ac.alt_baro, ctx);
        if (h === null || ac.alt_baro === 'ground' || h > WIND_FT) return null;
        const [n, e] = enOf(ac.lat, ac.lon, ctx.arp);
        if (Math.hypot(n, e) > WIND_NM * NM_KM) return null;
        let best = null, off = WIND_TRACK_DEG;
        for (const r of Array.isArray(runways) ? runways : []) {
            if (!r || !isNum(r.true_track)) continue;
            for (const t of [r.true_track % 360, (r.true_track + 180) % 360]) {
                const d = Math.abs(((ac.track - t) % 360 + 540) % 360 - 180);
                if (d <= off) { off = d; best = t; }
            }
        }
        return best;
    }

    // The rings alive at time t (s) for a level: [{ age 0..1, second }].
    // Two to a beat ("lub-dub", the second WIND_DUB_S after the first),
    // a beat every WIND_PERIOD_S[level]; phase keeps aircraft out of step.
    function windRings(t, level, phase) {
        const p = WIND_PERIOD_S[level];
        if (!p || !isNum(t)) return [];
        const life = Math.min(0.9, p * 0.75), out = [], ph = isNum(phase) ? phase : 0;
        for (let k = -2; k <= 0; k++) {
            const base = (Math.floor((t + ph) / p) + k) * p - ph;
            for (const s of [0, WIND_DUB_S]) {
                const age = (t - base - s) / life;
                if (age >= 0 && age < 1) out.push({ age, second: s > 0 });
            }
        }
        return out;
    }

    // TOUR's AIRPORT mode: is this aircraft of aircraft.json landing or
    // taking off? In the air as windRunway has it, or on the ground rolling
    // at AIRPORT_ROLL_KT or more along a runway within AIRPORT_ROLL_KM of the
    // reference point (a take-off roll, a landing before it slows).
    function airportWatch(ac, ctx, runways) {
        if (windRunway(ac, ctx, runways) !== null) return true;
        if (!ac || ac.alt_baro !== 'ground' || !isNum(ac.gs) || ac.gs < AIRPORT_ROLL_KT) return false;
        if (!isNum(ac.lat) || !isNum(ac.lon) || !isNum(ac.track) || !ctx || !Array.isArray(ctx.arp)) return false;
        const [n, e] = enOf(ac.lat, ac.lon, ctx.arp);
        if (Math.hypot(n, e) > AIRPORT_ROLL_KM) return false;
        return windRunway(Object.assign({}, ac, { alt_baro: 0 }), Object.assign({}, ctx, { elev: 0, qnh: null }), runways) !== null;
    }

    // What TOUR's AIRPORT mode can go over to in a live aircraft.json: the
    // aircraft airportWatch takes, ADS-B only (tourCandidates' test, the
    // ground allowed), the nearest the reference point first.
    function airportCandidates(doc, ctx, runways) {
        if (!ctx || !Array.isArray(ctx.arp)) return [];
        return (doc && Array.isArray(doc.aircraft) ? doc.aircraft : []).filter(a => a && typeof a.hex === 'string'
            && /^[0-9a-f]{6}$/i.test(a.hex) && isNum(a.seen_pos) && a.seen_pos <= 5
            && !(Array.isArray(a.mlat) && a.mlat.includes('lat')) && a.type !== 'mlat'
            && airportWatch(a, ctx, runways))
            .map(a => ({ a, d: Math.hypot(...enOf(a.lat, a.lon, ctx.arp)) }))
            .sort((x, y) => x.d - y.d).map(x => x.a);
    }

    // The other aircraft's lines, from one aircraft.json: trails (Map hex ->
    // { hex, flight, p: [[t (unix s), a, c, h, gs, vs, mlat, mcp]], tip,
    // lastPosT, ground, kept: { track } }). Each new position (livePoint)
    // becomes the tip (where the aircraft is); it is kept in p only when it
    // differs from the last kept one (OTHERS_TURN, _SPEED, _CLIMB) or
    // OTHERS_EVERY_S went by. A new callsign, a take-off (from "ground") or
    // gapS without a position starts the trail anew (a new object); points
    // older than keepS go; gapS without a position drops it.
    // skip: an aircraft left out (none: the one shown live is kept too).
    function skyUpdate(trails, doc, ctx, skip, keepS, gapS) {
        if (!doc || !Array.isArray(doc.aircraft) || !isNum(doc.now)) return trails;
        const now = doc.now, gap = isNum(gapS) ? gapS : OTHERS_GAP_S;
        const fresh = (hex, flight) => ({ hex, flight, p: [], tip: null, lastPosT: null, ground: false, kept: null });
        for (const ac of doc.aircraft) {
            if (!ac || typeof ac.hex !== 'string' || !/^~?[0-9a-f]{6}$/i.test(ac.hex)) continue;
            const hex = ac.hex.toLowerCase();
            if (hex === skip) continue;
            let tr = trails.get(hex) || fresh(hex, null);
            const flight = str(ac.flight), ground = ac.alt_baro === 'ground';
            const q = livePoint(ac, tr.tip ? tr.tip[0] : null, 0, ctx, now);
            // another flight: a new callsign, a take-off, or back after a gap
            if (tr.p.length && ((flight && tr.flight && flight !== tr.flight)
                || (q && tr.ground && !ground) || (q && q[0] - tr.lastPosT >= gap))) { trails.delete(hex); tr = fresh(hex, null); }
            tr.flight = flight || tr.flight;
            if (q) {
                const k = tr.p.length ? tr.p[tr.p.length - 1] : null, track = isNum(ac.track) ? ac.track : null;
                const turned = track !== null && tr.kept && tr.kept.track !== null
                    && Math.abs(((track - tr.kept.track) % 360 + 540) % 360 - 180) > OTHERS_TURN;
                if (!k || q[0] - k[0] >= OTHERS_EVERY_S || turned || Math.abs(q[3] - k[3]) >= OTHERS_CLIMB
                    || (isNum(q[4]) && isNum(k[4]) && Math.abs(q[4] - k[4]) >= OTHERS_SPEED)) {
                    tr.p.push(q);
                    tr.kept = { track };
                }
                tr.tip = q;
                tr.lastPosT = q[0];
                tr.pos = { lat: ac.lat, lon: ac.lon, track };    // for Routes.check
            }
            if (q || isNum(ac.alt_baro) || ground) tr.ground = ground;
            if (tr.p.length) trails.set(hex, tr);
        }
        for (const [hex, tr] of trails) {
            let i = 0;
            while (i < tr.p.length - 1 && tr.p[i][0] < now - keepS) i++;
            if (i) tr.p.splice(0, i);
            if (!tr.p.length || now - tr.lastPosT >= gap) trails.delete(hex);
        }
        return trails;
    }

    // One other aircraft's line in the live view, kept between seconds:
    // points [start, start + n) of pos / col (xyz and rgb, 3 floats each),
    // age (the time for fading: conv's 7th value, 1 float) and ts (their
    // times). trailSync brings it in step with the trail's
    // points p (skyUpdate: new ones at the end, old ones gone from the
    // front) converting only the new points (conv(q) -> [x, y, z, r, g, b, t]):
    // the work of a second is the aircraft's new point, not its 900.
    // Returns what changed in the arrays: { full: true } (grown, moved or
    // all new) or { from, count } (floats), or null for nothing.
    function trailBuf(cap) {
        cap = Math.max(16, cap | 0);
        return { cap, start: 0, n: 0, pos: new Float32Array(cap * 3), col: new Float32Array(cap * 3),
            age: new Float32Array(cap), ts: new Float64Array(cap) };
    }
    function trailSync(b, p, conv) {
        let full = false;
        // gone from the front (or, if the trail is not a continuation, all of it)
        const first = p.length ? p[0][0] : Infinity;
        while (b.n && b.ts[b.start] < first) { b.start++; b.n--; }
        if (!b.n) b.start = 0;
        const lastT = b.n ? b.ts[b.start + b.n - 1] : -Infinity;
        let i = p.length;
        while (i > 0 && p[i - 1][0] > lastT) i--;
        if (b.n && (i === 0 || p[i - 1][0] !== lastT)) { b.start = 0; b.n = 0; i = 0; full = true; }    // not ours: anew
        const add = p.length - i;
        if (!add) return full ? { full } : null;
        if (b.start + b.n + add > b.cap) {
            // to the front, and twice as big if it does not fit
            if (b.n + add > b.cap) {
                let cap = b.cap;
                while (cap < (b.n + add) * 1.25) cap *= 2;
                const nb = trailBuf(cap);
                nb.pos.set(b.pos.subarray(b.start * 3, (b.start + b.n) * 3));
                nb.col.set(b.col.subarray(b.start * 3, (b.start + b.n) * 3));
                nb.age.set(b.age.subarray(b.start, b.start + b.n));
                nb.ts.set(b.ts.subarray(b.start, b.start + b.n));
                Object.assign(b, nb, { n: b.n });
            } else {
                b.pos.copyWithin(0, b.start * 3, (b.start + b.n) * 3);
                b.col.copyWithin(0, b.start * 3, (b.start + b.n) * 3);
                b.age.copyWithin(0, b.start, b.start + b.n);
                b.ts.copyWithin(0, b.start, b.start + b.n);
            }
            b.start = 0;
            full = true;
        }
        const at = b.start + b.n;
        for (let k = 0; k < add; k++) {
            const q = p[i + k], v = conv(q), j = (at + k) * 3;
            b.pos[j] = v[0]; b.pos[j + 1] = v[1]; b.pos[j + 2] = v[2];
            b.col[j] = v[3]; b.col[j + 1] = v[4]; b.col[j + 2] = v[5];
            b.age[at + k] = isNum(v[6]) ? v[6] : 0;
            b.ts[at + k] = q[0];
        }
        b.n += add;
        return full ? { full } : { from: at * 3, count: add * 3 };
    }
    // What is still to be sent to the GPU after trailSync's change ch, when
    // pend was not sent yet: null (nothing), 'full', or { from, count }
    // spanning both. A view not drawn (a tab in the background, the window
    // hidden) uploads nothing for many seconds, while a range given to
    // three.js is replaced, not added to: the points between were never
    // sent and stayed 0, lines to the frame's centre.
    function pendRange(pend, ch) {
        if (!ch) return pend;
        if (ch.full || pend === 'full') return 'full';
        if (!pend) return { from: ch.from, count: ch.count };
        const from = Math.min(pend.from, ch.from);
        return { from, count: Math.max(pend.from + pend.count, ch.from + ch.count) - from };
    }

    // ---------- geometry and time line ----------

    // UTC day file of a time (unix seconds).
    function dayName(t) {
        return `tracks-${new Date(t * 1000).toISOString().slice(0, 10)}.jsonl`;
    }

    // Seconds east of UTC in a time zone at t (0 for an unknown zone).
    function zoneOffset(t, timeZone) {
        try {
            const f = new Intl.DateTimeFormat('en-GB', { timeZone: timeZone || 'UTC', hourCycle: 'h23',
                year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
            const p = {};
            for (const x of f.formatToParts(new Date(t * 1000))) p[x.type] = x.value;
            return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) / 1000 - t;
        } catch (e) {
            return 0;
        }
    }

    // A day (YYYY-MM-DD) in a time zone: { start, end } (unix seconds, end
    // excluded) and the UTC day files that hold its movements (one or two).
    function localDay(date, timeZone) {
        const [y, m, d] = date.split('-').map(Number);
        const startOf = (yy, mm, dd) => {
            const guess = Date.UTC(yy, mm - 1, dd) / 1000;
            let t = guess - zoneOffset(guess, timeZone);
            t = guess - zoneOffset(t, timeZone);           // the offset at the start itself (summer time)
            return t;
        };
        const start = startOf(y, m, d), end = startOf(y, m, d + 1);
        return { start, end, files: [...new Set([dayName(start), dayName(end - 1)])] };
    }

    // The day picker from tracks/days.json ({keep_days, days}: UTC days,
    // toganomon.py), in the days of a time zone: { now, label, options:
    // [{ value, text }] } newest first. A UTC day file gives the one or two
    // days it touches there; today is always on top (its tracks are still to
    // come), and so is, when given, a day shown that the file does not list
    // yet. now (live there is): { value: 'now', text: 'NOW' } for live, above
    // the days. null for a file that is not one.
    const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
    function dayOptions(doc, today, also, timeZone, now) {
        if (!doc || typeof doc !== 'object' || !Array.isArray(doc.days)) return null;
        const set = new Set();
        for (const u of doc.days) {
            if (typeof u !== 'string' || !DAY_RE.test(u)) continue;
            const t = Date.parse(u + 'T00:00:00Z') / 1000;
            if (!Number.isFinite(t)) continue;
            set.add(day(t, timeZone));
            set.add(day(t + 86399, timeZone));
        }
        for (const d of [today, also]) if (typeof d === 'string' && DAY_RE.test(d)) set.add(d);
        const days = [...set].sort().reverse();
        const keep = Number.isInteger(doc.keep_days) && doc.keep_days > 0 ? doc.keep_days : null;
        return {
            now: now ? { value: 'now', text: 'NOW' } : null,
            label: keep ? `TRACKS KEPT ${keep} DAY${keep === 1 ? '' : 'S'}` : 'TRACKS',
            options: days.map(d => ({ value: d, text: d === today ? `${d} today` : d })),
        };
    }

    // The other half of a go-around, as toganomon judged it: the climb's
    // record carries ga.arr_t, the time of its arrival (gaArr). Records
    // without it (older files) are never paired.
    function partnerOf(rec, records) {
        for (const r of records) {
            if (r.hex !== rec.hex || r.kind === rec.kind) continue;
            const [arr, dep] = rec.kind === 'arr' ? [rec, r] : [r, rec];
            if (dep.gaArr !== null && Math.abs(dep.gaArr - arr.t) < 1) return r;
        }
        return null;
    }

    // The keys of the records that are half of a go-around (the approach
    // and its climb), for a mark in the movement list. A missed approach
    // has no record (it passed no gate).
    function gaKeys(records) {
        const keys = new Set();
        for (const r of records) {
            if (r.kind !== 'dep' || r.gaArr === null || r.gaArr === undefined) continue;
            const a = partnerOf(r, records);
            keys.add(r.key);
            if (a) keys.add(a.key);
        }
        return keys;
    }

    // The arrival of a missed approach m ({ hex, t }): the first one of the
    // aircraft whose track holds m.t (saved from before it: toganomon.py
    // TRK_MISSED_*), else null
    function missedArrival(records, m) {
        const hex = String(m.hex).toLowerCase();
        let best = null;
        for (const r of records) {
            if (r.kind !== 'arr' || r.hex !== hex || !isNum(r.t0) || !Array.isArray(r.p) || !r.p.length) continue;
            if (r.t0 + r.p[0][0] <= m.t && m.t <= r.t && (!best || r.t < best.t)) best = r;
        }
        return best;
    }

    // The arrivals whose track holds a missed approach of go-arounds.json
    // (same aircraft, the missed approach between the track's first point
    // and the arrival; the first such arrival): Map key -> [its times].
    function missedMarks(records, goArounds) {
        const out = new Map();
        if (!Array.isArray(goArounds)) return out;
        for (const g of goArounds) {
            if (!g || !g.missed || !isNum(g.t) || typeof g.hex !== 'string') continue;
            const hex = g.hex.toLowerCase();
            let best = null;
            for (const r of records) {
                if (r.kind !== 'arr' || r.hex !== hex || !isNum(r.t0) || !Array.isArray(r.p) || !r.p.length) continue;
                if (r.t0 + r.p[0][0] <= g.t && g.t <= r.t && (!best || r.t < best.t)) best = r;
            }
            if (best) out.set(best.key, (out.get(best.key) || []).concat(g.t).sort((a, b) => a - b));
        }
        return out;
    }

    // MAP ONLY around a saved movement: st { max (MAP ONLY now), auto (the
    // panels were opened for a saved movement), keep (MAP ONLY chosen while
    // one was shown) } and an event: 'record' (a saved movement shown),
    // 'live' (SKY or an aircraft live), 'user' (MAP ONLY pressed; on: its new
    // state, a record: one is shown). -> { st, max: the MAP ONLY to set, or
    // null to leave it }. A saved movement needs the time strip: MAP ONLY is
    // left for it and taken again back live, unless chosen meanwhile.
    function panelsStep(st, ev, on, record) {
        st = Object.assign({ max: false, auto: false, keep: false }, st);
        if (ev === 'record') {
            if (st.max && !st.keep) return { st: Object.assign(st, { max: false, auto: true }), max: false };
            return { st, max: null };
        }
        if (ev === 'live') {
            const back = st.auto && !st.max;
            return { st: Object.assign(st, { max: back ? true : st.max, auto: false, keep: false }), max: back ? true : null };
        }
        if (ev === 'user') return { st: Object.assign(st, { max: !!on, auto: false, keep: record ? !!on : st.keep }), max: null };
        return { st, max: null };
    }

    // The whole go-around loop a record belongs to, in time order: the
    // approach, the go-around climb, the next arrival of the aircraft
    // (within GA_LOOP_S; the landing, or the next go-around and so on).
    // [rec] alone when it is not part of a go-around.
    function chainOf(rec, records) {
        const same = records.filter(r => r.hex === rec.hex).sort((x, y) => x.t - y.t);
        const linked = (x, y) => (x.kind === 'arr' && y.kind === 'dep' && y.gaArr !== null && Math.abs(y.gaArr - x.t) < 1)
            || (x.kind === 'dep' && x.gaArr !== null && y.kind === 'arr' && y.t > x.t && y.t - x.t <= GA_LOOP_S);
        const i = same.indexOf(rec);
        if (i < 0) return [rec];
        let a = i, b = i;
        while (a > 0 && linked(same[a - 1], same[a])) a--;
        while (b + 1 < same.length && linked(same[b], same[b + 1])) b++;
        const chain = same.slice(a, b + 1);
        // an arrival followed by a departure that is not its go-around is not a loop
        return chain.some(r => r.kind === 'dep') ? chain : [rec];
    }

    // (along, cross) in frame `from` -> the same place in frame `to`
    // (local flat earth around the runways; fine within a few tens of km).
    function reframe(a, c, from, to) {
        if (from === to) return [a, c];
        const t1 = from.true_track * Math.PI / 180, t2 = to.true_track * Math.PI / 180;
        let x = a * Math.sin(t1) + c * Math.cos(t1);
        let y = a * Math.cos(t1) - c * Math.sin(t1);
        const lat = (from.center[0] + to.center[0]) / 2;      // the same both ways
        x += (from.center[1] - to.center[1]) * KM_PER_DEG * Math.cos(lat * Math.PI / 180);
        y += (from.center[0] - to.center[0]) * KM_PER_DEG;
        return [x * Math.sin(t2) + y * Math.cos(t2), x * Math.cos(t2) - y * Math.sin(t2)];
    }

    // Phase of a time: a live record "fly" (from the traces) then "live";
    // arrival "app" then "ldg"; departure "dep"; a
    // go-around (chainOf) "app" until the first arrival's time, then "ga"
    // round the loop, then "ldg" from the arrival that ends it (if saved).
    function phaseAt(t, recs) {
        if (recs[0].kind === 'fly') return isNum(recs[0].liveFrom) && t >= recs[0].liveFrom ? 'live' : 'fly';
        if (recs.length > 1) {
            const last = recs[recs.length - 1];
            if (t < recs[0].t) return 'app';
            return last.kind === 'arr' && t >= last.t ? 'ldg' : 'ga';
        }
        if (recs[0].kind === 'dep') return 'dep';
        return t < recs[0].t ? 'app' : 'ldg';
    }

    // Samples of one or two records (arrival first) in frame (default the
    // first one's), by time: { t (unix s), a, c, h, gs, vs, mlat, mcp, phase, trk, thr }.
    function buildSamples(recs, frame) {
        frame = frame || recs[0].frame;
        const half = (frame.length_m || 2500) / 2000;
        const out = [];
        for (const r of recs) {
            for (const q of r.p) {
                const [a, c] = reframe(q[1], q[2], r.frame, frame);
                out.push({ t: r.t0 + q[0], a, c, h: q[3], gs: q[4], vs: q[5], mlat: q[6] === 1,
                           mcp: q[7] === null ? null : q[7] - r.elev });
            }
        }
        out.sort((x, y) => x.t - y.t);
        const s = [];
        for (const p of out) if (!s.length || p.t - s[s.length - 1].t >= 0.5) s.push(p);
        s.forEach((p, i) => {
            const A = s[Math.max(0, i - 1)], B = s[Math.min(s.length - 1, i + 1)];
            const da = B.a - A.a, dc = B.c - A.c;
            p.hd = da || dc ? Math.atan2(dc, da) : (i ? s[i - 1].hd : 0);
            p.trk = ((frame.true_track + p.hd * 180 / Math.PI) % 360 + 360) % 360;
            p.thr = Math.hypot(p.a + half, p.c);
            p.phase = phaseAt(p.t, recs);
            if (p.vs === null && i > 0) {
                const dt = p.t - s[i - 1].t;
                p.vsEst = dt > 0 ? (p.h - s[i - 1].h) / dt * 60 : null;
            }
        });
        return s;
    }

    // Runs of samples drawn alike: { i0, i1, phase, mlat, gap }. A gap run
    // joins two samples more than GAP_S apart.
    function segments(s) {
        const runs = [];
        let cur = null;
        for (let i = 0; i < s.length; i++) {
            if (i > 0 && s[i].t - s[i - 1].t > GAP_S) {
                runs.push({ i0: i - 1, i1: i, gap: true, phase: s[i].phase, mlat: false });
                cur = null;
            }
            const key = s[i].phase + (s[i].mlat ? '|m' : '');
            if (!cur || cur.key !== key) {
                cur = { key, i0: Math.max(0, cur ? i - 1 : i), i1: i, gap: false, phase: s[i].phase, mlat: s[i].mlat };
                runs.push(cur);
            } else cur.i1 = i;
        }
        return runs.filter(r => r.i1 > r.i0).map(({ key, ...r }) => r);
    }

    // The interpolated state at time t (clamped to the samples).
    function sampleAt(s, t) {
        if (t <= s[0].t) return Object.assign({}, s[0], { t: s[0].t, i: 0 });
        const n = s.length - 1;
        if (t >= s[n].t) return Object.assign({}, s[n], { t: s[n].t, i: n });
        let lo = 0, hi = n;
        while (hi - lo > 1) { const m = (lo + hi) >> 1; if (s[m].t <= t) lo = m; else hi = m; }
        const A = s[lo], B = s[hi], f = (t - A.t) / (B.t - A.t);
        const lerp = (x, y) => (x === null || y === null ? (f < 0.5 ? x : y) : x + (y - x) * f);
        return Object.assign({}, A, {
            t, i: lo, a: lerp(A.a, B.a), c: lerp(A.c, B.c), h: lerp(A.h, B.h), gs: lerp(A.gs, B.gs),
            vs: lerp(A.vs, B.vs), thr: lerp(A.thr, B.thr), gap: B.t - A.t > GAP_S,
        });
    }

    // The other end of a runway: 34R -> 16L.
    function oppositeEnd(rwy) {
        const m = /^(\d{2})([LCR]?)$/.exec(rwy || '');
        if (!m) return '';
        const n = (parseInt(m[1], 10) + 17) % 36 + 1;
        return String(n).padStart(2, '0') + ({ L: 'R', R: 'L', C: 'C' }[m[2]] || '');
    }

    // The frame to draw the ground in for a movement on runway rwy that has
    // no saved track: a record's of the same end, else one of the opposite
    // end turned round, else any record's, else fallback.
    function groundFrame(rwy, records, fallback) {
        const same = records.find(x => x.frame.rwy === rwy);
        if (same) return same.frame;
        const opp = records.find(x => oppositeEnd(x.frame.rwy) === rwy);
        if (opp) return Object.assign({}, opp.frame, { rwy, true_track: (opp.frame.true_track + 180) % 360 });
        return records.length ? records[0].frame : (fallback || null);
    }

    // Where an item ({t, dur}) is against the track's time span [t0, t1]:
    // -1 before it, 1 after it, 0 inside (or overlapping it). Items outside
    // are listed only: no marker on the strip or the track.
    function spanSide(it, t0, t1) {
        if (it.t + (it.dur || 0) < t0 - 1) return -1;
        if (it.t > t1 + 1) return 1;
        return 0;
    }

    // Items of the movements themselves (EVENT row).
    function movementItems(recs) {
        if (recs[0].kind === 'fly') {
            const r = recs[0];
            return isNum(r.liveFrom) ? [{ t: r.liveFrom, row: 'event', tag: 'LIVE',
                title: 'Live from here, a point for each position heard (before: readsb\'s trace, thinned)' }] : [];
        }
        if (recs.length > 1) {
            return recs.map((r, i) => (r.kind === 'dep'
                ? { t: r.t, row: 'event', tag: 'G/A', title: `Go-around climb through the gate, RWY ${r.rwy}` }
                : i === recs.length - 1
                    ? { t: r.t, row: 'event', tag: 'ARR', title: r.landed ? `Landing, RWY ${r.rwy}` : `Arrival through the gate, RWY ${r.rwy}` }
                    : { t: r.t, row: 'event', tag: 'ARR', title: `Approach through the gate, RWY ${r.rwy}` }));
        }
        const r = recs[0];
        if (r.kind === 'dep') return [{ t: r.t, row: 'event', tag: 'DEP', title: `Departure, RWY ${r.rwy}` }];
        return [{ t: r.t, row: 'event', tag: 'ARR', title: r.landed ? `Landing, RWY ${r.rwy}` : `Arrival through the gate, RWY ${r.rwy}` }];
    }

    // Times in a time zone.
    function clock(t, timeZone, seconds) {
        const o = { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: timeZone || 'UTC' };
        if (seconds !== false) o.second = '2-digit';
        try { return new Intl.DateTimeFormat('en-GB', o).format(new Date(t * 1000)); } catch (e) {
            return new Date(t * 1000).toISOString().slice(11, seconds === false ? 16 : 19);
        }
    }

    // YYYY-MM-DD in a time zone.
    function day(t, timeZone) {
        try {
            const f = new Intl.DateTimeFormat('en-GB', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: timeZone || 'UTC' });
            const p = {};
            for (const x of f.formatToParts(new Date(t * 1000))) p[x.type] = x.value;
            return `${p.year}-${p.month}-${p.day}`;
        } catch (e) {
            return new Date(t * 1000).toISOString().slice(0, 10);
        }
    }

    // day() for the view, where "day" is the day shown
    const dayOf = day;

    // The clipboard text for an item: "date time[ - end] title", a blank
    // line and the text. '' when the item has no text.
    function copyText(it, timeZone) {
        const text = it && it.text ? String(it.text).trim() : '';
        if (!text) return '';
        const when = `${day(it.t, timeZone)} ${clock(it.t, timeZone)}` + (it.dur ? ` - ${clock(it.t + it.dur, timeZone)}` : '');
        return `${[when, it.title].filter(Boolean).join(' ')}\n\n${text}\n`;
    }

    // Copy to the clipboard. navigator.clipboard needs a secure context
    // (HTTPS or localhost); on plain http fall back to execCommand('copy').
    function toClipboard(text) {
        if (typeof navigator !== 'undefined' && navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(text);
        }
        return new Promise((resolve, reject) => {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.setAttribute('readonly', '');
            ta.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0';
            document.body.appendChild(ta);
            ta.select();
            let ok = false;
            try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
            ta.remove();
            if (ok) resolve(); else reject(new Error('copy failed'));
        });
    }

    function esc(s) {
        return String(s === null || s === undefined ? '' : s)
            .replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
    }

    // coverage.json (toganomon.py update_coverage) -> { arp, cellKm, cellFt,
    // days, nDays, cells: [{ i, j, k, adsb, gap, mlat }] } or null.
    function parseCoverage(doc) {
        const p = doc && doc.params;
        if (!p || !Array.isArray(p.arp) || !isNum(p.arp[0]) || !isNum(p.arp[1]) || !isNum(p.cell_km) || p.cell_km <= 0
            || !isNum(p.cell_ft) || p.cell_ft <= 0 || !Array.isArray(doc.cells)) return null;
        const cells = [];
        for (const r of doc.cells.slice(0, COV_MAX_CELLS)) {
            // [i, j, k, ADS-B s, gap s, tracks]
            if (!Array.isArray(r) || r.length < 5 || !r.slice(0, 5).every(isNum) || r[2] < 0) continue;
            const [i, j, k, adsb, gap] = r;
            if (adsb < 0 || gap < 0 || adsb + gap <= 0) continue;
            cells.push({ i, j, k, adsb, gap });
        }
        const days = Array.isArray(doc.days) && doc.days.length === 2 ? doc.days.map(d => str(d, /^\d{4}-\d{2}-\d{2}$/)) : null;
        return { arp: [p.arp[0], p.arp[1]], cellKm: p.cell_km, cellFt: p.cell_ft, gapS: isNum(p.gap_s) ? p.gap_s : null,
            days: days && days[0] && days[1] ? days : null, nDays: isNum(doc.n_days) ? doc.n_days : 0, cells,
            // what the cells are when they are not this receiver's (tools/demo_coverage.py)
            note: typeof doc.note === 'string' && doc.note.trim() ? doc.note.trim().slice(0, 60) : null };
    }
    // The cells to draw, below maxFt: { i, j, k, share of lost time,
    // level 0..3 (COV_LEVELS) }.
    function coverageBoxes(cov, maxFt) {
        const out = [];
        if (!cov) return out;
        for (const c of cov.cells) {
            if (c.k * cov.cellFt >= maxFt) continue;
            const bad = c.gap / (c.adsb + c.gap);
            if (bad < COV_MIN_BAD) continue;
            let level = 0;
            while (level + 1 < COV_LEVELS.length && bad >= COV_LEVELS[level + 1]) level++;
            out.push({ i: c.i, j: c.j, k: c.k, bad, level });
        }
        return out;
    }

    const layers = [];
    function addLayer(layer) {
        if (layer && layer.id && Array.isArray(layer.rows) && typeof layer.load === 'function'
            && !layers.some(l => l.id === layer.id)) layers.push(layer);
    }

    // Whether the day file of time t is there under base (a HEAD request,
    // remembered for a few minutes): the go-around list asks before it
    // offers a 3D button.
    const dayKnown = {};
    function hasDay(base, t) {
        const url = base + dayName(t), k = dayKnown[url];
        if (k && Date.now() - k.at < 5 * 60 * 1000) return k.p;
        const p = fetch(url, { method: 'HEAD', cache: 'no-cache' }).then(r => r.ok, () => false);
        dayKnown[url] = { at: Date.now(), p };
        return p;
    }

    // the reference point live is drawn around: the arp option (the
    // airport's, from airports.json via go-arounds.json), else the map's,
    // else coverage's; null when none is known yet
    function liveArp(arp, mapInfo, cov) {
        const ok = a => Array.isArray(a) && isNum(a[0]) && isNum(a[1]);
        if (ok(arp)) return [arp[0], arp[1]];
        if (mapInfo && ok(mapInfo.arp)) return [mapInfo.arp[0], mapInfo.arp[1]];
        if (cov && ok(cov.arp)) return [cov.arp[0], cov.arp[1]];
        return null;
    }

    // TOUR's candidates in a live aircraft.json: in the air (alt_baro a
    // number, not "ground"), an ADS-B position at most 5 s old, not the one
    // shown (nowHex) nor one of the recent ones
    function tourCandidates(doc, nowHex, recent, staleS) {
        const skip = new Set([nowHex].concat(recent || []).filter(Boolean).map(h => String(h).toLowerCase()));
        const stale = isNum(staleS) ? staleS : 5;
        return (doc && Array.isArray(doc.aircraft) ? doc.aircraft : []).filter(a => a && typeof a.hex === 'string'
            && /^[0-9a-f]{6}$/i.test(a.hex) && isNum(a.lat) && isNum(a.lon) && isNum(a.seen_pos) && a.seen_pos <= stale
            && isNum(a.alt_baro) && !skip.has(a.hex.toLowerCase())
            // ADS-B positions only: MLAT ones jitter, the line is not worth watching
            && !(Array.isArray(a.mlat) && a.mlat.includes('lat')) && a.type !== 'mlat');
    }

    // an aircraft with something going on to watch: TOUR_LIVELY, else 1
    function tourWeight(a) {
        const rate = isNum(a.baro_rate) ? a.baro_rate : a.geom_rate;
        const lively = (isNum(rate) && Math.abs(rate) >= TOUR_RATE_FPM)
            || (isNum(a.alt_baro) && a.alt_baro < TOUR_LOW_FT)
            || (isNum(a.track_rate) && Math.abs(a.track_rate) >= TOUR_TURN_DPS);
        return lively ? TOUR_LIVELY : 1;
    }

    // one of list at random, by tourWeight; rnd() in [0, 1); null for none
    function tourChoose(list, rnd) {
        const w = list.map(tourWeight);
        let x = (rnd || Math.random)() * w.reduce((s, v) => s + v, 0);
        for (let i = 0; i < list.length; i++) {
            x -= w[i];
            if (x < 0) return list[i];
        }
        return list.length ? list[list.length - 1] : null;
    }

    // The airport's runways (go-arounds.json airport.runways: ends,
    // true_track, center, length_m) as lines in frame: { rwy: [[a1, c1, a2,
    // c2]], ext: [...], ticks: [...] } (km along / across). A runway whose
    // ends include skip (the record's own, drawn with its labels) is left out.
    function airportLines(runways, frame, skip) {
        const out = { rwy: [], ext: [], ticks: [] };
        if (!frame || !Array.isArray(frame.center) || !isNum(frame.true_track)) return out;
        for (const r of Array.isArray(runways) ? runways : []) {
            if (!r || !Array.isArray(r.ends) || !isNum(r.true_track) || !Array.isArray(r.center)
                || !isNum(r.center[0]) || !isNum(r.center[1])) continue;
            if (skip && r.ends.includes(skip)) continue;
            const rf = { center: r.center, true_track: r.true_track };
            const half = (isNum(r.length_m) && r.length_m > 0 && r.length_m < 6000 ? r.length_m : 2500) / 2000;
            const at = (a, c) => reframe(a, c, rf, frame);
            const seg = (a1, c1, a2, c2) => at(a1, c1).concat(at(a2, c2));
            out.rwy.push(seg(-half, 0, half, 0));
            const ext = AIRPORT_EXT_NM * NM_KM, t = AIRPORT_TICK_KM / 2;
            out.ext.push(seg(-half - ext, 0, -half, 0), seg(half, 0, half + ext, 0));
            for (let k = 1; k <= AIRPORT_EXT_NM; k++) {
                const d = k * NM_KM;
                out.ticks.push(seg(-half - d, -t, -half - d, t), seg(half + d, -t, half + d, t));
            }
        }
        return out;
    }

    // AIRPORTS: the airports a map's .json lists (tools/map_airports.py)
    // checked: { source, home, list: [{ icao, iata, pos: [lat, lon],
    // rwy: [[name, lat1, lon1, lat2, lon2]] }] }, or null
    function mapAirports(doc) {
        const a = doc && typeof doc === 'object' ? doc.airports : null;
        if (!a || !Array.isArray(a.list)) return null;
        const list = [];
        for (const e of a.list.slice(0, APT_MAX)) {
            if (!e || typeof e.icao !== 'string' || !/^[A-Z]{4}$/.test(e.icao)
                || !Array.isArray(e.pos) || !isNum(e.pos[0]) || !isNum(e.pos[1])) continue;
            const rwy = (Array.isArray(e.rwy) ? e.rwy : [])
                .filter(r => Array.isArray(r) && typeof r[0] === 'string' && [1, 2, 3, 4].every(i => isNum(r[i])))
                .slice(0, 20).map(r => [r[0].slice(0, 16), r[1], r[2], r[3], r[4]]);
            list.push({ icao: e.icao, iata: typeof e.iata === 'string' && /^[A-Z]{3}$/.test(e.iata) ? e.iata : null,
                pos: [e.pos[0], e.pos[1]], rwy });
        }
        if (!list.length) return null;
        return { source: typeof a.source === 'string' ? a.source.slice(0, 120) : '',
            home: typeof a.home === 'string' && /^[A-Z]{4}$/.test(a.home) ? a.home : null, list };
    }
    // a map's runway (16L/34R) is one of a go-arounds.json runway group
    // (ends 16/34, or 16L/34R itself): an end the same, or the same less L/C/R
    function inGroup(name, ends) {
        if (!Array.isArray(ends)) return false;
        return String(name).split('/').some(m => ends.some(e => e === m || e === m.replace(/[LCR]$/, '')));
    }
    // a map's runway [name, lat1, lon1, lat2, lon2] -> [a1, c1, a2, c2] in frame
    function runwaySeg(r, frame) {
        const at = (lat, lon) => reframe(0, 0, { center: [lat, lon], true_track: 0 }, frame);
        return at(r[1], r[2]).concat(at(r[3], r[4]));
    }

    // TOUR AIRPORT view 3: 'arr' (legs end at icao, AIRPORT_ARR_KM from arp),
    // 'dep' (legs start there, AIRPORT_DEP_KM) or null; legs: the routes'
    // ['RJFF', 'RJTT'] or null, check: the routes' check (false: the
    // position contradicts the route, which then counts for nothing)
    function flightKind(ac, arp, icao, legs, check, arrKm) {
        if (!ac || !isNum(ac.lat) || !isNum(ac.lon) || !Array.isArray(arp) || !icao) return null;
        if (!Array.isArray(legs) || legs.length < 2 || check === false) return null;
        const d = Math.hypot(...enOf(ac.lat, ac.lon, arp));
        const within = (r) => d >= r[0] && d <= r[1];
        if (legs[legs.length - 1] === icao && within(arrKm || AIRPORT_ARR_KM)) return 'arr';
        if (legs[0] === icao && within(AIRPORT_DEP_KM)) return 'dep';
        return null;
    }

    // TOUR view 3 (and a page's NEXT): the arrivals to land, the next first.
    // doc: aircraft.json; o: { arp, icao, runways (go-arounds.json's), routes
    // (a Routes.create(), or null), use (the landing direction in use, a true
    // track, or null), done (Map hex -> ms: left out) }. ADS-B as
    // tourCandidates, heard within NEXT_STALE_S: one seen on a final
    // (onFinal) whatever its route says, else the arrivals as flightKind has
    // them by the routes (AIRPORT3_ARR_KM); the least way to go first
    // (nextRank on use; an arrival on a final sets use first).
    // -> { list: [{ a, kind: 'arr', d (km to go), final }], use }
    function nextList(doc, o) {
        const out = { list: [], use: o && isNum(o.use) ? o.use : null };
        const rt = o && o.routes;
        if (!o || !Array.isArray(o.arp) || !o.icao || !Array.isArray(o.runways)) return out;
        const arr = [];
        for (const a of tourCandidates(doc, null, [], NEXT_STALE_S)) {
            const f = nextRank(a, o.runways, null);
            if (!onFinal(a, f, o.arp)) {
                const legs = rt && a.flight ? rt.get(a.flight) : null;
                if (!Array.isArray(legs)) continue;
                const check = rt.check(legs, { lat: a.lat, lon: a.lon, track: a.track });
                if (flightKind(a, o.arp, o.icao, legs, check, AIRPORT3_ARR_KM) !== 'arr') continue;
            }
            arr.push(a);
            if (f && f.final) out.use = f.track;
        }
        for (const a of arr) {
            if (o.done && o.done.has(a.hex.toLowerCase())) continue;
            const r = nextRank(a, o.runways, out.use);
            if (r) out.list.push({ a, kind: 'arr', d: r.km, final: r.final });
        }
        out.list.sort((x, y) => x.d - y.d);
        return out;
    }

    // TOUR: the airport views' names in the list (1 AROUND, 2 NEAR, 3
    // LANDING) with the airport's code (AIRPORT without one)
    const TOUR_AIRPORT_NAMES = { 1: 'AROUND', 2: 'NEAR', 3: 'LANDING' };
    function tourLabel(view, code) {
        return `${TOUR_AIRPORT_NAMES[view] || 'AIRPORT'} ${code || 'AIRPORT'}`;
    }

    // TOUR: an arrival watched is still heard while its position is no older
    // than this (s): view 3 waits as nextList does (NEXT_STALE_S: low on a
    // final, positions come seldom), any other view AIRPORT_STALE_S
    function arrStaleS(view) {
        return view === 3 ? NEXT_STALE_S : AIRPORT_STALE_S;
    }

    // TOUR view 3: an aircraft seen landing, by ADS-B alone: on a final (f:
    // its nextRank), within AIRPORT3_ARR_KM, no higher than the glide path
    // (NEXT_GP_DEG) and NEXT_GP_MARGIN_FT, not climbing past NEXT_CLIMB_FPM
    // (no rate: not climbing). alt_baro is to 1013.25 hPa: the margin takes
    // the QNH's few hundred feet.
    function onFinal(ac, f, arp) {
        if (!f || !f.final || !isNum(ac.alt_baro)) return false;
        const d = Math.hypot(...enOf(ac.lat, ac.lon, arp));
        if (d < AIRPORT3_ARR_KM[0] || d > AIRPORT3_ARR_KM[1]) return false;
        if (isNum(ac.baro_rate) && ac.baro_rate > NEXT_CLIMB_FPM) return false;
        const gp = f.km * Math.tan(NEXT_GP_DEG * Math.PI / 180) / FT_KM;
        return ac.alt_baro <= gp + NEXT_GP_MARGIN_FT;
    }

    // TOUR view 3: an arrival's way to go (km) to a landing, and the landing
    // direction (true track) it is reckoned for: { km, track, final }. On a
    // final (NEXT_FINAL_DEG, NEXT_FINAL_KM, short of the far end): to the
    // threshold. Else to the final's entry (NEXT_ENTRY_NM out) and on.
    // runways: go-arounds.json's ({ center, true_track, length_m }); use: the
    // landing direction in use (a true track) or null (the shorter of all).
    function nextRank(ac, runways, use) {
        if (!ac || !isNum(ac.lat) || !isNum(ac.lon)) return null;
        const entry = NEXT_ENTRY_NM * NM_KM;
        let best = null;
        for (const r of Array.isArray(runways) ? runways : []) {
            if (!r || !isNum(r.true_track) || !Array.isArray(r.center) || !isNum(r.center[0]) || !isNum(r.center[1])) continue;
            const half = (isNum(r.length_m) ? r.length_m : 0) / 2000;
            const [n, e] = enOf(ac.lat, ac.lon, r.center);
            for (const t of [r.true_track % 360, (r.true_track + 180) % 360]) {
                if (isNum(use) && Math.abs(((t - use) % 360 + 540) % 360 - 180) > 1) continue;
                const a = t * Math.PI / 180, un = Math.cos(a), ue = Math.sin(a);
                const along = -(n * un + e * ue);           // short of the centre, along the final
                const cross = Math.abs(n * ue - e * un);
                const off = isNum(ac.track) ? Math.abs(((ac.track - t) % 360 + 540) % 360 - 180) : 180;
                const final = off <= NEXT_FINAL_DEG && cross <= NEXT_FINAL_KM && along >= -half;
                const km = final ? Math.max(0, along - half)
                    : Math.hypot(along - half - entry, cross) + entry;
                if (!best || km < best.km) best = { km, track: t, final };
            }
        }
        return best;
    }

    // TOUR FIXED: the view's angle (deg) for an aircraft km away, narrower
    // for one far off (as through binoculars)
    function fixedFov(km) {
        if (!isNum(km)) return AIRPORT_FOV[0];
        const f = (km - AIRPORT_FOV_KM[0]) / (AIRPORT_FOV_KM[1] - AIRPORT_FOV_KM[0]);
        const k = Math.max(0, Math.min(1, f));
        return AIRPORT_FOV[0] + (AIRPORT_FOV[1] - AIRPORT_FOV[0]) * k;
    }

    // a point of the scene (x, z in km, in the frame of the ground) to
    // [lat, lon], and back (geoToScene: [x, z]); exact both ways
    function sceneToGeo(x, z, frame) {
        const [n, e] = reframe(x, z, frame, { center: frame.center, true_track: 0 });
        const lat = frame.center[0] + n / KM_PER_DEG;
        const mid = (lat + frame.center[0]) / 2 * Math.PI / 180;
        return [lat, frame.center[1] + e / (KM_PER_DEG * Math.cos(mid))];
    }
    function geoToScene(lat, lon, frame) {
        return reframe(0, 0, { center: [lat, lon], true_track: 0 }, frame);
    }
    // FIXED's box: the lowest height above the sea (m) it takes, the
    // airport's elevation rounded up (below it the flat ground would lift
    // the camera, and the box would not say where it is)
    function eyeAltMin(elevFt) {
        return Math.max(0, Math.ceil((isNum(elevFt) ? elevFt : 0) * 0.3048));
    }
    // ...and whether a height typed there (m) is taken: from eyeAltMin to EYE_MAX_M
    function eyeAltOk(m, elevFt) {
        return isNum(m) && m >= eyeAltMin(elevFt) && m <= EYE_MAX_M;
    }

    // COCKPIT: which way the aircraft flies, from aircraft.json (a) and the
    // last answer (prev): { trk: deg true or null, fpa: deg }. trk is its
    // reported track, kept while slower than COCKPIT_MIN_GS_KT or missing;
    // fpa the flight path angle (climb rate over ground speed: not the
    // nose's pitch), 0 on the ground, kept when no rate is reported
    function cockpitAim(a, prev) {
        const p = prev || { trk: null, fpa: 0 };
        if (!a) return { trk: p.trk, fpa: p.fpa };
        const gs = isNum(a.gs) ? a.gs : null;
        const fast = gs !== null && gs >= COCKPIT_MIN_GS_KT;
        const trk = fast && isNum(a.track) ? ((a.track % 360) + 360) % 360 : p.trk;
        if (a.alt_baro === 'ground') return { trk, fpa: 0 };
        const rate = isNum(a.geom_rate) ? a.geom_rate : isNum(a.baro_rate) ? a.baro_rate : null;
        if (!fast || rate === null) return { trk, fpa: p.fpa };
        const deg = Math.atan2(rate * 0.3048 / 60, gs * 0.514444) * 180 / Math.PI;
        return { trk, fpa: Math.max(-COCKPIT_FPA_MAX, Math.min(COCKPIT_FPA_MAX, deg)) };
    }
    // COCKPIT over a recorded track (the replay): where to look from a
    // sample (sampleAt) -> { trk, fpa }, as cockpitAim does for one live
    function replayAim(s, prev) {
        const p = prev || { trk: null, fpa: 0 };
        if (!s) return { trk: p.trk, fpa: p.fpa };
        const gs = isNum(s.gs) ? s.gs : null;
        const fast = gs !== null && gs >= COCKPIT_MIN_GS_KT;
        const trk = (fast || !isNum(p.trk)) && isNum(s.trk) ? ((s.trk % 360) + 360) % 360 : p.trk;
        if (!fast) return { trk, fpa: 0 };              // on the ground or taxiing: level
        const vs = isNum(s.vs) ? s.vs : isNum(s.vsEst) ? s.vsEst : null;
        if (vs === null) return { trk, fpa: p.fpa };
        const deg = Math.atan2(vs * 0.3048 / 60, gs * 0.514444) * 180 / Math.PI;
        return { trk, fpa: Math.max(-COCKPIT_FPA_MAX, Math.min(COCKPIT_FPA_MAX, deg)) };
    }
    // the shortest turn from one heading to another (deg, -180 .. 180)
    function turnTo(from, to) {
        return ((to - from) % 360 + 540) % 360 - 180;
    }
    // COCKPIT RIDE: one worth riding in (aircraft.json): heard (a position
    // within COCKPIT_STALE_S), in the air, RIDE_MIN_GS_KT or faster
    function rideMoving(a) {
        return !!a && isNum(a.seen_pos) && a.seen_pos <= COCKPIT_STALE_S && isNum(a.alt_baro)
            && isNum(a.gs) && a.gs >= RIDE_MIN_GS_KT;
    }
    // COCKPIT RIDE: ride on in the one ridden? r: { kind: 'arr' | 'dep' |
    // 'sky' (picked as SKY picks), since (s), lost, slow: s since not heard /
    // slower than RIDE_MIN_GS_KT, or null }, a: its aircraft.json entry
    // (null: gone), kindNow: flightKind now, now (s), other: an arrival or
    // departure there to ride. Over to the next: not heard for
    // COCKPIT_LOST_S, slow for RIDE_SLOW_S (a ground speed reported below
    // RIDE_MIN_GS_KT; none reported is not slow), a departure no longer one, one
    // picked as SKY picks after TOUR_S or when there is another to ride. An
    // arrival stays one while it is heard (a go-around too). Returns
    // { keep, lost, slow }.
    function rideKeep(r, a, kindNow, now, other) {
        const heard = !!a && isNum(a.seen_pos) && a.seen_pos <= COCKPIT_STALE_S;
        const lost = heard ? null : (isNum(r.lost) ? r.lost : now);
        let slow = isNum(r.slow) ? r.slow : null;
        // a ground speed known to be low starts the count; one missing leaves it as it was
        if (heard && isNum(a.gs)) slow = a.gs < RIDE_MIN_GS_KT ? (slow === null ? now : slow) : null;
        const keep = !(lost !== null && now - lost > COCKPIT_LOST_S)
            && !(slow !== null && now - slow >= RIDE_SLOW_S)
            && !(r.kind === 'dep' && heard && kindNow !== 'dep')
        // one picked as SKY picks: TOUR_S, or an arrival or departure to ride (other)
        && !(r.kind === 'sky' && (other || now - r.since >= TOUR_S));
        return { keep, lost, slow };
    }

    const Track3D = {
        cockpitAim, turnTo, COCKPIT_MIN_GS_KT, COCKPIT_FPA_MAX, COCKPIT_STALE_S, COCKPIT_LOST_S,
        rideMoving, rideKeep, RIDE_MIN_GS_KT, RIDE_SLOW_S, TOUR_S, replayAim,
        flightKind, nextList, nextRank, onFinal, arrStaleS, tourLabel, AIRPORT_STALE_S, NEXT_STALE_S, NEXT_GP_DEG, NEXT_GP_MARGIN_FT, NEXT_CLIMB_FPM, AIRPORT3_ARR_KM, NEXT_FINAL_DEG, NEXT_FINAL_KM, NEXT_ENTRY_NM, fixedFov, sceneToGeo, geoToScene, mapAirports, inGroup, runwaySeg, eyeAltMin, eyeAltOk, EYE_MAX_M, AIRPORT_ARR_KM, AIRPORT_DEP_KM, AIRPORT_FOV, AIRPORT_FOV_KM,
        airportLines, AIRPORT_EXT_NM, NM_KM,
        tourCandidates, tourWeight, tourChoose, TOUR_LIVELY,
        liveArp, validateRecord, mlatPos, noMlatDoc, noMlatRecord, parseLines, parseFile, saveDoc, saveName, offlineHtml, dayName, dayOptions, localDay, zoneOffset, partnerOf, gaKeys, missedMarks, missedArrival, panelsStep, chainOf, reframe,
        phaseAt, buildSamples, segments, sampleAt, oppositeEnd, groundFrame, spanSide, movementItems, clock, day, copyText, esc, addLayer,
        parseCoverage, coverageBoxes, hasDay, GAP_S, MAX_POINTS, COV_LEVELS, COV_MIN_BAD,
        metarWind, windLevel, windRunway, windRings, WIND_PERIOD_S, WIND_XW_KT, WIND_TW_KT, airportWatch, airportCandidates,
        enOf, heightOf, fromTrace, livePoint, liveState, liveList, altHsl, skyUpdate, trailBuf, trailSync, pendRange, OTHERS_KEEP_S, OTHERS_GAP_S, OTHERS_EVERY_S, LIVE_FREEZE_S, FLY_MAX_POINTS, FLY_LEG_GAP_S,
    };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Track3D;
        return;
    }
    root.Track3D = Track3D;

    // ---------- view ----------

    const SPEEDS = [1, 10, 30, 50];
    const EXAGS = [1, 3, 5, 10];
    const fmtN = n => (n === null || n === undefined || !Number.isFinite(n) ? '—' : Math.round(n).toLocaleString('en-US'));
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const PHASE_NAME = { app: 'APPROACH', ldg: 'LANDED', dep: 'DEPARTURE', ga: 'GO-AROUND', fly: 'RECORDED', live: 'LIVE' };

    Track3D.mount = function (el, options) {
        const o = Object.assign({ base: 'tracks/', timeZone: 'UTC', map: null }, options || {});
        const off = o.offline && typeof o.offline === 'object' ? o.offline : null;
        if (off) {
            o.timeZone = typeof off.timeZone === 'string' ? off.timeZone : 'UTC';
            o.map = off.map || null;
            o.coverage = off.coverage || null;
        }
        if (o.coverage === undefined) o.coverage = o.base + 'coverage.json';
        const THREE = root.THREE;
        el.classList.add('t3');
        el.innerHTML = `
<div class="t3-top">
  <select class="t3-days" aria-label="Live, or a day of the saved tracks" title="NOW: live. A day: its saved tracks (older ones are deleted)" hidden></select>
  <input type="date" class="t3-day" aria-label="Day">
  <select class="t3-pick" aria-label="Movement" title="A movement, or live: SKY: ALL AIRCRAFT or one of them (Esc: every aircraft again)"></select>
  <div class="t3-tools">
    <span class="t3-grp"><button type="button" class="t3-viewbtn" title="The view in use; press to switch 3D / 2D (2D: a plan view: one scale over the whole screen)">3D</button></span>
    <span class="t3-grp"><button type="button" class="t3-codes" hidden title="Airport codes of the routes: ICAO or IATA (the whole page)"></button></span>
    <span class="t3-grp"><button type="button" class="t3-follow" aria-pressed="true">FOLLOW</button><label class="t3-box t3-tourbox" hidden title="SKY: an aircraft picked at random, another every 40 s. AROUND, NEAR and LANDING with the airport's code: turn round the airport (AROUND over to each landing or take-off and back; NEAR over to its arrivals and departures by the routes; LANDING over to the arrival to land next). FIXED: the camera stays where it is and turns to those arrivals and departures. Each keeps its own HEIGHT. A drag, a click or Esc stops it">TOUR<select class="t3-toursel"><option value="off">OFF</option><option value="sky">SKY</option><option value="airport1" hidden>AROUND AIRPORT</option><option value="airport2" hidden>NEAR AIRPORT</option><option value="airport3" hidden>LANDING AIRPORT</option><option value="fixed" hidden>FIXED</option></select></label></span>
    <span class="t3-grp"><button type="button" class="t3-labels" aria-pressed="false" hidden title="The other aircraft's callsign and height: always (on) or when pointed at (off)">LABELS</button><button type="button" class="t3-wind" aria-pressed="false" hidden title="A ring beating round each aircraft landing or taking off, faster and wider the harder the METAR wind is on its runway (gust crosswind, tailwind): levels 1-4, none at 0">WIND</button><button type="button" class="t3-mlat" aria-pressed="true" title="The positions from MLAT: on, shown; off, left out (for screenshots to share: MLAT results are the MLAT network's, not to be passed on). Only the view: nothing else changes">MLAT</button></span>
    <span class="t3-grp"><label class="t3-box" title="Heights drawn this many times taller">HEIGHT ×<select class="t3-exag">${EXAGS.map(x => `<option${x === 3 ? ' selected' : ''}>${x}</option>`).join('')}</select></label><label class="t3-box t3-covbox" hidden title="Gaps in the saved ADS-B tracks (where the receiver probably lost aircraft)">COVERAGE<select class="t3-covsel"><option value="off">OFF</option>${COV_HEIGHTS.map((x, i) => `<option value="${x}">${i === COV_HEIGHTS.length - 1 ? 'ALL' : `≤${x.toLocaleString('en-US')} FT`}</option>`).join('')}</select></label></span>
    <span class="t3-grp"><button type="button" class="t3-airports" aria-pressed="false" hidden title="The airports on the map (OurAirports): their runways and codes, to see which are in reach">AIRPORTS</button></span>
  </div>
  <span class="t3-sp"></span>
  <button type="button" class="t3-save" hidden title="Save this track as one HTML file that opens offline (ADS-B positions only)">SAVE</button>
  <span class="t3-grp t3-grp-max"><button type="button" class="t3-maxbtn" aria-pressed="false" title="The view alone, without the side panel and the time strip (m; Esc back)">⤢ MAP ONLY</button></span>
</div>
<div class="t3-main">
  <div class="t3-view">
    <div class="t3-gl"></div>
    <div class="t3-cross" hidden></div>
    <div class="t3-legend"></div>
    <svg class="t3-compass" viewBox="-24 -24 48 48" aria-label="North" role="img"><circle r="22"></circle><g class="t3-needle"><path class="t3-n" d="M0 -17 L5 0 L-5 0 Z"></path><path class="t3-s" d="M0 17 L5 0 L-5 0 Z"></path><text class="t3-nt" y="-19" text-anchor="middle">N</text></g></svg>
    <div class="t3-attr" hidden></div>
    <form class="t3-eye" hidden autocomplete="off"><div class="t3-eye-h">FIXED CAMERA</div>
      <label>LAT<input class="t3-eye-lat" inputmode="decimal" spellcheck="false"></label>
      <label>LON<input class="t3-eye-lon" inputmode="decimal" spellcheck="false"></label>
      <label>ALT m<input class="t3-eye-m" inputmode="decimal" spellcheck="false"></label>
      <div class="t3-eye-ft"></div><button type="submit">GO</button></form>
    <div class="t3-msg" hidden></div>
    <div class="t3-tip" hidden></div>
  </div>
  <div class="t3-side">
    <div class="t3-ident"></div>
    <div class="t3-readout"></div>
    <div class="t3-detail"></div>
    <ul class="t3-list"></ul>
  </div>
</div>
<div class="t3-strip">
  <div class="t3-transport">
    <button type="button" class="t3-rew" title="To the start">|◀</button>
    <button type="button" class="t3-play">▶ PLAY</button>
    <select class="t3-speed" aria-label="Speed">${SPEEDS.map(x => `<option value="${x}"${x === 10 ? ' selected' : ''}>×${x}</option>`).join('')}</select>
    <button type="button" class="t3-cock" hidden aria-pressed="false" title="Ride in this track: the view from the aircraft, played at ×1 (drag: look round, Esc: out)">COCKPIT</button>
    <span class="t3-clock"></span>
    <span class="t3-note"></span>
  </div>
  <canvas class="t3-canvas"></canvas>
  <div class="t3-tip t3-tip2" hidden></div>
</div>`;
        const $ = sel => el.querySelector(sel);
        const css = name => getComputedStyle(el).getPropertyValue(name).trim() || '#888';
        const COL = {};
        function readColors() {
            for (const k of ['bg', 'fg', 'dim', 'faint', 'grid', 'grid2', 'runway', 'cursor', 'app', 'ldg', 'dep', 'ga', 'fly', 'live', 'mlat', 'mlatlive', 'gap', 'event', 'mcp', 'cov'])
                COL[k] = css('--t3-' + k);
        }
        readColors();

        let day = null;          // { name, records }
        let recs = null;         // records shown (1, or 2 for a go-around)
        let shownPool = null, shownGround = null;      // what show1 was given with it (MLAT on / off draws it again)
        let hideMlat = false;    // MLAT off (setHideMlat)
        try { hideMlat = !off && root.localStorage.getItem(MLAT_KEY) === 'hide'; } catch (e) { /* off */ }
        let sky = null;          // live: { ctx, trails, timer, busy } (startSky)
        let labelsOn = false, mainLabel = null;      // LABELS; the shown one's { text, sp }
        let S = null, RUNS = null, items = [], rows = [];
        let frame0 = null;       // runway frame of the ground: the record's, or the runway alone (showGround)
        let cur = 0, sel = null, playing = false, speed = 10, follow = true, exag = 3;
        const show = {};
        let loadSeq = 0;

        // three.js scene
        const gl = $('.t3-gl');
        const renderer = new THREE.WebGLRenderer({ antialias: true });
        renderer.setPixelRatio(Math.min(root.devicePixelRatio || 1, 2));
        gl.appendChild(renderer.domElement);
        const scene = new THREE.Scene();
        scene.background = new THREE.Color(COL.bg);
        // Two cameras: perspective for 3D / FOLLOW, orthographic for
        // 2D (a plan view: one scale over the whole screen, an aircraft
        // where it is whatever its height). The orthographic one sees
        // 2 / zoom km from top to bottom; the switch keeps what is seen.
        const persp = new THREE.PerspectiveCamera(42, 1, 0.05, 3000);
        const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.05, 3000);
        let camera = persp, aspect = 1;
        const ORTHO_D = 800;                 // 2D's camera this far above what it looks at (km; < maxDistance),
                                             // above every aircraft however high exag puts it
        const controls = new THREE.OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;
        controls.dampingFactor = 0.08;
        controls.maxPolarAngle = Math.PI * 0.495;
        controls.minDistance = 1;
        controls.maxDistance = 900;
        controls.minZoom = 2 / 1800;         // 2D: 1800 km to 0.4 km top to bottom
        controls.maxZoom = 2 / 0.4;
        const ORBIT = { mouse: { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN },
            touch: { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN } };
        // 2D as a map: drag moves it, right drag (two fingers) turns it, no tilt
        const MAP = { mouse: { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE },
            touch: { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE } };
        scene.add(new THREE.HemisphereLight(0xdde6f0, 0x1a2230, 0.95));
        const sun = new THREE.DirectionalLight(0xffffff, 0.6);
        sun.position.set(-20, 30, -10);
        scene.add(sun);
        const groundG = new THREE.Group(), trackG = new THREE.Group(), markG = new THREE.Group(), selG = new THREE.Group();
        const covG = new THREE.Group(), othersG = new THREE.Group(), labelsG = new THREE.Group(), aptG = new THREE.Group();
        scene.add(groundG, aptG, covG, othersG, trackG, markG, selG, labelsG);
        const acG = new THREE.Group();
        scene.add(acG);
        const ac = new THREE.Group();
        ac.rotation.order = 'YZX';
        acG.add(ac);
        const cone = new THREE.Mesh(new THREE.ConeGeometry(0.1, 0.42, 14),
            new THREE.MeshStandardMaterial({ color: COL.cursor, emissive: COL.cursor, emissiveIntensity: 0.5 }));
        cone.rotation.z = -Math.PI / 2;
        ac.add(cone);
        const acDrop = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
            new THREE.LineBasicMaterial({ color: COL.cursor, transparent: true, opacity: 0.6 }));
        acG.add(acDrop);
        const acDot = new THREE.Mesh(new THREE.RingGeometry(0.12, 0.17, 24), new THREE.MeshBasicMaterial({ color: COL.cursor, side: THREE.DoubleSide }));
        acDot.rotation.x = -Math.PI / 2;
        acG.add(acDot);
        acG.visible = false;
        let pickTracks = [], pickMarks = [];

        const Y = h => Math.max(0, h) * FT_KM * exag + 0.02;
        const P = s => new THREE.Vector3(s.a, Y(s.h), s.c);

        function dispose(g) {
            while (g.children.length) {
                const ob = g.children.pop();
                ob.traverse(x => {
                    if (x.geometry) x.geometry.dispose();
                    if (x.material) {
                        if (x.material.map && !(x.material.map.userData && x.material.map.userData.keep)) x.material.map.dispose();
                        x.material.dispose();
                    }
                });
            }
        }
        // A text label of px pixels high on screen, whatever the distance
        // (sizeAttenuation false; scaled in scaleLabels before each frame).
        function label(text, color, px) {
            const fs = 44, cv = document.createElement('canvas'), ctx = cv.getContext('2d');
            const font = `600 ${fs}px ${css('--t3-mono')}`;
            ctx.font = font;
            cv.width = Math.ceil(ctx.measureText(text).width + 20);
            cv.height = fs + 16;
            ctx.font = font;
            ctx.fillStyle = color;
            ctx.textBaseline = 'middle';
            ctx.fillText(text, 10, cv.height / 2 + 2);
            const tex = new THREE.CanvasTexture(cv);
            tex.minFilter = THREE.LinearFilter;
            const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, sizeAttenuation: false }));
            sp.userData.px = px;
            sp.userData.aspect = cv.width / cv.height;
            sp.renderOrder = 10;
            return sp;
        }
        // km per screen pixel at distance d from the camera (orthographic:
        // the same everywhere). Sprites without size attenuation take the
        // perspective value at d = 1 (three.js multiplies by the depth) and
        // the orthographic one as it is.
        function kmPerPx(d) {
            const h = Math.max(1, gl.clientHeight);
            if (camera.isOrthographicCamera) return (camera.top - camera.bottom) / camera.zoom / h;
            return 2 * Math.tan(camera.fov * Math.PI / 360) * d / h;
        }
        // the aircraft (and its ground ring) AC_PX pixels long on screen
        const AC_PX = 30;
        function scaleAircraft() {
            const sc = AC_PX * kmPerPx(camera.position.distanceTo(ac.position)) / 0.42;
            ac.scale.setScalar(sc);
            acDot.scale.setScalar(sc * 0.6);
        }
        function scaleLabels() {
            const k = kmPerPx(1);
            for (const g of [groundG, aptG, selG, labelsG]) {
                for (const sp of g.children) {
                    if (!sp.isSprite || !sp.userData.px) continue;
                    const h = sp.userData.px * k;
                    sp.scale.set(h * sp.userData.aspect, h, 1);
                }
            }
        }
        // The track: lines of TRACK_PX screen pixels whatever the zoom
        // (three's Line2 / LineSegments2; their materials need the view size).
        const TRACK_PX = 4;
        // lineMats: the track's (made anew with it), groundMats: the ground's
        let lineMats = [], groundMats = [];
        function fatMat(color, px, list) {
            const m = new THREE.LineMaterial({ color: new THREE.Color(color), linewidth: px || TRACK_PX });
            m.resolution.set(Math.max(1, gl.clientWidth), Math.max(1, gl.clientHeight));
            (list || lineMats).push(m);
            return m;
        }
        function flat(pts) {
            const a = [];
            for (const p of pts) a.push(p.x, p.y, p.z);
            return a;
        }
        function fatLine(pts, color) {
            const g = new THREE.LineGeometry();
            g.setPositions(flat(pts));
            const l = new THREE.Line2(g, fatMat(color));
            l.computeLineDistances();
            return l;
        }
        function fatSegments(pairs, color) {
            const g = new THREE.LineSegmentsGeometry();
            g.setPositions(flat(pairs));
            return new THREE.LineSegments2(g, fatMat(color));
        }
        function dashed(pts, color, d) {
            const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineDashedMaterial({ color, dashSize: d, gapSize: d }));
            l.computeLineDistances();
            return l;
        }

        function bounds() {
            let a0 = Infinity, a1 = -Infinity, c0 = Infinity, c1 = -Infinity;
            for (const s of S || []) { a0 = Math.min(a0, s.a); a1 = Math.max(a1, s.a); c0 = Math.min(c0, s.c); c1 = Math.max(c1, s.c); }
            if (!S) { a0 = -15; a1 = 15; c0 = -6; c1 = 6; }      // the runway alone: 15 km each way
            const half = (frame0.length_m || 2500) / 2000;
            return { a0: Math.min(a0, -half), a1: Math.max(a1, half), c0: Math.min(c0, -1), c1: Math.max(c1, 1) };
        }

        let groundBox = null;     // what the ground was built for, with room (a live track grows)
        function buildGround() {
            buildCoverage();
            dispose(groundG);
            groundMats = [];
            const b = bounds(), half = (frame0.length_m || 2500) / 2000;
            groundBox = { a0: b.a0 - 5, a1: b.a1 + 5, c0: b.c0 - 5, c1: b.c1 + 5 };
            const size = Math.ceil(Math.max(b.a1 - b.a0, b.c1 - b.c0) / 2 + 6) * 2;
            const grid = new THREE.GridHelper(size, size / 2, new THREE.Color(COL.grid), new THREE.Color(COL.grid2));
            grid.position.set(Math.round((b.a0 + b.a1) / 2), 0.001, Math.round((b.c0 + b.c1) / 2));
            if (mapInfo) {
                grid.material.transparent = true;
                grid.material.opacity = 0.35;
                mapInfo.layers.forEach((l, i) => groundG.add(mapPlane(frame0, mapInfo.arp, l, i - mapInfo.layers.length)));
            }
            groundG.add(grid);
            // a movement's own runway with its labels; on the live sky and
            // the ground alone, the airport's runways of buildAirport only
            const ownRwy = frame0.rwy && recs && recs[0].kind !== 'fly' ? frame0.rwy : null;
            const ownReal = buildAirport(ownRwy);
            if (!ownRwy) return;
            // the runway as it is where the map knows it (one plane each), else one at the group's centre
            for (const q of ownReal.length ? ownReal : [[-half, 0, half, 0]]) {
                const len = Math.hypot(q[2] - q[0], q[3] - q[1]);
                const rw = new THREE.Mesh(new THREE.PlaneGeometry(len, ownReal.length ? OWN_RWY_KM : 0.16), new THREE.MeshBasicMaterial({ color: COL.runway }));
                rw.rotation.x = -Math.PI / 2;
                const g = new THREE.Group();
                g.add(rw);
                g.position.set((q[0] + q[2]) / 2, 0.003, (q[1] + q[3]) / 2);
                g.rotation.y = Math.atan2(-(q[3] - q[1]), q[2] - q[0]);
                groundG.add(g);
            }
            const far = Math.max(10, Math.ceil(Math.max(-b.a0, b.a1)));
            const ext = Math.min(far, RWY_TICKS_KM);
            groundG.add(dashed([new THREE.Vector3(-ext, 0.004, 0), new THREE.Vector3(-half, 0.004, 0)], COL.faint, 0.4));
            groundG.add(dashed([new THREE.Vector3(half, 0.004, 0), new THREE.Vector3(ext, 0.004, 0)], COL.faint, 0.4));
            const l1 = label(`RWY ${frame0.rwy}`, COL.fg, 17);
            l1.position.set(-half, 0.4, -1.1);
            groundG.add(l1);
            const l2 = label(oppositeEnd(frame0.rwy), COL.dim, 15);
            l2.position.set(half, 0.35, -0.6);
            groundG.add(l2);
            for (let k = 5; k <= ext; k += 5) {
                if (-half - k >= b.a0 - 1) { const s = label(`${k} km`, COL.dim, 13); s.position.set(-half - k, 0.25, -0.9); groundG.add(s); }
                if (half + k <= b.a1 + 1) { const s = label(`${k} km`, COL.dim, 13); s.position.set(half + k, 0.25, -0.9); groundG.add(s); }
            }
        }

        // The airport on the ground (airportLines), the record's own runway
        // left to the lines above; lines keep their pixel width at any scale,
        // so the airport is found on the widest map too
        // With the map's own runways (AIRPORTS' list) the runways are drawn
        // as they are (RJFF: 16L/34R and 16R/34L, judged as one, 16/34), the
        // extended centrelines still the groups'. Returns the real runways of
        // skip's group, as [a1, c1, a2, c2], for the movement's own drawing.
        function buildAirport(skip) {
            apLabel = null;
            buildAirports(true);
            const ap = o.airport;
            if (!ap) return [];
            const L = airportLines(ap.runways, frame0, skip);
            const apl = mapInfo && mapInfo.airports;
            const home = apl ? apl.list.find(e => e.icao === ap.icao) : null;
            const own = home && home.rwy.length ? home.rwy : null;
            const skipGroup = skip && Array.isArray(ap.runways) ? ap.runways.find(r => r && Array.isArray(r.ends) && r.ends.includes(skip)) : null;
            const ownOf = r => !!skipGroup && inGroup(r[0], skipGroup.ends);
            const v3 = (a, c, h) => new THREE.Vector3(a, h, c);
            // fat lines of px screen pixels; dash: dashes and gaps this long (km)
            const lines = (segs, color, h, px, dash) => {
                if (!segs.length) return;
                const pts = [];
                for (const q of segs) pts.push(v3(q[0], q[1], h), v3(q[2], q[3], h));
                const g = new THREE.LineSegmentsGeometry();
                g.setPositions(flat(pts));
                const m = fatMat(color, px, groundMats);
                if (dash) Object.assign(m, { dashed: true, dashSize: dash, gapSize: dash });
                const l = new THREE.LineSegments2(g, m);
                if (dash) l.computeLineDistances();
                groundG.add(l);
            };
            lines(own ? own.filter(r => !ownOf(r)).map(r => runwaySeg(r, frame0)) : L.rwy, COL.runway, 0.005, AIRPORT_RWY_PX);
            lines(L.ext, COL.faint, 0.004, AIRPORT_EXT_PX, 0.4);
            lines(L.ticks, COL.faint, 0.004, AIRPORT_EXT_PX);
            airportLabel();
            return own ? own.filter(ownOf).map(r => runwaySeg(r, frame0)) : [];
        }
        // AIRPORTS: the other airports of the map's list, in aptG: their
        // runways (fat lines, thin and dim), a dot for one without, and the
        // code, ICAO or IATA as the page's button says. Only for looking.
        let aptOn = false, aptKey = '';
        try { aptOn = off ? off.airportsOn === true : root.localStorage.getItem(APT_KEY) === 'on'; } catch (e) { /* off */ }
        const aptBtn = $('.t3-airports');
        aptBtn.setAttribute('aria-pressed', String(aptOn));
        aptBtn.onclick = () => {
            aptOn = !aptOn;
            aptBtn.setAttribute('aria-pressed', String(aptOn));
            try { root.localStorage.setItem(APT_KEY, aptOn ? 'on' : 'off'); } catch (e) { /* not kept */ }
            buildAirports();
        };
        function buildAirports(force) {
            const apl = mapInfo && mapInfo.airports;
            const iata = !!(apRoutes && apRoutes.codes() === 'iata');
            const key = aptOn && apl && frame0 ? `${iata}` : '';
            if (!force && key === aptKey) return;
            aptKey = key;
            dispose(aptG);
            if (!key) return;
            const homeCode = (o.airport && o.airport.icao) || apl.home;
            const segs = [], dots = [];
            for (const e of apl.list) {
                if (e.icao === homeCode) continue;
                const [a, c] = reframe(0, 0, { center: e.pos, true_track: 0 }, frame0);
                if (e.rwy.length) for (const r of e.rwy) segs.push(runwaySeg(r, frame0));
                else dots.push(a, 0.006, c);
                const sp = label(iata && e.iata ? e.iata : e.icao, COL.runway, APT_LABEL_PX);
                sp.center.set(-0.08, 0.5);          // beside the dot or the runways, not on them
                sp.position.set(a, 0.4, c);
                aptG.add(sp);
            }
            if (segs.length) {
                const pts = [];
                for (const q of segs) pts.push(q[0], 0.005, q[1], q[2], 0.005, q[3]);
                const g = new THREE.LineSegmentsGeometry();
                g.setPositions(pts);
                aptG.add(new THREE.LineSegments2(g, fatMat(COL.dim, APT_RWY_PX, groundMats)));
            }
            if (dots.length) {
                const g = new THREE.BufferGeometry();
                g.setAttribute('position', new THREE.Float32BufferAttribute(dots, 3));
                aptG.add(new THREE.Points(g, new THREE.PointsMaterial({ size: APT_DOT_PX, sizeAttenuation: false, color: new THREE.Color(COL.dim) })));
            }
        }
        // the airport's code at its reference point, ICAO or IATA as the
        // page's ICAO / IATA button says (the IATA code from the routes'
        // airports; the ICAO code without them)
        let apLabel = null;          // { text, sp } in groundG
        let apRoutes = null;         // rt below, once made (the ground can be built before)
        function airportCode() {
            const icao = o.airport && typeof o.airport.icao === 'string' ? o.airport.icao.slice(0, 8) : '';
            return icao && apRoutes && apRoutes.ready() ? apRoutes.text([icao]) : icao;
        }
        function airportLabel() {
            const text = airportCode(), arp = liveArp(o.arp, mapInfo, cov);
            // TOUR's AIRPORT mode goes by the airport's code (ICAO or IATA, as the routes)
            el.querySelectorAll('.t3-toursel option[value^="airport"]').forEach(opt => {
                opt.textContent = tourLabel(+opt.value.slice(7), text);
                opt.hidden = !text || !arp || !(o.airport && Array.isArray(o.airport.runways));
            });
            // FIXED picks the airport's flights too
            $('.t3-toursel option[value="fixed"]').hidden = !text || !arp || !(o.airport && Array.isArray(o.airport.runways));
            if (apLabel && apLabel.text === text) return;
            if (apLabel) { groundG.remove(apLabel.sp); apLabel.sp.material.map.dispose(); apLabel.sp.material.dispose(); apLabel = null; }
            if (!text || !arp || !frame0) return;
            const [a, c] = reframe(0, 0, { center: arp, true_track: 0 }, frame0);
            const sp = label(text, COL.runway, AIRPORT_LABEL_PX);
            sp.position.set(a, 0.6, c);
            groundG.add(sp);
            apLabel = { text, sp };
        }

        // The ground map: north-up images of 2 half_km around the airport's
        // reference point (widest first, each finer one drawn over it),
        // turned into the runway frame (north is at true_track degrees left
        // of "along").
        let mapInfo = null;
        function mapPlane(frame, arp, layer, order) {
            const side = 2 * layer.half_km;
            const [a, c] = reframe(0, 0, { center: arp, true_track: 0 }, frame);
            const plane = new THREE.Mesh(new THREE.PlaneGeometry(side, side),
                new THREE.MeshBasicMaterial({ map: layer.tex, depthWrite: false }));
            plane.rotation.x = -Math.PI / 2;
            plane.renderOrder = order;
            const g = new THREE.Group();
            g.add(plane);
            g.position.set(a, 0, c);
            g.rotation.y = (frame.true_track - 90) * Math.PI / 180;
            return g;
        }
        function loadTexture(href) {
            return new Promise((ok, fail) => new THREE.TextureLoader().load(href, ok, undefined, fail));
        }
        // what SAVE puts in the file: the map with its images' URLs, coverage.json
        let mapSrc = null, covDoc = null;
        async function loadMap(url) {
            try {
                let meta = url, base = new URL(location.href);
                if (typeof url === 'string') {
                    const res = await fetch(url, { cache: 'no-cache' });
                    meta = res.ok ? await res.json() : null;
                    base = new URL(url, location.href);
                }
                if (!meta || !Array.isArray(meta.arp) || !isNum(meta.arp[0]) || !isNum(meta.arp[1])
                    || !Array.isArray(meta.layers)) return;
                const layers = [], src = [];
                for (const l of meta.layers.slice(0, 4)) {
                    if (!l || !isNum(l.half_km) || l.half_km <= 0 || l.half_km > 1000 || typeof l.image !== 'string') continue;
                    const href = new URL(l.image, base).href;
                    if (off && !href.startsWith('data:image/')) continue;
                    const tex = await loadTexture(href);
                    src.push({ half_km: l.half_km, image: href });
                    tex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
                    // shared by the planes: kept when the ground is rebuilt
                    tex.userData.keep = true;
                    layers.push({ half_km: l.half_km, tex });
                }
                if (!layers.length) return;
                layers.sort((x, y) => y.half_km - x.half_km);
                const apts = mapAirports(meta);
                mapInfo = { arp: meta.arp, layers, airports: apts };
                mapSrc = { arp: meta.arp, attribution: typeof meta.attribution === 'string' ? meta.attribution.slice(0, 80) : '', layers: src, airports: apts };
                aptBtn.hidden = !apts;
                const attr = $('.t3-attr');
                attr.textContent = typeof meta.attribution === 'string' ? meta.attribution.slice(0, 80) : '';
                attr.hidden = !attr.textContent;
                if (frame0) buildGround();
            } catch (e) { /* no map: the grid only */ }
        }

        // Coverage cells: boxes in a north-up group at the reference point,
        // turned into the runway frame like the map; heights as the track's.
        let cov = null, covOn = false, covMax = COV_HEIGHTS[COV_HEIGHTS.length - 1], covAt = 0;
        const covBox = $('.t3-covbox'), covSel = $('.t3-covsel');
        // the height last picked (this browser) or a saved file's
        {
            let m = null;
            if (off) m = off.coverageMax;
            else { try { m = +root.localStorage.getItem(COV_MAX_KEY); } catch (e) { m = null; } }
            if (COV_HEIGHTS.includes(m)) covMax = m;
        }
        function buildCoverage() {
            dispose(covG);
            if (!cov || !covOn || !frame0) return;
            const [a, c] = reframe(0, 0, { center: cov.arp, true_track: 0 }, frame0);
            covG.position.set(a, 0, c);
            covG.rotation.y = (frame0.true_track - 90) * Math.PI / 180;
            const boxes = coverageBoxes(cov, covMax);
            const hKm = cov.cellFt * FT_KM * exag, side = cov.cellKm * 0.94;
            const m = new THREE.Matrix4();
            COV_LEVELS.forEach((_, level) => {
                const sel = boxes.filter(b => b.level === level);
                if (!sel.length) return;
                const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(side, hKm * 0.94, side),
                    new THREE.MeshBasicMaterial({ color: COL.cov, transparent: true,
                        opacity: 0.1 + 0.12 * level, depthWrite: false }), sel.length);
                sel.forEach((b, n) => {
                    m.makeTranslation((b.i + 0.5) * cov.cellKm, (b.k + 0.5) * hKm, -(b.j + 0.5) * cov.cellKm);
                    mesh.setMatrixAt(n, m);
                });
                mesh.renderOrder = 1 + level;
                covG.add(mesh);
            });
        }
        async function loadCoverage() {
            if (!o.coverage || Date.now() - covAt < 10 * 60 * 1000) return;
            covAt = Date.now();
            try {
                if (typeof o.coverage === 'string') {
                    const res = await fetch(o.coverage, { cache: 'no-cache' });
                    covDoc = res.ok ? await res.json() : null;
                } else covDoc = o.coverage;
                cov = parseCoverage(covDoc);
            } catch (e) { cov = null; }
            if (!cov) covDoc = null;
            covBox.hidden = !cov;
            if (cov) covBox.title = cov.note ? `Gaps in the saved ADS-B tracks: ${cov.note}`
                : `Gaps in the saved ADS-B tracks: ${cov.nDays} day(s) of saved tracks`
                + (cov.days ? ` (${cov.days[0]} – ${cov.days[1]} UTC)` : '');
            if (!cov) setCoverage(false);
            else if (off && off.coverageOn === true && !covOn) setCoverage(true);
            else if (!off && !covOn && covRemembered()) setCoverage(true);
            else buildCoverage();
        }
        // COVERAGE on or off, as last set (this browser; not in a saved file)
        function covRemembered() {
            try { return root.localStorage.getItem(COV_KEY) === 'on'; } catch (e) { return false; }
        }
        function setCoverage(on) {
            covOn = on && !!cov;
            covSel.value = covOn ? String(covMax) : 'off';
            covBox.classList.toggle('t3-on', covOn);        // lit while on, as TOUR
            buildCoverage();
            renderLegend();
        }
        // one list: OFF, or the height the cells are shown below (ALL: every one)
        covSel.onchange = () => {
            if (covSel.value !== 'off') covMax = +covSel.value;
            setCoverage(covSel.value !== 'off');
            covSel.blur();
            if (!off) {
                try {
                    root.localStorage.setItem(COV_KEY, covOn ? 'on' : 'off');
                    root.localStorage.setItem(COV_MAX_KEY, String(covMax));
                } catch (e) { /* not kept */ }
            }
        };

        function buildTrack() {
            dispose(trackG);
            pickTracks = [];
            lineMats = [];
            for (const r of RUNS) {
                const pts = [];
                for (let i = r.i0; i <= r.i1; i++) pts.push(P(S[i]));
                if (r.gap) { trackG.add(dashed(pts, COL.gap, 0.1)); continue; }
                if (r.mlat) {
                    // dashed: every other piece between points
                    const pairs = [];
                    for (let i = r.i0; i < r.i1; i += 2) pairs.push(P(S[i]), P(S[i + 1]));
                    const m = fatSegments(pairs, mlatColor(r));
                    trackG.add(m);
                    pickTracks.push(m);
                    continue;
                }
                const m = fatLine(pts, COL[r.phase]);
                trackG.add(m);
                pickTracks.push(m);
            }
            const curtain = [], shadow = [];
            let last = -Infinity;
            for (const s of S) {
                if (s.t - last >= 15 && s.h > 30) { const p = P(s); curtain.push(p.x, p.y, p.z, p.x, 0.005, p.z); last = s.t; }
                shadow.push(new THREE.Vector3(s.a, 0.006, s.c));
            }
            const cg = new THREE.BufferGeometry();
            cg.setAttribute('position', new THREE.Float32BufferAttribute(curtain, 3));
            trackG.add(new THREE.LineSegments(cg, new THREE.LineBasicMaterial({ color: COL.dim, transparent: true, opacity: 0.16 })));
            trackG.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(shadow),
                new THREE.LineBasicMaterial({ color: COL.faint, transparent: true, opacity: 0.45 })));
            buildMarks();
            buildSel();
            placeAircraft();
        }

        // MLAT dashes: the live part of a live record lighter, so the seam shows
        function mlatColor(r) {
            return r.phase === 'live' ? COL.mlatlive : COL.mlat;
        }
        function rowColor(key) {
            const r = rows.find(x => x.key === key);
            return r ? r.color : COL.event;
        }
        // an item's colour: the movement's own events by what they are (an
        // arrival blue, a departure green, a go-around amber, the rest white),
        // other rows by their row
        const EVENT_COL = { ARR: 'app', DEP: 'dep', 'G/A': 'ga' };
        function itemColor(it) {
            return it.row === 'event' ? COL[EVENT_COL[it.tag] || 'fg'] : rowColor(it.row);
        }
        function buildMarks() {
            dispose(markG);
            pickMarks = [];
            if (!S) return;
            for (const it of items) {
                if (show[it.row] === false || spanSide(it, T0(), T1())) continue;
                const p = P(sampleAt(S, it.t)), col = itemColor(it);
                const geo = it.row === 'event' ? new THREE.OctahedronGeometry(0.14) : new THREE.SphereGeometry(0.09, 14, 10);
                const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: col }));
                m.position.copy(p);
                markG.add(m);
                const hit = new THREE.Mesh(new THREE.SphereGeometry(0.32, 8, 6), new THREE.MeshBasicMaterial());
                hit.visible = false;
                hit.position.copy(p);
                hit.userData.item = it;
                markG.add(hit);
                pickMarks.push(hit);
            }
        }
        function buildSel() {
            dispose(selG);
            if (!sel || !S) return;
            const p = P(sampleAt(S, sel.t)), col = itemColor(sel);
            const ball = new THREE.Mesh(new THREE.SphereGeometry(0.2, 18, 12), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.35, depthWrite: false }));
            ball.position.copy(p);
            selG.add(ball);
            selG.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([p, new THREE.Vector3(p.x, 0.006, p.z)]), new THREE.LineBasicMaterial({ color: col })));
            const lb = label(`${clock(sel.t, o.timeZone)} ${sel.tag}`, col, 15);
            lb.position.set(p.x, p.y + 0.5, p.z);
            selG.add(lb);
        }
        function placeAircraft() {
            if (!S) { labelMain(null); return; }
            const s = sampleAt(S, cur), p = P(s);
            ac.position.copy(p);
            ac.rotation.y = -s.hd;
            const vs = s.vs !== null ? s.vs : (s.vsEst || 0);
            ac.rotation.z = Math.atan2(vs / 60 * 0.3048 * exag, (s.gs || 140) * 0.514444 + 1);
            const pa = acDrop.geometry.attributes.position;
            pa.setXYZ(0, p.x, p.y, p.z);
            pa.setXYZ(1, p.x, 0.006, p.z);
            pa.needsUpdate = true;
            acDot.position.set(p.x, 0.007, p.z);
            labelMain(s, p);
        }

        // camera
        let anim = null;
        // fly to pos looking at tgt; zoom: the orthographic camera's at the end;
        // done: called on arrival
        function flyCam(pos, tgt, ms, zoom, done) {
            anim = { p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: tgt, s: performance.now(), d: ms || 650,
                z0: camera.zoom, z1: camera.isOrthographicCamera && zoom ? zoom : null, done: done || null };
        }
        // the visible height (km) at the target, for the other camera
        const seenHeight = () => (camera.isOrthographicCamera ? (camera.top - camera.bottom) / camera.zoom
            : 2 * Math.tan(persp.fov * Math.PI / 360) * camera.position.distanceTo(controls.target));
        function useCamera(cam) {
            if (cam === camera) return;
            const h = seenHeight();
            if (cam.isOrthographicCamera) {
                cam.position.copy(camera.position);
                cam.zoom = Math.max(controls.minZoom, Math.min(controls.maxZoom, 2 / h));
            } else {
                // back at the distance that shows the same height
                const off = camera.position.clone().sub(controls.target);
                cam.position.copy(controls.target).add(off.setLength(h / (2 * Math.tan(cam.fov * Math.PI / 360))));
            }
            cam.quaternion.copy(camera.quaternion);
            cam.updateProjectionMatrix();
            camera = cam;
            controls.object = cam;
            const top = cam.isOrthographicCamera, m = top ? MAP : ORBIT;
            controls.mouseButtons = Object.assign({}, m.mouse);
            controls.touches = Object.assign({}, m.touch);
            controls.minPolarAngle = 0;
            controls.maxPolarAngle = top ? 0 : Math.PI * 0.495;
            controls.update();
            showCross();
        }
        // 2D's middle: what 3D looks at when switched to
        const cross = $('.t3-cross');
        function showCross() { cross.hidden = !camera.isOrthographicCamera || follow; }
        function views() {
            // 3D and 2D look north (north up on the screen).
            // N / E: north / east in the runway frame.
            const b = bounds(), ca = (b.a0 + b.a1) / 2, cc = (b.c0 + b.c1) / 2;
            const tt = frame0.true_track * Math.PI / 180;
            const N = new THREE.Vector3(Math.cos(tt), 0, -Math.sin(tt)), E = new THREE.Vector3(Math.sin(tt), 0, Math.cos(tt));
            let n0 = Infinity, n1 = -Infinity, e0 = Infinity, e1 = -Infinity;
            for (const [a, c] of [[b.a0, b.c0], [b.a0, b.c1], [b.a1, b.c0], [b.a1, b.c1]]) {
                const n = a * N.x + c * N.z, e = a * E.x + c * E.z;
                n0 = Math.min(n0, n); n1 = Math.max(n1, n); e0 = Math.min(e0, e); e1 = Math.max(e1, e);
            }
            const ns = Math.max(n1 - n0, (e1 - e0) * 1.3, 8);
            const mid = new THREE.Vector3(ca, 0, cc);
            const south = (k) => mid.clone().addScaledVector(N, -ns * k);
            return {
                '3d': [south(0.85).setY(ns * 0.45), mid.clone().setY(0.5)],
                '2d': [south(0.002).setY(ns * 1.1), mid.clone()],
            };
        }
        // 3D and 2D each keep their own scale: 3D the camera's offset from
        // what it looks at, 2D the height it sees and its turn; what is
        // looked at is shared. Not while flying (the last kept stays).
        let view = '3d';
        const kept = { '3d': null, '2d': null };
        function keepView() {
            if (anim) return;
            const off = camera.position.clone().sub(controls.target);
            kept[view] = view === '2d' ? { h: seenHeight(), az: Math.atan2(off.x, off.z) } : { off };
        }
        // the kept view of name around the present target ([pos, tgt]), or null
        function keptView(name) {
            const k = kept[name], t = controls.target.clone();
            if (!k) return null;
            if (name === '3d') return [t.clone().add(k.off), t];
            // straight above, a hair off towards az so the turn is kept
            const d = k.h / (2 * Math.tan(persp.fov * Math.PI / 360));
            const off = new THREE.Vector3(Math.sin(k.az) * 0.002, 1, Math.cos(k.az) * 0.002).setLength(d);
            return [t.clone().add(off), t];
        }
        // 2D: the perspective camera flies over, then the orthographic one
        // takes over showing the same; 3D starts from the perspective one
        // showing what 2D showed. The view's own button
        // again (or instant: a new track, the ground changed) starts it afresh.
        function setView(name, instant) {
            // one key names the view in use (3D or 2D) and switches it
            const vb = el.querySelector('.t3-viewbtn');
            if (vb) vb.textContent = name.toUpperCase();
            if (instant) { kept['3d'] = kept['2d'] = null; }
            else if (name !== view) keepView();
            const v = (name !== view && !instant && keptView(name)) || views()[name];
            view = name;
            const zoom = 2 / (2 * Math.tan(persp.fov * Math.PI / 360) * v[0].distanceTo(v[1]));
            if (name !== '2d') useCamera(persp);
            if (instant) {
                if (camera.isOrthographicCamera) camera.zoom = zoom;
                camera.position.copy(v[0]); controls.target.copy(v[1]); anim = null;
                camera.updateProjectionMatrix();
                if (name === '2d') useCamera(ortho);
            } else if (name === '2d' && !camera.isOrthographicCamera) {
                flyCam(v[0], v[1], 0, 0, () => useCamera(ortho));
            } else {
                flyCam(v[0], v[1], 0, zoom);
            }
        }
        function flyTo(t) {
            const p = P(sampleAt(S, t));
            const off = camera.position.clone().sub(controls.target);
            off.setLength(Math.min(off.length(), 14));
            flyCam(p.clone().add(off), p, 600);
        }

        // picking in 3D
        const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
        ray.params.Line2 = { threshold: 6 };    // px around a fat line
        const tip3 = $('.t3-view .t3-tip');
        function cast(ev) {
            const r = renderer.domElement.getBoundingClientRect();
            ndc.set((ev.clientX - r.left) / r.width * 2 - 1, -(ev.clientY - r.top) / r.height * 2 + 1);
            ray.setFromCamera(ndc, camera);
            const hm = ray.intersectObjects(pickMarks, false);
            if (hm.length) return { item: hm[0].object.userData.item };
            const ht = ray.intersectObjects(pickTracks, false);
            if (!ht.length) {
                // the other aircraft: by their heads only (their lines stay a
                // while after the aircraft is gone), within 6 px on the screen;
                // a distance in km would grow huge near the eye (the cockpit)
                if (!pickHeads) return null;
                const at = pickHeads.geometry.attributes.position, v = new THREE.Vector3();
                const px = ev.clientX - r.left, py = ev.clientY - r.top;
                let best = -1, bd = 6 * 6;
                for (let i = 0; i < at.count; i++) {
                    v.fromBufferAttribute(at, i).applyMatrix4(pickHeads.matrixWorld).project(camera);
                    if (v.z < -1 || v.z > 1) continue;             // behind the eye or past the far plane
                    const dx = (v.x + 1) / 2 * r.width - px, dy = (1 - v.y) / 2 * r.height - py;
                    if (dx * dx + dy * dy <= bd) { bd = dx * dx + dy * dy; best = i; }
                }
                const tr = best < 0 ? null : trailsOf().get(pickHeads.userData.hexes[best]);
                return tr ? { other: tr } : null;
            }
            const q = ht[0].point;
            let best = 0, bd = Infinity;
            S.forEach((s, i) => { const d = P(s).distanceToSquared(q); if (d < bd) { bd = d; best = i; } });
            return { t: S[best].t };
        }
        let down = null;
        renderer.domElement.addEventListener('pointerdown', e => { down = { x: e.clientX, y: e.clientY }; });
        renderer.domElement.addEventListener('pointerup', e => {
            if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 5 && (S || pickHeads)) {
                const h = cast(e);
                if (h && h.other) openLive({ hex: h.other.hex, flight: h.other.flight });
                else if (h && h.item) select(h.item, false);
                else if (h) setT(h.t);
            }
            down = null;
        });
        renderer.domElement.addEventListener('pointermove', e => {
            if (e.buttons || (!S && !pickHeads)) { tip3.hidden = true; return; }
            const h = cast(e);
            renderer.domElement.style.cursor = h ? 'pointer' : '';
            if (!h) { tip3.hidden = true; return; }
            if (h.other) {
                const q = h.other.tip || h.other.p[h.other.p.length - 1];
                tip3.innerHTML = `<time>${clock(q[0], o.timeZone)}</time>${esc((h.other.flight || h.other.hex.toUpperCase()) + routeText(h.other.flight, h.other.pos))} · ` +
                    `${fmtN(q[3])} ft · ${q[6] ? 'MLAT' : 'ADS-B'} · click: show live`;
            } else {
                const s = sampleAt(S, h.item ? h.item.t : h.t);
                tip3.innerHTML = `<time>${clock(s.t, o.timeZone)}</time>` +
                    (h.item ? esc(h.item.title) : `${fmtN(s.h)} ft · ${s.mlat ? 'MLAT' : 'ADS-B'}`);
            }
            const r = gl.getBoundingClientRect();
            tip3.style.left = Math.min(e.clientX - r.left + 12, r.width - 220) + 'px';
            tip3.style.top = (e.clientY - r.top + 14) + 'px';
            tip3.hidden = false;
        });
        renderer.domElement.addEventListener('pointerleave', () => { tip3.hidden = true; });

        // strip
        const cv = $('.t3-canvas'), cx = cv.getContext('2d'), tip2 = $('.t3-tip2');
        const GL = 66, GR = 12;
        let SW = 0, SH = 0, ROWY = {};
        const T0 = () => S[0].t, T1 = () => S[S.length - 1].t;
        const X = t => GL + (t - T0()) / Math.max(1, T1() - T0()) * (SW - GL - GR);
        const TX = x => clamp(T0() + (x - GL) / (SW - GL - GR) * (T1() - T0()), T0(), T1());
        function layout() {
            const list = [{ key: 'alt', h: 104, label: 'HGT ft' }, { key: 'src', h: 10, label: 'SRC' }, { key: 'event', h: 18, label: 'EVENT', color: COL.event }]
                .concat(rows.filter(r => r.key !== 'event').map(r => ({ key: r.key, h: 18, label: r.label, color: r.color })));
            let y = 8;
            ROWY = {};
            for (const r of list) { r.y = y; ROWY[r.key] = r; y += r.h + 6; }
            return { list, height: y + 18 };
        }
        function drawStrip() {
            if (!SW || !S) { cx.clearRect(0, 0, cv.width, cv.height); return; }
            const L = layout(), dpr = root.devicePixelRatio || 1;
            cx.setTransform(dpr, 0, 0, dpr, 0, 0);
            cx.clearRect(0, 0, SW, SH);
            cx.font = `600 10px ${css('--t3-mono')}`;
            cx.textBaseline = 'middle';
            const axisY = SH - 9, span = T1() - T0();
            const step = span > 3600 ? 600 : span > 1500 ? 300 : 60;
            for (let s = Math.ceil(T0() / 60) * 60; s <= T1(); s += 60) {
                const x = X(s);
                cx.strokeStyle = COL.grid2;
                cx.lineWidth = 1;
                cx.beginPath(); cx.moveTo(x, 6); cx.lineTo(x, axisY - 8); cx.stroke();
                if (s % step === 0 || (step === 60 && s % 120 === 0)) {
                    cx.fillStyle = COL.faint; cx.textAlign = 'center';
                    cx.fillText(clock(s, o.timeZone, false), x, axisY);
                }
            }
            cx.textAlign = 'left';
            for (const r of L.list) {
                cx.fillStyle = r.color || COL.dim;
                cx.fillText(r.label, 0, r.y + Math.min(r.h, 18) / 2);
                if (r.key !== 'alt') { cx.strokeStyle = COL.grid2; cx.beginPath(); cx.moveTo(GL, r.y + r.h / 2); cx.lineTo(SW - GR, r.y + r.h / 2); cx.stroke(); }
            }
            const ra = ROWY.alt;
            let top = 1000;
            for (const s of S) top = Math.max(top, s.h, s.mcp || 0);
            top = Math.ceil(top / 1000) * 1000;
            const ay = h => ra.y + ra.h - clamp(h, 0, top) / top * ra.h;
            cx.textAlign = 'right';
            const gstep = top > 20000 ? 10000 : top > 8000 ? 4000 : top > 4000 ? 2000 : 1000;     // about 5 lines at most
            for (let h = 0; h <= top; h += gstep) {
                cx.strokeStyle = COL.grid; cx.beginPath(); cx.moveTo(GL, ay(h)); cx.lineTo(SW - GR, ay(h)); cx.stroke();
                cx.fillStyle = COL.faint; cx.fillText(h ? `${h / 1000}k` : '0', GL - 4, ay(h));
            }
            cx.textAlign = 'left';
            // selected altitude
            cx.strokeStyle = COL.mcp; cx.setLineDash([2, 3]); cx.lineWidth = 1; cx.beginPath();
            let pen = false;
            for (const s of S) { if (s.mcp === null) { pen = false; continue; } const x = X(s.t), y = ay(s.mcp); pen ? cx.lineTo(x, y) : cx.moveTo(x, y); pen = true; }
            cx.stroke();
            for (const r of RUNS) {
                cx.setLineDash(r.gap ? [2, 3] : r.mlat ? [5, 3] : []);
                cx.strokeStyle = r.gap ? COL.gap : r.mlat ? mlatColor(r) : COL[r.phase];
                cx.lineWidth = 2;
                cx.beginPath();
                for (let i = r.i0; i <= r.i1; i++) { const x = X(S[i].t), y = ay(S[i].h); i === r.i0 ? cx.moveTo(x, y) : cx.lineTo(x, y); }
                cx.stroke();
            }
            cx.setLineDash([]);
            const rs = ROWY.src;
            for (const r of RUNS) {
                const x0 = X(S[r.i0].t), w = Math.max(1, X(S[r.i1].t) - x0);
                cx.fillStyle = r.gap ? COL.gap : r.mlat ? mlatColor(r) : COL.fg;
                cx.globalAlpha = r.gap ? 0.5 : r.mlat ? 0.9 : 0.35;
                cx.fillRect(x0, rs.y, w, rs.h);
            }
            cx.globalAlpha = 1;
            const tags = [];       // [x0, x1, line] of the event tags drawn
            for (const it of items) {
                const r = ROWY[it.row];
                if (!r || show[it.row] === false || spanSide(it, T0(), T1())) continue;
                const x = X(it.t), y = r.y + r.h / 2;
                cx.fillStyle = itemColor(it);
                if (it.dur) cx.fillRect(x, y - 5, Math.max(3, X(it.t + it.dur) - x), 10);
                else if (it.row === 'event') { cx.beginPath(); cx.moveTo(x, y - 6); cx.lineTo(x + 5, y); cx.lineTo(x, y + 6); cx.lineTo(x - 5, y); cx.closePath(); cx.fill(); }
                else { cx.beginPath(); cx.arc(x, y, 4.5, 0, Math.PI * 2); cx.fill(); }
                if (it.row === 'event') {
                    cx.strokeStyle = itemColor(it); cx.globalAlpha = 0.5; cx.setLineDash([3, 3]);
                    cx.beginPath(); cx.moveTo(x, ra.y); cx.lineTo(x, ra.y + ra.h); cx.stroke();
                    cx.setLineDash([]); cx.globalAlpha = 1;
                    // the tag right of its line, or left of it near the right edge
                    // (one line lower when it would overlap a tag already drawn)
                    const tw = cx.measureText(it.tag).width, tx = x + 3 + tw > SW - GR ? x - 3 - tw : x + 3;
                    let line = 0;
                    while (line < 3 && tags.some(g => g[2] === line && tx < g[1] + 4 && tx + tw + 4 > g[0])) line++;
                    tags.push([tx, tx + tw, line]);
                    cx.fillStyle = itemColor(it); cx.fillText(it.tag, tx, ra.y + 6 + line * 11);
                }
                if (sel === it) {
                    cx.strokeStyle = COL.cursor; cx.lineWidth = 1.5;
                    cx.beginPath(); cx.arc(x + (it.dur ? (X(it.t + it.dur) - x) / 2 : 0), y, 9, 0, Math.PI * 2); cx.stroke();
                }
            }
            const xc = X(cur), s = sampleAt(S, cur);
            cx.strokeStyle = COL.cursor; cx.lineWidth = 1.5;
            cx.beginPath(); cx.moveTo(xc, 4); cx.lineTo(xc, axisY - 8); cx.stroke();
            cx.beginPath(); cx.arc(xc, ay(s.h), 3.5, 0, Math.PI * 2); cx.fillStyle = COL.cursor; cx.fill();
            const lbl = clock(cur, o.timeZone), w = cx.measureText(lbl).width + 10, lx = clamp(xc - w / 2, GL, SW - GR - w);
            cx.fillStyle = COL.cursor; cx.fillRect(lx, axisY - 7, w, 14);
            cx.fillStyle = COL.bg; cx.textAlign = 'center'; cx.fillText(lbl, lx + w / 2, axisY);
        }
        function hitStrip(x, y) {
            for (const key of Object.keys(ROWY)) {
                const r = ROWY[key];
                if (key === 'alt' || key === 'src' || show[key] === false || y < r.y - 3 || y > r.y + r.h + 3) continue;
                let best = null, bd = 9;
                for (const it of items) {
                    if (it.row !== key || spanSide(it, T0(), T1())) continue;
                    const x0 = X(it.t), x1 = it.dur ? X(it.t + it.dur) : x0;
                    const d = x < x0 ? x0 - x : x > x1 ? x - x1 : 0;
                    if (d < bd) { bd = d; best = it; }
                }
                return best;
            }
            return null;
        }
        let scrub = false;
        const local = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
        cv.addEventListener('pointerdown', e => {
            if (!S) return;
            const [x, y] = local(e), h = hitStrip(x, y);
            if (h) { select(h, true); return; }
            scrub = true;
            cv.setPointerCapture(e.pointerId);
            setT(TX(x));
        });
        cv.addEventListener('pointermove', e => {
            if (!S) return;
            const [x, y] = local(e);
            if (scrub) { setT(TX(x)); tip2.hidden = true; return; }
            const h = hitStrip(x, y);
            cv.style.cursor = h ? 'pointer' : 'crosshair';
            if (!h) { tip2.hidden = true; return; }
            tip2.innerHTML = `<time>${clock(h.t, o.timeZone)}</time>${esc(h.title)}`;
            const pr = cv.parentElement.getBoundingClientRect(), cr = cv.getBoundingClientRect();
            tip2.style.left = clamp(x + cr.left - pr.left + 10, 0, Math.max(0, pr.width - 260)) + 'px';
            tip2.style.top = (y + cr.top - pr.top - 30) + 'px';
            tip2.hidden = false;
        });
        const endScrub = () => { scrub = false; };
        cv.addEventListener('pointerup', endScrub);
        cv.addEventListener('pointercancel', endScrub);
        cv.addEventListener('pointerleave', () => { tip2.hidden = true; });

        // side panel
        const readout = $('.t3-readout'), detail = $('.t3-detail'), list = $('.t3-list');
        function updateReadout() {
            if (!S) { readout.innerHTML = ''; return; }
            const s = sampleAt(S, cur);
            const vs = s.vs !== null ? s.vs : s.vsEst;
            const cells = [
                ['TIME', clock(cur, o.timeZone)], ['HGT', `${fmtN(s.h)} ft`], ['GS', `${fmtN(s.gs)} kt`],
                ['V/S', vs === null || vs === undefined ? '—' : `${vs > 0 ? '+' : ''}${fmtN(Math.round(vs / 10) * 10)} fpm${vsMarkHtml(vs)}`],
                ['TRK', `${String(Math.round(s.trk) % 360).padStart(3, '0')}°`], ['THR', `${s.thr.toFixed(1)} km`],
                ['PHASE', `<span class="t3-ph-${esc(s.phase)}">${PHASE_NAME[s.phase]}</span>`],
                ['SRC', s.gap ? '<span class="t3-c-gap">NO POS</span>' : s.mlat ? '<span class="t3-c-mlat">MLAT</span>' : 'ADS-B'],
                ['SEL ALT', s.mcp === null ? '—' : `${fmtN(s.mcp + recs[0].elev)} ft`],
            ];
            readout.innerHTML = cells.map(c => `<div><span>${c[0]}</span><b>${c[1]}</b></div>`).join('');
        }
        // TRACKED AIRCRAFT's mark after the V/S (Tracked.MARKS, when the page has tracked.js)
        function vsMarkHtml(vs) {
            const T = root.Tracked, m = T && T.vsMark ? T.vsMark(vs) : null;
            return m ? ` <i class="t3-vs ${m}">${T.MARKS[m]}</i>` : '';
        }
        function moment(t) {
            const s = sampleAt(S, t), vs = s.vs !== null ? s.vs : s.vsEst;
            return `${fmtN(s.h)} ft · THR ${s.thr.toFixed(1)} km · ${fmtN(s.gs)} kt · ` +
                `${vs === null || vs === undefined ? '—' : (vs > 0 ? '+' : '') + fmtN(Math.round(vs / 10) * 10)} fpm · ${s.gap ? 'NO POS' : s.mlat ? 'MLAT' : 'ADS-B'}`;
        }
        function outside(it) {
            const side = spanSide(it, T0(), T1());
            const m = Math.max(1, Math.round((side < 0 ? T0() - (it.t + (it.dur || 0)) : it.t - T1()) / 60));
            return `${m} min ${side < 0 ? 'before the track starts' : 'after the track ends'}`;
        }
        function renderDetail() {
            if (!sel) {
                detail.innerHTML = '';          // empty: hidden (.t3-detail:empty)
                return;
            }
            const near = {};
            for (const it of items) if (it !== sel && Math.abs(it.t - sel.t) <= 60 && show[it.row] !== false) near[it.row] = (near[it.row] || 0) + 1;
            const nearTxt = rows.map(r => `${esc(r.label)} ${near[r.key] || 0}`).join(' · ');
            detail.innerHTML =
                `<div class="t3-head"><span class="t3-tag" style="color:${esc(itemColor(sel))}">${esc(sel.tag)}</span>` +
                `<time>${clock(sel.t, o.timeZone)}${sel.dur ? ' – ' + clock(sel.t + sel.dur, o.timeZone) : ''}</time></div>` +
                `<h3>${esc(sel.title)}</h3>${sel.text ? `<p>${esc(sel.text)}</p>` : ''}` +
                (spanSide(sel, T0(), T1())
                    ? `<div class="t3-moment"><em>OUTSIDE THE TRACK</em>${outside(sel)}</div>`
                    : `<div class="t3-moment"><em>AT THAT MOMENT</em>${moment(sel.t)}</div>`) +
                `<div class="t3-near">±60 s: ${nearTxt}</div>` +
                `<div class="t3-actions">${sel.text ? '<button type="button" class="t3-copy">COPY</button>' : ''}` +
                (sel.action ? `<button type="button" class="t3-act">${esc(sel.action.label)}</button>` : '') +
                (spanSide(sel, T0(), T1()) ? '' : '<button type="button" class="t3-center">SHOW IN 3D</button>') + '</div>';
            const copy = detail.querySelector('.t3-copy');
            if (copy) copy.onclick = () => {
                const done = label => {
                    copy.textContent = label;
                    setTimeout(() => { copy.textContent = 'COPY'; }, 1500);
                };
                toClipboard(copyText(sel, o.timeZone)).then(() => done('COPIED'), () => done('COPY FAILED'));
            };
            const act = detail.querySelector('.t3-act');
            if (act) act.onclick = () => { try { sel.action.run(sel, api); } catch (e) { /* layer's own */ } };
            const center = detail.querySelector('.t3-center');
            if (center) center.onclick = () => flyTo(sel.t);
        }
        // the callsign, route, registration and type (shown in a window of its own)
        const ident = $('.t3-ident');
        let identWas = undefined;
        function renderIdent() {
            const r = recs && recs[0];
            if (!r) { ident.innerHTML = ''; }
            else {
                const legs = rt && r.flight ? rt.get(r.flight) : null;
                const odd = Array.isArray(legs) && rt.mark(rt.check(legs, livePos(r.hex))) === 'odd';
                const home = o.airport && typeof o.airport.icao === 'string' ? o.airport.icao : null;
                // the route as in MOVEMENTS: the home airport white, the other grey, '?' first when it does not fit
                const route = Array.isArray(legs) ? rt.parts(legs, home).map(p => p.home ? `<i class="rt-home">${esc(p.text)}</i>` : esc(p.text)).join('→') : '';
                let inf = null;
                if (o.info && r.hex) { try { inf = o.info(r.hex); } catch (e) { /* the page's */ } }
                const sub = [r.reg || (inf && inf.reg), r.type || (inf && inf.type), String(r.hex || '').toUpperCase()]
                    .filter(Boolean).join(' · ');
                const why = r.kind === 'fly' && inf && inf.why ? inf.why : '';
                ident.innerHTML = `<b>${esc(r.flight || String(r.hex || '').toUpperCase())}</b>${route ? `<span>${odd ? '<i class="rt-odd">?</i> ' : ''}${route}</span>` : ''}`
                    + (sub ? `<small>${esc(sub)}</small>` : '') + (why ? `<small class="t3-catch">🕸️ ${esc(why)}</small>` : '');
            }
            // the page hears what is shown when that changes
            const now = r ? `${r.hex}|${r.kind}|${r.t}` : null;
            if (now !== identWas) { identWas = now; if (o.onShow) { try { o.onShow(r || null); } catch (e) { /* the page's */ } } }
        }
        // the side panel in a window of the page's own, or back here
        const side = $('.t3-side'), main = $('.t3-main');
        function sideTo(host) {
            if (host) host.appendChild(side);
            else if (side.parentNode !== main) main.appendChild(side);
            el.classList.toggle('t3-sideout', !!host);
            resize();
        }
        function renderList() {
            renderIdent();
            list.innerHTML = '';
            items.forEach((it, i) => {
                if (show[it.row] === false) return;
                const li = document.createElement('li');
                li.tabIndex = 0;
                li.dataset.i = i;
                const side = S ? spanSide(it, T0(), T1()) : 0;
                if (side) {
                    li.classList.add('t3-out');
                    li.title = side < 0 ? 'before the track' : 'after the track';
                }
                li.innerHTML = `<time>${clock(it.t, o.timeZone)}</time><span class="t3-tag" style="color:${esc(itemColor(it))}">${esc(it.tag)}</span><span class="t3-t">${side ? `<em>${side < 0 ? 'BEFORE' : 'AFTER'}</em> ` : ''}${esc(it.title)}</span>`;
                li.onclick = () => select(it, true);
                li.onkeydown = ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); select(it, true); } };
                list.appendChild(li);
            });
            updateList();
        }
        let lastNow = -1;
        function updateList() {
            let now = -1;
            items.forEach((it, i) => { if (show[it.row] !== false && it.t <= cur + 0.5) now = i; });
            for (const li of list.children) {
                const i = +li.dataset.i, it = items[i];
                li.classList.toggle('t3-future', it.t > cur + 0.5);
                li.classList.toggle('t3-now', i === now);
                li.classList.toggle('t3-sel', it === sel);
            }
            if (playing && now !== lastNow && now >= 0) {
                const li = list.querySelector(`li[data-i="${now}"]`);
                if (li) li.scrollIntoView({ block: 'nearest' });
            }
            lastNow = now;
        }
        function renderLegend() {
            const sw = (c, t, cls) => `<span><i class="${cls || ''}" style="border-color:${esc(c)}"></i>${esc(t)}</span>`;
            const dot = (c, t, key) => `<button type="button" class="t3-leg" data-row="${esc(key)}" aria-pressed="${show[key] !== false}"><i class="t3-dot" style="background:${esc(c)}"></i>${esc(t)}</button>`;
            const phases = recs ? [...new Set(S.map(s => s.phase))] : [];
            $('.t3-legend').innerHTML = phases.map(p => sw(COL[p], PHASE_NAME[p])).join('') +
                (S && S.some(x => x.mlat && x.phase !== 'live') ? sw(COL.mlat, 'MLAT', 't3-dash') : '') +
                (S && S.some(x => x.mlat && x.phase === 'live') ? sw(COL.mlatlive, 'MLAT LIVE', 't3-dash') : '') + sw(COL.gap, 'NO POS', 't3-dash') + sw(COL.mcp, 'SEL ALT', 't3-dash') +
                (covOn ? sw(COL.cov, `LOST ≥${cov.gapS || 60}s` + (cov.note ? ` · ${cov.note}` : ''), 't3-box') : '') +
                (pickOthers.length ? '<span><i class="t3-grad"></i>OTHERS (HEIGHT)</span>' : '') +
                rows.map(r => dot(r.color, r.label, r.key)).join('');
            $('.t3-legend').querySelectorAll('.t3-leg').forEach(b => {
                b.onclick = () => {
                    const k = b.dataset.row;
                    show[k] = show[k] === false;
                    if (sel && show[sel.row] === false) { sel = null; renderDetail(); }
                    renderLegend(); buildMarks(); buildSel(); renderList(); drawStrip();
                };
            });
        }

        // transport
        const playBtn = $('.t3-play'), speedSel = $('.t3-speed'), clockEl = $('.t3-clock'), note = $('.t3-note');
        function setPlaying(p) {
            playing = p && !!S;
            if (playing && cur >= T1()) cur = T0();
            playBtn.textContent = playing ? '❚❚ PAUSE' : '▶ PLAY';
            updateNote();
        }
        function setSpeed(v) { speed = v; speedSel.value = String(v); }
        playBtn.onclick = () => setPlaying(!playing);
        speedSel.onchange = () => { speed = +speedSel.value; };
        $('.t3-rew').onclick = () => { if (S) setT(T0()); };
        function updateNote() {
            const it = items.find(x => x.dur && show[x.row] !== false && cur >= x.t && cur < x.t + x.dur);
            note.textContent = it ? `${it.tag} ${it.title}` : '';
            note.classList.toggle('t3-on', !!it && playing);
        }
        function setT(t) {
            if (!S) return;
            cur = clamp(t, T0(), T1());
            placeAircraft(); updateReadout(); drawStrip(); updateList(); updateNote();
            const span = T1() - T0(), off = cur - T0();
            const mmss = v => `${Math.floor(v / 60)}:${String(Math.round(v % 60)).padStart(2, '0')}`;
            clockEl.innerHTML = `${clock(cur, o.timeZone)}<small>+${mmss(off)} / ${mmss(span)}</small>`;
        }
        function select(it, fly) {
            sel = it;
            if (spanSide(it, T0(), T1())) fly = false;      // outside the track: listed only
            else setT(it.t);
            renderDetail(); buildSel(); updateList(); drawStrip();
            if (fly && !follow) flyTo(it.t);
        }
        el.querySelector('.t3-viewbtn').onclick = () => { stopTour(); if (frame0) { setFollow(false); setView(view === '2d' ? '3d' : '2d'); } };
        const followBtn = $('.t3-follow');
        // Esc (or SKY: ALL AIRCRAFT in the list) while an aircraft is in front of the live sky
        const canUnpick = () => !!(sky && live);
        function unpick() { stopTour(); if (canUnpick()) openSky(); }
        function setFollow(f) { follow = f; followBtn.setAttribute('aria-pressed', String(f)); if (f) anim = null; showCross(); }
        followBtn.onclick = () => { stopTour(); setFollow(!follow); };
        // TOUR: an aircraft at random, the camera gliding to it (glide: show1
        // keeps the camera's angle and flies over), another every TOUR_S
        const tourBox = $('.t3-tourbox'), tourSel = $('.t3-toursel'), exagSel = $('.t3-exag');
        // tour: { mode: 'sky' | 'airport' | 'fixed', view (airport: 1..AIRPORT_VIEWS), timer, recent: [hex],
        //   watch: hex, lost: s, air: watched one seen in the air, down: s since it touched down,
        //   done: Map hex -> ms followed, seen: Map hex -> ms last in the air,
        //   view 2 and FIXED: kind of the one watched 'arr' | 'dep' | 'sky', since: ms it was picked,
        //   exag0: HEIGHT x before the tour, key: the choice, eye: FIXED's { lat, lon, ft } (ft above the sea) }
        let tour = null, glide = false;
        // kept from one AIRPORT tour to the next (switching views): who was in the air
        const apSeen = new Map();
        let apUse = null;            // view 3: the landing direction in use (a true track), once seen
        function tourPick() {
            return tourChoose(tourCandidates(liveDoc, live ? live.hex : null, tour.recent));
        }
        function tourNext() {
            if (!tour) return;
            clearTimeout(tour.timer);
            const a = tourPick();
            if (!a) { tour.timer = setTimeout(tourNext, 5000); return; }       // none in the air yet
            const hex = a.hex.toLowerCase();
            tour.recent = [hex].concat(tour.recent).slice(0, TOUR_RECENT);
            glide = true;
            openLive({ hex, flight: str(a.flight), reg: str(a.r), type: str(a.t) });
            tour.timer = setTimeout(tourNext, TOUR_S * 1000);
        }
        function startTour(mode) {
            if (tour || !sky) return;
            const ap = /^airport([1-9])$/.exec(mode), fixed = mode === 'fixed';
            tour = { mode: ap ? 'airport' : fixed ? 'fixed' : 'sky', view: ap ? Math.min(+ap[1], AIRPORT_VIEWS) : 0, timer: null, recent: [],
                watch: null, lost: 0, air: false, down: 0, done: new Map(), seen: apSeen, exag0: exag };
            tour.key = ap ? 'airport' + tour.view : tour.mode;
            tourSel.value = tour.key;
            tourBox.classList.add('t3-on');
            if (fixed) {
                // where the camera is, its height above the sea kept whatever HEIGHT x
                if (camera.isOrthographicCamera) setView('3d', true);
                tour.eye = eyeOfCamera();
                persp.near = 0.005;
            }
            setExag(tourExag(tour.key));
            if (fixed) { fillEye(); eyeBox.hidden = !tour.eye; }
            else if (tour.mode === 'sky') tourNext();
            else tourHome();
        }
        function stopTour() {
            glide = false;
            if (!tour) return;
            const t = tour;
            clearTimeout(t.timer);
            tour = null;
            tourSel.value = 'off';
            tourBox.classList.remove('t3-on');
            controls.autoRotate = false;
            if (t.mode === 'fixed') { eyeBox.hidden = true; persp.near = 0.05; persp.fov = 42; persp.updateProjectionMatrix(); }
            if (exag !== t.exag0) setExag(t.exag0);
        }
        tourSel.onchange = () => {
            const mode = tourSel.value;
            stopTour();
            if (mode !== 'off') startTour(mode);
            tourSel.blur();         // picked with the mouse or a finger: no focus ring left on it
        };
        // TOUR's HEIGHT x for a choice: the one last set on it, else TOUR_EXAG
        function tourExag(key) {
            let x = null;
            try { x = +root.localStorage.getItem(TOUR_EXAG_KEY + key); } catch (e) { x = null; }
            return [...exagSel.options].some(op => +op.value === x) ? x : TOUR_EXAG[key] || exag;
        }
        // AIRPORT: back to the airport (letting go of the aircraft shown), at
        // AIRPORT_VIEW_KM and the camera's angle turning round it. FIXED: the
        // aircraft let go of, the camera staying
        async function tourHome() {
            const t = tour;
            if (!t) return;
            t.watch = null;
            if (live || recs) await openSky();
            if (t.mode === 'fixed') return;
            const arp = liveArp(o.arp, mapInfo, cov);
            if (tour !== t || !arp || !frame0) return;
            const [pa, pc] = reframe(0, 0, { center: arp, true_track: 0 }, frame0);
            const p = new THREE.Vector3(pa, 0, pc);
            // from the camera's side, at AIRPORT_TILT_DEG down
            const off = camera.position.clone().sub(controls.target), az = Math.atan2(off.x, off.z), e = AIRPORT_TILT_DEG * Math.PI / 180;
            const d = camera.isOrthographicCamera ? off.length() : AIRPORT_VIEW_KM;
            const pos = p.clone().add(new THREE.Vector3(Math.sin(az) * Math.cos(e), Math.sin(e), Math.cos(az) * Math.cos(e)).multiplyScalar(d));
            setFollow(false);
            flyCam(pos, p, 2500, null, () => { if (tour === t) setFollow(true); });
        }
        // TOUR FIXED: the camera stays at tour.eye and turns (fixedStep)
        const onFixed = () => !!tour && tour.mode === 'fixed' && !!tour.eye;
        // COCKPIT: the eye at the live aircraft (cockpitStep), looking round
        // with a drag (yaw, pitch: deg from the way it flies), a double
        // click back to the front. cockpit: { tourKey, exag0, aim, trk, fpa,
        // yaw, pitch, eye (Vector3 or null), lost (ms first not heard), drag,
        // ride, replay }. replay (a recorded track, not live): { speed0 }, the
        // speed to go back to. ride (RIDE, rideStep): { watch (hex or null), kind, lost,
        // slow (s), done (Map hex -> ms) }: over to the next arrival or
        // departure instead of out; none to ride: waiting, facing the airport
        let cockpit = null;
        // RIDE can start: SKY open, the routes and the airport known
        const canRide = () => !!(sky && rt && o.airport && o.airport.icao && sky.ctx && Array.isArray(sky.ctx.arp));
        // COCKPIT over a recorded track (a saved file, a past movement): one shown, none live
        const canReplay = () => !!(S && recs && !live && !sky);
        const cockBtn = $('.t3-cock');
        function cockShow() {
            const on = !!(cockpit && cockpit.replay), can = on || (!cockpit && canReplay());
            if (cockBtn.hidden === can) cockBtn.hidden = !can;
            if ((cockBtn.getAttribute('aria-pressed') === 'true') !== on) cockBtn.setAttribute('aria-pressed', String(on));
        }
        cockBtn.onclick = () => { if (cockpit) cockpitStop(true); else cockpitStart(); };
        function liveAc(hex) {
            return liveDoc && Array.isArray(liveDoc.aircraft) ? liveDoc.aircraft.find(x => x && x.hex === hex) || null : null;
        }
        function cockpitStart(opt) {
            const ride = !!(opt && opt.ride);
            if (cockpit) return true;
            const replay = !ride && canReplay();
            if (!replay && (!sky || (ride ? !canRide() : !live))) return false;
            const tourKey = tour ? tour.key : null;
            stopTour();
            if (camera.isOrthographicCamera) setView('3d', true);
            cockpit = { tourKey, exag0: exag, aim: null, trk: null, fpa: 0, yaw: 0, pitch: 0, eye: null, lost: null, drag: null,
                ride: ride ? { watch: null, kind: null, since: 0, lost: null, slow: null, done: new Map(), recent: [] } : null,
                replay: replay ? { speed0: speed } : null };
            if (ride) el.classList.add('t3-ride');
            anim = null;
            setExag(1);
            persp.fov = COCKPIT_FOV; persp.near = 0.005; persp.updateProjectionMatrix();
            controls.enabled = false;
            tourSel.disabled = true;
            el.classList.add('t3-cockpit');
            if (replay) { setFollow(false); setSpeed(1); setPlaying(true); }     // from the start when at the end
            cockShow();
            return true;
        }
        // out of the cockpit: behind the aircraft as FOLLOW, TOUR again if it was on;
        // tell: let the page know (lost, Esc, another view)
        function cockpitStop(tell) {
            const c = cockpit;
            if (!c) return;
            cockpit = null;
            el.classList.remove('t3-cockpit', 't3-ride');
            controls.enabled = true;
            tourSel.disabled = false;
            persp.fov = 42; persp.near = 0.05; persp.updateProjectionMatrix();
            if (exag !== c.exag0) setExag(c.exag0);
            if (c.replay) setSpeed(c.replay.speed0);
            cockShow();
            if (S && acG.visible) {
                const hd = ((isNum(c.trk) ? c.trk : 0) - frame0.true_track) * Math.PI / 180;
                const back = new THREE.Vector3(-Math.cos(hd), 0, -Math.sin(hd)).multiplyScalar(4);
                controls.target.copy(ac.position);
                camera.position.copy(ac.position).add(back).add(new THREE.Vector3(0, 1.5, 0));
                setFollow(true);
            }
            if (c.tourKey && sky) startTour(c.tourKey);
            if (tell && o.onCockpit) o.onCockpit(false);
        }
        function cockpitStep(dt) {
            const c = cockpit;
            if (c.replay) { replayStep(c, dt); return; }
            if (c.ride && (!c.ride.watch || !live || live.hex !== c.ride.watch || !S || !recs
                || recs[0].kind !== 'fly' || recs[0].hex !== c.ride.watch)) { rideWait(dt); return; }
            if (!live || !S || !recs || recs[0].kind !== 'fly') return;           // waiting for the aircraft
            if (cur < T1() - 0.5) setT(T1());
            const a = liveAc(live.hex);
            const heard = live.state === 'live' && !!a && isNum(a.seen_pos) && a.seen_pos <= COCKPIT_STALE_S;
            const now = performance.now();
            if (heard) c.lost = null;
            else if (c.lost === null) c.lost = now;
            else if (!c.ride && now - c.lost > COCKPIT_LOST_S * 1000) { cockpitStop(true); return; }
            c.aim = cockpitAim(a, c.aim);
            const want = isNum(c.aim.trk) ? c.aim.trk : sampleAt(S, cur).trk;
            const k = Math.min(1, dt * 1.5);
            c.trk = isNum(c.trk) ? (c.trk + turnTo(c.trk, want) * k + 360) % 360 : want;
            c.fpa += (c.aim.fpa - c.fpa) * k;
            // the eye glides to the aircraft (its positions are never interpolated)
            if (!c.eye || c.eye.distanceTo(ac.position) > 5) c.eye = ac.position.clone();
            else c.eye.lerp(ac.position, 1 - Math.exp(-dt * 6));
            const hd = (c.trk + c.yaw - frame0.true_track) * Math.PI / 180;
            const e = clamp(c.fpa + c.pitch, -85, 85) * Math.PI / 180;
            const dir = new THREE.Vector3(Math.cos(e) * Math.cos(hd), Math.sin(e), Math.cos(e) * Math.sin(hd));
            camera.position.copy(c.eye);
            controls.target.copy(c.eye).add(dir.multiplyScalar(5));
            camera.lookAt(controls.target);
        }
        // COCKPIT over a recorded track: the eye at the aircraft where the
        // replay is (its positions are interpolated: no gliding), facing the
        // way it flies; turned faster as it is played faster
        function replayStep(c, dt) {
            if (live || !S) { cockpitStop(true); return; }          // the page opened one live
            // the way it goes over REPLAY_TRK_S each side: one position off
            // by a little turns a sample's own track (from its neighbours) far
            const s = sampleAt(S, cur), s0 = sampleAt(S, cur - REPLAY_TRK_S), s1 = sampleAt(S, cur + REPLAY_TRK_S);
            const da = s1.a - s0.a, dc = s1.c - s0.c;
            if (Math.hypot(da, dc) > 0.05) s.trk = ((frame0.true_track + Math.atan2(dc, da) * 180 / Math.PI) % 360 + 360) % 360;
            c.aim = replayAim(s, c.aim);
            const want = isNum(c.aim.trk) ? c.aim.trk : 0;
            const k = Math.min(1, dt * 1.5 * Math.max(1, playing ? speed : 1));
            c.trk = isNum(c.trk) ? (c.trk + turnTo(c.trk, want) * k + 360) % 360 : want;
            c.fpa += (c.aim.fpa - c.fpa) * k;
            c.eye = ac.position.clone();
            const hd = (c.trk + c.yaw - frame0.true_track) * Math.PI / 180;
            const e = clamp(c.fpa + c.pitch, -85, 85) * Math.PI / 180;
            const dir = new THREE.Vector3(Math.cos(e) * Math.cos(hd), Math.sin(e), Math.cos(e) * Math.sin(hd));
            camera.position.copy(c.eye);
            controls.target.copy(c.eye).add(dir.multiplyScalar(5));
            camera.lookAt(controls.target);
        }
        // RIDE with none to ride in: the eye stays, turning to the airport
        function rideWait(dt) {
            const c = cockpit;
            if (!c.eye) c.eye = camera.position.clone();
            if (!frame0) return;
            if (!isNum(c.trk)) {            // from where the camera looks
                const v = controls.target.clone().sub(camera.position);
                c.trk = (Math.atan2(v.z, v.x) * 180 / Math.PI + frame0.true_track + 360) % 360;
                c.fpa = clamp(Math.atan2(v.y, Math.hypot(v.x, v.z)) * 180 / Math.PI, -COCKPIT_PITCH_MAX, COCKPIT_PITCH_MAX);
            }
            const arp = liveArp(o.arp, mapInfo, cov);
            if (arp) {
                const [pa, pc] = reframe(0, 0, { center: arp, true_track: 0 }, frame0);
                const dx = pa - c.eye.x, dz = pc - c.eye.z, k = Math.min(1, dt * 0.8);
                const want = (Math.atan2(dz, dx) * 180 / Math.PI + frame0.true_track + 360) % 360;
                c.trk = (c.trk + turnTo(c.trk, want) * k + 360) % 360;
                c.fpa += (Math.atan2(-c.eye.y, Math.hypot(dx, dz)) * 180 / Math.PI - c.fpa) * k;
            }
            const hd = (c.trk + c.yaw - frame0.true_track) * Math.PI / 180;
            const e = clamp(c.fpa + c.pitch, -85, 85) * Math.PI / 180;
            const dir = new THREE.Vector3(Math.cos(e) * Math.cos(hd), Math.sin(e), Math.cos(e) * Math.sin(hd));
            camera.position.copy(c.eye);
            controls.target.copy(c.eye).add(dir.multiplyScalar(5));
            camera.lookAt(controls.target);
        }
        // RIDE, each aircraft.json: ride on (rideKeep), else over to the
        // nearest moving arrival, else departure (nearFlights, rideMoving),
        // facing ahead; none: waiting (rideWait)
        function rideStep(doc) {
            const r = cockpit && cockpit.ride;
            if (!r || !doc || !Array.isArray(doc.aircraft)) return;
            const all = doc.aircraft, ms = Date.now();
            for (const [k, v] of r.done) if (ms - v > AIRPORT_AGAIN_S * 1000) r.done.delete(k);
            const a0 = r.watch ? all.find(x => x && typeof x.hex === 'string' && x.hex.toLowerCase() === r.watch) || null : null;
            const kind0 = a0 ? flightKindOf(a0) : null;
            // one picked as SKY picks that becomes an arrival or departure: ridden as one
            if (r.watch && r.kind === 'sky' && kind0) { r.kind = kind0; r.done.set(r.watch, ms); }
            const near = nearFlights(doc, r.done).filter(x => rideMoving(x.a));
            let next = near.length ? near[0] : null;
            if (!next) {                // none: one as SKY picks (TOUR NEAR does the same),
                // one of the last few again when there are no others
                const pick = recent => tourChoose(tourCandidates(doc, r.watch, recent).filter(rideMoving));
                const s = pick(r.recent) || pick([]);
                if (s) next = { a: s, kind: 'sky' };
            }
            if (r.watch) {
                const k = rideKeep(r, a0, kind0, doc.now, near.length > 0);
                r.lost = k.lost;
                r.slow = k.slow;
                if (k.keep) return;
                // its time is up but there is no other: a while longer on it
                if (!next && r.kind === 'sky' && rideMoving(a0)) { r.since = doc.now; return; }
                r.watch = null;
            }
            if (!next) return;
            const a = next.a, c = cockpit;
            r.watch = a.hex.toLowerCase();
            r.kind = next.kind;
            r.since = doc.now;
            r.lost = null;
            r.slow = null;
            if (next.kind === 'sky') r.recent = [r.watch].concat(r.recent).slice(0, TOUR_RECENT);
            else r.done.set(r.watch, ms);
            c.yaw = 0; c.pitch = 0; c.aim = null; c.trk = null; c.fpa = 0; c.eye = null; c.lost = null;
            openLive({ hex: r.watch, flight: str(a.flight), reg: str(a.r), type: str(a.t) });
        }
        {
            const cv = renderer.domElement;
            cv.addEventListener('pointerdown', e => {
                if (!cockpit || e.button !== 0) return;
                cockpit.drag = { x: e.clientX, y: e.clientY };
                try { cv.setPointerCapture(e.pointerId); } catch (err) { /* without */ }
            });
            cv.addEventListener('pointermove', e => {
                const d = cockpit && cockpit.drag;
                if (!d) return;
                // the world is dragged: right turns the head left, up looks down
                cockpit.yaw = turnTo(0, cockpit.yaw - (e.clientX - d.x) * COCKPIT_DEG_PX);
                cockpit.pitch = clamp(cockpit.pitch + (e.clientY - d.y) * COCKPIT_DEG_PX, -COCKPIT_PITCH_MAX, COCKPIT_PITCH_MAX);
                d.x = e.clientX; d.y = e.clientY;
            });
            const up = () => { if (cockpit) cockpit.drag = null; };
            cv.addEventListener('pointerup', up);
            cv.addEventListener('pointercancel', up);
            cv.addEventListener('dblclick', () => { if (cockpit) { cockpit.yaw = 0; cockpit.pitch = 0; } });
        }
        const elevFt = () => (sky && sky.ctx && isNum(sky.ctx.elev) ? sky.ctx.elev : 0);
        // the camera's place as { lat, lon, ft above the sea }, or null
        function eyeOfCamera() {
            if (!frame0) return null;
            const [lat, lon] = sceneToGeo(camera.position.x, camera.position.z, frame0);
            return { lat, lon, ft: Math.max(0, camera.position.y - 0.02) / (FT_KM * exag) + elevFt() };
        }
        // tour.eye in the scene at the present HEIGHT x (above the ground at least)
        function eyeInScene(eye) {
            const [x, z] = geoToScene(eye.lat, eye.lon, frame0);
            return new THREE.Vector3(x, Math.max(0.002, (eye.ft - elevFt()) * FT_KM * exag) + 0.02, z);
        }
        // its box: latitude, longitude, height above the sea (m; ft shown), GO
        const eyeBox = $('.t3-eye'), eyeLat = $('.t3-eye-lat'), eyeLon = $('.t3-eye-lon'), eyeM = $('.t3-eye-m');
        function fillEye() {
            const e = tour && tour.eye;
            if (!e) return;
            eyeLat.value = e.lat.toFixed(5); eyeLon.value = e.lon.toFixed(5);
            eyeM.value = String(Math.round(e.ft * 0.3048));
            eyeM.title = `Height above the sea, m: from the airport's elevation (${fmtN(eyeAltMin(elevFt()))} m) to ${fmtN(EYE_MAX_M)}`;
            $('.t3-eye-ft').textContent = `${fmtN(Math.round(e.ft))} ft`;
            [eyeLat, eyeLon, eyeM].forEach(i => i.removeAttribute('aria-invalid'));
        }
        eyeBox.onsubmit = ev => {
            ev.preventDefault();
            if (!onFixed() || !frame0) return;
            const lat = parseFloat(eyeLat.value), lon = parseFloat(eyeLon.value), m = parseFloat(eyeM.value);
            const arp = frame0.center;
            const okLat = isNum(lat) && Math.abs(lat) <= 90, okLon = isNum(lon) && Math.abs(lon) <= 180;
            // within the ground's reach (EYE_MAX_KM); from the airport's
            // elevation up to EYE_MAX_M (eyeAltOk)
            const near = okLat && okLon && Math.hypot(...enOf(lat, lon, arp)) <= EYE_MAX_KM;
            const okM = eyeAltOk(m, elevFt());
            eyeLat.toggleAttribute('aria-invalid', !okLat || (okLon && !near));
            eyeLon.toggleAttribute('aria-invalid', !okLon || (okLat && !near));
            eyeM.toggleAttribute('aria-invalid', !okM);
            if (!okLat || !okLon || !near || !okM) return;
            tour.eye = { lat, lon, ft: m / 0.3048 };
            fillEye();
            [eyeLat, eyeLon, eyeM].forEach(i => i.blur());
        };
        // each frame in FIXED: the camera at the eye, turning to the one
        // followed with the view's angle for its distance; with none, the
        // way it was looking (the view's angle back to the usual)
        function fixedStep(dt) {
            const t = tour, eye = eyeInScene(t.eye);
            const now = controls.target.clone().sub(camera.position).normalize();
            let want = now, fov = AIRPORT_FOV[0];
            if (t.watch && live && S && acG.visible) {
                const d = ac.position.clone().sub(eye);
                want = d.clone().normalize();
                fov = fixedFov(d.length());
            }
            const dir = now.lerp(want, Math.min(1, dt * 2.5)).normalize();
            camera.position.copy(eye);
            controls.target.copy(eye).add(dir.multiplyScalar(5));
            persp.fov += (fov - persp.fov) * Math.min(1, dt * 2);
            persp.updateProjectionMatrix();
        }
        // AIRPORT, each aircraft.json: over to the nearest landing or take-off,
        // and back AIRPORT_LINGER_S after it is done (or lost)
        function tourAirport(doc) {
            const t = tour, rws = o.airport && o.airport.runways;
            if (!t || !sky || !Array.isArray(rws)) return;
            const now = Date.now(), all = Array.isArray(doc.aircraft) ? doc.aircraft : [];
            // who is in the air
            for (const x of all) {
                if (!x || typeof x.hex !== 'string' || !isNum(x.alt_baro)) continue;
                t.seen.set(x.hex.toLowerCase(), now);
            }
            for (const [k, v] of t.seen) if (now - v > AIRPORT_AIR_S * 1000) t.seen.delete(k);
            for (const [k, v] of t.done) if (now - v > AIRPORT_AGAIN_S * 1000) t.done.delete(k);
            if (t.mode === 'fixed' || t.view >= 2) { tourFlights(t, doc, all, now); return; }
            if (t.watch) {
                const ac = all.find(x => x && typeof x.hex === 'string' && x.hex.toLowerCase() === t.watch);
                if (ac && isNum(ac.alt_baro)) t.air = true;
                if (ac && ac.alt_baro === 'ground' && t.air) {         // a landing: done at touch-down
                    if (++t.down >= AIRPORT_TOUCH_S) tourHome();
                } else if (ac && airportWatch(ac, sky.ctx, rws)) t.lost = 0;
                else if (++t.lost >= AIRPORT_LINGER_S) tourHome();
                return;
            }
            if (anim) return;                   // still gliding home
            const a = airportCandidates(doc, sky.ctx, rws).find(x => {
                const k = x.hex.toLowerCase();
                return !t.done.has(k) && !(x.alt_baro === 'ground' && t.seen.has(k));   // on the ground: a take-off only
            });
            if (!a) return;
            t.watch = a.hex.toLowerCase();
            t.done.set(t.watch, now);
            t.lost = 0;
            t.down = 0;
            t.air = false;
            glide = true;
            openLive({ hex: t.watch, flight: str(a.flight), reg: str(a.r), type: str(a.t) });
        }
        // an aircraft of aircraft.json: 'arr', 'dep' (flightKind by the routes) or null
        function flightKindOf(a) {
            const icao = o.airport && o.airport.icao, arp = sky && sky.ctx && sky.ctx.arp;
            const legs = rt && a && a.flight ? rt.get(a.flight) : null;
            if (!Array.isArray(legs)) return null;
            return flightKind(a, arp, icao, legs, rt.check(legs, { lat: a.lat, lon: a.lon, track: a.track }));
        }
        // the arrivals and departures not in done (Map hex -> ms) as
        // [{ a, kind, d (km) }], arrivals first, the nearest first
        function nearFlights(doc, done) {
            const arp = sky && sky.ctx && sky.ctx.arp, near = [];
            if (!Array.isArray(arp)) return near;
            for (const a of tourCandidates(doc, null, [])) {
                if (done && done.has(a.hex.toLowerCase())) continue;
                const kind = flightKindOf(a);
                if (kind) near.push({ a, kind, d: Math.hypot(...enOf(a.lat, a.lon, arp)) });
            }
            return near.sort((x, y) => (x.kind === y.kind ? x.d - y.d : x.kind === 'arr' ? -1 : 1));
        }
        // view 3: the arrivals not in done (nextList), the landing direction
        // in use kept in apUse
        function nextFlights(doc, done) {
            const n = nextList(doc, { arp: sky && sky.ctx && sky.ctx.arp, icao: o.airport && o.airport.icao,
                runways: o.airport && o.airport.runways, routes: rt, use: apUse, done });
            apUse = n.use;
            return n.list;
        }
        // AIRPORT view 3, each aircraft.json: the one watched kept while it is
        // still heard (an arrival, at most AIRPORT_ARR_S) or still a departure
        // (at most AIRPORT_FLIGHT_S), AIRPORT_LINGER_S longer, or for TOUR_S
        // (picked as SKY picks); then
        // the next: arrivals, departures (flightKind, the nearest first),
        // else one as SKY picks; none at all: back to the airport
        function tourFlights(t, doc, all, now) {
            const near = t.view === 3 ? nextFlights(doc, t.done) : nearFlights(doc, t.done);
            if (t.watch) {
                const ac = all.find(x => x && typeof x.hex === 'string' && x.hex.toLowerCase() === t.watch);
                if (t.kind === 'sky') {
                    // one picked as SKY picks gives way to an arrival or departure
                    // (as when the routes were still loading at the pick)
                    if (ac && !near.length && now - t.since < TOUR_S * 1000) return;
                } else {
                    // t.lost: when it stopped being one (ms; 0: it still is); an
                    // arrival stays one while it is heard, inside AIRPORT_ARR_KM too
                    const ok = t.kind === 'arr'
                        ? !!ac && isNum(ac.seen_pos) && ac.seen_pos <= arrStaleS(t.view)
                        : !!ac && flightKindOf(ac) === t.kind;
                    if (ok) t.lost = 0;
                    else if (!t.lost) t.lost = now;
                    const most = (t.kind === 'arr' ? AIRPORT_ARR_S : AIRPORT_FLIGHT_S) * 1000;
                    if ((!t.lost || now - t.lost < AIRPORT_LINGER_S * 1000) && now - t.since < most) return;
                }
                t.watch = null;
            }
            if (anim) return;                   // still gliding home
            let a = near.length ? near[0].a : null;
            const kind = near.length ? near[0].kind : 'sky';
            if (!a) a = tourChoose(tourCandidates(doc, live ? live.hex : null, t.recent));
            if (!a) { if (live) tourHome(); return; }
            t.watch = a.hex.toLowerCase();
            t.kind = kind;
            t.since = now;
            t.lost = 0;
            if (kind === 'sky') t.recent = [t.watch].concat(t.recent).slice(0, TOUR_RECENT);
            else t.done.set(t.watch, now);
            glide = true;
            openLive({ hex: t.watch, flight: str(a.flight), reg: str(a.r), type: str(a.t) });
        }
        controls.addEventListener('start', stopTour);       // the viewer's drag, wheel or touch
        function setExag(x) { exag = x; exagSel.value = String(x); if (S) buildTrack(); buildCoverage(); buildOthers(); }
        // during a TOUR: kept for that choice (tourExag)
        exagSel.onchange = ev => {
            ev.target.blur();
            setExag(+ev.target.value);
            if (tour) { try { root.localStorage.setItem(TOUR_EXAG_KEY + tour.key, String(exag)); } catch (e) { /* not kept */ } }
        };
        // MAP ONLY: the view alone in the window
        const maxBtn = $('.t3-maxbtn');
        function setMax(on) {
            el.classList.toggle('t3-max', on);
            maxBtn.setAttribute('aria-pressed', String(on));
            maxBtn.textContent = on ? '⤡ ALL PANELS' : '⤢ MAP ONLY';
            tip2.hidden = true;
            resize();
        }
        // MAP ONLY left for a saved movement and taken again back live (panelsStep)
        let panels = { max: false, auto: false, keep: false };
        function panelsOn(ev, on) {
            panels.max = el.classList.contains('t3-max');
            const r = panelsStep(panels, ev, on, !!(recs && recs[0].kind !== 'fly'));
            panels = r.st;
            if (r.max !== null && r.max !== el.classList.contains('t3-max')) setMax(r.max);
        }
        function userMax(on) { setMax(on); panelsOn('user', on); }
        maxBtn.onclick = () => userMax(!el.classList.contains('t3-max'));
        el.tabIndex = -1;
        el.addEventListener('keydown', e => {
            if (e.target.closest && e.target.closest('select, input')) return;
            // Esc: first out of the cockpit, then let go of the aircraft (SKY), then MAP ONLY
            if (e.key === 'Escape' && cockpit) { cockpitStop(true); return; }
            if (e.key === 'Escape' && tour) { stopTour(); return; }
            if (e.key === 'Escape' && canUnpick()) { unpick(); return; }
            if (e.key === 'Escape' && el.classList.contains('t3-max')) { userMax(false); return; }
            if ((e.key === 'm' || e.key === 'M') && !e.ctrlKey && !e.metaKey && !e.altKey) { userMax(!el.classList.contains('t3-max')); return; }
            if (!S || (e.target.closest && e.target.closest('select, button, input, li'))) return;
            if (e.key === ' ') { e.preventDefault(); setPlaying(!playing); }
            else if (e.key === 'ArrowLeft') setT(cur - 5);
            else if (e.key === 'ArrowRight') setT(cur + 5);
        });

        // messages over the view
        const msg = $('.t3-msg');
        function message(text) { msg.textContent = text || ''; msg.hidden = !text; }

        // picking a movement
        const dayIn = $('.t3-day'), daySel = $('.t3-days'), pick = $('.t3-pick');
        // what is shown, in words: not on the page (the pickers say it), only
        // the title of a page SAVE writes
        const title = { textContent: '' };
        let pickLive = false;     // the pick lists live aircraft (fillLivePick), not the day's movements
        function fillPick(selectKey) {
            pickLive = false;
            pick.innerHTML = '';
            if (o.aircraft && !off) {           // back to live from a day's movements
                const op = document.createElement('option');
                op.value = 'sky';
                op.textContent = '— SKY: ALL AIRCRAFT —';
                pick.appendChild(op);
            }
            const recsOfDay = day ? day.records.slice().reverse() : [];
            if (!recsOfDay.length) {
                const op = document.createElement('option');
                op.textContent = day ? 'no tracks this day' : '—';
                op.value = '';
                pick.appendChild(op);
                pick.value = '';
                return;
            }
            const ga = gaKeys(day.pool || day.records), missed = missedMarks(day.records, gaList);
            for (const r of recsOfDay) {
                if (!vis(r)) continue;          // MLAT off: a movement seen by MLAT
                const op = document.createElement('option');
                op.value = r.key;
                op.textContent = `${clock(r.t, o.timeZone, false)} ${r.kind === 'fly' ? 'LIVE' : r.kind.toUpperCase() + ' ' + r.rwy} ${r.flight || r.hex}${r.src === 'mlat' ? ' (MLAT)' : ''}${ga.has(r.key) ? ' [G/A]' : ''}`
                    + (missed.get(r.key) || []).map(t => ` [MISSED ${clock(t, o.timeZone, false)}]`).join('');
                pick.appendChild(op);
            }
            if (selectKey) pick.value = selectKey;
        }
        // while live: the aircraft of aircraft.json with a position, the one
        // shown selected (kept at the top as FROZEN once gone)
        function fillLivePick(doc) {
            pickLive = true;
            pick.innerHTML = '';
            const list = liveList(doc);
            const all = document.createElement('option');
            all.value = 'sky';
            all.textContent = '— SKY: ALL AIRCRAFT —';
            pick.appendChild(all);
            const hex = live ? live.hex : null;
            if (hex && !list.some(x => x.hex === hex)) {
                const a = recs && recs[0].kind === 'fly' && recs[0].hex === hex ? recs[0] : null;
                list.unshift({ hex, label: `${(a && a.flight) || (live.ctx.flight) || hex.toUpperCase()} · ${live.state === 'live' ? 'waiting' : 'FROZEN'}` });
            }
            for (const x of list) {
                const op = document.createElement('option');
                op.value = 'live:' + x.hex;
                op.textContent = x.label;
                pick.appendChild(op);
            }
            if (!list.length) {
                const op = document.createElement('option');
                op.value = '';
                op.textContent = doc ? 'no aircraft with a position' : '—';
                pick.appendChild(op);
            }
            pick.value = hex ? 'live:' + hex : 'sky';
        }
        pick.onchange = () => {
            stopTour();
            if (pick.value === 'sky' && !pickLive) { openSky(); return; }
            if (pickLive) {
                if (pick.value === 'sky') { if (live) openSky(); return; }
                const hex = pick.value.startsWith('live:') ? pick.value.slice(5) : '';
                const x = liveList(liveDoc).find(y => y.hex === hex);
                if (hex && (!live || hex !== live.hex || live.state !== 'live')) openLive({ hex, flight: x ? x.flight : null });
                return;
            }
            const r = day && day.records.find(x => x.key === pick.value);
            if (r) { cockpitStop(true); stopSky(); show1(r, day.pool || day.records); }
        };
        dayIn.onchange = () => { if (dayIn.value) { stopTour(); stopSky(); openDay(dayIn.value); } };
        daySel.onchange = () => {
            stopTour();
            if (daySel.value === 'now') openSky();
            else if (daySel.value) openDay(daySel.value);
        };

        // The days there are (tracks/days.json): a list in place of the date
        // input. Without the file (an older toganomon) the date input stays.
        let daysDoc = null, daysAt = 0;
        const today = () => dayOf(Date.now() / 1000, o.timeZone);
        function fillDays(also) {
            const d = dayOptions(daysDoc, today(), also || dayIn.value, o.timeZone, !!o.aircraft && !off);
            if (!d) return;
            const g = document.createElement('optgroup');
            g.label = d.label;
            for (const x of d.options) g.append(new Option(x.text, x.value));
            daySel.replaceChildren(...(d.now ? [new Option(d.now.text, d.now.value)] : []), g);
            daySel.hidden = false;
            dayIn.hidden = true;
            syncDays(also);
        }
        // the picker says what is shown: NOW while live, else the day
        function syncDays(date) {
            if (daySel.hidden) return;
            daySel.value = sky && o.aircraft ? 'now' : (date || dayIn.value || today());
        }
        async function loadDays() {
            if (off || Date.now() - daysAt < 60 * 1000) return;
            daysAt = Date.now();
            try {
                const res = await fetch(o.base + 'days.json', { cache: 'no-cache' });
                if (!res.ok) return;
                const doc = await res.json();
                // the same list again: leave an open list alone
                if (daysDoc && JSON.stringify(doc) === JSON.stringify(daysDoc)) return;
                daysDoc = doc;
                fillDays();
            } catch (e) { /* the date input stays */ }
        }
        // a day kept for long gets new days while the page is open
        daySel.addEventListener('focus', loadDays);

        async function fetchDay(name) {
            const res = await fetch(o.base + name, { cache: 'no-cache' });
            if (res.status === 404) return { name, records: [] };
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const text = await res.text();
            return Object.assign({ name }, parseFile(text));
        }
        // go-arounds.json's go-arounds (goArounds option), for the missed
        // approaches in the movement list; read again after a minute
        let gaList = null, gaAt = 0;
        async function loadGoArounds() {
            if (!o.goArounds || off || Date.now() - gaAt < 60 * 1000) return;
            gaAt = Date.now();
            try {
                const res = await fetch(o.goArounds, { cache: 'no-cache' });
                const doc = res.ok ? await res.json() : null;
                gaList = doc && Array.isArray(doc.go_arounds) ? doc.go_arounds : null;
            } catch (e) { /* no marks */ }
        }

        // a day in o.timeZone: the movements of its one or two UTC day files
        // that fall in it (pool: all of them, for the other half of a
        // go-around). Without selectKey its last movement is shown.
        async function openDay(date, selectKey) {
            cockpitStop(true);
            if (!date) date = today();
            stopSky();
            const seq = ++loadSeq;
            message('Loading…');
            try {
                const span = localDay(date, o.timeZone);
                const [got] = await Promise.all([Promise.all(span.files.map(f => fetchDay(f))), loadGoArounds()]);
                if (seq !== loadSeq) return null;
                const pool = [].concat(...got.map(g => g.records)).sort((a, b) => a.t - b.t);
                const d = { name: date, files: span.files, pool, records: pool.filter(r => r.t >= span.start && r.t < span.end) };
                day = d;
                dayIn.value = date;
                if (daysDoc) fillDays(date);
                fillPick(selectKey);
                if (!selectKey) {
                    const last = d.records[d.records.length - 1];
                    if (last) { pick.value = last.key; show1(last, d.pool); }
                    else showGround(frame0, date);
                }
                message(d.records.length ? '' : 'No tracks saved for this day.');
                return d;
            } catch (e) {
                if (seq === loadSeq) message(`Cannot read the tracks: ${e.message}`);
                return null;
            }
        }
        async function openMovement(m) {
            cockpitStop(true);
            if (!m || !isNum(m.t) || typeof m.hex !== 'string') return;
            stopSky();
            const key = `${m.hex.toLowerCase()}|${m.kind}|${Math.floor(m.t)}`;
            const date = dayOf(m.t, o.timeZone);
            const d = await openDay(date, key);
            if (!d) return;
            // a go-around row (kind "ga") opens its climb (with its approach);
            // a missed approach (kind "missed") the arrival that holds it
            const near = m.kind === 'ga' ? GA_PAIR_S : 120;
            let r = m.kind === 'missed' ? missedArrival(d.records, m) : d.records.find(x => x.key === key)
                || d.records.filter(x => x.hex === m.hex.toLowerCase() && (m.kind === 'ga' || x.kind === m.kind) && Math.abs(x.t - m.t) < near)
                    .sort((x, y) => (y.kind === 'dep') - (x.kind === 'dep') || Math.abs(x.t - m.t) - Math.abs(y.t - m.t))[0];
            let pool = d.pool;
            if (r && partnerOf(r, pool) === null) {
                // the other half of a go-around may be in a day file not read
                const other = dayName(r.kind === 'arr' ? r.t + GA_PAIR_S : r.t - GA_PAIR_S);
                if (!d.files.includes(other)) { try { pool = pool.concat((await fetchDay(other)).records); } catch (e) { /* this day only */ } }
            }
            if (r) { pick.value = r.key; show1(r, pool); message(''); return; }
            pick.value = '';
            const rwy = typeof m.rwy === 'string' && /^[0-9]{2}[LCR]?$/.test(m.rwy) ? m.rwy : null;
            showGround(rwy ? groundFrame(rwy, d.records, frame0) : frame0,
                [m.flight || m.hex.toUpperCase(), m.kind === 'ga' || m.kind === 'missed' ? 'G/A' : String(m.kind || '').toUpperCase(), rwy && `RWY ${rwy}`]
                    .filter(Boolean).join(' · '));
            message('This movement\'s track is not saved (yet). It is saved a few minutes after the movement, once readsb has written it.');
        }

        // show one record (with its go-around partner); a live record ("fly")
        // in ground, the frame to draw the ground in (else its own)
        function show1(r, pool, ground) {
            if (r.kind !== 'fly' && !off) panelsOn('record');
            const from = frame0, glideNow = glide && r.kind === 'fly';
            glide = false;
            shown = r; shownPool = pool; shownGround = ground;
            const pair = (r.kind === 'fly' ? [r] : chainOf(r, pool)).map(vis).filter(Boolean);
            if (!pair.length) { hiddenTrack(r, ground); return; }
            if (msg.textContent === HIDDEN_MSG) message('');
            const other = pair.length > 1;
            recs = pair;
            frame0 = r.kind === 'fly' && ground ? ground : recs[0].frame;
            S = buildSamples(recs, frame0);
            RUNS = segments(S);
            sel = null;
            setPlaying(false);
            const a = recs[0];
            title.textContent = a.kind === 'fly' ? flyTitle() : [a.flight || a.hex.toUpperCase(), a.reg, a.type, other ? `G/A RWY ${a.rwy}` + (pair[pair.length - 1].kind === 'arr' ? ` → ARR RWY ${pair[pair.length - 1].rwy}` : '')
                : `${a.kind.toUpperCase()} RWY ${a.rwy}`]
                .filter(Boolean).join(' · ');
            items = movementItems(recs);
            rows = [{ key: 'event', label: 'EVENT', color: COL.event }];
            for (const l of layers) for (const rw of l.rows) rows.push(rw);
            items.sort((x, y) => x.t - y.t);
            // TOUR: the same ground, so the camera glides over at its angle and distance
            const glideTo = glideNow && from && frame0 && from.true_track === frame0.true_track
                && from.center[0] === frame0.center[0] && from.center[1] === frame0.center[1];
            buildGround(); buildTrack();
            if (glideTo) setFollow(false);
            else { setView('3d', true); setFollow(true); }
            acG.visible = true;
            renderLegend(); renderList(); renderDetail(); resize();
            const ga = items.find(x => x.tag === 'G/A');
            setT(a.kind === 'fly' ? T1() : ga ? ga.t - 40 : a.kind === 'arr' ? a.t - 60 : T0());
            if (glideTo && !onFixed()) {
                const p = ac.position.clone(), off = camera.position.clone().sub(controls.target);
                if (!camera.isOrthographicCamera) off.setLength(Math.max(4, Math.min(off.length(), 25)));
                flyCam(p.clone().add(off), p, 1800, null, () => setFollow(true));
            }
            saveBtn.hidden = !canSave();
            layersAt = Date.now();
            loadLayers(++loadSeq);
            loadCoverage();
        }
        let layersAt = 0;
        // No track to show (not saved yet): the map and the runway only, in
        // the frame of the runway the movement used (from another record of
        // the day; the opposite end turned round), or nothing without one.
        // keep: the camera stays (and 3D's and 2D's kept scales) when the
        // frame is the one shown (back to SKY from an aircraft)
        function showGround(frame, text, keep) {
            keep = !!(keep && frame && frame0 && frame.true_track === frame0.true_track
                && frame.center[0] === frame0.center[0] && frame.center[1] === frame0.center[1]);
            ++loadSeq;
            setPlaying(false);
            recs = null; S = null; RUNS = null; items = []; sel = null;
            saveBtn.hidden = true;
            frame0 = frame || null;
            dispose(trackG); dispose(markG); dispose(selG);
            pickTracks = []; pickMarks = [];
            acG.visible = false;
            labelMain(null);                    // no aircraft shown: its white label goes too
            title.textContent = text || '';
            clockEl.textContent = '';
            note.textContent = '';
            if (frame0) { buildGround(); setFollow(false); if (!keep) setView('3d', true); } else { dispose(groundG); dispose(aptG); dispose(covG); }
            renderLegend(); renderList(); renderDetail(); updateReadout(); resize();
        }

        async function loadLayers(seq) {
            const a = recs[0], ctx = { hex: a.hex, flight: a.flight, reg: a.reg, from: T0(), to: T1() };
            for (const l of layers) {
                let got = [];
                try { got = await l.load(ctx); } catch (e) { got = []; }
                if (seq !== loadSeq || !Array.isArray(got)) return;
                const keys = new Set(l.rows.map(r => r.key));
                // a layer read again (live) replaces its items; the selection follows
                const was = sel && keys.has(sel.row) ? sel : null;
                items = items.filter(it => !keys.has(it.row));
                for (const it of got) {
                    if (!it || !isNum(it.t) || !keys.has(it.row)) continue;
                    items.push({ t: it.t, dur: isNum(it.dur) && it.dur > 0 ? it.dur : 0, row: it.row,
                        tag: String(it.tag || '').slice(0, 12), title: String(it.title || '').slice(0, 200),
                        text: it.text ? String(it.text).slice(0, 4000) : '', action: it.action && typeof it.action.run === 'function' ? it.action : null });
                }
                items.sort((x, y) => x.t - y.t);
                if (was) {
                    sel = items.find(it => it.row === was.row && it.t === was.t && it.title === was.title) || null;
                    renderDetail(); buildSel();
                }
                buildMarks(); renderList(); drawStrip(); updateNote();
            }
        }

        // live: one aircraft from aircraft.json (see the top of this file)
        let live = null;      // { hex, ctx, ground, raw, state: 'live' | 'frozen', lastT, lastPosT, since, timer }
        let liveSeq = 0, mapLoad = null, liveDoc = null;      // liveDoc: the last aircraft.json read (MLAT off: without MLAT)
        let skyDoc = null;                                    // ... as read
        function flyTitle() {
            const a = recs[0];
            return [a.flight || a.hex.toUpperCase(), a.reg, a.type,
                live && live.hex === a.hex ? (live.state === 'live' ? '● LIVE' : 'FROZEN') : null].filter(Boolean).join(' · ');
        }
        async function getJson(url) {
            const res = await fetch(url, { cache: 'no-store' });
            if (res.status === 404) return null;
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
        }
        // what a live record needs that the traces lack: the reference point,
        // the airport's elevation and QNH (from today's saved tracks, which
        // also give the ground: the runway of the last movement)
        async function liveContext() {
            let d = null;
            try { d = await fetchDay(dayName(Date.now() / 1000)); } catch (e) { d = null; }
            const last = d && d.records.length ? d.records[d.records.length - 1] : null;
            const arp = liveArp(o.arp, mapInfo, cov);
            return { arp, elev: last ? last.elev : 0, qnh: last ? last.qnh : null, ground: last ? last.frame : null, day: d };
        }
        async function openLive(a) {
            if (!a || typeof a.hex !== 'string' || !/^~?[0-9a-f]{6}$/i.test(a.hex)) return;
            if (!o.aircraft || !o.traces) { message('Live needs the aircraft and traces options.'); return; }
            stopLive();
            const hex = a.hex.toLowerCase(), seq = ++liveSeq;
            ++loadSeq;
            message('Loading…');
            if (mapLoad) await mapLoad;
            const c = await liveContext();
            if (seq !== liveSeq) return;
            if (!c.arp) { message('Live needs the airport\'s reference point (the map, coverage.json or the arp option).'); return; }
            const ctx = { arp: c.arp, elev: c.elev, qnh: c.qnh, hex, flight: str(a.flight), reg: str(a.reg), type: str(a.type) };
            const dir = `${o.traces}${hex.slice(-2)}/`;
            const docs = await Promise.all(['trace_full_', 'trace_recent_'].map(n => getJson(`${dir}${n}${hex}.json`).catch(() => null)));
            if (seq !== liveSeq) return;
            const raw = fromTrace(docs, ctx);
            live = { hex, ctx, ground: c.ground, raw, state: 'live', lastT: null, lastPosT: null, since: null };
            if (c.day) day = c.day;
            fillLivePick(liveDoc);
            const r = validateRecord(raw);
            if (r) {
                live.lastT = r.t0 + r.p[r.p.length - 1][0];
                live.lastPosT = live.lastT;
                showLive(r);
                message('');
            } else message('Waiting for a position…');
            startSky(ctx);
        }
        // SKY: every aircraft live (the sky's lines), none in front, over the
        // ground of today's last movement (else north up around the ARP)
        let skyWaits = null;      // openSky found no reference point: { live, load } (liveSeq, loadSeq) then
        function skyAgain() {
            const w = skyWaits;
            if (w && w.live === liveSeq && w.load === loadSeq) { skyWaits = null; openSky(); }
        }
        async function openSky() {
            cockpitStop(true);
            if (!o.aircraft) { message('Live needs the aircraft option.'); return; }
            const fromLive = !!(sky && live);       // letting go of an aircraft: the camera stays
            stopLive();
            live = null;
            const seq = ++liveSeq;
            ++loadSeq;
            message('Loading…');
            if (mapLoad) await mapLoad;
            const c = await liveContext();
            if (seq !== liveSeq) return;
            if (!c.arp) {
                // tried again when setArp or setMap brings one, unless something else was opened since
                skyWaits = { live: liveSeq, load: loadSeq };
                message('Live needs the airport\'s reference point (the map, coverage.json or the arp option).');
                return;
            }
            skyWaits = null;
            if (c.day) day = c.day;
            const ctx = { arp: c.arp, elev: c.elev, qnh: c.qnh };
            showGround(c.ground || { center: c.arp, true_track: 0, rwy: null }, 'SKY · ● LIVE', fromLive);
            message('');
            startSky(ctx);
            fillLivePick(liveDoc);
        }
        function showLive(r) {
            if (!vis(r)) {
                shown = r; shownPool = [r]; shownGround = live && live.ground;
                if (recs || msg.textContent !== HIDDEN_MSG) hiddenTrack(r, shownGround);
                return;
            }
            r = vis(r);
            const head = !S || !recs || recs[0].kind !== 'fly' || cur >= T1() - 0.5;
            const keepCam = !!(recs && recs[0].kind === 'fly' && recs[0].hex === r.hex);
            if (!keepCam) {
                show1(r, [r], live && live.ground);
                return;
            }
            // the same aircraft again: keep the camera, the time and the selection
            const at = cur, was = sel;
            recs = [r];
            shown = r; shownPool = [r];
            S = buildSamples(recs, frame0);
            RUNS = segments(S);
            const b = bounds();
            if (!groundBox || b.a0 < groundBox.a0 || b.a1 > groundBox.a1 || b.c0 < groundBox.c0 || b.c1 > groundBox.c1) buildGround();
            const liveItem = items.find(x => x.row === 'event' && x.tag === 'LIVE');
            if (!liveItem && isNum(r.liveFrom)) {
                items = items.concat(movementItems(recs)).sort((x, y) => x.t - y.t);
                renderList();
            }
            sel = was;
            buildTrack();
            if (Date.now() - layersAt >= LAYER_REFRESH_S * 1000) {      // messages heard since
                layersAt = Date.now();
                loadLayers(++loadSeq);
            }
            title.textContent = flyTitle();
            renderLegend();
            saveBtn.hidden = !canSave();
            setT(head ? T1() : at);
        }
        // points: record points (relative to the live record's t0)
        function append(points) {
            if (!live || !Array.isArray(points) || !points.length) return;
            const raw = live.raw;
            if (!isNum(raw.t0)) return;
            for (const q of points) raw.p.push(q);
            if (raw.p.length > FLY_MAX_POINTS) raw.p.splice(0, raw.p.length - FLY_MAX_POINTS);
            const r = validateRecord(raw);
            if (!r) return;
            live.lastT = r.t0 + r.p[r.p.length - 1][0];
            message('');
            showLive(r);
        }
        // the sky: aircraft.json every second while the live view is up (the
        // one shown live and the other aircraft); stopSky ends it
        const trailsOf = () => (sky ? sky.trails : new Map());
        function startSky(ctx) {
            if (sky) { sky.ctx = ctx; skyTick(); return; }
            sky = { ctx, trails: new Map(), timer: setInterval(skyTick, 1000), busy: false, base: null };
            syncDays();
            panelsOn('live');
            skyTick();
        }
        function stopSky() {
            stopTour();
            stopLive();
            if (!sky) return;
            clearInterval(sky.timer);
            sky = null;
            syncDays();
            buildOthers();
            renderLegend();
        }
        async function skyTick() {
            const K = sky;
            if (!K || K.busy) return;
            if (!el.offsetWidth) { stopSky(); return; }        // the window was closed
            K.busy = true;
            let doc = null;
            try { doc = await getJson(o.aircraft); } catch (e) { doc = null; }      // try again next second
            K.busy = false;
            if (K !== sky || !doc || !Array.isArray(doc.aircraft) || !isNum(doc.now)) return;
            skyDoc = doc;
            liveDoc = doc = hideMlat ? noMlatDoc(doc) : doc;
            // the list is not changed under an open drop-down
            if (pickLive && document.activeElement !== pick) fillLivePick(doc);
            if (recs) renderIdent();            // the route's mark follows the position
            const had = pickOthers.length > 0;
            // the one shown is kept too (not drawn, buildOthers): let go, its line is there
            skyUpdate(K.trails, doc, K.ctx, null, OTHERS_KEEP_S);
            if (!isNum(K.base)) K.base = doc.now;           // the lines' times from here (floats on the GPU)
            othersNow.value = doc.now - K.base;
            buildOthers();
            if (windOn) { loadWind(); windFind(doc); }
            if (had !== pickOthers.length > 0) renderLegend();
            if (live && live.state === 'live') pollLive(doc);
            if (tour && tour.mode === 'sky' && live && live.state === 'frozen') tourNext();       // lost it: the next one
            if (tour && tour.mode !== 'sky') tourAirport(skyDoc);
            if (cockpit && cockpit.ride) rideStep(doc);
        }
        // LABELS: the other aircraft's callsign and height at their heads.
        // A sprite each, kept while its text stays the same (a canvas
        // texture per second and aircraft would be wasted).
        const labelsBtn = $('.t3-labels');
        try { labelsOn = !off && root.localStorage.getItem(LABELS_KEY) === 'on'; } catch (e) { /* off */ }
        labelsBtn.setAttribute('aria-pressed', String(labelsOn));
        labelsBtn.onclick = () => {
            labelsOn = !labelsOn;
            labelsBtn.setAttribute('aria-pressed', String(labelsOn));
            try { root.localStorage.setItem(LABELS_KEY, labelsOn ? 'on' : 'off'); } catch (e) { /* not kept */ }
            buildOthers();
            placeAircraft();
        };
        const labelOf = new Map();       // hex -> { text, sp }
        // routes (console/routes.js): ' RJFF→RJTT', ' … ?' far off it, '' none
        const rt = o.routes && root.Routes && !off ? root.Routes.create(Object.assign({}, o.routes, {
            // codes switched or more routes read: everything with codes again (a saved
            // movement's FLIGHT window too: the live one is redrawn with each aircraft.json)
            onLoad: () => { codesBtn.textContent = rt.codes().toUpperCase(); buildOthers(); placeAircraft(); airportLabel(); buildAirports(); renderIdent(); },
        })) : null;
        apRoutes = rt;
        const codesBtn = $('.t3-codes');
        if (rt) {
            codesBtn.textContent = rt.codes().toUpperCase();
            codesBtn.onclick = () => rt.setCodes(rt.codes() === 'icao' ? 'iata' : 'icao');
        }
        function routeText(flight, pos) {
            const legs = rt && flight ? rt.get(flight) : null;
            if (!Array.isArray(legs)) return '';
            // '? ' first when contradicted; the labels have no dimming, so a
            // route not checked (the shown one before its first position) is left out
            const m = rt.mark(rt.check(legs, pos));
            return m === 'unverified' ? '' : ' ' + root.Routes.PREFIX[m] + rt.text(legs);
        }
        function livePos(hex) {
            const a = liveDoc && Array.isArray(liveDoc.aircraft) ? liveDoc.aircraft.find(x => x && x.hex === hex) : null;
            return a && isNum(a.lat) ? { lat: a.lat, lon: a.lon, track: isNum(a.track) ? a.track : null } : null;
        }
        // the one shown: the same label, white, above the aircraft
        function labelMain(s, p) {
            const r = recs && recs[0];
            const text = labelsOn && sky && r && s && isNum(s.h)
                ? `${r.flight || String(r.hex).toUpperCase()}${routeText(r.flight, livePos(r.hex))} ${fmtN(Math.round(s.h / 100) * 100)}` : null;
            if (mainLabel && mainLabel.text !== text) {
                labelsG.remove(mainLabel.sp);
                mainLabel.sp.material.map.dispose();
                mainLabel.sp.material.dispose();
                mainLabel = null;
            }
            if (!text) return;
            if (!mainLabel) {
                mainLabel = { text, sp: label(text, '#ffffff', LABEL_PX + 2) };
                mainLabel.sp.center.set(-0.1, -1.1);      // clear of the aircraft
                labelsG.add(mainLabel.sp);
            }
            mainLabel.sp.position.copy(p);
        }
        function placeLabels(heads) {
            const keep = new Set();
            if (labelsOn) {
                for (const { tr, x, y, z, color } of heads) {
                    const q = tr.tip || tr.p[tr.p.length - 1];
                    const text = `${tr.flight || tr.hex.toUpperCase()}${routeText(tr.flight, tr.pos)} ${fmtN(Math.round(q[3] / 100) * 100)}`;
                    let L = labelOf.get(tr.hex);
                    if (!L || L.text !== text) {
                        if (L) { labelsG.remove(L.sp); L.sp.material.map.dispose(); L.sp.material.dispose(); }
                        L = { text, sp: label(text, color, LABEL_PX) };
                        L.sp.center.set(-0.06, -0.25);       // to the right of and above the head
                        L.sp.material.opacity = 0.85;
                        labelOf.set(tr.hex, L);
                        labelsG.add(L.sp);
                    }
                    L.sp.position.set(x, y, z);
                    keep.add(tr.hex);
                }
            }
            for (const [hex, L] of labelOf) {
                if (keep.has(hex)) continue;
                labelsG.remove(L.sp);
                L.sp.material.map.dispose();
                L.sp.material.dispose();
                labelOf.delete(hex);
            }
        }
        // the other aircraft: a thin line each, coloured by height, and a dot at its head
        let pickOthers = [];               // their lines and heads (the legend)
        let pickHeads = null;              // the heads' dots: what the pointer picks
        // The other aircraft's lines are kept from one second to the next
        // (trailSync): a second adds a point to each, it does not build
        // them all again. Built anew when what the points are drawn in
        // changes: the ground's frame, HEIGHT x or the airport's elevation.
        const otherLines = new Map();      // hex -> { tr, buf, line }
        let othersKey = null;
        const othersMat = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.55 });
        // older than OTHERS_FRESH_S a line fades (aAge: a point's time, othersNow: the last aircraft.json's)
        const othersNow = { value: 0 };
        const f1 = n => n.toFixed(1);
        othersMat.onBeforeCompile = sh => {
            sh.uniforms.uNow = othersNow;
            sh.vertexShader = sh.vertexShader
                .replace('#include <common>', '#include <common>\nattribute float aAge;\nuniform float uNow;\nvarying float vFade;')
                .replace('#include <begin_vertex>', `#include <begin_vertex>
                    { float a = uNow - aAge;
                      vFade = a <= ${f1(OTHERS_FRESH_S)} ? 1.0
                          : max(${f1(OTHERS_FADE)}, 1.0 - ${f1(1 - OTHERS_FADE)} * (a - ${f1(OTHERS_FRESH_S)}) / ${f1(OTHERS_FADED_S - OTHERS_FRESH_S)}); }`);
            sh.fragmentShader = sh.fragmentShader
                .replace('#include <common>', '#include <common>\nvarying float vFade;')
                .replace('#include <color_fragment>', '#include <color_fragment>\ndiffuseColor.a *= vFade;');
        };
        // trailSync's change in floats of 3 -> in floats of 1 (aAge)
        const perPoint = ch => (ch && !ch.full ? { from: ch.from / 3, count: ch.count / 3 } : ch);
        function dropOther(hex) {
            const L = otherLines.get(hex);
            if (!L) return;
            othersG.remove(L.line);
            L.line.geometry.dispose();
            otherLines.delete(hex);
        }
        function syncOther(tr, conv) {
            let L = otherLines.get(tr.hex);
            if (L && L.tr !== tr) { dropOther(tr.hex); L = null; }    // a new trail for the same aircraft
            if (!L) {
                L = { tr, buf: trailBuf(256), line: null };
                otherLines.set(tr.hex, L);
            }
            const was = L.buf.pos;
            const ch = trailSync(L.buf, tr.p, conv);
            const b = L.buf;
            if (!L.line || b.pos !== was) {      // first, or grown: new arrays
                if (L.line) { othersG.remove(L.line); L.line.geometry.dispose(); }
                const g = new THREE.BufferGeometry();
                // the whole array goes up on the first draw; then pendRange
                for (const [name, arr, size] of [['position', b.pos, 3], ['color', b.col, 3], ['aAge', b.age, 1]]) {
                    const at = new THREE.BufferAttribute(arr, size).setUsage(THREE.DynamicDrawUsage);
                    at.pend = null;
                    at.onUpload(() => { at.pend = null; });
                    g.setAttribute(name, at);
                }
                L.line = new THREE.Line(g, othersMat);
                L.line.userData.hex = tr.hex;
                L.line.frustumCulled = false;
                othersG.add(L.line);
            } else if (ch) {
                for (const name of ['position', 'color', 'aAge']) {
                    const at = L.line.geometry.getAttribute(name);
                    at.pend = pendRange(at.pend, name === 'aAge' ? perPoint(ch) : ch);
                    if (at.pend === 'full') at.updateRange.count = -1;
                    else { at.updateRange.offset = at.pend.from; at.updateRange.count = at.pend.count; }
                    at.needsUpdate = true;
                }
            }
            L.line.geometry.setDrawRange(b.start, b.n);
            if (ch) L.line.geometry.boundingSphere = null;      // picking finds it again
            return L;
        }
        function buildOthers() {
            for (let i = othersG.children.length - 1; i >= 0; i--) {     // the heads and tips: anew each time
                const ob = othersG.children[i];
                if (ob.isPoints) { othersG.remove(ob); ob.geometry.dispose(); ob.material.dispose(); }
                else if (ob.userData.tips) { othersG.remove(ob); ob.geometry.dispose(); }
            }
            pickOthers = [];
            pickHeads = null;
            labelsBtn.hidden = !sky;
            tourBox.hidden = !sky;
            codesBtn.hidden = !rt || !rt.ready();          // records too (the airport on the ground): always, so nothing moves
            if (!sky || !frame0) {
                for (const hex of [...otherLines.keys()]) dropOther(hex);
                placeLabels([]); labelMain(null); return;
            }
            const north = { center: sky.ctx.arp, true_track: 0 };
            const key = [frame0.center, frame0.true_track, exag, sky.ctx.elev || 0, sky.ctx.arp].join('|');
            if (key !== othersKey) {
                for (const hex of [...otherLines.keys()]) dropOther(hex);
                othersKey = key;
            }
            const heads = [], headCol = [], hexes = [], tags = [];
            const col = new THREE.Color();
            const conv = q => {
                const [a, c] = reframe(q[1], q[2], north, frame0);
                const [hh, ss, ll] = altHsl(q[3] + (sky.ctx.elev || 0));
                col.setHSL(hh / 360, ss / 100, ll / 100);
                return [a, Y(q[3]), c, col.r, col.g, col.b, isNum(sky.base) ? q[0] - sky.base : 0];
            };
            for (const hex of [...otherLines.keys()]) if (!sky.trails.has(hex)) dropOther(hex);
            // the line ends at its last kept point; a tip joins it to where the aircraft is
            const tips = [], tipCol = [], tipAge = [];
            const now = liveDoc && isNum(liveDoc.now) ? liveDoc.now : null;
            const shown = live ? live.hex : null;      // drawn as the one shown, not twice
            for (const tr of sky.trails.values()) {
                if (tr.hex === shown) { dropOther(tr.hex); continue; }
                if (!tr.p.length) continue;
                const L = syncOther(tr, conv);
                const b = L.buf;
                if (b.n >= 2) pickOthers.push(L.line);
                const j = (b.start + b.n - 1) * 3;
                const tip = tr.tip && tr.tip[0] > b.ts[b.start + b.n - 1] ? conv(tr.tip) : null;
                if (tip) {
                    tips.push(b.pos[j], b.pos[j + 1], b.pos[j + 2], tip[0], tip[1], tip[2]);
                    tipCol.push(b.col[j], b.col[j + 1], b.col[j + 2], tip[3], tip[4], tip[5]);
                    tipAge.push(tip[6], tip[6]);
                }
                // a dot and a label while heard (the line stays a while longer: OTHERS_GAP_S)
                if (now !== null && now - tr.lastPosT >= LIVE_FREEZE_S) continue;
                const h = tip || [b.pos[j], b.pos[j + 1], b.pos[j + 2], b.col[j], b.col[j + 1], b.col[j + 2]];
                heads.push(h[0], h[1], h[2]);
                headCol.push(h[3], h[4], h[5]);
                hexes.push(tr.hex);
                tags.push({ tr, x: h[0], y: h[1], z: h[2], color: '#' + col.setRGB(h[3], h[4], h[5]).getHexString() });
            }
            if (tips.length) {
                const g = new THREE.BufferGeometry();
                g.setAttribute('position', new THREE.Float32BufferAttribute(tips, 3));
                g.setAttribute('color', new THREE.Float32BufferAttribute(tipCol, 3));
                g.setAttribute('aAge', new THREE.Float32BufferAttribute(tipAge, 1));
                const segs = new THREE.LineSegments(g, othersMat);
                segs.userData.tips = true;
                segs.frustumCulled = false;
                othersG.add(segs);
            }
            placeLabels(tags);
            if (heads.length) {
                const g = new THREE.BufferGeometry();
                g.setAttribute('position', new THREE.Float32BufferAttribute(heads, 3));
                g.setAttribute('color', new THREE.Float32BufferAttribute(headCol, 3));
                const pts = new THREE.Points(g, new THREE.PointsMaterial({ size: 6, sizeAttenuation: false, vertexColors: true }));
                pts.userData.hexes = hexes;
                othersG.add(pts);
                pickOthers.push(pts);
                pickHeads = pts;
            }
        }
        // WIND: a ring lying flat round each aircraft landing or taking off
        // (windRunway), beating faster and wider with the level of the METAR
        // wind on its runway (windLevel, windRings); with reduced motion a
        // still ring, thicker by level. Off at first; remembered like
        // COVERAGE. Live only (the sky's aircraft and the one shown).
        const windBtn = $('.t3-wind');
        const reduceMotion = typeof root.matchMedia === 'function' && root.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const windG = new THREE.Group();
        scene.add(windG);
        const windGeo = [new THREE.RingGeometry(0.86, 1, 64), new THREE.RingGeometry(0.91, 1, 64)];
        const windStill = [0, 0.08, 0.16, 0.24, 0.32].map(w => new THREE.RingGeometry(1 - w, 1, 64));
        for (const g of [...windGeo, ...windStill]) g.rotateX(-Math.PI / 2);
        let windOn = false, wind = null, windAt = 0, windBusy = false;
        let windTargets = [];        // [{ hex, level, phase, a, c, h, main }]
        try { windOn = !off && root.localStorage.getItem(WIND_KEY) === 'on'; } catch (e) { /* off */ }
        windBtn.setAttribute('aria-pressed', String(windOn));
        windBtn.onclick = () => {
            windOn = !windOn;
            windBtn.setAttribute('aria-pressed', String(windOn));
            try { root.localStorage.setItem(WIND_KEY, windOn ? 'on' : 'off'); } catch (e) { /* not kept */ }
            if (windOn) loadWind();
            windFind(liveDoc);
        };
        // the METAR: o.metarText as it is (a test), else o.metar read every WIND_METAR_S
        async function loadWind() {
            if (typeof o.metarText === 'string') { wind = metarWind(o.metarText); return; }
            if (!o.metar || windBusy || Date.now() - windAt < WIND_METAR_S * 1000) return;
            windBusy = true;
            try {
                const res = await fetch(o.metar, { cache: 'no-store' });
                if (res.ok) { wind = metarWind((await res.text()).slice(0, 4096)); windAt = Date.now(); }
            } catch (e) {
                // tried again with the next aircraft.json
            }
            windBusy = false;
        }
        // the aircraft to ring, from one aircraft.json (as drawn: MLAT off leaves them out)
        function windFind(doc) {
            windTargets = [];
            const rws = o.airport && o.airport.runways;
            if (!windOn || !sky || !wind || !doc || !Array.isArray(doc.aircraft) || !Array.isArray(rws)) return;
            for (const x of doc.aircraft) {
                if (!x || typeof x.hex !== 'string') continue;
                const level = windLevel(wind, windRunway(x, sky.ctx, rws));
                if (!level) continue;
                const hex = x.hex.toLowerCase();
                const [a, c] = enOf(x.lat, x.lon, sky.ctx.arp);
                let phase = 0;
                for (const ch of hex) phase = (phase * 31 + ch.charCodeAt(0)) % 997;
                windTargets.push({ hex, level, phase: phase / 997 * WIND_PERIOD_S[level], a, c,
                    h: heightOf(x.alt_baro, sky.ctx), main: !!(live && live.hex === hex) });
            }
        }
        const windMeshes = [];
        function windMesh(i) {
            if (!windMeshes[i]) {
                const m = new THREE.Mesh(windGeo[0], new THREE.MeshBasicMaterial({ color: COL.fg, transparent: true,
                    depthWrite: false, side: THREE.DoubleSide }));
                m.renderOrder = 2;
                windG.add(m);
                windMeshes.push(m);
            }
            return windMeshes[i];
        }
        // each frame: the rings' size (in pixels, as the aircraft) and fading
        function placeWind(t) {
            let n = 0;
            windBtn.hidden = !sky || (!o.metar && typeof o.metarText !== 'string');
            if (windOn && sky && frame0) {
                const north = { center: sky.ctx.arp, true_track: 0 }, v = new THREE.Vector3();
                for (const w of windTargets) {
                    const [x, z] = reframe(w.a, w.c, north, frame0);
                    v.set(x, Y(w.h), z);
                    const px = (w.main ? 15 : 8) * kmPerPx(camera.position.distanceTo(v));
                    if (reduceMotion) {
                        const m = windMesh(n++);
                        m.geometry = windStill[w.level];
                        m.material.opacity = 0.75;
                        m.position.copy(v);
                        m.scale.setScalar(px * WIND_RMAX[1]);
                        m.visible = true;
                        continue;
                    }
                    for (const r of windRings(t, w.level, w.phase)) {
                        const m = windMesh(n++), e = 1 - Math.pow(1 - r.age, 3);
                        m.geometry = windGeo[r.second ? 1 : 0];
                        m.material.opacity = (1 - r.age) * (r.second ? 0.7 : 0.95);
                        m.position.copy(v);
                        m.scale.setScalar(px * (1.05 + (WIND_RMAX[w.level] - 1.05) * e) * (r.second ? 0.85 : 1));
                        m.visible = true;
                    }
                }
            }
            for (let i = n; i < windMeshes.length; i++) windMeshes[i].visible = false;
        }
        function pollLive(doc) {
            const L = live;
            const ac = doc.aircraft.find(x => x && typeof x.hex === 'string' && x.hex.toLowerCase() === L.hex);
            const raw = L.raw;
            if (L.since === null) L.since = doc.now;
            if (ac && !isNum(raw.t0) && isNum(ac.seen_pos)) raw.t0 = raw.t = Math.round((doc.now - ac.seen_pos) * 10) / 10;
            const q = ac ? livePoint(ac, L.lastT, raw.t0, L.ctx, doc.now) : null;
            if (q) {
                L.lastPosT = raw.t0 + q[0];
                if (!isNum(raw.live_from)) raw.live_from = L.lastPosT;
                append([q]);
            }
            // waiting for the first position counts from the first poll
            if (liveState(L.lastPosT !== null ? L.lastPosT : L.since, !!ac, doc.now) === 'frozen') {
                const none = L.lastT === null;
                stopLive();
                if (none) message(ac ? `No position heard from this aircraft for ${LIVE_FREEZE_S} s.` : 'This aircraft is no longer in aircraft.json.');
            }
        }
        function stopLive() {
            if (!live) return;
            const was = live.state, mine = !!(recs && recs[0].kind === 'fly' && recs[0].hex === live.hex);
            live.state = 'frozen';
            ++liveSeq;
            if (was === 'live' && mine) title.textContent = flyTitle();
            if (pickLive && document.activeElement !== pick) fillLivePick(liveDoc);
        }

        // MLAT off: positions from MLAT are not drawn (the sky's aircraft,
        // a track's MLAT points, movements seen by MLAT); remembered in the
        // browser like COVERAGE. A saved file has none anyway (saveDoc).
        const mlatBtn = $('.t3-mlat');
        mlatBtn.hidden = !!off;
        mlatBtn.setAttribute('aria-pressed', String(!hideMlat));
        const HIDDEN_MSG = 'MLAT is off: this track has no ADS-B positions to show.';
        function vis(r) { return hideMlat ? noMlatRecord(r) : r; }
        // the track shown has nothing left to draw: its ground and a note
        function hiddenTrack(r, ground) {
            const keepFrame = r.kind === 'fly' ? (ground || frame0) : r.frame;
            showGround(keepFrame, r.kind === 'fly' ? flyTitle() : [r.flight || r.hex.toUpperCase(), r.kind.toUpperCase() + ' RWY ' + r.rwy].join(' · '), true);
            message(HIDDEN_MSG);
        }
        function setHideMlat(on) {
            hideMlat = !!on;
            mlatBtn.setAttribute('aria-pressed', String(!hideMlat));        // lit: MLAT shown
            if (sky) {
                for (const hex of [...sky.trails.keys()]) dropOther(hex);
                sky.trails.clear();             // the lines start again from the next aircraft.json
                liveDoc = hideMlat ? noMlatDoc(skyDoc) : skyDoc;
                buildOthers();
            }
            if (pickLive) fillLivePick(liveDoc);
            else fillPick(shown && shown.key);
            if (!shown) { renderLegend(); return; }
            const pair = (shown.kind === 'fly' ? [shown] : chainOf(shown, shownPool || [shown])).map(vis).filter(Boolean);
            if (!pair.length) { if (recs) hiddenTrack(shown, shownGround); return; }
            if (!recs) { message(''); show1(shown, shownPool || [shown], shownGround); return; }
            // the same track, more or fewer points: the camera and the time stay
            const at = cur;
            recs = pair;
            S = buildSamples(recs, frame0);
            RUNS = segments(S);
            sel = null;
            buildTrack(); renderLegend(); renderDetail();
            saveBtn.hidden = !canSave();
            setT(at);
        }
        mlatBtn.onclick = () => {
            setHideMlat(!hideMlat);
            try { root.localStorage.setItem(MLAT_KEY, hideMlat ? 'hide' : 'show'); } catch (e) { /* not kept */ }
        };

        // SAVE: one HTML file for offline use (see the top of this file)
        const saveBtn = $('.t3-save');
        let shown = null;        // the record show1 was given (the file opens it)
        function canSave() {
            return !off && !!SELF && !!recs && saveDoc(recs).records.length > 0;
        }
        async function text(url) {
            const res = await fetch(url, { cache: 'no-cache' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.text();
        }
        function dataUrl(href) {
            return fetch(href, { cache: 'no-cache' }).then(r => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                return r.blob();
            }).then(b => new Promise((ok, fail) => {
                const rd = new FileReader();
                rd.onload = () => ok(String(rd.result));
                rd.onerror = () => fail(new Error('read'));
                rd.readAsDataURL(b);
            }));
        }
        saveBtn.onclick = async () => {
            if (!canSave() || saveBtn.disabled) return;
            const doc = saveDoc(recs), keep = shown;
            saveBtn.disabled = true;
            message('Saving…');
            try {
                const lib = new URL(LIB_DIR, SELF);
                const [css, license, ...scripts] = await Promise.all([
                    text(new URL('track3d.css', SELF)), text(new URL('LICENSE', lib)).catch(() => 'MIT License, three.js authors'),
                    ...LIB_FILES.map(f => text(new URL(f, lib))), text(SELF)]);
                let map = null;
                if (mapSrc) {
                    const layers = [];
                    for (const l of mapSrc.layers) layers.push({ half_km: l.half_km, image: await dataUrl(l.image) });
                    map = { arp: mapSrc.arp, attribution: mapSrc.attribution, layers, airports: mapSrc.airports };
                }
                // coverage as on the screen: only when COVERAGE is on
                const data = Object.assign(doc, { show: keep && keep.key, timeZone: o.timeZone, map,
                    ground: recs[0].kind === 'fly' ? frame0 : null,
                    coverage: covOn ? covDoc : null, coverageOn: covOn, coverageMax: covMax, airportsOn: aptOn });
                const name = saveName(recs);
                const html = offlineHtml({ title: `TRACK 3D · ${title.textContent}`, css, license, scripts, data });
                const a = document.createElement('a');
                a.href = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
                a.download = name;
                document.body.appendChild(a);
                a.click();
                a.remove();
                setTimeout(() => URL.revokeObjectURL(a.href), 5000);
                message('');
            } catch (e) {
                message(`Cannot save: ${e.message}`);
            } finally {
                saveBtn.disabled = false;
            }
        };

        // compass: north projected on the screen from the view's centre
        const needle = $('.t3-needle'), compass = $('.t3-compass');
        const compassHome = compass.parentNode, compassNext = compass.nextSibling;
        // in an element of the page's own (the header), or back here
        function compassTo(host) {
            if (host) host.appendChild(compass);
            else if (compass.parentNode !== compassHome) compassHome.insertBefore(compass, compassNext);
            compass.classList.toggle('t3-compass-out', !!host);
        }
        const vA = new THREE.Vector3(), vB = new THREE.Vector3();
        function turnCompass(frame) {
            const tt = frame.true_track * Math.PI / 180;
            vA.copy(controls.target).setY(0);
            vB.set(vA.x + Math.cos(tt), 0, vA.z - Math.sin(tt));
            vA.project(camera);
            vB.project(camera);
            const dx = vB.x - vA.x, dy = vB.y - vA.y;
            compass.style.opacity = Math.hypot(dx * aspect, dy) < 1e-4 ? '0.3' : '1';
            needle.setAttribute('transform', `rotate(${Math.atan2(dx * aspect, dy) * 180 / Math.PI})`);
        }

        // size and loop
        function resize() {
            const w = gl.clientWidth, h = gl.clientHeight;
            if (w && h) {
                renderer.setSize(w, h, false);
                renderer.domElement.style.width = w + 'px';
                renderer.domElement.style.height = h + 'px';
                aspect = w / h;
                persp.aspect = aspect;
                persp.updateProjectionMatrix();
                ortho.left = -aspect;
                ortho.right = aspect;
                ortho.updateProjectionMatrix();
                for (const m of lineMats.concat(groundMats)) m.resolution.set(w, h);
            }
            const dpr = root.devicePixelRatio || 1;
            if (S) cv.style.height = layout().height + 'px';
            SW = cv.clientWidth;
            SH = cv.clientHeight;
            cv.width = Math.round(SW * dpr);
            cv.height = Math.round(SH * dpr);
            drawStrip();
        }
        // the map's attribution just above the legend (it wraps on a narrow view)
        const legendEl = $('.t3-legend'), attrEl = $('.t3-attr');
        const placeAttr = () => { attrEl.style.bottom = `${legendEl.offsetHeight + 8}px`; };
        if (typeof ResizeObserver !== 'undefined') {
            new ResizeObserver(resize).observe(gl);
            new ResizeObserver(resize).observe(cv);
            new ResizeObserver(placeAttr).observe(legendEl);
        }
        let last = performance.now();
        const ease = x => (x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2);
        function loop(now) {
            const dt = Math.min(0.1, (now - last) / 1000);
            last = now;
            if (el.offsetWidth) {
                cockShow();
                if (playing) { const n = cur + dt * speed; if (n >= T1()) { setT(T1()); setPlaying(false); } else setT(n); }
                if (cockpit) {
                    anim = null;
                    cockpitStep(dt);
                } else if (anim) {
                    const f = Math.min(1, (now - anim.s) / anim.d), k = ease(f);
                    camera.position.lerpVectors(anim.p0, anim.p1, k);
                    controls.target.lerpVectors(anim.t0, anim.t1, k);
                    if (anim.z1 && camera.isOrthographicCamera) {
                        camera.zoom = anim.z0 + (anim.z1 - anim.z0) * k;
                        camera.updateProjectionMatrix();
                    }
                    if (f >= 1) { const done = anim.done; anim = null; if (done) done(); }
                } else if (onFixed()) {
                    fixedStep(dt);
                } else if (follow && S) {
                    const d = ac.position.clone().sub(controls.target).multiplyScalar(0.12);
                    controls.target.add(d);
                    camera.position.add(d);
                }
                if (camera.isOrthographicCamera) {
                    const off = camera.position.clone().sub(controls.target);
                    if (Math.abs(off.length() - ORTHO_D) > 1e-3) camera.position.copy(controls.target).add(off.setLength(ORTHO_D));
                }
                controls.autoRotate = !!tour && tour.mode !== 'fixed' && follow && !anim && !camera.isOrthographicCamera;
                controls.autoRotateSpeed = !tour || tour.mode !== 'airport' ? TOUR_TURN : tour.view >= 2 ? AIRPORT2_TURN : AIRPORT_TURN;
                if (!cockpit) controls.update();          // its looking up would be cut at maxPolarAngle
                scaleLabels();
                scaleAircraft();
                placeWind(now / 1000);
                if (frame0) turnCompass(frame0);
                // in the cockpit its own aircraft, line, marks and label are not drawn
                const hide = cockpit ? [acG, trackG, markG, selG].concat(mainLabel ? [mainLabel.sp] : []) : [];
                const was = hide.map(x => x.visible);
                hide.forEach(x => { x.visible = false; });
                renderer.render(scene, camera);
                hide.forEach((x, i) => { x.visible = was[i]; });
            }
            requestAnimationFrame(loop);
        }
        requestAnimationFrame(loop);
        let mapUrl = null;
        function setMap(url) {
            if (!url || url === mapUrl) return;
            mapUrl = url;
            mapLoad = loadMap(url);
            if (skyWaits) mapLoad.then(skyAgain, () => {});
        }
        setMap(o.map);
        function setArp(arp) {
            if (Array.isArray(arp) && isNum(arp[0]) && isNum(arp[1])) { o.arp = [arp[0], arp[1]]; skyAgain(); }
        }
        function setAirport(a) {
            o.airport = a && typeof a === 'object' ? { icao: a.icao, runways: a.runways } : null;
            if (frame0) buildGround();
        }
        loadCoverage();
        dayIn.value = today();
        loadDays();
        fillPick();
        renderDetail();
        if (off) {
            dayIn.hidden = true;
            const got = parseFile(JSON.stringify({ format: off.format, version: off.version, records: off.records }));
            if (got.records.length) {
                day = { name: 'saved', records: got.records };
                const r = got.records.find(x => x.key === off.show) || got.records[got.records.length - 1];
                fillPick(r.key);
                show1(r, got.records, validFrame(off.ground) ? off.ground : null);
            } else message('No track could be read from this file.');
        }

        // the aircraft shown live (frozen too), or null
        const liveHex = () => (recs ? (recs[0].kind === 'fly' ? recs[0].hex : null) : live ? live.hex : null);
        const mapOnly = on => {
            if (on !== undefined && !!on !== el.classList.contains('t3-max')) setMax(!!on);
            return el.classList.contains('t3-max');
        };
        // the page's own choices stop TOUR
        const byPage = f => (...args) => { stopTour(); return f(...args); };
        // the page's aircraft: RIDE over, riding on in it
        const pageLive = a => { if (cockpit) { cockpit.ride = null; el.classList.remove('t3-ride'); } return openLive(a); };
        const api = { openMovement: byPage(openMovement), openDay: byPage(openDay), openLive: byPage(pageLive), openSky: byPage(openSky),
            cockpit: (on, opt) => (on ? cockpitStart(opt) : (cockpitStop(false), false)), inCockpit: () => !!cockpit,
            canRide, canReplay, riding: () => !!(cockpit && cockpit.ride),
            append, stopLive, liveHex, resize, setT, setMap, setArp, setAirport, mapOnly, sideTo, compassTo, play: (from, sp) => { if (sp) setSpeed(sp); if (isNum(from)) setT(from); setPlaying(true); } };
        return api;
    };
})(typeof window !== 'undefined' ? window : globalThis);
