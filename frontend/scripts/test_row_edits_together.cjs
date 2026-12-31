// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_row_edits_together.cjs -- T2728: record changes that used to go one
 * request per record go in one, and nothing else changes: each step keeps its Undo, a
 * refused or lost record is named, a proposal is still applied and taken back as a whole.
 *
 * The real modules (proposalApply, proposalInverse, rowEdits, alsoSet) against a small server.
 * Run:  node frontend/scripts/test_row_edits_together.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let passed = 0;
const FAILS = [];
function check(name, ok, got) {
  if (ok) passed++;
  else { FAILS.push(name); console.log('FAIL ' + name + ' -- ' + JSON.stringify(got)?.slice(0, 500)); }
}

// ---- the server: rows/patch-each as backend/router_row_batch.py answers it
const S = {};
function reset(n = 4) {
  Object.assign(S, { rows: {}, calls: [], bad: new Set(), lose: 0, dead: false, late: 0, recorded: [], open: 0, most: 0, mute: new Set(), busy: 0, slow: null });
  for (let i = 1; i <= n; i++) S.rows[i] = { id: i, Qty: i, Name: `n${i}` };
}
const answer = (status, body) => ({ ok: status < 400, status, json: async () => body });
async function apiFetch(url, opts) {
  const body = JSON.parse(opts.body);
  S.calls.push({ url, body, headers: opts.headers, timeoutMs: opts.timeoutMs });
  if (S.down) return answer(S.down, { detail: 'down' });
  if (S.dead) throw Object.assign(new Error('Request timed out'), { isTimeout: true, isDbError: true });
  const refuse = (r) => ({ id: r.id, status: 'refused', code: 403, detail: 'No access to one or more fields' });
  if (S.busy) { S.busy--; return answer(200, { stopped: 'time', rows: body.rows.map(r => ({ id: r.id, status: 'skipped' })) }); }
  if (body.whole && body.rows.some(r => S.bad.has(r.id))) {
    return answer(200, { stopped: 'refused', rows: body.rows.map(r => (S.bad.has(r.id) ? refuse(r) : { id: r.id, status: 'skipped' })) });
  }
  let sent = 0;
  const late = S.late;
  S.late = 0;
  if (body.rows.some(r => S.slow?.has(r.id))) {   // row by row: the slow one is stored after the server gave up on it
    const at = body.rows.findIndex(r => S.slow.has(r.id));
    body.rows.slice(0, at + 1).forEach(r => Object.assign(S.rows[r.id], r.values));
    S.slow.delete(body.rows[at].id);
    return answer(200, { stopped: 'unknown', rows: body.rows.map((r, i) => ({ id: r.id, status: i < at ? 'ok' : i === at ? 'unknown' : 'skipped' })) });
  }
  const rows = body.rows.map((r) => {
    if (S.bad.has(r.id)) return refuse(r);
    if (late && sent >= late) return { id: r.id, status: 'skipped' };
    sent++;
    if (S.unknown?.has(r.id)) return { id: r.id, status: 'unknown', code: 504, detail: 'x' };
    Object.assign(S.rows[r.id], r.values);
    return { id: r.id, status: 'ok' };
  });
  if (S.lose) { S.lose--; throw Object.assign(new Error('Request timed out'), { isTimeout: true, isDbError: true }); }
  return answer(200, { rows, stopped: late ? 'time' : rows.some(r => r.status === 'unknown') ? 'unknown' : null });
}
// An injected name a module declares itself stops that module from loading, so the real
// helpers of client.js and baserow.js are loaded on their own and handed in.
const { jsonOrThrowQuiet } = loadModule(path.join(SRC, 'api/client.js'));
const { rowCtxQS, countedWrite } = loadModule(path.join(SRC, 'api/baserow.js'));
const inject = {
  apiFetch, jsonOrThrowQuiet, rowCtxQS, countedWrite,
  getBrRecord: async (t, id) => {
    S.most = Math.max(S.most, ++S.open);
    await new Promise(done => setTimeout(done, 1));
    S.open--;
    if (S.mute.has(id)) throw Object.assign(new Error('Request timed out'), { isTimeout: true });
    return { ...S.rows[id] };
  },
  undoStore: { recordAction: (a) => S.recorded.push(a), record: () => {} },
  patchBrRecord: async (t, id, v) => { S.calls.push({ single: Number(id) }); Object.assign(S.rows[id], v); return {}; },
  assertOpAllowed: () => true, assertHighRiskAlone: () => true,
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }), proposalLabel: () => 'AI',
};
const P = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject });
const A = loadModule(path.join(SRC, 'utils/alsoSet.js'), { inject });
const E = loadModule(path.join(SRC, 'api/rowEdits.js'), { inject });
const op = (id, v = 100 + id, more = {}) => ({ kind: 'row.update', target: { tableId: 860, rowId: id, before: { Qty: id }, ...more }, payload: { Qty: v } });
const apply = (ops) => P.applyProposal({ id: 'prp', ops });
const together = () => S.calls.filter(c => c.body).map(c => c.body.rows.map(r => r.id));

