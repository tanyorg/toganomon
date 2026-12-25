#!/usr/bin/env node
// Tests for the DOM-free parts of web/goaround.js. Run: node tests/web_test.js
// TZ is irrelevant: every time is formatted with an explicit zone.
'use strict';
const assert = require('assert');
const path = require('path');
const v = require(path.join(__dirname, '..', 'web', 'goaround.js'));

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

// 2026-11-13 04:02:52Z = 13:02:52 JST
const T = Date.UTC(2026, 10, 13, 4, 2, 52) / 1000;
const JST = 'Asia/Tokyo';
const base = {
    id: '789288-1', t: T, arr_t: T - 65, hex: '789288', flight: 'HGB308', rwy: '34', climb_after_s: 65,
    wind: null, wind_rwy: null, outcome: { status: 'pending' }, track: [], track_from: T - 365,
};
const RJFF = { icao: 'RJFF', arp: [33.585, 130.451],
    runways: [{ ends: ['16', '34'], true_track: 157, center: [33.585, 130.451], length_m: 2800 }] };

t('gaFromHash', () => {
    assert.strictEqual(v.gaFromHash('#ga=abc123-1000'), 'abc123-1000');
    assert.strictEqual(v.gaFromHash('#ga=%7E0a0b0c-5'), '~0a0b0c-5');
    assert.strictEqual(v.gaFromHash('ga=abc123-1'), 'abc123-1');
    for (const h of ['', '#', '#ga=', '#x=1', '#ga=a&b=1', '#ga=%E0%A4%A', null]) assert.strictEqual(v.gaFromHash(h), null, String(h));
});

t('findGa: the id, else the same aircraft within 60 s of its time', () => {
    const items = [
        { id: 'abc123-1000', hex: 'abc123', t: 1000.96 },
        { id: 'abc123-1100', hex: 'abc123', t: 1100.2 },
        { id: 'def456-1001', hex: 'def456', t: 1001.4 },
        { id: '~0a0b0c-5000', hex: '~0a0b0c', t: 5000 },
    ];
    assert.strictEqual(v.findGa(items, 'abc123-1100').t, 1100.2);
    assert.strictEqual(v.findGa(items, 'abc123-1001').id, 'abc123-1000');   // rounded t, a second off
    assert.strictEqual(v.findGa(items, 'ABC123-1060').id, 'abc123-1100');   // the nearest
    assert.strictEqual(v.findGa(items, '~0A0B0C-5030').id, '~0a0b0c-5000');
    assert.strictEqual(v.findGa(items, 'abc123-1200'), null);               // 99.8 s: too far
    assert.strictEqual(v.findGa(items, 'zzz-1000'), null);
    assert.strictEqual(v.findGa(items, 'abc123'), null);
    assert.strictEqual(v.findGa(null, 'abc123-1000'), null);
    assert.strictEqual(v.findGa(items, 42), null);
});

t('title: date, time, callsign, runway in the given zone', () => {
    assert.strictEqual(v.title(base, JST), '11/13 13:02  HGB308  RWY34  OVER RWY');
    assert.strictEqual(v.title(base, 'UTC'), '11/13 04:02  HGB308  RWY34  OVER RWY');
    assert.strictEqual(v.title({ ...base, flight: null }, JST), '11/13 13:02  ???  RWY34  OVER RWY');
});

t('title: registration and the same airframe\'s 2nd go-around', () => {
    assert.strictEqual(v.title({ ...base, reg: 'JA136A', nth: 1 }, JST), '11/13 13:02  HGB308  JA136A  RWY34  OVER RWY');
    assert.strictEqual(v.title({ ...base, reg: 'JA136A', nth: 2 }, JST), '11/13 13:02  HGB308  JA136A  RWY34  OVER RWY  2ND');
    assert.strictEqual(v.title({ ...base, reg: null, nth: 3 }, JST), '11/13 13:02  HGB308  RWY34  OVER RWY  3RD');
    assert.deepStrictEqual([1, 2, 3, 4, 11, 12, 13, 21, 22].map(v.ordinal),
        ['1ST', '2ND', '3RD', '4TH', '11TH', '12TH', '13TH', '21ST', '22ND']);
});

