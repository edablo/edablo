#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_tour_anchor.cjs (T1682)
//
// Guards the question the first-run tour asks about its anchors. The defect was
// not that the tour was ungated -- it was that `document.querySelector` answers
// "is this in the document" while every step means "can the reader see this".
// Kiosk hides the sidebar with CSS rather than unmounting it, so step 1 fired on
// a screen nobody is standing at, with the bubble pinned to the top-left corner
// because a hidden element's rect is 0x0.
//
// The module is LOADED, not sliced: `require` through src_module.cjs, after T1661
// and KL-924. A harness that reads a module's text breaks the day the declaration
// moves, and reports it as if the CODE were broken.
//
// Every assertion here is about a DECISION, not about a string. The behaviour on a
// real screen -- that a click lands on what is underneath -- cannot be proved by
// reading the DOM (KL-942) and belongs in the browser run, not here.
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const M = loadModule(path.join(__dirname, '..', 'src', 'utils', 'anchorVisible.js'));

let pass = 0, fail = 0;
const ok = (name, cond, detail) => {
  if (cond) { pass++; console.log('  ok   ' + name); }
  else { fail++; console.log('  FAIL ' + name + (detail !== undefined ? '  => ' + JSON.stringify(detail) : '')); }
};

// A stand-in for an element: only the one method the predicate is allowed to use.
const el = (w, h) => ({ getBoundingClientRect: () => ({ width: w, height: h }) });

ok('a laid-out element is visible', M.anchorVisible(el(240, 48)) === true);
ok('a display:none element is NOT -- 0x0 is what every engine returns',
   M.anchorVisible(el(0, 0)) === false);
ok('zero WIDTH alone is not visible', M.anchorVisible(el(0, 48)) === false);
ok('zero HEIGHT alone is not visible -- a strip is nothing to point a bubble at',
   M.anchorVisible(el(240, 0)) === false);
ok('a missing element is not visible', M.anchorVisible(null) === false);
ok('something without a rect method is not visible, and does not throw',
   M.anchorVisible({}) === false);

// The step filter, with the document injected. This is the whole fix in one line:
// present-but-hidden must not be selected.
const STEPS = [
  { id: 'nav', sel: '[data-app-sidebar]' },     // kiosk: in the DOM, hidden by CSS
  { id: 'mode', sel: '[data-panel-mode]' },     // kiosk: genuinely unmounted
  { id: 'help', sel: '[data-tour="help"]' },    // visible
];
const KIOSK = {
  '[data-app-sidebar]': el(0, 0),
  '[data-panel-mode]': null,
  '[data-tour="help"]': el(120, 32),
};
const DESKTOP = {
  '[data-app-sidebar]': el(240, 900),
  '[data-panel-mode]': el(180, 32),
  '[data-tour="help"]': el(120, 32),
};
const ids = (steps, doc) => M.visibleSteps(steps, sel => doc[sel]).map(s => s.id);

ok('kiosk: the hidden sidebar step is DROPPED', !ids(STEPS, KIOSK).includes('nav'), ids(STEPS, KIOSK));
ok('kiosk: the unmounted topbar step is dropped too', !ids(STEPS, KIOSK).includes('mode'));
ok('CONTROL: a visible step in the SAME run still survives -- otherwise "nav is gone"',
   ids(STEPS, KIOSK).includes('help'), ids(STEPS, KIOSK));
ok('desktop: every step survives, so the filter did not simply empty the list',
   ids(STEPS, DESKTOP).join(',') === 'nav,mode,help', ids(STEPS, DESKTOP));
ok('order is preserved', ids(STEPS, DESKTOP)[0] === 'nav');
ok('a non-array is handled', M.visibleSteps(null, () => el(10, 10)).length === 0);

// ⚠ The mutation this file was written against: put the OLD test back (presence
// only) and the kiosk case must go red again. Re-run after ever repairing an
// assertion here -- a repaired assertion aimed at new text is how a property drops
// out silently (reported by `lokalnie access editable czy nie`, 2026-09-12).
const presenceOnly = (steps, doc) => steps.filter(s => doc[s.sel] != null).map(s => s.id);
ok('MUTATION CONTROL: the old presence-only test WOULD have kept the hidden step',
   presenceOnly(STEPS, KIOSK).includes('nav'), presenceOnly(STEPS, KIOSK));

// T1885 (tester #1, "alignment of the popup"): where the bubble goes. The old
// rule was "below the anchor, clamped to the screen"; for the full-height sidebar
// that clamp put the bubble ON the anchor at the bottom-left corner.
console.log('\n== T1885: the bubble sits beside a full-height anchor, not on it ==');
const VW = 1440, VH = 900;
const rect = (left, top, w, h) => ({ left, top, right: left + w, bottom: top + h, width: w, height: h });
const side = M.placeBubble(rect(0, 0, 240, VH), VW, VH);
ok('sidebar: bubble starts right of the sidebar', side.left >= 240, side);
ok('sidebar: bubble is top-aligned, not parked at the bottom', side.top <= 40, side);
const OLD = (r) => ({ top: Math.min(r.bottom + 8, VH - 180), left: Math.max(12, Math.min(r.left, VW - 320)) });
ok('MUTATION CONTROL: the old rule DID overlap the sidebar', OLD(rect(0, 0, 240, VH)).left < 240, OLD(rect(0, 0, 240, VH)));
const pill = M.placeBubble(rect(600, 8, 200, 32), VW, VH);
ok('a short topbar control: bubble just below it, left-aligned', pill.top === 48 && pill.left === 600, pill);
const edge = M.placeBubble(rect(1400, 8, 32, 32), VW, VH);
ok('near the right edge: bubble stays on screen', edge.left + M.BUBBLE_W <= VW - M.EDGE, edge);
const corner = M.placeBubble(rect(1200, 700, 230, 190), VW, VH);
ok('bottom-right control: bubble stays on screen both ways',
   corner.top >= M.EDGE && corner.top + M.BUBBLE_H <= VH - M.EDGE && corner.left + M.BUBBLE_W <= VW - M.EDGE, corner);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
