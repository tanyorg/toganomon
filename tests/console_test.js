#!/usr/bin/env node
// Tests for the DOM-free parts of console/wind.js, console/stats.js,
// console/clock.js, console/float.js, console/movements.js, console/wx.js, console/routes.js, console/tracked.js, console/console.js, console/pocket.js and console/catch.js. Run: node tests/console_test.js
'use strict';
const assert = require('assert');
const path = require('path');
const W = require(path.join(__dirname, '..', 'console', 'wind.js'));
const F = require(path.join(__dirname, '..', 'console', 'float.js'));
const C = require(path.join(__dirname, '..', 'console', 'console.js'));
const S = require(path.join(__dirname, '..', 'console', 'stats.js'));
const K = require(path.join(__dirname, '..', 'console', 'clock.js'));
const M = require(path.join(__dirname, '..', 'console', 'movements.js'));
const X = require(path.join(__dirname, '..', 'console', 'wx.js'));
const H = require(path.join(__dirname, '..', 'console', 'header.js'));
const VERSION = require(path.join(__dirname, '..', 'console', 'version.js'));
const R = require(path.join(__dirname, '..', 'console', 'routes.js'));
const TK = require(path.join(__dirname, '..', 'console', 'tracked.js'));
const N = require(path.join(__dirname, '..', 'console', 'catch.js'));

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

const AP = { icao: 'ZZZZ', arp: [10.5, 20.25],
    runways: [{ ends: ['16', '34'], true_track: 150.3 }, { ends: ['09', '27'], true_track: 90 }] };

t('parseWind: direction, speed, gust, unit, variable sector', () => {
    assert.deepStrictEqual(W.parseWind('ZZZZ 212230Z 29008KT 260V330 9999 FEW030 Q1029 NOSIG'),
        { dir: 290, spd: 8, gust: null, unit: 'kt', vrb: false, calm: false, varFrom: 260, varTo: 330 });
    assert.deepStrictEqual(W.parseWind('ZZZZ 200524Z 29015G25KT 9999'),
        { dir: 290, spd: 15, gust: 25, unit: 'kt', vrb: false, calm: false, varFrom: null, varTo: null });
    const mps = W.parseWind('ZZZZ 200524Z 05010MPS 9999');
    assert.strictEqual(mps.unit, 'm/s');
    assert.strictEqual(W.parseWind('ZZZZ 200524Z 00000KT CAVOK').calm, true);
    assert.strictEqual(W.parseWind('ZZZZ 200524Z VRB03KT 9999').dir, null);
});

t('parseWindToken: one wind group, as reported', () => {
    assert.deepStrictEqual(W.parseWindToken('36011KT'),
        { dir: 360, spd: 11, gust: null, unit: 'kt', vrb: false, calm: false, varFrom: null, varTo: null });
    assert.deepStrictEqual(W.parseWindToken('270105G130KT'),
        { dir: 270, spd: 105, gust: 130, unit: 'kt', vrb: false, calm: false, varFrom: null, varTo: null });
    assert.strictEqual(W.parseWindToken('21005MPS').unit, 'm/s');
    assert.strictEqual(W.parseWindToken('VRB00KT').calm, true);
    assert.strictEqual(W.dirText(W.parseWindToken('36011KT')), '360°');
    for (const junk of ['260V330', 'RJFF', '9999', '2901KT', '', null]) assert.strictEqual(W.parseWindToken(junk), null);
});

t('parseWind: nothing after RMK or a trend, nothing from junk', () => {
    assert.strictEqual(W.parseWind('ZZZZ 200524Z 9999 RMK 09012KT'), null);
    assert.strictEqual(W.parseWind('ZZZZ 200524Z 9999 BECMG 27006KT'), null);
    assert.strictEqual(W.parseWind(''), null);
    assert.strictEqual(W.parseWind(null), null);
});

t('runwayEnds: both ends of every runway', () => {
    assert.deepStrictEqual(W.runwayEnds(AP).map(e => [e.name, Math.round(e.track * 10) / 10]),
        [['16', 150.3], ['34', 330.3], ['09', 90], ['27', 270]]);
    assert.deepStrictEqual(W.runwayEnds(null), []);
});

t('components: as toganomon.py wind_components (ESR647, ANA267 cases)', () => {
    // 2026-11-21 RJFF: 220/6 on 16 -> HW 2 XW 6R; 290/10 on 34 -> HW 8 XW 6L
    assert.deepStrictEqual(W.components(W.parseWind('ZZZZ 1Z 22006KT'), 150.3), { head: 2, cross: 6, from: 'R' });
    assert.deepStrictEqual(W.components(W.parseWind('ZZZZ 1Z 29010KT'), 330.3), { head: 8, cross: 6, from: 'L' });
    assert.deepStrictEqual(W.components(W.parseWind('ZZZZ 1Z 33010KT'), 330), { head: 10, cross: 0, from: null });
    assert.strictEqual(W.components(W.parseWind('ZZZZ 1Z VRB03KT'), 150), null);
    assert.strictEqual(W.components(W.parseWind('ZZZZ 1Z 00000KT'), 150), null);
});

t('windLines: the runway in use, else the ends with a headwind', () => {
    const w = W.parseWind('ZZZZ 1Z 22006KT');
    assert.deepStrictEqual(W.windLines(w, AP, '34'), ['RWY34 TW 2 · XW 6L']);
    assert.deepStrictEqual(W.windLines(w, AP, null), ['RWY16 HW 2 · XW 6R', 'RWY27 HW 4 · XW 5L']);
    assert.deepStrictEqual(W.windLines(null, AP, '34'), []);
    // several in use (Stats' onRunway), in their order; unknown ones skipped
    assert.deepStrictEqual(W.windLines(w, AP, ['27', '16', '22']), ['RWY27 HW 4 · XW 5L', 'RWY16 HW 2 · XW 6R']);
    assert.deepStrictEqual(W.windLines(w, AP, []), W.windLines(w, AP, null));
});

t('inUse / useOf: { arr, dep } from Stats, or a designator or a list', () => {
    const use = { arr: ['22', '23'], dep: ['16R', '23'] };
    assert.deepStrictEqual(W.inUse(use), ['22', '23', '16R']);
    assert.deepStrictEqual([W.useOf(use, '22'), W.useOf(use, '16R'), W.useOf(use, '23'), W.useOf(use, '34')],
        ['arr', 'dep', 'both', null]);
    assert.deepStrictEqual([W.useOf('34', '34'), W.useOf(['16'], '16'), W.useOf(null, '16')], ['both', 'both', null]);
    const w = W.parseWind('ZZZZ 1Z 22006KT');
    assert.deepStrictEqual(W.windLines(w, AP, { arr: ['27'], dep: ['16'] }), ['RWY27 HW 4 · XW 5L', 'RWY16 HW 2 · XW 6R']);
});

t('layout: RJTT runways where they are, names apart and inside the square', () => {
    const fs = require('fs');
    const rjtt = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'airports.json'), 'utf8')).airports.RJTT;
    const lay = W.layout(rjtt, 60);
    const e = lay.ends;
    // 16L (C runway) east of 16R (A runway); one runway's two ends meet
    assert.ok(e['16L'].thr[0] > e['16R'].thr[0]);
    assert.deepStrictEqual(e['16L'].thr, e['34R'].far);
    assert.deepStrictEqual([e['16L'].track, e['34R'].track], [150, 330]);
    // 05/23 south-east of the rest
    assert.ok(e['23'].thr[1] > e['16L'].far[1] - 5 && e['05'].thr[0] > 0);
    const labels = Object.values(e).map(x => x.label);
    for (let i = 0; i < labels.length; i++) {
        assert.ok(Math.max(Math.abs(labels[i][0]), Math.abs(labels[i][1])) < 56, 'inside the square');
        for (let j = i + 1; j < labels.length; j++) {
            assert.ok(Math.hypot(labels[i][0] - labels[j][0], labels[i][1] - labels[j][1]) > 12.9, 'apart');
        }
    }
    // the runways fit within r - 15 of the middle
    for (const r of lay.runways) for (const p of [r.a, r.b]) assert.ok(Math.hypot(...p) <= 45.01);
});

t('layout: without a centre, through the middle at the true track', () => {
    const lay = W.layout({ runways: [{ ends: ['16', '34'], true_track: 150 }] }, 60);
    assert.deepStrictEqual(lay.runways[0].b.map(v => Math.round(v)), [19, 33]);
    assert.deepStrictEqual(lay.runways[0].a.map(v => Math.round(v)), [-19, -33]);
    assert.deepStrictEqual(W.layout(null, 60), { runways: [], ends: {} });
});

t('flowSeconds: faster in a stronger wind', () => {
    assert.strictEqual(W.flowSeconds({ spd: 14, unit: 'kt' }).toFixed(2), '2.22');
    assert.strictEqual(W.flowSeconds({ spd: 0, unit: 'kt' }), 10);
    assert.ok(Math.abs(W.flowSeconds({ spd: 7, unit: 'm/s' }) - W.flowSeconds({ spd: 13.6, unit: 'kt' })) < 0.01);
});

t('dirText / speedText / gustText / varText', () => {
    assert.strictEqual(W.dirText(W.parseWind('Z 1Z 05010KT')), '050°');
    assert.strictEqual(W.dirText(W.parseWind('Z 1Z VRB03KT')), 'VRB');
    assert.strictEqual(W.dirText(W.parseWind('Z 1Z 00000KT')), 'CALM');
    assert.strictEqual(W.dirText(null), '---°');
    assert.strictEqual(W.speedText(W.parseWind('Z 1Z 29015G25KT')), '15 kt');
    assert.strictEqual(W.gustText(W.parseWind('Z 1Z 29015G25KT')), 'GUST 25kt');
    assert.strictEqual(W.gustText(W.parseWind('Z 1Z 29015KT')), null);
    assert.strictEqual(W.varText(W.parseWind('Z 1Z 29008KT 260V330')), '260V330');
    assert.strictEqual(W.varText(W.parseWind('Z 1Z 29008KT')), null);
    assert.strictEqual(W.speedText(null), '-- kt');
});

t('clampPos: inside the view and below the header', () => {
    assert.deepStrictEqual(F.clampPos({ left: 2000, top: -5 }, 400, 600, 1400, 900, 50), { left: 1000, top: 50 });
    assert.deepStrictEqual(F.clampPos({ left: 10, top: 100 }, 400, 600, 1400, 900, 50), { left: 10, top: 100 });
});