t('title: OVER RWY through the gate, ON FINAL above it', () => {
    assert.strictEqual(v.whereText(base), 'OVER RWY');
    assert.strictEqual(v.whereText({ ...base, missed: { low_ft: 1031, km: 6.7 } }), 'ON FINAL');
    assert.strictEqual(v.title({ ...base, reg: 'JA738A', missed: { low_ft: 1031, km: 6.7 } }, JST),
        '11/13 13:02  HGB308  JA738A  RWY34  ON FINAL');
});

t('climbText', () => {
    assert.strictEqual(v.climbText(base), 'CLIMB AFTER 65 s');
    assert.strictEqual(v.climbText({ ...base, climb_after_s: null }), '');
    // missed.km is from the runway's centre; KM OUT is from the threshold
    const missed = { ...base, climb_after_s: 20, missed: { low_ft: 1050, km: 7.5 } };
    assert.strictEqual(v.climbText(missed), '6.0 KM OUT · LOWEST 1050 FT');     // no airport: 1.5 km
    const airport = { runways: [{ ends: ['16', '34'], true_track: 157, length_m: 2800 }] };
    assert.strictEqual(v.climbText({ ...missed, missed: { low_ft: 1111, km: 7.9 } }, airport), '6.5 KM OUT · LOWEST 1111 FT');
    assert.strictEqual(v.climbText({ ...missed, missed: { low_ft: 300, km: 1.0 } }, airport), '0.0 KM OUT · LOWEST 300 FT');
    assert.strictEqual(v.infoLines(missed, JST, airport)[1], '6.1 KM OUT · LOWEST 1050 FT');
});

t('outcomeText: every status', () => {
    assert.strictEqual(v.outcomeText({ ...base, outcome: { status: 'landed', t: T + 460, rwy: '34' } }, JST),
        'LANDED 13:10 (+8 min, RWY34)');
    assert.strictEqual(v.outcomeText({ ...base, outcome: { status: 'again', t: T + 600, rwy: '34' } }, JST),
        'GO-AROUND AGAIN 13:12 (+10 min)');
    assert.strictEqual(v.outcomeText({ ...base, outcome: { status: 'not_landed' } }, JST), 'NOT LANDED (DIVERTED?)');
    assert.strictEqual(v.outcomeText({ ...base, outcome: { status: 'unknown' } }, JST), 'OUTCOME UNKNOWN');
    assert.strictEqual(v.outcomeText(base, JST), 'PENDING');
});

t('windText: gusts, head/tail and cross components', () => {
    assert.strictEqual(v.windText(base), 'WIND ---');
    assert.strictEqual(v.windText({ ...base, wind: { dir: 330, spd: 18, gust: 28, unit: 'kt' },
        wind_rwy: { head: 18, cross: 1, from: 'L' } }), 'WIND 330/18G28KT · HW 18 · XW 1L');
    assert.strictEqual(v.windText({ ...base, wind: { dir: 160, spd: 6, gust: null, unit: 'kt' },
        wind_rwy: { head: -6, cross: 0, from: null } }), 'WIND 160/6KT · TW 6 · XW 0');
    assert.strictEqual(v.windText({ ...base, wind: { dir: null, spd: 2, gust: null, unit: 'kt' }, wind_rwy: null }),
        'WIND VRB/2KT');
    assert.strictEqual(v.windText({ ...base, wind: { dir: 50, spd: 5, gust: null, unit: 'm/s' }, wind_rwy: null }),
        'WIND 050/5MPS');
});

