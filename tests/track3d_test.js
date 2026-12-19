#!/usr/bin/env node
// Tests for the DOM-free parts of console/track3d.js. Run: node tests/track3d_test.js
'use strict';
const assert = require('assert');
const path = require('path');
const T = require(path.join(__dirname, '..', 'console', 'track3d.js'));

let failed = 0;
function t(label, fn) {
    try {
        fn();
        console.log(`ok   track3d ${label}`);
    } catch (e) {
        failed++;
        console.log(`FAIL track3d ${label}: ${e.message}`);
    }
}

const FRAME = { rwy: '34', center: [10.0, 20.0], true_track: 330, length_m: 2800 };
function rec(over) {
    return Object.assign({
        v: 1, t: 1796100000, kind: 'arr', rwy: '34', hex: 'ABC123', flight: 'ABC123 ', reg: 'JA01AB', type: 'B738',
        cat: 'A3', src: 'adsb', landed: true, elev_ft: 13, qnh: 1020, frame: FRAME, t0: 1796099100,
        p: [[0, -30, 1, 6000, 230, -900, 0, 3000], [450, -15, 0, 3000, 180, -800, 0, null], [900, -1.4, 0, 0, 140, null, 1, null]],
    }, over || {});
}

t('validateRecord: keeps a good record, normalises fields', () => {
    const r = T.validateRecord(rec());
    assert.strictEqual(r.key, 'abc123|arr|1796100000');
    assert.strictEqual(r.hex, 'abc123');
    assert.strictEqual(r.flight, 'ABC123');
    assert.strictEqual(r.elev, 13);
    assert.strictEqual(r.p.length, 3);
    assert.deepStrictEqual(r.p[2], [900, -1.4, 0, 0, 140, null, 1, null]);
});

t('validateRecord: rejects what cannot be drawn', () => {
    for (const bad of [null, 'x', rec({ v: 2 }), rec({ kind: 'taxi' }), rec({ hex: '<b>' }), rec({ rwy: '3 4' }),
        rec({ frame: null }), rec({ frame: { center: ['a', 1], true_track: 1 } }), rec({ p: 'x' }),
        rec({ p: [[0, 1, 2, 3]] }), rec({ t: '1' })]) {
        assert.strictEqual(T.validateRecord(bad), null, JSON.stringify(bad).slice(0, 60));
    }
});

t('validateRecord: drops bad points, caps strings and sizes', () => {
    const p = [[0, 1, 2, 300], null, [1, 'x', 2, 3], [2, 1, 2, 99999], [3, 900, 0, 0], [4, 1, 2, 400, 'fast', null, 7, 'x']];
    const r = T.validateRecord(rec({ p, flight: 'A'.repeat(100), frame: Object.assign({}, FRAME, { length_m: 99999 }) }));
    assert.deepStrictEqual(r.p, [[0, 1, 2, 300, null, null, 0, null], [4, 1, 2, 400, null, null, 0, null]]);
    assert.strictEqual(r.flight.length, 40);
    assert.strictEqual(r.frame.length_m, null);
    const many = [];
    for (let i = 0; i < T.MAX_POINTS + 10; i++) many.push([i, 0, 0, 0]);
    assert.strictEqual(T.validateRecord(rec({ p: many })).p.length, T.MAX_POINTS);
});

t('parseLines: one per movement (later line wins), bad lines counted', () => {
    const a = JSON.stringify(rec());
    const b = JSON.stringify(rec({ flight: 'XYZ9' }));
    const c = JSON.stringify(rec({ t: 1796100500, kind: 'dep' }));
    const out = T.parseLines(`${a}\n{broken\n\n${c}\n${b}\n${JSON.stringify(rec({ v: 9 }))}`);
    assert.strictEqual(out.records.length, 2);
    assert.strictEqual(out.bad, 2);
    assert.strictEqual(out.records[0].flight, 'XYZ9');
    assert.strictEqual(out.records[1].kind, 'dep');
});

t('saveDoc: ADS-B positions only, round trip through parseFile', () => {
    const r = T.validateRecord(rec());
    const text = JSON.stringify(T.saveDoc([r]));
    const back = T.parseFile(text);
    assert.strictEqual(back.records.length, 1);
    assert.deepStrictEqual(back.records[0].p, r.p.filter(q => q[6] === 0));      // the MLAT point left out
    assert.ok(!text.includes(',1,null]'));
    // a track with fewer than 2 ADS-B positions is not saved at all
    const m = T.validateRecord(rec({ src: 'mlat', p: [[0, -30, 1, 6000, 230, -900, 1, null], [450, -15, 0, 3000, 180, -800, 1, null], [500, -14, 0, 2900, 180, -800, 0, null]] }));
    assert.deepStrictEqual(T.saveDoc([m]).records, []);
    assert.strictEqual(T.saveDoc([r, m]).records.length, 1);
    assert.strictEqual(T.parseFile(JSON.stringify(rec()) + '\n').records.length, 1);
    assert.strictEqual(T.parseFile('{"format":"other","version":1,"records":[]}').records.length, 0);
    assert.strictEqual(T.parseFile(null).records.length, 0);
    assert.strictEqual(T.saveName([r]), 'track-20261201T0440Z-ABC123-arr.html');
});

t('offlineHtml: one page, nothing closes a script or the style early', () => {
    const html = T.offlineHtml({
        title: 'TRACK 3D · A<B', css: '.a{} </style><b>', license: 'MIT -- x',
        scripts: ['var a = "</script><script>alert(1)</script>"; var b = "<!--";', 'var c = 1;'],
        data: { records: [], note: '</script><!--' },
    });
    assert.strictEqual((html.match(/<\/script>/g) || []).length, 4);              // 2 scripts, data, boot
    assert.strictEqual((html.match(/<\/style>/g) || []).length, 1);
    assert.strictEqual((html.match(/<!--/g) || []).length, 1);                     // the licence comment only
    assert.ok(html.includes('<title>TRACK 3D · A&lt;B</title>'));
    assert.ok(html.includes('MIT - - x'));
    const data = html.match(/<script type="application\/json" id="t3-data">(.*?)<\/script>/)[1];
    assert.deepStrictEqual(JSON.parse(data), { records: [], note: '</script><!--' });
    assert.ok(html.includes('{ offline: JSON.parse('));
});

t('missedMarks: the arrival whose track holds a missed approach', () => {
    const arr = T.validateRecord(rec());                                              // track 1796099100..1796100000
    const later = T.validateRecord(rec({ t: 1796103000, t0: 1796102100 }));
    const dep = T.validateRecord(rec({ kind: 'dep', t: 1796099500, t0: 1796099500 }));
    const m = T.missedMarks([arr, later, dep], [
        { hex: 'ABC123', t: 1796099400, missed: true },        // in arr's track
        { hex: 'abc123', t: 1796099450, missed: false },       // not missed
        { hex: 'def456', t: 1796099400, missed: true },        // another aircraft
        { hex: 'abc123', t: 1796101000, missed: true },        // in no track
        { hex: 'abc123', t: 1796102500, missed: true },        // in later's
    ]);
    assert.deepStrictEqual([...m.entries()], [[arr.key, [1796099400]], [later.key, [1796102500]]]);
    assert.strictEqual(T.missedMarks([arr], null).size, 0);
});

t('missedArrival: the first arrival of the aircraft whose track holds the missed approach', () => {
    const arr = T.validateRecord(rec());                                              // track 1796099100..1796100000
    const later = T.validateRecord(rec({ t: 1796103000, t0: 1796098000 }));           // holds it too, lands later
    const dep = T.validateRecord(rec({ kind: 'dep', t: 1796099500, t0: 1796099300 }));
    assert.strictEqual(T.missedArrival([later, dep, arr], { hex: 'ABC123', t: 1796099400 }), arr);
    assert.strictEqual(T.missedArrival([later, dep], { hex: 'abc123', t: 1796099400 }), later);
    assert.strictEqual(T.missedArrival([arr], { hex: 'abc123', t: 1796098000 }), null);   // before its track
    assert.strictEqual(T.missedArrival([arr], { hex: 'def456', t: 1796099400 }), null);
});

t('panelsStep: the panels for a saved movement, MAP ONLY again back live', () => {
    let r = T.panelsStep({ max: true }, 'record');
    assert.deepStrictEqual([r.max, r.st.auto], [false, true]);                 // MAP ONLY left for it
    r = T.panelsStep(Object.assign(r.st, { max: false }), 'record');
    assert.strictEqual(r.max, null);                                           // another one: as it is
    r = T.panelsStep(r.st, 'live');
    assert.deepStrictEqual([r.max, r.st.auto], [true, false]);                 // back live: MAP ONLY again
    // panels open by choice: live leaves them
    assert.strictEqual(T.panelsStep({ max: false }, 'live').max, null);
    // MAP ONLY pressed while a saved movement is shown: kept for the next ones
    r = T.panelsStep({ max: false, auto: true }, 'user', true, true);
    assert.deepStrictEqual(r.st, { max: true, auto: false, keep: true });
    assert.strictEqual(T.panelsStep(r.st, 'record').max, null);
    r = T.panelsStep(r.st, 'live');
    assert.deepStrictEqual([r.max, r.st.keep], [null, false]);                 // live forgets it
    // ALL PANELS pressed for a saved movement: not taken back live
    r = T.panelsStep({ max: false, auto: true }, 'user', false, true);
    assert.strictEqual(T.panelsStep(r.st, 'live').max, null);
});

t('gaKeys: both halves of a go-around, nothing else', () => {
    const arr = T.validateRecord(rec());
    const dep = T.validateRecord(rec({ kind: 'dep', t: 1796100300, ga: { arr_t: 1796100000 } }));
    const quick = T.validateRecord(rec({ kind: 'dep', t: 1796100200 }));              // not marked
    const lone = T.validateRecord(rec({ kind: 'dep', t: 1796100300, hex: 'def456', ga: { arr_t: 1796100000 } }));
    assert.deepStrictEqual([...T.gaKeys([arr, quick, dep])].sort(), [arr.key, dep.key].sort());
    assert.deepStrictEqual([...T.gaKeys([lone])], [lone.key]);     // its approach in another file: the climb still marked
    assert.strictEqual(T.gaKeys([arr, quick]).size, 0);
});

