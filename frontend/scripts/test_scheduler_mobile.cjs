// SPDX-License-Identifier: AGPL-3.0-or-later
// test_scheduler_mobile.cjs — T1458
//
// Measured before the change, iPhone 13 (390px), sandbox x_t1307sched:
//   grid 640px inside a 348px viewport = 1.84 screens of sideways scrolling
//   scrolled to the end, the first resource label sits at left = -271px, OFF SCREEN
//   the range label "Monday, September 7" is truncated
// A scheduler whose row labels leave the screen answers "when" and stops
// answering "whose" — which is the question the widget exists for.
//
// Pinned here as RULES, because each has a way of quietly coming undone:
// a sticky cell loses its background and the rows show through it; a sticky cell
// loses its z-index and the blocks scroll over it; the narrow date format gets
// "simplified" back into the long one.
//
// Run: node frontend/scripts/test_scheduler_mobile.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// T1654: every rule below is about a WIDGET, so each reads the widget's whole
// DIRECTORY rather than its index.jsx. Measured before the change: moving ONE of
// the two sticky cells into a sibling component -- behaviour identical, which is
// what the function-size ratchet pushes every growing widget to do -- turned this
// file red with "found 1". A gate that fails on a correct refactor teaches its
// reader that red means "look at the gate", which is the opposite of the job.
const widgetSrc = (name) => {
  const root = path.join(SRC, 'widgets', name);
  const out = [];
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const full = path.join(d, e.name);
      if (e.isDirectory()) walk(full);
      else if (/\.(js|jsx)$/.test(e.name)) out.push(fs.readFileSync(full, 'utf8'));
    }
  };
  walk(root);
  return out.join(String.fromCharCode(10));
};
const sched = widgetSrc('Scheduler');
const matrix = widgetSrc('Matrix');
const route = widgetSrc('RouteMap');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── the resource column stays while the grid scrolls sideways
const stickyCells = (sched.match(/className="sticky left-0 z-10 shrink-0[^"]*" style=\{\{ width/g) || []);
ok(stickyCells.length === 2, `both resource cells are sticky — header and body (found ${stickyCells.length})`);
// T2602: one width for both, or the ticks stand beside their blocks
ok((sched.match(/laneColumnPx\(resources, window\.innerWidth\)/g) || []).length === 2, 'the head and the rows take the same width');
// A sticky cell without its own background lets the rows scroll THROUGH it, which
// looks like a rendering fault rather than a fixed column.
ok(stickyCells.every((c) => /bg-surface/.test(c)), 'and each carries its own background');
// ...and above the blocks, or the blocks scroll over the names.
ok(stickyCells.every((c) => /z-10/.test(c)), 'and a z-index that keeps it above the plot');
ok(/sticky top-0 z-20 flex bg-surface/.test(sched), 'the header row sits above the sticky column it crosses');

// ── the toolbar wraps below md, the convention T711 set
ok(/data-toolbar className="flex flex-wrap md:flex-nowrap/.test(sched), 'the scheduler toolbar wraps below md');
ok(/data-toolbar className="flex flex-wrap/.test(route), 'the route map toolbar wraps as well');

// ── the date is the only thing saying WHAT you are looking at
ok(/const fmtRangeNarrow =/.test(sched), 'there is a narrow date format');
ok(/\(narrow \? fmtRangeNarrow : fmtRange\)\(scale, win\)/.test(sched), 'and the label picks between the two');
ok(/const narrow = useNarrowViewport\(\)/.test(sched), 'narrow comes from the shared hook, not a width read');
// A DIFFERENT FORMAT is render logic, which DOCS_mobile says goes through the
// hook; a different LOOK would have been a Tailwind class. The distinction is the
// reason this is not `md:hidden` on two spans.
ok(/weekday: 'short'/.test(sched) && /weekday: 'long'/.test(sched),
   'both forms exist — short on a phone, long on a desktop');

// ── the matrix shows more than one column on a phone
ok(/min-w-\[120px\] md:min-w-\[160px\]/.test(matrix), 'matrix columns are narrower below md');
ok((matrix.match(/min-w-\[120px\] md:min-w-\[160px\]/g) || []).length === 2,
   'on the header cell AND the body cell, or the two disagree and the table jumps');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
