// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_proposal_apply_unknown.cjs
 * T2146 (audit 2026-11-04, K-1) -- an apply whose step got NO ANSWER.
 *
 * Measured before the fix (T2138): prp_9affa06a1271 ended `failed` with 4 of 8
 * ops saved, prp_fda1fa13b899 timed out after 41 ops with all 41 saved -- and
 * the card said "Nothing was changed (earlier steps were rolled back)". For a
 * field description that is harmless; for row.create it is a duplicate record
 * the moment somebody presses Apply again.
 *
 * What is pinned here, on the REAL src/state/proposalApply.js and
 * src/state/aiProposalActions.js (loaded through src_module.cjs, write helpers
 * injected):
 *   A. an op that throws isTimeout / isDbError / isNetworkError = outcome UNKNOWN:
 *      it lands in `stranded`, earlier steps are KEPT with their inverses, the
 *      sentence says "may have completed" and never "Nothing was changed";
 *      the control run with an ordinary 422 keeps the old behaviour (unwind,
 *      "rolled back");
 *   B. a timeout on an executor's opening READ is NOT unknown (nothing was sent);
 *   C. row.update re-reads the record after a timeout: payload already there ->
 *      the op is done and its inverse is returned; otherwise it stays unknown;
 *   D. a rollback that strands a step hands that step's inverse back, in
 *      execution order;
 *   E. applyStored reports `failed` (never `proposed`) with those inverse_ops,
 *      and repeats a report that itself got no answer;
 *   F. every structural op, row.update and their inverses carry an explicit
 *      timeoutMs -- the list is HERE, so a new executor without one fails this.
 *
 * Run:  node frontend/scripts/test_proposal_apply_unknown.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let recorded = [];
const notCalled = (name) => () => { throw new Error(`${name} must not be reached in this test`); };
const base = {
  undoStore: { recordAction: (a) => recorded.push(a) },
  assertOpAllowed: () => true,
  assertHighRiskAlone: () => true,
  buildUrl: (op) => op.endpoint,
  patchBrRecord: notCalled('patchBrRecord'),
  addBrRow: notCalled('addBrRow'),
  deleteBrRow: notCalled('deleteBrRow'),
  getBrRecord: notCalled('getBrRecord'),
  putFieldMeta: notCalled('putFieldMeta'),
  getProposalBackup: notCalled('getProposalBackup'),
  getProposalUndoPlan: notCalled('getProposalUndoPlan'),
  apiPost: notCalled('apiPost'),
  apiGet: notCalled('apiGet'),
  apiPatch: notCalled('apiPatch'),
  apiPut: notCalled('apiPut'),
  apiDelete: notCalled('apiDelete'),
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }),
  proposalLabel: (p) => `AI proposal${p?.summary ? `: ${p.summary}` : ''}`,
};
const load = (extra = {}) => loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: { ...base, ...extra } });

let FAILS = [];
function check(name, cond, detail) {
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && detail !== undefined ? ` -- ${JSON.stringify(detail)}` : ''));
  if (!cond) FAILS.push(name);
}

const timeoutErr = () => Object.assign(new Error('Request timed out: /x'), { isTimeout: true, isDbError: true });
const gatewayErr = () => Object.assign(new Error('API 504'), { status: 504, isDbError: true });
const networkErr = () => Object.assign(new Error('Failed to fetch'), { isNetworkError: true });
const refusedErr = () => Object.assign(new Error('API 422: Amount: not a number'), { status: 422 });

const op = (n) => ({ kind: 'k', method: 'PATCH', endpoint: '/x', target: { n }, payload: { n } });
// Recording executor: fails with `err()` on op `failOn`, can refuse to undo `failUndoOn`.
function makeExec(log, { failOn = null, err = null, failUndoOn = null } = {}) {
  return async (o) => {
    if (o.target.n === failOn) throw err();
    log.push({ did: o.target.n });
    return {
      inverse: { kind: 'row.patch', tableId: 1, rowId: o.target.n, restore: {} },
      undo: async () => {
        if (o.target.n === failUndoOn) throw new Error(`undo refused on ${o.target.n}`);
        log.push({ undid: o.target.n });
      },
      redo: async () => {},
    };
  };
}

