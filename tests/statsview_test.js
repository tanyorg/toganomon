#!/usr/bin/env node
// Tests for the DOM-free parts of console/statsview.js. Run: node tests/statsview_test.js
// TZ is irrelevant: every zone is given.
'use strict';
const assert = require('assert');
const path = require('path');
const S = require(path.join(__dirname, '..', 'console', 'statsview.js'));

let failed = 0;
function t(label, fn) {
    try {
        fn();
        console.log(`ok   ${label}`);
    } catch (e) {
        failed++;
        console.log(`FAIL ${label}: ${e.message}`);
    }
}

const JST = 'Asia/Tokyo';
const D1 = Date.UTC(2026, 11, 1) / 1000;      // 2026-12-01 00:00Z
const D2 = D1 + 86400;

// a day file with the bins given as {src: {kind: {rwy: {bin: count}}}}
function doc(day, t0, counts, airlines, gas, lastRun) {
    const c = {};
    for (const src of Object.keys(counts)) {
        c[src] = {};
        for (const kind of Object.keys(counts[src])) {
            c[src][kind] = {};
            for (const rwy of Object.keys(counts[src][kind])) {
                const bins = new Array(288).fill(0);
                for (const [i, n] of Object.entries(counts[src][kind][rwy])) bins[i] = n;
                c[src][kind][rwy] = bins;
            }
        }
    }
    return { v: 1, icao: 'ZZZZ', day, t0, bin_s: 300, last_run: lastRun || null, counts: c,
        airlines: airlines || {}, go_arounds: gas || [] };
}

t('zone offsets and local dates', () => {
    assert.strictEqual(S.zoneOffset(D1, JST), 9 * 3600);
    assert.strictEqual(S.zoneOffset(D1, 'UTC'), 0);
    assert.strictEqual(S.localDate(D1 + 15 * 3600 - 1, JST), '2026-12-01');
    assert.strictEqual(S.localDate(D1 + 15 * 3600, JST), '2026-12-02');
    assert.strictEqual(S.addDays('2026-12-31', 1), '2027-01-01');
});

t('a JST day spans two UTC day files', () => {
    const r = S.dayRange('2026-12-02', JST);
    assert.deepStrictEqual(r, { start: D1 + 15 * 3600, end: D2 + 15 * 3600 });
    assert.deepStrictEqual(S.utcDays(r.start, r.end), ['2026-12-01', '2026-12-02']);
    assert.deepStrictEqual(S.utcDays(D1, D2), ['2026-12-01']);
});

t('a day with a DST change is 23 hours long', () => {
    const r = S.dayRange('2026-03-08', 'America/New_York');
    assert.strictEqual(r.end - r.start, 23 * 3600);
});

t('local dates of the day files', () => {
    assert.deepStrictEqual(S.localDates(['2026-12-01', '2026-12-02'], JST), ['2026-12-01', '2026-12-02', '2026-12-03']);
    assert.deepStrictEqual(S.localDates(['2026-12-01'], 'UTC'), ['2026-12-01']);
});

t('aggregate: the bins of a local day from two files, MLAT apart', () => {
    // 2026-12-01 bin 180 = 15:00Z = 00:00 JST 12-02; bin 179 is the day before in JST
    const a = doc('2026-12-01', D1, { adsb: { arr: { 16: { 179: 5, 180: 2 } }, dep: { 34: { 200: 1 } } },
        mlat: { arr: { 16: { 181: 1 } } } },
    { ANA: [[179, 5, 0, 0, 0], [180, 2, 0, 0, 0]], '?': [[181, 0, 0, 1, 0]] },
    [{ t: D1 + 179 * 300, hex: 'a', flight: 'OLD1', rwy: '16' }, { t: D1 + 190 * 300, hex: 'b', flight: 'ANA2', rwy: '16' }],
    D1 + 1000);
    const b = doc('2026-12-02', D2, { adsb: { arr: { 16: { 0: 1, 179: 1, 180: 9 } } } },
        { JAL: [[0, 1, 0, 0, 0], [179, 1, 0, 0, 0]] }, [], D2 + 2000);
    const r = S.dayRange('2026-12-02', JST);
    const g = S.aggregate([b, a], r.start, r.end);
    assert.strictEqual(g.times.length, 288);
    assert.strictEqual(g.times[0], r.start);
    assert.strictEqual(g.arr[0], 2);                // 12-01 bin 180
    assert.strictEqual(g.arr[287], 1);              // 12-02 bin 179
    assert.strictEqual(g.arrTotal, 2 + 1 + 1);      // 12-02 bin 180 is the next JST day
    assert.strictEqual(g.depTotal, 1);
    assert.strictEqual(g.mlatArr, 1);
    assert.deepStrictEqual(g.runways.map(x => [x.rwy, x.arr, x.dep]), [['16', 4, 0], ['34', 0, 1]]);
    assert.deepStrictEqual(g.airlines.map(x => [x.code, x.arr, x.arrMlat, x.total]),
        [['ANA', 2, 0, 2], ['JAL', 2, 0, 2], ['?', 0, 1, 1]]);
    assert.deepStrictEqual(g.goArounds.map(x => x.flight), ['ANA2']);
    assert.strictEqual(g.last, D2 + 2000);
});

