#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2508: (1) the footer adds up the rows a search leaves, (3) the list behind a number has columns. */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const HOOKS = path.join(__dirname, '..', 'src', 'hooks');
const searchScope = requireExport(path.join(HOOKS, 'useSearchScope.js'), 'searchScope');
const defaultDrillColumns = requireExport(path.join(HOOKS, 'useDrillColumns.js'), 'defaultDrillColumns');
const hasOwnColumns = requireExport(path.join(HOOKS, 'useDrillColumns.js'), 'hasOwnColumns');
let failed = 0;
const ok = (n, c, d) => { if (!c) failed++; console.log((c ? 'PASS  ' : 'FAIL  ') + n + (c ? '' : '  -- ' + JSON.stringify(d))); };
const rows = [{ original: { Id: 9 } }, { original: { Id: 4 } }];
ok('no search: the scope is passed on', searchScope('', rows, null) === null && searchScope('  ', rows, [1]).length === 1);
ok('a search: exactly the rows left, in a fixed order', JSON.stringify(searchScope('x', rows, [4, 9, 12])) === '[4,9]');
ok('a search that finds nothing is no rows, not all rows', JSON.stringify(searchScope('x', [], null)) === '[]');
const f = (id, title, uidt = 'SingleLineText', primary = false) => ({ id: 'field_' + id, title, uidt, primary });
const fields = [f(1, 'Note', 'LongText'), f(2, 'Photo', 'Attachment'), f(3, 'Name', 'SingleLineText', true), ...[4, 5, 6, 7, 8, 9, 10].map((n) => f(n, 'C' + n)), f(11, 'Amount', 'Number'), f(12, 'State', 'SingleSelect')];
const d = defaultDrillColumns(fields, { field: 'Amount', filters: { conditions: [{ type: 'group', conditions: [{ field: 'field_12' }] }] } });
const shown = d.colOrder.filter((id) => d.columns[id].visible);
ok('name first, then the summed field and the filtered one', shown.slice(0, 3).join() === 'field_3,field_11,field_12', shown);
ok('seven columns, no long text, no files', shown.length === 7 && !shown.includes('field_1') && !shown.includes('field_2'), shown);
ok('every other field is there to be switched on', d.colOrder.length === fields.length && d.columns.field_1.visible === false);
ok('no fields yet: no columns invented', defaultDrillColumns([], {}) === null);
ok('a list with columns of its own keeps them', hasOwnColumns({ columns: { field_1: { visible: true } } }) && hasOwnColumns({ colOrder: ['field_1'] }) && !hasOwnColumns({}));
console.log(failed + ' failed');
process.exit(failed ? 1 : 0);