(async () => {
  reset(13);
  const thirteen = Array.from({ length: 13 }, (_, i) => op(i + 1));
  let r = await apply(thirteen);
  check('13 record changes: one request', S.calls.length === 1 && together()[0].length === 13, S.calls.length);
  check('... whole, with the origin of the proposal and a long time limit', S.calls[0].body.whole === true
    && S.calls[0].headers['X-Edablo-Origin'] === 'ai' && S.calls[0].timeoutMs === 180000, S.calls[0]);
  check('... stored, applied 13', r.ok && r.applied === 13 && S.rows[13].Qty === 113, r);
  check('... one inverse per step, in order, as one by one', r.inverseOps.length === 13 && JSON.stringify(r.inverseOps[1]) === JSON.stringify(
    { kind: 'row.patch', tableId: 860, rowId: 2, restore: { Qty: 2 }, applied: { Qty: 102 }, pageId: null, widgetId: null }), r.inverseOps[1]);
  S.calls = [];
  await S.recorded[0].undo();
  check('one Undo step takes all of it back in one request', S.recorded.length === 1 && S.calls.length === 1 && S.rows[1].Qty === 1 && S.rows[13].Qty === 13, S.calls);
  S.calls = [];
  await S.recorded[0].redo();
  check('Redo in one request', S.calls.length === 1 && S.rows[13].Qty === 113, S.calls);
  S.calls = [];
  S.rows[5].Qty = 'edited by hand';
  const back = await P.runInverseOps(r.inverseOps, {});
  check('stored Undo: a record edited since is left and named, the others go back together', back.rolledBack === 12 && back.stranded.length === 1
    && back.stranded[0].error.status === 409 && S.rows[5].Qty === 'edited by hand' && S.rows[6].Qty === 6 && S.calls.length === 1, back);

  reset();
  S.bad.add(3);
  r = await apply([op(1), op(2), op(3), op(4)]);
  check('a refused record: nothing is written, the step is named', !r.ok && !r.unknown && r.failedAt === 2 && S.rows[1].Qty === 1 && !S.recorded.length
    && /step 3.*No access.*Nothing was changed/.test(P.describeResult(r)), [r, P.describeResult(r)]);

  reset();
  S.lose = 1;
  r = await apply([op(1), op(2)]);
  check('the answer was lost but the records hold the values: applied', r.ok && r.inverseOps.length === 2 && S.calls.length === 1, r);

  reset();
  S.dead = true;
  r = await apply([op(1), op(2), op(3)]);
  check('no answer and nothing to see: unknown, all three steps named, not sent again', r.unknown && r.stranded.length === 3 && S.calls.length === 1
    && /steps 1, 2, 3 of 3.*may have completed/.test(P.describeResult(r)) && !/Nothing was changed/.test(P.describeResult(r)), P.describeResult(r));

  reset();
  S.unknown = new Set([2]);
  r = await apply([op(1), op(2), op(3)]);
  S.unknown = null;
  check('one record without an answer: the others are kept with their Undo', r.unknown && r.failedAt === 1 && r.applied === 2 && r.inverseOps.length === 2
    && S.recorded.length === 1 && /step 2 may have completed/i.test(P.describeResult(r)), [r, P.describeResult(r)]);

  const five = [1, 2, 3, 4, 5].map(i => op(i));
  const qty = () => Object.values(S.rows).map(x => x.Qty).join();
  reset(5);
  S.slow = new Set([2]);
  r = await apply(five);
  check('a record stored late: the steps after it, never sent, are sent too', r.ok && r.applied === 5 && r.inverseOps.length === 5
    && qty() === '101,102,103,104,105' && JSON.stringify(together()) === '[[1,2,3,4,5],[3,4,5]]', [r, together()]);
  reset(5);
  S.busy = 1;
  r = await apply(five);
  check('the server had no time for any step: sent once more', r.ok && r.applied === 5 && S.calls.length === 2, [r, together()]);
  reset(5);
  S.busy = 99;
  r = await apply(five);
  check('... and still none: not applied, nothing saved, and it says so', !r.ok && !r.unknown && r.applied === 0 && r.notSent === 5 && S.calls.length === 2
    && !S.recorded.length && /^Nothing was saved.*none of the 5 steps/.test(P.describeResult(r)), [r, P.describeResult(r)]);
  reset(5);
  S.slow = new Set([2]);
  const wait = apply(five);
  while (!S.calls.length) await new Promise(done => setTimeout(done, 0));
  S.busy = 99;
  r = await wait;
  check('two saved, three never sent: not applied, both numbers are said, the saved ones have their Undo', !r.ok && !r.unknown && r.applied === 2
    && r.notSent === 3 && r.inverseOps.length === 2 && S.recorded.length === 1 && qty() === '101,102,3,4,5'
    && /^Saved 2 of 5 steps. The other 3 were not sent/.test(P.describeResult(r)), [r, P.describeResult(r)]);
  S.busy = 1;
  await S.recorded[0].undo();
  check('... and that Undo waits for its turn too', qty() === '1,2,3,4,5', qty());

  // the stored proposal: what the server is told, and the rest alone
  const stored = (row, status) => loadModule(path.join(SRC, 'state/aiProposalActions.js'), { inject: { ...inject,
    setProposalStatus: async (id, to, extra = {}) => {
      status.push({ to, ...extra });
      Object.assign(row, { status: to }, extra.inverse_ops ? { inverse_ops: extra.inverse_ops } : {});
      if (to !== 'applied' || extra.inverse_ops) row.kept = extra.kept ?? null;
      return row;
    },
    getProposal: async () => row, proposalDependents: async () => ({ dependents: [] }) } });
  const half = async () => {
    reset(5);
    const row = { id: 'prp', status: 'proposed', proposal: { ops: five } };
    const status = [];
    const X = stored(row, status);
    S.slow = new Set([2]);
    const first = X.applyStored(row);
    while (!S.calls.length) await new Promise(done => setTimeout(done, 0));
    S.busy = 99;
    const said1 = await first;
    S.busy = 0;
    S.calls = [];
    return { row, status, X, said1 };
  };
  let h = await half();
  check('reported as failed with the saved steps, never applied', !h.said1.ok && h.status.map(s => s.to).join() === 'applying,failed'
    && h.status[1].kept === 2 && h.status[1].inverse_ops.length === 2 && h.X.restSteps(h.row) === 3 && /Saved 2 of 5/.test(h.said1.message), [h.said1, h.status]);
  let again = await h.X.applyStored({ ...h.row }, { rest: true });
  check('the rest alone: only the three are sent, and all five have their Undo', again.ok && JSON.stringify(together()) === '[[3,4,5]]' && h.status[2].rest === 2
    && h.status[3].to === 'applied' && h.status[3].inverse_ops.map(x => x.rowId).join() === '1,2,3,4,5' && qty() === '101,102,103,104,105', [again, h.status]);
  await S.recorded[1].undo();
  check('... and one Ctrl+Z takes back all five', qty() === '1,2,3,4,5' && h.row.status === 'undone', [qty(), h.row.status]);
  h = await half();
  S.busy = 99;
  again = await h.X.applyStored({ ...h.row }, { rest: true });
  check('the rest was not sent either: the numbers are of the whole, and it can be tried again', !again.ok && /Saved 2 of 5 steps. The other 3/.test(again.message)
    && h.row.status === 'failed' && h.X.restSteps(h.row) === 3 && h.row.inverse_ops.length === 2, [again, h.status]);
  h = await half();
  S.bad.add(4);
  again = await h.X.applyStored({ ...h.row }, { rest: true });
  check('the rest is refused: the saved steps stay with their Undo', !again.ok && /step 4.*first 2 step\(s\), saved earlier, are kept/.test(again.message)
    && h.row.status === 'failed' && h.row.kept === 2 && qty() === '101,102,3,4,5', [again, h.status]);

  reset();
  S.down = 504;
  r = await apply([op(1), op(2)]);
  S.down = 0;
  check('a 504 of a server on the way is no refusal', r.unknown === true, r);

  reset();
  r = await apply([op(1), op(2), op(1, 7), op(3)]);
  check('the same record twice: never in one request, in order', JSON.stringify(together()) === '[[1,2],[1,3]]' && S.rows[1].Qty === 7, together());
  await S.recorded[0].undo();
  check('... and Undo ends at the first value', S.rows[1].Qty === 1, S.rows[1]);

  reset();
  await apply([op(1), op(2, 5, { widgetId: 'w', pageId: 'p' }), op(3, 5, { widgetId: 'w', pageId: 'p' })]);
  check('another widget is another request, and names it', JSON.stringify(together()) === '[[2,3]]' && S.calls[0].single === 1
    && /widgetId=w&pageId=p/.test(S.calls[1].url), S.calls);

  reset(450);
  let said = await E.patchRowsEach(1, Array.from({ length: 450 }, (_, i) => ({ id: i + 1, values: { Qty: 0 } })));
  check('at most 200 rows in a request', together().map(x => x.length).join() === '200,200,50' && said.length === 450 && said.every(x => x === null));
  reset(5);
  S.late = 2;
  said = await E.patchRowsEach(1, [1, 2, 3, 4, 5].map(id => ({ id, values: { Qty: 0 } })));
  check('out of time on the server: the rest is sent in another request', JSON.stringify(together()) === '[[1,2,3,4,5],[3,4,5]]' && said.every(x => x === null), said);

  reset();
  S.bad.add(2);
  let res = await A.writeRecords(1, [1, 2, 3].map(rowId => ({ rowId, values: { Qty: 9 } })));
  check('selected rows: the refused one is named, the others have their Undo', res.errors.length === 1 && res.errors[0].rowId === 2 && res.errors[0].error.status === 403
    && res.items.map(i => `${i.rowId}:${i.oldVal}>${i.newVal}`).join() === '1:1>9,3:3>9' && S.calls.length === 1, res);
  reset();
  res = await A.writeLinked([{ tableId: '1', rowId: 1, values: { Qty: 9 } }, { tableId: '2', rowId: 3, values: { Qty: 9 } }, { tableId: '1', rowId: 2, values: { Qty: 9 } }]);
  check('linked records: one request per table', res.ok && res.items.length === 3 && JSON.stringify(together()) === '[[1,2],[3]]', together());

  reset(200);
  res = await A.writeRecords(1, Array.from({ length: 200 }, (_, i) => ({ rowId: i + 1, values: { Qty: 9 } })));
  check('200 selected rows: the old values are read a few at a time, and all have their Undo', S.most <= 8 && res.items.length === 200
    && res.items[199].oldVal === 200 && res.noUndo.length === 0, [S.most, res.items.length, res.noUndo]);
  reset();
  S.mute.add(2);
  res = await A.writeRecords(1, [1, 2, 3].map(rowId => ({ rowId, values: { Qty: 9 } })));
  check('the old value of one cannot be read: it is written, and named as outside Undo', S.rows[2].Qty === 9 && res.items.length === 2
    && !res.errors.length && JSON.stringify(res.noUndo) === '[2]', res);
  res = await A.writeLinked([{ tableId: '1', rowId: 1, values: { Qty: 9 } }, { tableId: '2', rowId: 2, values: { Qty: 9 } }]);
  check('... for linked records too', res.ok && JSON.stringify(res.noUndo) === '[2]', res);
  const t = (key, v) => `${key} ${v.rows}`;
  check('the sentence names the records, and there is none when Undo covers all', A.undoGap(t, [2, 5]) === 'actions.noUndo #2, #5'
    && A.undoGap(t, []) === '' && A.undoGap(t, Array.from({ length: 12 }, (_, i) => i)).endsWith('#9, …'));

  console.log(`\n${passed} passed, ${FAILS.length} failed`);
  process.exit(FAILS.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
