#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_gesture_helpers.cjs (T1586) -- the two gesture helpers a finger depends on.
 *
 * `utils/longPress.js` and `utils/pinchZoom.js` had no test and no mention in
 * one. Between them they carry the whole touch story for menus and for the
 * preview surfaces, and both fail the way touch code always fails: the gesture
 * quietly does the other thing, or nothing, with no error anywhere (KL-655).
 * Nobody who uses a mouse will ever see it.
 *
 * The REAL functions are extracted from source, so a rewrite that keeps the name
 * and loses a rule fails here instead of on somebody's phone.
 *
 * What is pinned, and why each one rather than "it works":
 *   longPress -- fires from the DOWN coordinates, not wherever the finger drifted
 *                to; a mouse and a second finger are ignored entirely; movement
 *                past 8px or a lift before 500ms cancels; and the synthetic click
 *                the browser sends after the lift is swallowed EXACTLY ONCE, so
 *                the press that opened a menu does not also select the row.
 *   pinchZoom -- `factor` is the ratio since the LAST move, not since the start.
 *                That is the difference between a zoom that tracks the fingers
 *                and one that accelerates away from them, and it is invisible in
 *                any single event.
 */
const fs = require('fs');
const path = require('path');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS  ' : 'FAIL  ') + label + (!cond && extra !== undefined ? '  => ' + extra : ''));
};

function loadExport(relPath, name, globals) {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', relPath), 'utf8')
    // T1812: `export const` too -- longPress.js exports its two thresholds now.
    .replace(/export (function|const)/g, '$1');
  const keys = Object.keys(globals);
  return new Function(...keys, 'return (function(){ ' + src + '\nreturn ' + name + '; })();')
    (...keys.map(k => globals[k]));
}

/* ---------------------------------------------------------------- longPress */
console.log('\nlongPress -- the touch equivalent of a right click');

/** A fake timer queue + a document that records capture-phase click listeners. */
function pressEnv() {
  const timers = [];
  const clickers = [];
  const env = {
    setTimeout: (fn, ms) => { timers.push({ fn, ms, id: timers.length + 1 }); return timers.length; },
    clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].cancelled = true; },
    document: {
      addEventListener: (t, fn, o) => { clickers.push({ t, fn, o, live: true }); },
      removeEventListener: (t, fn) => { const c = clickers.find(c => c.t === t && c.fn === fn && c.live); if (c) c.live = false; },
    },
    timers, clickers,
    runDue: (ms) => timers.filter(t => !t.cancelled && !t.done && t.ms === ms)
                          .forEach(t => { t.done = true; t.fn(); }),
  };
  env.longPressProps = loadExport('utils/longPress.js', 'longPressProps',
    { setTimeout: env.setTimeout, clearTimeout: env.clearTimeout, document: env.document });
  return env;
}
const touch = (x, y, extra) => Object.assign(
  { pointerType: 'touch', isPrimary: true, clientX: x, clientY: y, currentTarget: 'ROW', target: 'ROW' },
  extra || {});

{
  const env = pressEnv();
  let got = null;
  const p = env.longPressProps(e => { got = e; });
  p.onPointerDown(touch(100, 200));
  ok('nothing fires before the hold elapses', got === null);
  env.runDue(500);
  ok('the handler fires after 500 ms', got !== null);
  ok('with the coordinates of the press, not of the drift',
     got && got.clientX === 100 && got.clientY === 200, got && [got.clientX, got.clientY]);
  ok('and the element the finger landed on', got && got.currentTarget === 'ROW');
  ok('and the two no-ops every contextmenu handler calls',
     got && typeof got.preventDefault === 'function' && typeof got.stopPropagation === 'function');
}
{
  const env = pressEnv();
  let fired = 0;
  const p = env.longPressProps(() => { fired++; });
  p.onPointerDown(Object.assign(touch(0, 0), { pointerType: 'mouse' }));
  env.runDue(500);
  ok('a MOUSE press starts nothing -- the right button still exists', fired === 0);
  p.onPointerDown(Object.assign(touch(0, 0), { isPrimary: false }));
  env.runDue(500);
  ok('a SECOND finger starts nothing', fired === 0);
}
{
  const env = pressEnv();
  let fired = 0;
  const p = env.longPressProps(() => { fired++; });
  p.onPointerDown(touch(50, 50));
  p.onPointerMove(touch(55, 54));
  env.runDue(500);
  ok('a small wobble (5px) does NOT cancel -- a finger is never still', fired === 1, fired);

  fired = 0;
  p.onPointerDown(touch(50, 50));
  p.onPointerMove(touch(70, 50));
  env.runDue(500);
  ok('a scroll (20px) cancels', fired === 0, fired);

  fired = 0;
  p.onPointerDown(touch(50, 50));
  p.onPointerUp(touch(50, 50));
  env.runDue(500);
  ok('lifting before the hold cancels', fired === 0, fired);

  fired = 0;
  p.onPointerDown(touch(50, 50));
  p.onPointerCancel(touch(50, 50));
  env.runDue(500);
  ok('the browser taking the gesture cancels', fired === 0, fired);
}
{
  const env = pressEnv();
  const p = env.longPressProps(() => {});
  p.onPointerDown(touch(10, 10));
  env.runDue(500);
  const live = env.clickers.filter(c => c.live && c.t === 'click');
  ok('the synthetic click after the lift is intercepted', live.length === 1, env.clickers.length);
  // T2223: a popup the press opened lies under the finger; a backdrop that closes
  // onMouseDown must not see the compat mousedown of the lift.
  const md = env.clickers.filter(c => c.live && c.t === 'mousedown');
  ok('so is the compat mousedown, once and in capture -- a backdrop never sees it',
     md.length === 1 && md[0].o && md[0].o.once === true && md[0].o.capture === true, md.map(c => c.o));
  ok('and only ONCE, so the next real click still works',
     live.length === 1 && live[0].o && live[0].o.once === true, live[0] && live[0].o);
  ok('and it is a capture-phase listener, ahead of the row it would select',
     live.length === 1 && live[0].o && live[0].o.capture === true, live[0] && live[0].o);
  env.runDue(700);
  ok('the interception is torn down even if no click ever arrives',
     env.clickers.every(c => !c.live), 'a listener would leak per press');
}
{
  const env = pressEnv();
  ok('no handler means no props at all -- nothing to spread, nothing to cost',
     Object.keys(env.longPressProps(null)).length === 0);
}

