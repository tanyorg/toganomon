// toganomon STATS page (stats.html): one day of the daily statistics
// (toganomon.py update_stats: stats/stats-YYYY-MM-DD.json, one per UTC day,
// stats/days.json the list) in the viewer's time zone, the two UTC day
// files a local day can span read together. Today's grows every minute.
// SAVE writes the day shown as one HTML file that works offline (file://):
// this script, statsview.css and the day files it used.
//
//   StatsView.mount(element, { base: '/toganomon/stats/', timeZone })
//   StatsView.mount(element, { offline: data })   // a saved file: no picker, no SAVE
//
// gaHref(id) -> URL (optional): each go-around's flight links there (a new
// tab), id as gaId makes it ("hex-seconds", toganomon.py's go-around id,
// give or take a second: GoAroundView.findGa finds it). Never in a saved file.
// A page opened from the console (DETAIL ↗) moves that console's own tab
// to "#ga=<id>" instead (consoleLink: by the tab's name, so the browser
// brings it to the front; only the fragment changes, so it is not reloaded)
// and opens a new tab only when it cannot.
//
// Counts are the ADS-B movements, as LAST 24H; MLAT ones are shown apart.
// Everything but mount() is DOM-free (tests/statsview_test.js).
(function (root) {
    'use strict';

    const FORMAT = 'toganomon-stats';
    const VERSION = 1;
    const DAY_S = 86400;
    const REFRESH_MS = 60000;         // today's day files read again
    const TOP_AIRLINES = 15;          // airlines listed by name; the rest summed
    const TOP_TYPES = 15;             // aircraft types listed by name; the rest summed
    const SELF = typeof document !== 'undefined' && document.currentScript ? document.currentScript.src : '';

    const isNum = v => typeof v === 'number' && Number.isFinite(v);
    const pad = n => String(n).padStart(2, '0');

    // ---------- time zones ----------

    // seconds east of UTC in timeZone at epoch t
    function zoneOffset(t, timeZone) {
        const f = new Intl.DateTimeFormat('en-US', {
            timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
            hour: '2-digit', minute: '2-digit', second: '2-digit',
        });
        const p = {};
        for (const x of f.formatToParts(new Date(Math.floor(t) * 1000))) p[x.type] = x.value;
        const asUtc = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) / 1000;
        return Math.round(asUtc - Math.floor(t));
    }

    // "YYYY-MM-DD" of epoch t in timeZone
    function localDate(t, timeZone) {
        const d = new Date((t + zoneOffset(t, timeZone)) * 1000);
        return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
    }

    // "YYYY-MM-DD" -> its date as UTC midnight epoch (no zone)
    function dateEpoch(date) {
        const [y, m, d] = date.split('-').map(Number);
        return Date.UTC(y, m - 1, d) / 1000;
    }
    function addDays(date, n) {
        const d = new Date((dateEpoch(date) + n * DAY_S) * 1000);
        return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
    }

    // epoch of local midnight starting date in timeZone (twice: an offset
    // that changes that night is then right)
    function dayStart(date, timeZone) {
        const u = dateEpoch(date);
        let t = u - zoneOffset(u, timeZone);
        t = u - zoneOffset(t, timeZone);
        return t;
    }

    // "YYYY-MM-DD Fri": a date with its day of the week
    function dayLabel(date) {
        return `${date} ${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][new Date(dateEpoch(date) * 1000).getUTCDay()]}`;
    }

    // the local day [start, end) of date
    function dayRange(date, timeZone) {
        return { start: dayStart(date, timeZone), end: dayStart(addDays(date, 1), timeZone) };
    }

    // the UTC days ("YYYY-MM-DD") that [start, end) touches
    function utcDays(start, end) {
        const out = [];
        for (let t = Math.floor(start / DAY_S) * DAY_S; t < end; t += DAY_S) {
            const d = new Date(t * 1000);
            out.push(`${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`);
        }
        return out;
    }

    // the local dates that the UTC day files of days.json cover, oldest first
    function localDates(days, timeZone) {
        const set = new Set();
        for (const d of days || []) {
            const t0 = dateEpoch(d);
            set.add(localDate(t0, timeZone));
            set.add(localDate(t0 + DAY_S - 1, timeZone));
        }
        return [...set].sort();
    }

    // ---------- the numbers of a local day ----------

    // a day file (stats-YYYY-MM-DD.json) that can be used, or null
    function validDoc(d) {
        return d && d.v === VERSION && isNum(d.t0) && isNum(d.bin_s) && d.bin_s > 0
            && d.counts && typeof d.counts === 'object' ? d : null;
    }

    // Sum the day files over [start, end): { bin_s, times (bin starts),
    // arr / dep (ADS-B, per bin), rwyBins {rwy: per bin}, runways [{rwy,
    // arr, dep}], arr, dep, mlatArr, mlatDep, airlines [{code, arr, dep,
    // arrMlat, depMlat, total}] most first, types (the same by aircraft
    // type), typesFrom ('all' / 'some' / 'none': how many of the day files
    // in the range count types), goArounds [{t, hex, flight,
    // rwy}], changes [{t, from, to}], last (the latest last_run), written
    // (the latest time an hour of this day was written: the day files'
    // "written", null in files without it) }.
    function aggregate(docs, start, end) {
        docs = (docs || []).map(validDoc).filter(Boolean).sort((a, b) => a.t0 - b.t0);
        const binS = docs.length ? docs[0].bin_s : 300;
        const n = Math.max(0, Math.round((end - start) / binS));
        const times = Array.from({ length: n }, (_, i) => start + i * binS);
        const arr = new Array(n).fill(0), dep = new Array(n).fill(0);
        const rwyBins = {}, byRwy = {}, air = {}, typ = {};
        let withTypes = 0, withoutTypes = 0;
        let mlatArr = 0, mlatDep = 0, last = null, written = null;
        const gas = [];
        // the bin of the page for bin i of a day file, or -1 outside the day
        const at = (doc, i) => {
            const t = doc.t0 + i * doc.bin_s;
            return t >= start && t < end ? Math.floor((t - start) / binS) : -1;
        };
        for (const doc of docs) {
            if (isNum(doc.last_run) && (last === null || doc.last_run > last)) last = doc.last_run;
            if (Array.isArray(doc.written)) {
                doc.written.forEach((w, h) => {
                    const t = doc.t0 + h * 3600;
                    if (isNum(w) && t < end && t + 3600 > start && (written === null || w > written)) written = w;
                });
            }
            for (const src of ['adsb', 'mlat']) {
                const s = doc.counts[src] || {};
                for (const kind of ['arr', 'dep']) {
                    for (const rwy of Object.keys(s[kind] || {})) {
                        const bins = s[kind][rwy];
                        if (!Array.isArray(bins)) continue;
                        bins.forEach((c, i) => {
                            if (!isNum(c) || !c) return;
                            const j = at(doc, i);
                            if (j < 0) return;
                            if (src === 'mlat') {
                                if (kind === 'arr') mlatArr += c; else mlatDep += c;
                                return;
                            }
                            (kind === 'arr' ? arr : dep)[j] += c;
                            (rwyBins[rwy] || (rwyBins[rwy] = new Array(n).fill(0)))[j] += c;
                            const r = byRwy[rwy] || (byRwy[rwy] = { rwy, arr: 0, dep: 0 });
                            r[kind] += c;
                        });
                    }
                }
            }
            addRows(doc, doc.airlines, air, at);
            if (doc.t0 < end && doc.t0 + 86400 > start) {
                if (doc.types && typeof doc.types === 'object') { withTypes++; addRows(doc, doc.types, typ, at); } else withoutTypes++;
            }
            for (const g of doc.go_arounds || []) {
                if (g && isNum(g.t) && g.t >= start && g.t < end) gas.push(g);
            }
        }
        gas.sort((a, b) => a.t - b.t);
        const airlines = ranked(air), types = ranked(typ);
        const runways = Object.values(byRwy).sort((a, b) => (b.arr + b.dep) - (a.arr + a.dep) || a.rwy.localeCompare(b.rwy));
        const sum = v => v.reduce((x, y) => x + y, 0);
        return {
            bin_s: binS, times, arr, dep, rwyBins, runways, airlines, types, goArounds: gas,
            typesFrom: !withTypes ? 'none' : withoutTypes ? 'some' : 'all',
            arrTotal: sum(arr), depTotal: sum(dep), mlatArr, mlatDep, last, written,
            changes: runwayChanges(rwyBins, times),
        };
    }

    // Sum a day file's rows {code: [[bin, arr, dep, arr MLAT, dep MLAT]]}
    // (airlines or types) in the range into {code: {code, arr, ...}}.
    function addRows(doc, table, into, at) {
        for (const code of Object.keys(table || {})) {
            for (const row of table[code] || []) {
                if (!Array.isArray(row) || at(doc, row[0]) < 0) continue;
                const a = into[code] || (into[code] = { code, arr: 0, dep: 0, arrMlat: 0, depMlat: 0 });
                a.arr += row[1] || 0; a.dep += row[2] || 0; a.arrMlat += row[3] || 0; a.depMlat += row[4] || 0;
            }
        }
    }

    // {code: sums} -> [{code, arr, dep, arrMlat, depMlat, total}], most first
    function ranked(sums) {
        return Object.values(sums).map(a => Object.assign(a, { total: a.arr + a.dep + a.arrMlat + a.depMlat }))
            .filter(a => a.total > 0)
            .sort((a, b) => b.total - a.total || a.code.localeCompare(b.code));
    }

    // The runway in use through the day: each bin with movements goes to the
    // runway with the most of them (a tie keeps the one before); a change is
    // where that runway differs from the last one. [{t, from, to}]
    function runwayChanges(rwyBins, times) {
        const out = [];
        let cur = null;
        times.forEach((t, i) => {
            let best = null, most = 0, tie = false;
            for (const rwy of Object.keys(rwyBins)) {
                const c = rwyBins[rwy][i];
                if (c > most) { best = rwy; most = c; tie = false; } else if (c && c === most) tie = true;
            }
            if (!best || tie || best === cur) return;
            if (cur !== null) out.push({ t, from: cur, to: best });
            cur = best;
        });
        return out;
    }

    // What the page says the numbers are as of: a day over is CREATED (its
    // numbers are final), today's UPDATED; at the latest time the day was
    // written (an older file: its last run). final: as saved (a SAVE file),
    // else from now. -> { label, t } or null when nothing was written.
    function stampOf(a, range, now, final) {
        const t = isNum(a.written) ? a.written : a.last;
        if (!isNum(t)) return null;
        const done = typeof final === 'boolean' ? final : now >= range.end;
        return { label: done ? 'CREATED' : 'UPDATED', t };
    }

    // "YYYY-MM-DD HH:MM:SS" in timeZone
    function fullTime(t, timeZone) {
        const d = new Date((t + zoneOffset(t, timeZone)) * 1000);
        return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} `
            + `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
    }

    // the airline label: "?" no callsign, "*" a callsign that is not an airline's
    function airlineLabel(code) {
        return code === '?' ? 'NO CALLSIGN' : code === '*' ? 'OTHER CALLSIGN' : code;
    }

    function typeLabel(code) {
        return code === '?' ? 'UNKNOWN TYPE' : code;
    }

    // go-arounds per 100 ADS-B arrivals, one decimal; null with no arrivals
    // a go-around's id from a day file's {t, hex}: toganomon.py's "hex-seconds"
    // (t is rounded to 0.1 s there: may be a second off), or null
    function gaId(g) {
        return g && typeof g.hex === 'string' && g.hex && isNum(g.t) ? `${g.hex.toLowerCase()}-${Math.floor(g.t)}` : null;
    }

    // A link to go-around id in the console that opened w (DETAIL ↗): its own
    // URL with "#ga=<id>" (a fragment: the page is not reloaded) and its tab
    // name as the target (the browser shows that tab). Null when there is
    // none to use (opened some other way, closed, another origin, a page that
    // does not name its tab and watch the fragment: toganomonShowGa).
    function consoleLink(w, id) {
        try {
            const o = w && w.opener;
            if (!o || o.closed || !o.name || typeof o.toganomonShowGa !== 'function') return null;
            return { href: String(o.location.href).split('#')[0] + '#ga=' + encodeURIComponent(id), target: o.name };
        } catch (e) {
            return null;        // another origin
        }
    }

    function gaRate(gas, arrivals) {
        return arrivals > 0 ? Math.round(gas * 1000 / arrivals) / 10 : null;
    }

    // ---------- SAVE ----------

    // o.final: the day was over when saved (CREATED in the file, else UPDATED)
    function saveData(o) {
        return { format: FORMAT, version: VERSION, date: o.date, timeZone: o.timeZone, icao: o.icao || null,
            final: !!o.final, docs: (o.docs || []).map(validDoc).filter(Boolean) };
    }

    // a saved file's data, or null
    function validSaved(d) {
        return d && d.format === FORMAT && d.version === VERSION && typeof d.date === 'string'
            && typeof d.timeZone === 'string' && Array.isArray(d.docs) ? d : null;
    }

    // The offline page: { title, css, script, data } -> HTML. Nothing in it
    // may close its <script> or <style> early (as track3d.js offlineHtml).
    function offlineHtml(page) {
        const js = t => String(t).replace(/<(\/script|!--)/gi, '<\\$1');
        const esc = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
        const data = JSON.stringify(page.data).replace(/</g, '\\u003c');
        return '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            + '<meta name="viewport" content="width=device-width, initial-scale=1">'
            + `<title>${esc(page.title)}</title>\n<!-- Saved from toganomon's STATS page. -->\n`
            + `<style>${String(page.css).replace(/<\/(style)/gi, '<\\/$1')}</style>\n`
            + '</head><body class="sv-body"><div id="sv"></div>\n'
            + `<script>${js(page.script)}\n</script>\n`
            + `<script type="application/json" id="sv-data">${data}</script>\n`
            + '<script>StatsView.mount(document.getElementById(\'sv\'), '
            + '{ offline: JSON.parse(document.getElementById(\'sv-data\').textContent) });</script>\n'
            + '</body></html>\n';
    }

    function saveName(icao, date) {
        return `stats-${(icao || 'airport').replace(/[^0-9A-Za-z]/g, '')}-${date}.html`;
    }

    const StatsView = {
        zoneOffset, localDate, addDays, dayLabel, dayStart, dayRange, utcDays, localDates, aggregate, runwayChanges,
        stampOf, fullTime, airlineLabel, typeLabel, gaId, consoleLink, gaRate, saveData, validSaved, offlineHtml, saveName,
    };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = StatsView;
        return;
    }
    root.StatsView = StatsView;

    // ---------- page ----------

    const SVG = 'http://www.w3.org/2000/svg';
    function node(tag, cls, text) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text !== undefined) el.textContent = text;
        return el;
    }
    function svg(tag, attrs) {
        const el = document.createElementNS(SVG, tag);
        for (const k in attrs) el.setAttribute(k, attrs[k]);
        return el;
    }
    function hhmm(t, timeZone) {
        return new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
            .format(new Date(t * 1000));
    }
    function zoneName(timeZone, t) {
        try {
            const p = new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' }).formatToParts(new Date(t * 1000));
            const z = p.find(x => x.type === 'timeZoneName');
            return z ? z.value : timeZone;
        } catch (e) { return timeZone; }
    }
    // a stable shade per runway designator (the runways of the day, in
    // order): white and greys, so no runway takes a colour that means
    // something else (blue arrival, green departure, purple MLAT; DESIGN.md §8)
    const RWY_COLOURS = ['#e6edf3', '#8b949e', '#545d68', '#c9d1d9', '#6e7681', '#3d444d'];

    StatsView.mount = function (container, options) {
        const o = Object.assign({ base: '/toganomon/stats/', timeZone: null, offline: null, gaHref: null }, options || {});
        const saved = o.offline ? validSaved(o.offline) : null;
        const timeZone = saved ? saved.timeZone
            : (o.timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC');
        container.classList.add('sv');

        const bar = node('div', 'sv-bar');
        const title = node('h1', 'sv-title', 'STATS');
        const prev = node('button', 'sv-btn', '◀'), next = node('button', 'sv-btn', '▶');
        prev.title = 'the day before'; next.title = 'the day after';
        const pick = node('select', 'sv-pick');
        pick.title = 'the day shown';
        const zone = node('span', 'sv-zone');
        const save = node('button', 'sv-btn sv-save', 'SAVE');
        save.title = 'save this day as one HTML file (works offline)';
        // CLOSE: the browser lets a page close only a tab it was opened in by
        // a link or a script (DETAIL ↗) and not navigated since; else it does nothing
        const close = node('button', 'sv-btn sv-close', 'CLOSE');
        close.title = 'close this tab (one opened from the console)';
        const updated = node('span', 'sv-updated');
        const nav = node('div', 'sv-nav');
        // a SAVE file: the day as text where the picker is, and SAVED
        const dayText = node('span', 'sv-date');
        const savedTag = node('span', 'sv-saved', 'SAVED');
        savedTag.title = 'a saved file: the numbers as they were when it was saved';
        nav.append(prev, pick, next, dayText, savedTag, zone);
        bar.append(title, nav, updated, save, close);
        if (saved) { prev.hidden = next.hidden = pick.hidden = save.hidden = close.hidden = true; }
        else { dayText.hidden = savedTag.hidden = true; }

        const tiles = node('div', 'sv-tiles');
        const body = node('div', 'sv-main');
        const msg = node('div', 'sv-msg');
        container.replaceChildren(bar, msg, tiles, body);

        let dates = [], date = null, icao = saved ? saved.icao : null, docs = [], timer = null;

        function setTitle() {
            title.textContent = `${icao ? icao + ' · ' : ''}STATS`;
            document.title = `${icao ? icao + ' · ' : ''}STATS · ${date || ''} · toganomon`;
        }

        function tile(label, value, sub, cls) {
            const t = node('div', 'sv-tile' + (cls ? ' ' + cls : ''));
            t.append(node('span', 'sv-val', value), node('span', 'sv-label', label));
            if (sub) t.append(node('span', 'sv-sub', sub));
            return t;
        }

        function section(name, ...children) {
            const s = node('section', 'sv-sec');
            s.append(node('h2', 'sv-cap', name), ...children);
            return s;
        }

        // the movements per bin: ARR below DEP, stacked; hours along the bottom
        // drawn at the width it is shown (readable text on a phone)
        function chartWidth() {
            return Math.max(300, Math.min(1100, Math.round((body.clientWidth || 960) - 22)));
        }

        function movementsChart(a, range, now) {
            const n = a.times.length, W = chartWidth(), H = W < 600 ? 170 : 200, L = 30, B = 20, T = 8;
            const most = Math.max(1, ...a.arr.map((v, i) => v + a.dep[i]));
            const top = Math.max(2, Math.ceil(most / 2) * 2);
            const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'sv-chart', role: 'img',
                'aria-label': 'arrivals and departures per 5 minutes' });
            const x = i => L + (W - L - 4) * i / Math.max(1, n);
            const y = v => H - B - (H - B - T) * v / top;
            for (let v = 0; v <= top; v += top / 2) {
                s.append(svg('line', { x1: L, x2: W - 4, y1: y(v), y2: y(v), class: 'sv-grid' }));
                const lab = svg('text', { x: L - 4, y: y(v) + 3, class: 'sv-axis', 'text-anchor': 'end' });
                lab.textContent = v;
                s.append(lab);
            }
            const bw = Math.max(1, (W - L - 4) / Math.max(1, n) - 0.6);
            a.times.forEach((t, i) => {
                if (a.arr[i]) s.append(svg('rect', { x: x(i), y: y(a.arr[i]), width: bw, height: y(0) - y(a.arr[i]), class: 'sv-arr' }));
                if (a.dep[i]) s.append(svg('rect', { x: x(i), y: y(a.arr[i] + a.dep[i]), width: bw,
                    height: y(a.arr[i]) - y(a.arr[i] + a.dep[i]), class: 'sv-dep' }));
            });
            // hours: a tick each, a label every third (every sixth when narrow)
            const every = W < 600 ? 6 : 3;
            a.times.forEach((t, i) => {
                if (Math.round(t - range.start) % 3600) return;
                const h = Math.round((t - range.start) / 3600);
                s.append(svg('line', { x1: x(i), x2: x(i), y1: H - B, y2: H - B + 4, class: 'sv-tick' }));
                if (h % every === 0) {
                    const lab = svg('text', { x: x(i), y: H - 4, class: 'sv-axis', 'text-anchor': 'middle' });
                    lab.textContent = hhmm(t, timeZone);
                    s.append(lab);
                }
            });
            if (now >= range.start && now < range.end) {
                const nx = x((now - range.start) / a.bin_s);
                s.append(svg('line', { x1: nx, x2: nx, y1: T, y2: H - B, class: 'sv-now' }));
            }
            return s;
        }

        // the runway in use: a band coloured by the runway of each bin
        function runwayBand(a, colour) {
            const n = a.times.length, W = chartWidth(), H = 16, L = 30;
            const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'sv-band', role: 'img', 'aria-label': 'runway in use' });
            const x = i => L + (W - L - 4) * i / Math.max(1, n);
            let cur = null;
            a.times.forEach((t, i) => {
                let best = null, most = 0;
                for (const r of Object.keys(a.rwyBins)) if (a.rwyBins[r][i] > most) { best = r; most = a.rwyBins[r][i]; }
                if (best) cur = best;
                if (cur) s.append(svg('rect', { x: x(i), y: 2, width: (W - L - 4) / n + 0.5, height: H - 4,
                    fill: colour(cur), opacity: best ? 1 : 0.35 }));
            });
            return s;
        }

        function table(head, rows, cls) {
            const t = node('table', 'sv-table' + (cls ? ' ' + cls : ''));
            const tr = node('tr');
            head.forEach(h => tr.append(node('th', '', h)));
            const thead = node('thead'); thead.append(tr);
            const tb = node('tbody');
            for (const r of rows) {
                const row = node('tr');
                r.forEach(c => {
                    const td = node('td');
                    if (c instanceof Node) td.append(c); else td.textContent = c;
                    row.append(td);
                });
                tb.append(row);
            }
            t.append(thead, tb);
            return t;
        }

        // the arrivals (blue) and departures (green) end to end, against the most
        function meter(arr, dep, most) {
            const m = node('span', 'sv-meter');
            for (const [v, k] of [[arr, 'arr'], [dep, 'dep']]) {
                const f = node('span', 'sv-meter-fill sv-meter-' + k);
                f.style.width = (most ? 100 * v / most : 0).toFixed(1) + '%';
                m.append(f);
            }
            return m;
        }

        // Table rows for the most first: the top by name with a meter, the
        // rest summed in one row, then the special ones (unknown) apart
        function rankRows(named, special, topN, label) {
            const top = named.slice(0, topN);
            const rest = named.slice(topN);
            const most = top.length ? top[0].total : 0;
            const rows = top.map(x => [label(x.code), String(x.arr + x.arrMlat), String(x.dep + x.depMlat),
                String(x.total), meter(x.arr + x.arrMlat, x.dep + x.depMlat, most)]);
            if (rest.length) {
                const s = k => String(rest.reduce((v, x) => v + x[k], 0));
                rows.push([`${rest.length} MORE`, String(rest.reduce((v, x) => v + x.arr + x.arrMlat, 0)),
                    String(rest.reduce((v, x) => v + x.dep + x.depMlat, 0)), s('total'), '']);
            }
            for (const x of special) {
                rows.push([label(x.code), String(x.arr + x.arrMlat), String(x.dep + x.depMlat), String(x.total), '']);
            }
            return rows;
        }

        // a go-around's flight, linked to its details when the page says where
        function gaCell(g) {
            const text = g.flight || g.hex;
            const id = gaId(g);
            if (saved || typeof o.gaHref !== 'function' || !id) return text;
            const link = node('a', 'sv-link', text);
            link.href = o.gaHref(id);
            link.target = '_blank';
            link.rel = 'noopener';
            link.title = 'this go-around in the console';
            // the console that opened this page, if it is still there: set when
            // clicked (it may have been closed or reloaded since)
            link.addEventListener('click', () => {
                const c = consoleLink(window, id);
                link.href = c ? c.href : o.gaHref(id);
                link.target = c ? c.target : '_blank';
                link.rel = c ? '' : 'noopener';
            });
            return link;
        }

        function render() {
            lastW = chartWidth();
            const range = dayRange(date, timeZone);
            const a = aggregate(docs, range.start, range.end);
            const now = Date.now() / 1000;
            setTitle();
            zone.textContent = `${zoneName(timeZone, range.start)} · ${timeZone}`;
            const st = stampOf(a, range, now, saved && typeof saved.final === 'boolean' ? saved.final : undefined);
            updated.textContent = st ? `${st.label} ${fullTime(st.t, timeZone)} ${zoneName(timeZone, st.t)}` : '';
            updated.title = st && st.label === 'CREATED' ? 'the day is over: when its numbers were last written'
                : st ? 'when the numbers were last added to' : '';
            const rate = gaRate(a.goArounds.length, a.arrTotal);
            const named = a.airlines.filter(x => x.code !== '?' && x.code !== '*');
            const namedTypes = a.types.filter(x => x.code !== '?');
            tiles.replaceChildren(
                tile('ARR', String(a.arrTotal), a.mlatArr ? `+${a.mlatArr} MLAT` : '', 'sv-t-arr'),
                tile('DEP', String(a.depTotal), a.mlatDep ? `+${a.mlatDep} MLAT` : '', 'sv-t-dep'),
                tile('TOTAL', String(a.arrTotal + a.depTotal)),
                tile('G/A', String(a.goArounds.length), rate === null ? '' : `${rate} / 100 ARR`, a.goArounds.length ? 'sv-t-ga' : ''),
                tile('AIRLINES', String(named.length)),
                tile('TYPES', a.typesFrom === 'none' ? '--' : String(namedTypes.length),
                    a.typesFrom === 'some' ? 'part of the day' : ''),
                tile('RWY CHANGES', String(a.changes.length)));

            const order = a.runways.map(r => r.rwy);
            const colour = rwy => RWY_COLOURS[Math.max(0, order.indexOf(rwy)) % RWY_COLOURS.length];
            const legend = node('div', 'sv-legend');
            legend.append(node('span', 'sv-key sv-key-arr', 'ARR'), node('span', 'sv-key sv-key-dep', 'DEP'),
                node('span', 'sv-note', `per ${Math.round(a.bin_s / 60)} min, ADS-B`));
            const chart = section('MOVEMENTS', legend, movementsChart(a, range, now));

            const rwyLegend = node('div', 'sv-legend');
            for (const r of order) {
                const k = node('span', 'sv-key', r);
                k.style.setProperty('--key', colour(r));
                rwyLegend.append(k);
            }
            const total = a.arrTotal + a.depTotal;
            const rwyRows = a.runways.map(r => [r.rwy, String(r.arr), String(r.dep),
                total ? `${Math.round(100 * (r.arr + r.dep) / total)}%` : '--']);
            const changes = a.changes.length
                ? table(['TIME', 'FROM', 'TO'], a.changes.map(c => [hhmm(c.t, timeZone), c.from, c.to]), 'sv-small')
                : node('p', 'sv-none', 'no runway change');
            const rwySec = section('RUNWAYS', rwyLegend, runwayBand(a, colour),
                rwyRows.length ? table(['RWY', 'ARR', 'DEP', 'SHARE'], rwyRows) : node('p', 'sv-none', 'no movements'),
                changes);

            const airRows = rankRows(named, a.airlines.filter(x => x.code === '?' || x.code === '*'), TOP_AIRLINES, airlineLabel);
            const typeRows = rankRows(namedTypes, a.types.filter(x => x.code === '?'), TOP_TYPES, typeLabel);
            const typeSec = section('TYPES', a.typesFrom === 'none'
                ? node('p', 'sv-none', 'no type data')
                : typeRows.length ? table(['TYPE', 'ARR', 'DEP', 'TOTAL', ''], typeRows, 'sv-air')
                    : node('p', 'sv-none', 'no movements'),
            node('p', 'sv-note', a.typesFrom === 'none'
                ? 'counted by ICAO type designator when aircraft_db is set'
                : 'by ICAO type designator from aircraft_db; MLAT movements included'
                    + (a.typesFrom === 'some' ? '; only part of this day has them' : '')));
            const airSec = section('AIRLINES', airRows.length
                ? table(['CALLSIGN', 'ARR', 'DEP', 'TOTAL', ''], airRows, 'sv-air')
                : node('p', 'sv-none', 'no movements'),
            node('p', 'sv-note', 'by the first three letters of the callsign; MLAT movements included'));

            const gaSec = section('GO-AROUNDS', a.goArounds.length
                ? table(['TIME', 'FLIGHT', 'RWY'], a.goArounds.map(g => [hhmm(g.t, timeZone), gaCell(g), g.rwy || '--']))
                : node('p', 'sv-none', 'no go-around'));

            body.replaceChildren(chart, rwySec, airSec, typeSec, gaSec);
            prev.disabled = !dates.length || dates.indexOf(date) <= 0;
            next.disabled = !dates.length || dates.indexOf(date) >= dates.length - 1;
        }

        async function getJson(url) {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) throw new Error(res.status);
            return res.json();
        }

        // the day files of date (a missing one counts as empty)
        async function load(d) {
            const r = dayRange(d, timeZone);
            const got = await Promise.all(utcDays(r.start, r.end).map(u =>
                getJson(new URL(`stats-${u}.json`, new URL(o.base, location.href))).catch(() => null)));
            return got.filter(Boolean);
        }

        function isToday() {
            return date === localDate(Date.now() / 1000, timeZone);
        }

        async function show(d) {
            date = d;
            pick.value = d;
            msg.textContent = '';
            try {
                docs = await load(d);
            } catch (e) {
                docs = [];
            }
            const first = docs.find(x => x && x.icao);
            if (first) icao = first.icao;
            if (!docs.length) msg.textContent = 'No statistics for this day.';
            render();
            clearInterval(timer);
            timer = isToday() ? setInterval(async () => {
                try { docs = await load(date); render(); } catch (e) { /* keep what is shown */ }
            }, REFRESH_MS) : null;
        }

        async function start() {
            let list = null;
            try {
                list = await getJson(new URL('days.json', new URL(o.base, location.href)));
            } catch (e) {
                list = null;
            }
            const today = localDate(Date.now() / 1000, timeZone);
            dates = localDates(list && Array.isArray(list.days) ? list.days : [], timeZone);
            if (!dates.includes(today)) dates.push(today);
            dates.sort();
            pick.replaceChildren(...dates.slice().reverse().map(d => {
                const op = node('option', '', d);
                op.value = d;
                return op;
            }));
            const want = new URLSearchParams(location.search).get('date');
            await show(want && dates.includes(want) ? want : today);
        }

        let resizeT = null, lastW = 0;
        window.addEventListener('resize', () => {
            clearTimeout(resizeT);
            resizeT = setTimeout(() => {
                if (date && Math.abs(chartWidth() - lastW) > 20) render();
            }, 200);
        });

        pick.addEventListener('change', () => show(pick.value));
        prev.addEventListener('click', () => { const i = dates.indexOf(date); if (i > 0) show(dates[i - 1]); });
        next.addEventListener('click', () => { const i = dates.indexOf(date); if (i < dates.length - 1) show(dates[i + 1]); });

        async function text(url) {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) throw new Error(`${url}: ${res.status}`);
            return res.text();
        }
        save.addEventListener('click', async () => {
            if (save.disabled || !date) return;
            save.disabled = true;
            msg.textContent = 'Saving…';
            try {
                const [css, script] = await Promise.all([text(new URL('statsview.css', SELF)), text(SELF)]);
                const html = offlineHtml({ title: `${icao ? icao + ' · ' : ''}STATS · ${date}`, css, script,
                    data: saveData({ date, timeZone, icao, docs, final: Date.now() / 1000 >= dayRange(date, timeZone).end }) });
                const a = document.createElement('a');
                a.href = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
                a.download = saveName(icao, date);
                document.body.appendChild(a);
                a.click();
                a.remove();
                setTimeout(() => URL.revokeObjectURL(a.href), 5000);
                msg.textContent = '';
            } catch (e) {
                msg.textContent = `Cannot save: ${e.message}`;
            } finally {
                save.disabled = false;
            }
        });

        close.addEventListener('click', () => {
            window.close();
            // still here: the browser refused (a tab opened by hand, say)
            setTimeout(() => {
                if (!window.closed) msg.textContent = 'This tab cannot be closed from the page: close it in the browser.';
            }, 300);
        });

        if (saved) {
            date = saved.date;
            dayText.textContent = dayLabel(date);
            docs = saved.docs;
            dates = [date];
            render();
        } else if (o.offline) {
            msg.textContent = 'This file is not a saved STATS page.';
        } else {
            start();
        }
        return { show, refresh: () => date && show(date) };
    };
})(typeof window !== 'undefined' ? window : globalThis);
