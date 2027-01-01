// toganomon console: the TRACKED AIRCRAFT window. Every aircraft readsb
// receives now (aircraft.json), one row each: callsign, type, squawk,
// altitude (with an arrow when climbing or descending), ground speed. A header
// sorts by it (again: the other way).
//
//   const tk = Tracked.mount(element, {
//       url: '/tar1090/data/aircraft.json',   // polled every pollMs (2000)
//       routes: { base: '/toganomon/routes/' },  // optional: the route under the callsign
//                                             // (routes.js; Routes.create options or one made)
//       icao: 'RJFF',       // optional (or a function): the airport, marked in the routes
//       infoOf(hex) {},     // optional: { t } for the type (catch.json's aircraft, from the
//                           // aircraft database), or null; aircraft.json's own t comes first
//       counts: element,    // optional: gets the number of aircraft ("35")
//       onSelect(ac) {},    // a row was clicked (the aircraft.json entry)
//       onLive(ac) {},      // its 3D was clicked: the aircraft live in TRACK 3D;
//                           // without onLive there is no 3D
//       liveHex() {},       // the aircraft shown live (its row is marked), or null
//       marks(ac) {},       // more marks after the callsign, on its line: [{ text, title, className, onClick }]
//       rowClass(ac) {},    // a class for the row (a page's own colour), or null
//       onData(list, doc) {},   // each aircraft.json read (list: doc.aircraft)
//   });
//   -> { refresh(), render(), stop(), aircraft() }
//
// A line above the table says where the positions come from
// ("ADS-B 30 · MLAT 2 · NO POS 3").
//
// Where the position comes from: ADS-B (white), MLAT (purple, marked
// MLAT: coarser than ADS-B) or none (dimmed, NO POS: Mode S only; no 3D).
// With routes, the route (RJTT→RJFF) under the callsign, checked against
// the position as in MOVEMENTS and TRACK 3D: an amber "?" before it when
// the position or heading contradicts it, dimmed when there is no position.
// An aircraft just found (an ADS-B position, not heard in the last ten
// minutes) is shown at the top for a few seconds, blinking, then slides
// to its place. MLAT and NO POS never do: they are in their place from
// the start. Nothing is new on the first read or after a tab slept.
// Everything but mount() is DOM-free (tests/console_test.js).
(function (root) {
    'use strict';

    const SORTS = ['callsign', 'type', 'squawk', 'altitude', 'speed'];
    const HEADS = { callsign: 'Callsign', type: 'Type', squawk: 'Squawk', altitude: 'Alt', speed: 'Spd' };
    const RATE_ARROW = 250;          // ft/min: climbing or descending beyond this gets an arrow

    // readsb gives "ground" for alt_baro on the ground: 0; null when unknown
    function altOf(ac) {
        if (ac.alt_baro === 'ground') return 0;
        return typeof ac.alt_baro === 'number' ? ac.alt_baro : null;
    }

    // 'adsb' (adsb_icao, adsr, tisb...), 'mlat' or 'nopos'
    function srcOf(ac) {
        if (typeof ac.lat !== 'number' || typeof ac.lon !== 'number') return 'nopos';
        return ac.type === 'mlat' ? 'mlat' : 'adsb';
    }

    function srcCounts(list) {
        const n = { adsb: 0, mlat: 0, nopos: 0 };
        for (const ac of list) n[srcOf(ac)]++;
        return n;
    }

    // for the window's title: the number of aircraft
    function countsText(list) {
        return list.length ? String(list.length) : '';
    }

    // for the line above the table: where the positions come from
    function srcText(list) {
        if (!list.length) return '';
        const n = srcCounts(list);
        return `ADS-B ${n.adsb} · MLAT ${n.mlat} · NO POS ${n.nopos}`;
    }

    // the callsign without spaces; null for none or "@@@@@@@@" (an empty one)
    function callsignOf(ac) {
        const f = typeof ac.flight === 'string' ? ac.flight.trim() : '';
        return f && !/^@+$/.test(f) ? f : null;
    }

    // the type: aircraft.json's own t (readsb with --db-file), else infoOf's
    // (catch.json's aircraft); null when neither knows it
    function typeOf(ac, infoOf) {
        if (typeof ac.t === 'string' && ac.t) return ac.t;
        const i = infoOf && ac.hex ? infoOf(String(ac.hex).toLowerCase()) : null;
        return i && typeof i.t === 'string' && i.t ? i.t : null;
    }

    // sort value: what is unknown goes last in ascending order
    function sortValue(ac, key, infoOf) {
        switch (key) {
        case 'callsign': return callsignOf(ac) || 'ZZZZZZZZ';
        case 'type': return typeOf(ac, infoOf) || 'ZZZZ';
        case 'squawk': return ac.squawk || '9999';
        case 'altitude': { const a = altOf(ac); return a === null ? Infinity : a; }
        case 'speed': return typeof ac.gs === 'number' ? ac.gs : -1;
        default: return 0;
        }
    }

    // a sorted copy; equal values keep the order they came in
    function sortList(list, key, order, infoOf) {
        const s = order === 'desc' ? -1 : 1;
        return list.map((ac, i) => [sortValue(ac, key, infoOf), i, ac])
            .sort((a, b) => (a[0] < b[0] ? -s : a[0] > b[0] ? s : a[1] - b[1]))
            .map(x => x[2]);
    }

    // what a row shows. arrow: 'up' / 'down' beyond RATE_ARROW, 'level' within it
    // (a page may mark it; the window here does not), null on the ground or
    // without an altitude or a climb rate; type "----" when unknown
    // a climb rate (ft/min) -> 'up' / 'down' beyond RATE_ARROW, 'level' within it,
    // null when unknown (also FLIGHT's V/S)
    function vsMark(rate) {
        if (typeof rate !== 'number' || !isFinite(rate)) return null;
        return Math.abs(rate) > RATE_ARROW ? (rate > 0 ? 'up' : 'down') : 'level';
    }
    function rowOf(ac, infoOf) {
        const alt = altOf(ac);
        const arrow = alt !== null && ac.alt_baro !== 'ground' ? vsMark(ac.baro_rate) : null;
        return {
            callsign: callsignOf(ac) || '---',
            type: typeOf(ac, infoOf) || '----',
            squawk: ac.squawk || '---',
            alt: ac.alt_baro === 'ground' ? 'GND' : alt !== null ? String(ac.alt_baro) : '---',
            arrow,
            speed: typeof ac.gs === 'number' ? `${Math.round(ac.gs)}k` : '---',
            src: srcOf(ac),
        };
    }

    // Just found: an aircraft with an ADS-B position not seen for AGAIN_MS,
    // kept at the top for NEW_MS; none when the reads before were missed
    // for QUIET_MS (the first read, a tab that slept), at most NEW_MAX a read.
    const NEW_MS = 4000;
    const AGAIN_MS = 10 * 60 * 1000;
    const QUIET_MS = 30 * 1000;
    const NEW_MAX = 3;
    // seen: Map hex -> last seen (ms), updated; fresh: Map hex -> until (ms),
    // updated; last: the read before (ms) or 0 -> the hexes just found.
    function noteNew(seen, fresh, list, now, last) {
        const quiet = !last || now - last > QUIET_MS;
        const found = [];
        for (const ac of list || []) {
            const h = ac && ac.hex ? String(ac.hex).toLowerCase() : null;
            if (!h) continue;
            const before = seen.get(h);
            if (!quiet && srcOf(ac) === 'adsb' && (before === undefined || now - before > AGAIN_MS)
                && found.length < NEW_MAX) {
                found.push(h);
                fresh.set(h, now + NEW_MS);
            }
            seen.set(h, now);
        }
        for (const [h, t] of seen) if (now - t > AGAIN_MS) seen.delete(h);
        for (const [h, t] of fresh) if (t <= now) fresh.delete(h);
        return found;
    }

    // sorted (sortList's) with the ones in fresh still on time first
    function newOnTop(sorted, fresh, now) {
        const isNew = ac => ac && ac.hex && (fresh.get(String(ac.hex).toLowerCase()) || 0) > now;
        return sorted.filter(isNew).concat(sorted.filter(ac => !isNew(ac)));
    }

    function mount(el, options) {
        const o = Object.assign({ url: '/tar1090/data/aircraft.json', pollMs: 2000 }, options || {});
        let list = [], key = 'altitude', order = 'asc', timer = null, failed = false, read = false;
        const seen = new Map(), fresh = new Map();
        let lastRead = 0, onTop = new Set();
        let rt = null;
        if (o.routes && typeof root.Routes !== 'undefined') {
            rt = typeof o.routes.get === 'function' ? o.routes : root.Routes.create(Object.assign({}, o.routes, { onLoad: () => render() }));
        }

        el.classList.add('tk-view');
        const srcs = document.createElement('div');
        srcs.className = 'tk-srcs';
        srcs.hidden = true;
        const wrap = document.createElement('div');
        wrap.className = 'tk-list';
        const table = document.createElement('table');
        table.className = 'tk-table';
        const head = document.createElement('tr');
        const inds = {};
        for (const k of SORTS) {
            const th = document.createElement('th');
            th.textContent = HEADS[k];
            if (k === 'altitude') th.className = 'tk-alt';
            inds[k] = document.createElement('span');
            inds[k].className = 'tk-sort';
            th.append(inds[k]);
            th.addEventListener('click', () => {
                if (key === k) order = order === 'asc' ? 'desc' : 'asc';
                else { key = k; order = 'asc'; }
                render();
            });
            head.append(th);
        }
        const thead = document.createElement('thead');
        thead.append(head);
        const tbody = document.createElement('tbody');
        table.append(thead, tbody);
        wrap.append(table);
        el.append(srcs, wrap);

        function message(text, error) {
            const tr = document.createElement('tr');
            const td = document.createElement('td');
            td.colSpan = SORTS.length;
            td.className = error ? 'tk-msg error' : 'tk-msg';
            td.textContent = text;
            tr.append(td);
            tbody.replaceChildren(tr);
        }

        function cell(text, className) {
            const td = document.createElement('td');
            if (className) td.className = className;
            td.textContent = text;
            return td;
        }

        function render() {
            for (const k of SORTS) inds[k].textContent = k === key ? (order === 'asc' ? ' ▲' : ' ▼') : '';
            if (o.counts) o.counts.textContent = countsText(list);
            srcs.textContent = srcText(list);
            srcs.hidden = !srcs.textContent;
            if (failed) { message('⚠️ DATA ERROR', true); return; }
            if (!read) { message('Awaiting data…'); return; }
            if (!list.length) { message('No aircraft in range'); return; }
            const live = o.liveHex ? o.liveHex() : null;
            const rows = [];
            const now = Date.now();
            // where each row was, to slide the ones that leave the top
            const was = new Map([...tbody.children].filter(x => x.dataset.hex)
                .map(x => [x.dataset.hex, x.getBoundingClientRect().top]));
            const wasTop = onTop;
            onTop = new Set();
            for (const ac of newOnTop(sortList(list, key, order, o.infoOf), fresh, now)) {
                const r = rowOf(ac, o.infoOf);
                const tr = document.createElement('tr');
                const hex = ac.hex ? String(ac.hex).toLowerCase() : '';
                if (hex) tr.dataset.hex = hex;
                if (hex && (fresh.get(hex) || 0) > now) { tr.classList.add('tk-new'); onTop.add(hex); }
                const first = cell(r.callsign, 'tk-callsign');
                const ac2 = altCell(r);
                const alt = cell(ac2.text, 'tk-alt');
                const mark = document.createElement('b');
                mark.className = 'tk-vs' + (ac2.cls ? ' ' + ac2.cls : '');   // not .tk-mark: the callsign's marks
                mark.textContent = ac2.mark;
                alt.append(mark);
                tr.append(first, cell(r.type, r.type === '----' ? 'tk-type none' : 'tk-type'), cell(r.squawk), alt, cell(r.speed));

                // where the position comes from
                if (r.src !== 'adsb') {
                    const b = document.createElement('span');
                    b.className = 'tk-src ' + r.src;
                    b.textContent = r.src === 'mlat' ? 'MLAT' : 'NO POS';
                    b.title = r.src === 'mlat' ? 'MLAT position (coarser than ADS-B)' : 'no position (Mode S only)';
                    first.append(b);
                    if (r.src === 'nopos') tr.classList.add('tk-nopos');
                }
                // the page's own marks, on the callsign's line (the route is the second)
                for (const m of (o.marks ? o.marks(ac) || [] : [])) {
                    const s = document.createElement('span');
                    s.className = 'tk-mark' + (m.className ? ' ' + m.className : '');
                    s.textContent = m.text;
                    if (m.title) s.title = m.title;
                    if (m.onClick) s.addEventListener('click', e => { e.stopPropagation(); m.onClick(ac); });
                    first.append(s);
                }
                // the route (routes.js), checked against the position
                const cs = callsignOf(ac);
                const legs = rt && rt.ready() && cs ? rt.get(cs) : null;
                if (Array.isArray(legs)) {
                    const s = document.createElement('span');
                    const pos = r.src !== 'nopos' ? { lat: ac.lat, lon: ac.lon, track: ac.track } : null;
                    const mark = rt.mark(rt.check(legs, pos));
                    s.className = 'tk-route ' + mark;
                    const icao = typeof o.icao === 'function' ? o.icao() : o.icao;
                    root.Routes.fill(s, rt.parts(legs, icao || null), mark === 'odd');
                    if (mark === 'odd') s.title = 'the position or heading does not fit this route (timetable data: it may be another flight)';
                    if (mark === 'unverified') s.title = 'not checked: no position (timetable data)';
                    first.append(s);
                }
                // 3D: the aircraft live in TRACK 3D (a blank keeps the callsigns in line)
                if (o.onLive) {
                    const b = document.createElement('span');
                    b.className = 'tk-3d';
                    b.textContent = '3D';
                    if (r.src !== 'nopos' && ac.hex) {
                        b.title = 'show it live in TRACK 3D';
                        b.addEventListener('click', e => {
                            e.stopPropagation();
                            o.onLive(ac);
                            for (const x of tbody.querySelectorAll('tr.tk-live')) x.classList.remove('tk-live');
                            tr.classList.add('tk-live');
                        });
                    } else {
                        b.classList.add('blank');
                    }
                    first.prepend(b);
                    if (live && ac.hex && ac.hex.toLowerCase() === live) tr.classList.add('tk-live');
                }
                const rc = o.rowClass ? o.rowClass(ac) : null;
                if (rc) tr.classList.add(rc);
                if (o.onSelect && ac.hex) tr.addEventListener('click', () => o.onSelect(ac));
                rows.push(tr);
            }
            tbody.replaceChildren(...rows);
            // a row that was on top as new slides from there to its place,
            // over the rows it passes (an opaque ground), which move up
            // together with it
            const leaving = rows.filter(tr => wasTop.has(tr.dataset.hex) && !onTop.has(tr.dataset.hex));
            const still = root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches;
            if (leaving.length && !still) {
                for (const tr of rows) {
                    const h = tr.dataset.hex;
                    if (!h || !was.has(h) || typeof tr.animate !== 'function') continue;
                    const dy = was.get(h) - tr.getBoundingClientRect().top;
                    if (Math.abs(dy) < 1) continue;
                    if (leaving.includes(tr)) tr.classList.add('tk-slide');
                    const a = tr.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 700, easing: 'ease-in-out' });
                    a.onfinish = () => tr.classList.remove('tk-slide');
                }
            }
        }

        async function refresh() {
            let doc = null;
            try {
                const res = await fetch(o.url, { cache: 'no-store' });
                if (!res.ok) throw new Error(res.status);
                doc = await res.json();
                list = Array.isArray(doc.aircraft) ? doc.aircraft : [];
                failed = false;
                read = true;
                const t = Date.now();
                noteNew(seen, fresh, list, t, lastRead);
                lastRead = t;
            } catch (e) {
                failed = true;
            }
            render();
            if (doc && o.onData) o.onData(list, doc);
        }

        refresh();
        if (o.pollMs > 0) timer = setInterval(refresh, o.pollMs);
        return {
            refresh,
            render,
            stop() { if (timer) clearInterval(timer); timer = null; },
            aircraft: () => list,
        };
    }

    // the altitude cell: the number with thousands commas (right-aligned
    // alone), then the mark in a column of its own: up / down / level, as
    // in the pocket pages (they use MARKS too); triangles: an arrow's way is hard to see small
    const MARKS = { up: '\u25b2', down: '\u25bc', level: '-' };
    function altCell(r) {
        const text = /^-?\d+$/.test(r.alt) ? Number(r.alt).toLocaleString('en-US') : r.alt;
        return { text, mark: MARKS[r.arrow] || '', cls: MARKS[r.arrow] ? r.arrow : '' };
    }

    const Tracked = { mount, altOf, altCell, MARKS, vsMark, srcOf, srcCounts, countsText, srcText, callsignOf, typeOf, sortList, rowOf, noteNew, newOnTop,
        NEW_MS, AGAIN_MS, QUIET_MS, NEW_MAX };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Tracked;
        return;
    }
    root.Tracked = Tracked;
})(typeof window !== 'undefined' ? window : globalThis);
