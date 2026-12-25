// toganomon pocket: the console's essentials on one phone screen
// (pocket.html; TRACK 3D on its own page, pocket-3d.html). The same parts as
// the console (clock.js, wx.js, header.js's weather blocks, wind.js,
// stats.js, movements.js, web/goaround.js) on the same files under
// /toganomon/, laid out as a few compact cards:
//
//   the airport, UTC and the local time, the POCKET 3D link
//   the latest go-around (the last 30 min only)
//   METAR and TAF decoded (a tap: the raw reports)
//   RWY/WIND | LAST 24H side by side
//   the last five movements
//
//   Pocket.start({
//       timeZone: 'Asia/Tokyo',   // default ?tz= or the browser's
//       urls: { goArounds, movements, summary, metar, taf },  // default under /toganomon/
//       chime() {},               // a new go-around (default GoAroundView.chime(); ?chime=0: none)
//       chimeRunway() {},         // the runways in use changed (default GoAroundView.chime(null, 'runway'))
//       name: 'toganomon-pocket', // the software and its version at the foot (#pkVer);
//       version: 'v0.9.0',        //   default version.js's; name null: the page writes it
//       rows: 5,                  // MOVEMENTS shown, 1 to 50
//       routes: { base: '/routes/' },  // optional (routes.js loaded): a ROUTE column,
//       icao: 'RJFF',             //   the whole route; the airport, default go-arounds.json's
//       onStale(s) {},            // movements.json's age, after each read and every 10 s:
//                                 //   s = Pocket.staleOf(); default: STALE DATA 4m in the header
//   });
// A page of its own can put more cards around these (the element ids below).
//
// Pocket.recent, Pocket.gaStrip, Pocket.wxRows, Pocket.staleOf and
// Pocket.ageText do not touch the DOM (tests/console_test.js).
// A page may use staleOf/ageText for files of its own (aircraft.json).
(function (root) {
    'use strict';

    const DATA = '/toganomon/';
    const POLL_MS = 30000;           // toganomon writes every minute
    const WX_MS = 300000;
    const ROWS = 5;                  // movements shown
    const GA_SHOW_S = 30 * 60;       // a go-around stays on the strip this long
    const STALE_S = 180;             // toganomon writes every minute (as stats.js's UPDATED)
    const STALE_MS = 10000;          // the age is looked at this often
    const need = (name, file) => root[name] || (typeof require === 'function' ? require(file) : null);
    const M = () => need('Movements', './movements.js');
    const G = () => need('GoAroundView', '../web/goaround.js');
    const W = () => need('Wx', './wx.js');
    const H = () => need('Header', './header.js');

    // the newest movements of movements.json, newest first
    // the rows option: a whole number from 1 to 50, else the default
    function rowsOf(v) {
        return Number.isInteger(v) && v >= 1 && v <= 50 ? v : ROWS;
    }

    function recent(doc, n = ROWS) {
        return M().view(doc, 'ALL').rows.slice().sort((a, b) => b.t - a.t).slice(0, n);
    }

    // { title, outcome, more } for the newest go-around of go-arounds.json
    // within GA_SHOW_S before now (seconds; a little ahead still counts), or null
    function gaStrip(gaDoc, now, timeZone) {
        const list = gaDoc && Array.isArray(gaDoc.go_arounds) ? gaDoc.go_arounds : [];
        const gas = list.filter(g => g && typeof g.t === 'number' && g.t <= now + 60 && now - g.t <= GA_SHOW_S)
            .sort((a, b) => b.t - a.t);
        if (!gas.length) return null;
        const g = gas[0];
        return { title: `GO-AROUND  ${G().title(g, timeZone)}`, outcome: G().outcomeText(g, timeZone), more: gas.length - 1 };
    }

    // the weather card's two rows of blocks (header.js's), [] for a report not there
    function wxRows(metarRaw, tafRaw, now = new Date()) {
        const m = metarRaw ? W().parseMetar(metarRaw, now) : null;
        const f = tafRaw ? W().parseTaf(tafRaw, now) : null;
        return { metar: H().metarBlocks(m, now), taf: H().tafBlocks(f, now) };
    }

    // how old a file is: its "now" (seconds) against nowSec. { stale, age }, age in
    // whole seconds (0 for a clock a little ahead); no now yet: stale, age null
    function staleOf(nowSec, docNow, limitS = STALE_S) {
        if (typeof docNow !== 'number') return { stale: true, age: null };
        const age = Math.max(0, Math.round(nowSec - docNow));
        return { stale: age > limitS, age };
    }

    // an age for a mark: "45s", "4m", "2h"; '' for none
    function ageText(s) {
        if (typeof s !== 'number') return '';
        if (s < 120) return `${s}s`;
        if (s < 7200) return `${Math.floor(s / 60)}m`;
        return `${Math.floor(s / 3600)}h`;
    }

    // ---- the page ----------------------------------------------------------

    function start(options) {
        const q = new URLSearchParams(root.location.search);
        const o = Object.assign({ timeZone: q.get('tz') || root.Clock.browserZone() }, options || {});
        const url = Object.assign({ goArounds: DATA + 'go-arounds.json', movements: DATA + 'movements.json',
            summary: DATA + 'summary.json', metar: DATA + 'metar.txt', taf: DATA + 'taf.txt' }, o.urls || {});
        const chimeOn = q.get('chime') !== '0';
        const chime = o.chime || (() => G().chime());
        const chimeRunway = o.chimeRunway || (() => G().chime(null, 'runway'));
        if (chimeOn) root.document.addEventListener('pointerdown', () => G().unlockChime(), { once: true });
        const $ = id => root.document.getElementById(id);
        // the foot: the software and its version (after $, which it needs)
        const ver = $('pkVer');
        if (ver && o.name !== null) {
            ver.textContent = `${o.name || 'toganomon-pocket'} ${o.version || (root.TOGANOMON_VERSION ? 'v' + root.TOGANOMON_VERSION : '')}`.trim();
        }
        const el = (tag, cls, text) => {
            const e = root.document.createElement(tag);
            if (cls) e.className = cls;
            if (text !== undefined) e.textContent = text;
            return e;
        };
        const getJson = async url => {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) throw new Error(`${url}: ${res.status}`);
            return res.json();
        };
        const getText = async url => {
            const res = await fetch(url, { cache: 'no-store' });
            return res.ok ? (await res.text()).trim() : null;
        };

        root.Clock.start({ utc: $('pkUtc'), local: $('pkLocal'), label: $('pkZone'), timeZone: o.timeZone, seconds: false });
        // a browser on UTC: one clock is enough
        if (root.Clock.zoneLabel(o.timeZone) === 'UTC') $('pkLocal').parentNode.hidden = true;
        const wind = root.Wind.mount($('pkWind'));

        // the airport: its code, the runways on the dial, the caption of LAST 24H
        let stats = null;
        async function loadAirport() {
            try {
                const a = (await getJson(url.goArounds)).airport;
                if (a && a.icao) {
                    $('pkIcao').textContent = a.icao;
                    if (!icao) { icao = a.icao; if (lastDoc) drawMovements(lastDoc); }
                    root.document.title = `${a.icao} · toganomon pocket`;
                    if (stats) stats.setAirport(a.icao);
                }
                if (a && Array.isArray(a.runways)) { wind.update({ airport: a }); return; }
            } catch (e) { /* not written yet */ }
            setTimeout(loadAirport, 15000);
        }

        // METAR / TAF: the decoded blocks; a tap shows the raw reports
        let metarRaw = null, tafRaw = null;
        const blockEls = blocks => blocks.map(b => {
            const s = el('span', 'pk-b ' + (b.cls || ''));
            if (b.k) s.appendChild(el('i', null, b.k));
            const v = typeof b.v === 'string' ? b.v : b.v.text + (b.v.gust ? ' ' + b.v.gust : '');
            s.appendChild(el('b', null, v));
            return s;
        });
        function drawWx() {
            const r = wxRows(metarRaw, tafRaw);
            $('pkMetar').replaceChildren(el('span', 'pk-k', 'METAR'), ...(r.metar.length ? blockEls(r.metar) : [el('span', 'pk-none', 'NOT AVAILABLE')]));
            $('pkTaf').replaceChildren(el('span', 'pk-k', 'TAF'), ...(r.taf.length ? blockEls(r.taf) : [el('span', 'pk-none', 'NOT AVAILABLE')]));
            const raw = H().rawText(metarRaw, tafRaw);
            $('pkRaw').textContent = `${raw.metar}\n\n${raw.taf}`;
        }
        async function loadWx() {
            const [m, t] = await Promise.all([getText(url.metar).catch(() => null), getText(url.taf).catch(() => null)]);
            if (m !== null) { metarRaw = m; wind.update({ metar: m }); }
            if (t !== null) tafRaw = t;
            drawWx();
        }
        $('pkWx').addEventListener('click', () => { $('pkRaw').hidden = !$('pkRaw').hidden; });

        // MOVEMENTS: the last few, each new one landing or taking off on the dial
        // with routes: a ROUTE column after FLIGHT, as the console's MOVEMENTS
        // (the whole route, ' ?' when it does not fit the row)
        let lastDoc = null;
        let icao = o.icao || null;
        const rt = o.routes && root.Routes
            ? root.Routes.create(Object.assign({}, o.routes, { onLoad: () => { if (lastDoc) drawMovements(lastDoc); } })) : null;
        function routeEl(m) {
            const s = el('span', 'pk-route');
            const legs = m.flight ? rt.get(m.flight) : null;
            const rc = M().routeCell(m, legs, icao, rt.text);
            if (!rc.text) return s;
            root.Routes.fill(s, rt.parts(legs, icao), rc.mark === 'odd' ? ' ?' : '');
            s.title = rt.text(legs);
            s.classList.toggle('odd', rc.mark === 'odd');
            s.classList.toggle('unverified', rc.mark === 'unverified');
            return s;
        }
        function drawMovements(doc) {
            const rows = recent(doc, rowsOf(o.rows));
            const routes = !!(rt && rt.ready());
            $('pkMv').classList.toggle('pk-routes', routes);
            // No day lines (they would cost a row): a line where the day
            // changes, and the times of earlier days dimmed.
            const today = M().dayText(Date.now() / 1000, o.timeZone);
            let prev = null;
            $('pkMv').replaceChildren(...(rows.length ? rows.map(m => {
                const c = M().cells(m, o.timeZone);
                const day = M().dayText(m.t, o.timeZone);
                const r = el('div', `pk-mv mv-${m.kind}` + (m.src === 'mlat' ? ' pk-mlat' : '')
                    + (day !== today ? ' pk-old' : '') + (prev !== null && day !== prev ? ' pk-newday' : ''));
                r.title = day;
                prev = day;
                for (const k of ['time', 'dir', 'rwy', 'flight', 'type', 'reg', 'src']) {
                    r.appendChild(el('span', 'pk-' + k, c[k]));
                    if (k === 'flight' && routes) r.appendChild(routeEl(m));
                }
                return r;
            }) : [el('div', 'pk-none', 'NO MOVEMENTS')]));
        }
        // the data's age: movements.json's now (toganomon writes them all at once);
        // a read that fails keeps the last one, so the age grows
        let dataNow = null;
        function drawStale(s) {
            let mark = $('pkStale');
            if (!mark) {
                const top = root.document.querySelector('.pk-top');
                const clocks = top ? top.querySelectorAll('.pk-clock') : [];
                if (!clocks.length) return;
                mark = el('span', 'pk-stale');
                mark.id = 'pkStale';
                mark.title = 'toganomon\'s files have not changed for this long';
                clocks[clocks.length - 1].after(mark);
            }
            mark.hidden = !s.stale;
            mark.textContent = `STALE DATA ${ageText(s.age)}`.trim();
        }
        function checkStale() {
            const s = staleOf(Date.now() / 1000, dataNow);
            if (o.onStale) o.onStale(s);
            else drawStale(s);
        }
        async function loadMovements() {
            try {
                const doc = await getJson(url.movements);
                if (lastDoc === null) {
                    const e = M().lastEvent(doc, o.timeZone);
                    if (e) wind.note(e.kind, e.text);
                } else {
                    M().newMovements(lastDoc, doc).forEach((m, i) => setTimeout(() => {
                        const p = M().pulseOf(m, o.timeZone);
                        wind.pulse(p.end, p.kind, p.text);
                    }, i * 900));
                }
                lastDoc = doc;
                if (typeof doc.now === 'number') dataNow = doc.now;
                drawMovements(doc);
            } catch (e) { /* the next round */ }
            checkStale();
            try {
                const s = gaStrip(await getJson(url.goArounds), Date.now() / 1000, o.timeZone);
                $('pkGa').hidden = !s;
                if (s) $('pkGa').replaceChildren(el('div', 'pk-ga-title', s.title + (s.more ? `  (+${s.more})` : '')), el('div', 'pk-ga-out', s.outcome));
            } catch (e) { /* the next round */ }
        }

        stats = root.Stats.mount($('pkStats'), {
            url: url.summary, historyUrl: url.goArounds, timeZone: o.timeZone, pollMs: POLL_MS,
            onIncrease: () => {
                if (chimeOn) chime();
                loadMovements();
            },
            onRunway: rwy => wind.update({ runway: rwy }),
            onRunwayNew: () => { if (chimeOn) chimeRunway(); },
        });
        loadAirport();
        loadWx();
        loadMovements();
        setInterval(loadWx, WX_MS);
        setInterval(drawWx, 30000);          // the ages
        setInterval(loadMovements, POLL_MS);
        setInterval(checkStale, STALE_MS);
    }

    const Pocket = { recent, rowsOf, gaStrip, wxRows, staleOf, ageText, STALE_S, start };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Pocket;
    } else {
        root.Pocket = Pocket;
    }
})(typeof window !== 'undefined' ? window : globalThis);
