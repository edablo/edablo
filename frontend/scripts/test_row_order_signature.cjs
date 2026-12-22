#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_row_order_signature.cjs -- T1211.
 *
 * The cell cursor is a POSITION ({ri,ci}), not a record. Sorting, filtering or
 * grouping reorders the rows and leaves the cursor pointing at a DIFFERENT
 * record -- measured on sandbox table 1106: record 4 before the sort, record 6
 * after, with no click in between. Worse than cosmetic, because the fill handle
 * writes to those same positions: the highlight is exactly where the write will
 * land, so the UI never looks wrong while doing the wrong thing.
 *
 * the maintainer's call (2026-08-27): the cursor DISAPPEARS on a reorder rather than
 * following the record.
 *
 * This guards the mechanism that decides "did the order change", which has to
 * separate two things that both hand React a brand-new array:
 *   a REORDER   (sort/filter/group)  -> clear the cursor
 *   a DATA EDIT (same rows, new values) -> leave it alone, or the grid would
 *                                          drop the cursor on every keystroke
 *
 * Pulls the REAL function out of the hook rather than restating it, so a change
 * to the hashing cannot pass here and fail in the app.
 *
 * It used to pull it out by CUTTING THE SOURCE at the text `export function
 * rowOrderSignature` and at the next `\n}\n`. That worked and was fragile in a
 * specific way: useCellSelection.js sits at 877 of its 900-line cap and its hook
 * is 823 of 823, so the next change to this file MUST move code out -- and the
 * moment `rowOrderSignature` moves, the cut misses and this file reports
 * "rowOrderSignature not found", which reads like the cursor logic was deleted
 * rather than like the test lost its anchor. Measured 2026-09-12 across the whole
 * population: 37 of 37 harnesses written this way break on that seam (T1655).
 * src_module.cjs follows the export instead of cutting for it, so a split file,
 * a re-export and a bare `export { X }` all still hand back the same function.
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src', 'hooks', 'useCellSelection.js');
const rowOrderSignature = requireExport(SRC, 'rowOrderSignature');

let PASS = 0, FAIL = 0;
const chk = (label, cond, detail) => {
  if (cond) { PASS++; console.log('  ok   ' + label); }
  else { FAIL++; console.log('  FAIL ' + label + (detail !== undefined ? '  ' + JSON.stringify(detail) : '')); }
};

const rows = (...ids) => ids.map(id => ({ type: 'row', row: { original: { Id: id, Name: 'n' + id } } }));

// —— the reorder cases: these MUST change the signature ——
const base = rows(1, 2, 3, 4, 5);
chk('same order -> same signature', rowOrderSignature(base) === rowOrderSignature(rows(1, 2, 3, 4, 5)));
chk('sorted the other way -> differs', rowOrderSignature(base) !== rowOrderSignature(rows(5, 4, 3, 2, 1)));
chk('two rows swapped -> differs', rowOrderSignature(base) !== rowOrderSignature(rows(1, 3, 2, 4, 5)));
chk('a row filtered out -> differs', rowOrderSignature(base) !== rowOrderSignature(rows(1, 2, 4, 5)));
chk('a row appended -> differs', rowOrderSignature(base) !== rowOrderSignature(rows(1, 2, 3, 4, 5, 6)));

// —— the case that must NOT clear the cursor ——
const edited = rows(1, 2, 3, 4, 5);
edited[2].row.original.Name = 'changed while the user was typing';
chk('a cell edited, order intact -> SAME signature (cursor survives)',
    rowOrderSignature(base) === rowOrderSignature(edited));

// —— identity, not position: ids are what is hashed ——
chk('different ids, same length -> differs', rowOrderSignature(rows(1, 2, 3)) !== rowOrderSignature(rows(7, 8, 9)));
chk('the separator does its job: [1,23] != [12,3]',
    rowOrderSignature(rows(1, 23)) !== rowOrderSignature(rows(12, 3)));

// —— group headers take part, because collapsing one reorders the list ——
const g = (key) => ({ type: 'group', group: { pathKey: key } });
chk('group headers are part of the order',
    rowOrderSignature([g('a'), ...rows(1, 2)]) !== rowOrderSignature([g('b'), ...rows(1, 2)]));
chk('a group collapsed (its rows gone) -> differs',
    rowOrderSignature([g('a'), ...rows(1, 2)]) !== rowOrderSignature([g('a')]));

// —— shapes the grid can legitimately hand us ——
chk('empty list is stable', rowOrderSignature([]) === rowOrderSignature([]));
chk('null is treated as empty, not a crash', rowOrderSignature(null) === rowOrderSignature([]));
chk('lowercase id is honoured when Id is absent',
    rowOrderSignature([{ type: 'row', row: { original: { id: 9 } } }])
    === rowOrderSignature([{ type: 'row', row: { original: { Id: 9 } } }]));
chk('an unrecognised item falls back to its index, so a reorder still shows',
    rowOrderSignature([{}, ...rows(1)]) !== rowOrderSignature([...rows(1), {}]));

console.log('');
console.log(PASS + ' passed, ' + FAIL + ' failed');
process.exit(FAIL ? 1 : 0);
