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
// the position as in MOVEMENTS and TRACK 3D: "?" in amber when the
// position or heading contradicts it, dimmed when there is no position.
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
    function rowOf(ac, infoOf) {
        const alt = altOf(ac);
        let arrow = null;
        if (alt !== null && ac.alt_baro !== 'ground' && typeof ac.baro_rate === 'number') {
            arrow = Math.abs(ac.baro_rate) > RATE_ARROW ? (ac.baro_rate > 0 ? 'up' : 'down') : 'level';
        }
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

    function mount(el, options) {
        const o = Object.assign({ url: '/tar1090/data/aircraft.json', pollMs: 2000 }, options || {});
        let list = [], key = 'altitude', order = 'asc', timer = null, failed = false, read = false;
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
            for (const ac of sortList(list, key, order, o.infoOf)) {
                const r = rowOf(ac, o.infoOf);
                const tr = document.createElement('tr');
                const first = cell(r.callsign, 'tk-callsign');
                const alt = cell(r.alt);
                if (r.arrow === 'up' || r.arrow === 'down') {
                    const a = document.createElement('span');
                    a.className = r.arrow === 'up' ? 'tk-up' : 'tk-down';
                    a.textContent = r.arrow === 'up' ? '▲' : '▼';
                    alt.append(a);
                }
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
                    root.Routes.fill(s, rt.parts(legs, icao || null), root.Routes.SUFFIX[mark]);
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

    const Tracked = { mount, altOf, srcOf, srcCounts, countsText, srcText, callsignOf, typeOf, sortList, rowOf };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Tracked;
        return;
    }
    root.Tracked = Tracked;
})(typeof window !== 'undefined' ? window : globalThis);