t('nextZ: above the highest so far and the window\'s own z-index', () => {
    assert.strictEqual(F.nextZ(0, 1000), 1001);
    assert.strictEqual(F.nextZ(1001, 1000), 1002);
    assert.strictEqual(F.nextZ(1005, 2000), 2001);
    assert.strictEqual(F.nextZ(0, 0), 1);
});

t('mapUrl: tar1090 centred on the ARP, the ARP its site (H button, distances)', () => {
    assert.strictEqual(C.mapUrl(AP), '/tar1090/?zoom=10&lat=10.5000&lon=20.2500&SiteLat=10.5000&SiteLon=20.2500');
    assert.strictEqual(C.mapUrl(null, 9), '/tar1090/?zoom=9');
});

// 2026-11-13 07:42:00Z = 16:42 JST
const NOW = Date.UTC(2026, 10, 13, 7, 42, 0) / 1000;
const SUM = { now: NOW, window_s: 86400, total: 187, with_pos: 162, started: NOW - 2 * 86400,
    arrivals: 212, departures: 193, runway: '16', runway_t: NOW - 120, go_arounds: 3 };

t('Stats.view: MLAT-only movements neither in ARR / DEP nor as a row (they are on STATS)', () => {
    const v = S.view({ ...SUM, arrivals_mlat: 3, departures_mlat: 0 }, NOW + 30, 'UTC');
    assert.strictEqual(v.arrivals, '212');
    assert.deepStrictEqual(v.rows, []);
});

t('Stats.view: tiles and label/value rows, times in the given zone', () => {
    const v = S.view(SUM, NOW + 30, 'Asia/Tokyo');
    assert.deepStrictEqual([v.arrivals, v.departures, v.runway, v.goArounds, v.count, v.hot, v.gaLast],
        ['212', '193', '16', '3', 3, true, null]);
    // nothing under the tiles while the data is fresh; the aircraft seen for TRACKED's title
    assert.deepStrictEqual(v.rows, []);
    assert.deepStrictEqual([v.seen, v.time], ['187', '16:42']);
    assert.strictEqual(S.view(SUM, NOW, 'UTC').time, '07:42');
    assert.strictEqual(S.view({ ...SUM, total: undefined }, NOW, 'UTC').seen, null);
});

t('Stats.view: stale after 3 minutes', () => {
    assert.strictEqual(S.view(SUM, NOW + 180, 'UTC').stale, false);
    assert.strictEqual(S.view(SUM, NOW + 181, 'UTC').stale, true);
    assert.ok(!S.view(SUM, NOW + 180, 'UTC').rows.some(r => r.key === 'updated'));
    assert.deepStrictEqual(S.view(SUM, NOW + 181, 'UTC').rows,
        [{ group: 'status', key: 'updated', label: 'UPDATED', value: '07:42', level: 'alert' }]);
});

t('Stats.view: no runway in use after an hour without movements', () => {
    assert.strictEqual(S.view({ ...SUM, runway_t: NOW - 3600 }, NOW, 'UTC').runway, '16');
    assert.strictEqual(S.view({ ...SUM, runway_t: NOW - 3601 }, NOW, 'UTC').runway, null);
    assert.strictEqual(S.view({ ...SUM, runway: null, runway_t: null }, NOW, 'UTC').runway, null);
});

t('Stats.view: runways in use from "runways", arrivals and departures apart', () => {
    // RJTT: lands on 22/23, takes off from 16R/16L
    const v = S.view({ ...SUM, runway: '16R', runways: { arr: ['22', '23'], dep: ['16R', '16L'] } }, NOW, 'UTC');
    assert.strictEqual(v.runway, 'ARR 22/23 · DEP 16R/16L');
    assert.deepStrictEqual(v.runways.lines, [{ kind: 'ARR', ends: '22/23' }, { kind: 'DEP', ends: '16R/16L' }]);
    assert.deepStrictEqual(v.runways.ends, ['22', '23', '16R', '16L']);
    // the same runways both ways, or one kind only: one line
    const same = S.view({ ...SUM, runways: { arr: ['34L', '34R'], dep: ['34R', '34L'] } }, NOW, 'UTC');
    assert.deepStrictEqual([same.runway, same.runways.ends], ['34L/34R', ['34L', '34R']]);
    assert.strictEqual(S.view({ ...SUM, runways: { arr: [], dep: ['34'] } }, NOW, 'UTC').runway, '34');
    // none in the last half hour: the last movement's runway for an hour, as before
    const quiet = { ...SUM, runways: { arr: [], dep: [] } };
    assert.deepStrictEqual(S.view(quiet, NOW, 'UTC').runways.ends, ['16']);
    // the kind is not known then: both (amber on the WIND dial)
    assert.deepStrictEqual([S.view(quiet, NOW, 'UTC').runways.arr, S.view(quiet, NOW, 'UTC').runways.dep], [['16'], ['16']]);
    assert.strictEqual(S.view({ ...quiet, runway_t: NOW - 3601 }, NOW, 'UTC').runways, null);
    // junk in "runways" is ignored
    assert.strictEqual(S.view({ ...SUM, runways: { arr: [3, null, ''], dep: 'x' } }, NOW, 'UTC').runway, '16');
});

t('Stats.view: last go-around date only when 24 h has none', () => {
    const hist = [{ t: NOW - 3 * 86400, flight: 'ANA267' }, { t: NOW - 5 * 86400, flight: 'JAL329' }];   // 11/10 16:42 JST
    const v = S.view({ ...SUM, go_arounds: 0 }, NOW, 'Asia/Tokyo', hist);
    assert.deepStrictEqual([v.goArounds, v.hot, v.gaLast], ['0', false, 'LAST 11/10']);
    assert.deepStrictEqual(v.rows[0], { group: 'airport', key: 'lastGa', label: 'LAST G/A', value: '11/10 16:42 ANA267', level: null });
    assert.strictEqual(S.view({ ...SUM, go_arounds: 0 }, NOW, 'UTC', [{ t: NOW - 600, flight: null }]).rows[0].value, '11/13 07:32');
    assert.strictEqual(S.view({ ...SUM, go_arounds: 0 }, NOW, 'Asia/Tokyo', [...hist].reverse()).gaLast, 'LAST 11/10');
    assert.strictEqual(S.view({ ...SUM, go_arounds: 0 }, NOW, 'Asia/Tokyo', []).gaLast, null);
    assert.strictEqual(S.view(SUM, NOW, 'Asia/Tokyo', hist).gaLast, null);
    assert.deepStrictEqual(S.view(SUM, NOW, 'Asia/Tokyo', hist).rows, []);
});

t('Stats.view: since when, during the first window', () => {
    const v = S.view({ ...SUM, started: NOW - 3600 }, NOW, 'Asia/Tokyo');
    assert.strictEqual(v.since, '11/13 15:42');
    assert.deepStrictEqual(v.rows.map(r => [r.group, r.label, r.level]), [['status', 'SINCE', 'warn']]);
});

t('Stats.view: older or partial summaries', () => {
    const v = S.view({ now: NOW, total: 5 }, NOW, 'UTC');
    assert.deepStrictEqual([v.arrivals, v.runway, v.goArounds, v.count], ['--', null, '--', null]);
    assert.strictEqual(v.seen, '5');
    assert.strictEqual(S.view(null, NOW, 'UTC'), null);
    assert.strictEqual(S.view({ total: 1 }, NOW, 'UTC'), null);
});

t('Stats.increased: only a rise after the first poll', () => {
    assert.strictEqual(S.increased(null, 3), false);
    assert.strictEqual(S.increased(2, 3), true);
    assert.strictEqual(S.increased(3, 3), false);
    assert.strictEqual(S.increased(3, 2), false);     // one left the 24 h window
    assert.strictEqual(S.increased(2, undefined), false);
});

t('Clock.format: the given zone, whatever the machine zone', () => {
    // 2026-10-31 15:30:05Z: 00:30:05 JST on 11-01
    const d = new Date('2026-10-31T15:30:05Z');
    assert.strictEqual(K.format(d, 'Asia/Tokyo', true), '00:30:05');
    assert.strictEqual(K.format(d, 'Asia/Tokyo', false), '00:30');
    assert.strictEqual(K.format(d, 'UTC', true), '15:30:05');
    assert.strictEqual(K.format(new Date('2026-11-01T00:00:00Z'), 'UTC', false), '00:00');   // h23, not 24:00
    assert.strictEqual(K.format(new Date('2026-10-28T14:59:59Z'), 'Asia/Tokyo', true), '23:59:59');
});

t('Clock.formatDate: YYYY-MM-DD in the given zone, across midnight', () => {
    assert.strictEqual(K.formatDate(new Date('2026-12-17T23:59:59Z'), 'UTC'), '2026-12-17');
    assert.strictEqual(K.formatDate(new Date('2026-12-17T23:59:59Z'), 'Asia/Tokyo'), '2026-12-18');
    assert.strictEqual(K.formatDate(new Date('2026-12-17T14:59:59Z'), 'Asia/Tokyo'), '2026-12-17');   // 23:59:59 JST
    assert.strictEqual(K.formatDate(new Date('2026-12-17T15:00:00Z'), 'Asia/Tokyo'), '2026-12-18');   // 00:00 JST
    assert.strictEqual(K.formatDate(new Date('2026-12-31T15:00:00Z'), 'Asia/Tokyo'), '2027-01-01');
    assert.strictEqual(K.formatDate(new Date('2026-01-05T00:00:00Z'), 'UTC'), '2026-01-05');          // zero-padded
});

t('Clock.zoneLabel: abbreviation where one exists, else an offset', () => {
    assert.strictEqual(K.zoneLabel('Asia/Tokyo'), 'JST');
    assert.strictEqual(K.zoneLabel('UTC'), 'UTC');
    assert.match(K.zoneLabel('Asia/Seoul'), /^(KST|UTC\+9)$/);
});

// 2026-11-24 07:04:29 UTC = 16:04:29 JST
const T = Date.UTC(2026, 10, 24, 7, 4, 29) / 1000;
const MV = { now: T + 600, window_s: 86400, movements: [
    { t: T, kind: 'arr', rwy: '16', hex: '888165', flight: 'HVN356', gs: 155, category: 'A3', reg: 'VN-A632', type: 'A321', ga: null },
    { t: T - 60, kind: 'dep', rwy: '16', hex: '8681b7', flight: null, gs: 150, category: 'A3', reg: null, type: null, ga: null },
    { t: T - 120, kind: 'arr', rwy: '16', hex: '8681b7', flight: 'ANA240', gs: 140, category: 'A3', reg: 'JA73NR', type: 'B738', ga: null },
    { t: T - 900, kind: 'ga', rwy: '16', hex: '86804e', flight: 'SKY508', gs: 142, category: 'A3', reg: 'JA738A', type: 'B38M', ga: '86804e-1', final: true },
    { t: 'bad', kind: 'arr' }, null, { t: T, kind: 'taxi' },
] };

