// SPDX-License-Identifier: AGPL-3.0-or-later
// test_widget_states.cjs — T1491
//
// Three class chains stood repeated across the app: the centred empty/loading
// box (22 files), the setup-issue strip (4 widgets) and the ghost button (9
// call sites in 4 files). They are now `components/WidgetStates.jsx` and
// `btnCls` in `components/fieldDensity.js`.
//
// A de-duplication is only worth doing if it STAYS done, and it only counts as
// behaviour-preserving if the string it produces is the string that was there.
// So this file asks two things a reader cannot check by eye:
//   1. the chains live in ONE place -- a copy pasted back into a widget fails;
//   2. `btnCls` renders exactly the two strings the nine call sites had, to the
//      class, so "no visual change" is a measurement rather than a claim.
//
// The historical strings below are quoted from the tree as of 3b46bd00. If a
// deliberate change to the ghost button is ever made, this test SHOULD fail --
// that is the point of writing them down, and the fix is to update them in the
// same commit that decides it.
//
// Run: node frontend/scripts/test_widget_states.cjs
const fs = require('fs');
const path = require('path');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the primitives exist and say what they are
const states = rd('components/WidgetStates.jsx');
for (const name of ['ViewState', 'ViewEmpty', 'ViewLoading', 'SetupIssueStrip']) {
  ok(new RegExp(`export (function|const) ${name}\\b`).test(states), `WidgetStates exports ${name}`);
}
// the text belongs to the caller: a default string here would be evaluated where
// the component is DEFINED, and `t` does not exist there (the CommentsWidget trap)
ok(!/children\s*=\s*['"]/.test(states) && !/label\s*=\s*['"]/.test(states),
   'no default TEXT in the primitives -- the widgets are translated, the box is not');

// ── 2. each chain lives in exactly one file
const walk = (dir, out = []) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.jsx?$/.test(e.name)) out.push(p);
  }
  return out;
};
const files = walk(SRC);
const holders = (chain) => files.filter((f) => fs.readFileSync(f, 'utf8').includes(chain))
  .map((f) => path.relative(SRC, f));

const EMPTY = 'h-full flex items-center justify-center text-xs text-fg-faint';
const STRIP = 'px-2.5 py-1 text-2xs border-b border-line shrink-0 flex items-center gap-1.5 text-fg-faint';
const GHOST = 'inline-flex items-center gap-1 rounded-lg border border-line px-2 h-7 text-fg-2 hover:bg-surface-2';
for (const [name, chain, home] of [
  ['the empty/loading box', EMPTY, 'components/WidgetStates.jsx'],
  ['the setup-issue strip', STRIP, 'components/WidgetStates.jsx'],
]) {
  const found = holders(chain);
  ok(found.length === 1 && found[0] === home,
     `${name} lives only in ${home} (found in: ${found.join(', ') || 'nowhere'})`);
}
// the ghost button is assembled from the density map, so its literal must be
// GONE from the tree entirely -- it is not written out anywhere, not even once
ok(holders(GHOST).length === 0,
   `the ghost button is no longer written as a literal (found in: ${holders(GHOST).join(', ')})`);

// ── 3. btnCls renders exactly what those nine call sites had
const density = rd('components/fieldDensity.js');
const body = density
  .replace(/^import[^\n]*\n/gm, '')
  .replace(/export (const|function)/g, '$1');
const fn = new Function(`${body}; return { btnCls, DENSITY };`)();
ok(fn.btnCls() === GHOST,
   `btnCls() === the historical string\n      got: ${fn.btnCls()}\n      want: ${GHOST}`);
ok(fn.btnCls('inline', 'disabled:opacity-50') === GHOST + ' disabled:opacity-50',
   'btnCls with the disabled extra matches the five call sites that had it');
// the metrics come from the shared map, not from a copy inside the function
ok(fn.btnCls().includes(fn.DENSITY.inline.box) && fn.btnCls().includes(fn.DENSITY.inline.px),
   'its height and padding come from DENSITY, so changing the map moves it too');
// ...and the one documented departure: it sets no text size, because all nine
// call sites inherited theirs and adding one would be a visible change
ok(!fn.btnCls().includes('text-xs'),
   'btnCls sets no text size -- the nine call sites inherited theirs (see the comment)');

if (fails.length) {
  console.error(`FAIL test_widget_states: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_widget_states (${pass} checks)`);
