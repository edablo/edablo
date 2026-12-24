// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_proposal_records.cjs -- T2577: a proposal that duplicates or deletes
// records, on the real executors and inverses with a fake API: the inverse that is stored,
// Undo, the rollback of a deletion that stops half way, and the client's own refusals.
// Run: node frontend/scripts/test_proposal_records.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const check = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const httpErr = (status, m = 'x') => Object.assign(new Error(m), { status });

let db, trash, log, failDelete, restoreAnswer;
const reset = () => { db = { 1: { id: 1, Name: 'A' }, 2: { id: 2, Name: 'B' }, 3: { id: 3, Name: 'C' } }; trash = {}; log = []; failDelete = null; restoreAnswer = null; };
const ops = loadModule(path.join(SRC, 'state/proposalOps.js'), { inject: {} });
const M = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: {
  undoStore: { recordAction: () => {} },
  assertOpAllowed: ops.assertOpAllowed, assertHighRiskAlone: ops.assertHighRiskAlone,
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }), proposalLabel: () => 'AI',
  apiGet: async () => ({}), apiPatch: async () => ({}), apiPut: async () => ({}), apiDelete: async () => ({}), putFieldMeta: async () => ({}),
  apiPost: async (url, body, o) => {
    log.push(['POST', url, body.row_id, o?.headers?.['X-Edablo-Origin']]);
    if (restoreAnswer) return restoreAnswer;
    if (!trash[body.row_id]) throw httpErr(404, 'Row not in Baserow trash - cannot restore');
    db[body.row_id] = trash[body.row_id]; delete trash[body.row_id]; return { success: true };
  },
  patchBrRecord: async () => ({}), addBrRow: async () => ({ id: 77 }),
  duplicateBrRow: async (t, r, p, w, o) => { log.push(['COPY', r, p, w, o?.headers?.['X-Edablo-Origin']]); db[50] = { ...db[r], id: 50 }; return { id: 50 }; },
  deleteBrRow: async (t, r, p, w, host, o) => {
    log.push(['DELETE', r, p, w, o?.headers?.['X-Edablo-Origin']]);
    if (failDelete?.row === r && !failDelete.lands) throw failDelete.error;
    trash[r] = db[r]; delete db[r];
    if (failDelete?.row === r) throw failDelete.error;
  },
  getBrRecord: async (t, r) => { if (!db[r]) throw httpErr(404); return { ...db[r] }; },
} });
const { applyProposal, runInverseOps, INVERSE_KINDS } = M;
const T = (rowId, x = {}) => ({ tableId: 9, rowId, pageId: 'p', widgetId: 'w', ...x });
const del = (rowId, record) => ({ kind: 'row.trash', method: 'DELETE', endpoint: '/api/baserow/tables/{table_id}/rows/{row_id}', target: T(rowId, { record }) });
const dup = (rowId) => ({ kind: 'row.duplicate', method: 'POST', endpoint: '/api/baserow/tables/{table_id}/rows/{row_id}/duplicate', target: T(rowId) });

