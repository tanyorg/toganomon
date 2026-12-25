// toganomon console: CATCH 🕸️, aircraft out of the ordinary, from
// catch.json (toganomon.py update_catch: why each one is caught, and the
// registration and type of every aircraft heard now). No positions.
//
//   const catcher = Catch.create({
//       url: '/toganomon/catch.json', // read every pollMs (30000)
//       onChange(doc) {},             // each read (doc: catch.json, null on an error)
//       onNew(list, chime) {},        // aircraft newly caught since the last good read
//                                     // (never on the first: what was caught before the
//                                     // page opened), and with hideKey a row put away that
//                                     // is caught again after it was not heard for a read;
//                                     // chime: one of them is caught for a reason in
//                                     // catch.json's "chime" (default MIL)
//   });
//   catcher.get(hex)    // the aircraft heard now: { r, t, reasons, fix } (what there is) or null
//   catcher.caught()    // the aircraft caught in the last 24 hours, newest first
//                       // (with hideKey: less those put away)
//   catcher.count()     // how many
//   catcher.dismiss(hex) // with hideKey: put that row away (× in the list) until it is
//                       // caught again (a later t1); kept in localStorage under hideKey
//                       // (only in this page when there is none)
//
//   Catch.create({ hideKey: 'toganomon.catch.hidden', ... })  // rows may be put away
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
//
// WATCH: flights or registrations the viewer types in (a friend's flight),
// kept only in this page: never stored, gone on a reload.
//
//   const watch = Catch.watcher({
//       onFound(entry) {},            // an entry heard for the first time since it was typed in
//       onChange() {},                // the entries or what they match changed
//   });
//   watch.add('ANA1217, JA85AN')     // -> { added, bad, full }
//   watch.remove('ANA1217')
//   watch.update(list, regOf)        // each aircraft.json read: list = doc.aircraft,
//                                    // regOf(ac) its registration (ac.r, or catch.json's)
//   watch.hit(hex)                   // the entries matching that aircraft now ([] if none)
//   watch.entries()                  // [{ key, ac, reg, found }]: ac the aircraft now or null,
//                                    // found: heard at least once
//   Catch.mountWatch(element, { watch, onPick(ac) {} })  // the input and the entries
//   -> { render() }
//
// A flight matches the callsign exactly, a registration the registration
// with hyphens ignored (HS-VZE = HSVZE); case is ignored.
// Everything but create(), mount() and mountWatch() is DOM-free
// (tests/console_test.js): newlyCaught(before, doc) and chimes(list, doc)
// are onNew's; shown(list, hidden) and pruned(hidden, list) are dismiss's;
// cameBack(hidden, gone, list) and goneOf(hidden, gone, list, doc) tell onNew
// of a row put away that comes back.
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
    // callsign (the hex without one), type, why; now: caught now (only: those of