t('partnerOf: only the climb toganomon marked as a go-around, with its arrival', () => {
    const arr = T.validateRecord(rec());
    const dep = T.validateRecord(rec({ kind: 'dep', t: 1796100300, ga: { arr_t: 1796100000 } }));
    const quick = T.validateRecord(rec({ kind: 'dep', t: 1796100200 }));              // not marked
    const other = T.validateRecord(rec({ kind: 'dep', t: 1796100300, hex: 'def456', ga: { arr_t: 1796100000 } }));
    assert.strictEqual(dep.gaArr, 1796100000);
    assert.strictEqual(T.partnerOf(arr, [arr, quick, dep, other]), dep);
    assert.strictEqual(T.partnerOf(dep, [arr, quick, dep, other]), arr);
    assert.strictEqual(T.partnerOf(quick, [arr, quick]), null);
    assert.strictEqual(T.partnerOf(arr, [arr, quick]), null);
    assert.strictEqual(T.validateRecord(rec({ ga: { arr_t: 1 } })).gaArr, null);     // only on a departure
    assert.strictEqual(T.validateRecord(rec({ kind: 'dep', ga: { arr_t: 'x' } })).gaArr, null);
    const back = T.parseFile(JSON.stringify(T.saveDoc([arr, dep]))).records;
    assert.strictEqual(T.partnerOf(back[0], back), back[1]);
});

t('chainOf: the whole go-around loop, up to the landing', () => {
    const arr1 = T.validateRecord(rec());
    const ga1 = T.validateRecord(rec({ kind: 'dep', t: 1796100060, ga: { arr_t: 1796100000 } }));
    const arr2 = T.validateRecord(rec({ t: 1796100900, t0: 1796100000 }));              // points up to its own time
    const ga2 = T.validateRecord(rec({ kind: 'dep', t: 1796100960, ga: { arr_t: 1796100900 } }));
    const arr3 = T.validateRecord(rec({ t: 1796101800 }));
    const later = T.validateRecord(rec({ kind: 'dep', t: 1796110000 }));                    // the next flight
    const far = T.validateRecord(rec({ t: 1796100060 + 3601 }));
    const other = T.validateRecord(rec({ hex: 'def456', t: 1796100500 }));
    const all = [later, arr3, ga2, other, arr2, ga1, arr1];
    const keys = c => c.map(r => `${r.kind}${r.t - 1796100000}`);
    for (const r of [arr1, ga1, arr2, ga2, arr3])
        assert.deepStrictEqual(keys(T.chainOf(r, all)), ['arr0', 'dep60', 'arr900', 'dep960', 'arr1800']);
    assert.deepStrictEqual(keys(T.chainOf(later, all)), ['dep10000']);
    assert.deepStrictEqual(keys(T.chainOf(arr1, [arr1, ga1, far])), ['arr0', 'dep60']);      // too late: not the loop
    assert.deepStrictEqual(keys(T.chainOf(arr1, [arr1, later])), ['arr0']);
    // phases: approach, go-around round the loop, landing from the last arrival
    const s = T.buildSamples(T.chainOf(arr2, [arr1, ga1, arr2]));
    assert.deepStrictEqual([...new Set(s.map(x => x.phase))], ['app', 'ga', 'ldg']);
    assert.ok(s.every(x => (x.t < arr1.t ? 'app' : x.t < arr2.t ? 'ga' : 'ldg') === x.phase));
    assert.deepStrictEqual(T.movementItems([arr1, ga1, arr2]).map(i => i.tag), ['ARR', 'G/A', 'ARR']);
    assert.ok(T.movementItems([arr1, ga1, arr2])[2].title.startsWith('Landing'));
});

t('reframe: same frame unchanged, other end flips, back and forth', () => {
    assert.deepStrictEqual(T.reframe(1, 2, FRAME, FRAME), [1, 2]);
    const opp = Object.assign({}, FRAME, { rwy: '16', true_track: 150 });
    const [a, c] = T.reframe(-5, 0.5, FRAME, opp);
    assert.ok(Math.abs(a - 5) < 1e-9 && Math.abs(c + 0.5) < 1e-9);
    const moved = { rwy: '05', center: [10.01, 20.02], true_track: 50 };
    const [x, y] = T.reframe(3, -1, FRAME, moved);
    const [p, q] = T.reframe(x, y, moved, FRAME);
    assert.ok(Math.abs(p - 3) < 1e-9 && Math.abs(q + 1) < 1e-9);
});

t('buildSamples / phaseAt: arrival, departure, go-around', () => {
    const arr = T.validateRecord(rec());
    const gaArr = T.validateRecord(rec({ landed: false }));
    const s = T.buildSamples([arr]);
    assert.deepStrictEqual(s.map(x => x.phase), ['app', 'app', 'ldg']);     // from the arrival time on
    assert.deepStrictEqual(T.buildSamples([T.validateRecord(rec({ landed: false }))]).map(x => x.phase), ['app', 'app', 'ldg']);
    assert.strictEqual(s[0].mcp, 3000 - 13);
    assert.ok(Math.abs(s[2].thr - 0) < 1e-9);         // at the threshold (-1.4 km = -length/2)
    assert.strictEqual(s[2].mlat, true);
    const dep = T.validateRecord(rec({ kind: 'dep', t: 1796100300, t0: 1796100100,
        p: [[0, -1.4, 0, 0, 0, 0, 0, null], [100, 2, 0, 0, 150, 0, 0, null], [200, 6, 0, 1500, 180, 2000, 0, null]] }));
    assert.deepStrictEqual(T.buildSamples([dep]).map(x => x.phase), ['dep', 'dep', 'dep']);
    const ga = T.buildSamples([gaArr, dep]);      // the pair (partnerOf decides which)
    assert.deepStrictEqual(ga.map(x => x.t - 1796099100), [0, 450, 900, 1000, 1100, 1200]);
    assert.deepStrictEqual(ga.map(x => x.phase), ['app', 'app', 'ga', 'ga', 'ga', 'ga']);
});

t('segments: gaps over GAP_S, MLAT runs, phases', () => {
    const r = T.validateRecord(rec({ p: [[0, -9, 0, 3000], [10, -8, 0, 2900], [200, -5, 0, 2000], [210, -4, 0, 1800, null, null, 1], [220, -3, 0, 1500]] }));
    const runs = T.segments(T.buildSamples([r]));
    assert.deepStrictEqual(runs.map(x => [x.i0, x.i1, x.gap, x.mlat]),
        [[0, 1, false, false], [1, 2, true, false], [2, 3, false, true], [3, 4, false, false]]);
});

t('sampleAt: interpolates, clamps, marks a gap', () => {
    const r = T.validateRecord(rec({ p: [[0, -10, 0, 3000, 200], [10, -9, 0, 2900, 190], [200, -5, 0, 2000, 160]] }));
    const s = T.buildSamples([r]);
    const m = T.sampleAt(s, r.t0 + 5);
    assert.strictEqual(m.h, 2950);
    assert.strictEqual(m.gs, 195);
    assert.strictEqual(m.gap, false);
    assert.strictEqual(T.sampleAt(s, r.t0 + 100).gap, true);
    assert.strictEqual(T.sampleAt(s, 0).h, 3000);
    assert.strictEqual(T.sampleAt(s, 2e9).h, 2000);
});

t('dayOptions: days.json in the page\'s days, newest first, today on top, NOW', () => {
    // UTC: one day per file
    const d = T.dayOptions({ keep_days: 30, days: ['2026-12-01', '2026-12-08', 'x', 5, '2026-12-09'] }, '2026-12-10', null, 'UTC', true);
    assert.deepStrictEqual(d.now, { value: 'now', text: 'NOW' });
    assert.strictEqual(d.label, 'TRACKS KEPT 30 DAYS');
    assert.deepStrictEqual(d.options, [
        { value: '2026-12-10', text: '2026-12-10 today' },
        { value: '2026-12-09', text: '2026-12-09' },
        { value: '2026-12-08', text: '2026-12-08' },
        { value: '2026-12-01', text: '2026-12-01' }]);
    // Asia/Tokyo: the UTC day 12-09 is 12-09 09:00 to 12-10 09:00 there
    const j = T.dayOptions({ keep_days: 30, days: ['2026-12-08', '2026-12-09'] }, '2026-12-10', null, 'Asia/Tokyo', false);
    assert.strictEqual(j.now, null);
    assert.deepStrictEqual(j.options.map(x => x.value), ['2026-12-10', '2026-12-09', '2026-12-08']);
    assert.strictEqual(j.options[0].text, '2026-12-10 today');
    // a day shown that the file does not list yet; today listed once
    const e = T.dayOptions({ keep_days: 1, days: ['2026-12-10'] }, '2026-12-10', '2026-12-05', 'UTC', false);
    assert.strictEqual(e.label, 'TRACKS KEPT 1 DAY');
    assert.deepStrictEqual(e.options.map(x => x.value), ['2026-12-10', '2026-12-05']);
    assert.strictEqual(T.dayOptions({ days: [] }, '2026-12-10', null, 'UTC', false).label, 'TRACKS');
    assert.strictEqual(T.dayOptions(null, '2026-12-10'), null);
    assert.strictEqual(T.dayOptions({ keep_days: 7 }, '2026-12-10'), null);
});

t('localDay: a day in a time zone and the UTC day files it needs', () => {
    const j = T.localDay('2026-12-10', 'Asia/Tokyo');
    assert.strictEqual(j.start, Date.UTC(2026, 11, 9, 15) / 1000);
    assert.strictEqual(j.end, Date.UTC(2026, 11, 10, 15) / 1000);
    assert.deepStrictEqual(j.files, ['tracks-2026-12-09.jsonl', 'tracks-2026-12-10.jsonl']);
    const u = T.localDay('2026-12-10', 'UTC');
    assert.deepStrictEqual([u.start, u.end - u.start, u.files], [Date.UTC(2026, 11, 10) / 1000, 86400, ['tracks-2026-12-10.jsonl']]);
    // New York, the day summer time starts (2026-03-08): 23 hours, from 05:00 UTC
    const n = T.localDay('2026-03-08', 'America/New_York');
    assert.strictEqual(n.start, Date.UTC(2026, 2, 8, 5) / 1000);
    assert.strictEqual(n.end - n.start, 23 * 3600);
    assert.deepStrictEqual(n.files, ['tracks-2026-03-08.jsonl', 'tracks-2026-03-09.jsonl']);
    assert.strictEqual(T.zoneOffset(Date.UTC(2026, 11, 10) / 1000, 'Asia/Tokyo'), 9 * 3600);
    assert.strictEqual(T.zoneOffset(0, 'No/Such_Zone'), 0);
});

