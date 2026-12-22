#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_record_stack_path.cjs
 * Regression guard for the record-stack URL grammar -- T1201.
 * Run: node frontend/scripts/test_record_stack_path.cjs   (plain node, no framework)
 *
 * Loads the REAL functions from src/utils/recordStackPath.js, which T1201 lifted
 * out of RecordHostStack so master-detail could TRUNCATE the stack without
 * rendering it. Two readers of one grammar is exactly the shape that drifts, and
 * the drift is invisible: a deep link that parses one way here and another way
 * there simply opens the wrong thing. Asserts:
 *   - round trip: buildPath(parseStack(p)) === p for record / stat / chart and mixes;
 *   - basePath is the path with every overlay segment removed -- the ONE thing
 *     master-detail relies on to clear the tower (S3);
 *   - a truncated / malformed tail stops the parse instead of inventing an entry;
 *   - a page path that merely CONTAINS a marker word is not mistaken for a stack;
 *   - the empty stack rebuilds to the base, and '/' survives.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'utils', 'recordStackPath.js');
const src = fs.readFileSync(SRC, 'utf8').replace(/export\s*\{[^}]*\}\s*;?/g, '');
const mod = {};
new Function('module', 'exports', src + '\nmodule.exports = { parseStack, buildPath };')(mod, mod);
const { parseStack, buildPath } = mod.exports;

let pass = 0, fail = 0;
const eq = (name, got, want) => {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { pass++; console.log('  PASS', name); }
  else { fail++; console.log('  FAIL', name, '\n    got  ' + g + '\n    want ' + w); }
};

// --- round trip -------------------------------------------------------------
for (const p of [
  '/oferty',
  '/oferty/r/865/12',
  '/oferty/r/865/12/r/870/3',
  '/oferty/sp/w3',
  '/oferty/r/865/12/sp/w3',
  '/oferty/cd/w9/r/865/12',
  '/workspace/databases/860/r/860/7',
]) {
  const { basePath, items } = parseStack(p);
  eq('round trip ' + p, buildPath(basePath, items), p);
}

// --- basePath: what S3 leans on --------------------------------------------
eq('basePath drops every overlay segment',
   parseStack('/oferty/r/865/12/r/870/3/sp/w3').basePath, '/oferty');
eq('basePath of a plain page is the page',
   parseStack('/oferty').basePath, '/oferty');
eq('clearing the stack rebuilds the bare page',
   buildPath(parseStack('/oferty/r/865/12/r/870/3').basePath, []), '/oferty');
eq('root survives an empty stack', buildPath(parseStack('/').basePath, []), '/');

// --- a broken tail must not invent an entry ---------------------------------
eq('record marker without a rowId stops the parse',
   parseStack('/oferty/r/865').items, []);
eq('stat marker without a widgetId stops the parse',
   parseStack('/oferty/sp').items, []);
eq('a good entry before a broken one is kept',
   parseStack('/oferty/r/865/12/r/870').items,
   [{ kind: 'record', tableId: '865', rowId: '12' }]);

// --- a marker word inside a PAGE path is not a stack ------------------------
// The parser splits on the FIRST marker segment, so a page whose own path
// contains one would swallow it as an overlay. Guard the shape that matters:
// markers are matched as whole segments, never as substrings.
eq('a segment merely containing "r" is not a marker',
   parseStack('/reports/rows').items, []);
eq('...and such a page keeps its whole path as base',
   parseStack('/reports/rows').basePath, '/reports/rows');

console.log(`\n=== ${pass} pass / ${fail} fail ===`);
process.exit(fail ? 1 : 0);
