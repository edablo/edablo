#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_display_order.cjs  (T1866)
 * Run: node frontend/scripts/test_display_order.cjs   (plain node, no framework)
 *
 * The master-detail shell opens visIds[0], and prev/next walks the same list.
 * Both lists came from `table.getFilteredRowModel()`, which in TanStack is the
 * model BEFORE sorting -- so a card list sorted A->Z opened whatever record sat
 * first in Baserow's data order (measured 2026-10-13, Northwind "Panel Pracownika").
 *
 * Two halves:
 *   1. behaviour of the REAL utils/displayOrder.js (loaded from source, not copied):
 *      flat order, grouped order (tree wins over the flat model), collapse ignored;
 *   2. source: no row-id reader goes back to getFilteredRowModel() -- the bug was
 *      a reasonable-looking call, so the guard is on the call itself.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs   = require('fs');
const path = require('path');
const NL   = String.fromCharCode(10);
const SRC  = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
const ok = (cond, msg) => { if (cond) pass++; else { fail++; console.error('FAIL: ' + msg); } };
const eq = (a, b, msg) => ok(JSON.stringify(a) === JSON.stringify(b),
  msg + '  (got ' + JSON.stringify(a) + ', want ' + JSON.stringify(b) + ')');

const src = fs.readFileSync(path.join(SRC, 'utils/displayOrder.js'), 'utf8')
  .replace(/export function/g, 'function');
const { displayOrderIds } = new Function(src + NL + 'return { displayOrderIds };')();

const row = (Id) => ({ original: { Id } });

// 1a. flat: the order of the rows handed in (getRowModel = sorted), nulls dropped
eq(displayOrderIds([row(7), row(3), { original: {} }, row(9)], null), [7, 3, 9],
  'flat list keeps the given (sorted) order');
eq(displayOrderIds([{ original: { id: 5 } }], null), [5], 'lower-case id accepted');
eq(displayOrderIds(null, null), [], 'no rows -> empty');

// 1b. grouped: the tree decides (groups reorder rows), nested levels walked
const tree = [
  { pathKey: 'a', rows: [row(4), row(1)], children: null },
  { pathKey: 'b', rows: [row(2), row(8)], children: [
      { pathKey: 'b|x', rows: [row(8)], children: null },
      { pathKey: 'b|y', rows: [row(2)], children: null },
  ] },
];
eq(displayOrderIds([row(1), row(2), row(4), row(8)], tree), [4, 1, 8, 2],
  'grouped list follows the tree, not the flat model');

// 1c. collapse is not consulted: a collapsed group still holds its records
const collapsed = [{ pathKey: 'a', rows: [row(6)], children: null, isCollapsed: true }];
eq(displayOrderIds([row(6)], collapsed), [6], 'collapsed group still contributes');
eq(displayOrderIds([row(1), row(2)], []), [1, 2], 'empty tree falls back to flat rows');

// 2. source guard: the id readers use the helper, none reads the pre-sort model
const readers = ['widgets/ListView/index.jsx', 'components/TableGrid.jsx'];
for (const rel of readers) {
  const s = fs.readFileSync(path.join(SRC, rel), 'utf8');
  ok(/displayOrderIds\(/.test(s), rel + ' reports row ids through displayOrderIds()');
  const code = s.split(NL).filter((l) => !/^\s*\/\//.test(l)).join(NL);
  ok(!/getFilteredRowModel\(\)/.test(code),
    rel + ' must not read getFilteredRowModel() for row ids (PRE-sort in TanStack, T1866)');
}

console.log(`test_display_order: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