t('oppositeEnd, dayName, movementItems, esc', () => {
    assert.strictEqual(T.oppositeEnd('34'), '16');
    assert.strictEqual(T.oppositeEnd('16L'), '34R');
    assert.strictEqual(T.oppositeEnd('09'), '27');
    assert.strictEqual(T.oppositeEnd('36'), '18');
    assert.strictEqual(T.oppositeEnd('x'), '');
    assert.strictEqual(T.dayName(1796169599), 'tracks-2026-12-01.jsonl');
    assert.strictEqual(T.dayName(1796169600), 'tracks-2026-12-02.jsonl');
    const arr = T.validateRecord(rec()), dep = T.validateRecord(rec({ kind: 'dep', t: 1796100300 }));
    assert.deepStrictEqual(T.movementItems([arr, dep]).map(i => i.tag), ['ARR', 'G/A']);
    assert.strictEqual(T.esc('<a href="x">\'</a>'), '&lt;a href=&quot;x&quot;&gt;&#39;&lt;/a&gt;');
    assert.strictEqual(T.clock(1796100000, 'Asia/Tokyo'), '13:40:00');
});


t('groundFrame: same end, opposite end turned round, any, fallback', () => {
    const r34 = T.validateRecord(rec());
    const r16 = T.validateRecord(rec({ rwy: '16', frame: Object.assign({}, FRAME, { rwy: '16', true_track: 150 }) }));
    assert.strictEqual(T.groundFrame('34', [r16, r34]), r34.frame);
    const f = T.groundFrame('16', [r34]);
    assert.deepStrictEqual([f.rwy, f.true_track, f.center], ['16', 150, FRAME.center]);
    assert.strictEqual(r34.frame.rwy, '34');                     // not changed
    assert.strictEqual(T.groundFrame('09', [r34]), r34.frame);
    assert.strictEqual(T.groundFrame('09', [], FRAME), FRAME);
    assert.strictEqual(T.groundFrame('09', []), null);
});

t('spanSide: before, inside (or overlapping), after', () => {
    assert.strictEqual(T.spanSide({ t: 90 }, 100, 200), -1);
    assert.strictEqual(T.spanSide({ t: 99.5 }, 100, 200), 0);
    assert.strictEqual(T.spanSide({ t: 80, dur: 30 }, 100, 200), 0);
    assert.strictEqual(T.spanSide({ t: 150 }, 100, 200), 0);
    assert.strictEqual(T.spanSide({ t: 202 }, 100, 200), 1);
});

t('copyText: date and time in the zone, title, text', () => {
    // 2026-12-02 01:12:27 UTC = 10:12:27 JST
    const it = { t: 1796173947, title: 'ACARS H1 XX0001', text: '  line 1\nline 2 \n' };
    assert.strictEqual(T.copyText(it, 'Asia/Tokyo'), '2026-12-02 10:12:27 ACARS H1 XX0001\n\nline 1\nline 2\n');
    assert.strictEqual(T.copyText(it, 'UTC'), '2026-12-02 01:12:27 ACARS H1 XX0001\n\nline 1\nline 2\n');
    // the date follows the zone: 23:00 UTC is the next day in JST
    assert.strictEqual(T.day(1796166000, 'UTC'), '2026-12-01');
    assert.strictEqual(T.day(1796166000, 'Asia/Tokyo'), '2026-12-02');
});

t('copyText: span, no title, no text', () => {
    assert.strictEqual(T.copyText({ t: 1796173947, dur: 60, text: 'x' }, 'UTC'), '2026-12-02 01:12:27 - 01:13:27\n\nx\n');
    assert.strictEqual(T.copyText({ t: 1796173947, title: 'a', text: '  ' }, 'UTC'), '');
    assert.strictEqual(T.copyText({ t: 1796173947, title: 'a' }, 'UTC'), '');
    assert.strictEqual(T.copyText(null, 'UTC'), '');
});

const COV = {
    v: 1, t: 1796100000, n_days: 2, days: ['2026-12-01', '2026-12-02'], complete: true,
    params: { v: 1, cell_km: 2, cell_ft: 1000, gap_s: 60, arp: [33.5, 130.4] },
    // [i, j, k, ADS-B s, gap s, tracks]
    cells: [[0, 0, 0, 100, 0, 3], [1, -2, 1, 50, 50, 3], [-3, 4, 2, 10, 90, 4], [0, 1, 6, 80, 20, 3],
        [2, 2, 0, 90, 10, 3], 'bad', [0, 0, -1, 1, 1, 1], [0, 0, 0, 0, 0, 0], [0, 0, 0, -1, 5, 0], [0, 0]],
};

t('liveArp: the arp option first, then the map, then coverage; none without', () => {
    const map = { arp: [33.6, 130.5] }, cov = { arp: [33.7, 130.6] };
    // no map and no coverage (a fresh install): the airport's arp alone is enough
    assert.deepStrictEqual(T.liveArp([33.585899, 130.451004], null, null), [33.585899, 130.451004]);
    assert.deepStrictEqual(T.liveArp([33.5, 130.4], map, cov), [33.5, 130.4]);
    assert.deepStrictEqual(T.liveArp(null, map, cov), [33.6, 130.5]);
    assert.deepStrictEqual(T.liveArp(undefined, null, cov), [33.7, 130.6]);
    assert.deepStrictEqual(T.liveArp(['x', 130.4], { arp: 'bad' }, cov), [33.7, 130.6]);
    assert.strictEqual(T.liveArp(null, null, null), null);
});

t('TOUR: candidates in the air by ADS-B, not the one shown nor recent ones', () => {
    const ac = (hex, o) => Object.assign({ hex, lat: 33.6, lon: 130.4, seen_pos: 1, alt_baro: 30000 }, o);
    const doc = { aircraft: [ac('aaaaaa'), ac('bbbbbb', { alt_baro: 'ground' }), ac('cccccc', { seen_pos: 9 }),
        ac('dddddd', { mlat: ['lat', 'lon'] }), ac('eeeeee', { type: 'mlat' }), ac('ffffff'), ac('111111'), ac('xyz')] };
    assert.deepStrictEqual(T.tourCandidates(doc, 'AAAAAA', ['ffffff']).map(a => a.hex), ['111111']);
    assert.deepStrictEqual(T.tourCandidates(null, null, null), []);
});

t('TOUR: climbing, descending, low or turning is likelier than level cruise', () => {
    const L = T.TOUR_LIVELY;
    assert.strictEqual(T.tourWeight({ alt_baro: 36000, baro_rate: 64, track_rate: 0 }), 1);
    assert.strictEqual(T.tourWeight({ alt_baro: 36000, baro_rate: -1600 }), L);
    assert.strictEqual(T.tourWeight({ alt_baro: 36000, geom_rate: 512 }), L);      // geom_rate without baro_rate
    assert.strictEqual(T.tourWeight({ alt_baro: 2150, baro_rate: 0 }), L);         // level, but low on the approach
    assert.strictEqual(T.tourWeight({ alt_baro: 13150, baro_rate: 0, track_rate: 1.03 }), L);
    assert.strictEqual(T.tourWeight({ alt_baro: 13150, baro_rate: 0, track_rate: -0.4 }), 1);
    const cruise = { hex: 'aaaaaa', alt_baro: 36000 }, climb = { hex: 'bbbbbb', alt_baro: 20000, baro_rate: 1500 };
    // weights 1 and L: the first 1/(1+L) of [0, 1) is the cruising one
    assert.strictEqual(T.tourChoose([cruise, climb], () => 0.99 / (1 + L)), cruise);
    assert.strictEqual(T.tourChoose([cruise, climb], () => 1.01 / (1 + L)), climb);
    assert.strictEqual(T.tourChoose([cruise, climb], () => 0.999999), climb);
    assert.strictEqual(T.tourChoose([], () => 0.5), null);
    let n = 0;
    for (let i = 0; i < 1000; i++) if (T.tourChoose([cruise, climb], () => i / 1000) === climb) n++;
    assert.strictEqual(n, Math.round(1000 * L / (1 + L)));
});

t('airportLines: every runway, 10 NM of centreline each way, a tick a mile', () => {
    const north = { center: [33.5859, 130.4510], true_track: 0 };
    // a north-south runway at the reference point, 3000 m
    const rw = { ends: ['36', '18'], true_track: 0, center: [33.5859, 130.4510], length_m: 3000 };
    const L = T.airportLines([rw], north, null);
    const near = (x, y) => Math.abs(x - y) < 1e-6;
    assert.strictEqual(L.rwy.length, 1);
    const [a1, c1, a2, c2] = L.rwy[0];
    assert.ok(near(a1, -1.5) && near(a2, 1.5) && near(c1, 0) && near(c2, 0));
    assert.strictEqual(L.ext.length, 2);
    assert.ok(near(L.ext[0][0], -1.5 - 10 * T.NM_KM) && near(L.ext[1][2], 1.5 + 10 * T.NM_KM));
    assert.strictEqual(L.ticks.length, 2 * T.AIRPORT_EXT_NM);
    // an east-west runway 1 km east: across the north frame
    const ew = { ends: ['09', '27'], true_track: 90, center: [33.5859, 130.4510 + 1 / (111.2 * Math.cos(33.5859 * Math.PI / 180))] };
    const M = T.airportLines([rw, ew], north, null);
    assert.strictEqual(M.rwy.length, 2);
    const e = M.rwy[1];      // 2500 m without length_m, centred 1 km east (c = +1)
    assert.ok(Math.abs(e[0]) < 1e-3 && Math.abs(e[1] - (1 - 1.25)) < 1e-3 && Math.abs(e[3] - (1 + 1.25)) < 1e-3);
    // the record's own runway is drawn elsewhere, with its labels
    assert.strictEqual(T.airportLines([rw, ew], north, '18').rwy.length, 1);
    // bad entries and no frame: nothing
    assert.strictEqual(T.airportLines([{ ends: ['16'] }, null, { ends: ['1', '19'], true_track: 'x', center: [1, 2] }], north, null).rwy.length, 0);
    assert.deepStrictEqual(T.airportLines([rw], null, null), { rwy: [], ext: [], ticks: [] });
    assert.deepStrictEqual(T.airportLines(undefined, north, null), { rwy: [], ext: [], ticks: [] });
});