t('Movements.view: rows for a filter and the counts', () => {
    const all = M.view(MV, 'ALL');
    assert.deepStrictEqual(all.counts, { ALL: 4, ARR: 2, DEP: 1, 'G/A': 1 });
    assert.deepStrictEqual(all.rows.map(m => m.t), [T, T - 60, T - 120, T - 900]);
    assert.deepStrictEqual(M.view(MV, 'DEP').rows.map(m => m.kind), ['dep']);
    assert.deepStrictEqual(M.view(MV, 'G/A').rows.map(m => m.flight), ['SKY508']);
    assert.deepStrictEqual(M.view(null, 'ARR'), { rows: [], counts: { ALL: 0, ARR: 0, DEP: 0, 'G/A': 0 } });
});

t('Movements.view: a search keeps the rows with every word, the counts follow', () => {
    assert.deepStrictEqual(M.view(MV, 'ALL', 'ana').rows.map(m => m.flight), ['ANA240']);
    assert.deepStrictEqual(M.view(MV, 'ALL', 'b38m').rows.map(m => m.flight), ['SKY508']);   // type
    assert.deepStrictEqual(M.view(MV, 'ALL', 'ja7').rows.map(m => m.flight), ['ANA240', 'SKY508']);  // registration
    assert.deepStrictEqual(M.view(MV, 'ALL', '8681B7').rows.map(m => m.kind), ['dep', 'arr']);   // hex, no callsign too
    assert.deepStrictEqual(M.view(MV, 'ALL', '  16 a321 ').rows.map(m => m.flight), ['HVN356']);  // every word, runway
    assert.deepStrictEqual(M.view(MV, 'ARR', '8681b7').counts, { ALL: 2, ARR: 1, DEP: 1, 'G/A': 0 });
    assert.deepStrictEqual(M.view(MV, 'ARR', '8681b7').rows.map(m => m.flight), ['ANA240']);
    assert.deepStrictEqual(M.view(MV, 'ALL', 'zzz').rows, []);
    assert.strictEqual(M.view(MV, 'ALL', '').rows.length, 4);
    assert.strictEqual(M.matches({ flight: null }, 'x'), false);
});

t('Movements.newMovements: the ones since the last poll, oldest first', () => {
    const mv = (t, kind, hex) => ({ t, kind, hex, rwy: '34' });
    const prev = { now: 1000, movements: [mv(900, 'arr', 'a'), mv(800, 'dep', 'b')] };
    const doc = { now: 1060, movements: [mv(1050, 'dep', 'c'), mv(1000, 'arr', 'd'), ...prev.movements] };
    assert.deepStrictEqual(M.newMovements(prev, doc).map(m => m.hex), ['d', 'c']);
    assert.deepStrictEqual(M.newMovements(null, doc), []);          // first poll
    assert.deepStrictEqual(M.newMovements(prev, prev), []);
    // a tab that slept: only the last few, none older than 5 minutes
    const many = { now: 5000, movements: [mv(4000, 'arr', 'x'), ...[1, 2, 3, 4, 5].map(i => mv(4900 + i, 'arr', 'n' + i))] };
    assert.deepStrictEqual(M.newMovements(prev, many).map(m => m.hex), ['n2', 'n3', 'n4', 'n5']);
});

t('Movements: a final keeps its place by its gate time (open, landed, go-around)', () => {
    const open = { t: 1000, kind: 'arr', rwy: '16', hex: 'a', gate_t: 1000, decided: false, reason: 'open' };
    const landed = { ...open, t: 1090, decided: true, reason: 'lost_low' };
    const ga = { t: 1070, kind: 'ga', rwy: '16', hex: 'a', gate_t: 1000, final: false, ga: 'a-1070' };
    const dep = { t: 1050, kind: 'dep', rwy: '16', hex: 'b' };
    assert.strictEqual(M.shownT(landed), 1000);
    assert.strictEqual(M.shownT(dep), 1050);
    assert.strictEqual(M.shownT({ ...ga, gate_t: null, final: true }), 1070);     // given up before the gate
    assert.strictEqual(M.sameMovement(open, landed), true);
    assert.strictEqual(M.sameMovement(open, ga), true);
    assert.strictEqual(M.cells(landed, 'UTC').time, M.cells(open, 'UTC').time);
    // listed in the order of the times shown: the landing stays under the departure
    assert.deepStrictEqual(M.view({ movements: [landed, dep] }, 'ALL').rows.map(m => m.hex), ['b', 'a']);
    // decided as a landing: not new; turned into a go-around: new, as a go-around
    const p = { now: 1010, movements: [open] };
    assert.deepStrictEqual(M.newMovements(p, { now: 1100, movements: [landed] }), []);
    assert.deepStrictEqual(M.newMovements(p, { now: 1100, movements: [ga] }).map(m => m.kind), ['ga']);
    assert.deepStrictEqual(M.newMovements({ now: 1080, movements: [ga] }, { now: 1100, movements: [ga] }), []);
});

t('Movements.afterGa: the go-around row and the rows after it for an hour', () => {
    const rows = [
        { t: 900, kind: 'dep', rwy: '16', hex: 'a' },                                   // before: not marked
        { t: 1070, kind: 'ga', rwy: '34', hex: 'a', gate_t: 1000, final: false },
        { t: 1900, kind: 'arr', rwy: '34', hex: 'a', gate_t: 1800, decided: true },     // the next landing
        { t: 1000 + 3700, kind: 'dep', rwy: '34', hex: 'a' },                           // more than an hour on
        { t: 1500, kind: 'arr', rwy: '34', hex: 'b', gate_t: 1450, decided: true },     // another aircraft
    ];
    const ids = M.afterGa(rows);
    assert.deepStrictEqual(rows.map(m => ids.has(M.idOf(m))), [false, true, true, false, false]);
    assert.strictEqual(M.afterGa([]).size, 0);
});

t('Movements.pulseOf: what RWY/WIND shows', () => {
    const t = Date.UTC(2026, 10, 25, 5, 46, 36) / 1000;       // 14:46 JST
    assert.deepStrictEqual(M.pulseOf({ t, kind: 'arr', rwy: '16', flight: 'ANA253', hex: '86951c' }, 'Asia/Tokyo'),
        { end: '16', kind: 'arr', text: 'ANA253 ARR 16 14:46' });
    assert.deepStrictEqual(M.pulseOf({ t, kind: 'dep', rwy: '34', flight: null, hex: '86951c' }, 'Asia/Tokyo').text,
        '86951C DEP 34 14:46');
    // a go-around row: through the gate, or given up above it (the final blinks)
    const g = { t, kind: 'ga', rwy: '16', flight: 'AAR132', hex: '71c510', ga: 'x', final: false };
    assert.deepStrictEqual(M.pulseOf(g, 'Asia/Tokyo'), { end: '16', kind: 'ga', text: 'GO-AROUND OVER RWY\nAAR132 RWY16 14:46' });
    assert.deepStrictEqual(M.pulseOf({ ...g, flight: 'TWB207', final: true }, 'Asia/Tokyo'),
        { end: '16', kind: 'missed', text: 'GO-AROUND ON FINAL\nTWB207 RWY16 14:46' });
});

t('Movements.lastEvent: the newest movement, a go-around too', () => {
    const t = Date.UTC(2026, 10, 25, 5, 46, 36) / 1000;       // 14:46 JST
    const doc = { movements: [{ t, kind: 'arr', rwy: '16', flight: 'ANA253' }, { t: t - 60, kind: 'dep', rwy: '16', flight: 'SKY014' }] };
    assert.strictEqual(M.lastEvent(doc, 'Asia/Tokyo').text, 'ANA253 ARR 16 14:46');
    doc.movements.unshift({ t: t + 120, kind: 'ga', rwy: '16', flight: 'TWB207', final: true });
    assert.strictEqual(M.lastEvent(doc, 'Asia/Tokyo').kind, 'missed');
    assert.strictEqual(M.lastEvent({ movements: [] }, 'Asia/Tokyo'), null);
    assert.strictEqual(M.lastEvent(null, 'Asia/Tokyo'), null);
});

t('Movements.cells: local time, ARR/DEP, hex without a callsign', () => {
    assert.deepStrictEqual(M.cells(MV.movements[0], 'Asia/Tokyo'),
        { time: '16:04', dir: 'ARR', rwy: '16', flight: 'HVN356', type: 'A321', reg: 'VN-A632', src: 'ADS-B' });
    assert.deepStrictEqual(M.cells(MV.movements[1], 'UTC'),
        { time: '07:03', dir: 'DEP', rwy: '16', flight: '8681B7', type: '', reg: '', src: 'ADS-B' });
    assert.strictEqual(M.cells({ ...MV.movements[1], src: 'mlat' }, 'UTC').src, 'MLAT');
});

t('Movements.traceParams: the approach or the climb, inside the UTC day', () => {
    assert.deepStrictEqual(M.traceParams(MV.movements[0]),
        { icao: '888165', showTrace: '2026-11-24', startTime: '06:49:29', endTime: '07:07:29' });
    assert.deepStrictEqual(M.traceParams(MV.movements[1]),
        { icao: '8681b7', showTrace: '2026-11-24', startTime: '07:00:29', endTime: '07:18:29' });
    // a go-around: the approach before it and the climb after it
    assert.deepStrictEqual(M.traceParams(MV.movements[3]),
        { icao: '86804e', showTrace: '2026-11-24', startTime: '06:34:29', endTime: '07:04:29' });
    const early = { t: Date.UTC(2026, 10, 24, 0, 5, 0) / 1000, kind: 'arr', hex: 'ABC123' };
    assert.deepStrictEqual(M.traceParams(early),
        { icao: 'abc123', showTrace: '2026-11-24', startTime: '00:00:00', endTime: '00:08:00' });
    const late = { t: Date.UTC(2026, 10, 24, 23, 55, 0) / 1000, kind: 'dep', hex: 'abc123' };
    assert.strictEqual(M.traceParams(late).endTime, '23:59:59');
});

