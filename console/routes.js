// toganomon console: a flight's route (where from, the stops, where to) by
// callsign, from the files tools/make_routes.py writes (VRS standing data,
// CC0). They are looked up on your own web server: no callsign or position
// is sent anywhere.
//
//   const rt = Routes.create({
//       base: '/routes/',       // the directory of make_routes.py's files
//       codes: 'icao',          // shown as 'icao' (RJFF) or 'iata' (FUK): the
//                               // viewer's pick (Routes.setCodes, remembered) wins,
//                               // then make_routes.py --codes (index.json), then this
//       onLoad() {},            // more routes arrived: draw again
//   });
//   rt.ready()           -> true once index.json was read: without the files
//                           there are no routes, and nothing need show them
//   rt.get('JAL300  ')   -> ['RJFF', 'RJTT'], null (no route), undefined (loading)
//   rt.text(legs)        -> 'RJFF→RJTT' (or 'FUK→HND')
//   rt.parts(legs, 'RJFF') -> [{ text: 'RJFF', home: true }, { text: 'RJTT', home: false }]
//   Routes.fill(el, parts, suffix)  writes them into el, the home airport
//                           in <span class="rt-home"> (a little brighter, the CSS's)
//   rt.check(legs, { lat, lon, track })  -> true / false (far off it) / null (cannot tell)
//   rt.mark(check)       -> 'ok' | 'odd' | 'unverified', and Routes.PREFIX[mark]
//                           (text before the route: '? ' when odd)
//
// The routes are timetable data: a flight can fly something else (an
// extra flight, a changed schedule), hence check(). Three states, two marks
// (design memo v1.3, 9-1): consistent with the position ('ok', shown as
// is; not proof, only no contradiction), contradicted ('odd': an amber '?'
// before the route, which a cut-off route keeps; the route itself in its
// usual colour) and not checked ('unverified', dimmed: no position, an
// airport without one). A number loses its
// leading zeros ("SKY003" is SKY 3), as make_routes.py writes them.
// Routes.setCodes(c) changes the codes everywhere on the page and keeps
// the choice in the browser (localStorage); every Routes.create() hears it.
// Everything but create() and the code choice is DOM-free (tests/console_test.js).
(function (root) {
    'use strict';

    const CODES_KEY = 'toganomon.routes.codes';
    const EVENT = 'toganomon-routes-codes';
    const KM_PER_RAD = 6371;
    const NEAR_KM = 250;         // check(): this far off every leg's great circle is off the route,
    const LONG_LEG = 0.15;       // ... or this share of the leg's length when more: airways stray
                                 // far from the great circle on long legs (GTI8530 HKG-ANC 7.6%,
                                 // CSS182 ANC-EHU over Japan 12.3%; measured at midday 2026-12-05)
    const ENDS_KM = 60;          // ... or this far beyond a leg's ends
    const HEAD_TOL = 100;        // ... or heading this far from the next airport (deg)
    const ARRIVING_KM = 60;      // no heading check this close to the next airport (vectors)
                                 // or to the leg's start (a departure turning out, ANA1277 RWY16 for RJCC)

    // 'JAL300  ' -> { code: 'JAL', num: '300' }; null for no airline callsign
    function parse(callsign) {
        const m = /^([A-Z]{3})0*(\d{1,5}[A-Z]{0,2})$/.exec(String(callsign || '').trim().toUpperCase());
        if (!m) return null;
        return { code: m[1], num: m[2] };
    }

    // ['RJFF', 'RJTT'] -> 'RJFF→RJTT'; codes 'iata' uses the IATA code where
    // airports has one
    function text(legs, airports, codes) {
        if (!Array.isArray(legs) || !legs.length) return '';
        return legs.map(a => (codes === 'iata' && airports && airports[a] && airports[a][0]) || a).join('→');
    }

    // The airports of a route as text() writes them, each marked home when
    // it is the airport the page is for (home: an ICAO code, may be null)
    function parts(legs, airports, codes, home) {
        if (!Array.isArray(legs)) return [];
        return legs.map(a => ({ text: text([a], airports, codes), home: !!home && a === home }));
    }
    // parts into el (its text replaced): 'RJTT→' then the home one in a span;
    // odd (true): an amber '?' first (span.rt-odd), kept when the route is cut
    function fill(el, ps, odd) {
        const doc = el.ownerDocument;
        el.textContent = '';
        if (odd) {
            const q = doc.createElement('span');
            q.className = 'rt-odd';
            q.textContent = '?';
            el.append(q, ' ');
        }
        ps.forEach((p, i) => {
            if (i) el.append('→');
            if (p.home) {
                const s = doc.createElement('span');
                s.className = 'rt-home';
                s.textContent = p.text;
                el.append(s);
            } else el.append(p.text);
        });
    }

    const rad = d => d * Math.PI / 180;
    // great-circle distance (km) and initial bearing (deg) from p to q ([lat, lon])
    function dist(p, q) {
        const [a1, o1, a2, o2] = [rad(p[0]), rad(p[1]), rad(q[0]), rad(q[1])];
        const h = Math.sin((a2 - a1) / 2) ** 2 + Math.cos(a1) * Math.cos(a2) * Math.sin((o2 - o1) / 2) ** 2;
        return 2 * KM_PER_RAD * Math.asin(Math.min(1, Math.sqrt(h)));
    }
    function bearing(p, q) {
        const [a1, o1, a2, o2] = [rad(p[0]), rad(p[1]), rad(q[0]), rad(q[1])];
        const y = Math.sin(o2 - o1) * Math.cos(a2);
        const x = Math.cos(a1) * Math.sin(a2) - Math.sin(a1) * Math.cos(a2) * Math.cos(o2 - o1);
        return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
    }
    const angDiff = (a, b) => Math.abs(((a - b) % 360 + 540) % 360 - 180);

    // Is an aircraft at pos ({ lat, lon, track }) plausibly flying legs?
    // true when it is near one leg (its great circle and between its ends)
    // and, unless close to that leg's ends, heading roughly for it; false
    // when near none; null without a position or the airports' positions.
    function check(legs, airports, pos) {
        if (!Array.isArray(legs) || legs.length < 2 || !pos || !Number.isFinite(pos.lat) || !Number.isFinite(pos.lon)) return null;
        const P = [pos.lat, pos.lon];
        let known = false;
        for (let i = 0; i + 1 < legs.length; i++) {
            const A = airports && airports[legs[i]], B = airports && airports[legs[i + 1]];
            if (!A || !B || !Number.isFinite(A[1]) || !Number.isFinite(B[1])) continue;
            known = true;
            const a = [A[1], A[2]], b = [B[1], B[2]];
            const dAB = dist(a, b), dAP = dist(a, P), dPB = dist(P, b);
            // cross-track and along-track distances (km) from the leg's great circle
            const xt = Math.asin(Math.max(-1, Math.min(1,
                Math.sin(dAP / KM_PER_RAD) * Math.sin(rad(bearing(a, P) - bearing(a, b)))))) * KM_PER_RAD;
            const at = Math.acos(Math.max(-1, Math.min(1, Math.cos(dAP / KM_PER_RAD) / Math.cos(xt / KM_PER_RAD)))) * KM_PER_RAD
                * (angDiff(bearing(a, P), bearing(a, b)) <= 90 ? 1 : -1);
            if (Math.abs(xt) > Math.max(NEAR_KM, LONG_LEG * dAB) || at < -ENDS_KM || at > dAB + ENDS_KM) continue;
            if (dPB > ARRIVING_KM && dAP > ARRIVING_KM && Number.isFinite(pos.track) && angDiff(pos.track, bearing(P, b)) > HEAD_TOL) continue;
            return true;
        }
        return known ? false : null;
    }

    // check()'s answer as a state: 'ok', 'odd' (contradicted) or 'unverified'
    const mark = c => (c === true ? 'ok' : c === false ? 'odd' : 'unverified');
    const PREFIX = { ok: '', odd: '? ', unverified: '' };

    // For MOVEMENTS: is the route one of an arrival at (kind 'arr') or a
    // departure from (kind 'dep') icao? null when it cannot tell.
    function fits(legs, kind, icao) {
        if (!Array.isArray(legs) || legs.length < 2 || !icao) return null;
        if (kind === 'arr') return legs.slice(1).includes(icao);
        if (kind === 'dep') return legs.slice(0, -1).includes(icao);
        return null;
    }

    // the codes picked in this browser ('icao' / 'iata'), else the default
    function codesOf(fallback) {
        try {
            const v = root.localStorage.getItem(CODES_KEY);
            if (v === 'icao' || v === 'iata') return v;
        } catch (e) { /* not kept */ }
        return fallback === 'iata' ? 'iata' : 'icao';
    }
    function setCodes(c) {
        if (c !== 'icao' && c !== 'iata') return;
        try { root.localStorage.setItem(CODES_KEY, c); } catch (e) { /* not kept */ }
        if (root.dispatchEvent && typeof CustomEvent === 'function') root.dispatchEvent(new CustomEvent(EVENT, { detail: c }));
    }

    function create(options) {
        const o = Object.assign({ base: 'routes/', codes: 'icao', onLoad: null }, options || {});
        const base = o.base.endsWith('/') ? o.base : o.base + '/';
        const airlines = new Map();      // code -> { num: 'A-B' } | null (none) | Promise (loading)
        let airports = null, ready = false;
        let codes = codesOf(o.codes);
        const changed = () => { if (o.onLoad) o.onLoad(); };
        const getJson = url => fetch(url, { cache: 'no-cache' }).then(r => (r.ok ? r.json() : null)).catch(() => null);
        getJson(base + 'index.json').then(ix => {
            if (!ix || typeof ix !== 'object') return;          // no routes here
            codes = codesOf(ix.codes === 'iata' || ix.codes === 'icao' ? ix.codes : o.codes);
            return getJson(base + 'airports.json').then(d => {
                airports = d && typeof d === 'object' ? d : {};
                ready = true;
                changed();
            });
        });
        if (root.addEventListener) root.addEventListener(EVENT, e => { codes = e.detail; if (ready) changed(); });

        function get(callsign) {
            const c = ready ? parse(callsign) : null;
            if (!c) return ready ? null : undefined;
            const have = airlines.get(c.code);
            if (have === undefined) {
                airlines.set(c.code, getJson(base + c.code + '.json').then(d => {
                    airlines.set(c.code, d && typeof d === 'object' ? d : null);
                    changed();
                }));
                return undefined;
            }
            if (have === null) return null;
            if (typeof have.then === 'function') return undefined;
            const r = have[c.num];
            return typeof r === 'string' ? r.split('-') : null;
        }
        return {
            ready: () => ready,
            get,
            text: legs => text(legs, airports, codes),
            parts: (legs, home) => parts(legs, airports, codes, home),
            check: (legs, pos) => check(legs, airports, pos),
            fits,
            mark,
            codes: () => codes,
            setCodes,
        };
    }

    const Routes = { create, parse, text, parts, fill, check, mark, PREFIX, fits, dist, bearing, setCodes, codesOf, CODES_KEY };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Routes;
        return;
    }
    root.Routes = Routes;
})(typeof window !== 'undefined' ? window : globalThis);
