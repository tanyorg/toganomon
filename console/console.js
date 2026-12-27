// toganomon console: header (header.js), tar1090 map centred on
// the airport, LAST 24H (Stats), WIND (Wind), GO-AROUNDS (GoAroundView) and
// MOVEMENTS (Movements: a row shows that flight's trace on the map), CATCH
// (Catch: the aircraft out of the ordinary caught in the last 24 hours, their
// number on its button; a row of one caught now shows it as TRACKED
// AIRCRAFT would; such a row there is marked 🕸️, and FLIGHT says why),
// TRACKED AIRCRAFT (Tracked: a row selects that aircraft on the map, its
// 3D shows it live in TRACK 3D) and TRACK 3D (Track3D: one movement in
// 3D, or aircraft live; while it is open a MOVEMENTS row shows that
// movement there too). The ground under the windows is the tar1090 map or
// TRACK 3D's SKY, every aircraft live (the tar1090 / 3D switch).
// Data, all from the same origin (docker/nginx.conf):
//   /toganomon/summary.json, /toganomon/go-arounds.json,
//   /toganomon/movements.json, /toganomon/tracks/,
//   /toganomon/catch.json                                 (toganomon.py)
//   /toganomon/track3d-map-<ICAO>.json and its images      (tools/make_track3d_map.py, optional)
//   /toganomon/metar.txt, /toganomon/taf.txt              (fetch_wx.py)
//   /tar1090/, its data/aircraft.json and data/traces/    (ultrafeeder)
// Query: ?tz=<IANA zone> for the second clock and the list (default: browser);
//        ?chime=0: no chime for a new go-around, a new CATCH or a runway change.
// The header (Header, header.js) shows the airport, the version
// (version.js), the clocks and the METAR / TAF decoded: the METAR's age in
// amber after 90 min, red after 180, an expired TAF marked; a click on
// them shows the raw reports.
// Pure helpers are in Console (module.exports for node tests).
(function (root) {
    'use strict';

    const DATA = '/toganomon/';
    const SUMMARY_MS = 30000;
    const WX_MS = 300000;
    const MAP_ZOOM = 10;
    const TAR1090_DATA = '/tar1090/data/';
    const BASE_KEY = 'toganomon.base';      // the ground: 'tar1090' or '3d' (localStorage)
    // a ROUTE column / line when tools/make_routes.py writes to DATA/routes/
    const ROUTES = { base: DATA + 'routes/' };

    // The airport's ARP as tar1090's view centre (lat, lon) and as its site
    // (SiteLat, SiteLon): its H button then comes back to the airport, and
    // its range rings and distances are from the airport, not from the
    // receiver (whose position a screenshot would give away otherwise).
    // tar1090 keeps the site in its localStorage; ?SiteClear forgets it.
    function setAirport(p, airport) {
        if (!airport || !Array.isArray(airport.arp)) return;
        const lat = airport.arp[0].toFixed(4), lon = airport.arp[1].toFixed(4);
        p.set('lat', lat);
        p.set('lon', lon);
        p.set('SiteLat', lat);
        p.set('SiteLon', lon);
    }

    function mapUrl(airport, zoom) {
        const p = new URLSearchParams({ zoom: String(zoom || MAP_ZOOM) });
        setAirport(p, airport);
        return '/tar1090/?' + p.toString();
    }

    // tar1090 showing one flight (Movements.mapView params), on the live
    // map's view of the airport (without a zoom tar1090 opens a trace at
    // zoom 5, a whole region; with lat/lon it does not follow the aircraft)
    function traceUrl(params, airport, zoom) {
        const p = new URLSearchParams(params);
        p.set('zoom', String(zoom || MAP_ZOOM));
        setAirport(p, airport);
        return '/tar1090/?' + p.toString();
    }

    // tar1090 with one aircraft selected (TRACKED AIRCRAFT), at the zoom
    // the map has: no lat/lon, so tar1090 follows the aircraft
    function aircraftUrl(hex, airport, zoom) {
        const p = new URLSearchParams({ icao: String(hex).toLowerCase(), zoom: String(zoom || MAP_ZOOM) });
        setAirport(p, airport);
        p.delete('lat');
        p.delete('lon');
        return '/tar1090/?' + p.toString();
    }

    // the zoom of a tar1090 URL, or null
    function zoomOf(url) {
        const m = /[?&]zoom=([0-9.]+)/.exec(String(url || ''));
        return m ? m[1] : null;
    }

    const Console = { mapUrl, traceUrl, aircraftUrl, zoomOf };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Console;
        return;
    }
    root.Console = Console;

    // ---------- page ----------
    const $ = id => document.getElementById(id);
    const q = new URLSearchParams(location.search);
    const timeZone = q.get('tz') || Clock.browserZone();

    async function getJson(url) {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) throw new Error(res.status);
        return res.json();
    }



    // WIND panel (wind.js); fed by loadAirport, the header's METAR and Stats' runway
    const wind = Wind.mount($('windBody'));
    // the header (header.js): the airport, the version, the clocks, METAR / TAF
    const header = Header.mount(document.querySelector('header'), {
        name: 'toganomon',
        version: 'v' + root.TOGANOMON_VERSION,
        metar: DATA + 'metar.txt', taf: DATA + 'taf.txt', wxMs: WX_MS,
        timeZone,
        onMetar: raw => wind.update({ metar: raw }),
    });
    let stats = { setAirport() {} };     // Stats.mount below
    // CATCH (catch.js): read with the summary; its window and button below.
    // A row's × puts it away until it is caught again (this browser's localStorage);
    // the numbers leave those out
    let catchList = null;
    const catcher = Catch.create({
        url: DATA + 'catch.json', pollMs: SUMMARY_MS, hideKey: 'toganomon.catch.hidden',
        onChange: () => {
            const n = catcher.count();
            $('catchBadge').textContent = n ? String(n) : '';
            $('catchCount').textContent = n ? String(n) : '';
            if (catchList) catchList.render();
        },
        // newly caught for a reason catch.json chimes for (MIL by default): CATCH's beeps
        onNew: (list, chime) => { if (chime && chimeOn) GoAroundView.chime(null, 'catch'); },
    });
    // the registration, type and why an aircraft is caught (TRACK 3D's FLIGHT)
    const catchInfo = hex => {
        const e = catcher.get(hex);
        return e ? { reg: e.r || null, type: e.t || null, why: e.reasons ? Catch.reasonsText(e.reasons, e.fix) : '' } : null;
    };
    // WATCH (catch.js): flights or registrations typed into CATCH's window, kept
    // only in this page; matched on each aircraft.json read (TRACKED below).
    // Heard for the first time: CATCH's beeps
    let watchView = null;
    const watch = Catch.watcher({
        onChange: () => { if (watchView) watchView.render(); },
        onFound: () => { if (chimeOn) GoAroundView.chime(null, 'catch'); },
    });
    // the registration: aircraft.json's, else catch.json's (readsb without the database)
    const regOf = ac => ac.r || (catcher.get(ac.hex) || {}).r || null;

    let mapSet = false, airport = null;
    let t3 = null;                       // TRACK 3D, below
    async function loadAirport() {
        try {
            const d = await getJson(DATA + 'go-arounds.json');
            const a = d && d.airport;
            if (a) airport = a;
            if (a && t3) t3.setAirport(a);
            if (a) wind.update({ airport: a });
            if (a && a.icao) stats.setAirport(a.icao);
            if (a && a.icao) {
                header.setIcao(a.icao);
                document.title = `${a.icao} · toganomon console`;
            }
            if (!mapSet && a && a.arp) {
                $('map').src = mapUrl(a);
                mapSet = true;
            }
        } catch (e) { /* not written yet */ }
        if (!mapSet) setTimeout(loadAirport, 15000);
    }

    loadAirport();
    const chimeOn = q.get('chime') !== '0';
    if (chimeOn) document.addEventListener('pointerdown', () => GoAroundView.unlockChime(), { once: true });

    // Floating windows: WIND then LAST 24H down the left, GO-AROUNDS top right (defaults)
    const top = () => Float.minTop() + Float.MARGIN;
    const windFloat = $('windFloat');
    Float.make(windFloat, {
        key: 'wind', button: $('windBtn'),
        at: () => ({ left: Float.MARGIN, top: top() }),
    });
    Float.make($('statsFloat'), {
        key: 'stats', button: $('statsBtn'),
        at: () => ({
            left: Float.MARGIN,
            top: windFloat.hidden ? top() : windFloat.getBoundingClientRect().bottom + Float.MARGIN,
        }),
    });
    const view = GoAroundView.mount($('gaList'), {
        url: DATA + 'go-arounds.json', timeZone,
        // 3D ▸ on an entry whose day of tracks is saved: TRACK 3D (t3, below)
        open3d: m => t3.open(m),
        has3d: g => typeof Track3D !== 'undefined' && Track3D.hasDay(DATA + 'tracks/', g.t),
    });
    const ga = Float.make($('gaFloat'), {
        key: 'ga', button: $('gaBtn'), resizable: true,
        at: el => ({ left: window.innerWidth - el.offsetWidth - Float.MARGIN, top: top() }),
        onOpen: () => view.fit(),
        onResize: () => view.fit(),
    });
    // a go-around on the STATS page: its window with that one open, from
    // ?ga=<id> (a new tab) or "#ga=<id>" (the STATS page this one opened
    // moves this tab there by its name: StatsView.consoleLink); the fragment
    // is taken away again, so the same one can be asked twice
    window.toganomonShowGa = id => {
        ga.open();
        view.show(id);
    };
    window.name = 'toganomon-console';
    const gaHash = () => {
        const id = GoAroundView.gaFromHash(location.hash);
        if (!id) return;
        history.replaceState(null, '', location.pathname + location.search);
        window.toganomonShowGa(id);
    };
    window.addEventListener('hashchange', gaHash);
    gaHash();
    if (q.get('ga')) window.toganomonShowGa(q.get('ga'));
    // TRACK 3D: built when first opened (WebGL); opens today's list, or the
    // movement a MOVEMENTS row asked for. The ground map is named after the
    // airport, which may come after the window opened (it can open with the
    // page): setAirport then hands it over.
    t3 = (() => {
        const el = $('t3Float');
        if (!el || typeof Track3D === 'undefined' || typeof THREE === 'undefined') {
            return { show() {}, open() {}, setAirport() {}, live: null, liveHex: () => null, base: null, sky() {}, isBase: () => false, cockpit: () => false, canRide: () => false, canReplay: () => false };
        }
        let v = null, opened = false, pendingLive = null, pendingSky = false, baseWas = null;
        const mapOf = a => (a && a.icao ? `${DATA}track3d-map-${a.icao}.json` : null);
        // FLIGHT (🎯): TRACK 3D's side panel in a window of its own while 3D
        // is the ground, shown while an aircraft is (hidden in SKY); its
        // button (shown with the 3D ground) keeps it closed or open
        let shown = false;
        const fdEl = $('fdFloat'), fdBtn = $('fdBtn');
        const fd = fdEl ? Float.make(fdEl, {
            key: 'fd', button: fdBtn, resizable: true,
            at: w => ({ left: window.innerWidth - w.offsetWidth - Float.MARGIN, top: top() }),
        }) : null;
        function fdShow() {
            if (!fd) return;
            const base = el && win && win.isPinned(), idle = !(base && shown), was = fdEl.classList.contains('fd-idle');
            fdBtn.hidden = !base;
            fdEl.classList.toggle('fd-idle', idle);
            if (was && !idle && fd.isOpen()) fd.open();      // placed now it has a size
        }
        // live (TRACKED AIRCRAFT's 3D, the picker's SKY) from tar1090's data
        const ensure = () => v || (v = Track3D.mount($('t3Body'), { base: DATA + 'tracks/', timeZone, map: mapOf(airport), goArounds: DATA + 'go-arounds.json',
            arp: airport ? airport.arp : null, info: catchInfo,
            airport: airport ? { icao: airport.icao, runways: airport.runways } : null,
            aircraft: TAR1090_DATA + 'aircraft.json', traces: TAR1090_DATA + 'traces/', routes: ROUTES, metar: DATA + 'metar.txt',
            onShow: rec => { shown = !!rec; fdShow(); },
            onCockpit: on => { if (!on && api.onCockpitOut) api.onCockpitOut(); } }));
        const win = Float.make(el, {
            key: 't3', button: $('t3Btn'), resizable: true,
            at: w => ({ left: Math.max(Float.MARGIN, (window.innerWidth - w.offsetWidth) / 2), top: top() }),
            onOpen: () => {
                ensure();
                if (pendingSky) { pendingSky = false; v.openSky(); }
                else if (pendingLive) { v.openLive(pendingLive); pendingLive = null; }
                else if (!opened) v.openDay();
                opened = true;
            },
            onResize: () => { if (v) v.resize(); },
        });
        const api = {
            onCockpitOut: null,         // set by the base switch: out of the cockpit by itself
            // COCKPIT: the eye at the aircraft shown live (true: in, if there is one);
            // ride: RIDE, over from one arrival or departure to the next
            cockpit(on, ride) {
                if (!win.isOpen() || !v) return false;
                return v.cockpit(on, { ride: !!ride });
            },
            // RIDE can start (SKY open, the routes and the airport known)
            canRide: () => !!(win.isOpen() && v && v.canRide && v.canRide()),
            // COCKPIT over the recorded track shown (none live)
            canReplay: () => !!(win.isOpen() && v && v.canReplay && v.canReplay()),
            show(m) {
                if (!win.isOpen()) return;
                ensure();
                opened = true;
                v.openMovement(m);
            },
            // a movement, opening the window if needed (GO-AROUNDS 3D ▸)
            open(m) {
                opened = true;          // not today's list on opening
                win.open();
                ensure();
                v.openMovement(m);
            },
            setAirport(a) {
                if (v) { v.setMap(mapOf(a)); v.setArp(a.arp); v.setAirport({ icao: a.icao, runways: a.runways }); }
            },
            // one aircraft live ({ hex, flight, reg, type }), opening the window if needed
            live(a) {
                opened = true;
                if (win.isOpen()) { ensure(); v.openLive(a); return; }
                pendingLive = a;        // onOpen shows it
                win.open();
            },
            // the aircraft shown live while the window is open, or null
            liveHex() {
                if (pendingLive) return pendingLive.hex.toLowerCase();
                return win.isOpen() && v && v.liveHex ? v.liveHex() : null;
            },
            // MAP ONLY on / off (false before the view is made)
            mapOnly(on) {
                return v && v.mapOnly ? v.mapOnly(on) : false;
            },
            // as the page's ground (the base switch): pinned under the other
            // windows, showing SKY (every aircraft live) unless one aircraft
            // is live, MAP ONLY; false puts the window back as it was
            base(on) {
                if (on) {
                    if (!win.isPinned()) baseWas = { open: win.isOpen(), max: this.mapOnly() };
                    win.pin(true);
                    opened = true;
                    if (!win.isOpen()) { pendingLive = null; pendingSky = true; win.open(); }
                    else if (!this.liveHex()) { ensure(); v.openSky(); }
                    if (v && v.mapOnly) v.mapOnly(true);
                    if (fd) ensure().sideTo($('fdBody'));
                    ensure().compassTo(header.compassSlot);     // the header's, between the airport and the name
                    fdShow();
                    return;
                }
                if (!win.isPinned()) return;
                win.pin(false);
                if (v) { v.sideTo(null); v.compassTo(null); }
                fdShow();
                if (baseWas && v && v.mapOnly) v.mapOnly(baseWas.max);
                if (baseWas && !baseWas.open) win.close();
                baseWas = null;
            },
            // SKY again (the base's 3D pressed again, MOVEMENTS' × LIVE MAP)
            sky() {
                if (!win.isOpen()) return;
                ensure();
                opened = true;
                v.openSky();
            },
            isBase: () => win.isPinned(),
        };
        return api;
    })();
    // MOVEMENTS: left of GO-AROUNDS when that is open, else at the right edge
    const gaFloat = $('gaFloat');
    Float.make($('mvFloat'), {
        key: 'mv', button: $('mvBtn'), resizable: true,
        at: el => ({
            left: window.innerWidth - el.offsetWidth - Float.MARGIN
                - (gaFloat.hidden ? 0 : gaFloat.offsetWidth + Float.MARGIN),
            top: top(),
        }),
    });
    Movements.mount($('mvBody'), {
        url: DATA + 'movements.json', timeZone, pollMs: SUMMARY_MS,
        // a ROUTE column when tools/make_routes.py writes to DATA/routes/
        routes: ROUTES, icao: () => airport && airport.icao,
        onSelect: (m, v) => {
            if (m) $('map').src = traceUrl(v.params, airport);
            else if (airport) $('map').src = mapUrl(airport);
            if (m) t3.show(m);
            else if (t3.isBase()) t3.sky();
        },
        onGa: id => {
            ga.open();
            view.show(id);
        },
        // each new movement lands or takes off on the WIND dial, one by one
        // the last event's text when the page opens, then each new one
        onFirst: doc => {
            const e = Movements.lastEvent(doc, timeZone);
            if (e) wind.note(e.kind, e.text);
        },
        onNew: list => list.forEach((m, i) => setTimeout(() => {
            const p = Movements.pulseOf(m, timeZone);
            wind.pulse(p.end, p.kind, p.text);
        }, i * 900)),
    });
    // TRACKED AIRCRAFT: below GO-AROUNDS' top, at the right edge (default)
    Float.make($('tkFloat'), {
        key: 'tk', button: $('tkBtn'), resizable: true,
        at: el => ({ left: window.innerWidth - el.offsetWidth - Float.MARGIN, top: top() }),
    });
    // a row: the aircraft on the map, or live in 3D when TRACK 3D is the ground
    // the go-arounds not settled yet, for TRACKED AIRCRAFT's G/A
    const gaPending = GoAroundView.pendingWatch({ url: DATA + 'go-arounds.json' });
    const live3d = ac => t3.live({ hex: ac.hex, flight: Tracked.callsignOf(ac), reg: ac.r || null, type: ac.t || null });
    Tracked.mount($('tkBody'), {
        url: TAR1090_DATA + 'aircraft.json', routes: ROUTES, counts: $('tkCounts'),
        icao: () => airport && airport.icao,
        infoOf: hex => catcher.get(hex),   // the type, from catch.json's aircraft
        onSelect: ac => {
            if (t3.isBase() && Tracked.srcOf(ac) !== 'nopos') live3d(ac);
            else $('map').src = aircraftUrl(ac.hex, airport, zoomOf($('map').src));
        },
        onLive: t3.live ? live3d : null,
        liveHex: () => t3.liveHex(),
        // a go-around not settled yet (until it lands): G/A (that go-around in
        // GO-AROUNDS); caught now or watched: one 🕸️ (CATCH's window) and CATCH's colour
        marks: ac => {
            const out = [];
            const g = gaPending.get(ac.hex);
            if (g) out.push({ text: 'G/A', className: 'tk-ga', title: GoAroundView.pendingTitle(g, timeZone), onClick: () => window.toganomonShowGa(g.id) });
            const e = catcher.get(ac.hex);
            const why = [e && e.reasons ? Catch.reasonsText(e.reasons, e.fix) : '']
                .concat(watch.hit(ac.hex).map(k => `WATCH ${k}`)).filter(Boolean);
            if (why.length) out.push({ text: '🕸️', title: why.join(' · '), onClick: () => catchWin.open() });
            return out;
        },
        rowClass: ac => (Catch.isNow(catcher.doc(), ac.hex) || watch.hit(ac.hex).length ? 'tk-catch' : null),
        onData: list => watch.update(list, regOf),
    });
    // CATCH: in the middle at the top (default); a row of one caught now:
    // the aircraft on the map, or live in 3D when TRACK 3D is the ground
    catchList = Catch.mount($('catchBody'), {
        catcher, timeZone,
        onPick: c => {
            if (t3.isBase()) t3.live({ hex: c.hex, flight: c.flight || null, reg: c.reg || null, type: c.type || null });
            else $('map').src = aircraftUrl(c.hex, airport, zoomOf($('map').src));
        },
    });
    // WATCH's input, above the list; an entry heard now: shown as a row of the list is
    watchView = Catch.mountWatch($('catchWatch'), {
        watch,
        onPick: ac => {
            if (t3.isBase() && Tracked.srcOf(ac) !== 'nopos') {
                t3.live({ hex: ac.hex, flight: Tracked.callsignOf(ac), reg: regOf(ac), type: ac.t || (catcher.get(ac.hex) || {}).t || null });
            } else {
                $('map').src = aircraftUrl(ac.hex, airport, zoomOf($('map').src));
            }
        },
    });
    // (made after the list: a window left open opens as it is made; closed
    // until its button is first pressed)
    const catchWin = Float.make($('catchFloat'), {
        key: 'catch', button: $('catchBtn'), resizable: true, open: false,
        at: el => ({ left: Math.max(Float.MARGIN, (window.innerWidth - el.offsetWidth) / 2), top: top() }),
        onOpen: () => catchList.render(),
    });
    // The ground under the windows: tar1090, TRACK 3D (3D MAP: pinned full
    // size, SKY) or Cockpit (TRACK 3D's COCKPIT: the eye at the aircraft
    // shown live; pressable only while there is one). tar1090 or 3D MAP is
    // remembered in the browser; with 3D the other windows stay below
    // TRACK 3D's top row, the tar1090 map is hidden (still loaded).
    (() => {
        const group = $('baseGroup');
        if (!group || !t3.base) { if (group) group.hidden = true; return; }
        const t3el = $('t3Float');
        Float.configure({
            top: () => {
                if (!t3.isBase()) return null;
                const row = t3el.querySelector('.t3-top');      // its top row (the view's buttons)
                return row ? row.getBoundingClientRect().bottom + 4 : null;
            },
        });
        const cockBtn = group.querySelector('[data-base="cockpit"]');
        let now = null;
        function set(base, again) {
            if (base === 'cockpit' && now === 'cockpit') base = '3d';        // pressed again: out
            else if (base === 'cockpit' && !t3.liveHex() && !t3.canReplay() && !t3.canRide()) return;
            if (now === 'cockpit' && base !== 'cockpit') { now = '3d'; t3.cockpit(false); if (base === '3d') again = false; }
            const is3d = base !== 'tar1090';
            if (base === '3d' && again && t3.isBase()) { t3.sky(); return; }
            document.body.classList.toggle('base-3d', is3d);
            t3.base(is3d);
            if (base === 'cockpit' && !t3.cockpit(true, !t3.liveHex() && !t3.canReplay())) base = '3d';
            now = base;
            for (const b of group.querySelectorAll('.base-btn')) b.classList.toggle('active', b.dataset.base === base);
            if (base !== 'cockpit') { try { localStorage.setItem(BASE_KEY, base); } catch (e) { /* not kept */ } }
            cockState();
            requestAnimationFrame(() => Float.reflow());
        }
        // Cockpit pressable while an aircraft is shown live, a recorded track
        // is shown, or RIDE can start (none shown; looked at every second)
        function cockState() {
            if (!cockBtn) return;
            const one = !!t3.liveHex(), rec = !one && t3.canReplay(), ride = !one && !rec && t3.canRide();
            cockBtn.disabled = !(now === 'cockpit' || one || rec || ride);
            cockBtn.title = now === 'cockpit' ? 'Out of the cockpit (Esc)'
                : one ? 'Ride in the aircraft shown live (drag: look round, double click: ahead)'
                : rec ? 'Ride in the track shown, played at ×1 (drag: look round)'
                : ride ? 'Ride arrivals and departures in turn (AUTO)' : 'Select an aircraft first (or wait for the routes)';
        }
        setInterval(cockState, 1000);
        t3.onCockpitOut = () => { if (now === 'cockpit') set('3d', false); };
        group.addEventListener('click', e => {
            const b = e.target.closest('.base-btn');
            if (b) set(b.dataset.base, true);
        });
        let first = 'tar1090';
        try { if (localStorage.getItem(BASE_KEY) === '3d') first = '3d'; } catch (e) { /* tar1090 */ }
        set(first, false);
    })();
    stats = Stats.mount($('statsBody'), {
        url: DATA + 'summary.json', historyUrl: DATA + 'go-arounds.json', timeZone, pollMs: SUMMARY_MS,
        detailUrl: 'stats.html' + (q.get('tz') ? '?tz=' + encodeURIComponent(q.get('tz')) : ''),
        seen: $('tkSeen'),
        onGa: () => ga.toggle(),
        onIncrease: () => {
            view.refresh();
            if (chimeOn) GoAroundView.chime();
        },
        onRunway: rwy => wind.update({ runway: rwy }),
        onRunwayNew: () => { if (chimeOn) GoAroundView.chime(null, 'runway'); },
    });
})(typeof window !== 'undefined' ? window : globalThis);
