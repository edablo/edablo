// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_proposal_move.cjs -- T2580: a record moved by a proposal, on the real
// executor and inverse with a fake API: the request, Undo from the server's plan, a lost answer.
// Run: node frontend/scripts/test_proposal_move.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const check = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const lost = () => Object.assign(new Error('t'), { isTimeout: true });

let log, plan, failMove, added;
const reset = () => { log = []; added = []; failMove = null; plan = { beforeId: 5, held: true, already: false, why: null }; };
const ops = loadModule(path.join(SRC, 'state/proposalOps.js'), { inject: {} });
const M = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: {
  undoStore: { recordAction: () => {} },
  assertOpAllowed: ops.assertOpAllowed, assertHighRiskAlone: ops.assertHighRiskAlone,
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }), proposalLabel: () => 'AI',
  apiGet: async () => ({}), apiPatch: async () => ({}), apiPut: async () => ({}), apiDelete: async () => ({}), apiPost: async () => ({}), putFieldMeta: async () => ({}),
  getProposalUndoPlan: async () => ({ move: plan }), getBrRecord: async (t, id) => ({ id }),
  addBrRow: async (...a) => { added.push(a); return { id: 77 }; }, deleteBrRow: async () => ({}), patchBrRecord: async () => ({}), duplicateBrRow: async () => ({}),
  moveBrRow: async (t, r, b, p, w, o) => { log.push([t, r, b, p, w, o?.headers?.['X-Edablo-Origin']]); if (failMove) throw failMove; return { ok: true }; },
} });
const { applyProposal, runInverseOps, INVERSE_KINDS } = M;
const move = (x = {}) => ({ kind: 'row.move', method: 'PATCH', endpoint: '/api/baserow/tables/{table_id}/rows/{row_id}/move',
  target: { tableId: 9, rowId: 4, pageId: '__raw', widgetId: '__raw', record: 'D', place: { at: 'before', id: 2, record: 'B' }, was: { prev: 3, next: 5 }, to: { prev: 1, next: 2 }, ...x } });

(async () => {
  reset();
  let r = await applyProposal({ id: 'p1', ops: [move()] });
  check('one move, in front of the record the server worked out, both context ids, AI headers', r.ok && JSON.stringify(log) === '[[9,4,2,"__raw","__raw","ai"]]', [r, log]);
  check('the stored inverse is on the shared list and names the proposal', INVERSE_KINDS.includes(r.inverseOps[0].kind) && r.inverseOps[0].proposalId === 'p1', r.inverseOps);
  log = [];
  let u = await runInverseOps(r.inverseOps, { 'X-Edablo-Origin': 'ai' }, { precheck: true });
  check('Undo goes where the server says', !u.stranded.length && JSON.stringify(log) === '[[9,4,5,"__raw","__raw","ai"]]', [u, log]);
  log = []; plan = { beforeId: null, held: true, already: false, why: null };
  await runInverseOps(r.inverseOps, {}, { precheck: true });
  check('Undo to the end of the table: in front of nothing', log.length === 1 && log[0][2] === null, log);
  log = []; plan = { beforeId: null, held: false, already: false, why: 'D was moved again since' };
  const e = await runInverseOps(r.inverseOps, {}, { precheck: true }).then(x => x.stranded[0]?.error || x.blocked || x, x => x);
  check('moved again since: nothing is written, with the reason', !log.length && /moved again since/.test(e?.message || JSON.stringify(e)), [e, log]);
  log = []; plan = { beforeId: 5, held: false, already: true, why: null };
  u = await runInverseOps(r.inverseOps, {}, { precheck: true });
  check('back already: nothing is written, no error', !log.length && !u.stranded.length, u);

  reset(); failMove = lost();
  r = await applyProposal({ id: 'p2', ops: [move()] });
  check('no answer, but the record stands there: applied', r.ok, r);
  reset(); failMove = lost(); plan.held = false;
  r = await applyProposal({ id: 'p3', ops: [move()] });
  check('no answer and it does not stand there: not applied', !r.ok, r);

  reset();
  r = await applyProposal({ id: 'p4', ops: [{ kind: 'row.create', method: 'POST', endpoint: '/api/baserow/tables/{table_id}/rows', target: { tableId: 9, pageId: 'p', widgetId: 'w', beforeId: 3 }, payload: { Name: 'N' } }] });
  check('a new record at a place is sent with it', r.ok && added[0][2] === 3 && !('beforeId' in added[0][1]), added);

  // Through applyStored: the server takes the lock and answers with the steps as they are NOW.
  const posts = [];
  const stored = (ops0, ops1) => {
    posts.length = 0;
    const A = loadModule(path.join(SRC, 'state/aiProposalActions.js'), { inject: {
      setProposalStatus: async (id, to, extra) => { posts.push({ to, extra }); return to === 'applying' ? { id, proposal: { summary: 's', ops: ops1 } } : {}; },
      proposalDependents: async () => ({ dependents: [] }), applyProposal, describeResult: () => 'NO', runInverseOps, outcomeUnknown: () => false, couldPass: () => false,
      provenanceHeaders: () => ({}), landingPageId: () => null } });
    return A.applyStored({ id: 'p5', status: 'proposed', proposal: { summary: 's', ops: ops0 } });
  };
  reset();
  r = await stored([move()], [move({ was: { prev: 8, next: 5 }, to: { prev: 1, next: 7 } })]);
  check('applyStored: a list reordered since the card: the place the SERVER worked out is sent', r.ok && log.length === 1 && log[0][2] === 7, [r, log]);
  check('applyStored: and reported as applied', posts.map(p => p.to).join() === 'applying,applied', posts);
  const add = (beforeId) => ({ kind: 'row.create', method: 'POST', endpoint: '/api/baserow/tables/{table_id}/rows', target: { tableId: 9, pageId: 'p', widgetId: 'w', place: { at: 'after', id: 2, record: 'B' }, beforeId }, payload: { Name: 'N' } });
  reset();
  r = await stored([add(3)], [add(6)]);
  check('applyStored: a new record goes in front of the neighbour of NOW', r.ok && added.length === 1 && added[0][2] === 6, [r, added]);
  reset();
  r = await stored([move()], undefined);
  check('applyStored: an answer without steps: the stored ones', r.ok && log[0][2] === 2, log);
  const upd = (before, x = {}) => ({ kind: 'row.update', method: 'PATCH', endpoint: '/api/baserow/tables/{table_id}/data/{row_id}', target: { tableId: 9, rowId: 4, before, ...x }, payload: { Name: 'new' } });
  r = await stored([upd({ Name: 'read just now' })], [upd({ Name: 'when it was proposed' })]);
  check('applyStored: Undo of a record change keeps the value the card read a moment ago', r.ok && posts[1].extra.inverse_ops[0].restore.Name === 'read just now', posts);
  r = await stored([upd({ Name: 'a' })], [upd({ Name: 'b' }, { files: { Name: {} } })]);
  check('applyStored: a file step is the server\'s whole', !r.ok || posts[1].extra.inverse_ops[0].restore.Name === 'b', [r, posts]);
  const refused = (op) => { try { ops.assertOpAllowed(op, 0); return false; } catch { return true; } };
  check('the client refuses a move without a place or with values', refused(move({ to: undefined })) && refused({ ...move(), payload: { Name: 'x' } }) && refused(move({ rowId: null })) && !refused(move()));
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
