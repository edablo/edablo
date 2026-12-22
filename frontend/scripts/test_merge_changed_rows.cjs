#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_merge_changed_rows.cjs
 * T1984: a row-level change is MERGED into the loaded rows instead of
 * re-reading the table. Runs the REAL src/utils/mergeChangedRows.js.
 * Run: node frontend/scripts/test_merge_changed_rows.cjs
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src', 'utils', 'mergeChangedRows.js');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra).slice(0, 200))); };

const mergeChangedRows = requireExport(SRC, 'mergeChangedRows');
const ROW_MERGE_MAX = requireExport(SRC, 'ROW_MERGE_MAX');
const planRowEvent = requireExport(SRC, 'planRowEvent');
const runRowEvent = requireExport(SRC, 'runRowEvent');
ok('the real module loaded', typeof mergeChangedRows === 'function' && ROW_MERGE_MAX === 300, ROW_MERGE_MAX);

const ids = (rows) => rows.map(r => r.Id).join(',');
const A = { Id: 1, n: 'a' }, B = { Id: 2, n: 'b' }, C = { Id: 3, n: 'c' };
const prev = [A, B, C];

let out = mergeChangedRows(prev, [{ Id: 2, n: 'B!' }], [2], []);
ok('a changed row is replaced IN PLACE', ids(out) === '1,2,3' && out[1].n === 'B!', out);
ok('untouched rows are the SAME objects (React keeps them)', out[0] === A && out[2] === C, out);

out = mergeChangedRows(prev, [], [2], []);
ok('a changed row that no longer qualifies (filter/scope) is removed', ids(out) === '1,3', out);

out = mergeChangedRows(prev, [{ Id: 9, n: 'new' }], [9], []);
ok('a created / newly matching row is appended', ids(out) === '1,2,3,9', out);

out = mergeChangedRows(prev, [], [], [1, 3]);
ok('deleted ids are removed', ids(out) === '2', out);

out = mergeChangedRows(prev, [{ Id: 3, n: 'c2' }, { Id: 8, n: 'x' }], [3, 8, 2], [1]);
ok('mixed: update in place, append new, drop non-matching and deleted', ids(out) === '3,8' && out[0].n === 'c2', out);

out = mergeChangedRows(null, [{ Id: 5 }], [5], []);
ok('no rows loaded yet -> just the fetched rows', ids(out) === '5', out);

out = mergeChangedRows([{ id: 1, n: 'lower' }], [{ id: 1, n: 'L' }], ['1'], []);
ok('lower-case id and string ids match too', out.length === 1 && out[0].n === 'L', out);

// --- planRowEvent: when may an event be applied row by row? ---------------
ok('table-only event -> null (full reload)', planRowEvent({ table: 1 }, prev) === null);
ok('rows not loaded yet -> null (full reload)', planRowEvent({ table: 1, changed: [1] }, null) === null);
let p = planRowEvent({ table: 1, changed: [1, '2'], deleted: [3] }, prev);
ok('row event -> plan with numeric ids', p && p.changed.join() === '1,2' && p.deleted.join() === '3', p);
p = planRowEvent({ table: 1, changed: [1, 7] }, prev, [1, 2]);
ok('scoped widget: a row outside the host scope is not read', p && p.changed.join() === '1', p);
p = planRowEvent({ table: 1, changed: Array.from({ length: ROW_MERGE_MAX + 1 }, (_, i) => i) }, prev);
ok('over ROW_MERGE_MAX -> null (full reload)', p === null, p);

// --- runRowEvent: read only the named rows, then commit the merge ----------
(async () => {
  let asked = null, committed = null;
  await runRowEvent({ changed: [2], deleted: [] }, () => prev,
    (csv) => { asked = csv; return Promise.resolve({ list: [{ Id: 2, n: 'B2' }] }); },
    (m) => { committed = m; });
  ok('reads ONLY the changed ids', asked === '2', asked);
  ok('...and commits the merged rows', committed && ids(committed) === '1,2,3' && committed[1].n === 'B2', committed);

  asked = null; committed = null;
  await runRowEvent({ changed: [], deleted: [1] }, () => prev,
    () => { asked = 'called'; return Promise.resolve({ list: [] }); }, (m) => { committed = m; });
  ok('deletes only -> no read at all', asked === null, asked);
  ok('...the row is removed', committed && ids(committed) === '2,3', committed);

  committed = 'untouched';
  await runRowEvent({ changed: [2], deleted: [] }, () => prev,
    () => Promise.reject(new Error('net')), (m) => { committed = m; });
  ok('a failed read commits nothing (no blanking)', committed === 'untouched', committed);

  console.log('\n' + pass + ' passed, ' + fail + ' failed');
  process.exit(fail ? 1 : 0);
})();