t('parseCoverage: good cells only, bad docs null', () => {
    const c = T.parseCoverage(COV);
    assert.deepStrictEqual(c.arp, [33.5, 130.4]);
    assert.strictEqual(c.cells.length, 5);
    assert.deepStrictEqual(c.days, ['2026-12-01', '2026-12-02']);
    assert.strictEqual(T.parseCoverage({ cells: [] }), null);
    assert.strictEqual(T.parseCoverage(Object.assign({}, COV, { params: Object.assign({}, COV.params, { cell_km: 0 }) })), null);
    assert.strictEqual(T.parseCoverage(null), null);
});

t('coverageBoxes: lost share, level, height limit', () => {
    const b = T.coverageBoxes(T.parseCoverage(COV), 5000);
    assert.deepStrictEqual(b.map(x => [x.i, x.j, x.k, x.level]), [[1, -2, 1, 2], [-3, 4, 2, 3]]);
    assert.strictEqual(b[1].bad, 0.9);
    // 20 % lost at k 6: only when the limit is above 6000 ft
    assert.ok(T.coverageBoxes(T.parseCoverage(COV), 10000).some(x => x.k === 6 && x.level === 0));
    assert.deepStrictEqual(T.coverageBoxes(null, 5000), []);
});

// ---------- live ----------

const ARP = [33.5859, 130.4510];
const CTX = { arp: ARP, elev: 30, qnh: 1023.25, hex: 'abc123', flight: 'TST1', reg: 'JA01AB', type: 'B738' };
// a trace point: [dt, lat, lon, alt, gs, track, flags, vrate, details, type]
const tp = (dt, dlat, alt, over) => Object.assign([dt, ARP[0] + dlat, ARP[1], alt, 250, 0, 0, -500, null, 'adsb_icao'], over || {});

t('enOf / heightOf: north-up km from the reference point, feet above the airport on QNH', () => {
    const [n, e] = T.enOf(ARP[0] + 0.1, ARP[1] + 0.1, ARP);
    assert.ok(Math.abs(n - 11.12) < 1e-9);
    assert.ok(Math.abs(e - 11.12 * Math.cos((ARP[0] + 0.05) * Math.PI / 180)) < 1e-9);
    assert.strictEqual(T.heightOf(3000, CTX), 3000 + 270 - 30);          // 10 hPa above standard
    assert.strictEqual(T.heightOf('ground', CTX), 0);
    assert.strictEqual(T.heightOf(null, CTX), null);
    assert.strictEqual(T.heightOf(1000, { arp: ARP }), 1000);
});

t('fromTrace: both files merged, the last leg, stale and position-less points out, MLAT marked', () => {
    const full = { icao: 'abc123', timestamp: 1796100000, trace: [
        tp(0, -0.5, 9000), tp(10, -0.4, 8000, { 6: 2 }), tp(20, -0.3, 7000), tp(30, -0.2, 6000, { 6: 1 }),
        tp(40, null, 5000, { 1: null }), tp(50, -0.1, 4000, { 9: 'mlat' }), tp(55, -0.09, null)] };
    const recent = { icao: 'abc123', timestamp: 1796100040, trace: [tp(10, -0.1, 4000, { 9: 'mlat' }), tp(20, -0.05, 3000)] };
    const r = T.fromTrace([full, recent, null, { trace: 'x' }], CTX);
    assert.strictEqual(r.kind, 'fly');
    assert.strictEqual(r.t0, 1796100010);                            // the new leg starts there
    assert.deepStrictEqual(r.p.map(q => q[0]), [0, 10, 40, 50]);     // 30 stale, 40 no lat, 55 no height; 50 once
    assert.deepStrictEqual(r.p.map(q => q[6]), [0, 0, 1, 0]);
    assert.strictEqual(r.p[0][3], 8000 + 270 - 30);
    assert.deepStrictEqual(r.frame, { rwy: null, center: ARP, true_track: 0 });
    const v = T.validateRecord(r);
    assert.strictEqual(v.key, 'abc123|fly|1796100010');
    assert.strictEqual(v.rwy, null);
    assert.strictEqual(v.liveFrom, null);
    assert.strictEqual(T.fromTrace([], CTX).p.length, 0);
    assert.strictEqual(T.validateRecord(T.fromTrace([], CTX)), null);   // nothing to draw yet
});

t('fromTrace: a long time without a position starts a new leg (landed and left out of range)', () => {
    const G = T.FLY_LEG_GAP_S;
    const d = { timestamp: 1796100000, trace: [tp(0, 0, 0), tp(60, 0.2, 16000), tp(70, 0.3, 16000, { 1: null }),
        tp(60 + G, 0.3, 13000), tp(70 + G, 0.2, 12000)] };
    const r = T.fromTrace([d], CTX);
    assert.strictEqual(r.t0, 1796100000 + 60 + G);
    assert.deepStrictEqual(r.p.map(q => q[3]), [13000 + 240, 12000 + 240]);
    d.trace[3][0] = 59 + G;                 // a second short: one leg
    assert.strictEqual(T.fromTrace([d], CTX).p.length, 4);
});

t('livePoint: a new position only, at the time it was heard', () => {
    const ac = { hex: 'abc123', lat: ARP[0] + 0.01, lon: ARP[1], seen_pos: 0.4, alt_baro: 2000, gs: 180, baro_rate: -700,
        nav_altitude_mcp: 3000 };
    const q = T.livePoint(ac, 1796100090, 1796100000, CTX, 1796100100.4);
    assert.deepStrictEqual(q.map(x => (typeof x === 'number' ? Math.round(x * 1000) / 1000 : x)),
        [100, 1.112, 0, 2240, 180, -700, 0, 3000]);
    assert.strictEqual(T.livePoint(ac, 1796100099.8, 1796100000, CTX, 1796100100.4), null);     // already have it
    assert.strictEqual(T.livePoint(Object.assign({}, ac, { seen_pos: 5 }), null, 1796100000, CTX, 1796100100), null);   // old
    assert.strictEqual(T.livePoint(Object.assign({}, ac, { lat: undefined }), null, 1796100000, CTX, 1796100100), null);
    assert.strictEqual(T.livePoint(Object.assign({}, ac, { alt_baro: undefined }), null, 1796100000, CTX, 1796100100), null);
    assert.strictEqual(T.livePoint(Object.assign({}, ac, { mlat: ['lat', 'lon'] }), null, 1796100000, CTX, 1796100100)[6], 1);
    assert.strictEqual(T.livePoint(Object.assign({}, ac, { alt_baro: 'ground' }), null, 1796100000, CTX, 1796100100)[3], 0);
});

t('liveList: aircraft with a position, by callsign, hex-only last', () => {
    const doc = { now: 1, aircraft: [
        { hex: '86dd00', lat: 1, lon: 2, alt_baro: 4925, mlat: ['lat', 'lon'] },
        { hex: 'ABC123', flight: 'JJP587  ', lat: 1, lon: 2, alt_baro: 12000 },
        { hex: '8500aa', flight: 'ANA240', lat: 1, lon: 2, alt_baro: 'ground' },
        { hex: '8500bb', flight: 'NOPOS1', alt_baro: 3000 },
        { hex: '<x>', lat: 1, lon: 2 }, null] };
    assert.deepStrictEqual(T.liveList(doc).map(x => [x.hex, x.label]), [
        ['8500aa', 'ANA240 · GND'], ['abc123', 'JJP587 · 12,000 ft'], ['86dd00', '86DD00 · 4,925 ft (MLAT)']]);
    assert.deepStrictEqual(T.liveList(null), []);
});

t('altHsl: tar1090 hues by height, grey on the ground', () => {
    assert.deepStrictEqual(T.altHsl(0), [0, 0, 45]);
    assert.deepStrictEqual(T.altHsl(null), [0, 0, 40]);
    assert.strictEqual(T.altHsl(1000)[0], 26.3);
    assert.strictEqual(T.altHsl(2000)[0], 32.5);
    assert.strictEqual(T.altHsl(10000)[0], 112.5);          // halfway 9000 -> 11000: 85 -> 140
    assert.strictEqual(T.altHsl(40000)[0], 300);
    assert.strictEqual(T.altHsl(45000)[0], 300);
});