t('infoLines: title first, empty parts dropped', () => {
    assert.deepStrictEqual(v.infoLines(base, JST), ['11/13 13:02  HGB308  RWY34  OVER RWY', 'CLIMB AFTER 65 s', 'PENDING', 'WIND ---']);
    assert.deepStrictEqual(v.infoLines({ ...base, climb_after_s: null }, JST), ['11/13 13:02  HGB308  RWY34  OVER RWY', 'PENDING', 'WIND ---']);
    assert.deepStrictEqual(v.infoLines({ ...base, type: 'A21N' }, JST).slice(0, 2), ['11/13 13:02  HGB308  RWY34  OVER RWY', 'TYPE A21N']);
});

t('runwayOf: from the airport block, with fallbacks', () => {
    assert.deepStrictEqual(v.runwayOf(RJFF, '34'), { ends: ['16', '34'], trueTrack: 157, halfKm: 1.4 });
    assert.deepStrictEqual(v.runwayOf(null, '09'), { ends: ['09', ''], trueTrack: 0, halfKm: 1.5 });
    assert.strictEqual(v.runwayOf({ runways: [{ ends: ['16', '34'], true_track: 157 }] }, '16').halfKm, 1.5);
});

t('trackGeometry: north up, split at the go-around, runway ends named', () => {
    // along is towards 157 deg (south-south-east); runway 16's threshold is the north end
    const g = { ...base, track: [[310, -3, 0, 900], [340, 1, 0, 100], [365, 2, 0, 300], [400, 3, 0, 800]] };
    const geo = v.trackGeometry(g, RJFF);
    const [n, s] = geo.ends;
    assert.deepStrictEqual([n.name, s.name], ['16', '34']);
    assert.ok(n.at[1] < s.at[1], '16 (north end) is above');
    assert.ok(geo.start[1] < geo.end[1], 'flew from north to south');
    assert.strictEqual(geo.before.split('L').length, 3);       // 3 points up to the go-around
    assert.strictEqual(geo.after.split('L').length, 2);        // joint point + 1
    assert.strictEqual(geo.after.split(' L')[0], `M${geo.turn[0].toFixed(2)} ${geo.turn[1].toFixed(2)}`);
    assert.strictEqual(geo.beforeGaps + geo.afterGaps, '', 'gaps of 60 s or less are solid');
    const [x, y, w, h] = geo.viewBox.split(' ').map(Number);
    for (const p of [geo.start, geo.end, n.at, s.at]) {
        assert.ok(p[0] >= x && p[0] <= x + w && p[1] >= y && p[1] <= y + h, 'inside the viewBox');
    }
});

t('trackGeometry: the runway names stay inside the figure', () => {
    // shaped like SKY508 2026-11-25: in from the north to RWY16, the whole track
    // west of the runway, so the 34 end is the east edge of the figure
    const g = { ...base, rwy: '16', track: [[0, -25, 5, 6000], [200, -6, 0.5, 1500], [365, -1, 0, 400],
                                            [500, -4, 14, 3000], [700, -18, 22, 4000], [900, -24, 8, 3000]] };
    const geo = v.trackGeometry(g, RJFF);
    const [x, y, w, h] = geo.viewBox.split(' ').map(Number);
    assert.ok(Math.abs(geo.scale - Math.max(w, h)) < 0.02, "scale is the viewBox size");
    const sw = geo.scale / 160, fs = sw * 9;
    for (const e of geo.ends) {
        const right = e.at[0] + sw * 4 + e.name.length * 0.6 * fs;
        assert.ok(right <= x + w, `${e.name}: right edge inside (${right.toFixed(2)} <= ${(x + w).toFixed(2)})`);
        assert.ok(e.at[1] - 0.8 * fs >= y, `${e.name}: top inside`);
    }
});