// doc's caught to show, default all)
    function rowsOf(doc, timeZone, only) {
        const list = Array.isArray(only) ? only : (doc && Array.isArray(doc.caught) ? doc.caught : []);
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

    // ×: rows put away, { hex: its t1 then }; a row is back once caught again (a later t1)
    const own = (o, k) => !!o && Object.prototype.hasOwnProperty.call(o, k);
    function shown(list, hidden) {
        return (list || []).filter(c => !(c && own(hidden, c.hex) && !(c.t1 > hidden[c.hex])));
    }
    // what is still put away: gone from the list (24 hours) or caught again is forgotten
    function pruned(hidden, list) {
        const out = {};
        for (const c of list || []) {
            if (c && own(hidden, c.hex) && !(c.t1 > hidden[c.hex])) out[c.hex] = hidden[c.hex];
        }
        return out;
    }

    // A row put away comes back with a later t1, but toganomon.py moves t1
    // every minute while the aircraft is heard: only one not heard at a read
    // since it was put away (gone, a Set of hexes) has really come back.
    function cameBack(hidden, gone, list) {
        return (list || []).filter(c => c && own(hidden, c.hex) && c.t1 > hidden[c.hex] && gone.has(c.hex));
    }
    // gone after this read: the rows still put away that were not heard at it, or before
    function goneOf(hidden, gone, list, doc) {
        const out = new Set();
        for (const c of list || []) {
            if (!c || !own(hidden, c.hex) || c.t1 > hidden[c.hex]) continue;
            if (gone.has(c.hex) || !isNow(doc, c.hex)) out.add(c.hex);
        }
        return out;
    }

    function create(options) {
        const o = Object.assign({ url: '/toganomon/catch.json', pollMs: 30000 }, options || {});
        let doc = null, good = null, timer = null;
        let hidden = {};
        let gone = new Set();           // rows put away not heard at a read since (cameBack)
        if (o.hideKey) {
            try {
                const v = JSON.parse(root.localStorage.getItem(o.hideKey) || '{}');
                if (v && typeof v === 'object' && !Array.isArray(v)) hidden = v;
            } catch (e) { /* only in this page */ }
        }
        function keep(next) {
            const was = JSON.stringify(hidden);
            hidden = next;
            const now = JSON.stringify(hidden);
            if (o.hideKey && now !== was) { try { root.localStorage.setItem(o.hideKey, now); } catch (e) { /* only in this page */ } }
        }
        const all = () => (doc && Array.isArray(doc.caught) ? doc.caught : []);
        const caught = () => (o.hideKey ? shown(all(), hidden) : all());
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
            let back = [];
            if (o.hideKey) {
                if (good) back = cameBack(hidden, gone, all());
                gone = goneOf(hidden, gone, all(), doc);
                keep(pruned(hidden, all()));
            }
            const fresh = newlyCaught(good, doc).concat(back);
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
            caught,
            count: () => caught().length,
            dismiss(hex) {
                const c = all().find(x => x && x.hex === hex);
                if (!o.hideKey || !c) return;
                keep(Object.assign({}, hidden, { [hex]: c.t1 }));
                if (o.onChange) { try { o.onChange(doc); } catch (e) { /* the page's */ } }
            },
            dismissable: !!o.hideKey,
        };
    }

    // WATCH: what may be typed in, and how much
    const WATCH_MAX = 10;
    const WATCH_RE = /^[A-Z0-9][A-Z0-9-]{0,9}$/;
    const plain = s => String(s || '').trim().toUpperCase().replace(/-/g, '');
    // 'ana1217, JA85AN' -> { keys: ['ANA1217', 'JA85AN'], bad: [] }
    function watchParse(text) {
        const keys = [], bad = [];
        for (const w of String(text || '').split(/[\s,]+/)) {
            if (!w) continue;
            const k = w.toUpperCase();
            if (WATCH_RE.test(k) && plain(k)) { if (!keys.includes(k)) keys.push(k); } else bad.push(w);
        }
        return { keys, bad };
    }
    // the entry is that aircraft: its callsign, or its registration
    function watchMatch(key, ac, reg) {
        const k = plain(key);
        if (!k || !ac) return false;
        return plain(ac.flight) === k || (!!reg && plain(reg) === k);
    }

    function watcher(options) {
        const o = options || {};
        let list = [];                  // [{ key, ac, reg, found }]
        const call = (f, ...a) => { if (f) { try { f(...a); } catch (e) { /* the page's */ } } };
        function add(text) {
            const { keys, bad } = watchParse(text);
            const added = [];
            let full = false;
            for (const k of keys) {
                if (list.some(e => plain(e.key) === plain(k))) continue;
                if (list.length >= WATCH_MAX) { full = true; break; }
                list.push({ key: k, ac: null, reg: null, found: false });
                added.push(k);
            }
            if (added.length) call(o.onChange);
            return { added, bad, full };
        }
        function remove(key) {
            const n = list.length;
            list = list.filter(e => e.key !== key);
            if (list.length !== n) call(o.onChange);
        }
        function update(aircraft, regOf) {
            const acs = Array.isArray(aircraft) ? aircraft : [];
            const fresh = [];
            let changed = false;
            for (const e of list) {
                let hit = null, reg = null;
                for (const ac of acs) {
                    const r = regOf ? regOf(ac) : (ac && ac.r) || null;
                    if (watchMatch(e.key, ac, r)) { hit = ac; reg = r; break; }
                }
                const was = e.ac ? e.ac.hex : null;
                if ((hit ? hit.hex : null) !== was || (hit && reg !== e.reg)) changed = true;
                e.ac = hit;
                e.reg = hit ? reg : e.reg;
                if (hit && !e.found) { e.found = true; fresh.push(e); }
            }
            if (changed || fresh.length) call(o.onChange);
            for (const e of fresh) call(o.onFound, e);
        }
        return {
            add, remove, update,
            hit: hex => list.filter(e => e.ac && hex && e.ac.hex === hex).map(e => e.key),
            entries: () => list.slice(),
        };
    }

    function mount(el, options) {
        const o = Object.assign({ timeZone: root.Clock ? root.Clock.browserZone() : 'UTC' }, options || {});
        el.classList.add('catch-view');
        const table = document.createElement('table');
        table.className = 'catch-table';
        const withX = !!(o.catcher && o.catcher.dismissable);  // a × on each row
        const cols = withX ? 5 : 4;
        table.innerHTML = '<thead><tr><th>Time</th><th>Callsign</th><th>Type</th><th>Why</th>' + (withX ? '<th></th>' : '') + '</tr></thead>';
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
                x.colSpan = cols;
                tr.append(x);
                tbody.replaceChildren(tr);
                return;
            }
            const rows = rowsOf(doc, o.timeZone, o.catcher.caught());
            if (!rows.length) {
                const tr = document.createElement('tr');
                const x = td(Array.isArray(doc.caught) && doc.caught.length ? 'Nothing more: the rest were put away (×)'
                    : 'Nothing caught in the last 24 hours', 'catch-msg');
                x.colSpan = cols;
                tr.append(x);
                tbody.replaceChildren(tr);
                return;
            }
            tbody.replaceChildren(...rows.map(r => {
                const tr = document.createElement('tr');
                tr.title = r.title + (r.now ? '' : ' · no longer caught');
                tr.classList.add(r.now ? 'catch-now' : 'catch-gone');
                tr.append(td(r.time, 'catch-time'), td(r.callsign, 'catch-cs'), td(r.type), td(r.why, 'catch-why'));
                if (withX) {
                    const b = document.createElement('button');
                    b.type = 'button';
                    b.className = 'catch-x';
                    b.textContent = '×';
                    b.title = 'put it away until it is caught again';
                    b.setAttribute('aria-label', `put ${r.callsign} away`);
                    b.addEventListener('click', ev => { ev.stopPropagation(); o.catcher.dismiss(r.c.hex); render(); });
                    const c = td('', 'catch-xcell');
                    c.append(b);
                    tr.append(c);
                }
                if (r.now && o.onPick) tr.addEventListener('click', () => o.onPick(r.c));
                return tr;
            }));
        }
        render();
        return { render };
    }

    // the WATCH input and its entries (a tag each: waiting, heard now, or no longer heard)
    function mountWatch(el, options) {
        const o = options || {};
        el.classList.add('catch-watch');
        const form = document.createElement('form');
        const input = document.createElement('input');
        input.type = 'text';
        input.placeholder = 'WATCH: flight or registration';
        input.autocomplete = 'off';
        input.spellcheck = false;
        input.title = 'A flight (ANA1217) or registration (JA85AN); kept only in this page, gone on a reload';
        const msg = document.createElement('span');
        msg.className = 'catch-watch-msg';
        form.append(input, msg);
        const tags = document.createElement('div');
        tags.className = 'catch-watch-tags';
        el.append(form, tags);
        form.addEventListener('submit', ev => {
            ev.preventDefault();
            if (!o.watch) return;
            const r = o.watch.add(input.value);
            msg.textContent = r.bad.length ? `not a flight or registration: ${r.bad.join(' ')}`
                : (r.full ? `${WATCH_MAX} at most` : '');
            input.value = r.bad.join(' ');      // what was taken leaves; what was not stays to be fixed
            render();
        });

        function render() {
            const list = o.watch ? o.watch.entries() : [];
            tags.replaceChildren(...list.map(e => {
                const tag = document.createElement('span');
                const ac = e.ac;
                tag.className = 'catch-watch-tag ' + (ac ? 'is-now' : (e.found ? 'is-gone' : 'is-wait'));
                const text = document.createElement('span');
                if (ac) {
                    const cs = String(ac.flight || '').trim() || String(ac.hex || '').toUpperCase();
                    text.textContent = [cs, e.reg].filter(Boolean).join(' ');     // no type: kept short
                    tag.title = `${e.key}: heard now` + (o.onPick ? ' (click: show it)' : '');
                    if (o.onPick) text.addEventListener('click', () => o.onPick(ac, e));
                } else {
                    text.textContent = e.key;
                    tag.title = e.found ? `${e.key}: no longer heard` : `${e.key}: waiting`;
                }
                const x = document.createElement('button');
                x.type = 'button';
                x.textContent = '×';
                x.setAttribute('aria-label', `stop watching ${e.key}`);
                x.addEventListener('click', () => { o.watch.remove(e.key); render(); });
                tag.append(text, x);
                return tag;
            }));
        }
        render();
        return { render };
    }

    const Catch = { create, mount, mountWatch, watcher, shown, pruned, cameBack, goneOf, watchParse, watchMatch, WATCH_MAX, reasonsText, reasonsTitle, infoOf, isNow, rowsOf, newlyCaught, chimes, REASON_TITLE };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Catch;
        return;
    }
    root.Catch = Catch;
})(typeof window !== 'undefined' ? window : globalThis);
