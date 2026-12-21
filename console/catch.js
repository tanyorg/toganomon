// toganomon console: CATCH 🕸️, aircraft out of the ordinary, from
// catch.json (toganomon.py update_catch: why each one is caught, and the
// registration and type of every aircraft heard now). No positions.
//
//   const catcher = Catch.create({
//       url: '/toganomon/catch.json', // read every pollMs (30000)
//       onChange(doc) {},             // each read (doc: catch.json, null on an error)
//       onNew(list, chime) {},        // aircraft newly caught since the last good read
//                                     // (never on the first: what was caught before the
//                                     // page opened); chime: one of them is caught for a
//                                     // reason in catch.json's "chime" (default MIL)
//   });
//   catcher.get(hex)    // the aircraft heard now: { r, t, reasons, fix } (what there is) or null
//   catcher.caught()    // the aircraft caught in the last 24 hours, newest first
//   catcher.count()     // how many
//
//   Catch.mount(element, {
//       catcher,                      // Catch.create's
//       timeZone: 'Asia/Tokyo',       // the times (default: the browser's)
//       onPick(c) {},                 // a row of an aircraft caught now was clicked
//   });
//   -> { render() }
//
// The reasons (toganomon.py): MIL (the aircraft database flags it as
// military), HELI (ADS-B category A7, rotorcraft), TYPO (a callsign that
// looks mistyped: what it was probably meant to be after the arrow),
// CALLSIGN (not an airline's callsign).
// Everything but create() and mount() is DOM-free (tests/console_test.js):
// newlyCaught(before, doc) and chimes(list, doc) are onNew's.
// Sounding is the page's: GoAroundView.chime(ctx, 'catch') (web/goaround.js).
(function (root) {
    'use strict';

    const REASON_TITLE = {
        MIL: 'military (the aircraft database)',
        HELI: 'a helicopter (ADS-B category A7)',
        TYPO: 'the callsign looks mistyped',
        CALLSIGN: 'not an airline callsign',
    };

    // "MIL · CALLSIGN", "TYPO → ANA1142"
    function reasonsText(reasons, fix) {
        return (Array.isArray(reasons) ? reasons : [])
            .map(r => (r === 'TYPO' && fix ? `TYPO → ${fix}` : String(r))).join(' · ');
    }

    // the reasons spelt out, for a title
    function reasonsTitle(reasons) {
        return (Array.isArray(reasons) ? reasons : []).map(r => REASON_TITLE[r] || r).join('; ');
    }

    // the entry of the aircraft heard now, or null
    function infoOf(doc, hex) {
        if (!doc || !doc.aircraft || typeof hex !== 'string') return null;
        return doc.aircraft[hex.toLowerCase()] || null;
    }

    // true while the aircraft is caught now
    function isNow(doc, hex) {
        const e = infoOf(doc, hex);
        return !!(e && Array.isArray(e.reasons) && e.reasons.length);
    }

    function hhmm(t, timeZone) {
        return root.Clock ? root.Clock.format(new Date(t * 1000), timeZone) : new Date(t * 1000).toISOString().slice(11, 16);
    }

    // what a list row shows: time (first caught, "–" the last when later),
    // callsign (the hex without one), type, why; now: caught now
    function rowsOf(doc, timeZone) {
        const list = doc && Array.isArray(doc.caught) ? doc.caught : [];
        return list.map(c => {
            const from = hhmm(c.t0, timeZone), to = hhmm(c.t1, timeZone);
            return {
                c,
                time: from === to ? from : `${from}–${to}`,
                callsign: c.flight || String(c.hex || '').toUpperCase(),
                type: c.type || '----',
                why: reasonsText(c.reasons, c.fix),
                title: reasonsTitle(c.reasons) + (c.reg ? ` · ${c.reg}` : '') + ` · ${String(c.hex || '').toUpperCase()}`,
                now: isNow(doc, c.hex),
            };
        });
    }

    const CHIME_DEFAULT = ['MIL'];
    const caughtOf = d => (d && Array.isArray(d.caught) ? d.caught : []);
    // the entries of doc's caught whose aircraft was not in before's ([] with no before:
    // the first read only learns what is there)
    function newlyCaught(before, doc) {
        if (!before) return [];
        const was = new Set(caughtOf(before).map(c => c.hex));
        return caughtOf(doc).filter(c => c && !was.has(c.hex));
    }
    // one of the list is caught for a reason the doc chimes for (its "chime", else MIL)
    function chimes(list, doc) {
        const want = doc && Array.isArray(doc.chime) ? doc.chime : CHIME_DEFAULT;
        return (list || []).some(c => Array.isArray(c.reasons) && c.reasons.some(r => want.includes(r)));
    }

    function create(options) {
        const o = Object.assign({ url: '/toganomon/catch.json', pollMs: 30000 }, options || {});
        let doc = null, good = null, timer = null;
        async function refresh() {
            try {
                const res = await fetch(o.url, { cache: 'no-store' });
                if (!res.ok) throw new Error(res.status);
                doc = await res.json();
            } catch (e) {
                doc = null;
            }
            if (o.onChange) { try { o.onChange(doc); } catch (e) { /* the page's */ } }
            if (!doc) return;           // the last good read stays what is new is told against
            const fresh = newlyCaught(good, doc);
            good = doc;
            if (fresh.length && o.onNew) { try { o.onNew(fresh, chimes(fresh, doc)); } catch (e) { /* the page's */ } }
        }
        refresh();
        if (o.pollMs > 0) timer = setInterval(refresh, o.pollMs);
        return {
            refresh,
            stop() { if (timer) clearInterval(timer); timer = null; },
            doc: () => doc,
            get: hex => infoOf(doc, hex),
            caught: () => (doc && Array.isArray(doc.caught) ? doc.caught : []),
            count: () => (doc && Array.isArray(doc.caught) ? doc.caught.length : 0),
        };
    }

    function mount(el, options) {
        const o = Object.assign({ timeZone: root.Clock ? root.Clock.browserZone() : 'UTC' }, options || {});
        el.classList.add('catch-view');
        const table = document.createElement('table');
        table.className = 'catch-table';
        table.innerHTML = '<thead><tr><th>Time</th><th>Callsign</th><th>Type</th><th>Why</th></tr></thead>';
        const tbody = document.createElement('tbody');
        table.append(tbody);
        el.append(table);

        function td(text, className) {
            const x = document.createElement('td');
            if (className) x.className = className;
            x.textContent = text;
            return x;
        }

        function render() {
            const doc = o.catcher ? o.catcher.doc() : null;
            if (!doc) {
                const tr = document.createElement('tr');
                const x = td('Awaiting data…', 'catch-msg');
                x.colSpan = 4;
                tr.append(x);
                tbody.replaceChildren(tr);
                return;
            }
            const rows = rowsOf(doc, o.timeZone);
            if (!rows.length) {
                const tr = document.createElement('tr');
                const x = td('Nothing caught in the last 24 hours', 'catch-msg');
                x.colSpan = 4;
                tr.append(x);
                tbody.replaceChildren(tr);
                return;
            }
            tbody.replaceChildren(...rows.map(r => {
                const tr = document.createElement('tr');
                tr.title = r.title + (r.now ? '' : ' · no longer caught');
                tr.classList.add(r.now ? 'catch-now' : 'catch-gone');
                tr.append(td(r.time, 'catch-time'), td(r.callsign, 'catch-cs'), td(r.type), td(r.why, 'catch-why'));
                if (r.now && o.onPick) tr.addEventListener('click', () => o.onPick(r.c));
                return tr;
            }));
        }
        render();
        return { render };
    }

    const Catch = { create, mount, reasonsText, reasonsTitle, infoOf, isNow, rowsOf, newlyCaught, chimes, REASON_TITLE };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Catch;
        return;
    }
    root.Catch = Catch;
})(typeof window !== 'undefined' ? window : globalThis);
