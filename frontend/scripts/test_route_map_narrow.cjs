#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_route_map_narrow.cjs (T1459)
 *
 * The route map on a phone showed a route it had just computed, out of frame.
 * Two independent causes, both guarded here.
 *
 * FRAMING. fitBounds ran once per PLAN, and the ResizeObserver only called
 * invalidateSize -- so when the widget stacked (narrow) and the map went from
 * full width to half height, the centre and zoom from the first fit stayed:
 * eight pins in one blob on an empty map. The fix keeps the plan's bounds,
 * observes the MAP element (the root keeps its size when the stack splits it,
 * so the resize that mattered was the one nothing watched), and re-frames after
 * invalidateSize -- but only while nobody has taken the map by hand, because a
 * re-frame that overrules a pinch is a worse bug than the one being fixed.
 *
 * ROOM. At 390 px the map got h-1/2 of a 336 px widget: ~127 px, most of it the
 * zoom control. The toolbar did not wrap, so "Plan again" broke inside its own
 * button and the total distance -- the one number a driver came for -- was
 * clipped. The map now has a floor, the toolbar wraps, the date stamp steps
 * aside on narrow and the totals move to the list header where there is a line
 * for them.
 *
 * Measured in headless Chromium (iPhone 13) on a reproduction of the stacked
 * widget, before and after:  map 127 -> 180 px, toolbar 55 -> 41 px (the second
 * line is gone), totals clipped -> not clipped, widget overflow 0 -> 0.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'widgets', 'RouteMap');
const read = (f) => fs.readFileSync(path.join(SRC, f), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };
// Slice by two anchors rather than a balanced-paren pattern: these files hold JSX
// with arrow functions, and `[^>]*` / `[^)]*` stop at the first character inside
// them -- twice today a guard failed on correct code for exactly that reason.
const between = (s, a, b) => { const i = s.indexOf(a); if (i < 0) return ''; const j = s.indexOf(b, i); return j < 0 ? s.slice(i) : s.slice(i, j); };

const hook = read('useLeafletRoute.js');
const idx = read('index.jsx');
// T2021: the toolbar moved to its own file to keep RouteMapWidget under its size cap.
const tb = read('RouteToolbar.jsx');

// ── framing ───────────────────────────────────────────────────────────────────
ok('the plan\'s bounds are kept for a re-frame', /boundsRef\.current = bounds/.test(hook), 'bounds are not stored');
ok('the MAP element is observed, not only the widget root',
   /ro\.observe\(mapEl\.current\)/.test(hook), 'ResizeObserver never watches mapEl');
ok('...and the root still is (it decides `narrow`)',
   /ro\.observe\(rootRef\.current\)/.test(hook), 'root no longer observed');
ok('a resize re-frames, debounced', /setTimeout\(\(\) => refitRef\.current\(map\), \d+\)/.test(hook),
   'no debounced refit in the observer');
// T2040: other early-outs may PRECEDE the guard (`!alive(map) ||`, the unmount
// guard) -- what must hold is that the user guard and the bounds guard are there.
ok('a hand on the map stops the re-frame',
   /if \((?:.*\|\| )?userMovedRef\.current \|\| !boundsRef\.current\.length\) return;/.test(hook), 'refit has no user guard');
ok('...and a drag counts as a hand', /map\.on\('dragstart'/.test(hook), 'dragstart not watched');
ok('...and a zoom counts only when it is not OUR fit',
   /map\.on\('zoomstart', \(\) => \{ if \(!fittingRef\.current\)/.test(hook), 'zoomstart guard missing');
ok('our own fit marks itself', /fittingRef\.current = true;/.test(hook), 'fitNow does not mark');
ok('a NEW plan earns a new frame', /userMovedRef\.current = false;/.test(hook), 'the guard is never reset');
ok('the observer reaches refit through a ref (the effect mounts once)',
   /const refitRef = useRef\(refit\);/.test(hook), 'refit named directly in a [] effect');

// ── room ──────────────────────────────────────────────────────────────────────
const bar = between(tb, '<div data-toolbar', '>');
ok('the toolbar wraps', /flex-wrap/.test(bar), bar.slice(0, 120));
const mapDiv = between(idx, "<div className={narrow ? 'shrink-0", '<div ref={mapEl}');
const mapOwn = between(idx, '<div ref={mapEl}', 'onMouseDown');
ok('the element Leaflet writes its classes on keeps ONE className (T2396)',
   /className="/.test(mapOwn) && !/className=\{/.test(mapOwn), mapOwn.slice(0, 160));
ok('the map has a floor when the widget is stacked', /min-h-\[180px\]/.test(mapDiv), mapDiv.slice(0, 160));
ok('...and still takes the free space when it is not', /min-h-0 flex-1/.test(mapDiv), mapDiv.slice(0, 160));
ok('the date stamp steps aside on narrow', /sameAsSaved && !narrow/.test(tb), 'stamp not gated on narrow');
ok('the toolbar totals step aside on narrow', /\{result && !narrow && \(/.test(tb), 'toolbar totals not gated');
ok('...and reappear in the list header there', /narrow && result && \(/.test(idx), 'list header has no totals');
// One spelling of a number the driver acts on.
ok('the totals have ONE source', (idx.match(/const totalsText =/g) || []).length === 1
   && ((idx + tb).match(/[^=]\{totalsText\}/g) || []).length === 2,   // [^=]: the prop that hands it to RouteToolbar is not a place it is SHOWN
   'totalsText: ' + (idx.match(/totalsText/g) || []).length + ' mention(s)');
ok('...and no second copy of the formatting survived',
   !/fmtDistance\(result\.total_distance_m\)\{result\.total_duration_s/.test(idx), 'inline totals still built in JSX');

console.log('\n=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