t('trailSync: only new points converted; the same lines as built anew', () => {
    let calls = 0;
    const conv = q => { calls++; return [q[1], q[3], q[2], q[0] % 1, 0.5, 1, q[0] - 0.5]; };
    const pt = t => [t, t * 2, -t, t * 10];
    const expect = (b, p) => {
        assert.strictEqual(b.n, p.length);
        for (let k = 0; k < p.length; k++) {
            const j = (b.start + k) * 3, v = conv(p[k]);
            assert.deepStrictEqual([b.pos[j], b.pos[j + 1], b.pos[j + 2], b.age[b.start + k], b.ts[b.start + k]], [v[0], v[1], v[2], v[6], p[k][0]]);
        }
    };
    const b = T.trailBuf(16);
    let p = [pt(1), pt(2), pt(3)];
    assert.deepStrictEqual(T.trailSync(b, p, conv), { from: 0, count: 9 });
    calls = 0;
    assert.strictEqual(T.trailSync(b, p, conv), null);                 // nothing new: nothing converted
    assert.strictEqual(calls, 0);
    // a second: one new at the end, one gone from the front
    p = [pt(2), pt(3), pt(4)];
    assert.deepStrictEqual(T.trailSync(b, p, conv), { from: 9, count: 3 });
    assert.strictEqual(calls, 1);
    assert.strictEqual(b.start, 1);
    calls = 0; expect(b, p); calls = 0;
    // running for a long time: moved to the front now and then, never grown
    for (let t = 5; t < 200; t++) { p.push(pt(t)); p.shift(); T.trailSync(b, p, conv); }
    assert.strictEqual(b.cap, 16);
    expect(b, p);
    // more points than fit: grown, all kept
    for (let t = 200; t < 240; t++) p.push(pt(t));
    assert.deepStrictEqual(T.trailSync(b, p, conv), { full: true });
    assert.ok(b.cap >= p.length);
    expect(b, p);
    // a trail that does not continue this one (all its points older): anew
    p = [pt(50), pt(51)];
    T.trailSync(b, p, conv);
    expect(b, p);
    // all gone
    assert.strictEqual(T.trailSync(b, [], conv), null);
    assert.strictEqual(b.n, 0);
});
t('pendRange: seconds not drawn add up; a full change wins', () => {
    assert.strictEqual(T.pendRange(null, null), null);
    assert.deepStrictEqual(T.pendRange(null, { from: 30, count: 3 }), { from: 30, count: 3 });
    // three seconds in a background tab: one range over all three points
    let p = null;
    for (const from of [30, 33, 36]) p = T.pendRange(p, { from, count: 3 });
    assert.deepStrictEqual(p, { from: 30, count: 9 });
    assert.deepStrictEqual(T.pendRange(p, null), p);                       // nothing new
    assert.strictEqual(T.pendRange(p, { full: true }), 'full');
    assert.strictEqual(T.pendRange('full', { from: 39, count: 3 }), 'full');
});
t('skyUpdate: new positions only, the one skipped left out, kept while heard, dropped after the gap', () => {
    const trails = new Map();
    const doc = (now, list) => ({ now, aircraft: list });
    const a = (hex, lat, seen, over) => Object.assign({ hex, flight: 'F' + hex, lat, lon: ARP[1], seen_pos: seen, alt_baro: 5000 }, over || {});
    T.skyUpdate(trails, doc(1000, [a('aaa111', ARP[0], 0.5), a('bbb222', ARP[0], 0.5), a('ccc333', ARP[0], 30)]), CTX, 'bbb222', 900);
    assert.deepStrictEqual([...trails.keys()], ['aaa111']);          // bbb222 skipped, ccc333 position too old
    assert.strictEqual(trails.get('aaa111').p[0][0], 999.5);         // absolute time it was heard
    T.skyUpdate(trails, doc(1001, [a('aaa111', ARP[0] + 0.01, 1.5)]), CTX, null, 900);
    assert.strictEqual(trails.get('aaa111').tip[0], 999.5);          // the same position again
    // gone from aircraft.json: the line stays until OTHERS_GAP_S without a position
    T.skyUpdate(trails, doc(1300, []), CTX, null, 900);
    assert.strictEqual(trails.has('aaa111'), true);
    T.skyUpdate(trails, doc(999.5 + T.OTHERS_GAP_S, []), CTX, null, 900);
    assert.strictEqual(trails.has('aaa111'), false);
    assert.strictEqual(T.skyUpdate(trails, null, CTX, null, 900), trails);
});
t('skyUpdate: thinned as tar1090 (a point on a turn, a climb, a change of speed, else every OTHERS_EVERY_S), the tip always', () => {
    const trails = new Map();
    const at = (now, over) => ({ now, aircraft: [Object.assign({ hex: 'aaa111', flight: 'JAL1', lat: ARP[0] + now * 1e-4, lon: ARP[1],
        seen_pos: 0, alt_baro: 5000, gs: 250, track: 90 }, over || {})] });
    for (let t = 0; t <= 30; t++) T.skyUpdate(trails, at(1000 + t), CTX, null, 3600);
    let tr = trails.get('aaa111');
    assert.deepStrictEqual(tr.p.map(q => q[0]), [1000, 1015, 1030]);     // straight and level
    assert.strictEqual(tr.tip[0], 1030);
    T.skyUpdate(trails, at(1031), CTX, null, 3600);
    assert.strictEqual(tr.p.length, 3);
    assert.strictEqual(tr.tip[0], 1031);                                  // where it is, not kept
    T.skyUpdate(trails, at(1032, { track: 97 }), CTX, null, 3600);       // turned 7 deg
    T.skyUpdate(trails, at(1033, { track: 99 }), CTX, null, 3600);       // 2 deg more: not yet
    T.skyUpdate(trails, at(1034, { alt_baro: 5200 }), CTX, null, 3600);  // climbed 200 ft
    T.skyUpdate(trails, at(1035, { alt_baro: 5200, gs: 262 }), CTX, null, 3600);   // 12 kt faster
    assert.deepStrictEqual(tr.p.map(q => q[0]), [1000, 1015, 1030, 1032, 1034, 1035]);
    // a holding stack: kept far past 15 minutes while heard, up to keepS
    for (let t = 36; t <= 4000; t += 10) T.skyUpdate(trails, at(1000 + t, { alt_baro: 5200, gs: 262, track: (t * 3) % 360 }), CTX, null, 3600);
    tr = trails.get('aaa111');
    const last = tr.tip[0];
    assert.ok(tr.p[0][0] >= last - 3600 && tr.p[0][0] < last - 3500, 'trimmed to keepS');
    assert.ok(tr.p.length > 300);
});
t('skyUpdate: another flight starts a new line (a new callsign, a take-off, back after the gap)', () => {
    const trails = new Map();
    const at = (now, over) => ({ now, aircraft: [Object.assign({ hex: 'aaa111', flight: 'JAL305', lat: ARP[0] + now * 1e-5, lon: ARP[1],
        seen_pos: 0, alt_baro: 1000, gs: 140, track: 160 }, over || {})] });
    T.skyUpdate(trails, at(1000), CTX, null, 3600);
    const first = trails.get('aaa111');
    T.skyUpdate(trails, at(1001, { alt_baro: 'ground', gs: 20 }), CTX, null, 3600);
    assert.strictEqual(trails.get('aaa111'), first);                      // landed: the same line
    T.skyUpdate(trails, at(1100, { alt_baro: 'ground', gs: 10 }), CTX, null, 3600);
    T.skyUpdate(trails, at(1200, { alt_baro: 300, gs: 150 }), CTX, null, 3600);   // took off
    const second = trails.get('aaa111');
    assert.notStrictEqual(second, first);
    assert.deepStrictEqual(second.p.map(q => q[0]), [1200]);
    T.skyUpdate(trails, at(1201, { flight: 'JAL306', alt_baro: 500 }), CTX, null, 3600);   // a new callsign
    const third = trails.get('aaa111');
    assert.notStrictEqual(third, second);
    assert.strictEqual(third.flight, 'JAL306');
    T.skyUpdate(trails, at(1201 + T.OTHERS_GAP_S - 1, { flight: 'JAL306', alt_baro: 600 }), CTX, null, 3600);
    assert.strictEqual(trails.get('aaa111'), third);                      // back within the gap: the same line
    T.skyUpdate(trails, at(1201 + 2 * T.OTHERS_GAP_S, { flight: 'JAL306', alt_baro: 700 }), CTX, null, 3600);
    assert.notStrictEqual(trails.get('aaa111'), third);                   // gone longer: a new line
});

t('liveState: frozen when gone or silent for LIVE_FREEZE_S', () => {
    assert.strictEqual(T.liveState(1000, true, 1000 + T.LIVE_FREEZE_S - 1), 'live');
    assert.strictEqual(T.liveState(1000, true, 1000 + T.LIVE_FREEZE_S), 'frozen');
    assert.strictEqual(T.liveState(1000, false, 1001), 'frozen');
    assert.strictEqual(T.liveState(null, true, 1001), 'frozen');
});

t('a live record: phases, the LIVE event, SAVE without MLAT, its name', () => {
    const raw = T.fromTrace([{ timestamp: 1796100000, trace: [tp(0, -0.3, 6000), tp(10, -0.2, 5000), tp(20, -0.1, 4000, { 9: 'mlat' })] }], CTX);
    raw.p.push([30, -5, 0, 3000, 200, null, 0, null]);
    raw.live_from = 1796100030;
    const r = T.validateRecord(raw);
    assert.strictEqual(r.liveFrom, 1796100030);
    assert.deepStrictEqual(T.buildSamples([r]).map(s => s.phase), ['fly', 'fly', 'fly', 'live']);
    const it = T.movementItems([r]);
    assert.deepStrictEqual(it.map(x => [x.t, x.tag]), [[1796100030, 'LIVE']]);
    assert.deepStrictEqual(T.movementItems([T.validateRecord(Object.assign({}, raw, { live_from: null }))]), []);
    const doc = T.saveDoc([r]);
    assert.deepStrictEqual(doc.records[0].p.map(q => q[0]), [0, 10, 30]);
    assert.strictEqual(doc.records[0].live_from, 1796100030);
    assert.strictEqual(doc.records[0].kind, 'fly');
    assert.strictEqual(T.validateRecord(doc.records[0]).liveFrom, 1796100030);      // the saved file reads it back
    assert.match(T.saveName([r]), /^track-\d{8}T\d{4}Z-TST1-live\.html$/);
    // only arrivals, departures and live records
    assert.strictEqual(T.validateRecord(Object.assign({}, raw, { kind: 'taxi' })), null);
    // an arrival still needs its runway
    assert.strictEqual(T.validateRecord(rec({ rwy: null })), null);
});

t('buildSamples: a live record drawn in a runway frame', () => {
    const r = T.validateRecord(T.fromTrace([{ timestamp: 1796100000, trace: [tp(0, -0.1, 3000), tp(10, 0, 2000)] }], CTX));
    const ground = { rwy: '34', center: ARP, true_track: 0, length_m: 2800 };
    const s = T.buildSamples([r], ground);
    assert.ok(Math.abs(s[1].a) < 1e-9 && Math.abs(s[0].a + 11.12) < 1e-9);
    const turned = T.buildSamples([r], Object.assign({}, ground, { true_track: 90 }));
    assert.ok(Math.abs(turned[0].c - 11.12) < 1e-6);      // south of the centre is right of an eastward runway
});

t('HIDE MLAT: aircraft placed by MLAT left out of aircraft.json', () => {
    const doc = { now: 1, aircraft: [{ hex: 'aaaaaa', lat: 1, lon: 2 }, { hex: 'bbbbbb', lat: 1, lon: 2, mlat: ['lat', 'lon'] },
        { hex: 'cccccc', lat: 1, lon: 2, type: 'mlat' }, { hex: 'dddddd', lat: 1, lon: 2, mlat: ['gs'] }] };
    const got = T.noMlatDoc(doc);
    assert.deepStrictEqual(got.aircraft.map(a => a.hex), ['aaaaaa', 'dddddd']);
    assert.strictEqual(got.now, 1);
    assert.strictEqual(doc.aircraft.length, 4);                  // the doc read stays whole
    const clean = { aircraft: [{ hex: 'aaaaaa' }] };
    assert.strictEqual(T.noMlatDoc(clean), clean);
    assert.strictEqual(T.noMlatDoc(null), null);
});

