// toganomon console: floating windows over the map, shared with the RJFF
// console. A header button opens and closes a window, x closes it, its title
// bar drags it, a resizable one keeps the size it was given. The window last
// opened or pressed anywhere comes to the front (windows share one z-index in
// float.css, so otherwise the one later in the page always wins). Open/closed,
// position and size are kept in localStorage under one key (default
// 'toganomon.console', Float.configure({ storeKey }) to change), so a browser
// without storage just starts from the defaults each time.
// A layout (a page's presets) is { key: { open, left, top, width, height } }:
// Float.layout() reads the windows' now, Float.apply(layout) sets them (a
// window not in it is left alone; width/height only for resizable ones).
// Buttons in a title bar (PAUSE) do not start a drag.
// A resizable window gets a grip in its bottom-right corner (pointer
// events: a finger, a pen, a mouse or a trackpad alike; CSS resize has
// no handle a finger can use on iPadOS Safari, and a tiny one elsewhere).
// handle.pin(true) lays a window flat under the header as the page's
// ground (class float-pinned: no title bar, never in front, not dragged,
// its own place and size kept for pin(false)). Float.configure({ top })
// gives the line windows stay below (a function, px; else the header's
// bottom), Float.reflow() puts the open windows back inside it.
//
// Markup: <section class="float" hidden>
//           <div class="float-bar"><span>TITLE</span><button class="float-close">×</button></div>
//           <div class="float-body">...</div>
//         </section>                                     styles: float.css
//
// clampPos and nextZ do not touch the DOM (tests/console_test.js).
(function (root) {
    'use strict';

    const MARGIN = 12;

    // Keep a window of w x h inside a view of viewW x viewH (top >= minTop).
    function clampPos(pos, w, h, viewW, viewH, minTop) {
        const top0 = minTop || 0;
        return {
            left: Math.max(0, Math.min(pos.left, viewW - w)),
            top: Math.max(top0, Math.min(pos.top, viewH - h)),
        };
    }

    // The z-index that brings a window to the front: one above both the
    // highest given so far and the window's own CSS value.
    function nextZ(top, base) {
        return Math.max(top || 0, base || 0) + 1;
    }

    const Float = { clampPos, nextZ, MARGIN };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = Float;
        return;
    }
    root.Float = Float;

    let storeKey = 'toganomon.console';
    let state = null;

    function load() {
        try {
            const s = JSON.parse(localStorage.getItem(storeKey));
            return s && typeof s === 'object' ? s : {};
        } catch (e) {
            return {};
        }
    }

    function all() {
        if (!state) state = load();
        return state;
    }

    // Use another localStorage key (call before the first make()).
    Float.configure = function (opts) {
        if (opts && opts.storeKey) {
            storeKey = opts.storeKey;
            state = null;
        }
        if (opts && 'top' in opts) topOf = typeof opts.top === 'function' ? opts.top : null;
    };
    let topOf = null;

    // The stored object of one window, for a page to keep more in it
    // (call Float.save() after changing it).
    Float.state = function (key) {
        const s = all();
        return (s[key] = s[key] && typeof s[key] === 'object' ? s[key] : {});
    };

    Float.save = function () {
        try {
            localStorage.setItem(storeKey, JSON.stringify(all()));
        } catch (e) { /* works without storage */ }
    };

    // The header's bottom edge: windows never go under it.
    Float.headerBottom = function () {
        const h = document.querySelector('header');
        return h ? h.getBoundingClientRect().bottom : 0;
    };
    // ... or the page's line (configure({ top }))
    Float.minTop = function () {
        const h = Float.headerBottom();
        const t = topOf ? Number(topOf()) : NaN;
        return Number.isFinite(t) ? Math.max(h, t) : h;
    };

    // The header can grow or shrink after the windows are placed: pinned
    // windows follow its bottom edge, the others are put back below it.
    const headerWatchers = [];
    let headerObserved = false;
    function watchHeader(fn) {
        headerWatchers.push(fn);
        if (headerObserved || typeof ResizeObserver === 'undefined') return;
        const h = document.querySelector('header');
        if (!h) return;
        headerObserved = true;
        let last = null;
        new ResizeObserver(() => {
            const b = h.getBoundingClientRect().bottom;
            if (b === last) return;
            const first = last === null;
            last = b;
            if (first) return;
            for (const f of headerWatchers) f();
            Float.reflow();
        }).observe(h);
    }

    let zTop = 0;
    const made = new Map();          // key -> { el, handle, resizable }

    // Bring a window to the front (no change when it already is).
    function raise(el) {
        if (el.classList.contains('float-pinned') || (zTop && el.style.zIndex === String(zTop))) return;
        zTop = nextZ(zTop, parseInt(getComputedStyle(el).zIndex, 10) || 0);
        el.style.zIndex = String(zTop);
    }

    function place(el, left, top) {
        const p = clampPos({ left, top }, el.offsetWidth, el.offsetHeight, window.innerWidth, window.innerHeight, Float.minTop());
        el.style.left = p.left + 'px';
        el.style.top = p.top + 'px';
        el.style.right = 'auto';
        el.style.bottom = 'auto';
    }

    // Drag by the title bar with pointer capture, so a map iframe below does
    // not take the pointer away mid-drag.
    function draggable(el, bar, onDrop) {
        let drag = null;
        bar.addEventListener('pointerdown', e => {
            if (e.button !== 0 || e.target.closest('button, input, select') || el.classList.contains('float-pinned')) return;
            const r = el.getBoundingClientRect();
            drag = { x: e.clientX, y: e.clientY, left: r.left, top: r.top };
            bar.setPointerCapture(e.pointerId);
            document.querySelectorAll('iframe').forEach(f => { f.style.pointerEvents = 'none'; });
            e.preventDefault();
        });
        bar.addEventListener('pointermove', e => {
            if (drag) place(el, drag.left + e.clientX - drag.x, drag.top + e.clientY - drag.y);
        });
        function end(e) {
            if (!drag) return;
            drag = null;
            if (bar.hasPointerCapture(e.pointerId)) bar.releasePointerCapture(e.pointerId);
            document.querySelectorAll('iframe').forEach(f => { f.style.pointerEvents = ''; });
            onDrop(parseFloat(el.style.left), parseFloat(el.style.top));
        }
        bar.addEventListener('pointerup', end);
        bar.addEventListener('pointercancel', end);
    }

    // el: the .float window. opts:
    //   key          name in the store
    //   button       header button that toggles it (optional)
    //   open         default when nothing is stored (true)
    //   remember     keep open/closed across reloads (true)
    //   at(el)       default position {left, top} (else where the CSS puts it)
    //   resizable    keep the size the user gives it by its corner (false)
    //   onOpen(), onClose(), onResize()
    // Returns { open(), close(), toggle(), isOpen() }.
    Float.make = function (el, opts) {
        const s = Float.state(opts.key);
        const bar = el.querySelector('.float-bar');
        const btn = opts.button;
        const remember = opts.remember !== false;

        function setOpen(open) {
            const was = !el.hidden;
            el.hidden = !open;
            if (btn) {
                btn.classList.toggle('active', open);
                btn.setAttribute('aria-pressed', String(open));
            }
            if (remember) {
                s.open = open;
                Float.save();
            }
            if (open) {
                raise(el);
                position();
                settle = true;
                if (opts.onOpen) opts.onOpen();
            } else if (was && opts.onClose) {
                opts.onClose();
            }
        }

        let pinned = false;
        function position() {
            if (pinned) {
                el.style.setProperty('--float-pin-top', Float.headerBottom() + 'px');
                return;
            }
            if (typeof s.left === 'number' && typeof s.top === 'number') {
                place(el, s.left, s.top);
            } else if (opts.at) {
                const p = opts.at(el);
                place(el, p.left, p.top);
            }
        }

        // a size the user gave it earlier; size changes that are not the
        // user's (opening, a browser resize) are not stored
        let settle = true;
        if (opts.resizable) {
            if (typeof s.width === 'number' && typeof s.height === 'number') {
                el.style.width = s.width + 'px';
                el.style.height = s.height + 'px';
            }
            window.addEventListener('resize', () => { settle = true; });
            if (typeof ResizeObserver !== 'undefined') {
                let last = null;
                new ResizeObserver(() => {
                    if (el.hidden) return;
                    if (opts.onResize) opts.onResize();
                    if (pinned) { last = null; return; }      // the page's size, not the user's
                    const now = { width: el.offsetWidth, height: el.offsetHeight };
                    if (!settle && last && (now.width !== last.width || now.height !== last.height)) {
                        s.width = now.width;
                        s.height = now.height;
                        Float.save();
                    }
                    settle = false;
                    last = now;
                }).observe(el);
            }
        }

        // the corner grip: drag to resize (the ResizeObserver above keeps the size;
        // the CSS min/max sizes still bound it)
        if (opts.resizable) {
            el.classList.add('float-resizable');
            const grip = document.createElement('div');
            grip.className = 'float-grip';
            grip.setAttribute('aria-hidden', 'true');
            el.appendChild(grip);
            let from = null;
            grip.addEventListener('pointerdown', e => {
                if (pinned || (e.pointerType === 'mouse' && e.button !== 0)) return;
                e.preventDefault();
                e.stopPropagation();
                from = { id: e.pointerId, x: e.clientX, y: e.clientY, w: el.offsetWidth, h: el.offsetHeight };
                try { grip.setPointerCapture(e.pointerId); } catch (err) { /* old browsers: moves outside are lost */ }
                raise(el);
            });
            grip.addEventListener('pointermove', e => {
                if (!from || e.pointerId !== from.id) return;
                const r = el.getBoundingClientRect();
                // not past the view's right and bottom edges
                el.style.width = Math.round(Math.min(from.w + e.clientX - from.x, window.innerWidth - r.left)) + 'px';
                el.style.height = Math.round(Math.min(from.h + e.clientY - from.y, window.innerHeight - r.top)) + 'px';
            });
            const end = e => { if (from && e.pointerId === from.id) from = null; };
            grip.addEventListener('pointerup', end);
            grip.addEventListener('pointercancel', end);
        }

        // capture: a press that the window's content handles still raises it
        el.addEventListener('pointerdown', () => raise(el), true);
        if (btn) btn.addEventListener('click', () => setOpen(el.hidden));
        el.querySelector('.float-close').addEventListener('click', () => setOpen(false));
        draggable(el, bar, (left, top) => {
            s.left = left;
            s.top = top;
            Float.save();
        });
        window.addEventListener('resize', () => { if (!el.hidden) position(); });
        watchHeader(() => { if (!el.hidden && pinned) position(); });
        const initial = remember && typeof s.open === 'boolean' ? s.open : opts.open !== false;
        if (initial) setOpen(true);
        else {
            el.hidden = true;
            if (btn) btn.classList.remove('active');
        }
        const handle = {
            open: () => setOpen(true),
            close: () => setOpen(false),
            toggle: () => setOpen(el.hidden),
            isOpen: () => !el.hidden,
            // lay it flat as the page's ground (true) or float again (false)
            pin(on) {
                on = !!on;
                if (on === pinned) return;
                pinned = on;
                settle = true;
                el.classList.toggle('float-pinned', on);
                if (on) el.style.zIndex = '';
                else raise(el);
                position();
            },
            isPinned: () => pinned,
            // { open, left, top, width, height } now (left/top/size of an open window)
            get() {
                const out = { open: !el.hidden };
                if (!el.hidden) {
                    const r = el.getBoundingClientRect();
                    Object.assign(out, { left: Math.round(r.left), top: Math.round(r.top) });
                    if (opts.resizable) Object.assign(out, { width: el.offsetWidth, height: el.offsetHeight });
                }
                return out;
            },
            // set what is given (all stored, as if the user had done it)
            set(v) {
                if (!v || typeof v !== 'object') return;
                if (opts.resizable && Number.isFinite(v.width) && Number.isFinite(v.height)) {
                    settle = true;          // not the user's resize: stored here instead
                    el.style.width = Math.round(v.width) + 'px';
                    el.style.height = Math.round(v.height) + 'px';
                    s.width = Math.round(v.width);
                    s.height = Math.round(v.height);
                }
                if (Number.isFinite(v.left) && Number.isFinite(v.top)) {
                    s.left = Math.round(v.left);
                    s.top = Math.round(v.top);
                }
                if (typeof v.open === 'boolean') setOpen(v.open);
                if (!el.hidden) position();
                Float.save();
            },
        };
        made.set(opts.key, { el, handle, resizable: !!opts.resizable });
        return handle;
    };

    // The windows' layout now: { key: { open, left, top, width, height } }.
    Float.layout = function () {
        const out = {};
        for (const [key, w] of made) out[key] = w.handle.get();
        return out;
    };
    // Set the windows given in layout; the rest are left as they are.
    Float.apply = function (layout) {
        if (!layout || typeof layout !== 'object') return;
        for (const [key, v] of Object.entries(layout)) {
            const w = made.get(key);
            if (w) w.handle.set(v);
        }
    };
    Float.keys = () => [...made.keys()];
    // Put the open windows back below Float.minTop() (after configure({ top }) changed).
    Float.reflow = function () {
        for (const w of made.values()) {
            if (w.el.hidden || w.el.classList.contains('float-pinned')) continue;
            const r = w.el.getBoundingClientRect();
            place(w.el, r.left, r.top);
        }
    };
})(typeof window !== 'undefined' ? window : globalThis);
