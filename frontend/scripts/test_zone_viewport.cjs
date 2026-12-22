#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_zone_viewport.cjs
 * Regression guard for the row-virtualizer scroll binding predicate -- T1204.
 * Run: node frontend/scripts/test_zone_viewport.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/hooks/useShellStickyHeader.js -> zoneIsOwnViewport, pickRowScroller
 *
 * Why this guard exists. `row-virt-degraded` fired on LIVE across seven releases
 * because the binding asked "does the zone overflow at all?" instead of "is the
 * zone the viewport the rows are windowed against". At height Auto the zone grows
 * to its own content and, mid-growth, overflows by ~1.4% -- enough to pass a bare
 * scrollHeight > clientHeight test, so the shell binding was withheld and the
 * virtualizer windowed against a 26000px "viewport" in which every row is
 * visible. The window became the whole dataset.
 *
 * Every number below is MEASURED, on sandbox table 1106 (500 rows), 2026-08-27,
 * two pages differing only in height mode.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'hooks', 'useShellStickyHeader.js'), 'utf8');
const m = src.match(/export const ZONE_VIEWPORT_RATIO[\s\S]*?export function zoneIsOwnViewport\([\s\S]*?\n}/);
if (!m) { console.error('FAIL: could not extract zoneIsOwnViewport from source'); process.exit(1); }
const zoneIsOwnViewport = new Function(
  m[0].replace(/export const /g, 'const ').replace(/export function /g, 'function ') +
  '\nreturn zoneIsOwnViewport;')();

let pass = 0, fail = 0;
const check = (name, cond, detail) => {
  if (cond) { pass++; console.log('  ok  ' + name); }
  else { fail++; console.log('FAIL  ' + name + (detail ? '\n      ' + detail : '')); }
};
const zone = (scrollHeight, clientHeight) => ({ scrollHeight, clientHeight });

// -- THE bug: Auto height, zone grown to its own content, mid-growth overflow ---
check('Auto mid-growth (26433/26061) is NOT the viewport -> shell binding',
  zoneIsOwnViewport(zone(26433, 26061)) === false,
  'this is the measured state in which the window became the whole dataset');
check('Auto settled (26061/26061) is NOT the viewport',
  zoneIsOwnViewport(zone(26061, 26061)) === false);

// -- Real inner scrollers must KEEP the zone binding ---------------------------
check('Fixed cap 350 (26060/350) IS the viewport -> zone binding',
  zoneIsOwnViewport(zone(26060, 350)) === true,
  'measured healthy case: window stayed at 27 rows');
check('full-bleed (26060/741) IS the viewport',
  zoneIsOwnViewport(zone(26060, 741)) === true);
check('a Fixed cap TALLER than the window (26060/1200) is still the viewport',
  zoneIsOwnViewport(zone(26060, 1200)) === true,
  'the predicate must not need the shell to answer this');

// -- Boundary: the ratio is what separates them, not the bare overflow ----------
check('overflow of exactly the ratio does not qualify',
  zoneIsOwnViewport(zone(1250, 1000)) === false);
check('overflow just past the ratio qualifies',
  zoneIsOwnViewport(zone(1251, 1000)) === true);
check('a 1.4% overflow never qualifies, at any size',
  [ [1014, 1000], [10140, 10000], [26433, 26061] ].every(([s, c]) => zoneIsOwnViewport(zone(s, c)) === false));

// -- Degenerate inputs ---------------------------------------------------------
check('no zone -> false, never a crash', zoneIsOwnViewport(null) === false);
check('zero-height zone -> false', zoneIsOwnViewport(zone(0, 0)) === false);
check('no overflow at all -> false', zoneIsOwnViewport(zone(500, 500)) === false);
check('tiny box with big content is a viewport', zoneIsOwnViewport(zone(500, 20)) === true);


// == T1627: the same decision, one level up -- pickRowScroller ==================
// zoneIsOwnViewport answers a question about PIXELS, and pixels cannot tell a
// Fixed 350px scroller from an Auto zone caught halfway through growing to its
// content: both are a short box in front of tall content. The widget knows which
// one it is (`autoHeight && !fullBleed` -> the height cap is Infinity -> the zone
// grows), so the decision takes that as an input instead of guessing.
//
// Measured on LIVE 2026-09-08 (northwind/pg_11fdc7, 140px rows, group expanded):
// zone ~1700px against ~110000px of content -> ratio 65 -> "this zone IS a
// scroller" -> binding on the zone at the exact moment the zone grew to full
// height -> window = all 787 items -> 400-row cap -> row-virt-degraded, on a
// build that already carried T1204.
const m2 = src.match(/export function findShellScroller\([\s\S]*?\n}/);
const m3 = src.match(/export function pickRowScroller\([\s\S]*?\n}/);
if (!m2 || !m3) { console.error('FAIL: could not extract pickRowScroller/findShellScroller from source'); process.exit(1); }
const pickRowScroller = new Function('getComputedStyle', 'document',
  [m2[0], m[0], m3[0]].join('\n').replace(/export const /g, 'const ').replace(/export function /g, 'function ') +
  '\nreturn pickRowScroller;');

// Minimal DOM: a shell that scrolls, the widget's own overflow-hidden wrapper
// (which the walk must skip), and the grid's scroll zone inside it.
function fixture(zoneGeom) {
  const body = { tag: 'body', parentElement: null, overflowY: 'visible' };
  const shell = { tag: 'shell', parentElement: body, overflowY: 'auto' };
  const wrap  = { tag: 'wrap',  parentElement: shell, overflowY: 'hidden' };
  const zone  = { tag: 'zone',  parentElement: wrap, overflowY: 'auto', ...zoneGeom };
  const pick = pickRowScroller((el) => ({ overflowY: el.overflowY }), { body });
  return { shell, zone, pick };
}
const midGrowth = { scrollHeight: 110180, clientHeight: 1700 };   // LIVE, group just expanded
const settled   = { scrollHeight: 110180, clientHeight: 110180 }; // LIVE, growth finished
const fixedCap  = { scrollHeight: 26060,  clientHeight: 350 };    // healthy Fixed scroller

{
  const f = fixture(midGrowth);
  check('Auto mid-growth binds to the SHELL, not the zone (the LIVE regression)',
    f.pick(f.zone, true) === f.shell,
    'geometry says ratio 65 = scroller; the config says this zone cannot scroll at all');
}
{
  const f = fixture(settled);
  check('Auto settled binds to the shell (unchanged by T1627)',
    f.pick(f.zone, true) === f.shell);
}
{
  const f = fixture(fixedCap);
  check('Fixed cap keeps the ZONE binding -- config says nothing, geometry decides',
    f.pick(f.zone, false) === null,
    'the shell binding must not swallow a widget that really does scroll inside');
}
{
  const f = fixture(midGrowth);
  check('the SAME geometry under Fixed still reads as a zone scroller',
    f.pick(f.zone, false) === null,
    'proves the new input is what separates the two, not a changed threshold');
}
{
  const f = fixture({ scrollHeight: 400, clientHeight: 400 });
  check('a short Fixed table that does not overflow falls through to the shell',
    f.pick(f.zone, false) === f.shell);
}
check('no zone -> null, never a crash', fixture(midGrowth).pick(null, true) === null);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