t('Movements.withDays: a line before each day, in the zone', () => {
    const late = { t: Date.UTC(2026, 10, 23, 15, 30, 0) / 1000, kind: 'dep', hex: 'a' };   // 00:30 JST on the 24th
    const rows = [MV.movements[0], late, { t: Date.UTC(2026, 10, 23, 14, 30, 0) / 1000, kind: 'arr', hex: 'b' }];
    assert.deepStrictEqual(M.withDays(rows, 'Asia/Tokyo').map(x => x.day || x.m.hex),
        ['2026-11-24 TUE', '888165', 'a', '2026-11-23 MON', 'b']);
    assert.deepStrictEqual(M.withDays(rows, 'UTC').map(x => x.day || x.m.hex),
        ['2026-11-24 TUE', '888165', '2026-11-23 MON', 'a', 'b']);
    assert.deepStrictEqual(M.withDays([], 'UTC'), []);
});

t('Movements.showingText: which flight the map shows', () => {
    assert.strictEqual(M.showingText(MV.movements[0], 'Asia/Tokyo', false), 'MAP: HVN356 ARR 16:04 · TRACE');
    assert.strictEqual(M.showingText(MV.movements[1], 'UTC', true), 'MAP: 8681B7 DEP 07:03 · LIVE');
    assert.strictEqual(M.showingText(MV.movements[3], 'Asia/Tokyo', false), 'MAP: SKY508 G/A 15:49 · TRACE');
    assert.strictEqual(M.cells(MV.movements[3], 'Asia/Tokyo').dir, 'G/A');
});

t('Movements.mapView: live while the window runs, else the history', () => {
    const dep = MV.movements[1];                       // window ends 15 min after the departure
    assert.deepStrictEqual(M.mapView(dep, dep.t + 60), { live: true, params: { icao: '8681b7' } });
    assert.deepStrictEqual(M.mapView(dep, dep.t + 15 * 60), { live: false, params: M.traceParams(dep) });
    const arr = MV.movements[0];                       // 3 min after the arrival
    assert.strictEqual(M.mapView(arr, arr.t + 120).live, true);
    assert.strictEqual(M.mapView(arr, arr.t + 180).live, false);
});

t('Movements.sameMovement and Console.traceUrl', () => {
    assert.strictEqual(M.sameMovement(MV.movements[1], { ...MV.movements[1] }), true);
    assert.strictEqual(M.sameMovement(MV.movements[1], MV.movements[2]), false);
    assert.strictEqual(M.sameMovement(null, MV.movements[2]), false);
    assert.strictEqual(C.traceUrl(M.traceParams(MV.movements[0]), AP),
        '/tar1090/?icao=888165&showTrace=2026-11-24&startTime=06%3A49%3A29&endTime=07%3A07%3A29'
        + '&zoom=10&lat=10.5000&lon=20.2500&SiteLat=10.5000&SiteLon=20.2500');
    assert.strictEqual(C.traceUrl({ icao: 'abc' }, null, 11), '/tar1090/?icao=abc&zoom=11');
});

const iso = d => d && d.toISOString();

t('Wx.resolveDayTime: month rollover both ways, hour 24', () => {
    assert.strictEqual(iso(X.resolveDayTime(31, 23, 30, new Date('2026-11-01T00:10:00Z'))), '2026-10-31T23:30:00.000Z');
    assert.strictEqual(iso(X.resolveDayTime(1, 12, 0, new Date('2026-10-31T06:00:00Z'))), '2026-11-01T12:00:00.000Z');
    assert.strictEqual(iso(X.resolveDayTime(28, 24, 0, new Date('2026-10-28T12:00:00Z'))), '2026-10-29T00:00:00.000Z');
});

t('Wx.metarTime / tafValidTo from the raw text', () => {
    const now = new Date('2026-11-24T00:40:00Z');
    assert.strictEqual(iso(X.metarTime('RJFF 240030Z 21004KT 9999 FEW005 12/12 Q1017', now)), '2026-11-24T00:30:00.000Z');
    assert.strictEqual(iso(X.metarTime('METAR RJFF 240030Z 21004KT', now)), '2026-11-24T00:30:00.000Z');
    assert.strictEqual(X.metarTime('RJFF NIL', now), null);
    assert.strictEqual(X.metarTime(null, now), null);
    assert.strictEqual(iso(X.tafValidTo('TAF RJFF 231705Z 2318/2500 15018KT 9999 TEMPO 2318/2400 3000 SHRA', now)),
        '2026-11-25T00:00:00.000Z');
    assert.strictEqual(X.tafValidTo('TAF RJFF 231705Z NIL', now), null);
});

t('Wx.formatAge / metarLevel / tafLevel', () => {
    assert.deepStrictEqual([0, 12, 60, 65, null].map(X.formatAge), ['0m', '12m', '1h00m', '1h05m', '?']);
    assert.strictEqual(X.minutesSince(new Date('2026-11-24T00:30:00Z'), new Date('2026-11-24T00:42:59Z')), 12);
    assert.deepStrictEqual([10, 90, 179, 180, null].map(m => X.metarLevel(m)), ['ok', 'warn', 'warn', 'alert', 'alert']);
    assert.deepStrictEqual([59, 60, 120].map(m => X.metarLevel(m, 60, 120)), ['ok', 'warn', 'alert']);
    const end = new Date('2026-11-25T00:00:00Z');
    assert.strictEqual(X.tafLevel(end, new Date('2026-11-24T23:59:00Z')), 'ok');
    assert.strictEqual(X.tafLevel(end, end), 'alert');
    assert.strictEqual(X.tafLevel(null), 'alert');
});

t('Wx.tafLines: one line per change group, PROB with its TEMPO', () => {
    assert.deepStrictEqual(X.tafLines('TAF RJFF 050505Z 0506/0612 16018KT 9999 FEW020 TEMPO 0508/0513 17023G33KT BECMG 0521/0600 29007KT\n'), [
        'TAF RJFF 050505Z 0506/0612 16018KT 9999 FEW020', 'TEMPO 0508/0513 17023G33KT', 'BECMG 0521/0600 29007KT']);
    assert.deepStrictEqual(X.tafLines('TAF EGLL 051100Z 0512/0618 24012KT 9999 SCT030 PROB30 TEMPO 0514/0518 4000 SHRA FM060300 27008KT CAVOK'), [
        'TAF EGLL 051100Z 0512/0618 24012KT 9999 SCT030', 'PROB30 TEMPO 0514/0518 4000 SHRA', 'FM060300 27008KT CAVOK']);
    assert.deepStrictEqual(X.tafLines(''), []);
    assert.deepStrictEqual(X.tafLines(null), []);
});

// METAR / TAF decoding
const wxNow = new Date('2026-10-28T09:45:00Z');
const plain = o => JSON.parse(JSON.stringify(o));

t('Wx.parseMetar: live sample with variable wind and BECMG trend', () => {
    const m = X.parseMetar('RJFF 280930Z 04005KT 360V090 9999 FEW030 16/08 Q1023 BECMG 08004KT', wxNow);
    assert.strictEqual(m.icao, 'RJFF');
    assert.strictEqual(iso(m.obsTime), '2026-10-28T09:30:00.000Z');
    assert.deepStrictEqual(plain(m.wind), { calm: false, vrb: false, dir: 40, spd: 5, gust: null, unit: 'kt', varFrom: 360, varTo: 90 });
    assert.strictEqual(X.formatWind(m.wind), '040°/5kt');
    assert.strictEqual(m.vis, '10km+');
    assert.strictEqual(m.sky, 'FEW030');
    assert.strictEqual(m.temp, 16);
    assert.strictEqual(m.dew, 8);
    assert.strictEqual(m.qnh, '1023hPa');
    assert.strictEqual(m.trend, 'BECMG 08004KT');
});

t('Wx.parseMetar: 4-letter weather tokens do not overwrite station', () => {
    const m = X.parseMetar('METAR RJFF 280900Z AUTO 18012G25KT 4000 SHRA TSRA VCSH BKN015CB 21/19 Q1008 NOSIG', wxNow);
    assert.strictEqual(m.icao, 'RJFF');
    assert.strictEqual(X.formatWind(m.wind), '180°/12kt G25');
    assert.strictEqual(m.vis, '4km');
    assert.strictEqual(m.sky, 'BKN015CB');
    assert.strictEqual(m.trend, 'NOSIG');
});

t('Wx.parseMetar: SPECI COR, VRB, minus temps, RMK ignored', () => {
    const m = X.parseMetar('SPECI COR RJFF 280915Z VRB02KT 0800 FG VV002 M01/M02 Q1030 RMK A3041 1CU030', wxNow);
    assert.strictEqual(m.icao, 'RJFF');
    assert.strictEqual(X.formatWind(m.wind), 'VRB/2kt');
    assert.strictEqual(m.vis, '0.8km');
    assert.strictEqual(m.sky, 'VV002');
    assert.strictEqual(m.temp, -1);
    assert.strictEqual(m.dew, -2);
    assert.strictEqual(m.qnh, '1030hPa');
    assert.strictEqual(m.trend, null);
});

t('Wx.parseMetar: calm, CAVOK, 3-digit speed, inHg, MPS', () => {
    assert.strictEqual(X.formatWind(X.parseMetar('RJFF 280930Z 00000KT CAVOK 16/08 Q1023', wxNow).wind), 'CALM');
    const m = X.parseMetar('KXYZ 280930Z 270105G130KT 9999 SKC 30/10 A2992', wxNow);
    assert.strictEqual(X.formatWind(m.wind), '270°/105kt G130');
    assert.strictEqual(m.sky, 'SKC');
    assert.strictEqual(m.qnh, '29.92inHg');
    assert.strictEqual(X.formatWind(X.parseMetar('UUEE 280930Z 21005MPS 9999 NSC 05/01 Q1012', wxNow).wind), '210°/5m/s');
});

t('Wx.parseMetar: unparsable wind leaves wind null, not CALM', () => {
    const m = X.parseMetar('RJFF 280930Z /////KT 9999 FEW030 16/08 Q1023', wxNow);
    assert.strictEqual(m.wind, null);
    assert.strictEqual(X.formatWind(m.wind), '---');
});

t('Wx.parseMetar: empty input', () => {
    assert.strictEqual(X.parseMetar('   ', wxNow), null);
});

