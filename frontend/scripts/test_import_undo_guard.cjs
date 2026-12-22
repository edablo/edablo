#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T2440 -- the import's Undo does not delete silently what somebody added after
 * the import. The REAL importUndo.js and createFields.js run against a fake
 * server: a table the import created is deleted only when nothing moved since
 * (no rows added or changed, no field added) or on an explicit force; fields
 * the import created go only when nobody entered values in them; Ctrl+Z, which
 * cannot ask, says why and changes nothing, and its redo is then a no-op.
 *   node frontend/scripts/test_import_undo_guard.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const ROOT = path.resolve(__dirname, '..', '..');

let pass = 0, fail = 0;
const ok = (w, c, d) => { if (c) { pass++; console.log('PASS  ' + w); } else { fail++; console.log('FAIL  ' + w + '  -- ' + JSON.stringify(d ?? '')); } };

const calls = [], toasts = [], stack = [];
let server = {};   // what changes-since answers
const inject = {
  apiGet: async (u) => { calls.push('GET ' + u); return u.includes('since=') ? { ...server.now } : { ...server.base }; },
  apiPost: async (u) => { calls.push('POST ' + u); return {}; },
  apiPatch: async (u) => { calls.push('PATCH ' + u); return {}; },
  apiDelete: async (u) => { calls.push('DELETE ' + u); return {}; },
  bulkDeleteBrRows: async (t, ids) => { calls.push('ROWS-DELETE ' + ids.join(',')); },
  bulkPatchBrRows: async () => ({}),
  restoreBrRows: async (t, ids) => { calls.push('ROWS-RESTORE ' + ids.join(',')); },
  invalidateRecord: () => {},
  notifyRowsStale: () => {},
  undoStore: { recordAction: (a) => stack.push(a) },
  showToast: (m) => toasts.push(m),
};
const U = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/importUndo.js'), { inject });
if (U.__error) { console.log('FAIL  could not load importUndo.js: ' + U.__error); process.exit(1); }
const tick = () => new Promise((r) => setTimeout(r, 0));
const deleted = () => calls.filter((c) => c.startsWith('DELETE'));
const reset = (base, now) => { calls.length = 0; toasts.length = 0; stack.length = 0; server = { base, now }; };
const BASE = { now: '2026-12-17T12:00:00+00:00', rows: 6, field_ids: [1, 2, 3] };

(async () => {
  // 1. a table the import made, nobody touched it -> deleted
  reset(BASE, { ...BASE, rows_added: 0, rows_changed: 0, rows_with_new_values: 0 });
  let g = U.recordImportUndo({ tableId: 9, createdIds: [], updates: [], createdTable: { id: 9, name: 'T' } });
  await tick(); await g.revert();
  ok('untouched table: undo deletes it', deleted().length === 1 && g.undone, calls);
  ok('the check asked the server with the baseline time', calls.some((c) => /changes-since\?since=2026-12-17/.test(c)), calls);

  // 2. a row was added in another tab -> refused with the count, nothing deleted
  reset(BASE, { ...BASE, rows: 7, rows_added: 1, rows_changed: 0, rows_with_new_values: 0 });
  g = U.recordImportUndo({ tableId: 9, createdIds: [], updates: [], createdTable: { id: 9, name: 'T' } });
  await tick();
  let err = null; try { await g.revert(); } catch (e) { err = e; }
  ok('added row: undo stops and asks', err && err.needsConfirm && /1 row was added/.test(err.message) && deleted().length === 0 && !g.undone, err && err.message);
  await g.revert({ force: true });
  ok('and deletes only on the explicit confirm', deleted().length === 1 && g.undone);

  // 3. a row changed, a field added
  reset(BASE, { ...BASE, field_ids: [1, 2, 3, 4], rows_added: 0, rows_changed: 2, rows_with_new_values: 0 });
  g = U.recordImportUndo({ tableId: 9, createdIds: [], updates: [], createdTable: { id: 9, name: 'T' } });
  await tick(); err = null; try { await g.revert(); } catch (e) { err = e; }
  ok('changed rows and a new field are named', err && /2 rows were changed or deleted/.test(err.message) && /1 field was added/.test(err.message) && deleted().length === 0, err && err.message);

  // 4. the baseline could not be taken -> never a silent delete
  reset(null, null);
  inject.apiGet = async (u) => { calls.push('GET ' + u); if (!u.includes('since=')) throw new Error('offline'); return {}; };
  const U2 = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/importUndo.js'), { inject });
  g = U2.recordImportUndo({ tableId: 9, createdIds: [], updates: [], createdTable: { id: 9, name: 'T' } });
  await tick(); err = null; try { await g.revert(); } catch (e) { err = e; }
  ok('no baseline: asks instead of deleting', err && err.needsConfirm && deleted().length === 0, err && err.message);
  inject.apiGet = async (u) => { calls.push('GET ' + u); return u.includes('since=') ? { ...server.now } : { ...server.base }; };

  // 5. fields made in an existing table: values typed into them since
  const F = [{ id: 11, name: 'Qty' }, { id: 12, name: 'Status' }];
  reset(BASE, { ...BASE, rows_added: 3, rows_changed: 40, rows_with_new_values: 2 });
  g = U.recordImportUndo({ tableId: 5, pageId: '__raw', createdIds: [101, 102], updates: [], createdFields: F });
  await tick(); err = null; try { await g.revert(); } catch (e) { err = e; }
  ok('values in a new field: undo stops, names the rows', err && /2 rows with values in the new fields were edited/.test(err.message) && !/added/.test(err.message), err && err.message);
  ok('and touches neither rows nor fields', !calls.some((c) => /ROWS-DELETE|DELETE/.test(c)), calls);
  ok('the check named exactly the new fields', calls.some((c) => /fields=11%2C12|fields=11,12/.test(c)), calls);

  // Ctrl+Z cannot ask: it says why, changes nothing, and its redo is a no-op
  await stack[0].undo();
  ok('Ctrl+Z refuses with the reason', toasts.length === 1 && /Nothing was undone/.test(toasts[0]) && !calls.some((c) => /DELETE/.test(c)), toasts);
  await stack[0].redo();
  ok('and the redo after it restores nothing', !calls.some((c) => /restore|ROWS-RESTORE/.test(c)), calls);

  // other people editing OTHER fields of the table does not block the undo
  reset(BASE, { ...BASE, rows_added: 5, rows_changed: 40, rows_with_new_values: 0 });
  g = U.recordImportUndo({ tableId: 5, pageId: '__raw', createdIds: [101], updates: [], createdFields: F });
  await tick(); await g.revert();
  ok('no values in the new fields: rows then fields are removed', calls.filter((c) => /ROWS-DELETE 101|DELETE \/api\/raw\/tables\/5\/fields/.test(c)).length === 3 && g.undone, calls);

  // a field the filter compiler cannot judge counts as "ask"
  reset(BASE, { ...BASE, rows_added: 0, rows_changed: 0, rows_with_new_values: null });
  g = U.recordImportUndo({ tableId: 5, pageId: '__raw', createdIds: [], updates: [], createdFields: F });
  await tick(); err = null; try { await g.revert(); } catch (e) { err = e; }
  ok('an uncheckable new field asks', err && err.needsConfirm, err && err.message);

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