(async () => {
  const { applyProposal, describeResult, outcomeUnknown } = load();
  if (typeof applyProposal !== 'function' || typeof outcomeUnknown !== 'function') {
    throw new Error('proposalApply did not load -- a suite that cannot reach its subject passes vacuously');
  }

  // ---- A. unknown outcome in the middle of a series ---------------------------
  for (const [name, err] of [['isTimeout', timeoutErr], ['isDbError (504)', gatewayErr], ['isNetworkError', networkErr]]) {
    const log = []; recorded = [];
    const res = await applyProposal({ id: 'p1', ops: [op(1), op(2), op(3)] },
                                    { executors: { k: makeExec(log, { failOn: 2, err }) } });
    const text = describeResult(res);
    check(`A ${name}: result is not ok and flagged unknown`, res.ok === false && res.unknown === true, res);
    check(`A ${name}: the op that got no answer is in stranded, marked unknown`,
          res.stranded.length === 1 && res.stranded[0].op.target.n === 2 && res.stranded[0].unknown === true);
    check(`A ${name}: earlier steps were KEPT, not rolled back`,
          JSON.stringify(log) === JSON.stringify([{ did: 1 }]) && res.rolledBack === 0 && res.applied === 1, log);
    check(`A ${name}: the run stopped (step 3 never ran)`, !log.some(l => l.did === 3));
    check(`A ${name}: the kept step's inverse is handed back for storing`,
          JSON.stringify(res.inverseOps) === JSON.stringify([{ kind: 'row.patch', tableId: 1, rowId: 1, restore: {} }])
          && res.undoable === true);
    check(`A ${name}: sentence says "may have completed"`, /step 2 may have completed on the server/i.test(text), text);
    check(`A ${name}: sentence says "check before applying again"`, /check before applying again/.test(text), text);
    check(`A ${name}: sentence NEVER says "Nothing was changed"`, !/Nothing was changed/i.test(text) && !/rolled back/i.test(text), text);
    check(`A ${name}: the kept steps are one undo step in this tab`,
          recorded.length === 1 && /stopped at step 2 of 3/.test(recorded[0].label));
    await recorded[0].undo();
    check(`A ${name}: that undo step takes the kept step back`, log.some(l => l.undid === 1));
  }
  {
    // unknown on the FIRST step: nothing kept, nothing to undo, still not "nothing changed"
    const log = []; recorded = [];
    const res = await applyProposal({ id: 'p1', ops: [op(1), op(2)] },
                                    { executors: { k: makeExec(log, { failOn: 1, err: timeoutErr }) } });
    const text = describeResult(res);
    check('A first step unknown: no inverse, no undo step, stranded has it',
          res.unknown && res.inverseOps.length === 0 && recorded.length === 0 && res.stranded.length === 1);
    check('A first step unknown: "may have completed", not "Nothing was changed"',
          /step 1 may have completed/i.test(text) && !/Nothing was changed/i.test(text), text);
  }
  {
    // CONTROL: an ordinary refusal keeps the old behaviour
    const log = []; recorded = [];
    const res = await applyProposal({ id: 'p1', ops: [op(1), op(2), op(3)] },
                                    { executors: { k: makeExec(log, { failOn: 2, err: refusedErr }) } });
    const text = describeResult(res);
    check('A control (422): not unknown, earlier step rolled back',
          res.ok === false && !res.unknown && res.rolledBack === 1 && log.some(l => l.undid === 1), log);
    check('A control (422): nothing stranded, no inverse to store', res.stranded.length === 0 && res.inverseOps.length === 0);
    check('A control (422): the old sentence stands', /Nothing was changed \(earlier steps were rolled back\)/.test(text), text);
    check('A control (422): no undo step recorded', recorded.length === 0);
  }

  // ---- B. a timeout on the opening READ is known: nothing was sent --------------
  {
    const writes = [];
    const m = load({
      apiGet: async () => { throw timeoutErr(); },
      apiPatch: async (...a) => { writes.push(a); return {}; },
    });
    const res = await m.applyProposal({ id: 'p1', ops: [
      { kind: 'field.update', method: 'PATCH', endpoint: '/x', target: { tableId: 5, fieldId: 9 }, payload: { description: 'x' } },
    ] }, { executors: m.EXECUTORS });
    const text = m.describeResult(res);
    check('B field.update whose pre-read timed out: NOT unknown (no write was sent)',
          res.ok === false && !res.unknown && writes.length === 0, res);
    check('B ...and it reads as an ordinary failure', /Nothing was changed/.test(text) && !/may have completed/.test(text), text);
  }

  // ---- C. row.update re-reads the record after a timeout -------------------------
  {
    const patches = []; const reads = [];
    const record = { Status: { id: 3, value: 'Open', color: 'blue' }, Amount: '10.00', Notes: 'old' };
    const upd = { kind: 'row.update', method: 'PATCH', endpoint: '/x',
                  target: { tableId: 7, rowId: 21, pageId: 'pg', widgetId: 'w1', before: { Status: 3, Amount: 10, Notes: 'old' } },
                  payload: { Status: 4, Amount: 12.5, Notes: 'new' } };
    let landed = true;
    const m = load({
      patchBrRecord: async (...a) => {
        patches.push(a);
        if (landed) Object.assign(record, { Status: { id: 4, value: 'Done', color: 'green' }, Amount: '12.50', Notes: 'new' });
        throw timeoutErr();
      },
      getBrRecord: async (...a) => { reads.push(a); return { ...record }; },
    });
    let res = await m.applyProposal({ id: 'p1', ops: [upd] }, { executors: m.EXECUTORS });
    check('C the write landed, only its answer was lost -> the op counts as DONE',
          res.ok === true && res.applied === 1, res);
    check('C ...and its inverse restores target.before',
          JSON.stringify(res.inverseOps) === JSON.stringify([{ kind: 'row.patch', tableId: 7, rowId: 21,
            restore: { Status: 3, Amount: 10, Notes: 'old' }, applied: upd.payload,   // T2141
            pageId: 'pg', widgetId: 'w1' }]), res.inverseOps);
    check('C the re-read goes through the same widget context', reads.length === 1 && reads[0][2] === 'pg' && reads[0][3] === 'w1');
    check('C row.update is sent with timeoutMs 60000', patches[0][6]?.timeoutMs === 60000, patches[0][6]);

    // the record still holds the old values (the server has not finished, or never started)
    landed = false;
    Object.assign(record, { Status: { id: 3, value: 'Open', color: 'blue' }, Amount: '10.00', Notes: 'old' });
    res = await m.applyProposal({ id: 'p2', ops: [upd] }, { executors: m.EXECUTORS });
    check('C old values still there -> stays UNKNOWN, never rounded up to done',
          res.ok === false && res.unknown === true && res.inverseOps.length === 0);

    // one of three values landed: not confirmed
    record.Notes = 'new';
    res = await m.applyProposal({ id: 'p3', ops: [upd] }, { executors: m.EXECUTORS });
    check('C a partial match is not a confirmation', res.ok === false && res.unknown === true);

    // the re-read itself fails
    const m2 = load({ patchBrRecord: async () => { throw networkErr(); }, getBrRecord: async () => { throw networkErr(); } });
    res = await m2.applyProposal({ id: 'p4', ops: [upd] }, { executors: m2.EXECUTORS });
    check('C a failed re-read answers "not confirmed"', res.ok === false && res.unknown === true);

    // an ordinary refusal does not re-read at all
    let read = 0;
    const m3 = load({ patchBrRecord: async () => { throw refusedErr(); }, getBrRecord: async () => { read++; return {}; } });
    res = await m3.applyProposal({ id: 'p5', ops: [upd] }, { executors: m3.EXECUTORS });
    check('C a 422 is a refusal: no re-read, not unknown', res.ok === false && !res.unknown && read === 0);

    check('C writeShape: link list of {id,value} -> ids; people keep {id}',
          JSON.stringify(m.writeShape([1, 2], [{ id: 1, value: 'A' }, { id: 2, value: 'B' }])) === '[1,2]'
          && JSON.stringify(m.writeShape([{ id: 5 }], [{ id: 5, name: 'Jan' }])) === '[{"id":5}]');
  }

  // ---- D. a rollback that strands a step keeps that step's inverse ---------------
  {
    const log = [];
    const res = await applyProposal({ id: 'p1', ops: [op(1), op(2), op(3), op(4)] },
      { executors: { k: makeExec(log, { failOn: 4, err: refusedErr, failUndoOn: 2 }) } });
    check('D ordinary failure, undo of step 2 refused: step 2 stranded, 1 and 3 rolled back',
          res.stranded.length === 1 && res.stranded[0].op.target.n === 2 && res.rolledBack === 2 && !res.unknown);
    check('D the stranded step carries its inverse for storing with `failed`',
          JSON.stringify(res.inverseOps) === JSON.stringify([{ kind: 'row.patch', tableId: 1, rowId: 2, restore: {} }]));
    const log2 = [];
    const res2 = await applyProposal({ id: 'p1', ops: [op(1), op(2), op(3)] },
      { executors: { k: async (o) => {
        if (o.target.n === 3) throw refusedErr();
        log2.push(o.target.n);
        return { inverse: { kind: 'row.patch', tableId: 1, rowId: o.target.n, restore: {} },
                 undo: async () => { throw new Error('no'); }, redo: async () => {} };
      } } });
    check('D two stranded steps come back in EXECUTION order (the server matches them to ops in order)',
          JSON.stringify(res2.inverseOps.map(i => i.rowId)) === '[1,2]', res2.inverseOps);
    const text = describeResult(res2);
    check('D the stranded sentence is unchanged', /2 change\(s\) could NOT be undone and are still applied/.test(text), text);
  }

  // ---- E. applyStored: failed (never proposed) + inverse_ops, report repeated ----
  {
    const posts = [];
    let failReport = 0;
    const stub = (res) => loadModule(path.join(SRC, 'state/aiProposalActions.js'), { inject: {
      setProposalStatus: async (id, to, extra) => {
        posts.push({ to, extra });
        if (to !== 'applying' && failReport > 0) { failReport--; throw networkErr(); }
        return {};
      },
      proposalDependents: async () => ({ dependents: [] }),
      applyProposal: async () => res,
      describeResult: () => 'SENTENCE',
      runInverseOps: notCalled('runInverseOps'),
      outcomeUnknown: (e) => !!(e && (e.isTimeout || e.isDbError || e.isNetworkError)),
      provenanceHeaders: () => ({}),
      landingPageId: () => null,
    } });
    const row = { id: 'prp_1', status: 'proposed', proposal: { ops: [] } };
    const inv = [{ kind: 'row.patch', tableId: 1, rowId: 1, restore: {} }];
    const realSetTimeout = global.setTimeout;
    global.setTimeout = (fn) => realSetTimeout(fn, 0);   // the 2 s pause before the repeated report

    let a = stub({ ok: false, unknown: true, stranded: [{ unknown: true }], inverseOps: inv });
    let r = await a.applyStored(row);
    check('E unknown outcome -> status failed, not proposed', posts.length === 2 && posts[1].to === 'failed', posts);
    check('E ...with the error sentence and the inverse_ops of the kept steps',
          posts[1].extra.error === 'SENTENCE' && JSON.stringify(posts[1].extra.inverse_ops) === JSON.stringify(inv));
    check('E ...and the caller gets the sentence', r.ok === false && r.message === 'SENTENCE');

    posts.length = 0;
    a = stub({ ok: false, unknown: true, stranded: [{ unknown: true }], inverseOps: [] });
    await a.applyStored(row);
    check('E unknown on the first step -> failed, no inverse_ops key', posts[1].to === 'failed' && !('inverse_ops' in posts[1].extra));

    posts.length = 0;
    a = stub({ ok: false, stranded: [{}], inverseOps: inv });
    await a.applyStored(row);
    check('E rollback stranded a step -> failed WITH its inverse', posts[1].to === 'failed' && posts[1].extra.inverse_ops.length === 1);

    posts.length = 0;
    a = stub({ ok: false, stranded: [], inverseOps: [] });
    await a.applyStored(row);
    check('E clean failure (everything rolled back) -> proposed, retryable', posts[1].to === 'proposed' && !('inverse_ops' in posts[1].extra));

    posts.length = 0; failReport = 1;
    a = stub({ ok: false, unknown: true, stranded: [{ unknown: true }], inverseOps: inv });
    r = await a.applyStored(row);
    check('E a report that got no answer is sent once more', posts.filter(p => p.to === 'failed').length === 2 && r.message === 'SENTENCE', posts);

    posts.length = 0; failReport = 2;
    r = await a.applyStored(row);
    check('E two lost reports: the user is told the status was not saved',
          /status could not be saved/.test(r.message) && /do not apply it again/.test(r.message), r.message);
    failReport = 0;
    global.setTimeout = realSetTimeout;

    check('E canApplyAgain: failed with nothing recorded',
          a.canApplyAgain({ status: 'failed', inverse_ops: [], backup: null }) === true
          && a.canApplyAgain({ status: 'failed', inverse_ops: null }) === true);
    check('E canApplyAgain: refused while steps are recorded or a backup exists',
          a.canApplyAgain({ status: 'failed', inverse_ops: inv }) === false
          && a.canApplyAgain({ status: 'failed', inverse_ops: [], backup: { kind: 'field.delete' } }) === false
          && a.canApplyAgain({ status: 'proposed' }) === false);
    check('E canUndo: applied, or failed with recorded steps',
          a.canUndo({ status: 'applied' }) && a.canUndo({ status: 'failed', inverse_ops: inv })
          && !a.canUndo({ status: 'failed', inverse_ops: [] }) && !a.canUndo({ status: 'applying' }));
  }

  // ---- F. every structural op, row.update and their inverses name a timeout ------
  {
    const seen = [];   // { verb, url, timeoutMs }
    const note = (verb) => async (url, body, opts) => { seen.push({ verb, url, timeoutMs: opts?.timeoutMs }); return REPLY[verb](url); };
    const REPLY = {
      POST: (url) => (url === '/api/raw/tables' ? { id: 60, name: 'T' } : { id: 9, name: 'F', type: 'text' }),
      PATCH: () => ({ id: 9, name: 'F', type: 'text' }),
      DELETE: () => ({}),
    };
    const m = load({
      apiGet: async (url) => {
        if (url.endsWith('/usage')) return { checkable: true, rows_with_value: 0 };
        if (url.includes('/data?')) return { total: 0 };
        if (url.endsWith('/schema')) return { fields: [] };
        if (url === '/api/raw/tables') return [{ id: 50, name: 'Stock' }];
        return { id: 9, name: 'F', type: 'number' };
      },
      apiPost: note('POST'),
      apiPatch: note('PATCH'),
      apiDelete: async (url, body, opts) => { seen.push({ verb: 'DELETE', url, timeoutMs: opts?.timeoutMs }); return {}; },
      patchBrRecord: async (t, r, f, p, w, rt, opts) => { seen.push({ verb: 'ROWPATCH', url: `row ${t}/${r}`, timeoutMs: opts?.timeoutMs }); return {}; },
      getProposalBackup: async () => ({ values: { 1: 5, 2: 6 }, rowCount: 2 }),
      getProposalUndoPlan: async () => ({ fields: [{ fieldId: 9, putBack: [1, 2], keptEdited: 0 }] }),
    });
    const ctx = { headers: {}, proposalId: 'prp_x' };
    const run = async (label, fn, want) => {
      seen.length = 0;
      await fn();
      const writes = seen.filter(s => s.verb !== 'GET');
      check(`F ${label}: every write carries timeoutMs ${want}`,
            writes.length > 0 && writes.every(s => s.timeoutMs === want), writes);
    };
    const E = m.EXECUTORS;
    const fieldT = { tableId: 50, fieldId: 9 };
    // The list. A structural executor or inverse that is not here has no pinned limit.
    await run('table.create', () => E['table.create']({ kind: 'table.create', target: {}, payload: { name: 'T' } }, ctx), 150000);
    await run('field.create', () => E['field.create']({ kind: 'field.create', target: { tableId: 50 }, payload: { name: 'F', type: 'text' } }, ctx), 150000);
    await run('field.update', () => E['field.update']({ kind: 'field.update', target: fieldT, payload: { description: 'x' } }, ctx), 150000);
    await run('field.type_change', () => E['field.type_change']({ kind: 'field.type_change', endpoint: '/x', target: fieldT, payload: { type: 'text' } }, ctx), 150000);
    await run('field.delete', () => E['field.delete']({ kind: 'field.delete', target: fieldT }, ctx), 150000);
    await run('table.delete', () => E['table.delete']({ kind: 'table.delete', target: { tableId: 50 } }, ctx), 150000);
    await run('row.update', () => E['row.update']({ kind: 'row.update', target: { tableId: 50, rowId: 3, before: { a: 1 } }, payload: { a: 2 } }, ctx), 60000);
    // redo closures: the same limit as the first run (a redo is the same write)
    for (const [o, want] of [
      [{ kind: 'table.create', target: {}, payload: { name: 'T' } }, 150000],
      [{ kind: 'field.create', target: { tableId: 50 }, payload: { name: 'F', type: 'text' } }, 150000],
      [{ kind: 'field.delete', target: fieldT }, 150000],
      [{ kind: 'table.delete', target: { tableId: 50 } }, 150000],
      [{ kind: 'row.update', target: { tableId: 50, rowId: 3, before: { a: 1 } }, payload: { a: 2 } }, 60000],
    ]) {
      const r = await E[o.kind](o, ctx);
      await run(`redo of ${o.kind}`, () => r.redo(), want);
    }
    await run('inverse row.patch', () => m.runInverse({ kind: 'row.patch', tableId: 50, rowId: 3, restore: { a: 1 } }, {}), 60000);
    await run('inverse field.patch', () => m.runInverse({ kind: 'field.patch', tableId: 50, fieldId: 9, restore: { description: '' } }, {}), 150000);
    await run('inverse table.delete_if_seed', () => m.runInverse({ kind: 'table.delete_if_seed', tableId: 60, seeded: 2, fields: [] }, {}), 150000);
    await run('inverse field.delete_if_empty', () => m.runInverse({ kind: 'field.delete_if_empty', tableId: 50, fieldId: 9 }, {}), 150000);
    await run('inverse field.restore_trashed', () => m.runInverse({ kind: 'field.restore_trashed', tableId: 50, fieldId: 9 }, {}), 150000);
    await run('inverse table.restore_trashed', () => m.runInverse({ kind: 'table.restore_trashed', tableId: 50 }, {}), 150000);
    await run('inverse field.restore_type (PATCH back + bulk-patch of the values)',
              () => m.runInverse({ kind: 'field.restore_type', tableId: 50, fieldId: 9, before: { name: 'F', type: 'number' }, afterType: 'number', proposalId: 'prp_x' }, {}), 150000);
    check('F ...and the value refill really went through bulk-patch',
          seen.some(s => s.verb === 'POST' && s.url.includes('/rows/bulk-patch')), seen);
  }

  console.log('');
  if (FAILS.length) {
    console.log(`FAILED ${FAILS.length}:`);
    FAILS.forEach(f => console.log('  - ' + f));
    process.exit(1);
  }
  console.log('proposal apply (unknown outcome, T2146) OK');
})().catch((e) => { console.error(e); process.exit(1); });