t('trackGeometry: a gap of more than 60 s is dashed, not solid', () => {
    // TWB235 2026-11-19: nothing received for 555 s on the downwind (along 22 km,
    // cross 12 km) until it was on the RWY34 final
    const g = { ...base, track: [[0, -3, 0, 900], [365, 2, 0, 300], [380, 22.37, 12.38, 4925],
                                 [935, 19.81, -2.31, 3325], [950, 18.62, -2.17, 3100]] };
    const geo = v.trackGeometry(g, RJFF);
    assert.ok(!geo.before.includes('L'), '365 s apart: no solid line');
    assert.strictEqual(geo.beforeGaps, geo.before.replace(' M', ' L'), 'the approach gap is dashed');
    assert.strictEqual((geo.after.match(/M/g) || []).length, 2, 'the solid line breaks at the gap');
    assert.strictEqual((geo.afterGaps.match(/M/g) || []).length, 1, 'one dashed segment after the go-around');
    assert.ok(geo.afterGaps.endsWith(geo.after.split('M')[2].trim().split(' L')[0]), 'dashed up to where reception resumed');
    assert.deepStrictEqual(geo.turn, v.trackGeometry({ ...g, track: g.track.slice(0, 2) }, RJFF).end, 'the go-around point is unchanged');
});

t('trackGeometry: another runway direction (09/27: east-west)', () => {
    const ap = { runways: [{ ends: ['09', '27'], true_track: 90, length_m: 2000 }] };
    const geo = v.trackGeometry({ ...base, rwy: '27', track: [[0, 2, 0, 500]] }, ap);
    const [w, e] = geo.ends;
    assert.deepStrictEqual([w.name, e.name], ['09', '27']);
    assert.ok(w.at[0] < e.at[0], '09 threshold is the west end');
    assert.ok(Math.abs(w.at[1]) < 1e-9 && Math.abs(geo.start[0] - 2) < 1e-9, 'along = east');
});

t('trackGeometry: a track not yet past the go-around has no go-around point', () => {
    // trace_full not rewritten yet: the track ends on the approach (gaAt = 365 s)
    const geo = v.trackGeometry({ ...base, track: [[0, -9, 0, 3000], [300, -2, 0, 800]] }, RJFF);
    assert.strictEqual(geo.after, '');
    assert.strictEqual(geo.turn, null);
    const last = v.trackGeometry({ ...base, track: [[300, -2, 0, 800]] }, RJFF).start;
    assert.deepStrictEqual(geo.end, last, 'the end of the track is drawn as the end');
});

t('trackGeometry: empty track still draws the runway', () => {
    const geo = v.trackGeometry(base, RJFF);
    assert.strictEqual(geo.before, '');
    assert.strictEqual(geo.after, '');
    assert.strictEqual(geo.start, null);
    assert.ok(geo.runway.startsWith('M'));
});

t('openIds: first time only the newest is open', () => {
    const items = [{ id: 'c' }, { id: 'b' }, { id: 'a' }];
    assert.deepStrictEqual(v.openIds(items, null), { open: ['c'], seen: ['c', 'b', 'a'] });
    assert.deepStrictEqual(v.openIds([], null), { open: [], seen: [] });
});

t('openIds: keeps what was open, opens new ones, drops vanished ids', () => {
    const items = [{ id: 'd' }, { id: 'c' }, { id: 'b' }, { id: 'a' }];
    const saved = { open: ['b', 'a', 'x'], seen: ['c', 'b', 'a', 'x'] };
    assert.deepStrictEqual(v.openIds(items, saved), { open: ['d', 'b', 'a'], seen: ['d', 'c', 'b', 'a'] });
});

t('openIds: everything closed stays closed until a new one comes', () => {
    const items = [{ id: 'b' }, { id: 'a' }];
    assert.deepStrictEqual(v.openIds(items, { open: [], seen: ['b', 'a'] }).open, []);
    assert.deepStrictEqual(v.openIds([{ id: 'c' }, ...items], { open: [], seen: ['b', 'a'] }).open, ['c']);
    assert.deepStrictEqual(v.openIds(items, { seen: ['b', 'a'] }).open, []);
});

