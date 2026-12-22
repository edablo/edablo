// SPDX-License-Identifier: AGPL-3.0-or-later
// test_time_toolbar_parity.cjs — T1472
//
// Three widgets navigate time — Timeline, Calendar, Scheduler — and the pair of
// controls they share (earlier/today/later, plus a scale switcher) had drifted on
// three axes at once: border or no border, 14px or 16px icons, and three
// different tints on the selected segment (/5 with text-accent-strong, /10, /20
// with its own border). A page holding a scheduler beside a timeline looked like
// two products, and the next time widget would have invented a fourth answer.
//
// Two of the three already agreed, which is why the shared shape is Timeline's
// and Calendar's rather than a new invention: the Scheduler was the outlier.
//
// What this pins is that there is ONE implementation and all three use it — not
// that the classes read a particular way. A gate that spells out the styling
// would have to be edited every time the styling legitimately changes, and would
// be edited into agreement with whatever drifted.
//
// Run: node frontend/scripts/test_time_toolbar_parity.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// T1653: the question is about the WIDGET, not about a FILE. This gate used to
// read `widgets/<X>/index.jsx`, so it went red the moment Scheduler's toolbar
// moved into SchedulerToolbar.jsx (7774d9fa) -- a split we require ourselves,
// because SchedulerWidget stood at 436/436 and the size ratchet forces a seam.
// Two of our own rules were pulling against each other: the size ratchet says
// "split the module", this said "keep it in index.jsx".
// Timeline is next in that queue (892/900, TimelineWidget 749/760), so all three
// widgets are read the same way now rather than fixing the one that broke.
const WIDGET_DIRS = ['widgets/Timeline', 'widgets/Calendar', 'widgets/Scheduler'];

function dirFiles(rel) {
  const root = path.join(SRC, rel);
  const out = [];
  for (const e of fs.readdirSync(root, { withFileTypes: true })) {
    if (e.isDirectory()) { out.push(...dirFiles(path.join(rel, e.name))); continue; }
    if (/\.(jsx?|cjs)$/.test(e.name)) out.push(path.join(rel, e.name));
  }
  return out;
}
// Every source file of the widget, as {rel, src}. Assertions ask "does this
// widget do X", and name the file when they can, so a failure still points
// somewhere.
const filesOf = (rel) => dirFiles(rel).map((f) => ({ rel: f, src: fs.readFileSync(path.join(SRC, f), 'utf8') }));
const anyFile = (rel, re) => filesOf(rel).find((f) => re.test(f.src));

// ── 1. the shared pieces exist and are the only implementation
ok(fs.existsSync(path.join(SRC, 'components/TimeNav.jsx')), 'TimeNav exists');
ok(fs.existsSync(path.join(SRC, 'components/Segmented.jsx')), 'Segmented exists');
const seg = rd('components/Segmented.jsx');
// DESIGN_style: a segmented control is NOT a nav row, so the selected item keeps
// a background; INSTRUKCJA: that background is bg-accent-tint/NN, never bg-accent/NN.
ok(/bg-accent-tint\/10 text-accent font-medium/.test(seg), 'the selected segment uses the accent TINT');
ok(!/bg-accent\/\d/.test(seg), 'and never bg-accent/NN (INSTRUKCJA)');
// `size` may change metrics, never colour -- otherwise "one control" quietly
// becomes two looks again, through the back door.
const sizeBlock = seg.slice(seg.indexOf('const SIZE'), seg.indexOf('}', seg.indexOf('const SIZE')) + 1);
ok(!/accent|text-fg|bg-/.test(sizeBlock.replace(/px-|py-|text-xs|text-2xs|h-\d/g, '')),
   'the size map carries metrics only, no colour');

// ── 2. all three widgets use them, and none keeps a private copy
for (const w of WIDGET_DIRS) {
  // The import is matched WITHOUT its depth: a file one directory deeper writes
  // `../../../components/TimeNav`, and pinning `../../` would fail a module that
  // is doing exactly what it should.
  ok(!!anyFile(w, /import TimeNav from '[^']*components\/TimeNav'/), `${w} imports the shared TimeNav`);
  ok(!!anyFile(w, /<TimeNav/), `${w} renders it`);
  // The tell of a private copy coming back: a bare chevron button pair in the
  // toolbar. Checked per FILE and still only inside the toolbar region, so a
  // legitimate chevron elsewhere in the widget stays legal -- the rule did not
  // get stricter, only the place it looks moved.
  const copy = filesOf(w).find(({ src }) => {
    const i = src.indexOf('data-toolbar');
    return i >= 0 && /<ChevronLeft size=\{1[46]\}/.test(src.slice(i, i + 2000));
  });
  ok(!copy, `${w} has no hand-rolled chevron left in its toolbar` + (copy ? ` (${copy.rel})` : ''));
}
// The scale switchers: Timeline and Scheduler have one; Calendar's scale lives in
// its own menu (T749), so it is named here as an exception rather than skipped.
for (const w of ['widgets/Timeline', 'widgets/Scheduler']) {
  ok(!!anyFile(w, /<Segmented size="sm"/), `${w} uses the shared segmented control for its scale`);
  const tint = anyFile(w, /bg-accent-tint\/(5|20) text-accent/);
  ok(!tint, `${w} no longer carries its own tint for the active segment` + (tint ? ` (${tint.rel})` : ''));
}

// ── 3. the old name still works, so the ten config surfaces did not have to move
const prim = rd('components/widgetConfig/PanelPrimitives.jsx');
ok(/import Segmented from "\.\.\/Segmented"/.test(prim), 'PanelPrimitives imports the shared control');
ok(/export function Seg\(\{ value, onChange, options = \[\] \}\) \{\s*\n\s*return <Segmented/.test(prim),
   'and re-exports it as Seg — one implementation, both names');
// If a second implementation reappears here, this catches it: the body must be
// the delegation and nothing else.
const segFn = prim.slice(prim.indexOf('export function Seg('), prim.indexOf('export function IcoBtn'));
ok(!/className=/.test(segFn), 'Seg holds no styling of its own any more');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
