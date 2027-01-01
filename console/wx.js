// toganomon console: the METAR and TAF decoded for the header (header.js),
// how old the METAR is and whether the TAF still holds, from the raw text
// (metar.txt / taf.txt). DOM-free (tests/console_test.js). The wind groups
// are read by Wind.parseWindToken (wind.js, loaded first).
//
//   Wx.parseMetar(raw, now)     { raw, icao, obsTime, wind, vis, sky, temp, dew, qnh, trend } or null
//   Wx.parseTaf(raw, now)       { raw, icao, issueTime, validFrom, validTo, validText, wind,
//                                 changes: [{ type, period, from, to, wind }] } or null
//   Wx.nextChange(taf, now)     the change group in force now or next, or null
//   Wx.formatWind(w)            "040°/5kt G15", "VRB/3kt", "CALM", "---"
//   Wx.formatZulu(date)         "0930Z"
//   Wx.formatTempDew(m)         "16/08℃", "-02/-05℃"
//   Wx.formatChange(c)          "TEMPO 0508/0513", "FM060300", "NONE"
//   Wx.metarTime(raw, now)      observation time (Date) of a METAR, or null
//   Wx.tafValidTo(raw, now)     end of a TAF's validity (Date), or null
//   Wx.minutesSince(date, now)  whole minutes, or null without a date
//   Wx.formatAge(minutes)       "12m", "1h05m", "?"
//   Wx.metarLevel(minutes, warn, alert)  'ok' | 'warn' | 'alert'
//   Wx.tafLevel(validTo, now)            'ok' | 'alert' (expired or unknown)
//   Wx.tafLines(raw)            the TAF cut before each change group (BECMG, TEMPO,
//                               FMddhhmm, PROBnn, INTER): one line each
(function (root) {
    'use strict';

    // Defaults for a METAR every hour (half-hourly stations may pass 60 / 120)
    const METAR_WARN_MIN = 90;
    const METAR_ALERT_MIN = 180;

    // DDHHMM (no month or year) put in the month that brings it nearest to
    // now, in UTC: a report from the end of last month read at the start of
    // this one, and a TAF's "24" hour, come out right.
    function resolveDayTime(day, hour, minute, now) {
        let best = null;
        for (const offset of [-1, 0, 1]) {
            const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + offset, day, hour, minute));
            // a day the month does not have (31 April) rolls over: not this month
            if (d.getUTCDate() !== day && !(hour === 24 && d.getUTCHours() === 0)) continue;
            if (!best || Math.abs(d - now) < Math.abs(best - now)) best = d;
        }
        return best;
    }

    function tokens(raw) {
        return typeof raw === 'string' ? raw.trim().split(/\s+/).filter(Boolean) : [];
    }

    function metarTime(raw, now = new Date()) {
        for (const t of tokens(raw)) {
            const m = t.match(/^(\d{2})(\d{2})(\d{2})Z$/);
            if (m) return resolveDayTime(+m[1], +m[2], +m[3], now);
        }
        return null;
    }

    // The first DDHH/DDHH (the validity; change groups come after it)
    function tafValidTo(raw, now = new Date()) {
        for (const t of tokens(raw)) {
            const m = t.match(/^(\d{2})(\d{2})\/(\d{2})(\d{2})$/);
            if (m) return resolveDayTime(+m[3], +m[4], 0, now);
        }
        return null;
    }

    function minutesSince(date, now = new Date()) {
        return date ? Math.floor((now - date) / 60000) : null;
    }

    function formatAge(minutes) {
        if (minutes === null || minutes === undefined) return '?';
        if (minutes < 60) return `${Math.max(minutes, 0)}m`;
        return `${Math.floor(minutes / 60)}h${String(minutes % 60).padStart(2, '0')}m`;
    }

    function metarLevel(minutes, warn = METAR_WARN_MIN, alert = METAR_ALERT_MIN) {
        if (minutes === null || minutes === undefined || minutes >= alert) return 'alert';
        return minutes >= warn ? 'warn' : 'ok';
    }

    function tafLevel(validTo, now = new Date()) {
        return !validTo || now >= validTo ? 'alert' : 'ok';
    }

    // "PROB30 TEMPO ..." stays one group
    function tafLines(raw) {
        const lines = [];
        for (const w of tokens(raw)) {
            const prev = lines.length ? lines[lines.length - 1] : null;
            const starts = /^(BECMG|TEMPO|INTER|FM\d{6}|PROB\d{2})$/.test(w) && !(prev && /^PROB\d{2}$/.test(prev[prev.length - 1]));
            if (starts || !prev) lines.push([w]);
            else prev.push(w);
        }
        return lines.map(l => l.join(' '));
    }

    // ---------- decoding ----------
    function windToken(t) {
        const W = root.Wind || (typeof require === 'function' ? require('./wind.js') : null);
        return W ? W.parseWindToken(t) : null;
    }
    const temp = s => (s.startsWith('M') ? -parseInt(s.slice(1), 10) : parseInt(s, 10));
    const TREND = ['NOSIG', 'BECMG', 'TEMPO'];
    // present weather (WMO No. 306 FM 15): intensity or VC, a descriptor,
    // phenomena; TS or a descriptor alone too (not NSW, not RE.. recent weather)
    const WEATHER = /^(VC|-|\+)?(?=[A-Z]{2})(MI|BC|PR|DR|BL|SH|TS|FZ)?(DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)*$/;

    function parseMetar(raw, now = new Date()) {
        const tk = tokens(raw);
        if (tk.length < 2) return null;
        const r = { raw: tk.join(' '), icao: null, obsTime: null, wind: null, vis: null, sky: null, temp: null, dew: null, qnh: null, trend: null,
            visM: null, ceiling: null, wx: [] };
        const layers = [];
        // the station by its place (SHRA, TSRA, AUTO are four letters too)
        let i = 0;
        if (tk[i] === 'METAR' || tk[i] === 'SPECI') i++;
        if (tk[i] === 'COR') i++;
        if (/^[A-Z]{4}$/.test(tk[i])) r.icao = tk[i++];
        // the trend and the remarks are not the observation
        let end = tk.findIndex((t, k) => k >= i && (t === 'RMK' || TREND.includes(t)));
        if (end === -1) end = tk.length;
        const rmk = tk.indexOf('RMK', end);
        if (TREND.includes(tk[end])) r.trend = tk.slice(end, rmk === -1 ? undefined : rmk).join(' ');
        for (const t of tk.slice(i, end)) {
            let m;
            if (!r.obsTime && (m = t.match(/^(\d{2})(\d{2})(\d{2})Z$/))) {
                r.obsTime = resolveDayTime(+m[1], +m[2], +m[3], now);
            } else if (!r.wind && windToken(t)) {
                r.wind = windToken(t);
            } else if (r.wind && !r.wind.calm && (m = t.match(/^(\d{3})V(\d{3})$/))) {
                r.wind.varFrom = +m[1];
                r.wind.varTo = +m[2];
            } else if (t === 'CAVOK') {
                r.vis = 'CAVOK';
                r.visM = 10000;
                r.sky = 'CLR';
            } else if (!r.vis && /^\d{4}$/.test(t)) {
                r.vis = t === '9999' ? '10km+' : `${parseInt(t, 10) / 1000}km`;
                r.visM = t === '9999' ? 10000 : parseInt(t, 10);
            } else if (/^((FEW|SCT|BKN|OVC)\d{3}|VV(\d{3}|\/\/\/))/.test(t)) {
                layers.push(t);
            } else if (WEATHER.test(t)) {
                r.wx.push(t);
            } else if (!r.sky && ['NSC', 'SKC', 'NCD', 'CLR'].includes(t)) {
                r.sky = t;
            } else if ((m = t.match(/^(M?\d{2})\/(M?\d{2})?$/))) {
                r.temp = temp(m[1]);
                r.dew = m[2] ? temp(m[2]) : null;
            } else if ((m = t.match(/^Q(\d{4})$/))) {
                r.qnh = `${parseInt(m[1], 10)}hPa`;
            } else if ((m = t.match(/^A(\d{4})$/))) {
                r.qnh = `${(parseInt(m[1], 10) / 100).toFixed(2)}inHg`;
            }
        }
        // the ceiling: the lowest BKN, OVC or VV layer (feet; VV/// as 0),
        // shown as SKY; without one, the first layer as before
        for (const t of layers) {
            const m = t.match(/^(BKN|OVC|VV)(\d{3}|\/\/\/)/);
            if (!m) continue;
            const ft = m[2] === '///' ? 0 : parseInt(m[2], 10) * 100;
            if (r.ceiling === null || ft < r.ceiling) { r.ceiling = ft; r.sky = t; }
        }
        if (!r.sky && layers.length) r.sky = layers[0];
        return r;
    }

    // What got worse from the report before (prev) to this one (cur): a Set
    // of 'vis' (the visibility went down), 'sky' (the ceiling went down, or
    // there is one now) and 'wx' (a weather not there before, or stronger).
    // Better, and QNH or the temperature, are not marked. Empty unless prev
    // is an earlier report.
    const STRENGTH = { VC: 0, '-': 1, '': 2, '+': 3 };
    function weatherOf(list) {
        const out = new Map();
        for (const w of list || []) {
            const m = w.match(/^(VC|-|\+)?(.*)$/);
            out.set(m[2], Math.max(out.get(m[2]) ?? -1, STRENGTH[m[1] || '']));
        }
        return out;
    }
    function worse(prev, cur) {
        const out = new Set();
        if (!prev || !cur || !prev.obsTime || !cur.obsTime || !(prev.obsTime < cur.obsTime)) return out;
        if (prev.visM !== null && cur.visM !== null && cur.visM < prev.visM) out.add('vis');
        if (cur.ceiling !== null && (prev.ceiling === null || cur.ceiling < prev.ceiling)) out.add('sky');
        const before = weatherOf(prev.wx);
        for (const [k, s] of weatherOf(cur.wx)) if (!before.has(k) || s > before.get(k)) out.add('wx');
        return out;
    }

    // the issue time, the validity, the base forecast's wind and the change
    // groups (BECMG, TEMPO, FM, PROBnn; PROB30 TEMPO is one)
    function parseTaf(raw, now = new Date()) {
        const tk = tokens(raw);
        if (tk.length < 2) return null;
        const r = { raw: tk.join(' '), icao: null, issueTime: null, validFrom: null, validTo: null, validText: null, wind: null, changes: [] };
        let i = 0;
        while (['TAF', 'AMD', 'COR'].includes(tk[i])) i++;
        if (/^[A-Z]{4}$/.test(tk[i])) r.icao = tk[i++];
        const period = t => {
            const m = t && t.match(/^(\d{2})(\d{2})\/(\d{2})(\d{2})$/);
            return m ? { text: t, from: resolveDayTime(+m[1], +m[2], 0, now), to: resolveDayTime(+m[3], +m[4], 0, now) } : null;
        };
        let cur = null;          // null: the base forecast
        for (; i < tk.length; i++) {
            const t = tk[i];
            let m;
            if (!r.issueTime && (m = t.match(/^(\d{2})(\d{2})(\d{2})Z$/))) {
                r.issueTime = resolveDayTime(+m[1], +m[2], +m[3], now);
            } else if (!r.validText && !cur && period(t)) {
                const p = period(t);
                Object.assign(r, { validText: p.text, validFrom: p.from, validTo: p.to });
            } else if (/^PROB\d{2}$/.test(t) || t === 'BECMG' || t === 'TEMPO') {
                if (t === 'TEMPO' && cur && /^PROB/.test(cur.type) && !cur.period) { cur.type += ' TEMPO'; continue; }
                cur = { type: t, period: null, from: null, to: null, wind: null };
                r.changes.push(cur);
            } else if ((m = t.match(/^FM(\d{2})(\d{2})(\d{2})$/))) {
                cur = { type: 'FM', period: t.slice(2), from: resolveDayTime(+m[1], +m[2], +m[3], now), to: null, wind: null };
                r.changes.push(cur);
            } else if (cur && !cur.period && period(t)) {
                const p = period(t);
                Object.assign(cur, { period: p.text, from: p.from, to: p.to });
            } else if (windToken(t)) {
                if (cur) { if (!cur.wind) cur.wind = windToken(t); } else if (!r.wind) r.wind = windToken(t);
            }
        }
        // an FM holds until the next FM (or the end of the TAF)
        r.changes.forEach((c, k) => {
            if (c.type !== 'FM') return;
            const next = r.changes.slice(k + 1).find(n => n.type === 'FM');
            c.to = next ? next.from : r.validTo;
        });
        return r;
    }

    function nextChange(taf, now = new Date()) {
        return (taf && taf.changes.find(c => c.to && c.to > now)) || null;
    }

    function formatChange(c) {
        if (!c) return 'NONE';
        return c.type === 'FM' ? `FM${c.period}` : `${c.type} ${c.period || ''}`.trim();
    }

    function formatWind(w) {
        if (!w) return '---';
        if (w.calm) return 'CALM';
        const dir = w.vrb ? 'VRB' : `${String(w.dir).padStart(3, '0')}°`;
        return `${dir}/${w.spd}${w.unit}${w.gust !== null ? ` G${w.gust}` : ''}`;
    }

    function formatZulu(date) {
        if (!date) return '---';
        return `${String(date.getUTCHours()).padStart(2, '0')}${String(date.getUTCMinutes()).padStart(2, '0')}Z`;
    }

    function formatTempDew(m) {
        if (!m || m.temp === null) return '---';
        const f = v => (v === null ? '--' : `${v < 0 ? '-' : ''}${String(Math.abs(v)).padStart(2, '0')}`);
        return `${f(m.temp)}/${f(m.dew)}℃`;
    }

    const Wx = {
        resolveDayTime, metarTime, tafValidTo, minutesSince, formatAge, metarLevel, tafLevel, tafLines,
        parseMetar, parseTaf, nextChange, formatChange, formatWind, formatZulu, formatTempDew, worse,
    };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Wx;
        return;
    }
    root.Wx = Wx;
})(typeof window !== 'undefined' ? window : globalThis);