t('plotInset: track to the right of the overlay unless too narrow', () => {
    assert.strictEqual(v.plotInset(340, 150.4), 159);
    assert.strictEqual(v.plotInset(280, 152), 160);
    assert.strictEqual(v.plotInset(279, 152), 0);
});

t('legend and flight link', () => {
    assert.deepStrictEqual(v.legend().map(k => k.label), ['RWY', 'APPROACH', 'AFTER GO-AROUND', 'NOT RECEIVED', 'GO-AROUND', 'END OF TRACK']);
    assert.deepStrictEqual(v.flightAware(base), { href: 'https://www.flightaware.com/live/flight/HGB308', label: 'FLIGHTAWARE ↗' });
    assert.strictEqual(v.flightAware({ ...base, flight: null }), null);
});

t('chime: nothing without a running AudioContext', () => {
    assert.strictEqual(v.chime(), false);
    assert.strictEqual(v.chime({ state: 'suspended' }), false);
    let started = 0;
    const node = () => ({ connect: x => x, start: () => started++, stop() {}, frequency: {},
        gain: { setValueAtTime() {}, linearRampToValueAtTime() {} } });
    const ctx = { state: 'running', currentTime: 0, destination: {}, createOscillator: node, createGain: node };
    assert.strictEqual(v.chime(ctx), true);
    assert.strictEqual(started, 6);                    // GG: --. twice
    started = 0;
    assert.strictEqual(v.chime(ctx, 'catch'), true);
    assert.strictEqual(started, 8);                    // CC: -.-. twice
    started = 0;
    assert.strictEqual(v.chime(ctx, 'runway'), true);
    assert.strictEqual(started, 6);                    // RR: .-. twice
});

t('trackAt: the track up to s, the last segment ended where the aircraft was', () => {
    const g = { ...base, track: [[0, -10, 0, 3000], [10, -8, 0, 2000], [20, -6, 1, 2500]] };
    assert.deepStrictEqual(v.trackAt(g, 15).track, [[0, -10, 0, 3000], [10, -8, 0, 2000], [15, -7, 0.5, 2250]]);
    assert.deepStrictEqual(v.trackAt(g, 10).track, [[0, -10, 0, 3000], [10, -8, 0, 2000]]);
    assert.deepStrictEqual(v.trackAt(g, 99).track, g.track);
    assert.deepStrictEqual(v.trackAt(g, -1).track, []);
    assert.strictEqual(g.track.length, 3);              // the go-around is not changed
    assert.deepStrictEqual(v.trackAt({ ...base, track: undefined }, 5).track, []);
});

t('trackAt: the go-around point only once the stroke gets past it', () => {
    // go-around at 10 s into the track (t - track_from)
    const g = { ...base, t: 1000, track_from: 990, track: [[0, -10, 0, 1500], [10, -8, 0, 1000], [20, -6, 0, 1600]] };
    assert.strictEqual(v.trackGeometry(v.trackAt(g, 8), RJFF).turn, null);
    assert.ok(v.trackGeometry(v.trackAt(g, 15), RJFF).turn);
});

