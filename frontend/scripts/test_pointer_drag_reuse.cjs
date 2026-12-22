#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_pointer_drag_reuse.cjs (T1577)
 *
 * `utils/pointerDrag.js` has done, since T857, exactly what four widgets kept
 * doing by hand: attach pointermove/pointerup/pointercancel to WINDOW, tear them
 * down together, and survive the pressed element unmounting mid-gesture. The
 * audit of 2026-09-06 found the four copies, checked them, and said plainly that
 * none of them LEAKS -- they all detach in onUp/onCancel. This was never a bug
 * fix. It is four copies of one mechanic collapsed into the primitive that
 * already existed, which is the instruction's first rule.
 *
 * Which makes the guard's job unusual: it is not protecting a fix, it is
 * protecting the REASONS the copies differed, because those are what a reuse
 * refactor flattens by accident.
 *
 *  1. A FINGER MUST NOT DRAG (T711, T1346). All four return early on
 *     `pointerType === 'touch'` -- a 3 px jitter re-dated a bar, and worse, a
 *     scroll-cancelled finger drag stayed armed and was committed by the NEXT
 *     tap. The touch return is also why the Timeline plot must NOT get
 *     `touch-action: none`: on a tablet that blocked scrolling for nothing.
 *     Adopting a shared primitive whose docs say "add .edablo-drag-surface" is
 *     precisely how that would come back.
 *
 *  2. CANCEL IS NOT UP -- IN TWO OF THE FOUR. startPointerDrag routes
 *     `pointerup` and `pointercancel` through one `onEnd`, so a caller that used
 *     to distinguish them has to read the type off the event. Scheduler and
 *     Matrix distinguish: a cancelled gesture commits NOTHING. Timeline's two do
 *     not, and never did -- they registered the same handler for both. That
 *     asymmetry is real and easy to "tidy up" in either direction; both
 *     directions are behaviour changes, and neither belongs in a reuse ticket.
 *
 *  3. THE LISTENERS STAY ON `window`. pointerDrag.js says why in its header: a
 *     drag must survive the element unmounting mid-drag. Anyone "fixing" it to
 *     clean up on unmount breaks all four callers at once, silently -- the drag
 *     would simply stop following the pointer after a re-render.
 */
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const R = require('./gate_report.cjs').makeReport();   // T1606: one reporter; it truncates the ENTRY, never the list
const ok = R.ok;

// The four the audit named, and how each one ends a gesture.
const CALLERS = [
  { f: 'widgets/Scheduler/index.jsx',        cancelIsNotUp: true  },
  { f: 'widgets/Matrix/index.jsx',           cancelIsNotUp: true  },
  { f: 'widgets/Timeline/index.jsx',         cancelIsNotUp: false },
  { f: 'widgets/Timeline/useTimelineDrag.js',cancelIsNotUp: false },
];

// ── 1. the copies are gone and the primitive is used ─────────────────────────
for (const { f } of CALLERS) {
  const src = read(f);
  ok(f + ' uses startPointerDrag', /startPointerDrag\s*\(/.test(src) && /from '.*utils\/pointerDrag'/.test(src),
     'no call to the shared primitive');
  ok(f + ' no longer wires window pointer listeners by hand',
     !/window\.addEventListener\(\s*'pointer(move|up|cancel)'/.test(src),
     'a hand-rolled listener is back -- that is the fifth copy');
}

// ── 2. a finger still does not drag ──────────────────────────────────────────
for (const { f } of CALLERS) {
  ok(f + ' still returns early on a touch pointer',
     /pointerType === 'touch'/.test(read(f)),
     'the T711 touch guard is gone -- a scroll-cancelled finger drag will be committed by the next tap');
}
// and the plot must not have picked up the primitive's touch-action advice
const tl = read('widgets/Timeline/index.jsx');
ok('the Timeline plot did NOT gain touch-action: none / edablo-drag-surface',
   !/edablo-drag-surface/.test(tl) && !/touchAction:\s*'none'/.test(tl),
   'T1346: that blocked tablet scrolling for a drag a finger never starts');

// ── 3. cancel is still not up, where it never was ────────────────────────────
for (const { f, cancelIsNotUp } of CALLERS) {
  const src = read(f);
  // The COMPARISON, not the word: a comment mentioning pointercancel is not a
  // branch, and a branch deleted under a comment that still explains it would
  // otherwise read as present. Same lesson as KL-755 -- a name is weak evidence.
  const branches = /type\s*===\s*'pointercancel'/.test(src);
  ok(f + (cancelIsNotUp ? ' commits nothing on pointercancel' : ' ends the same way on cancel and up'),
     branches === cancelIsNotUp,
     cancelIsNotUp
       ? 'the cancel branch is gone: the browser taking the gesture now commits a move (T711)'
       : 'a cancel branch appeared: this widget always treated cancel as up, and changing that is a decision, not a refactor');
}

// ── 4. the primitive keeps the property the callers depend on ────────────────
const prim = read('utils/pointerDrag.js');
for (const ev of ['pointermove', 'pointerup', 'pointercancel']) {
  ok('pointerDrag attaches ' + ev + ' to window', new RegExp("window\\.addEventListener\\('" + ev + "'").test(prim),
     'not attached to window');
  ok('...and removes it in the same teardown', new RegExp("window\\.removeEventListener\\('" + ev + "'").test(prim),
     'the teardown no longer removes it -- every caller leaks at once');
}
ok('pointerDrag filters by pointerId', /ev\.pointerId === pid|pointerId !== pid/.test(prim),
   'a second finger would drive somebody else\'s drag');
ok('pointerDrag has no unmount cleanup, and says why',
   !/useEffect|componentWillUnmount/.test(prim) && /unmount/i.test(prim),
   'the header no longer explains that surviving unmount is deliberate, or an effect was added');
ok('pointerDrag hands the ending event to onEnd',
   /onEnd\?\.\(ev\)/.test(prim),
   'onEnd stopped receiving the event -- Scheduler and Matrix can no longer tell cancel from up');

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