t('Wx.formatTempDew: METAR-style zero padding and negatives', () => {
    assert.strictEqual(X.formatTempDew({ temp: 16, dew: 8 }), '16/08℃');
    assert.strictEqual(X.formatTempDew({ temp: -1, dew: -12 }), '-01/-12℃');
    assert.strictEqual(X.formatTempDew({ temp: 5, dew: null }), '05/--℃');
    assert.strictEqual(X.formatTempDew({ temp: null, dew: null }), '---');
});
t('Wx.parseTaf: live sample, change groups and next change', () => {
    const f = X.parseTaf('TAF RJFF 280505Z 2806/2912 36011KT CAVOK BECMG 2810/2812 14006KT BECMG 2900/2903 34006KT BECMG 2906/2909 13006KT', wxNow);
    assert.strictEqual(f.icao, 'RJFF');
    assert.strictEqual(iso(f.issueTime), '2026-10-28T05:05:00.000Z');
    assert.strictEqual(f.validText, '2806/2912');
    assert.strictEqual(iso(f.validTo), '2026-10-29T12:00:00.000Z');
    assert.strictEqual(X.formatWind(f.wind), '360°/11kt');
    assert.deepStrictEqual(plain(f.changes.map(x => X.formatChange(x))), ['BECMG 2810/2812', 'BECMG 2900/2903', 'BECMG 2906/2909']);
    assert.strictEqual(X.formatWind(f.changes[0].wind), '140°/6kt');
    assert.strictEqual(X.formatChange(X.nextChange(f, wxNow)), 'BECMG 2810/2812');
    assert.strictEqual(X.formatChange(X.nextChange(f, new Date('2026-10-28T13:00:00Z'))), 'BECMG 2900/2903');
    assert.strictEqual(X.nextChange(f, new Date('2026-10-29T10:00:00Z')), null);
});

t('Wx.parseTaf: FM groups, PROB30 TEMPO, AMD', () => {
    const f = X.parseTaf('TAF AMD RJFF 280800Z 2809/2912 18010KT 9999 FEW020 FM281500 27015G25KT 6000 -SHRA PROB30 TEMPO 2818/2822 3000 TSRA FM290300 32008KT CAVOK', wxNow);
    assert.strictEqual(f.icao, 'RJFF');
    assert.deepStrictEqual(plain(f.changes.map(x => X.formatChange(x))), ['FM281500', 'PROB30 TEMPO 2818/2822', 'FM290300']);
    assert.strictEqual(X.formatWind(f.changes[0].wind), '270°/15kt G25');
    assert.strictEqual(iso(f.changes[0].to), '2026-10-29T03:00:00.000Z');
    assert.strictEqual(iso(f.changes[2].to), '2026-10-29T12:00:00.000Z');
    assert.strictEqual(X.formatWind(f.wind), '180°/10kt');
});

t('Header: the METAR and TAF rows, the raw reports', () => {
    const m = X.parseMetar('RJFF 050600Z 15013G25KT 9999 FEW025 SCT045 BKN060 20/15 Q1016 NOSIG', new Date('2026-12-05T06:21:00Z'));
    const b = H.metarBlocks(m, new Date('2026-12-05T06:21:00Z'), 90, 180);
    assert.deepStrictEqual(b.map(x => x.k), ['', 'WIND', 'VIS', 'SKY', 'T/D', 'QNH']);
    assert.strictEqual(b[0].v, '0600Z 21m');
    assert.strictEqual(b[0].cls, 'hd-age ');
    assert.deepStrictEqual(b[1].v, { text: '150°/13kt', gust: 'G25' });
    assert.deepStrictEqual(b.slice(2).map(x => x.v), ['10km+', 'BKN060', '20/15℃', '1016hPa']);   // SKY: the ceiling
    assert.strictEqual(H.metarBlocks(m, new Date('2026-12-05T07:40:00Z'), 90, 180)[0].cls, 'hd-age stale-warn');
    assert.strictEqual(H.metarBlocks(m, new Date('2026-12-05T08:10:00Z'), 60, 120)[0].cls, 'hd-age stale-alert');
    assert.deepStrictEqual(H.metarBlocks(null), []);

    const taf = 'TAF RJFF 050505Z 0506/0612 16018KT 9999 FEW020 TEMPO 0508/0513 17023G33KT BECMG 0521/0600 29007KT';
    const f = X.parseTaf(taf, new Date('2026-12-05T06:21:00Z'));
    const tb = H.tafBlocks(f, new Date('2026-12-05T06:21:00Z'));
    assert.deepStrictEqual(tb.map(x => x.v.text || x.v), ['0505Z', '0506/0612', '160°/18kt', 'TEMPO 0508/0513']);
    assert.strictEqual(H.tafBlocks(f, new Date('2026-12-05T14:00:00Z'))[3].v, 'BECMG 0521/0600');
    const late = H.tafBlocks(f, new Date('2026-12-06T12:00:00Z'));
    assert.strictEqual(late[1].v, '0506/0612 EXPIRED');
    assert.strictEqual(late[1].cls, 'stale-alert');

    assert.deepStrictEqual(H.rawText(m.raw, taf), { metar: m.raw,
        taf: 'TAF RJFF 050505Z 0506/0612 16018KT 9999 FEW020\nTEMPO 0508/0513 17023G33KT\nBECMG 0521/0600 29007KT' });
    assert.deepStrictEqual(H.rawText(null, null), { metar: 'NOT AVAILABLE', taf: 'NOT AVAILABLE' });
    assert.match(VERSION, /^\d+\.\d+\.\d+(-dev|-(alpha|beta|rc)\.\d+)?(\+dev)?$/);
});

t('Movements.routeCell: the whole route, stops, a route that does not fit', () => {
    const name = legs => legs.join('→');
    assert.deepStrictEqual(M.routeCell({ kind: 'arr' }, ['RJTT', 'RJFF'], 'RJFF', name), { text: 'RJTT→RJFF', mark: 'ok' });
    assert.deepStrictEqual(M.routeCell({ kind: 'ga' }, ['RJOO', 'RJOM', 'RJFF'], 'RJFF', name), { text: 'RJOO→RJOM→RJFF', mark: 'ok' });
    assert.deepStrictEqual(M.routeCell({ kind: 'dep' }, ['RJFF', 'RJOM', 'RJOO'], 'RJFF', name), { text: 'RJFF→RJOM→RJOO', mark: 'ok' });
    assert.deepStrictEqual(M.routeCell({ kind: 'dep' }, ['RJOO', 'RJFF'], 'RJFF', name), { text: '? RJOO→RJFF', mark: 'odd' });
    assert.deepStrictEqual(M.routeCell({ kind: 'arr' }, ['RJFF', 'RJFM'], 'RJFF', name), { text: '? RJFF→RJFM', mark: 'odd' });
    assert.deepStrictEqual(M.routeCell({ kind: 'arr' }, ['RJTT', 'RJFF'], null, name), { text: 'RJTT→RJFF', mark: 'unverified' });
    assert.deepStrictEqual(M.routeCell({ kind: 'dep' }, null, 'RJFF', name), { text: '', mark: 'ok' });
    assert.strictEqual(M.matches({ flight: 'JAL300' }, 'rjtt', 'RJFF RJTT'), true);
    assert.deepStrictEqual(M.view(MV, 'ALL', 'hnd', m => (m.flight === 'ANA240' ? 'RJTT HND' : '')).rows.map(m => m.flight), ['ANA240']);
});

// routes.js
const RAP = { RJFF: ['FUK', 33.5859, 130.451], RJTT: ['HND', 35.5523, 139.78], RJOO: ['ITM', 34.7855, 135.438], RJOM: [null, 33.8272, 132.7] };
t('Routes.parse: airline code and number without leading zeros', () => {
    assert.deepStrictEqual(R.parse('JAL300  '), { code: 'JAL', num: '300' });
    assert.deepStrictEqual(R.parse('sky003'), { code: 'SKY', num: '3' });
    assert.deepStrictEqual(R.parse('ANA12A'), { code: 'ANA', num: '12A' });
    for (const x of ['JA01AN', 'JL3554', '@@@@@@@@', '', null, 'JAL']) assert.strictEqual(R.parse(x), null, x);
});
t('Wx: ceiling, weather and visibility in metres from a METAR', () => {
    const W = require('../console/wx.js');
    const m = W.parseMetar('RJFF 010030Z 18010KT 4000 -SHRA BR FEW010 BKN025 OVC040 10/05 Q1008 NOSIG');
    assert.deepStrictEqual([m.visM, m.ceiling, m.sky, m.wx], [4000, 2500, 'BKN025', ['-SHRA', 'BR']]);
    const c = W.parseMetar('RJFF 010000Z 18010KT CAVOK 10/05 Q1010');
    assert.deepStrictEqual([c.visM, c.ceiling, c.sky, c.wx], [10000, null, 'CLR', []]);
    const f = W.parseMetar('RJFF 010000Z 18010KT 9999 NSW FEW020 SCT030 10/05 Q1010');
    assert.deepStrictEqual([f.ceiling, f.sky, f.wx], [null, 'FEW020', []]);
});

t('Wx.worse: only what got worse from the report before', () => {
    const W = require('../console/wx.js');
    const a = W.parseMetar('RJFF 010000Z 18010KT 9999 -RA FEW020 BKN030 10/05 Q1010');
    const b = W.parseMetar('RJFF 010030Z 18010KT 4000 RA BKN020 10/05 Q1005');
    assert.deepStrictEqual([...W.worse(a, b)].sort(), ['sky', 'vis', 'wx']);   // lower, lower, stronger
    assert.deepStrictEqual([...W.worse(b, a)], []);                              // better is not marked
    const c = W.parseMetar('RJFF 010100Z 18010KT 4000 RA BKN020 10/05 Q1001');
    assert.deepStrictEqual([...W.worse(b, c)], []);                              // the same (QNH is not marked)
    assert.deepStrictEqual([...W.worse(null, b)], []);
    assert.deepStrictEqual([...W.worse(b, b)], []);                              // not an earlier report
    const d = W.parseMetar('RJFF 010130Z 18010KT 4000 RA BR BKN020 10/05 Q1001');
    assert.deepStrictEqual([...W.worse(c, d)], ['wx']);                          // a new weather
});

t('Header.metarBlocks: a WX block when there is weather, amber for worse', () => {
    const H = require('../console/header.js'), W = require('../console/wx.js');
    const now = new Date(Date.UTC(2027, 0, 1, 0, 40));
    const a = W.parseMetar('RJFF 010000Z 18010KT 9999 FEW020 10/05 Q1010', now);
    const b = W.parseMetar('RJFF 010030Z 18010KT 4000 -RA BKN015 10/05 Q1008', now);
    const bl = H.metarBlocks(b, now, 90, 180, a);
    const by = k => bl.find(x => x.k === k);
    assert.strictEqual(by('VIS').cls, 'hd-vis hd-worse');
    assert.deepStrictEqual([by('WX').v, by('WX').cls], ['-RA', 'hd-wx hd-worse']);
    assert.deepStrictEqual([by('SKY').v, by('SKY').cls], ['BKN015', 'hd-worse']);
    assert.strictEqual(by('QNH').cls, 'hd-qnh');
    assert.strictEqual(H.metarBlocks(a, now, 90, 180, null).find(x => x.k === 'WX'), undefined);
    assert.strictEqual(H.metarBlocks(b, now).find(x => x.k === 'VIS').cls, 'hd-vis');
});