t('groupOf: calendar days in the zone, then months', () => {
    // now: 2026-12-01 09:30 JST = 00:30Z
    const now = Date.UTC(2026, 11, 1, 0, 30) / 1000;
    const at = (y, m, d, h, mi) => Date.UTC(y, m, d, h, mi) / 1000;      // UTC
    assert.strictEqual(v.groupOf(at(2026, 10, 30, 15, 0), now, JST).key, 'today');      // 12/01 00:00 JST
    assert.strictEqual(v.groupOf(at(2026, 10, 30, 14, 59), now, JST).key, 'yesterday'); // 11/30 23:59 JST
    assert.strictEqual(v.groupOf(at(2026, 10, 30, 14, 59), now, 'UTC').key, 'yesterday');
    assert.strictEqual(v.groupOf(at(2026, 10, 29, 3, 0), now, JST).label, '2-7 DAYS AGO');
    assert.strictEqual(v.groupOf(at(2026, 10, 24, 3, 0), now, JST).key, 'd2-7');      // 7 days
    assert.strictEqual(v.groupOf(at(2026, 10, 23, 3, 0), now, JST).key, 'd8-30');     // 8 days
    assert.strictEqual(v.groupOf(at(2026, 10, 1, 3, 0), now, JST).key, 'd8-30');      // 30 days
    const old = v.groupOf(at(2026, 9, 31, 3, 0), now, JST);                            // 31 days
    assert.deepStrictEqual(old, { key: 'm2026-10', label: 'OCT 2026' });
    assert.strictEqual(v.groupOf(at(2025, 11, 31, 16, 0), now, JST).label, 'JAN 2026'); // 2026-01-01 01:00 JST
});

t('groupItems: newest first, consecutive groups, empty ones left out', () => {
    const now = Date.UTC(2026, 11, 1, 0, 30) / 1000;
    const g = (id, daysAgo) => ({ id, t: now - daysAgo * 86400, rwy: '34', outcome: { status: 'landed' } });
    const out = v.groupItems([g('a', 0), g('b', 3), g('c', 5), g('d', 40)], now, JST);
    assert.deepStrictEqual(out.map(x => [x.key, x.items.map(i => i.id).join('')]),
        [['today', 'a'], ['d2-7', 'bc'], ['m2026-10', 'd']]);
    assert.deepStrictEqual(v.groupItems([], now, JST), []);
});

t('groupSummary: count, runways most first, outcomes without zeros', () => {
    const g = (rwy, status) => ({ rwy, outcome: status ? { status } : null });
    assert.strictEqual(v.groupSummary([g('16', 'landed'), g('34', 'landed'), g('16', 'again'), g('16', null)]),
        '4  RWY16 x3 RWY34 x1  LANDED 2 AGAIN 1 PENDING 1');
    assert.strictEqual(v.groupSummary([g('34', 'not_landed')]), '1  RWY34 x1  NOT LANDED 1');
    assert.strictEqual(v.groupSummary([g('34', 'unknown'), g('34', 'landed')]), '2  RWY34 x2  LANDED 1 UNKNOWN 1');
    assert.strictEqual(v.groupSummary([g('16', 'landed'), g('34', 'landed')]), '2  RWY16 x1 RWY34 x1  LANDED 2');
});

t('attachTracks: only that file, only entries without a track', () => {
    const items = [
        { id: 'a', track: null, track_file: 'f1.json' },
        { id: 'b', track: null, track_file: 'f2.json' },
        { id: 'c', track: [[0, 1, 2, 3]], track_file: 'f1.json' },
        { id: 'd', track: null, track_file: 'f1.json' },
    ];
    assert.strictEqual(v.attachTracks(items, 'f1.json', { a: [[1, 2, 3, 4]], c: [[9]], b: [[9]] }), 1);
    assert.deepStrictEqual(items.map(g => g.track && g.track[0][0]), [1, null, 0, null]);
    assert.strictEqual(v.attachTracks(items, 'f1.json', null), 0);
});

