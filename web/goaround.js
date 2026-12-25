// toganomon web view: the go-around history (go-arounds.json written by
// toganomon.py) as a list; each entry opens to a north-up track figure.
// Plain script, no build step: defines GoAroundView (window or module.exports).
//
//   const view = GoAroundView.mount(document.getElementById('list'), {
//       url: 'go-arounds.json',     // polled every pollMs
//       timeZone: 'UTC',            // any IANA zone, e.g. 'Asia/Tokyo'
//   });
//
// Options (all optional):
//   url, pollMs (60000; 0 = no polling), timeZone,
//   flightLink(g) -> { href, label } | null   one link of your own instead of
//                             the file's "links" ([web] flight_links in
//                             toganomon.toml; FlightAware when the file has none)
//   extraLinks(g, element)    add more links to an open entry (may be async)
//   open3d(movement)          a 3D button on an open entry that can have a
//                             3D track (movementOf): show it (e.g. TRACK 3D)
//   has3d(g) -> bool | Promise<bool>   show that button only if true
//                             (default: always)
//   storage: { load() -> object | null, save(object) }   which entries are open
//            (default: localStorage key 'toganomon')
// GoAroundView.unlockChime() / chime(ctx, kind): the event's initial in Morse,
// sent twice: 'goaround' GG (default), 'catch' CC, 'runway' RR (the runways
// in use changed); morseTones(code) is DOM-free (tests/web_test.js)
// (see below).
//   groups (true)             group older go-arounds by age (below)
// Returns { refresh(), stop(), fit(), show(id) }; fit() re-lays out the open
// figures after the container was resized; show(id) opens that go-around,
// scrolls it into view and returns its id (findGa: an id "hex-seconds" a
// second or so off finds it too), false if there is none; called before the
// file is read, it returns false and does so once it is.
//
// Tracks: an old settled go-around comes without its track ("track": null)
// and names the file that has it ("track_file", next to url, as
// {"tracks": {id: track}}); the file is read once, when such an entry is
// first opened (toganomon.py's TRACK_INLINE_S).
//
// Groups: the list is split by calendar days in timeZone into TODAY,
// YESTERDAY, 2-7 DAYS AGO, 8-30 DAYS AGO, then one group per month
// ("OCT 2026"). A group heading shows its count, runways and outcomes
// (groupSummary). TODAY and YESTERDAY start open, the others closed; a group
// with an open go-around in it opens too. Opening and closing a group is kept
// while the page is open (not stored).
//
// The track figure is there to show at a glance where the aircraft went and
// how it ended, not for detail: when a heading is opened its track is drawn
// once as one quick stroke (REPLAY_MS, in time order), then stays still until
// the heading is closed and opened again or REPLAY is clicked. Not with
// prefers-reduced-motion.
//
// The functions in GoAroundView other than mount() do not touch the DOM
// (tests/web_test.js).
(function (root) {
    'use strict';

    const DEFAULT_RUNWAY_HALF_KM = 1.5;
    // Figure units: line widths are the figure's size / LINE_DIV; a runway
    // name is LABEL_FONT of those high, LABEL_DX right of its end, in a
    // monospace font (CHAR_EM: a character's width per font size, with room).
    const LINE_DIV = 160, LABEL_FONT = 9, LABEL_DX = 4, CHAR_EM = 0.62;
    // Two track points further apart than this are joined by a dashed line:
    // nothing was received in between (the track holds a point per 10 s), so
    // the straight line is not where the aircraft flew.
    const GAP_S = 60;
    const PLOT_MIN_W = 120;
    // One track is drawn in this time, whatever its length.
    const REPLAY_MS = 1500;
    const SVG_NS = 'http://www.w3.org/2000/svg';
    const formatters = {};

    function fmt(timeZone, opts) {
        const key = timeZone + JSON.stringify(opts);
        if (!formatters[key]) formatters[key] = new Intl.DateTimeFormat('en-GB', { timeZone, ...opts });
        return formatters[key];
    }

    // "HH:MM", or "MM/DD HH:MM" with withDate
    function clock(sec, timeZone, withDate) {
        const d = new Date(sec * 1000);
        const hm = fmt(timeZone, { hourCycle: 'h23', hour: '2-digit', minute: '2-digit' }).format(d);
        if (!withDate) return hm;
        const [dd, mm] = fmt(timeZone, { month: '2-digit', day: '2-digit' }).format(d).split('/');
        return `${mm}/${dd} ${hm}`;
    }

    // 2 -> '2ND': the 2nd (3rd, ...) go-around of the same airframe and callsign within 2 hours.
    function ordinal(n) {
        const s = (n % 100 >= 11 && n % 100 <= 13) ? 'TH' : ({ 1: 'ST', 2: 'ND', 3: 'RD' }[n % 10] || 'TH');
        return n + s;
    }

    // Where the approach was given up: through the runway gate (OVER RWY) or
    // above it on the final ("missed", ON FINAL). Both are go-arounds.
    function whereText(g) {
        return g.missed ? 'ON FINAL' : 'OVER RWY';
    }

    function title(g, timeZone) {
        const parts = [clock(g.t, timeZone, true), g.flight || '???'];
        if (g.reg) parts.push(g.reg);
        parts.push(`RWY${g.rwy}`, whereText(g));
        if (typeof g.nth === 'number' && g.nth > 1) parts.push(ordinal(g.nth));
        return parts.join('  ');
    }

    // The calendar day of sec in timeZone, as a day number (days since 1970-01-01).
    function dayNumber(sec, timeZone) {
        const p = {};
        for (const x of fmt(timeZone, { year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date(sec * 1000))) {
            p[x.type] = x.value;
        }
        return Date.UTC(+p.year, +p.month - 1, +p.day) / 86400000;
    }

    // Which group a go-around at sec falls in, seen at nowSec: { key, label }.
    function groupOf(sec, nowSec, timeZone) {
        const ago = dayNumber(nowSec, timeZone) - dayNumber(sec, timeZone);
        if (ago <= 0) return { key: 'today', label: 'TODAY' };
        if (ago === 1) return { key: 'yesterday', label: 'YESTERDAY' };
        if (ago <= 7) return { key: 'd2-7', label: '2-7 DAYS AGO' };
        if (ago <= 30) return { key: 'd8-30', label: '8-30 DAYS AGO' };
        const d = new Date(sec * 1000);
        const year = fmt(timeZone, { year: 'numeric' }).format(d);
        const month = fmt(timeZone, { month: 'short' }).format(d).toUpperCase();
        const mm = fmt(timeZone, { month: '2-digit' }).format(d);
        return { key: `m${year}-${mm}`, label: `${month} ${year}` };
    }

    // items (newest first) split into groups in the same order: [{ key, label, items }].
    function groupItems(items, nowSec, timeZone) {
        const out = [];
        for (const g of items) {
            const gr = groupOf(g.t, nowSec, timeZone);
            const last = out[out.length - 1];
            if (last && last.key === gr.key) last.items.push(g);
            else out.push({ ...gr, items: [g] });
        }
        return out;
    }

    // Give the go-arounds of file name their tracks (from {id: track}); returns how many got one.
    function attachTracks(items, name, tracks) {
        let n = 0;
        for (const g of items) {
            if (g.track_file === name && !g.track && tracks && Array.isArray(tracks[g.id])) {
                g.track = tracks[g.id];
                n++;
            }
        }
        return n;
    }

    // A group heading's summary: count, runways (most first) and outcomes,
    // e.g. "9  RWY16 x6 RWY34 x3  LANDED 8 AGAIN 1". Zero counts are left out.
    function groupSummary(items) {
        const rwy = {};
        for (const g of items) rwy[g.rwy] = (rwy[g.rwy] || 0) + 1;
        const rwys = Object.keys(rwy).sort((a, b) => rwy[b] - rwy[a] || (a < b ? -1 : 1))
            .map(r => `RWY${r} x${rwy[r]}`).join(' ');
        const out = { landed: 0, again: 0, not_landed: 0, unknown: 0, pending: 0 };
        for (const g of items) {
            const st = (g.outcome || {}).status;
            out[st in out ? st : 'pending']++;
        }
        const names = [['landed', 'LANDED'], ['again', 'AGAIN'], ['not_landed', 'NOT LANDED'], ['unknown', 'UNKNOWN'], ['pending', 'PENDING']];
        const outcomes = names.filter(([k]) => out[k]).map(([k, n]) => `${n} ${out[k]}`).join(' ');
        return [String(items.length), rwys, outcomes].filter(Boolean).join('  ');
    }

    function typeText(g) {
        return g.type ? `TYPE ${g.type}` : '';
    }

    // A go-around above the gate (ON FINAL, no arrival before it): where and how low it turned back.
    // missed.km is from the runway's centre; KM OUT is from its threshold (half the runway's length
    // off, from the airport block; 1.5 km without it), as one would say it.
    function climbText(g, airport) {
        const m = g.missed;
        if (m && typeof m.km === 'number' && typeof m.low_ft === 'number') {
            const km = Math.max(0, m.km - runwayOf(airport, g.rwy).halfKm);
            return `${km.toFixed(1)} KM OUT · LOWEST ${m.low_ft} FT`;
        }
        return typeof g.climb_after_s === 'number' ? `CLIMB AFTER ${g.climb_after_s} s` : '';
    }

    function outcomeText(g, timeZone) {
        const o = g.outcome || {};
        const after = t => `+${Math.round((t - g.t) / 60)} min`;
        switch (o.status) {
            case 'landed': return `LANDED ${clock(o.t, timeZone)} (${after(o.t)}, RWY${o.rwy})`;
            case 'again': return `GO-AROUND AGAIN ${clock(o.t, timeZone)} (${after(o.t)})`;
            case 'not_landed': return 'NOT LANDED (DIVERTED?)';
            // the records of what followed were lost (a restart) before it settled
            case 'unknown': return 'OUTCOME UNKNOWN';
            default: return 'PENDING';
        }
    }

    function windText(g) {
        const w = g.wind;
        if (!w) return 'WIND ---';
        const dir = w.dir === null ? 'VRB' : String(w.dir).padStart(3, '0');
        const unit = w.unit === 'kt' ? 'KT' : 'MPS';
        let s = `WIND ${dir}/${w.spd}${w.gust !== null ? 'G' + w.gust : ''}${unit}`;
        const c = g.wind_rwy;
        if (c) {
            s += c.head >= 0 ? ` · HW ${c.head}` : ` · TW ${-c.head}`;
            s += ` · XW ${c.cross}${c.from || ''}`;
        }
        return s;
    }

    function infoLines(g, timeZone, airport) {
        return [title(g, timeZone), typeText(g), climbText(g, airport), outcomeText(g, timeZone), windText(g)].filter(Boolean);
    }

    function legend() {
        return [
            { kind: 'line', cls: 'ga-key-rwy', label: 'RWY' },
            { kind: 'line', cls: 'ga-key-before', label: 'APPROACH' },
            { kind: 'line', cls: 'ga-key-after', label: 'AFTER GO-AROUND' },
            { kind: 'line', cls: 'ga-key-gap', label: 'NOT RECEIVED' },
            { kind: 'dot', cls: 'ga-key-turn', label: 'GO-AROUND' },
            { kind: 'dot', cls: 'ga-key-end', label: 'END OF TRACK' },
        ];
    }

    // The runway a go-around used, from the "airport" block of go-arounds.json
    // (ends, true_track, length_m). Without it: north-south, unnamed far end.
    function runwayOf(airport, rwy) {
        const list = airport && Array.isArray(airport.runways) ? airport.runways : [];
        const r = list.find(x => Array.isArray(x.ends) && x.ends.includes(rwy));
        if (!r) return { ends: [rwy, ''], trueTrack: 0, halfKm: DEFAULT_RUNWAY_HALF_KM };
        return {
            ends: r.ends,
            trueTrack: typeof r.true_track === 'number' ? r.true_track : 0,
            halfKm: typeof r.length_m === 'number' && r.length_m > 0 ? r.length_m / 2000 : DEFAULT_RUNWAY_HALF_KM,
        };
    }

    // Track [s, along km, cross km, alt] in the runway frame -> north-up SVG
    // coordinates (km, y positive to the south), split at the go-around.
    function trackGeometry(g, airport) {
        const rw = runwayOf(airport, g.rwy);
        const r = rw.trueTrack * Math.PI / 180;
        const ux = Math.sin(r), uy = Math.cos(r);
        const xy = (along, cross) => [along * ux + cross * uy, -(along * uy - cross * ux)];
        const track = Array.isArray(g.track) ? g.track : [];
        const gaAt = typeof g.track_from === 'number' ? g.t - g.track_from : Infinity;
        const before = [], after = [], beforeT = [], afterT = [];
        for (const p of track) {
            const part = p[0] <= gaAt;
            (part ? before : after).push(xy(p[1], p[2]));
            (part ? beforeT : afterT).push(p[0]);
        }
        // keep the line unbroken: the second part starts where the first ends
        if (before.length && after.length) {
            after.unshift(before[before.length - 1]);
            afterT.unshift(beforeT[beforeT.length - 1]);
        }
        // the first end's threshold is where its true track starts (along < 0)
        const end1 = xy(-rw.halfKm, 0), end2 = xy(rw.halfKm, 0);
        const all = before.concat(after, [end1, end2]);
        const pad = 1;
        let minX = Math.min(...all.map(p => p[0])) - pad, maxX = Math.max(...all.map(p => p[0])) + pad;
        let minY = Math.min(...all.map(p => p[1])) - pad, maxY = Math.max(...all.map(p => p[1])) + pad;
        // The runway names are written from each end to the right and up, in a
        // size that follows the figure's: widen the box until both fit (a few
        // rounds, as a wider box makes them a little larger again).
        const names = [[end1, rw.ends[0]], [end2, rw.ends[1]]].filter(([, name]) => name);
        for (let i = 0; i < 4; i++) {
            const sw = Math.max(maxX - minX, maxY - minY) / LINE_DIV;
            const fs = sw * LABEL_FONT * 1.1;       // 10 % spare for the last round's growth
            for (const [at, name] of names) {
                maxX = Math.max(maxX, at[0] + sw * LABEL_DX + name.length * CHAR_EM * fs + sw);
                minY = Math.min(minY, at[1] - fs);
                maxY = Math.max(maxY, at[1] + 0.3 * fs);
            }
        }
        const pt = p => `${p[0].toFixed(2)} ${p[1].toFixed(2)}`;
        const path = pts => pts.map((p, i) => `${i ? 'L' : 'M'}${pt(p)}`).join(' ');
        // solid where received, a move (M) across a gap; the gaps on their own
        const solid = (pts, ts) => pts.map((p, i) => `${i && ts[i] - ts[i - 1] <= GAP_S ? 'L' : 'M'}${pt(p)}`).join(' ');
        const gaps = (pts, ts) => pts.slice(1).map((p, i) => ts[i + 1] - ts[i] > GAP_S ? `M${pt(pts[i])} L${pt(p)}` : '')
            .filter(Boolean).join(' ');
        return {
            viewBox: `${minX.toFixed(2)} ${minY.toFixed(2)} ${(maxX - minX).toFixed(2)} ${(maxY - minY).toFixed(2)}`,
            runway: path([end1, end2]),
            ends: [{ at: end1, name: rw.ends[0] }, { at: end2, name: rw.ends[1] }],
            before: solid(before, beforeT),
            after: solid(after, afterT),
            beforeGaps: gaps(before, beforeT),
            afterGaps: gaps(after, afterT),
            start: before[0] || after[0] || null,
            // the go-around point only once the track goes past it: right after
            // a go-around trace_full often still ends on the approach
            turn: before.length && after.length ? before[before.length - 1] : null,
            end: after.length ? after[after.length - 1] : before.length ? before[before.length - 1] : null,
            scale: Math.max(maxX - minX, maxY - minY),
        };
    }

    // The go-around with its track cut at elapsed second s (track times),
    // the last segment ended where the aircraft was at s.
    function trackAt(g, s) {
        const tr = Array.isArray(g.track) ? g.track : [];
        const out = [];
        for (let i = 0; i < tr.length; i++) {
            if (tr[i][0] <= s) { out.push(tr[i]); continue; }
            if (i > 0 && s > tr[i - 1][0]) {
                const a = tr[i - 1], b = tr[i], f = (s - a[0]) / (b[0] - a[0]);
                out.push([s, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f]);
            }
            break;
        }
        return Object.assign({}, g, { track: out });
    }

    // Which entries are open (ids, newest first). saved is the previous
    // { open, seen }. First time (no seen): only the newest. Afterwards: what
    // was open plus every go-around not seen before. Vanished ids are dropped.
    function openIds(items, saved) {
        const ids = items.map(g => g.id);
        if (!saved || !Array.isArray(saved.seen)) return { open: ids.slice(0, 1), seen: ids };
        const seen = new Set(saved.seen);
        const open = new Set((Array.isArray(saved.open) ? saved.open : []).filter(id => ids.includes(id)));
        for (const id of ids) if (!seen.has(id)) open.add(id);
        return { open: ids.filter(id => open.has(id)), seen: ids };
    }

    // Left margin that puts the track to the right of the overlay (width
    // overlayW); 0 (overlap) when what is left would be too narrow.
    function plotInset(figW, overlayW) {
        const inset = Math.ceil(overlayW) + 8;
        return figW - inset >= PLOT_MIN_W ? inset : 0;
    }

    // The buttons of [web] flight_links (go-arounds.json "links") for g:
    // [{ href, label }], {flight} {hex} {reg} {date} (UTC day) filled in,
    // URL-encoded. A link that needs a field g has not, or that is not
    // http(s), is left out.
    function linksFor(g, templates) {
        if (!g || !Array.isArray(templates)) return [];
        const d = typeof g.t === 'number' ? new Date(g.t * 1000).toISOString().slice(0, 10) : '';
        const val = { flight: String(g.flight || '').trim(), hex: String(g.hex || '').toLowerCase(), reg: String(g.reg || '').trim(), date: d };
        const out = [];
        for (const x of templates.slice(0, 10)) {
            if (!x || typeof x.label !== 'string' || typeof x.url !== 'string' || !/^https?:\/\/\S+$/.test(x.url)) continue;
            let ok = true;
            const href = x.url.replace(/\{([^}]*)\}/g, (_, k) => {
                if (!Object.prototype.hasOwnProperty.call(val, k) || !val[k]) { ok = false; return ''; }
                return encodeURIComponent(val[k]);
            });
            if (ok) out.push({ href, label: x.label.slice(0, 40) });
        }
        return out;
    }

    function flightAware(g) {
        return g.flight
            ? { href: 'https://www.flightaware.com/live/flight/' + encodeURIComponent(g.flight), label: 'FLIGHTAWARE ↗' }
            : null;
    }

    function localStore(key) {
        return {
            load() {
                try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; }
            },
            save(v) {
                try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* private mode */ }
            },
        };
    }

    // ---------- DOM ----------

    function svg(g, airport, timeZone) {
        const geo = trackGeometry(g, airport);
        const el = document.createElementNS(SVG_NS, 'svg');
        el.setAttribute('viewBox', geo.viewBox);
        el.setAttribute('class', 'ga-track');
        el.setAttribute('role', 'img');
        el.setAttribute('aria-label', `${title(g, timeZone)} track`);
        const sw = geo.scale / LINE_DIV;    // line widths follow the figure's size
        const add = (tag, attrs) => {
            const e = document.createElementNS(SVG_NS, tag);
            for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
            el.appendChild(e);
            return e;
        };
        add('path', { d: geo.runway, class: 'ga-rwy', 'stroke-width': sw * 4 });
        for (const e of geo.ends) {
            if (!e.name) continue;
            add('text', { x: e.at[0], y: e.at[1], class: 'ga-rwy-label', 'font-size': sw * LABEL_FONT, dx: sw * LABEL_DX })
                .textContent = e.name;
        }
        const dash = `${(sw * 4).toFixed(3)} ${(sw * 3).toFixed(3)}`;
        // all four always there (maybe empty), so that replay() can redraw them
        for (const [part, cls, gap] of TRACK_PARTS) {
            const attrs = { d: geo[part], class: cls, 'stroke-width': sw * 1.6, 'data-part': part };
            if (gap) attrs['stroke-dasharray'] = dash;
            add('path', attrs);
        }
        if (geo.turn) add('circle', { cx: geo.turn[0], cy: geo.turn[1], r: sw * 3.5, class: 'ga-turn' });
        if (geo.end) add('circle', { cx: geo.end[0], cy: geo.end[1], r: sw * 2.5, class: 'ga-end' });
        return el;
    }

    const TRACK_PARTS = [['before', 'ga-before', false], ['after', 'ga-after', false],
        ['beforeGaps', 'ga-before', true], ['afterGaps', 'ga-after', true]];

    function reducedMotion() {
        return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
    }

    // Draw the figure's track again as one stroke in REPLAY_MS, a dot at its
    // head; the go-around point appears when the stroke gets there.
    function replay(fig, g, airport) {
        const el = fig.querySelector('svg.ga-track');
        const tr = Array.isArray(g.track) ? g.track : [];
        if (!el || tr.length < 2 || reducedMotion()) return;
        if (el._replay) cancelAnimationFrame(el._replay);
        const turn = el.querySelector('.ga-turn'), end = el.querySelector('.ga-end');
        let head = el.querySelector('.ga-head-dot');
        if (!head) {
            head = document.createElementNS(SVG_NS, 'circle');
            head.setAttribute('class', 'ga-head-dot');
            head.setAttribute('r', trackGeometry(g, airport).scale / LINE_DIV * 2.5);
            el.appendChild(head);
        }
        const t0 = tr[0][0], t1 = tr[tr.length - 1][0];
        const start = performance.now();
        const frame = now => {
            if (!el.isConnected) return;     // the list was drawn again
            const k = Math.min(1, (now - start) / REPLAY_MS);
            const geo = trackGeometry(trackAt(g, t0 + (t1 - t0) * k), airport);
            for (const [part] of TRACK_PARTS) el.querySelector(`[data-part="${part}"]`).setAttribute('d', geo[part]);
            if (turn) turn.style.display = geo.turn ? '' : 'none';
            if (end) end.style.display = k < 1 ? 'none' : '';
            head.style.display = k < 1 && geo.end ? '' : 'none';
            if (geo.end) {
                head.setAttribute('cx', geo.end[0]);
                head.setAttribute('cy', geo.end[1]);
            }
            el._replay = k < 1 ? requestAnimationFrame(frame) : null;
        };
        frame(start);   // the first frame now: no flash of the whole track
    }

    // The figure with the description, links and legend laid over it in
    // HTML (so their size does not follow the SVG's scale).
    function figure(g, airport, o) {
        const fig = document.createElement('div');
        fig.className = 'ga-fig';
        fig.appendChild(svg(g, airport, o.timeZone));
        const overlay = document.createElement('div');
        overlay.className = 'ga-overlay';
        const info = document.createElement('div');
        info.className = 'ga-info';
        infoLines(g, o.timeZone, airport).forEach((text, i) => {
            const line = document.createElement('div');
            line.className = i === 0 ? 'ga-info-title' : 'ga-info-line';
            line.textContent = text;
            info.appendChild(line);
        });
        // one row of small buttons: 3D, then the flight link; extraLinks
        // (e.g. recordings) on the next row, in the same style (.ga-link)
        const actions = document.createElement('div');
        actions.className = 'ga-actions';
        const mv = o.open3d ? movementOf(g) : null;
        if (mv) {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'ga-link ga-3d';
            b.textContent = '3D ▸';
            b.title = 'Show the whole go-around in TRACK 3D';
            b.hidden = true;
            b.addEventListener('click', () => o.open3d(mv));
            actions.appendChild(b);
            Promise.resolve(o.has3d ? o.has3d(g) : true).then(ok => { b.hidden = !ok; }, () => {});
        }
        for (const link of o.linksOf(g)) {
            const a = document.createElement('a');
            a.className = 'ga-link';
            a.href = link.href;
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            a.textContent = link.label;
            actions.appendChild(a);
        }
        if (actions.childNodes.length) info.appendChild(actions);
        if (o.extraLinks) {
            const extra = document.createElement('div');
            extra.className = 'ga-extra';
            info.appendChild(extra);
            o.extraLinks(g, extra);
        }
        overlay.appendChild(info);
        const lg = document.createElement('div');
        lg.className = 'ga-legend';
        for (const k of legend()) {
            const row = document.createElement('div');
            const mark = document.createElement('span');
            mark.className = `ga-key ga-key-${k.kind} ${k.cls}`;
            row.appendChild(mark);
            row.appendChild(document.createTextNode(k.label));
            lg.appendChild(row);
        }
        overlay.appendChild(lg);
        fig.appendChild(overlay);
        if (!reducedMotion()) {
            const again = document.createElement('button');
            again.className = 'ga-replay';
            again.textContent = '▶ REPLAY';
            again.addEventListener('click', () => replay(fig, g, airport));
            fig.appendChild(again);
        }
        return fig;
    }

    // The movement to open in a 3D track view (Track3D openMovement): the
    // go-around's climb, or null for a missed approach above the gate (no
    // arrival or departure, so no saved track) or an entry without hex.
    // what TRACK 3D opens for an entry: its climb (kind "ga"), or for a
    // missed approach the arrival that holds it (kind "missed")
    function movementOf(g) {
        if (!g || typeof g.hex !== 'string' || !/^[0-9a-f]{6}$/i.test(g.hex) || typeof g.t !== 'number') return null;
        return { hex: g.hex.toLowerCase(), kind: g.missed ? 'missed' : 'ga', t: g.t, flight: g.flight || null, rwy: g.rwy || null };
    }

    function fitPlot(fig) {
        const s = fig.querySelector('svg');
        const overlay = fig.querySelector('.ga-overlay');
        if (!s || !overlay) return;
        const inset = plotInset(fig.clientWidth, overlay.offsetWidth);
        s.style.marginLeft = inset ? inset + 'px' : '';
        s.style.width = inset ? `calc(100% - ${inset}px)` : '';
    }

    // The go-around of id ("hex-seconds", as toganomon.py makes them): that
    // one, else the nearest of the same aircraft within 60 s of the time in
    // the id (an id made from a rounded time, e.g. on the STATS page); null
    // if none.
    function findGa(items, id) {
        const exact = (items || []).find(x => x.id === id);
        if (exact || typeof id !== 'string') return exact || null;
        const m = /^([0-9a-f~]+)-(\d+)$/i.exec(id);
        if (!m) return null;
        const hex = m[1].toLowerCase(), t = Number(m[2]);
        let best = null;
        for (const g of items || []) {
            if (!g || String(g.hex).toLowerCase() !== hex || typeof g.t !== 'number') continue;
            const d = Math.abs(g.t - t);
            if (d <= 60 && (!best || d < Math.abs(best.t - t))) best = g;
        }
        return best;
    }

    // The go-around id in a URL fragment "#ga=<id>" (the STATS page moving
    // the console that opened it there), or null.
    function gaFromHash(hash) {
        const m = /^#?ga=([^&]+)$/.exec(String(hash || ''));
        if (!m) return null;
        try { return decodeURIComponent(m[1]) || null; } catch (e) { return null; }
    }

    function mount(list, options) {
        const o = Object.assign({
            url: 'go-arounds.json', pollMs: 60000, timeZone: 'UTC', flightLink: null,
            extraLinks: null, storage: null, groups: true, open3d: null, has3d: null,
        }, options || {});
        const store = o.storage || localStore('toganomon');
        list.classList.add('ga-view');
        let items = [], airport = null, open = new Set(), timer = null, docLinks = null;
        // show(id) before the file was read: shown once it is
        let loaded = false, pending = null;
        // the links of an entry: your flightLink, else the file's, else FlightAware
        o.linksOf = g => (o.flightLink ? [o.flightLink(g)].filter(Boolean)
            : docLinks ? linksFor(g, docLinks) : [flightAware(g)].filter(Boolean));
        // ids drawn since their heading was opened: render() rebuilds every
        // figure, and only a newly opened one is drawn again
        const drawn = new Set();
        // groups the user opened (true) or closed (false) while the page is open
        const groupOpen = {};
        // track files: name -> { state: 'loading' | 'ok' | 'error', tracks }
        const trackFiles = {};

        function loadTracks(name) {
            if (trackFiles[name]) return;
            trackFiles[name] = { state: 'loading' };
            const url = new URL(name, new URL(o.url, document.baseURI)).href;
            fetch(url, { cache: 'no-store' })
                .then(res => (res.ok ? res.json() : Promise.reject(new Error(res.status))))
                .then(doc => {
                    trackFiles[name] = { state: 'ok', tracks: (doc && doc.tracks) || {} };
                    attachTracks(items, name, trackFiles[name].tracks);
                })
                .catch(() => { trackFiles[name] = { state: 'error' }; })
                .then(render);
        }

        function save(seen) {
            store.save({ open: [...open], seen });
        }

        function fit() {
            list.querySelectorAll('.ga-fig').forEach(fitPlot);
        }

        function render() {
            list.textContent = '';
            if (!items.length) {
                const empty = document.createElement('div');
                empty.className = 'ga-empty';
                empty.textContent = 'NO GO-AROUNDS YET';
                list.appendChild(empty);
                return;
            }
            const toDraw = [];
            const shown = new Set();
            const entry = (g, parent) => {
                const isOpen = open.has(g.id);
                const item = document.createElement('div');
                item.className = 'ga-item' + (isOpen ? ' open' : '');
                item.dataset.id = g.id;
                const head = document.createElement('button');
                head.className = 'ga-head';
                head.textContent = `${isOpen ? '▾' : '▸'} ${title(g, o.timeZone)}`;
                head.setAttribute('aria-expanded', String(isOpen));
                head.addEventListener('click', () => {
                    if (open.has(g.id)) open.delete(g.id); else open.add(g.id);
                    save(items.map(x => x.id));
                    render();
                });
                item.appendChild(head);
                if (isOpen && !g.track && g.track_file) {
                    // the track is in its file: read it, then this entry is drawn again
                    loadTracks(g.track_file);
                    const wait = document.createElement('div');
                    wait.className = 'ga-fig ga-wait';
                    wait.textContent = (trackFiles[g.track_file] || {}).state === 'error' ? 'TRACK NOT AVAILABLE' : 'LOADING TRACK...';
                    item.appendChild(wait);
                } else if (isOpen) {
                    shown.add(g.id);
                    const fig = figure(g, airport, o);
                    item.appendChild(fig);
                    if (!drawn.has(g.id)) {
                        drawn.add(g.id);
                        toDraw.push([fig, g]);
                    }
                }
                parent.appendChild(item);
            };
            if (o.groups) {
                for (const gr of groupItems(items, Date.now() / 1000, o.timeZone)) {
                    const isOpen = gr.key in groupOpen ? groupOpen[gr.key]
                        : gr.key === 'today' || gr.key === 'yesterday' || gr.items.some(g => open.has(g.id));
                    const box = document.createElement('div');
                    box.className = 'ga-group' + (isOpen ? ' open' : '');
                    box.dataset.group = gr.key;
                    const head = document.createElement('button');
                    head.className = 'ga-group-head';
                    head.setAttribute('aria-expanded', String(isOpen));
                    const name = document.createElement('span');
                    name.className = 'ga-group-name';
                    name.textContent = `${isOpen ? '▾' : '▸'} ${gr.label}`;
                    const sum = document.createElement('span');
                    sum.className = 'ga-group-sum';
                    sum.textContent = groupSummary(gr.items);
                    head.append(name, sum);
                    head.addEventListener('click', () => {
                        groupOpen[gr.key] = !isOpen;
                        render();
                    });
                    box.appendChild(head);
                    if (isOpen) for (const g of gr.items) entry(g, box);
                    list.appendChild(box);
                }
            } else {
                for (const g of items) entry(g, list);
            }
            // a figure not in the page (closed, or its group closed) is drawn again when it comes back
            for (const id of [...drawn]) if (!shown.has(id)) drawn.delete(id);
            fit();
            // once in the page: replay() stops on a figure that is not
            for (const [fig, g] of toDraw) replay(fig, g, airport);
        }

        async function refresh() {
            try {
                const res = await fetch(o.url, { cache: 'no-store' });
                if (!res.ok) return;
                const data = await res.json();
                if (Array.isArray(data.go_arounds)) {
                    items = data.go_arounds;
                    airport = data.airport || null;
                    docLinks = Array.isArray(data.links) ? data.links : null;
                    for (const [name, f] of Object.entries(trackFiles)) {
                        if (f.state === 'ok') attachTracks(items, name, f.tracks);
                    }
                    const sel = openIds(items, store.load());
                    open = new Set(sel.open);
                    save(sel.seen);
                    loaded = true;
                }
                render();
                if (loaded && pending !== null) {
                    const id = pending;
                    pending = null;
                    show(id);
                }
            } catch (e) {
                // try again on the next poll
            }
        }

        function stop() {
            clearInterval(timer);
            timer = null;
        }

        function show(id) {
            if (!loaded) {
                pending = id;
                return false;
            }
            const g = findGa(items, id);
            if (!g) return false;
            id = g.id;
            open.add(id);
            groupOpen[groupOf(g.t, Date.now() / 1000, o.timeZone).key] = true;
            save(items.map(x => x.id));
            render();
            const item = [...list.querySelectorAll('.ga-item')].find(x => x.dataset.id === id);
            if (item) item.scrollIntoView({ block: 'start' });
            return id;
        }

        refresh();
        if (o.pollMs > 0) timer = setInterval(refresh, o.pollMs);
        return { refresh, stop, fit, show };
    }

    // The go-arounds whose outcome is not known yet (no landing, no second
    // go-around, not given up after an hour), by hex: TRACKED AIRCRAFT marks
    // those aircraft G/A until they land. The latest one of an aircraft wins.
    function pendingOf(doc) {
        const out = new Map();
        for (const g of (doc && Array.isArray(doc.go_arounds) ? doc.go_arounds : [])) {
            if (!g || typeof g.hex !== 'string' || typeof g.t !== 'number') continue;
            if (!g.outcome || g.outcome.status !== 'pending') continue;
            const hex = g.hex.toLowerCase();
            const was = out.get(hex);
            if (!was || g.t > was.t) out.set(hex, g);
        }
        return out;
    }
    // a G/A mark's tooltip: GO-AROUND 16:57 RWY34 · PENDING
    function pendingTitle(g, timeZone) {
        return `GO-AROUND ${clock(g.t, timeZone)}` + (g.rwy ? ` RWY${g.rwy}` : '') + ' · PENDING';
    }
    // go-arounds.json read every pollMs (a page with no GO-AROUNDS window of
    // its own): get(hex) gives the aircraft's pending go-around, or null.
    // A read that fails keeps the last answer.
    function pendingWatch(options) {
        const o = Object.assign({ url: 'go-arounds.json', pollMs: 60000, onChange: null }, options || {});
        let map = new Map();
        async function refresh() {
            try {
                const res = await fetch(o.url, { cache: 'no-store' });
                if (!res.ok) return;
                map = pendingOf(await res.json());
                if (o.onChange) o.onChange();
            } catch (e) { /* keep the last */ }
        }
        refresh();
        const timer = o.pollMs > 0 ? setInterval(refresh, o.pollMs) : null;
        return {
            get: hex => map.get(String(hex || '').toLowerCase()) || null,
            refresh,
            stop: () => clearInterval(timer),
        };
    }

    // A chime for an event: its initial in Morse, sent twice (as a navaid's
    // ident, so a first letter missed under the radio is caught the second
    // time). Browsers keep audio off until the page is used: call
    // unlockChime() from the first user event (pointerdown). chime(ctx) plays
    // on ctx when given and running (a page already playing audio), else on
    // the context unlockChime() made. Chimes do not overlap: one asked for
    // while another plays follows it after MORSE_GAP_S.
    let chimeCtx = null;
    function unlockChime() {
        if (chimeCtx || typeof AudioContext !== 'function') return;
        try { chimeCtx = new AudioContext(); } catch (e) { chimeCtx = null; }
    }
    // G(o-around) --.  C(atch) -.-.  R(unway change) .-.  One pitch for all:
    // they are told apart by rhythm. A dot is one unit, a dash three, one unit
    // between the parts of a letter, three between letters.
    const MORSE = { goaround: '--.', catch: '-.-.', runway: '.-.' };
    const MORSE_UNIT_S = 0.08, MORSE_HZ = 880, MORSE_REPEAT = 2;
    const MORSE_FADE_S = 0.006, MORSE_PEAK = 0.25, MORSE_GAP_S = 0.5;
    // a code ('.-.') sent repeat times -> [[start s, length s], ...]
    function morseTones(code, repeat, unit) {
        const u = unit || MORSE_UNIT_S;
        const out = [];
        let t = 0;
        for (let r = 0; r < (repeat || MORSE_REPEAT); r++) {
            if (r) t += 2 * u;              // a letter's gap: 3 units, one already after the last part
            for (const ch of code) {
                const len = (ch === '-' ? 3 : 1) * u;
                out.push([t, len]);
                t += len + u;
            }
        }
        return out;
    }
    const busy = new WeakMap();          // AudioContext -> when its last chime ends
    function chime(ctx, kind) {
        const c = ctx && ctx.state === 'running' ? ctx : chimeCtx;
        if (!c || c.state !== 'running') return false;
        const until = busy.get(c) || 0;
        const t0 = Math.max(c.currentTime, until > c.currentTime ? until + MORSE_GAP_S : 0);
        let end = t0;
        for (const [dt, len] of morseTones(MORSE[kind] || MORSE.goaround)) {
            const s = t0 + dt, e = s + len;
            const osc = c.createOscillator();
            const gain = c.createGain();
            osc.frequency.value = MORSE_HZ;
            gain.gain.setValueAtTime(0, s);
            gain.gain.linearRampToValueAtTime(MORSE_PEAK, s + MORSE_FADE_S);
            gain.gain.setValueAtTime(MORSE_PEAK, e - MORSE_FADE_S);
            gain.gain.linearRampToValueAtTime(0, e);
            osc.connect(gain).connect(c.destination);
            osc.start(s);
            osc.stop(e + 0.02);
            end = e;
        }
        busy.set(c, end);
        return true;
    }

    const api = {
        mount, unlockChime, chime, morseTones, MORSE, pendingOf, pendingTitle, pendingWatch, clock, ordinal, whereText, title, typeText, climbText, outcomeText, windText, infoLines, legend,
        runwayOf, trackGeometry, trackAt, openIds, plotInset, flightAware,
        dayNumber, groupOf, groupItems, groupSummary, attachTracks, movementOf, linksFor, findGa, gaFromHash,
    };
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.GoAroundView = api;
})(typeof window !== 'undefined' ? window : globalThis);