t('aggregate: types like airlines; typesFrom tells how many files count them', () => {
    const a = doc('2026-12-01', D1, {}, {}, [], D1 + 1000);
    a.types = { B738: [[179, 5, 0, 0, 0], [180, 2, 0, 0, 0]], '?': [[181, 0, 0, 1, 0]] };
    const b = doc('2026-12-02', D2, {}, {}, [], D2 + 2000);
    b.types = { A21N: [[0, 1, 2, 0, 0]], B738: [[10, 0, 3, 0, 0]] };
    const r = S.dayRange('2026-12-02', JST);
    let g = S.aggregate([a, b], r.start, r.end);
    assert.deepStrictEqual(g.types.map(x => [x.code, x.arr, x.dep, x.arrMlat, x.total]),
        [['B738', 2, 3, 0, 5], ['A21N', 1, 2, 0, 3], ['?', 0, 0, 1, 1]]);
    assert.strictEqual(g.typesFrom, 'all');
    delete b.types;
    g = S.aggregate([a, b], r.start, r.end);
    assert.strictEqual(g.typesFrom, 'some');
    delete a.types;
    g = S.aggregate([a, b], r.start, r.end);
    assert.deepStrictEqual([g.typesFrom, g.types], ['none', []]);
    // a file outside the range does not count
    const c = doc('2026-11-29', D1 - 2 * 86400, {}, {}, [], D1);
    c.types = {};
    assert.strictEqual(S.aggregate([a, b, c], r.start, r.end).typesFrom, 'none');
    assert.deepStrictEqual([S.typeLabel('?'), S.typeLabel('B78X')], ['UNKNOWN TYPE', 'B78X']);
});

t('consoleLink: the opener console\'s own URL with #ga=, its tab as the target', () => {
    const opener = { closed: false, name: 'soranomon-console', toganomonShowGa() {},
        location: { href: 'http://example.net/rjff-console.html?x=1#old' } };
    assert.deepStrictEqual(S.consoleLink({ opener }, '~0a0b0c-5'),
        { href: 'http://example.net/rjff-console.html?x=1#ga=~0a0b0c-5', target: 'soranomon-console' });
    assert.strictEqual(S.consoleLink({ opener: null }, 'x'), null);
    assert.strictEqual(S.consoleLink({ opener: Object.assign({}, opener, { closed: true }) }, 'x'), null);
    assert.strictEqual(S.consoleLink({ opener: Object.assign({}, opener, { name: '' }) }, 'x'), null);
    assert.strictEqual(S.consoleLink({ opener: { closed: false, name: 'n', location: opener.location } }, 'x'), null);
    assert.strictEqual(S.consoleLink(null, 'x'), null);
    // another origin: reading the opener throws
    assert.strictEqual(S.consoleLink({ get opener() { return { get closed() { throw new Error('origin'); } }; } }, 'x'), null);
});

t('gaId: hex-seconds from a day file\'s go-around', () => {
    assert.strictEqual(S.gaId({ t: 1766123456.9, hex: 'ABC123', flight: 'ANA1' }), 'abc123-1766123456');
    assert.strictEqual(S.gaId({ t: 5, hex: '~0a0b0c' }), '~0a0b0c-5');
    assert.strictEqual(S.gaId({ t: 5 }), null);
    assert.strictEqual(S.gaId({ hex: 'abc123' }), null);
    assert.strictEqual(S.gaId(null), null);
});

t('aggregate: bad files are left out, nothing is an empty day', () => {
    const r = S.dayRange('2026-12-01', 'UTC');
    const g = S.aggregate([null, { v: 9 }, { v: 1, t0: D1 }], r.start, r.end);
    assert.strictEqual(g.times.length, 288);
    assert.strictEqual(g.arrTotal + g.depTotal, 0);
    assert.deepStrictEqual(g.airlines, []);
    assert.deepStrictEqual(g.changes, []);
});

