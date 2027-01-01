// toganomon console: the header, shared by the toganomon console and
// other pages that use it. In one row, never wrapped: the airport on an
// upper line with the software and its version under it, a place for a
// compass to their right (compassSlot: empty, it takes no room), the page's own parts
// (the ground switch, its window buttons: whatever the page put in the
// header), the clocks, then the METAR and the TAF decoded, taking what
// width is left. A click on the weather shows the raw reports over the
// page (the TAF one change group a line); a click outside or Esc hides them.
//
//   const hd = Header.mount(headerElement, {
//       name: 'toganomon',              // the software
//       version: 'v1.0.0-alpha.1',      // its version (and versionTitle: a tooltip)
//       metar: '/toganomon/metar.txt',  // the raw reports, read every wxMs (300000)
//       taf: '/toganomon/taf.txt',
//       metarPrev: metar + '.prev',     // the report before (fetch_wx.py); null: none
//       metarWarn: 90, metarAlert: 180, // the METAR's age (minutes) in amber, in red
//       timeZone: 'Asia/Tokyo',         // the second clock (default: the browser's)
//       onMetar(raw) {},                // each METAR read (the RWY/WIND window)
//   });
//   -> { setIcao(icao), setVersion(text, title), refresh(), compassSlot }
//   (compassSlot: an element for the page to put a compass in, e.g.
//   TRACK 3D's v.compassTo(hd.compassSlot))
//
// The airport is the METAR's station until setIcao() names it. Needs
// clock.js, wind.js and wx.js (in any order); header.css.
(function (root) {
    'use strict';

    // wx.js, whenever it was loaded (before or after this file)
    const W = () => root.Wx || (typeof require === 'function' ? require('./wx.js') : null);
    const AGE_MS = 30000;            // the ages and the TAF's next change drawn again

    // the rows' blocks, DOM-free (tests/console_test.js): [{ k, v, cls }]
    // (v a string, or { text, gust } for a wind)
    // prev: the report before (Wx.worse): what got worse since it is in
    // amber (hd-worse) until the next report; the wind is RWY/WIND's to show
    function metarBlocks(m, now, warn, alert, prev) {
        if (!m) return [];
        const age = W().minutesSince(m.obsTime, now);
        const bad = W().worse(prev, m);
        const mark = k => (bad.has(k) ? ' hd-worse' : '');
        return [
            { k: '', v: `${W().formatZulu(m.obsTime)} ${W().formatAge(age)}`, cls: 'hd-age ' + levelClass(W().metarLevel(age, warn, alert)) },
            { k: 'WIND', v: windValue(m.wind), cls: 'hd-wind' },
            { k: 'VIS', v: m.vis || '---', cls: 'hd-vis' + mark('vis') },
            ...(m.wx && m.wx.length ? [{ k: 'WX', v: m.wx.join(' '), cls: 'hd-wx' + mark('wx') }] : []),
            { k: 'SKY', v: m.sky || '---', cls: mark('sky').trim() },
            { k: 'T/D', v: W().formatTempDew(m), cls: 'hd-temp' },
            { k: 'QNH', v: m.qnh || '---', cls: 'hd-qnh' },
        ];
    }

    function tafBlocks(f, now) {
        if (!f) return [];
        const level = W().tafLevel(f.validTo, now);
        return [
            { k: '', v: W().formatZulu(f.issueTime), cls: 'hd-issue' },
            { k: 'VALID', v: (f.validText || '---') + (level === 'alert' ? ' EXPIRED' : ''), cls: levelClass(level) },
            { k: 'WND', v: windValue(f.wind), cls: 'hd-wind' },
            { k: 'NEXT', v: W().formatChange(W().nextChange(f, now)), cls: 'hd-change' },
        ];
    }

    const levelClass = l => (l === 'warn' ? 'stale-warn' : l === 'alert' ? 'stale-alert' : '');
    const windValue = w => ({ text: W().formatWind(w && Object.assign({}, w, { gust: null })), gust: w && w.gust !== null ? `G${w.gust}` : null });

    // the raw reports for the box: the TAF one change group a line
    function rawText(metar, taf) {
        return { metar: metar || 'NOT AVAILABLE', taf: taf ? W().tafLines(taf).join('\n') : 'NOT AVAILABLE' };
    }

    function mount(header, options) {
        const o = Object.assign({ name: 'toganomon', version: '', versionTitle: '', metar: null, taf: null, wxMs: 300000,
            metarWarn: 90, metarAlert: 180, timeZone: null, onMetar: null }, options || {});
        const el = (tag, cls, text) => {
            const e = document.createElement(tag);
            if (cls) e.className = cls;
            if (text !== undefined) e.textContent = text;
            return e;
        };

        header.classList.add('hd');
        // the airport and the software
        const icao = el('span', 'hd-icao', '----');
        const name = el('span', 'hd-name', o.name);
        const version = el('span', 'hd-version', o.version);
        if (o.versionTitle) version.title = o.versionTitle;
        const soft = el('div', 'hd-soft');
        soft.append(name, version);
        const compass = el('span', 'hd-compass');
        const ident = el('div', 'hd-ident');
        ident.append(icao, compass, soft);
        // the clocks
        const clocks = el('div', 'hd-clocks');
        const clock = label => {
            // the zone and its date over the time (a recording shows its day)
            const c = el('div', 'hd-clock');
            const top = el('span', 'hd-clock-top');
            const l = el('span', 'hd-clock-label', label);
            const d = el('span', 'hd-clock-date', '----------');
            top.append(l, d);
            const v = el('span', 'hd-clock-val', '--:--:--');
            c.append(top, v);
            clocks.append(c);
            return { l, d, v };
        };
        const utc = clock('UTC'), local = clock('LOCAL');
        // the weather
        const wx = el('div', 'hd-wx');
        wx.tabIndex = 0;
        wx.title = 'click: the raw METAR and TAF';
        const row = label => {
            const r = el('div', 'hd-row');
            r.append(el('span', 'hd-label', label));
            const body = el('span', 'hd-blocks', '--');
            r.append(body);
            wx.append(r);
            return body;
        };
        const metarRow = row('METAR'), tafRow = row('TAF');
        const raw = el('div', 'hd-raw');
        raw.hidden = true;

        header.prepend(ident);
        header.append(clocks, wx, raw);

        let fixedIcao = null;
        const last = { metar: null, taf: null, metarRaw: null, tafRaw: null, metarFailed: false, tafFailed: false, prev: null };
        // the report before, written by fetch_wx.py next to the METAR
        const prevUrl = o.metarPrev !== undefined ? o.metarPrev : (o.metar ? o.metar + '.prev' : null);

        function blocks(target, list, failed) {
            if (!list.length) { target.textContent = failed ? 'NOT AVAILABLE' : '--'; return; }
            target.replaceChildren(...list.map(b => {
                const s = el('span', 'hd-block');
                if (b.k) s.append(el('span', 'hd-k', b.k));
                const v = el('span', 'hd-v' + (b.cls ? ' ' + b.cls : ''));
                if (typeof b.v === 'string') v.textContent = b.v;
                else {
                    v.textContent = b.v.text;
                    if (b.v.gust) v.append(el('span', 'hd-gust', b.v.gust));
                }
                s.append(v);
                return s;
            }));
        }

        function draw() {
            const now = new Date();
            blocks(metarRow, metarBlocks(last.metar, now, o.metarWarn, o.metarAlert, last.prev), last.metarFailed);
            blocks(tafRow, tafBlocks(last.taf, now), last.tafFailed);
            if (!fixedIcao) icao.textContent = (last.metar && last.metar.icao) || (last.taf && last.taf.icao) || '----';
            if (!raw.hidden) fillRaw();
        }

        function fillRaw() {
            const t = rawText(last.metarRaw, last.tafRaw);
            raw.replaceChildren(el('span', 'hd-raw-k', 'METAR'), t.metar, el('span', 'hd-raw-k', 'TAF'), t.taf);
        }

        async function read(url) {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) throw new Error(res.status);
            return (await res.text()).trim();
        }

        // a failed read keeps the last report (its age goes on)
        async function refresh() {
            if (o.metar) {
                try {
                    const t = await read(o.metar);
                    const m = t ? W().parseMetar(t) : null;
                    if (m) { last.metar = m; last.metarRaw = m.raw; }
                    last.metarFailed = !m && !last.metar;
                    if (m && o.onMetar) o.onMetar(m.raw);
                } catch (e) { last.metarFailed = !last.metar; }
                if (prevUrl) {
                    try { const t = await read(prevUrl); last.prev = t ? W().parseMetar(t) : null; } catch (e) { last.prev = null; }
                }
            }
            if (o.taf) {
                try {
                    const t = await read(o.taf);
                    const f = t ? W().parseTaf(t) : null;
                    if (f) { last.taf = f; last.tafRaw = f.raw; }
                    last.tafFailed = !f && !last.taf;
                } catch (e) { last.tafFailed = !last.taf; }
            }
            draw();
        }

        // the raw reports over the page, under the weather
        function show(on) {
            raw.hidden = !on;
            if (!on) return;
            fillRaw();
            raw.style.left = Math.max(16, Math.min(wx.offsetLeft, header.clientWidth - raw.offsetWidth - 16)) + 'px';
        }
        wx.addEventListener('click', () => show(raw.hidden));
        wx.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); show(raw.hidden); } });
        document.addEventListener('pointerdown', e => { if (!raw.hidden && !wx.contains(e.target) && !raw.contains(e.target)) show(false); });
        document.addEventListener('keydown', e => { if (e.key === 'Escape' && !raw.hidden) show(false); });

        const zone = o.timeZone || Clock.browserZone();
        Clock.start({ utc: utc.v, local: local.v, label: local.l, utcDate: utc.d, localDate: local.d, timeZone: zone });
        refresh();
        if (o.wxMs > 0) setInterval(refresh, o.wxMs);
        setInterval(draw, AGE_MS);

        return {
            setIcao(c) { fixedIcao = c || null; icao.textContent = c || '----'; draw(); },
            setVersion(text, title) { version.textContent = text || ''; version.title = title || ''; },
            refresh,
            compassSlot: compass,
        };
    }

    const Header = { mount, metarBlocks, tafBlocks, rawText };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Header;
        return;
    }
    root.Header = Header;
})(typeof window !== 'undefined' ? window : globalThis);
