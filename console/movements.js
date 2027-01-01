// toganomon console: the MOVEMENTS window. The arrivals, departures and
// go-arounds of the last 24 hours (movements.json written by toganomon.py),
// newest first, with a filter (ALL / ARR / DEP / G/A) and a search box. A go-around is one
// row of its own (kind "ga"), OVER RWY or ON FINAL ("final"), neither an
// arrival nor a departure.
//
//   const mv = Movements.mount(element, {
//       url: '/toganomon/movements.json',   // polled every pollMs (60000; 0 = no polling)
//       timeZone: 'Asia/Tokyo',             // times in the list (default UTC)
//       onSelect(m, view) {},   // a row was clicked: view = Movements.mapView(m, now);
//                               // (null, null) to go back to the live map
//       onGa(id) {},        // the ▸ of a go-around row was clicked (go-around id)
//       onNew(list) {},     // movements recorded since the last poll, oldest
//                           // first (Movements.newMovements); not on the first
//       onFirst(doc) {},    // the first movements.json read (Movements.lastEvent)
//       routes: { base: '/routes/', codes: 'icao' },   // optional: a ROUTE column
//       icao: 'RJFF',       // the airport (with routes: does a route fit the row?);
//                           // or a function giving it, when it is known only later
//   });
//   -> { refresh(), stop() }
//
// A row's flight on the tar1090 map: Movements.mapView(m, now) gives the
// tar1090 query. Once the part of the flight to show has passed, that is
// tar1090's history view (Movements.traceParams: icao, showTrace,
// startTime, endTime), which is loaded once and not updated. While it is
// still going on (a departure climbing out), it is the aircraft selected
// on the live map (icao only), whose track keeps growing. While a flight
// is shown, a line above the list says so, with a button back to the live
// map.
// The search box keeps the rows whose callsign, hex, type, registration or
// runway contain every word typed (case ignored, e.g. "ana 34"); the tabs
// count what it keeps. Esc or × clears it.
// The list has a line for each day (in timeZone).
// With routes (console/routes.js loaded, tools/make_routes.py's files): a
// ROUTE column, the whole route (RJTT→RJFF, the stops too); a route that
// does not fit the row (an arrival whose route does not end here) gets
// "?" in amber; one that cannot be checked (no airport given) is dimmed.
// The codes (ICAO / IATA) follow the page's pick (TRACK 3D's ICAO / IATA).
// The search also looks in the route.
// Everything but mount() is DOM-free (tests/console_test.js).
(function (root) {
    'use strict';

    const FILTERS = ['ALL', 'ARR', 'DEP', 'G/A'];
    const KINDS = { arr: 'ARR', dep: 'DEP', ga: 'G/A' };
    // The part of the flight a row shows: the approach before an arrival,
    // the climb after a departure (seconds); a go-around both.
    const TRACE_BEFORE_ARR_S = 15 * 60;
    const TRACE_AFTER_ARR_S = 3 * 60;
    const TRACE_BEFORE_DEP_S = 3 * 60;
    const TRACE_AFTER_DEP_S = 15 * 60;

    const pad = n => String(n).padStart(2, '0');

    function hhmm(t, timeZone) {
        return new Intl.DateTimeFormat('en-GB', {
            timeZone: timeZone || 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
        }).format(new Date(t * 1000));
    }

    // "2026-11-24 TUE" in timeZone (the list's day lines)
    function dayText(t, timeZone) {
        const p = {};
        for (const x of new Intl.DateTimeFormat('en-US', {
            timeZone: timeZone || 'UTC', year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short',
        }).formatToParts(new Date(t * 1000))) p[x.type] = x.value;
        return `${p.year}-${p.month}-${p.day} ${p.weekday.toUpperCase()}`;
    }

    // A final's row (an arrival, or the go-around it turned into) is shown
    // and known by its gate time, the same while it is open and after; any
    // other row by its own time.
    function byGate(m) {
        return (m.kind === 'arr' || m.kind === 'ga') && typeof m.gate_t === 'number';
    }
    function shownT(m) {
        return byGate(m) ? m.gate_t : m.t;
    }
    function idOf(m) {
        return byGate(m) ? `${m.hex}|gate|${m.gate_t}` : `${m.t}|${m.kind}|${m.hex}`;
    }

    // The rows of aircraft that went around, from the go-around to an hour
    // after it (the time its outcome is looked for): the ids (idOf) of the
    // G/A row and the ones after, so the next landing is easy to find.
    const AFTER_GA_S = 3600;
    function afterGa(rows) {
        const gas = (rows || []).filter(m => m && m.kind === 'ga' && m.hex);
        const out = new Set();
        for (const m of rows || []) {
            if (!m || !m.hex) continue;
            const t = shownT(m);
            if (gas.some(g => g.hex === m.hex && t >= shownT(g) && t <= shownT(g) + AFTER_GA_S)) out.add(idOf(m));
        }
        return out;
    }

    // The list's items, in order: {day} before the first movement of each day, then {m}.
    function withDays(rows, timeZone) {
        const out = [];
        let last = null;
        for (const m of rows) {
            const day = dayText(shownT(m), timeZone);
            if (day !== last) out.push({ day });
            last = day;
            out.push({ m });
        }
        return out;
    }

    // The line above the list while a flight is on the map (LIVE: updating;
    // TRACE: the history, as loaded).
    function showingText(m, timeZone, live) {
        const c = cells(m, timeZone);
        return `MAP: ${c.flight} ${c.dir} ${c.time} · ${live ? 'LIVE' : 'TRACE'}`;
    }

    // Does m match every word of query (case ignored)? An empty query matches all.
    function matches(m, query, extra) {
        const words = String(query || '').toUpperCase().split(/\s+/).filter(Boolean);
        if (!words.length) return true;
        const hay = [m.flight, m.hex, m.type, m.reg, m.rwy, extra].filter(Boolean)
            .map(x => String(x).toUpperCase()).join(' ');
        return words.every(w => hay.includes(w));
    }

    // Movements to list for a filter and a search (optional), and the count
    // for each filter within the search. routeOf(m) (optional): more text to
    // search, the route.
    function view(doc, filter, query, routeOf) {
        const all = (doc && Array.isArray(doc.movements) ? doc.movements : [])
            .filter(m => m && typeof m.t === 'number' && m.kind in KINDS && matches(m, query, routeOf ? routeOf(m) : ''))
            .sort((a, b) => shownT(b) - shownT(a));
        const counts = {
            ALL: all.length,
            ARR: all.filter(m => m.kind === 'arr').length,
            DEP: all.filter(m => m.kind === 'dep').length,
            'G/A': all.filter(m => m.kind === 'ga').length,
        };
        const kind = { ARR: 'arr', DEP: 'dep', 'G/A': 'ga' }[filter];
        return { rows: kind ? all.filter(m => m.kind === kind) : all, counts };
    }

    // The cells of one row: time, ARR/DEP/G/A and runway, callsign (hex
    // without one), type, registration, position source (ADS-B / MLAT).
    function cells(m, timeZone) {
        return {
            time: hhmm(shownT(m), timeZone),
            dir: KINDS[m.kind] || '?',
            rwy: m.rwy || '--',
            flight: m.flight || (m.hex ? m.hex.toUpperCase() : '--'),
            type: m.type || '',
            reg: m.reg || '',
            src: m.src === 'mlat' ? 'MLAT' : 'ADS-B',
        };
    }

    // tar1090 query for the movement's flight: its trace of that UTC day,
    // limited to the approach or the climb (kept inside the day).
    function traceParams(m) {
        const before = m.kind === 'dep' ? TRACE_BEFORE_DEP_S : TRACE_BEFORE_ARR_S;
        const after = traceAfter(m);
        const t = new Date(m.t * 1000);
        const day = Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate()) / 1000;
        const clock = s => {
            const d = new Date(s * 1000);
            return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
        };
        const start = Math.max(day, Math.floor(m.t - before));
        const end = Math.min(day + 86399, Math.ceil(m.t + after));
        return {
            icao: String(m.hex || '').toLowerCase(),
            showTrace: `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`,
            startTime: clock(start),
            endTime: clock(end),
        };
    }

    function traceAfter(m) {
        return m.kind === 'arr' ? TRACE_AFTER_ARR_S : TRACE_AFTER_DEP_S;
    }

    // {live, params}: live (icao only) while the movement's window is not
    // over yet at now (seconds), else the history view of the window.
    function mapView(m, now) {
        const trace = traceParams(m);
        const after = traceAfter(m);
        return now < m.t + after ? { live: true, params: { icao: trace.icao } } : { live: false, params: trace };
    }

    // Same movement (to keep the selected row across polls).
    // Movements in doc that were not in prev (the poll before), oldest first:
    // at most NEW_MAX, none older than NEW_MAX_AGE_S before doc.now (a tab
    // that slept does not replay an hour). None on the first poll. An
    // arrival that turned into a go-around is new as a go-around; one that
    // was only decided is not new.
    const NEW_MAX = 4;
    const NEW_MAX_AGE_S = 5 * 60;
    function newMovements(prev, doc) {
        if (!prev || !doc) return [];
        const old = new Map(view(prev, 'ALL').rows.map(m => [idOf(m), m.kind]));
        const now = typeof doc.now === 'number' ? doc.now : null;
        const fresh = m => !old.has(idOf(m)) || (m.kind === 'ga' && old.get(idOf(m)) !== 'ga');
        return view(doc, 'ALL').rows
            .filter(m => fresh(m) && (now === null || now - m.t <= NEW_MAX_AGE_S))
            .sort((a, b) => a.t - b.t)
            .slice(-NEW_MAX);
    }

    // What RWY/WIND shows for a new movement: { end, kind, text }. A
    // go-around is kind 'ga' (OVER RWY) or 'missed' (ON FINAL: the final
    // blinks, no aircraft).
    function pulseOf(m, timeZone) {
        const who = m.flight || (m.hex ? m.hex.toUpperCase() : '?');
        const at = hhmm(m.t, timeZone);
        if (m.kind === 'ga') {
            return { end: m.rwy, kind: m.final ? 'missed' : 'ga',
                     text: `GO-AROUND ${m.final ? 'ON FINAL' : 'OVER RWY'}\n${who} RWY${m.rwy} ${at}` };
        }
        return { end: m.rwy, kind: m.kind, text: `${who} ${m.kind.toUpperCase()} ${m.rwy} ${at}` };
    }

    // The newest movement for RWY/WIND's text when the page opens -> as
    // pulseOf, or null.
    function lastEvent(doc, timeZone) {
        const rows = view(doc, 'ALL').rows;
        const m = rows.length ? rows.reduce((a, b) => (b.t > a.t ? b : a)) : null;
        return m ? pulseOf(m, timeZone) : null;
    }

    function sameMovement(a, b) {
        return !!a && !!b && idOf(a) === idOf(b);
    }

    // The ROUTE cell of a row from its route (legs, ICAO codes) and the
    // airport (icao): { text, mark } — the whole route, 'RJTT→RJFF', stops
    // included; mark 'ok', 'odd' when it does not fit the row (an arrival,
    // or a go-around, not ending or stopping here; a departure not leaving
    // from here: '? ' + text), 'unverified' without icao. name(legs) writes
    // the codes.
    function routeCell(m, legs, icao, name) {
        if (!Array.isArray(legs) || legs.length < 2) return { text: '', mark: 'ok' };
        if (!icao) return { text: name(legs), mark: 'unverified' };
        const kind = m.kind === 'ga' ? 'arr' : m.kind;
        const i = kind === 'arr' ? legs.lastIndexOf(icao) : legs.indexOf(icao);
        const fits = kind === 'arr' ? i > 0 : kind === 'dep' && i >= 0 && i < legs.length - 1;
        return fits ? { text: name(legs), mark: 'ok' } : { text: '? ' + name(legs), mark: 'odd' };
    }

    function mount(el, options) {
        const o = Object.assign({
            url: 'movements.json', pollMs: 60000, timeZone: 'UTC', onSelect: null, onGa: null, onNew: null, onFirst: null,
            routes: null, icao: null,
        }, options || {});
        const rt = o.routes && root.Routes ? root.Routes.create(Object.assign({}, o.routes, { onLoad: () => render() })) : null;
        let doc = null, filter = 'ALL', query = '', selected = null, selectedView = null, timer = null;
        el.classList.add('mv-view');
        el.textContent = '';
        const bar = document.createElement('div');
        bar.className = 'mv-bar';
        const tabs = {};
        for (const f of FILTERS) {
            const b = document.createElement('button');
            b.className = 'mv-tab';
            b.addEventListener('click', () => { filter = f; render(); });
            tabs[f] = b;
            bar.appendChild(b);
        }
        const search = document.createElement('input');
        search.type = 'text';
        search.className = 'mv-search';
        search.placeholder = 'SEARCH';
        search.title = 'callsign, hex, type, registration or runway; every word must match (Esc clears)';
        search.autocomplete = 'off';
        search.spellcheck = false;
        search.setAttribute('autocapitalize', 'characters');
        const clear = document.createElement('button');
        clear.className = 'mv-clear';
        clear.textContent = '×';
        clear.title = 'clear the search';
        const setQuery = q => {
            query = q;
            if (search.value !== q) search.value = q;
            clear.hidden = !q;
            render();
        };
        search.addEventListener('input', () => setQuery(search.value));
        search.addEventListener('keydown', e => {
            if (e.key === 'Escape' && search.value) {
                e.stopPropagation();
                setQuery('');
            }
        });
        clear.addEventListener('click', () => { setQuery(''); search.focus(); });
        clear.hidden = true;
        bar.append(search, clear);

        // shown while a flight's track is on the map
        const showing = document.createElement('div');
        showing.className = 'mv-showing';
        const showingText_ = document.createElement('span');
        const back = document.createElement('button');
        back.className = 'mv-back';
        back.textContent = '× LIVE MAP';
        back.title = 'back to the live map of all aircraft';
        back.addEventListener('click', () => select(null));
        showing.append(showingText_, back);
        const list = document.createElement('div');
        list.className = 'mv-list';
        el.append(bar, showing, list);

        function select(m) {
            selected = m;
            selectedView = m ? mapView(m, Date.now() / 1000) : null;
            if (o.onSelect) o.onSelect(m, selectedView);
            render();
        }

        let gaIds = new Set();      // afterGa of the whole list, made in render()
        function row(m) {
            const c = cells(m, o.timeZone);
            const r = document.createElement('div');
            // an arrival not decided yet blinks (it becomes a landing or a
            // go-around in the same place)
            const pending = m.kind === 'arr' && m.decided === false;
            r.className = `mv-row mv-${m.kind}` + (m.src === 'mlat' ? ' mv-mlat' : '') + (pending ? ' mv-pending' : '')
                + (sameMovement(m, selected) ? ' selected' : '');
            r.title = [m.hex && m.hex.toUpperCase(), m.gs != null && `${m.gs} kt`, m.category, pending && 'not decided yet']
                .filter(Boolean).join(' · ');
            for (const k of ['time', 'dir', 'rwy', 'flight', 'mark', 'route', 'type', 'reg', 'src']) {
                if ((k === 'route' || k === 'mark') && !(rt && rt.ready())) continue;
                const s = document.createElement('span');
                s.className = 'mv-' + k;
                if (k === 'mark' || k === 'route') {
                    const legs = m.flight ? rt.get(m.flight) : null;
                    const icao = typeof o.icao === 'function' ? o.icao() : o.icao;
                    const rc = routeCell(m, legs, icao, rt.text);
                    if (k === 'mark') {
                        // the route's mark in a column of its own: the routes stay aligned
                        if (rc.text && rc.mark === 'odd') {
                            s.textContent = '?';
                            s.title = 'the route does not fit this row (a timetable route; maybe another flight)';
                        }
                        r.appendChild(s);
                        continue;
                    }
                    if (rc.text) root.Routes.fill(s, rt.parts(legs, icao), false);
                    if (rc.text) s.title = rt.text(legs);
                    s.classList.toggle('odd', rc.mark === 'odd');
                    s.classList.toggle('unverified', rc.mark === 'unverified');
                    if (rc.mark === 'odd') s.title += ' — does not fit this row (a timetable route; maybe another flight)';
                } else {
                    s.textContent = c[k];
                    if (k === 'flight' && gaIds.has(idOf(m))) s.classList.add('mv-after-ga');
                    // the blink keeps its beat across the polls' redraws
                    if (k === 'dir' && pending) s.style.animationDelay = `-${Date.now() % 1000}ms`;
                }
                r.appendChild(s);
            }
            const ga = document.createElement('span');
            ga.className = 'mv-open';
            if (m.kind === 'ga' && m.ga) {
                const b = document.createElement('button');
                b.textContent = '▸';
                b.title = `open this go-around (${m.final ? 'ON FINAL' : 'OVER RWY'})`;
                b.addEventListener('click', e => {
                    e.stopPropagation();
                    if (o.onGa) o.onGa(m.ga);
                });
                ga.appendChild(b);
            }
            r.appendChild(ga);
            r.addEventListener('click', () => select(sameMovement(m, selected) ? null : m));
            return r;
        }

        // the route's codes in both forms, for the search
        function routeOf(m) {
            const legs = rt && m.flight ? rt.get(m.flight) : null;
            return Array.isArray(legs) ? legs.join(' ') + ' ' + rt.text(legs).replace(/→/g, ' ') : '';
        }
        function render() {
            const routesOn = !!(rt && rt.ready());
            el.classList.toggle('mv-routes', routesOn);
            const v = view(doc, filter, query, routesOn ? routeOf : null);
            gaIds = afterGa(view(doc, 'ALL').rows);
            for (const f of FILTERS) {
                tabs[f].textContent = `${f} ${v.counts[f]}`;
                tabs[f].classList.toggle('active', f === filter);
            }
            showing.hidden = !selected;
            if (selected) showingText_.textContent = showingText(selected, o.timeZone, selectedView.live);
            const scroll = list.scrollTop;      // kept across polls
            list.textContent = '';
            if (!doc) {
                list.textContent = 'LOADING…';
                return;
            }
            if (!v.rows.length) {
                const empty = document.createElement('div');
                empty.className = 'mv-empty';
                empty.textContent = query.trim() ? 'NO MATCH' : 'NO MOVEMENTS YET';
                list.appendChild(empty);
                return;
            }
            for (const x of withDays(v.rows, o.timeZone)) {
                if (x.m) {
                    list.appendChild(row(x.m));
                } else {
                    const d = document.createElement('div');
                    d.className = 'mv-day';
                    d.textContent = x.day;
                    list.appendChild(d);
                }
            }
            list.scrollTop = scroll;
        }

        async function refresh() {
            try {
                const res = await fetch(o.url, { cache: 'no-store' });
                if (!res.ok) return;
                const prev = doc;
                doc = await res.json();
                render();
                if (!prev && o.onFirst) o.onFirst(doc);
                const fresh = newMovements(prev, doc);
                if (fresh.length && o.onNew) o.onNew(fresh);
            } catch (e) {
                // try again on the next poll
            }
        }

        function stop() {
            clearInterval(timer);
            timer = null;
        }

        render();
        refresh();
        if (o.pollMs > 0) timer = setInterval(refresh, o.pollMs);
        return { refresh, stop };
    }

    const Movements = {
        mount, view, matches, cells, routeCell, traceParams, mapView, sameMovement, newMovements, pulseOf, lastEvent, hhmm, dayText,
        withDays, showingText, shownT, idOf, afterGa,
    };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Movements;
        return;
    }
    root.Movements = Movements;
})(typeof window !== 'undefined' ? window : globalThis);