t('runway changes: the runway with the most in a bin, ties kept', () => {
    const times = [0, 300, 600, 900, 1200, 1500];
    const ch = S.runwayChanges({ 16: [2, 0, 1, 0, 1, 0], 34: [0, 0, 1, 3, 0, 2] }, times);
    assert.deepStrictEqual(ch, [{ t: 900, from: '16', to: '34' }, { t: 1200, from: '34', to: '16' },
        { t: 1500, from: '16', to: '34' }]);
    assert.deepStrictEqual(S.runwayChanges({ 16: [1, 1] }, [0, 300]), []);
});

t('written: the latest hour of the local day, CREATED once the day is over', () => {
    const w1 = new Array(24).fill(null), w2 = new Array(24).fill(null);
    w1[14] = D1 + 50000;          // 14Z of 12-01: 23 JST of 12-01, not 12-02
    w1[15] = D1 + 60000;          // 15Z: 00 JST of 12-02
    w2[14] = D2 + 51000;          // 14Z of 12-02: 23 JST of 12-02
    w2[15] = D2 + 99999;          // 15Z of 12-02: the next JST day
    const a = Object.assign(doc('2026-12-01', D1, {}, {}, [], D1 + 1), { written: w1 });
    const b = Object.assign(doc('2026-12-02', D2, {}, {}, [], D2 + 99999), { written: w2 });
    const r = S.dayRange('2026-12-02', JST);
    const g = S.aggregate([a, b], r.start, r.end);
    assert.strictEqual(g.written, D2 + 51000);
    assert.deepStrictEqual(S.stampOf(g, r, r.end, undefined), { label: 'CREATED', t: D2 + 51000 });
    assert.deepStrictEqual(S.stampOf(g, r, r.end - 1, undefined), { label: 'UPDATED', t: D2 + 51000 });
    assert.strictEqual(S.stampOf(g, r, r.end, false).label, 'UPDATED');        // as saved
    // files from before "written": their last run
    const old = S.aggregate([doc('2026-12-02', D2, {}, {}, [], D2 + 7)], r.start, r.end);
    assert.deepStrictEqual(S.stampOf(old, r, r.end, undefined), { label: 'CREATED', t: D2 + 7 });
    assert.strictEqual(S.stampOf(S.aggregate([], r.start, r.end), r, r.end), null);
    assert.strictEqual(S.fullTime(D2 + 51000, JST), '2026-12-02 23:10:00');
});

t('labels and the go-around rate', () => {
    assert.strictEqual(S.dayLabel('2026-12-04'), '2026-12-04 Fri');
    assert.strictEqual(S.dayLabel('2027-01-03'), '2027-01-03 Sun');
    assert.strictEqual(S.airlineLabel('ANA'), 'ANA');
    assert.strictEqual(S.airlineLabel('?'), 'NO CALLSIGN');
    assert.strictEqual(S.airlineLabel('*'), 'OTHER CALLSIGN');
    assert.strictEqual(S.gaRate(1, 208), 0.5);
    assert.strictEqual(S.gaRate(0, 0), null);
});

t('SAVE: the data, the name and the page', () => {
    const d = S.saveData({ date: '2026-12-02', timeZone: JST, icao: 'RJFF', docs: [doc('2026-12-01', D1, {}), null] });
    assert.strictEqual(d.docs.length, 1);
    assert.strictEqual(d.final, false);
    assert.ok(S.validSaved(d));
    assert.strictEqual(S.validSaved({ format: 'x' }), null);
    assert.strictEqual(S.saveName('RJFF', '2026-12-02'), 'stats-RJFF-2026-12-02.html');
    assert.strictEqual(S.saveName(null, '2026-12-02'), 'stats-airport-2026-12-02.html');
    d.docs[0].go_arounds = [{ t: D1, hex: 'a', flight: '</script><b>', rwy: '16' }];
    const html = S.offlineHtml({ title: 'RJFF · STATS', css: '.a{}</style>', script: 'var s = "</script>";', data: d });
    assert.strictEqual((html.match(/<\/script>/gi) || []).length, 3);   // the three script elements only
    assert.strictEqual((html.match(/<\/style>/gi) || []).length, 1);
    assert.ok(html.includes('StatsView.mount('));
    const json = html.match(/<script type="application\/json" id="sv-data">([\s\S]*?)<\/script>/)[1];
    assert.strictEqual(JSON.parse(json).docs[0].go_arounds[0].flight, '</script><b>');
});

if (failed) {
    console.log(`${failed} failed`);
    process.exit(1);
}
console.log('all passed');