t('HIDE MLAT: a record without its MLAT points, an MLAT movement not at all', () => {
    const r = T.validateRecord(rec());                           // its last point is MLAT
    const got = T.noMlatRecord(r);
    assert.deepStrictEqual(got.p.map(q => q[0]), [0, 450]);
    assert.strictEqual(r.p.length, 3);                           // the record read stays whole
    const adsb = T.validateRecord(rec({ p: [[0, -30, 1, 6000, 230, -900, 0, null], [450, -15, 0, 3000, 180, -800, 0, null]] }));
    assert.strictEqual(T.noMlatRecord(adsb), adsb);
    assert.strictEqual(T.noMlatRecord(T.validateRecord(rec({ src: 'mlat' }))), null);
    // fewer than 2 points left: nothing to draw
    assert.strictEqual(T.noMlatRecord(T.validateRecord(rec({ p: [[0, -30, 1, 6000, 230, -900, 1, null], [450, -15, 0, 3000, 180, -800, 0, null]] }))), null);
    // a live record: one ADS-B point is enough, none is not
    const fly = q => T.validateRecord(rec({ kind: 'fly', rwy: null, p: q }));
    assert.strictEqual(T.noMlatRecord(fly([[0, -3, 0, 3000, 180, null, 1, null], [5, -2, 0, 2900, 180, null, 0, null]])).p.length, 1);
    assert.strictEqual(T.noMlatRecord(fly([[0, -3, 0, 3000, 180, null, 1, null]])), null);
    assert.strictEqual(T.noMlatRecord(null), null);
});

// ---------- WIND ----------
t('metarWind: the first wind group, in knots', () => {
    assert.deepStrictEqual(T.metarWind('RJFF 120000Z 25028G38KT 9999 FEW020 08/M02 Q1012'), { dir: 250, spd: 28, gust: 38 });
    assert.deepStrictEqual(T.metarWind('RJFF 120000Z VRB03KT CAVOK'), { dir: null, spd: 3, gust: null });
    assert.deepStrictEqual(T.metarWind('UUEE 120000Z 36005MPS 9999'), { dir: 0, spd: 10, gust: null });
    assert.strictEqual(T.metarWind('RJFF 120000Z 9999 RMK 25028KT'), null);
    assert.strictEqual(T.metarWind(null), null);
});
t('windLevel: as wind_log.py (gust crosswind 10/15/20/25, tailwind 5/10)', () => {
    const L = (dir, spd, gust, track) => T.windLevel({ dir, spd, gust }, track);
    assert.strictEqual(L(150, 8, null, 155), 0);           // the log's usual line: headwind
    assert.strictEqual(L(250, 10, null, 160), 1);          // straight across, 10 kt
    assert.strictEqual(L(250, 12, 18, 160), 2);            // the gust counts
    assert.strictEqual(L(250, 20, null, 160), 3);
    assert.strictEqual(L(250, 18, 28, 160), 4);
    assert.strictEqual(L(340, 6, null, 160), 1);           // tailwind 6
    assert.strictEqual(L(340, 10, null, 160), 2);          // tailwind 10: no higher than 2
    assert.strictEqual(L(null, 3, null, 160), null);       // VRB
    assert.strictEqual(T.windLevel(null, 160), null);
    assert.strictEqual(L(250, 20, null, null), null);
});
t('windRunway: low, near, along a runway', () => {
    const ctx = { arp: ARP, elev: 30, qnh: 1013.25 };
    const rws = [{ ends: ['16', '34'], true_track: 157 }];
    const ac = o => Object.assign({ lat: ARP[0] + 0.05, lon: ARP[1], alt_baro: 1500, track: 340 }, o);
    assert.strictEqual(T.windRunway(ac(), ctx, rws), 337);
    assert.strictEqual(T.windRunway(ac({ track: 150 }), ctx, rws), 157);
    assert.strictEqual(T.windRunway(ac({ track: 250 }), ctx, rws), null);        // across
    assert.strictEqual(T.windRunway(ac({ alt_baro: 3500 }), ctx, rws), null);    // too high
    assert.strictEqual(T.windRunway(ac({ alt_baro: 'ground' }), ctx, rws), null);
    assert.strictEqual(T.windRunway(ac({ lat: ARP[0] + 0.2 }), ctx, rws), null);  // 22 km out
    assert.strictEqual(T.windRunway(ac({ track: undefined }), ctx, rws), null);
    assert.strictEqual(T.windRunway(ac(), ctx, []), null);
});
t('windRings: two to a beat, none at level 0', () => {
    assert.deepStrictEqual(T.windRings(1, 0, 0), []);
    const r = T.windRings(0.3, 1, 0);         // 0.3 s into a 2 s beat: both rings
    assert.strictEqual(r.length, 2);
    assert.ok(r.some(x => x.second) && r.some(x => !x.second));
    assert.ok(r.every(x => x.age >= 0 && x.age < 1));
    assert.deepStrictEqual(T.windRings(1.9, 1, 0), []);   // resting before the next beat
    for (let t = 0; t < 3; t += 0.05) assert.ok(T.windRings(t, 4, 0.3).length <= 4);
});