(async () => {
  reset();
  let r = await applyProposal({ id: 'p1', ops: [dup(1)] });
  check('copy: made through its widget, with the AI headers', r.ok && JSON.stringify(log[0]) === '["COPY",1,"p","w","ai"]', [r, log]);
  check('copy: the inverse deletes the COPY', r.inverseOps?.[0]?.kind === 'row.delete' && r.inverseOps[0].rowId === 50, r.inverseOps);
  let u = await runInverseOps(r.inverseOps, {}, { precheck: true });
  check('copy: Undo removes it, the original stays', !u.stranded.length && !db[50] && !!db[1], u);
  r = await applyProposal({ id: 'p1', ops: [dup(1)] });
  db[50].Name = 'edited';
  u = await runInverseOps(r.inverseOps, {}, { precheck: true });
  check('copy: edited since, Undo leaves it and says so', !!db[50] && /it was kept/.test((u.notes || []).join()), u);

  reset();
  r = await applyProposal({ id: 'p2', ops: [del(1, 'A'), del(2, 'B')] });
  check('delete: both gone, both can come back', r.ok && !db[1] && !db[2] && r.inverseOps.map(i => `${i.kind}:${i.rowId}:${i.record}`).join() === 'row.restore:1:A,row.restore:2:B', r);
  check('delete: every stored inverse kind is on the shared list', r.inverseOps.every(i => INVERSE_KINDS.includes(i.kind)));
  db[2] = trash[2]; delete trash[2]; log = [];   // somebody restored B
  u = await runInverseOps(r.inverseOps, { 'X-Edablo-Origin': 'ai' }, { precheck: true });
  check('delete: Undo restores A, does not ask for B again', !u.stranded.length && !!db[1] && log.length === 1 && log[0][2] === 1 && log[0][3] === 'ai', [u, log]);

  reset();
  r = await applyProposal({ id: 'p3', ops: [del(1, 'A')] });
  trash = {};
  u = await runInverseOps(r.inverseOps, {}, {});
  check('delete: no longer in the trash, Undo names the record', u.stranded.length === 1 && /"A" was not restored/.test(u.stranded[0].error.message), u);
  restoreAnswer = { success: true, method: 'audit_log_reinsert' };
  u = await runInverseOps(r.inverseOps, {}, {});
  check('delete: came back as a new record, Undo says without links', /without its links/.test((u.notes || []).join()), u);

  reset(); failDelete = { row: 2, error: httpErr(403, 'no') };
  r = await applyProposal({ id: 'p4', ops: [del(1, 'A'), del(2, 'B')] });
  check('a refused second delete: the first is brought back', !r.ok && !!db[1] && !!db[2] && !r.stranded?.length, r);
  reset(); failDelete = { row: 1, lands: true, error: Object.assign(new Error('t'), { isTimeout: true }) };
  r = await applyProposal({ id: 'p5', ops: [del(1, 'A')] });
  check('no answer, but the record is gone: applied, with its Undo', r.ok && r.inverseOps.length === 1, r);

  // T2578
  reset(); db[1].Name = '$row:x';
  r = await applyProposal({ id: 'p6', ops: [del(1, '$row:x')] });
  check('a record named like a reference is deleted like any other', r.ok && !db[1] && r.inverseOps[0]?.record === '$row:x', r);
  const pkg = loadModule(path.join(SRC, 'state/proposalPackage.js'), { inject: {} });
  check('names in data are no references, a reference in a payload is', !pkg.opHasRefs(del(1, '$table:x'))
    && !pkg.opHasRefs({ kind: 'row.update', target: { tableId: 9, rowId: 1, before: { A: '$row:x' } }, payload: { A: 'b' } })
    && pkg.opHasRefs({ kind: 'row.create', target: { tableId: '$table:x' }, payload: {} }));
  const api = require('fs').readFileSync(path.join(SRC, 'api/baserow.js'), 'utf8');
  check('the client does not give up on a copy', /timeoutMs: 0,/.test(api.split('export const duplicateBrRow')[1].split('_jsonOrThrow);')[0]));

  const refuses = async (list) => { log = []; const x = await applyProposal({ id: 'x', ops: list }).then(y => (y.ok ? null : 'no'), e => e.message); return x && !log.length ? x : null; };
  reset();
  check('refused, nothing sent: delete with a copy', await refuses([del(1, 'A'), dup(2)]));
  check('refused, nothing sent: 21 deletes', await refuses(Array.from({ length: 21 }, (_, i) => del(i + 1, 'x'))));
  check('refused, nothing sent: a payload on a delete, no record id', (await refuses([{ ...del(1, 'A'), payload: { a: 1 } }])) && (await refuses([del(null, 'A')])));
  console.log(fail ? `\nFAILED ${fail}` : `\nall passed (${pass})`);
  process.exit(fail ? 1 : 0);
})();
