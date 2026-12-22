#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_raw_overlays_props.cjs (T1562)
 *
 * RawDataOverlays used to take FORTY-NINE props, and T1482 was honest that the
 * number was the measure of the problem, not its fix: the page was flat, so
 * every overlay's `[x, setX]` pair had to be named twice across the boundary.
 * T1562 groups eleven of those pairs into useRawDataOverlays and passes ONE
 * object; ten more arrive as the useRawAdminOps object. 49 -> 20.
 *
 * THE POINT OF THIS FILE IS NOT THE COUNT. It is a property the grouping could
 * have quietly cost.
 *
 * T1482's prop list was not typed by hand -- it was computed: the free-variable
 * set of the moved JSX, so a forgotten prop was IMPOSSIBLE rather than merely
 * unlikely. That mattered because the failure is silent. A missing prop here
 * does not crash and does not warn; the modal simply stops opening, on one path,
 * for whoever happens to click it.
 *
 * Passing an object gives that guarantee up by default. `ov.setDeposOpen` is not
 * an error at build time, at lint time, or at render time -- it is `undefined`,
 * and `undefined(...)` only throws if the user reaches that click. So the same
 * computation runs here instead, on every push rather than once at the move:
 *
 *   1. Nothing reads a vanished closure. The free variables of both modules must
 *      be empty -- every name is an import, a param, a local or a global.
 *   2. Every key a consumer TAKES is a key the hook PROMISES. This is the one
 *      that replaces T1482's impossibility: a typo or a renamed key is a set
 *      difference, not a reading task.
 *   3. Every key a hook PROMISES is taken by somebody. State nobody reads is
 *      dead, and dead state in a hook is invisible -- an unused PROP is not an
 *      unused variable, which is exactly why three of TableGridModals' 112 props
 *      turned out to be dead only after the same migration (T1479, peer).
 *
 * And one invariant that is about behaviour rather than shape: a section and its
 * anchor are one fact in two places. Clearing one without the other is not a
 * smaller close -- it is a popover with no anchor (top-left of the window) or an
 * anchor with no popover (the next section opens under the previous button).
 * The hook exposes closers for both pairs; nothing may null half a pair by hand.
 */
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');
const { freeNames, objectReturnKeys, destructuredKeys, unreadParams } = require('./lib/freeVars.cjs');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

const page     = read('pages/RawDataPage.jsx');
const overlays = read('components/rawData/RawDataOverlays.jsx');
const ovHook   = read('pages/rawData/useRawDataOverlays.js');
const adHook   = read('pages/rawData/useRawAdminOps.js');

// ── 1. nothing reads a closure that no longer exists ─────────────────────────
for (const [label, src] of [['RawDataOverlays.jsx', overlays],
                            ['useRawDataOverlays.js', ovHook],
                            ['useRawAdminOps.js', adHook]]) {
  const free = freeNames(src);
  ok(label + ' reads nothing it is not given', free.length === 0,
     'free names: ' + free.join(', '));
}

// ── 2. every key taken is a key promised ─────────────────────────────────────
const promises = {
  ov:    objectReturnKeys(ovHook, 'useRawDataOverlays'),
  admin: objectReturnKeys(adHook, 'useRawAdminOps'),
};
ok('useRawDataOverlays returns a plain object literal', Array.isArray(promises.ov),
   'the return is a spread or a variable -- the promise cannot be read, and neither can this guard');
ok('useRawAdminOps returns a plain object literal', Array.isArray(promises.admin),
   'the return is a spread or a variable');

const consumers = [
  ['RawDataOverlays', overlays, 'ov',      promises.ov],
  ['RawDataOverlays', overlays, 'admin',   promises.admin],
  ['RawDataPage',     page,     'overlays', promises.ov],
  ['RawDataPage',     page,     'admin',   promises.admin],
];
const takenBy = { ov: new Set(), admin: new Set() };
for (const [who, src, objName, promised] of consumers) {
  if (!Array.isArray(promised)) continue;
  const taken = destructuredKeys(src, objName);
  ok(who + ' takes at least one key from `' + objName + '`', taken.length > 0,
     'the destructuring is gone -- either the object is threaded through or this guard lost its subject');
  const unknown = taken.filter(k => !promised.includes(k));
  ok(who + ' takes only keys `' + objName + '` promises', unknown.length === 0,
     'not returned by the hook (undefined at render, silent): ' + unknown.join(', '));
  const bucket = objName === 'admin' ? 'admin' : 'ov';
  taken.forEach(k => takenBy[bucket].add(k));
}