/* ---------------------------------------------------------------- pinchZoom */
console.log('\npinchZoom -- two fingers on a preview surface');

const attachPinch = loadExport('utils/pinchZoom.js', 'attachPinch', {});

function fakeEl(capture = true) {
  const l = {};
  return {
    listeners: l,
    captured: [],
    addEventListener: (t, fn) => { (l[t] = l[t] || []).push(fn); },
    removeEventListener: (t, fn) => { l[t] = (l[t] || []).filter(f => f !== fn); },
    setPointerCapture(id) { if (!capture) throw new Error('not capturable'); this.captured.push(id); },
    fire(t, e) { (l[t] || []).forEach(fn => fn(e)); },
    count(t) { return (l[t] || []).length; },
  };
}
const tp = (id, x, y, type) => ({ pointerId: id, clientX: x, clientY: y, pointerType: type || 'touch' });

{
  const el = fakeEl();
  const seen = { start: 0, end: 0, pinches: [] };
  const pinch = attachPinch(el, {
    onStart: () => seen.start++, onEnd: () => seen.end++,
    onPinch: (p) => seen.pinches.push(p),
  });
  el.fire('pointerdown', tp(1, 0, 0));
  ok('one finger is not a pinch', seen.start === 0 && pinch.count() === 1, pinch.count());
  el.fire('pointermove', tp(1, 10, 0));
  ok('and moving it reports nothing', seen.pinches.length === 0);
  // ...and put it back where the arithmetic below expects it. Leaving it at
  // x=10 is what the first version of this fixture did, and the distances came
  // out 90/190 instead of 100/200 -- the assertions were right and the SETUP was
  // wrong, which is the more common way a gesture test lies.
  el.fire('pointermove', tp(1, 0, 0));

  el.fire('pointerdown', tp(2, 100, 0));
  ok('the second finger starts the gesture, once', seen.start === 1, seen.start);
  ok('both fingers are captured, so sliding off the surface keeps reporting',
     el.captured.length === 2, el.captured);

  el.fire('pointermove', tp(2, 200, 0));          // 100 -> 200 apart
  ok('spreading reports a factor above 1',
     seen.pinches.length === 1 && Math.abs(seen.pinches[0].factor - 2) < 1e-9,
     seen.pinches[0] && seen.pinches[0].factor);
  ok('and the midpoint travel', seen.pinches[0].dx === 50 && seen.pinches[0].dy === 0,
     [seen.pinches[0].dx, seen.pinches[0].dy]);
  ok('with the midpoint itself in client coordinates', seen.pinches[0].cx === 100,
     seen.pinches[0].cx);

  el.fire('pointermove', tp(2, 400, 0));          // 200 -> 400 apart
  ok('the SECOND factor is measured against the LAST move, not the start',
     Math.abs(seen.pinches[1].factor - 2) < 1e-9, seen.pinches[1].factor);

  el.fire('pointerup', tp(2, 400, 0));
  ok('lifting a finger ends the gesture, once', seen.end === 1, seen.end);
  const before = seen.pinches.length;
  el.fire('pointermove', tp(1, 999, 999));
  ok('and one finger alone reports nothing again', seen.pinches.length === before);
}
{
  const el = fakeEl();
  let started = 0;
  attachPinch(el, { onStart: () => started++ });
  el.fire('pointerdown', tp(1, 0, 0, 'mouse'));
  el.fire('pointerdown', tp(2, 10, 0, 'mouse'));
  ok('a mouse never pinches -- it has a wheel', started === 0, started);
}
{
  const el = fakeEl(false);                        // setPointerCapture throws
  let started = 0;
  attachPinch(el, { onStart: () => started++ });
  el.fire('pointerdown', tp(1, 0, 0));
  el.fire('pointerdown', tp(2, 10, 0));
  ok('an element that refuses capture still pinches', started === 1, started);
}
{
  const el = fakeEl();
  let ended = 0;
  attachPinch(el, { onEnd: () => ended++ });
  el.fire('pointerdown', tp(1, 0, 0));
  el.fire('pointerdown', tp(2, 10, 0));
  el.fire('pointercancel', tp(2, 10, 0));
  ok('pointercancel ends it like a lift -- the browser took the gesture', ended === 1, ended);
}
{
  const el = fakeEl();
  const pinch = attachPinch(el, {});
  el.fire('pointerdown', tp(1, 0, 0));
  pinch.detach();
  const left = ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']
    .reduce((n, t) => n + el.count(t), 0);
  ok('detach removes every listener it added', left === 0, left);
  ok('and forgets the fingers, so a re-attach does not resume mid-gesture',
     pinch.count() === 0, pinch.count());
}

console.log('');
console.log(fail ? `test_gesture_helpers: ${fail} FAILURE(S)` : `test_gesture_helpers: ${pass} checks passed`);
process.exit(fail ? 1 : 0);