t('airportWatch: landing, take-off and their rolls, not taxiing', () => {
    const ctx = { arp: ARP, elev: 30, qnh: 1013.25 };
    const rws = [{ ends: ['16', '34'], true_track: 157 }];
    const ac = o => Object.assign({ hex: 'abc123', lat: ARP[0] + 0.05, lon: ARP[1], alt_baro: 1500, track: 340, gs: 140, seen_pos: 0.5 }, o);
    assert.strictEqual(T.airportWatch(ac(), ctx, rws), true);                                   // on final
    assert.strictEqual(T.airportWatch(ac({ alt_baro: 5000 }), ctx, rws), false);
    assert.strictEqual(T.airportWatch(ac({ lat: ARP[0], alt_baro: 'ground', gs: 120 }), ctx, rws), true);    // the roll
    assert.strictEqual(T.airportWatch(ac({ lat: ARP[0], alt_baro: 'ground', gs: 20 }), ctx, rws), false);    // taxiing
    assert.strictEqual(T.airportWatch(ac({ lat: ARP[0], alt_baro: 'ground', gs: 120, track: 250 }), ctx, rws), false);
    assert.strictEqual(T.airportWatch(ac({ alt_baro: 'ground', gs: 120 }), ctx, rws), false);    // 5.6 km out
});
t('flightKind: arrivals 5-60 km, departures 2-40 km, by the route', () => {
    const at = km => ({ hex: 'abc123', lat: ARP[0] + km / 111.2, lon: ARP[1] });   // km north
    const arr = ['RJTT', 'RJFF'], dep = ['RJFF', 'RJTT'];
    assert.strictEqual(T.flightKind(at(30), ARP, 'RJFF', arr, true), 'arr');
    assert.strictEqual(T.flightKind(at(4), ARP, 'RJFF', arr, true), null);       // too near
    assert.strictEqual(T.flightKind(at(65), ARP, 'RJFF', arr, true), null);      // too far
    assert.strictEqual(T.flightKind(at(3), ARP, 'RJFF', dep, null), 'dep');      // not checked yet: counts
    assert.strictEqual(T.flightKind(at(1), ARP, 'RJFF', dep, true), null);
    assert.strictEqual(T.flightKind(at(45), ARP, 'RJFF', dep, true), null);
    assert.strictEqual(T.flightKind(at(30), ARP, 'RJFF', arr, false), null);     // contradicted
    assert.strictEqual(T.flightKind(at(30), ARP, 'RJFF', ['RJTT', 'RJBB'], true), null);
    assert.strictEqual(T.flightKind(at(30), ARP, 'RJFF', null, null), null);
    assert.strictEqual(T.flightKind(at(30), ARP, 'RJFF', ['RJFF', 'RKSI', 'RJFF'], true), 'arr');   // a round trip
});
t('flightKind: view 3 takes arrivals from the runway on (arrKm)', () => {
    const at = km => ({ hex: 'abc123', lat: ARP[0] + km / 111.2, lon: ARP[1] });
    assert.strictEqual(T.flightKind(at(1), ARP, 'RJFF', ['RJTT', 'RJFF'], true, T.AIRPORT3_ARR_KM), 'arr');
    assert.strictEqual(T.flightKind(at(65), ARP, 'RJFF', ['RJTT', 'RJFF'], true, T.AIRPORT3_ARR_KM), null);
});
t('nextRank: the way to go, to the threshold on a final, else by the final entry', () => {
    const rws = [{ ends: ['16', '34'], true_track: 150, center: ARP, length_m: 2800 }];
    // s km short of the centre along a landing on track tt, x km to its right
    const pt = (tt, s, x, track) => {
        const a = tt * Math.PI / 180, n = -s * Math.cos(a) - x * Math.sin(a), e = -s * Math.sin(a) + x * Math.cos(a);
        return { lat: ARP[0] + n / 111.2, lon: ARP[1] + e / (111.2 * Math.cos(ARP[0] * Math.PI / 180)), track };
    };
    const near = (v, w) => assert.ok(Math.abs(v - w) < 0.1, `${v} vs ${w}`);
    const entry = T.NEXT_ENTRY_NM * T.NM_KM;
    let r = T.nextRank(pt(150, 11.4, 0.3, 152), rws, null);            // on the final of 16, 10 km to go
    assert.strictEqual(r.final, true); assert.strictEqual(r.track, 150); near(r.km, 10);
    r = T.nextRank(pt(330, 6.4, -0.5, 328), rws, null);                 // on the final of 34
    assert.strictEqual(r.track, 330); near(r.km, 5);
    r = T.nextRank(pt(150, 0, 0, 150), rws, null);                      // over the runway: none to go
    assert.strictEqual(r.final, true); near(r.km, 0);
    // abeam the field on a downwind (track 330, 4 km to the side): by the entry of 16
    r = T.nextRank(pt(150, 0, 4, 330), rws, 150);
    assert.strictEqual(r.final, false); near(r.km, Math.hypot(1.4 + entry, 4) + entry);
    // it comes after one on the final 10 km out, though nearer the field
    assert.ok(r.km > T.nextRank(pt(150, 11.4, 0.3, 152), rws, 150).km);
    // in use: only that direction counts
    assert.strictEqual(T.nextRank(pt(330, 6.4, -0.5, 328), rws, 150).final, false);
    assert.strictEqual(T.nextRank({ lat: 'x' }, rws, null), null);
    assert.strictEqual(T.nextRank(pt(150, 5, 0, 150), [], null), null);
});
t('nextList: the arrivals by the routes, the next first; one on a final sets the direction in use', () => {
    const rws = [{ ends: ['16', '34'], true_track: 150, center: ARP, length_m: 2800 }];
    const pt = (hex, flight, tt, s, x, track) => {
        const a = tt * Math.PI / 180, n = -s * Math.cos(a) - x * Math.sin(a), e = -s * Math.sin(a) + x * Math.cos(a);
        return { hex, flight, lat: ARP[0] + n / 111.2, lon: ARP[1] + e / (111.2 * Math.cos(ARP[0] * Math.PI / 180)),
            track, alt_baro: 3000, seen_pos: 1 };
    };
    const legs = { 'ARR1': ['RJTT', 'RJFF'], 'ARR2': ['RJCC', 'RJFF'], 'DEP1': ['RJFF', 'RJTT'] };
    const routes = { get: f => legs[f.trim()] || null, check: () => true };
    const doc = { aircraft: [
        pt('aaaaa1', 'ARR1', 150, 0, 4, 330),        // downwind abeam the field
        pt('aaaaa2', 'ARR2', 150, 11.4, 0.2, 150),   // final of 16, 10 km to go
        pt('aaaaa3', 'DEP1', 150, 3, 0, 150),        // a departure: left out
    ] };
    const o = { arp: ARP, icao: 'RJFF', runways: rws, routes, use: null };
    const n = T.nextList(doc, o);
    assert.deepStrictEqual(n.list.map(x => x.a.hex), ['aaaaa2', 'aaaaa1']);
    assert.strictEqual(n.use, 150);
    assert.strictEqual(n.list[0].final, true);
    assert.deepStrictEqual(T.nextList(doc, Object.assign({}, o, { done: new Map([['aaaaa2', 1]]) })).list.map(x => x.a.hex), ['aaaaa1']);
    // no routes: only the one seen on a final (onFinal) is left
    assert.deepStrictEqual(T.nextList(doc, Object.assign({}, o, { routes: null })).list.map(x => x.a.hex), ['aaaaa2']);
    // one not heard for a while (low on a final) stays, up to NEXT_STALE_S
    doc.aircraft[1].seen_pos = T.NEXT_STALE_S - 1;
    assert.strictEqual(T.nextList(doc, o).list[0].a.hex, 'aaaaa2');
    doc.aircraft[1].seen_pos = T.NEXT_STALE_S + 1;
    assert.deepStrictEqual(T.nextList(doc, o).list.map(x => x.a.hex), ['aaaaa1']);
});
t('nextList: one seen on a final by ADS-B is an arrival whatever its route says; not one high over the line or climbing', () => {
    const rws = [{ ends: ['16', '34'], true_track: 150, center: ARP, length_m: 2800 }];
    const pt = (hex, flight, s, x, track, alt, rate) => {
        const a = 150 * Math.PI / 180, n = -s * Math.cos(a) - x * Math.sin(a), e = -s * Math.sin(a) + x * Math.cos(a);
        const p = { hex, flight, lat: ARP[0] + n / 111.2, lon: ARP[1] + e / (111.2 * Math.cos(ARP[0] * Math.PI / 180)),
            track, alt_baro: alt, seen_pos: 1 };
        if (rate !== undefined) p.baro_rate = rate;
        return p;
    };
    const legs = { 'BAD1': ['RJTT', 'RJFF'], 'OTH1': ['RJTT', 'RJBB'] };
    const routes = { get: f => legs[f.trim()] || null, check: l => l !== legs.BAD1 };
    const o = { arp: ARP, icao: 'RJFF', runways: rws, routes, use: null };
    const hexes = (ac) => T.nextList({ aircraft: ac }, o).list.map(x => x.a.hex);
    // 15 km short of the centre (13.6 km to go): the glide path about 2,340 ft, the cap about 4,340 ft
    assert.deepStrictEqual(hexes([pt('bbbbb1', 'NONE1', 15, 0.3, 152, 4000, -700)]), ['bbbbb1']);     // no route
    assert.deepStrictEqual(hexes([pt('bbbbb2', 'BAD1', 15, 0.3, 152, 4000, -700)]), ['bbbbb2']);      // a route that does not fit
    assert.deepStrictEqual(hexes([pt('bbbbb3', 'OTH1', 15, 0.3, 152, 4000)]), ['bbbbb3']);           // to elsewhere, no rate
    assert.deepStrictEqual(hexes([pt('bbbbb4', 'NONE1', 15, 0.3, 152, 25000, 0)]), []);              // high over the line
    assert.deepStrictEqual(hexes([pt('bbbbb5', 'NONE1', 15, 0.3, 152, 2000, 1500)]), []);            // climbing
    assert.deepStrictEqual(hexes([pt('bbbbb6', 'NONE1', 15, 4, 330, 3000, -500)]), []);              // off the final, no route
    const f = T.nextRank(pt('bbbbb1', '', 15, 0.3, 152, 0), rws, null);
    const cap = f.km * Math.tan(T.NEXT_GP_DEG * Math.PI / 180) / 0.0003048 + T.NEXT_GP_MARGIN_FT;
    assert.strictEqual(T.onFinal(pt('bbbbb1', '', 15, 0.3, 152, cap - 10), f, ARP), true);
    assert.strictEqual(T.onFinal(pt('bbbbb1', '', 15, 0.3, 152, cap + 10), f, ARP), false);
    assert.strictEqual(T.onFinal(pt('bbbbb1', '', 15, 0.3, 152, 3000, T.NEXT_CLIMB_FPM), f, ARP), true);
    assert.strictEqual(T.onFinal(pt('bbbbb1', '', 15, 0.3, 152, 3000, T.NEXT_CLIMB_FPM + 1), f, ARP), false);
});
t('tourLabel: the airport views by name, with the code', () => {
    assert.strictEqual(T.tourLabel(1, 'RJFF'), 'AROUND RJFF');
    assert.strictEqual(T.tourLabel(2, 'FUK'), 'NEAR FUK');
    assert.strictEqual(T.tourLabel(3, ''), 'LANDING AIRPORT');
});
t('arrStaleS: TOUR 3 keeps an arrival unheard as long as nextList counts it; the others as before', () => {
    assert.strictEqual(T.arrStaleS(3), T.NEXT_STALE_S);
    assert.strictEqual(T.arrStaleS(2), T.AIRPORT_STALE_S);
    assert.strictEqual(T.arrStaleS(undefined), T.AIRPORT_STALE_S);
});
t('replayAim: a recorded sample: its track and flight path angle; level when slow', () => {
    const m = T.COCKPIT_MIN_GS_KT, x = T.COCKPIT_FPA_MAX;
    // -800 ft/min at 140 kt is about -3.2 deg (a final approach)
    let r = T.replayAim({ gs: 140, trk: 337, vs: -800 }, null);
    assert.strictEqual(r.trk, 337);
    assert.ok(Math.abs(r.fpa + 3.22) < 0.05, String(r.fpa));
    r = T.replayAim({ gs: 140, trk: 337, vs: null, vsEst: 1500 }, null);              // estimated rate
    assert.ok(r.fpa > 5);
    r = T.replayAim({ gs: 140, trk: -23, vs: null }, { trk: 10, fpa: 2 });             // no rate: kept
    assert.deepStrictEqual(r, { trk: 337, fpa: 2 });
    r = T.replayAim({ gs: m - 1, trk: 90, vs: 0 }, { trk: 160, fpa: 3 });              // slow: track kept, level
    assert.deepStrictEqual(r, { trk: 160, fpa: 0 });
    r = T.replayAim({ gs: 20, trk: 90, vs: 0 }, null);                                 // slow from the start: its track
    assert.deepStrictEqual(r, { trk: 90, fpa: 0 });
    r = T.replayAim({ gs: 60, trk: 10, vs: 9000 }, null);                              // steep: capped
    assert.strictEqual(r.fpa, x);
    assert.deepStrictEqual(T.replayAim(null, { trk: 5, fpa: 1 }), { trk: 5, fpa: 1 });
});