// ── 3. nothing promised is dead ──────────────────────────────────────────────
for (const [name, key] of [['useRawDataOverlays', 'ov'], ['useRawAdminOps', 'admin']]) {
  if (!Array.isArray(promises[key])) continue;
  const dead = promises[key].filter(k => !takenBy[key].has(k));
  ok(name + ' promises nothing nobody takes', dead.length === 0,
     'returned but read by neither the page nor the overlays: ' + dead.join(', '));
}

// ── 4. the two pairs are never half-closed ───────────────────────────────────
ok('the hook exposes a closer for the section and for the legend',
   /closeSection\s*=\s*useCallback/.test(ovHook) && /closeXrayLegend\s*=\s*useCallback/.test(ovHook),
   'a paired closer is gone');
ok('closeSection clears BOTH the section and its anchor',
   /closeSection[\s\S]{0,120}setOpenSection\(null\)[\s\S]{0,60}setCfgAnchor\(null\)/.test(ovHook),
   'it no longer clears both halves');
// ⚠ The legend is the OPPOSITE case, and the symmetry with the section above is
// a trap: `xrayAnchor` arrives through `ref={setXrayAnchor}` on the Highlighter
// button, so React hands it over once at mount and never again. Nulling it on
// close destroys the only copy -- the legend then opens once per page load and
// silently never again. Measured on beta exactly that way before this assertion
// existed. An anchor owned by a ref callback is not per-open state.
ok('closeXrayLegend does NOT clear an anchor it does not own',
   /closeXrayLegend[\s\S]{0,200}?\}, \[\]\)/.test(ovHook) &&
   !/closeXrayLegend[\s\S]{0,120}setXrayAnchor\(null\)/.test(ovHook),
   'it nulls xrayAnchor -- the legend will open once per page load and then never');
ok('the X-ray anchor is still produced by a ref callback',
   /ref=\{setXrayAnchor\}/.test(fs.readFileSync(path.join(SRC, 'components/rawData/RawViewToolbar.jsx'), 'utf8')),
   'setXrayAnchor is no longer a ref -- if it became per-click, the closer above may (and should) clear it');
const toolbar = read('components/rawData/RawViewToolbar.jsx');
for (const [who, src] of [['the page', page], ['the overlays', overlays], ['the toolbar', toolbar]]) {
  ok(who + ' never nulls half of the section pair by hand',
     !/setOpenSection\(null\)[\s\S]{0,80}setCfgAnchor\(null\)/.test(src) &&
     !/setCfgAnchor\(null\)[\s\S]{0,80}setOpenSection\(null\)/.test(src),
     'a hand-written pair close is back -- use closeSection() so the two cannot drift');
  ok(who + ' never closes the legend without dropping its anchor',
     !/setXrayLegendOpen\(false\)/.test(src) || /closeXrayLegend/.test(src),
     'the legend closes but keeps a DOM element pinned in state');
}

// ── 5. no prop is declared and never read ───────────────────────────────────
// eslint reports an unused LOCAL and says nothing about an unused destructured
// PARAMETER -- measured by the session doing this same operation on
// useTableColumns: after its last consumer went away, `onColumnPropChange` sat
// in the signature and `eslint --quiet` stayed green. A prop that dies in a
// refactor is invisible to the gate that would have caught the local it becomes.
{
  const { params, unread } = unreadParams(overlays, 'RawDataOverlays');
  ok('RawDataOverlays declares props and this guard can see them', params.length > 0,
     'the signature is not a destructuring pattern any more -- this check reads nothing');
  ok('every prop RawDataOverlays declares is read', unread.length === 0,
     'declared and never used (invisible to eslint): ' + unread.join(', '));
}

// ── 6. the interface actually shrank, and stays shrunk ───────────────────────
const call = page.slice(page.indexOf('<RawDataOverlays'), page.indexOf('/>', page.indexOf('<RawDataOverlays')));
const propCount = (call.match(/\w+=\{/g) || []).length;
ok('the RawDataOverlays call site passes at most 20 props (was 49)', propCount <= 20,
   'it passes ' + propCount + ' -- a new prop belongs in one of the two objects, not in the list');
ok('...and passes both objects', /\bov=\{overlays\}/.test(call) && /\badmin=\{admin\}/.test(call),
   'one of the grouped objects is no longer passed');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