t('Routes.text: ICAO, or IATA where there is one', () => {
    assert.strictEqual(R.text(['RJFF', 'RJTT'], RAP, 'icao'), 'RJFF→RJTT');
    assert.strictEqual(R.text(['RJOO', 'RJOM', 'RJOO'], RAP, 'iata'), 'ITM→RJOM→ITM');
    assert.strictEqual(R.text(null, RAP, 'icao'), '');
});
t('Routes.parts: each airport as text() writes it, the home one marked', () => {
    assert.deepStrictEqual(R.parts(['RJTT', 'RJFF'], RAP, 'icao', 'RJFF'),
        [{ text: 'RJTT', home: false }, { text: 'RJFF', home: true }]);
    assert.deepStrictEqual(R.parts(['RJOO', 'RJOM', 'RJFF'], RAP, 'iata', 'RJOM'),
        [{ text: 'ITM', home: false }, { text: 'RJOM', home: true }, { text: 'FUK', home: false }]);
    assert.deepStrictEqual(R.parts(['RJTT', 'RJFF'], RAP, 'icao', null).map(p => p.home), [false, false]);
    assert.deepStrictEqual(R.parts(null, RAP, 'icao', 'RJFF'), []);
});
t('Routes.check: near the leg and heading for it; off it; cannot tell', () => {
    const legs = ['RJFF', 'RJTT'];
    // over Hiroshima-ish, heading east: on it
    assert.strictEqual(R.check(legs, RAP, { lat: 34.3, lon: 132.6, track: 75 }), true);
    // the same place heading west: the other way
    assert.strictEqual(R.check(legs, RAP, { lat: 34.3, lon: 132.6, track: 255 }), false);
    // close to the destination any heading is fine (vectors)
    assert.strictEqual(R.check(['RJTT', 'RJFF'], RAP, { lat: 33.7, lon: 130.3, track: 160 }), true);
    // over Okinawa: far from the leg
    assert.strictEqual(R.check(legs, RAP, { lat: 26.2, lon: 127.7, track: 45 }), false);
    // a stop: the second leg counts
    assert.strictEqual(R.check(['RJOO', 'RJOM', 'RJFF'], RAP, { lat: 33.7, lon: 131.5, track: 260 }), true);
    // just off RWY16 at Fukuoka, heading south for Tokyo: a departure turning out, on it
    assert.strictEqual(R.check(legs, RAP, { lat: 33.45, lon: 130.5, track: 160 }), true);
    // ... but heading south 150 km out is not
    assert.strictEqual(R.check(legs, RAP, { lat: 33.9, lon: 131.9, track: 250 }), false);
    assert.strictEqual(R.check(legs, RAP, null), null);
    // a long leg: airways far from the great circle still fit (GTI8530 HKG-ANC, 600 km off)
    const LONG = { VHHH: ['HKG', 22.3089, 113.915], PANC: ['ANC', 61.1744, -149.996] };
    assert.strictEqual(R.check(['VHHH', 'PANC'], LONG, { lat: 33.6, lon: 130.4, track: 45 }), true);
    assert.strictEqual(R.check(['VHHH', 'PANC'], LONG, { lat: 33.6, lon: 130.4, track: 225 }), false);
    // Anchorage to China over Japan: 959 km off a 7,341 km leg (13%), heading for it
    LONG.ZHEC = ['EHU', 30.3428, 115.0297];
    assert.strictEqual(R.check(['PANC', 'ZHEC'], LONG, { lat: 33.6, lon: 130.4, track: 255 }), true);
    // ... but not 19% off (east of Luzon), even heading for it
    assert.strictEqual(R.check(['PANC', 'ZHEC'], LONG, { lat: 20.0, lon: 124.0, track: 324 }), false);
    assert.deepStrictEqual([true, false, null].map(R.mark), ['ok', 'odd', 'unverified']);
    assert.strictEqual(R.check(['ZZZZ', 'YYYY'], RAP, { lat: 34, lon: 132 }), null);
});
t('Routes.fits: an arrival ends (or stops) at the airport, a departure leaves it', () => {
    assert.strictEqual(R.fits(['RJTT', 'RJFF'], 'arr', 'RJFF'), true);
    assert.strictEqual(R.fits(['RJFF', 'RJFM'], 'arr', 'RJFF'), false);
    assert.strictEqual(R.fits(['RJFF', 'RJOM', 'RJOO'], 'dep', 'RJFF'), true);
    assert.strictEqual(R.fits(['RJOO', 'RJFF'], 'dep', 'RJFF'), false);
    assert.strictEqual(R.fits(['RJOO', 'RJFF'], 'ga', 'RJFF'), null);
    assert.strictEqual(R.fits(['RJOO', 'RJFF'], 'arr', null), null);
});


t('aircraftUrl: one aircraft selected, followed (no lat/lon), the ARP its site; zoomOf', () => {
    assert.strictEqual(C.aircraftUrl('ABC123', AP, '8'), '/tar1090/?icao=abc123&zoom=8&SiteLat=10.5000&SiteLon=20.2500');
    assert.strictEqual(C.aircraftUrl('abc123', null), '/tar1090/?icao=abc123&zoom=10');
    assert.strictEqual(C.zoomOf('/tar1090/?zoom=9.5&lat=1'), '9.5');
    assert.strictEqual(C.zoomOf('/tar1090/?lat=1'), null);
    assert.strictEqual(C.zoomOf('about:blank'), null);
});

t('Tracked: callsign, altitude and where the position comes from', () => {
    assert.strictEqual(TK.callsignOf({ flight: 'JAL300  ' }), 'JAL300');
    assert.strictEqual(TK.callsignOf({ flight: '@@@@@@@@' }), null);
    assert.strictEqual(TK.callsignOf({}), null);
    assert.strictEqual(TK.altOf({ alt_baro: 'ground' }), 0);
    assert.strictEqual(TK.altOf({ alt_baro: 3025 }), 3025);
    assert.strictEqual(TK.altOf({}), null);
    assert.strictEqual(TK.srcOf({ lat: 1, lon: 2, type: 'adsb_icao' }), 'adsb');
    assert.strictEqual(TK.srcOf({ lat: 1, lon: 2, type: 'mlat' }), 'mlat');
    assert.strictEqual(TK.srcOf({ lat: 1, lon: 2, type: 'tisb_icao' }), 'adsb');
    assert.strictEqual(TK.srcOf({ type: 'mode_s' }), 'nopos');
    const list = [{ lat: 1, lon: 2 }, { lat: 1, lon: 2, type: 'mlat' }, {}, {}];
    assert.deepStrictEqual(TK.srcCounts(list), { adsb: 1, mlat: 1, nopos: 2 });
    assert.strictEqual(TK.countsText(list), '4');
    assert.strictEqual(TK.countsText([]), '');
    assert.strictEqual(TK.srcText(list), 'ADS-B 1 · MLAT 1 · NO POS 2');
    assert.strictEqual(TK.srcText([]), '');
});

t('Tracked.vsMark: up / down beyond 250 ft/min, level within, null unknown (FLIGHT V/S too)', () => {
    assert.strictEqual(TK.vsMark(-510), 'down');
    assert.strictEqual(TK.vsMark(1500), 'up');
    assert.strictEqual(TK.vsMark(250), 'level');
    assert.strictEqual(TK.vsMark(null), null);
    assert.strictEqual(TK.vsMark(NaN), null);
});

t('Tracked.MARKS: triangles up and down, a dash level (pocket and Echo draw these too)', () => {
    assert.deepStrictEqual(TK.MARKS, { up: '\u25b2', down: '\u25bc', level: '-' });
});

t('Tracked altCell: commas on the number only, the mark apart', () => {
    assert.deepStrictEqual(TK.altCell({ alt: '10825', arrow: 'down' }), { text: '10,825', mark: '\u25bc', cls: 'down' });
    assert.deepStrictEqual(TK.altCell({ alt: '775', arrow: 'up' }), { text: '775', mark: '\u25b2', cls: 'up' });
    assert.deepStrictEqual(TK.altCell({ alt: '6800', arrow: 'level' }), { text: '6,800', mark: '-', cls: 'level' });
    assert.deepStrictEqual(TK.altCell({ alt: '1325', arrow: null }), { text: '1,325', mark: '', cls: '' });
    assert.deepStrictEqual(TK.altCell({ alt: 'GND', arrow: null }), { text: 'GND', mark: '', cls: '' });
    assert.deepStrictEqual(TK.altCell({ alt: '---', arrow: null }), { text: '---', mark: '', cls: '' });
});

t('Tracked rowOf: GND, arrows beyond 250 ft/min, level within, unknowns as ---', () => {
    assert.deepStrictEqual(TK.rowOf({ flight: 'ANA247 ', squawk: '2041', alt_baro: 13600, baro_rate: -1200, gs: 301.4, lat: 1, lon: 2 }),
        { callsign: 'ANA247', type: '----', squawk: '2041', alt: '13600', arrow: 'down', speed: '301k', src: 'adsb' });
    assert.strictEqual(TK.rowOf({ alt_baro: 5000, baro_rate: 250 }).arrow, 'level');
    assert.strictEqual(TK.rowOf({ alt_baro: 5000, baro_rate: -64 }).arrow, 'level');
    assert.strictEqual(TK.rowOf({ alt_baro: 5000 }).arrow, null);
    assert.strictEqual(TK.rowOf({ baro_rate: 0 }).arrow, null);
    assert.strictEqual(TK.rowOf({ alt_baro: 5000, baro_rate: 1500 }).arrow, 'up');
    assert.deepStrictEqual(TK.rowOf({ alt_baro: 'ground', baro_rate: 600 }),
        { callsign: '---', type: '----', squawk: '---', alt: 'GND', arrow: null, speed: '---', src: 'nopos' });
});