t('cockpitAim: reported track and flight path angle, kept when slow or missing', () => {
    const m = T.COCKPIT_MIN_GS_KT, x = T.COCKPIT_FPA_MAX;
    // 3000 ft/min at 300 kt is about 5.6 deg
    let r = T.cockpitAim({ gs: 300, track: 340, baro_rate: 3000 }, null);
    assert.strictEqual(r.trk, 340);
    assert.ok(Math.abs(r.fpa - 5.65) < 0.05, String(r.fpa));
    r = T.cockpitAim({ gs: 300, track: 340, geom_rate: -800, baro_rate: 3000 }, null);   // geometric first
    assert.ok(r.fpa < 0);
    r = T.cockpitAim({ gs: 300, track: -20 }, { trk: 10, fpa: 2 });                       // no rate: kept
    assert.deepStrictEqual(r, { trk: 340, fpa: 2 });
    r = T.cockpitAim({ gs: m - 1, track: 90, baro_rate: 0 }, { trk: 160, fpa: 3 });       // slow: both kept
    assert.deepStrictEqual(r, { trk: 160, fpa: 3 });
    r = T.cockpitAim({ gs: 20, track: 90, alt_baro: 'ground' }, { trk: 160, fpa: 3 });    // on the ground: level
    assert.deepStrictEqual(r, { trk: 160, fpa: 0 });
    r = T.cockpitAim({ gs: 60, track: 10, baro_rate: 9000 }, null);                       // steep: capped
    assert.strictEqual(r.fpa, x);
    assert.deepStrictEqual(T.cockpitAim(null, { trk: 5, fpa: 1 }), { trk: 5, fpa: 1 });
    assert.deepStrictEqual(T.cockpitAim({}, null), { trk: null, fpa: 0 });
});
t('turnTo: the shorter way round', () => {
    assert.strictEqual(T.turnTo(350, 10), 20);
    assert.strictEqual(T.turnTo(10, 350), -20);
    assert.strictEqual(T.turnTo(0, 180), -180);
    assert.strictEqual(T.turnTo(90, 90), 0);
    assert.strictEqual(T.turnTo(0, -30), -30);
});
t('fixedFov: wide near, narrow far, in between', () => {
    const [w, n] = T.AIRPORT_FOV, [k0, k1] = T.AIRPORT_FOV_KM;
    assert.strictEqual(T.fixedFov(0), w);
    assert.strictEqual(T.fixedFov(k0), w);
    assert.strictEqual(T.fixedFov(k1), n);
    assert.strictEqual(T.fixedFov(500), n);
    assert.strictEqual(T.fixedFov((k0 + k1) / 2), (w + n) / 2);
    assert.strictEqual(T.fixedFov(null), w);
});
t('sceneToGeo / geoToScene: there and back', () => {
    const frame = { center: [33.586069, 130.4492], true_track: 150.3 };
    for (const [lat, lon] of [[33.6, 130.3], [33.2, 131.0], [33.586069, 130.4492]]) {
        const [x, z] = T.geoToScene(lat, lon, frame);
        const [la, lo] = T.sceneToGeo(x, z, frame);
        assert.ok(Math.abs(la - lat) < 1e-9 && Math.abs(lo - lon) < 1e-9, `${lat},${lon} -> ${la},${lo}`);
    }
    // 10 km north of the centre is about 0.09 deg of latitude
    const [x, z] = T.geoToScene(33.586069 + 10 / 111.2, 130.4492, frame);
    assert.ok(Math.abs(Math.hypot(x, z) - 10) < 1e-6);
});
t('eyeAltOk: from the airport\'s elevation to EYE_MAX_M', () => {
    assert.strictEqual(T.eyeAltMin(0), 0);
    assert.strictEqual(T.eyeAltMin(32), 10);          // RJFF: 9.75 m, rounded up
    assert.strictEqual(T.eyeAltMin(328), 100);        // 99.97 m, rounded up
    assert.strictEqual(T.eyeAltMin(null), 0);
    assert.strictEqual(T.eyeAltMin(-50), 0);          // below the sea: still from 0
    assert.ok(T.eyeAltOk(0, 0) && T.eyeAltOk(T.EYE_MAX_M, 0));
    assert.ok(!T.eyeAltOk(-1, 0) && !T.eyeAltOk(T.EYE_MAX_M + 1, 0));
    assert.ok(!T.eyeAltOk(0, 328) && !T.eyeAltOk(99, 328));
    assert.ok(T.eyeAltOk(100, 328) && T.eyeAltOk(2000, 328));
    assert.ok(!T.eyeAltOk(NaN, 0) && !T.eyeAltOk(null, 0) && !T.eyeAltOk('100', 0));
});
t('mapAirports: the airports of a map, checked', () => {
    const doc = { airports: { source: 'OurAirports (public domain), data of 2026-11-24', home: 'RJFF', list: [
        { icao: 'RJFF', iata: 'FUK', pos: [33.585899, 130.451004], rwy: [['16L/34R', 33.596901, 130.442993, 33.575001, 130.457993],
            ['16R/34L', 33.59597, 130.441223, 33.576405, 130.45459], ['bad', 1, 2, 'x', 4]] },
        { icao: 'RJFZ', iata: null, pos: [33.685, 131.040], rwy: [] },
        { icao: 'RJ1', pos: [33, 130] }, { icao: 'RJFS', pos: [33, 'x'] }, null,
        { icao: 'RJFS', iata: 'hsg', pos: [33.149, 130.302] },
    ] } };
    const m = T.mapAirports(doc);
    assert.deepStrictEqual(m.list.map(e => e.icao), ['RJFF', 'RJFZ', 'RJFS']);
    assert.strictEqual(m.home, 'RJFF');
    assert.strictEqual(m.list[0].rwy.length, 2);                 // the bad one left out
    assert.strictEqual(m.list[2].iata, null);                    // not three capitals
    assert.deepStrictEqual(m.list[2].rwy, []);
    assert.strictEqual(T.mapAirports({}), null);
    assert.strictEqual(T.mapAirports({ airports: { list: [] } }), null);
    assert.strictEqual(T.mapAirports(null), null);
});
t('inGroup: a real runway in a judged group', () => {
    assert.ok(T.inGroup('16L/34R', ['16', '34']) && T.inGroup('16R/34L', ['16', '34']));
    assert.ok(T.inGroup('13R/31L', ['13R', '31L']) && !T.inGroup('13L/31R', ['13R', '31L']));
    assert.ok(!T.inGroup('04/22', ['16', '34']) && !T.inGroup('16L/34R', null));
});
t('runwaySeg: a runway in the frame', () => {
    const frame = { center: [33.586069, 130.4492], true_track: 150.3 };
    const [a1, c1, a2, c2] = T.runwaySeg(['16L/34R', 33.596901, 130.442993, 33.575001, 130.457993], frame);
    assert.ok(Math.abs(Math.hypot(a2 - a1, c2 - c1) - 2.8) < 0.05);     // 2,800 m
    assert.ok(a2 > a1 && Math.abs(c2 - c1) < 0.05);                     // along the frame's track
});
t('airportCandidates: ADS-B only, the nearest first', () => {
    const ctx = { arp: ARP, elev: 30, qnh: 1013.25 };
    const rws = [{ ends: ['16', '34'], true_track: 157 }];
    const ac = o => Object.assign({ lat: ARP[0] + 0.05, lon: ARP[1], alt_baro: 1500, track: 340, gs: 140, seen_pos: 0.5 }, o);
    const doc = { aircraft: [ac({ hex: 'aaa001', lat: ARP[0] + 0.08 }), ac({ hex: 'aaa002' }),
        ac({ hex: 'aaa003', lat: ARP[0] + 0.02, mlat: ['lat', 'lon'] }), ac({ hex: 'aaa004', alt_baro: 9000 }),
        ac({ hex: 'aaa005', seen_pos: 30 })] };
    assert.deepStrictEqual(T.airportCandidates(doc, ctx, rws).map(a => a.hex), ['aaa002', 'aaa001']);
    assert.deepStrictEqual(T.airportCandidates(null, ctx, rws), []);
});

t('rideMoving: heard, in the air, fast enough', () => {
    const m = T.RIDE_MIN_GS_KT;
    assert.strictEqual(T.rideMoving({ seen_pos: 1, alt_baro: 2000, gs: m }), true);
    assert.strictEqual(T.rideMoving({ seen_pos: 1, alt_baro: 2000, gs: m - 1 }), false);
    assert.strictEqual(T.rideMoving({ seen_pos: 1, alt_baro: 'ground', gs: 140 }), false);
    assert.strictEqual(T.rideMoving({ seen_pos: T.COCKPIT_STALE_S + 1, alt_baro: 2000, gs: 140 }), false);
    assert.strictEqual(T.rideMoving({ alt_baro: 2000, gs: 140 }), false);
    assert.strictEqual(T.rideMoving(null), false);
});
t('rideKeep: lost, slow, a departure gone; an arrival kept while heard', () => {
    const L = T.COCKPIT_LOST_S, W = T.RIDE_SLOW_S, m = T.RIDE_MIN_GS_KT;
    const fast = { seen_pos: 1, alt_baro: 1500, gs: 140 }, slow = { seen_pos: 1, alt_baro: 'ground', gs: m - 10 };
    const arr = { kind: 'arr', lost: null, slow: null }, dep = { kind: 'dep', lost: null, slow: null };
    // an arrival out of the distance, still heard: kept
    assert.deepStrictEqual(T.rideKeep(arr, fast, null, 100), { keep: true, lost: null, slow: null });
    // not heard: kept up to COCKPIT_LOST_S, then over
    let r = T.rideKeep(arr, null, null, 100);
    assert.deepStrictEqual(r, { keep: true, lost: 100, slow: null });
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), null, null, 100 + L).keep, true);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), null, null, 100 + L + 1).keep, false);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), { seen_pos: L + 5 }, null, 100 + L + 1).keep, false);
    // heard again: the count starts anew
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), fast, null, 100 + L).lost, null);
    // slow (landed): kept for RIDE_SLOW_S, then over; fast again resets it
    r = T.rideKeep(arr, slow, null, 200);
    assert.deepStrictEqual(r, { keep: true, lost: null, slow: 200 });
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), slow, null, 200 + W - 1).keep, true);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), slow, null, 200 + W).keep, false);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), fast, null, 200 + W).slow, null);
    // no ground speed is not slow: the count neither starts nor stops
    const noGs = { seen_pos: 1, alt_baro: 1500 };
    assert.deepStrictEqual(T.rideKeep(arr, noGs, null, 300), { keep: true, lost: null, slow: null });
    assert.strictEqual(T.rideKeep(arr, noGs, null, 300 + W + 5).keep, true);
    r = T.rideKeep(arr, slow, null, 400);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), noGs, null, 400 + W - 1).slow, 400);
    assert.strictEqual(T.rideKeep(Object.assign({}, arr, r), noGs, null, 400 + W).keep, false);
    // a departure: kept while still one, over when heard but no longer one
    assert.strictEqual(T.rideKeep(dep, fast, 'dep', 400).keep, true);
    assert.strictEqual(T.rideKeep(dep, fast, null, 400).keep, false);
    assert.strictEqual(T.rideKeep(dep, null, null, 400).keep, true);        // not heard: the lost rule
});
t('rideKeep: one picked as SKY picks, for TOUR_S or until there is another to ride', () => {
    const S = T.TOUR_S, fast = { seen_pos: 1, alt_baro: 30000, gs: 450 };
    const sky = { kind: 'sky', since: 1000, lost: null, slow: null };
    assert.strictEqual(T.rideKeep(sky, fast, null, 1000 + S - 1, false).keep, true);
    assert.strictEqual(T.rideKeep(sky, fast, null, 1000 + S, false).keep, false);
    assert.strictEqual(T.rideKeep(sky, fast, null, 1001, true).keep, false);
    // the other rules hold too
    const r = T.rideKeep(sky, null, null, 1001, false);
    assert.strictEqual(T.rideKeep(Object.assign({}, sky, r), null, null, 1002 + T.COCKPIT_LOST_S, false).keep, false);
    // an arrival is not left for another
    assert.strictEqual(T.rideKeep({ kind: 'arr', since: 0, lost: null, slow: null }, fast, null, 5000, true).keep, true);
});

if (failed) {
    console.log(`${failed} failed`);
    process.exit(1);
}
console.log('all passed');