t('pendingOf: the go-arounds not settled yet, by hex, the latest of an aircraft', () => {
    const doc = { go_arounds: [
        { id: 'b', t: 200, hex: '851F4E', rwy: '34', outcome: { status: 'pending' } },
        { id: 'a', t: 100, hex: '851f4e', rwy: '34', outcome: { status: 'pending' } },
        { id: 'c', t: 150, hex: '846d80', rwy: '34', outcome: { status: 'landed', t: 160, rwy: '34' } },
        { id: 'd', t: 120, hex: 'abc123', outcome: { status: 'not_landed' } },
        { id: 'e', t: 130, hex: 'def456' },
        { id: 'f', hex: '111111', outcome: { status: 'pending' } },
        null,
    ] };
    const m = v.pendingOf(doc);
    assert.deepStrictEqual([...m.keys()], ['851f4e']);
    assert.strictEqual(m.get('851f4e').id, 'b');
    assert.strictEqual(v.pendingOf(null).size, 0);
    assert.strictEqual(v.pendingOf({}).size, 0);
    assert.strictEqual(v.pendingTitle({ t: 1798185479, rwy: '34' }, 'Asia/Tokyo'), 'GO-AROUND 16:57 RWY34 · PENDING');
    assert.strictEqual(v.pendingTitle({ t: 1798185479 }, 'UTC'), 'GO-AROUND 07:57 · PENDING');
});

t('movementOf: the go-around climb for TRACK 3D, the arrival for a missed approach', () => {
    assert.deepStrictEqual(v.movementOf({ t: 1796269165, hex: 'ABC123', flight: 'ABL453', rwy: '16', missed: false }),
        { hex: 'abc123', kind: 'ga', t: 1796269165, flight: 'ABL453', rwy: '16' });
    assert.deepStrictEqual(v.movementOf({ t: 1, hex: 'abc123', missed: { km: 3 } }),
        { hex: 'abc123', kind: 'missed', t: 1, flight: null, rwy: null });
    assert.strictEqual(v.movementOf({ t: 1, hex: 'xyz' }), null);
    assert.strictEqual(v.movementOf({ hex: 'abc123' }), null);
    assert.strictEqual(v.movementOf(null), null);
});

t('linksFor: fields filled in and encoded, links needing a missing field left out', () => {
    const tpl = [
        { label: 'FA', url: 'https://www.flightaware.com/live/flight/{flight}' },
        { label: 'ADSBX', url: 'https://globe.adsbexchange.com/?icao={hex}&showTrace={date}' },
        { label: 'REG', url: 'https://www.jetphotos.com/registration/{reg}' },
        { label: 'BAD', url: 'javascript:alert(1)' },
        { label: 'ODD', url: 'https://x/{nope}' },
    ];
    const g = { t: 1796269165, flight: 'ABL453 ', hex: 'ABC123', reg: null };
    assert.deepStrictEqual(v.linksFor(g, tpl), [
        { href: 'https://www.flightaware.com/live/flight/ABL453', label: 'FA' },
        { href: 'https://globe.adsbexchange.com/?icao=abc123&showTrace=2026-12-03', label: 'ADSBX' },
    ]);
    assert.strictEqual(v.linksFor({ flight: 'A/B?' }, tpl)[0].href, 'https://www.flightaware.com/live/flight/A%2FB%3F');
    assert.deepStrictEqual(v.linksFor(g, null), []);
});

t('morseTones: initials sent twice, standard spacing (80 ms unit)', () => {
    const r = n => Math.round(n * 1000);
    const ms = code => v.morseTones(code).map(([s, l]) => [r(s), r(l)]);
    // R .-.: 80 on, 80 off, 240 on, 80 off, 80 on; 240 between the two letters
    assert.deepStrictEqual(ms(v.MORSE.runway), [[0, 80], [160, 240], [480, 80], [800, 80], [960, 240], [1280, 80]]);
    const total = code => { const t = v.morseTones(code); const [s, l] = t[t.length - 1]; return r(s + l); };
    assert.strictEqual(total(v.MORSE.runway), 1360);     // RR
    assert.strictEqual(total(v.MORSE.goaround), 1680);   // GG
    assert.strictEqual(total(v.MORSE.catch), 2000);      // CC
    assert.strictEqual(v.morseTones('.', 1).length, 1);
    assert.deepStrictEqual(Object.keys(v.MORSE).sort(), ['catch', 'goaround', 'runway']);
});

if (failed) {
    console.log(`${failed} failed`);
    process.exit(1);
}
console.log('all passed');