t('Tracked noteNew / newOnTop: just found with ADS-B only, never MLAT, none on the first read', () => {
    const seen = new Map(), fresh = new Map();
    const adsb = h => ({ hex: h, lat: 33, lon: 130, type: 'adsb_icao' });
    const mlat = h => ({ hex: h, lat: 33, lon: 130, type: 'mlat' });
    const nopos = h => ({ hex: h, type: 'adsb_icao' });
    // the first read: everything is seen, nothing is new
    assert.deepStrictEqual(TK.noteNew(seen, fresh, [adsb('aa1'), mlat('bb1')], 1000, 0), []);
    // the next read: a new ADS-B aircraft is new; a new MLAT one or one with no position is not
    assert.deepStrictEqual(TK.noteNew(seen, fresh, [adsb('aa1'), adsb('AA2'), mlat('bb2'), nopos('cc1')], 3000, 1000), ['aa2']);
    assert.strictEqual(fresh.get('aa2'), 3000 + TK.NEW_MS);
    // on top while fresh, then back in its place
    const sorted = [adsb('aa1'), adsb('AA2'), mlat('bb2')];
    assert.deepStrictEqual(TK.newOnTop(sorted, fresh, 4000).map(a => a.hex), ['AA2', 'aa1', 'bb2']);
    assert.deepStrictEqual(TK.newOnTop(sorted, fresh, 3000 + TK.NEW_MS).map(a => a.hex), ['aa1', 'AA2', 'bb2']);
    // an MLAT aircraft that turns ADS-B was already found: not new
    assert.deepStrictEqual(TK.noteNew(seen, fresh, [adsb('bb2')], 5000, 3000), []);
    // a tab that slept: nothing new; at most NEW_MAX a read
    assert.deepStrictEqual(TK.noteNew(seen, fresh, [adsb('dd1')], 5000 + TK.QUIET_MS + 1, 5000), []);
    const many = ['e1', 'e2', 'e3', 'e4', 'e5'].map(adsb);
    assert.strictEqual(TK.noteNew(seen, fresh, many, 40000, 38000).length, TK.NEW_MAX);
    // heard again after ten minutes away: new again
    const s2 = new Map([['ff1', 0]]);
    assert.deepStrictEqual(TK.noteNew(s2, new Map(), [adsb('ff1')], TK.AGAIN_MS + 1, TK.AGAIN_MS - 1000), ['ff1']);
});

t('Tracked sortList: by each key, unknowns last going up, a copy, stable', () => {
    const a = { hex: 'a', flight: 'JAL300', squawk: '1200', alt_baro: 30000, gs: 450 };
    const b = { hex: 'b', flight: 'ANA247', alt_baro: 'ground', gs: 12 };
    const c = { hex: 'c', squawk: '7700', alt_baro: 9000 };
    const d = { hex: 'd', flight: 'SKY141', squawk: '2041', gs: 300 };
    const list = [a, b, c, d];
    const hex = l => l.map(x => x.hex).join('');
    assert.strictEqual(hex(TK.sortList(list, 'altitude', 'asc')), 'bcad');
    assert.strictEqual(hex(TK.sortList(list, 'altitude', 'desc')), 'dacb');
    assert.strictEqual(hex(TK.sortList(list, 'callsign', 'asc')), 'badc');
    assert.strictEqual(hex(TK.sortList(list, 'squawk', 'asc')), 'adcb');
    assert.strictEqual(hex(TK.sortList(list, 'speed', 'desc')), 'adbc');
    assert.strictEqual(hex(list), 'abcd');                        // not sorted in place
    const e = { hex: 'e', alt_baro: 9000 };
    assert.strictEqual(hex(TK.sortList([c, e], 'altitude', 'asc')), 'ce');
    assert.strictEqual(hex(TK.sortList([e, c], 'altitude', 'asc')), 'ec');
});

t('Tracked type: aircraft.json t first, then infoOf by lower-case hex, else ----; sorts unknowns last', () => {
    const info = { '71c328': { r: 'HL8328', t: 'A320' }, '862d2e': { r: 'JA654J' } };
    const infoOf = h => info[h] || null;
    assert.strictEqual(TK.rowOf({ hex: '71C328' }, infoOf).type, 'A320');
    assert.strictEqual(TK.rowOf({ hex: '71c328', t: 'B738' }, infoOf).type, 'B738');
    assert.strictEqual(TK.rowOf({ hex: '862d2e' }, infoOf).type, '----');     // no type in the entry
    assert.strictEqual(TK.rowOf({ hex: 'abcdef' }, infoOf).type, '----');
    assert.strictEqual(TK.rowOf({ hex: '71c328' }).type, '----');             // no infoOf
    assert.strictEqual(TK.typeOf({}, infoOf), null);
    const list = [{ hex: 'abcdef' }, { hex: '71c328' }, { hex: 'x', t: 'A20N' }];
    assert.deepStrictEqual(TK.sortList(list, 'type', 'asc', infoOf).map(x => x.hex), ['x', '71c328', 'abcdef']);
});
const P = require(path.join(__dirname, '..', 'console', 'pocket.js'));
t('Pocket.tkRows: lowest first; name, type, altitude with commas, arrow, caught and G/A by lower-case hex', () => {
    const list = [
        { hex: '71C328', flight: 'JJA1451 ', alt_baro: 12700, baro_rate: -1500, lat: 1, lon: 2 },
        { hex: '8516de', alt_baro: 'ground', lat: 1, lon: 2, type: 'mlat' },
        { hex: 'abcdef', flight: 'SFJ72', alt_baro: 32000 },
    ];
    const rows = P.tkRows(list, {
        infoOf: h => ({ '71c328': { t: 'B738' } })[h] || null,
        isCaught: h => h === 'abcdef',
        gaOf: h => (h === '71c328' ? { id: 'g1' } : null),
    });
    assert.deepStrictEqual(rows.map(r => r.hex), ['8516de', '71c328', 'abcdef']);
    assert.deepStrictEqual(rows[0], { hex: '8516de', name: '8516DE', callsign: null, src: 'mlat', type: '----',
        alt: 'GND', arrow: null, caught: false, ga: null });
    assert.deepStrictEqual(rows[1], { hex: '71c328', name: 'JJA1451', callsign: 'JJA1451', src: 'adsb', type: 'B738',
        alt: '12,700', arrow: 'down', caught: false, ga: { id: 'g1' } });
    assert.strictEqual(rows[2].src, 'nopos');
    assert.strictEqual(rows[2].caught, true);
    assert.deepStrictEqual(P.tkRows(null), []);
    assert.deepStrictEqual(P.tkRows([{ alt_baro: 5000 }])[0].alt, '5,000');
});
t('Pocket.recent: the newest movements first, at most n', () => {
    assert.deepStrictEqual(P.recent(MV).map(m => m.t), [T, T - 60, T - 120, T - 900]);
    assert.deepStrictEqual(P.recent(MV, 2).map(m => m.t), [T, T - 60]);
    assert.deepStrictEqual(P.recent({ movements: [] }), []);
});
t('Pocket.rowsOf: a whole number from 1 to 50, else 5', () => {
    assert.strictEqual(P.rowsOf(undefined), 5);
    assert.strictEqual(P.rowsOf(12), 12);
    assert.strictEqual(P.rowsOf(1), 1);
    assert.strictEqual(P.rowsOf(50), 50);
    for (const bad of [0, -3, 51, 2.5, '12', null, NaN]) assert.strictEqual(P.rowsOf(bad), 5);
});
t('Pocket.gaStrip: the newest go-around of the last 30 minutes', () => {
    const g = (t, flight) => ({ t, flight, rwy: '16', hex: '86804e', outcome: { status: 'pending' } });
    assert.strictEqual(P.gaStrip(null, T, 'UTC'), null);
    assert.strictEqual(P.gaStrip({ go_arounds: [g(T - 1801, 'OLD1')] }, T, 'UTC'), null);
    const s = P.gaStrip({ go_arounds: [g(T - 1200, 'SKY508'), g(T - 60, 'ANA240'), g(T - 4000, 'OLD1')] }, T, 'UTC');
    assert.ok(s.title.startsWith('GO-AROUND  ') && s.title.includes('ANA240'), s.title);
    assert.strictEqual(s.more, 1);
    assert.strictEqual(typeof s.outcome, 'string');
});
t('Pocket.staleOf: older than the limit (180 s by default) is stale; no now yet is too', () => {
    assert.deepStrictEqual(P.staleOf(T, T - 30), { stale: false, age: 30 });
    assert.deepStrictEqual(P.staleOf(T, T - 180), { stale: false, age: 180 });
    assert.deepStrictEqual(P.staleOf(T, T - 181), { stale: true, age: 181 });
    assert.deepStrictEqual(P.staleOf(T, T - 31, 30), { stale: true, age: 31 });
    assert.deepStrictEqual(P.staleOf(T, T + 5), { stale: false, age: 0 });   // a clock a little ahead
    assert.deepStrictEqual(P.staleOf(T, T - 0.6), { stale: false, age: 1 });
    assert.deepStrictEqual(P.staleOf(T, null), { stale: true, age: null });
    assert.deepStrictEqual(P.staleOf(T, undefined), { stale: true, age: null });
});
t('Pocket.ageText: seconds, then minutes, then hours', () => {
    assert.strictEqual(P.ageText(45), '45s');
    assert.strictEqual(P.ageText(119), '119s');
    assert.strictEqual(P.ageText(240), '4m');
    assert.strictEqual(P.ageText(7199), '119m');
    assert.strictEqual(P.ageText(7200), '2h');
    assert.strictEqual(P.ageText(null), '');
});
t('Pocket.wxRows: the header blocks for METAR and TAF', () => {
    const now = new Date(Date.UTC(2026, 11, 11, 10, 21));
    const r = P.wxRows('RJFF 111000Z 32004KT 250V360 9999 FEW025 14/06 Q1026', 'TAF RJFF 110505Z 1106/1212 33009KT 9999 FEW020 BECMG 1113/1115 14005KT', now);
    assert.deepStrictEqual(r.metar.map(b => b.k), ['', 'WIND', 'VIS', 'SKY', 'T/D', 'QNH']);
    assert.ok(r.metar[0].v.startsWith('1000Z'), r.metar[0].v);
    assert.deepStrictEqual(r.taf.map(b => b.k), ['', 'VALID', 'WND', 'NEXT']);
    assert.deepStrictEqual(P.wxRows(null, null, now), { metar: [], taf: [] });
});
t('Catch.reasonsText / reasonsTitle: the reasons, a TYPO with what was meant', () => {
    assert.strictEqual(N.reasonsText(['MIL', 'CALLSIGN']), 'MIL · CALLSIGN');
    assert.strictEqual(N.reasonsText(['TYPO'], 'ANA1142'), 'TYPO → ANA1142');
    assert.strictEqual(N.reasonsText(['TYPO']), 'TYPO');
    assert.strictEqual(N.reasonsText(null), '');
    assert.strictEqual(N.reasonsTitle(['HELI']), 'a helicopter (ADS-B category A7)');
});
t('Catch.infoOf / isNow: the aircraft heard now, caught or not', () => {
    const doc = { aircraft: { '87cc0a': { r: '07-3604', t: 'B762', reasons: ['MIL'] }, '8681b7': { r: 'JA73NR', t: 'B738' } } };
    assert.deepStrictEqual(N.infoOf(doc, '87CC0A'), { r: '07-3604', t: 'B762', reasons: ['MIL'] });
    assert.strictEqual(N.isNow(doc, '87cc0a'), true);
    assert.strictEqual(N.isNow(doc, '8681b7'), false);
    assert.strictEqual(N.infoOf(doc, 'abcdef'), null);
    assert.strictEqual(N.infoOf(null, '87cc0a'), null);
});
t('Catch.newlyCaught / chimes: what is new since the last read, and whether it chimes', () => {
    const gal = { hex: '87cc0a', reasons: ['MIL', 'CALLSIGN'] }, pj = { hex: '780abc', reasons: ['CALLSIGN'] };
    const before = { caught: [pj] }, now = { chime: ['MIL'], caught: [gal, pj] };
    assert.deepStrictEqual(N.newlyCaught(null, now), []);              // the first read learns only
    assert.deepStrictEqual(N.newlyCaught(before, now), [gal]);
    assert.deepStrictEqual(N.newlyCaught(now, now), []);               // caught again: not new
    assert.strictEqual(N.chimes([gal], now), true);
    assert.strictEqual(N.chimes([pj], now), false);                    // CALLSIGN alone: listed, no chime
    assert.strictEqual(N.chimes([pj], { chime: ['CALLSIGN'] }), true);
    assert.strictEqual(N.chimes([gal], { chime: [] }), false);         // [] = never
    assert.strictEqual(N.chimes([gal], {}), true);                     // an older catch.json: MIL
});
t('Catch.shown / pruned: rows put away (×), back once caught again', () => {
    const gal = { hex: '87cc0a', t1: 1000 }, pj = { hex: '780abc', t1: 2000 }, jp = { hex: '87c003', t1: 3000 };
    const list = [jp, pj, gal];
    assert.deepStrictEqual(N.shown(list, {}), list);
    assert.deepStrictEqual(N.shown(list, { '780abc': 2000 }), [jp, gal]);        // put away
    assert.deepStrictEqual(N.shown(list, { '780abc': 1500 }), list);             // caught again since
    assert.deepStrictEqual(N.shown(list, null), list);
    assert.deepStrictEqual(N.pruned({ '780abc': 2000, '87cc0a': 900, 'aaaaaa': 5 }, list), { '780abc': 2000 });
    assert.deepStrictEqual(N.pruned({}, list), {});
});

