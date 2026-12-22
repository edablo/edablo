#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stack_layout.cjs
 * Regression guard for the narrow-viewport stack transform -- T39 S2.
 * Run: node frontend/scripts/test_stack_layout.cjs   (plain node, no framework)
 *
 * Extracts the REAL function from source so it tracks the actual code
 * (same loader pattern as test_levels_chain.cjs):
 *   src/utils/stackLayout.js -> stackLayout
 * Asserts:
 *   - reading order: sorted by y, then x (row ties resolve left-to-right);
 *   - equal (y,x) pairs keep their stored order (stable sort);
 *   - every item goes full width: x=0, w=cols, minW=cols;
 *   - h and other props (i, static) are preserved verbatim;
 *   - resizeHandles are cleared (stack mode is live-only);
 *   - the input array and its items are NOT mutated;
 *   - empty input -> empty output.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/stackLayout.js'), 'utf8');
const code = src.replace(/export function/g, 'function');
// IIFE scope: a bare eval'd `function` declaration leaks into THIS scope and
// collides with the destructuring const -- wrap so nothing escapes.
const { stackLayout } = eval('(function(){' + code + '\n;return { stackLayout };})()');

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) { pass++; }
  else { fail++; console.error('FAIL: ' + name); }
}

const COLS = 24;
const input = [
  { i: 'b', x: 12, y: 0, w: 12, h: 4, resizeHandles: ['s', 'e'] },
  { i: 'a', x: 0,  y: 0, w: 12, h: 6, resizeHandles: ['s'] },
  { i: 'd', x: 0,  y: 8, w: 24, h: 3, static: true, resizeHandles: [] },
  { i: 'c', x: 6,  y: 4, w: 18, h: 5, resizeHandles: ['s', 'e', 'w'] },
];
const snapshot = JSON.stringify(input);
const out = stackLayout(input, COLS);

// reading order: (y, x) -> a(0,0), b(0,12), c(4,6), d(8,0)
assert('order follows y then x', out.map(l => l.i).join(',') === 'a,b,c,d');

// full width + left edge on every item
assert('every item x=0',      out.every(l => l.x === 0));
assert('every item w=cols',   out.every(l => l.w === COLS));
assert('every item minW=cols', out.every(l => l.minW === COLS));

// heights and identity preserved verbatim
assert('h preserved', out.find(l => l.i === 'a').h === 6
                   && out.find(l => l.i === 'c').h === 5);
assert('static preserved', out.find(l => l.i === 'd').static === true);

// resize handles dropped (live-only mode, nothing draggable)
assert('resizeHandles cleared', out.every(l => Array.isArray(l.resizeHandles) && l.resizeHandles.length === 0));

// input untouched (pure transform: .slice() + spread copies)
assert('input not mutated', JSON.stringify(input) === snapshot);
assert('items are copies', out.every(l => !input.includes(l)));

// stable order for identical (y,x)
const twins = [
  { i: 'first',  x: 0, y: 0, w: 6, h: 2 },
  { i: 'second', x: 0, y: 0, w: 6, h: 2 },
];
assert('equal (y,x) keeps stored order',
  stackLayout(twins, COLS).map(l => l.i).join(',') === 'first,second');

// empty input
assert('empty input -> empty output', stackLayout([], COLS).length === 0);

console.log('stack_layout: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
