// toganomon console: header (METAR / TAF / clocks), tar1090 map centred on
// the airport, LAST 24H (Stats), WIND (Wind), GO-AROUNDS (GoAroundView) and
// MOVEMENTS (Movements: a row shows that flight's trace on the map),
// TRACKED AIRCRAFT (Tracked: a row selects that aircraft on the map, its
// 3D shows it live in TRACK 3D) and TRACK 3D (Track3D: one movement in
// 3D, or aircraft live; while it is open a MOVEMENTS row shows that
// movement there too). The ground under the windows is the tar1090 map or
// TRACK 3D's SKY, every aircraft live (the tar1090 / 3D switch).
// Data, all from the same origin (docker/nginx.conf):
//   /toganomon/summary.json, /toganomon/go-arounds.json,
//   /toganomon/movements.json, /toganomon/tracks/         (toganomon.py)
//   /toganomon/track3d-map-<ICAO>.json and its images      (tools/make_track3d_map.py, optional)
//   /toganomon/metar.txt, /toganomon/taf.txt              (fetch_wx.py)
//   /tar1090/, its data/aircraft.json and data/traces/    (ultrafeeder)
// Query: ?tz=<IANA zone> for the second clock and the list (default: browser);
//        ?chime=0: no chime for a new go-around.
// The header shows how old the METAR is (amber after 90 min, red after 180)
// and marks an expired TAF (Wx, wx.js); a click on the TAF opens it in
// full, one change group a line.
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

    async function getText(url) {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) throw new Error(res.status);
        return (await res.text()).trim();
    }


    // WIND panel (wind.js); fed by loadAirport, loadWx and Stats' runway
    const wind = Wind.mount($('windBody'));
    let stats = { setAirport() {} };     // Stats.mount below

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
                $('icao').textContent = a.icao;
                document.title = `${a.icao} · toganomon console`;
            }
            if (!mapSet && a && a.arp) {
                $('map').src = mapUrl(a);
                mapSet = true;
            }
        } catch (e) { /* not written yet */ }
        if (!mapSet) setTimeout(loadAirport, 15000);
    }

    // the raw reports as last read; their age is redrawn every AGE_MS
    const wx = { metar: null, taf: null };
    const AGE_MS = 30000;
    const LEVEL_CLASS = { warn: 'stale-warn', alert: 'stale-alert' };

    function showAge() {
        const now = new Date();
        const metarAge = Wx.minutesSince(Wx.metarTime(wx.metar, now), now);
        const ml = wx.metar ? Wx.metarLevel(metarAge) : null;
        $('metarAge').textContent = wx.metar ? Wx.formatAge(metarAge) : '';
        $('metarAge').className = 'wx-age ' + (LEVEL_CLASS[ml] || '');
        const tl = wx.taf ? Wx.tafLevel(Wx.tafValidTo(wx.taf, now), now) : null;
        $('tafAge').textContent = tl === 'alert' ? 'EXPIRED' : '';
        $('tafAge').className = 'wx-age ' + (LEVEL_CLASS[tl] || '');
    }

    async function loadWx() {
        for (const kind of ['metar', 'taf']) {
            try {
                const t = await getText(DATA + kind + '.txt');
                wx[kind] = t || null;
                // the TAF one change group a line: shown as one line until opened
                $(kind).textContent = (kind === 'taf' && t ? Wx.tafLines(t).join('\n') : t) || '--';
                $(kind).title = t;
                if (kind === 'metar') wind.update({ metar: t });
            } catch (e) {
                wx[kind] = null;
                $(kind).textContent = 'NOT AVAILABLE';
            }
        }
        showAge();
    }

    // a click on the TAF opens it in full, one change group a line, and closes it
    $('tafLine').addEventListener('click', () => $('tafLine').classList.toggle('open'));

    Clock.start({ utc: $('clockUtc'), local: $('clockLocal'), label: $('clockLocalLabel'), timeZone });
    loadAirport();
    loadWx();
    setInterval(loadWx, WX_MS);
    setInterval(showAge, AGE_MS);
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
    // TRACK 3D: built when first opened (WebGL); opens today's list, or the
    // movement a MOVEMENTS row asked for. The ground map is named after the
    // airport, which may come after the window opened (it can open with the
    // page): setAirport then hands it over.
    t3 = (() => {
        const el = $('t3Float');
        if (!el || typeof Track3D === 'undefined' || typeof THREE === 'undefined') {
            return { show() {}, open() {}, setAirport() {}, live: null, liveHex: () => null, base: null, sky() {}, isBase: () => false };
        }
        let v = null, opened = false, pendingLive = null, pendingSky = false, baseWas = null;
        const mapOf = a => (a && a.icao ? `${DATA}track3d-map-${a.icao}.json` : null);
        // live (TRACKED AIRCRAFT's 3D, the picker's SKY) from tar1090's data
        const ensure = () => v || (v = Track3D.mount($('t3Body'), { base: DATA + 'tracks/', timeZone, map: mapOf(airport),
            aircraft: TAR1090_DATA + 'aircraft.json', traces: TAR1090_DATA + 'traces/', routes: ROUTES }));
        const win = Float.make(el, {
            key: 't3', button: $('t3Btn'), resizable: true,
            at: w => ({ left: Math.max(Float.MARGIN, (window.innerWidth - w.offsetWidth) / 2), top: top() }),
            onOpen: () => {
                ensure();
                if (pendingSky) { pendingSky = false; v.openSky(); }
                else if (pendingLive) { v.openLive(pendingLive); pendingLive = null; }
                else if (!opened) v.openDay(new Date().toISOString().slice(0, 10));
                opened = true;
            },
            onResize: () => { if (v) v.resize(); },
        });
        return {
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
                if (v) v.setMap(mapOf(a));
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
                    return;
                }
                if (!win.isPinned()) return;
                win.pin(false);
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
    const live3d = ac => t3.live({ hex: ac.hex, flight: Tracked.callsignOf(ac), reg: ac.r || null, type: ac.t || null });
    Tracked.mount($('tkBody'), {
        url: TAR1090_DATA + 'aircraft.json', routes: ROUTES, counts: $('tkCounts'),
        onSelect: ac => {
            if (t3.isBase() && Tracked.srcOf(ac) !== 'nopos') live3d(ac);
            else $('map').src = aircraftUrl(ac.hex, airport, zoomOf($('map').src));
        },
        onLive: t3.live ? live3d : null,
        liveHex: () => t3.liveHex(),
    });
    // The ground under the windows: tar1090 or TRACK 3D (pinned full size,
    // SKY). Remembered in the browser; with 3D the other windows stay
    // below TRACK 3D's tool row, the tar1090 map is hidden (still loaded).
    (() => {
        const group = $('baseGroup');
        if (!group || !t3.base) { if (group) group.hidden = true; return; }
        const t3el = $('t3Float');
        Float.configure({
            top: () => {
                if (!t3.isBase()) return null;
                const tools = t3el.querySelector('.t3-tools');
                return tools ? tools.getBoundingClientRect().bottom + 4 : null;
            },
        });
        function set(base, again) {
            const is3d = base === '3d';
            if (is3d && again && t3.isBase()) { t3.sky(); return; }
            document.body.classList.toggle('base-3d', is3d);
            t3.base(is3d);
            for (const b of group.querySelectorAll('.base-btn')) b.classList.toggle('active', b.dataset.base === base);
            try { localStorage.setItem(BASE_KEY, base); } catch (e) { /* not kept */ }
            requestAnimationFrame(() => Float.reflow());
        }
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
        onGa: () => ga.toggle(),
        onIncrease: () => {
            view.refresh();
            if (chimeOn) GoAroundView.chime();
        },
        onRunway: rwy => wind.update({ runway: rwy }),
    });
})(typeof window !== 'undefined' ? window : globalThis);