t('Catch.cameBack / goneOf: a row put away rings again only after a read without it', () => {
    const hex = '87cd1b';
    const heard = { aircraft: { [hex]: { reasons: ['MIL'] } } }, quiet = { aircraft: {} };
    const row = t1 => [{ hex, t1, reasons: ['MIL'] }];
    // put away after it landed (not heard): gone at the next read, back when heard again
    let hidden = { [hex]: 1000 }, gone = new Set();
    assert.deepStrictEqual(N.cameBack(hidden, gone, row(1000)), []);
    gone = N.goneOf(hidden, gone, row(1000), quiet);
    assert.ok(gone.has(hex));
    assert.deepStrictEqual(N.cameBack(hidden, gone, row(2000)), row(2000));     // the departure
    assert.strictEqual(N.goneOf(hidden, gone, row(2000), heard).size, 0);      // back: forgotten
    // put away while still heard: t1 moves every minute, which is not coming back
    hidden = { [hex]: 1000 }; gone = new Set();
    gone = N.goneOf(hidden, gone, row(1000), heard);
    assert.strictEqual(gone.size, 0);
    assert.deepStrictEqual(N.cameBack(hidden, gone, row(1060)), []);
    // gone once stays gone until it comes back; rows not put away are never gone
    hidden = { [hex]: 1000 }; gone = new Set([hex]);
    assert.ok(N.goneOf(hidden, gone, row(1000), heard).has(hex));
    assert.strictEqual(N.goneOf({}, new Set(), row(1000), quiet).size, 0);
});

t('Catch.watchParse / watchMatch: flights and registrations typed in', () => {
    assert.deepStrictEqual(N.watchParse(' ana1217, JA85AN  hs-vze ana1217 x/1 '),
        { keys: ['ANA1217', 'JA85AN', 'HS-VZE'], bad: ['x/1'] });
    assert.deepStrictEqual(N.watchParse('-  ---'), { keys: [], bad: ['-', '---'] });
    assert.deepStrictEqual(N.watchParse('ABCDEFGHIJK'), { keys: [], bad: ['ABCDEFGHIJK'] });   // 11: too long
    const ac = { hex: '885b45', flight: 'TVJ810  ' };
    assert.strictEqual(N.watchMatch('TVJ810', ac, null), true);         // the callsign, padded
    assert.strictEqual(N.watchMatch('TVJ81', ac, null), false);         // exactly, not a beginning
    assert.strictEqual(N.watchMatch('HSVZE', ac, 'HS-VZE'), true);      // hyphens ignored
    assert.strictEqual(N.watchMatch('hs-vze', ac, 'HS-VZE'), true);
    assert.strictEqual(N.watchMatch('HS-VZE', ac, null), false);        // no registration known
    assert.strictEqual(N.watchMatch('', ac, null), false);
});

t('Catch.watcher: found once, followed, no longer heard, limits', () => {
    const found = [];
    let changes = 0;
    const w = N.watcher({ onFound: e => found.push(e.key), onChange: () => { changes++; } });
    assert.deepStrictEqual(w.add('ANA1217, JA85AN, ana1217'), { added: ['ANA1217', 'JA85AN'], bad: [], full: false });
    assert.deepStrictEqual(w.add('ja-85an').added, []);                 // the same registration
    const a = { hex: '86e4d1', flight: 'ANA1217 ' }, b = { hex: '84a1f0', flight: 'ANA268', r: 'JA85AN', t: 'B738' };
    const regOf = ac => ac.r || null;
    w.update([b], regOf);
    assert.deepStrictEqual(found, ['JA85AN']);
    assert.deepStrictEqual(w.hit('84a1f0'), ['JA85AN']);
    assert.deepStrictEqual(w.hit('86e4d1'), []);
    w.update([a, b], regOf);
    assert.deepStrictEqual(found, ['JA85AN', 'ANA1217']);
    w.update([], regOf);                                                 // gone
    const e = w.entries().find(x => x.key === 'JA85AN');
    assert.strictEqual(e.ac, null);
    assert.strictEqual(e.found, true);
    assert.strictEqual(e.reg, 'JA85AN');                                 // what it was, kept
    w.update([a, b], regOf);                                             // back: no second chime
    assert.deepStrictEqual(found, ['JA85AN', 'ANA1217']);
    const n = changes;
    w.update([a, b], regOf);                                             // nothing new: no change
    assert.strictEqual(changes, n);
    w.remove('ANA1217');
    assert.deepStrictEqual(w.entries().map(x => x.key), ['JA85AN']);
    assert.deepStrictEqual(w.hit('86e4d1'), []);
    const many = N.watcher();
    const r = many.add('A1 A2 A3 A4 A5 A6 A7 A8 A9 A10 A11');
    assert.strictEqual(r.added.length, N.WATCH_MAX);
    assert.strictEqual(r.full, true);
});

t('Catch.rowsOf: time span, callsign or hex, type, why, caught now', () => {
    const t0 = Date.UTC(2026, 11, 21, 6, 33) / 1000;
    const doc = {
        aircraft: { '87cc0a': { reasons: ['MIL', 'CALLSIGN'] } },
        caught: [
            { hex: '87cc0a', t0, t1: t0 + 3480, flight: 'GALOP62', reg: '07-3604', type: 'B762', reasons: ['MIL', 'CALLSIGN'] },
            { hex: 'cccccc', t0, t1: t0, reasons: ['TYPO'], fix: 'ANA1142' },
        ],
    };
    const r = N.rowsOf(doc, 'UTC');
    assert.deepStrictEqual(r.map(x => [x.time, x.callsign, x.type, x.why, x.now]), [
        ['06:33–07:31', 'GALOP62', 'B762', 'MIL · CALLSIGN', true],
        ['06:33', 'CCCCCC', '----', 'TYPO → ANA1142', false],
    ]);
    assert.ok(r[0].title.includes('07-3604') && r[0].title.includes('87CC0A'), r[0].title);
    assert.deepStrictEqual(N.rowsOf(null, 'UTC'), []);
});
t('runwayNew: rings when the runways in use change, as the change begins and ends', () => {
    const use = (arr, dep) => S.runwaysInUse({ now: 0, runways: { arr, dep } });
    let n = S.runwayNew(null, use(['16'], ['16']));
    assert.deepStrictEqual(n, { ring: false, ends: ['16'] });          // the first read
    n = S.runwayNew(n.ends, use(['16'], ['16']));
    assert.strictEqual(n.ring, false);
    n = S.runwayNew(n.ends, use(['16'], ['34']));                       // 34 comes into use
    assert.strictEqual(n.ring, true);
    assert.deepStrictEqual([...n.ends].sort(), ['16', '34']);
    assert.strictEqual(S.runwayNew(n.ends, use(['34'], ['34'])).ring, true);    // the change ends on 34
    assert.strictEqual(S.runwayNew(n.ends, use(['16'], ['16'])).ring, true);    // or back on 16
    assert.strictEqual(S.runwayNew(n.ends, use(['34'], ['16'])).ring, false);   // the same two ends
    n = S.runwayNew(['34'], use(['34'], ['16']));                       // 34 -> 34 · 16
    assert.strictEqual(n.ring, true);
    // a quiet hour keeps what was in use; the same runway after it rings nothing
    const quiet = S.runwayNew(['16'], null);
    assert.deepStrictEqual(quiet, { ring: false, ends: ['16'] });
    assert.strictEqual(S.runwayNew(quiet.ends, use(['16'], [])).ring, false);
    assert.strictEqual(S.runwayNew(quiet.ends, use([], ['34'])).ring, true);
    // two runways: one more in use rings, and so does one fewer
    assert.strictEqual(S.runwayNew(['34L', '34R'], use(['34L', '34R'], ['05', '34R'])).ring, true);
    assert.strictEqual(S.runwayNew(['34L', '34R', '05'], use(['34L'], ['05'])).ring, true);
});

if (failed) {
    console.log(`${failed} failed`);
    process.exit(1);
}
console.log('all passed');
