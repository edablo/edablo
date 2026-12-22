// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_proposal_apply.cjs
 * T1754 S3 -- applying a Proposal, and what happens when it goes wrong.
 *
 * Runs the REAL applyProposal/rollback/describeResult out of
 * src/state/proposalApply.js, loaded through src_module.cjs with the write
 * helpers and undoStore INJECTED, so this tests the shipped logic rather than a
 * restatement of it. (Loaded, not text-sliced: a harness that cuts `export
 * const X` out of a source file breaks the day a size ratchet moves that
 * declaration, and reports it as "X not found" -- which reads like the code is
 * broken. T1655.) The write helpers are never reached anyway: applyProposal
 * takes its executors as a parameter, which is what makes "op 2 of 3 fails"
 * testable without a server.
 *
 * The cases that matter are the unhappy ones. A half-applied proposal that
 * says nothing is the outcome this whole contract exists to prevent, and it is
 * the outcome you get for free if rollback is written optimistically.
 *
 * Run:  node frontend/scripts/test_proposal_apply.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let recorded = [];           // undoStore.recordAction calls
let allowChecks = [];        // every op the client re-checked

// Injected, not stubbed by accident: every write helper throws if reached, so a
// future executor that starts writing for real inside this suite fails loudly
// instead of quietly hitting a no-op and passing.
const notCalled = (name) => () => { throw new Error(`${name} must not be reached in this test`); };
const inject = {
  undoStore: { recordAction: (a) => recorded.push(a) },
  assertOpAllowed: (op, i) => {
    allowChecks.push(op);
    if (!op || !op.kind) throw new Error(`ops[${i}]: not an object`);
    return true;
  },
  buildUrl: (op) => op.endpoint,
  patchBrRecord: notCalled('patchBrRecord'),
  addBrRow: notCalled('addBrRow'),
  deleteBrRow: notCalled('deleteBrRow'),
  putFieldMeta: notCalled('putFieldMeta'),   // T2116
  apiPost: notCalled('apiPost'),
  // T2071: the build executors read a before-state and write through these.
  apiGet: notCalled('apiGet'),
  apiPatch: notCalled('apiPatch'),
  apiPut: notCalled('apiPut'),
  apiDelete: notCalled('apiDelete'),
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }),
  proposalLabel: (p) => `AI proposal${p?.summary ? `: ${p.summary}` : ''}`,
};

const { applyProposal, describeResult, EXECUTORS } =
  loadModule(path.join(SRC, 'state/proposalApply.js'), { inject });

if (typeof applyProposal !== 'function') {
  throw new Error('applyProposal did not load -- a suite that cannot reach its subject passes vacuously');
}

let FAILS = [];
function check(name, cond) {
  console.log((cond ? 'PASS ' : 'FAIL ') + name);
  if (!cond) FAILS.push(name);
}

const op = (kind, n) => ({ kind, method: 'PATCH', endpoint: '/x', target: { n }, payload: { n } });

// A recording executor: logs what ran and what was undone, and can be told to
// fail on a chosen op, or to fail while UNDOING one.
function makeExec(log, { failOn = null, failUndoOn = null } = {}) {
  return async (o) => {
    if (o.target.n === failOn) throw new Error(`boom on ${o.target.n}`);
    log.push({ did: o.target.n });
    return {
      undo: async () => {
        if (o.target.n === failUndoOn) throw new Error(`undo failed on ${o.target.n}`);
        log.push({ undid: o.target.n });
      },
      redo: async () => { log.push({ redid: o.target.n }); },
    };
  };
}

(async () => {
  // ---- happy path ----------------------------------------------------------
  recorded = []; allowChecks = [];
  let log = [];
  let res = await applyProposal(
    { id: 'p1', source: 'fill-fields', summary: 'two things', ops: [op('row.update', 1), op('row.update', 2)] },
    { executors: { 'row.update': makeExec(log) } });
  check('all ops applied in order', res.ok && log.map(e => e.did).join(',') === '1,2');
  check('the client re-checked EVERY op against its own allowlist', allowChecks.length === 2);
  check('exactly ONE undo step for the whole proposal', recorded.length === 1);
  check('the step is labelled for a human', /AI fill|proposal/i.test(recorded[0].label || ''));
  check('the step carries the proposalId so history groups by it',
        recorded[0].meta && recorded[0].meta.ctx && recorded[0].meta.ctx.proposalId === 'p1');
  check('the step knows how many ops it covers', recorded[0].meta.ctx.ops === 2);

  // Ctrl+Z on that single step must take BOTH ops back, newest first.
  // NOTE: clear the log IN PLACE. The executors closed over this array when
  // they were built, so reassigning `log` would silently send their writes to
  // an array nobody reads -- the check would then compare two empty strings and
  // pass. (It did not pass: it failed, which is how this was noticed. A test
  // whose subject writes somewhere the assertion does not look is the same
  // vacuous-pass class the mirror test guards against.)
  log.length = 0;
  await recorded[0].undo();
  check('one undo reverses every op, newest first', log.map(e => e.undid).join(',') === '2,1');
  log.length = 0;
  await recorded[0].redo();
  check('redo re-applies in original order', log.map(e => e.redid).join(',') === '1,2');

  // ---- the ticket's Verify 4: op 2 of 3 fails ------------------------------
  recorded = []; log = [];
  res = await applyProposal(
    { id: 'p2', ops: [op('row.update', 1), op('row.update', 2), op('row.update', 3)] },
    { executors: { 'row.update': makeExec(log, { failOn: 2 }) } });
  check('a failing op fails the whole proposal', res.ok === false);
  check('it says WHICH op failed', res.failedAt === 1);
  check('the already-applied op was rolled back', log.map(e => e.undid || 'x').join(',').includes('1'));
  check('rollback count is reported', res.rolledBack === 1);
  check('op 3 was never attempted', !log.some(e => e.did === 3));
  check('NO undo step is left behind for a proposal that did not apply', recorded.length === 0);
  check('nothing is reported as applied', res.applied === 0);

  // ---- rollback itself fails: the user must be told ------------------------
  recorded = []; log = [];
  res = await applyProposal(
    { id: 'p3', ops: [op('row.update', 1), op('row.update', 2)] },
    { executors: { 'row.update': makeExec(log, { failOn: 2, failUndoOn: 1 }) } });
  check('a failed rollback does not throw out of applyProposal', res.ok === false);
  check('the op that could NOT be undone is reported as stranded', res.stranded.length === 1);
  check('the stranded entry names the op', res.stranded[0].op.target.n === 1);
  const msg = describeResult(res);
  check('the message says changes are STILL APPLIED', /still applied/i.test(msg));
  check('the message does not claim a clean rollback', !/nothing was changed/i.test(msg));

  // ---- wording for the ordinary failure ------------------------------------
  recorded = []; log = [];
  res = await applyProposal({ id: 'p4', ops: [op('row.update', 1), op('row.update', 2)] },
                            { executors: { 'row.update': makeExec(log, { failOn: 2 }) } });
  const msg2 = describeResult(res);
  check('an ordinary failure says nothing was changed', /nothing was changed/i.test(msg2));
  check('it names the step number a human can count to', /step 2/.test(msg2));
  check('describeResult stays silent on success',
        describeResult({ ok: true, stranded: [] }) === null);

  // ---- rollback:false -- the automations case (T21, decided in T1754) ------
  // A half-materialized workflow draft is an ordinary draft: visible, fixable,
  // deletable. Undoing it would throw away work the user may want to finish.
  // The price is that the review must SAY what survived, so that is asserted as
  // hard as the keeping itself.
  recorded = []; log.length = 0;
  res = await applyProposal(
    { id: 'p8', source: 'automations-generate',
      ops: [op('automation.node', 1), op('automation.node', 2), op('automation.node', 3)] },
    { rollback: false, executors: { 'automation.node': makeExec(log, { failOn: 3 }) } });
  check('rollback:false still reports failure', res.ok === false);
  check('what applied is KEPT, not undone', res.applied === 2 && res.rolledBack === 0);
  check('nothing was undone at all', !log.some(e => e.undid !== undefined));
  check('the result says so explicitly (kept)', res.kept === true);
  check('it knows how many were intended', res.total === 3);
  check('no undo step is recorded for a proposal that did not finish', recorded.length === 0);

  const kept = describeResult(res);
  check('the message leads with what SURVIVED, not with the failure',
        /^Created 2 of 3/.test(kept));
  check('it says the work is kept and fixable', /kept and can be fixed/i.test(kept));
  check('it says nothing was published -- the T21 rule the user cares about',
        /nothing was published/i.test(kept));
  check('it does NOT claim nothing was changed', !/nothing was changed/i.test(kept));

  // The default must stay rollback:true. A destructive default reached by
  // forgetting a flag is the failure this option could otherwise introduce.
  recorded = []; log.length = 0;
  res = await applyProposal({ id: 'p9', ops: [op('row.update', 1), op('row.update', 2)] },
                            { executors: { 'row.update': makeExec(log, { failOn: 2 }) } });
  check('rollback defaults to TRUE when the option is omitted',
        res.kept === false && res.rolledBack === 1);

  // ---- guards --------------------------------------------------------------
  recorded = [];
  res = await applyProposal({ id: 'p5', ops: [] }, {});
  check('an empty proposal is a no-op, not an error', res.ok && res.applied === 0);
  check('an empty proposal records no undo step', recorded.length === 0);

  let threw = null;
  try {
    await applyProposal({ id: 'p6', ops: [{ kind: null }] }, { executors: {} });
  } catch (e) { threw = e; }
  check('an op the client cannot vouch for throws BEFORE anything runs', threw !== null);

  recorded = []; log = [];
  res = await applyProposal({ id: 'p7', ops: [op('row.nosuch', 1)] },
                            { executors: { 'row.update': makeExec(log) } });
  check('a kind with no executor fails instead of silently skipping',
        res.ok === false && res.failedAt === 0);
  check('...and applies nothing', log.length === 0);

  // ---- every allowlisted kind has an executor ------------------------------
  // A kind the server may issue but the client cannot run is a button that
  // does nothing -- the same class the allowlist mirror guards on the routes.
  const { ALLOWED_OPS } = loadModule(path.join(SRC, 'state/proposalOps.js'), {});
  const kinds = Object.keys(ALLOWED_OPS || {});
  check('loaded the kind list (a vacuous check passes everything)', kinds.length > 0);
  for (const k of kinds) {
    check(`executor exists for ${k}`, typeof EXECUTORS[k] === 'function');
  }

  // ---- T2113: the high-risk executors and their inverses, against a fake API --
  // A second load with the api helpers INJECTED as a tiny in-memory Baserow: a
  // table 50 with field 9 (number, two values) that can be converted, deleted,
  // trashed and restored. The backup is what the server would have stored.
  {
    const calls = [];
    const db = {
      field: { id: 9, table_id: 50, name: 'Qty', type: 'number', number_decimal_places: 0, primary: false, order: 2 },
      trashedFields: [], trashedTables: [], tables: [{ id: 50, name: 'Stock' }],
      rows: {},
    };
    const backup = { kind: 'field.type_change', proposalId: 'prp_hr', rowCount: 3, exported: 2, truncated: false,
                     values: { '1': '12', '2': '7' } };
    const api = {
      apiGet: async (url) => {
        calls.push(['GET', url]);
        if (url === '/api/raw/tables/50/fields/9') return { ...db.field };
        if (url === '/api/raw/tables') return db.tables;
        if (url === '/api/raw/tables/50/trashed-fields') return { list: db.trashedFields.map(id => ({ id })) };
        if (url === '/api/raw/trashed-tables') return { list: db.trashedTables.map(id => ({ id })) };
        throw new Error('unexpected GET ' + url);
      },
      apiPatch: async (url, body) => { calls.push(['PATCH', url, body]); Object.assign(db.field, body); return { ...db.field }; },
      apiPost: async (url, body) => {
        calls.push(['POST', url, body]);
        if (url.endsWith('/convert-relational-to-select')) { db.field.type = body.target_type; return { ...db.field }; }
        if (url.includes('/rows/bulk-patch')) { for (const it of body.items) db.rows[it.id] = it; return { items: body.items }; }
        if (url === '/api/raw/tables/50/fields/9/restore') {
          if (!db.trashedFields.includes(9)) { const e = new Error('purged'); e.status = 410; throw e; }
          db.trashedFields = []; return { ok: true };
        }
        if (url === '/api/raw/tables/50/restore') {
          if (!db.trashedTables.includes(50)) { const e = new Error('gone'); e.status = 404; throw e; }
          db.trashedTables = []; return { ok: true };
        }
        throw new Error('unexpected POST ' + url);
      },
      apiDelete: async (url) => {
        calls.push(['DELETE', url]);
        if (url === '/api/raw/tables/50/fields/9') { db.trashedFields.push(9); return { ok: true }; }
        if (url === '/api/raw/tables/50') { db.trashedTables.push(50); return { ok: true }; }
        throw new Error('unexpected DELETE ' + url);
      },
      apiPut: notCalled('apiPut'),
      getProposalBackup: async (id) => { calls.push(['BACKUP', id]); return backup; },
      // T2450: the server's plan -- by default both backed-up cells are untouched
      getProposalUndoPlan: async (id) => { calls.push(['PLAN', id]); return undoPlan; },
    };
    let undoPlan = { fields: [{ fieldId: 9, name: 'Qty', putBack: [1, 2], keptEdited: 0 }] };
    const m = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: { ...inject, ...api } });

    // field.type_change: PATCH form
    let r = await m.EXECUTORS['field.type_change']({ kind: 'field.type_change', method: 'PATCH',
      endpoint: '/api/raw/tables/{table_id}/fields/{field_id}', target: { tableId: 50, fieldId: 'field_9' }, payload: { type: 'text' } },
      { headers: {}, proposalId: 'prp_hr' });
    check('T2113 type change PATCHes the field and reads the before first',
          calls[0][0] === 'GET' && calls[1][0] === 'PATCH' && db.field.type === 'text');
    check('T2113 inverse is field.restore_type with before, afterType and the proposal id',
          r.inverse.kind === 'field.restore_type' && r.inverse.before.type === 'number' && r.inverse.afterType === 'text'
          && r.inverse.proposalId === 'prp_hr' && r.inverse.fieldId === '9');
    // undo: type restored and values written back from the backup
    let why = await m.checkInverse(r.inverse);
    check('T2113 checkInverse passes while the field still has the type we gave it', why === null);
    calls.length = 0;
    const out = await m.runInverse(r.inverse, {});
    const patch = calls.find(c => c[0] === 'PATCH');
    const bulk = calls.find(c => c[0] === 'POST' && c[1].includes('/rows/bulk-patch'));
    check('T2113 restore PATCHes the definition back without ids/order/primary',
          patch && patch[2].type === 'number' && !('id' in patch[2]) && !('order' in patch[2]) && !('primary' in patch[2]) && !('table_id' in patch[2]));
    check('T2113 restore writes the backed-up values through bulk-patch keyed by field name',
          bulk && bulk[2].items.length === 2 && bulk[2].items[0].Qty === '12' && bulk[2].items[0].id === 1);
    check('T2113 the values write names the Raw Data context (owner, no widget)', bulk && /pageId=__raw/.test(bulk[1]));
    check('T2113 restore reports what it wrote', out.restored === 2 && out.total === 3);
    check('T2450 the plan is read BEFORE the type goes back',
          calls.findIndex(c => c[0] === 'PLAN') >= 0 && calls.findIndex(c => c[0] === 'PLAN') < calls.findIndex(c => c[0] === 'PATCH'));
    // T2450: row 2 was edited after the AI change -> kept, only row 1 written back
    undoPlan = { fields: [{ fieldId: 9, name: 'Qty', putBack: [1], keptEdited: 1 }] };
    db.field.type = 'text'; calls.length = 0;
    const out2 = await m.runInverse(r.inverse, {});
    const bulk2 = calls.find(c => c[0] === 'POST' && c[1].includes('/rows/bulk-patch'));
    check('T2450 an edited cell is not written back, the untouched one is',
          bulk2 && bulk2[2].items.length === 1 && bulk2[2].items[0].id === 1);
    check('T2450 the answer counts the kept cell', out2.restored === 1 && out2.keptEdited === 1 && /1 cell\(s\) edited since/.test(out2.note));
    // T2450: a proposal applied before the recording -> type back, NO values, said so
    undoPlan = { fields: [{ fieldId: 9, name: 'Qty', putBack: [], keptEdited: 0, keptReason: 'not_recorded' }] };
    db.field.type = 'text'; calls.length = 0;
    const out3 = await m.runInverse(r.inverse, {});
    check('T2450 not recorded -> no value written, the note says so',
          !calls.some(c => c[0] === 'POST' && c[1].includes('/rows/bulk-patch')) && out3.restored === 0 && /no values were written back/.test(out3.note));
    undoPlan = { fields: [{ fieldId: 9, name: 'Qty', putBack: [1, 2], keptEdited: 0 }] };
    // a later hand change blocks the undo
    db.field.type = 'boolean';
    why = await m.checkInverse(r.inverse);
    check('T2113 field changed again after the proposal -> 409, left in place', why && why.status === 409);
    db.field.type = 'number';

    // converter form
    calls.length = 0;
    r = await m.EXECUTORS['field.type_change']({ kind: 'field.type_change', method: 'POST',
      endpoint: '/api/raw/tables/{table_id}/fields/{field_id}/convert-relational-to-select', target: { tableId: 50, fieldId: 9 },
      payload: { target_type: 'single_select' } }, { headers: {}, proposalId: 'prp_hr' });
    check('T2113 converter form POSTs the converter route, never PATCH',
          calls.some(c => c[0] === 'POST' && c[1].endsWith('/convert-relational-to-select')) && !calls.some(c => c[0] === 'PATCH')
          && r.inverse.afterType === 'single_select');
    db.field.type = 'number';

    // restoreValue / restoreDefinition
    const def = { select_options: [{ id: 77, value: 'Open', color: 'blue' }, { id: 78, value: 'Done', color: 'green' }] };
    check('T2113 single select restored by option NAME -> new id', m.restoreValue('single_select', { id: 1, value: 'Done' }, def) === 78);
    check('T2113 multiple select restored by names', JSON.stringify(m.restoreValue('multiple_select', [{ value: 'Open' }, { value: 'Gone' }], def)) === '[77]');
    check('T2113 link restored as row ids', JSON.stringify(m.restoreValue('link_row', [{ id: 4, value: 'A' }, { id: 6, value: 'B' }], def)) === '[4,6]');
    check('T2113 computed fields are skipped', m.restoreValue('formula', 'x', def) === undefined);
    check('T2113 null stays null', m.restoreValue('text', null, def) === null);
    check('T2113 restoreDefinition re-creates options by value (ids dropped)',
          JSON.stringify(m.restoreDefinition({ id: 9, type: 'single_select', select_options: [{ id: 1, value: 'A', color: 'red' }] }).select_options) === '[{"value":"A","color":"red"}]');

    // field.delete -> trash -> restore; past the window -> says so
    calls.length = 0;
    r = await m.EXECUTORS['field.delete']({ kind: 'field.delete', method: 'DELETE', endpoint: '/api/raw/tables/{table_id}/fields/{field_id}',
      target: { tableId: 50, fieldId: 9 } }, { headers: {} });
    check('T2113 field.delete DELETEs after reading the name', calls[0][0] === 'GET' && calls[1][0] === 'DELETE' && r.inverse.kind === 'field.restore_trashed' && r.inverse.name === 'Qty');
    check('T2113 checkInverse sees the field in the trash', (await m.checkInverse(r.inverse)) === null);
    await m.runInverse(r.inverse, {});
    check('T2113 restore brings the field back (trash empty)', db.trashedFields.length === 0);
    why = await m.checkInverse(r.inverse);
    check('T2113 past the trash window the undo says so and points at the backup', why && /trash window/.test(why.message) && /backup/.test(why.message));
    let threw = null;
    try { await m.runInverse(r.inverse, {}); } catch (e) { threw = e; }
    check('T2113 runInverse on a purged field throws the same sentence', threw && /trash window/.test(threw.message));

    // table.delete -> NO force
    calls.length = 0;
    r = await m.EXECUTORS['table.delete']({ kind: 'table.delete', method: 'DELETE', endpoint: '/api/raw/tables/{table_id}',
      target: { tableId: 50 } }, { headers: {} });
    const del = calls.find(c => c[0] === 'DELETE');
    check('T2113 table.delete never passes force=true (the snapshot gate stays on)', del && del[1] === '/api/raw/tables/50');
    check('T2113 inverse names the table', r.inverse.kind === 'table.restore_trashed' && r.inverse.name === 'Stock');
    check('T2113 table in the trash -> undo may run', (await m.checkInverse(r.inverse)) === null);
    await m.runInverse(r.inverse, {});
    check('T2113 table restored', db.trashedTables.length === 0);

    // a bundle is refused by the client too
    let res2 = await m.applyProposal({ id: 'p9', ops: [
      { kind: 'field.delete', method: 'DELETE', endpoint: '/api/raw/tables/{table_id}/fields/{field_id}', target: { tableId: 50, fieldId: 9 } },
      { kind: 'field.create', method: 'POST', endpoint: '/api/raw/tables/{table_id}/fields', target: { tableId: 50 }, payload: { name: 'x', type: 'text' } },
    ] }, { executors: { 'field.delete': makeExec([]), 'field.create': makeExec([]) } }).catch(e => ({ thrown: e }));
    check('T2113 a high-risk op bundled with another op is refused before anything runs',
          res2.thrown && /only op/.test(res2.thrown.message));
  }

  // T2138: a field write rides the 150 s schema ceiling, not the 15 s fetch
  // default -- a description PATCH on a link to a big table timed out on northwind
  // and the proposal rolled back while the server finished. Apply, redo AND the
  // undo PATCH all carry it.
  {
    const seen = [];
    const field = { id: 9006, name: 'Linked BOM', description: '' };
    const m = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: { ...inject,
      apiGet: async () => ({ ...field }),
      apiPatch: async (url, body, opts) => { seen.push(opts || {}); Object.assign(field, body); return { ...field }; },
    } });
    const r = await m.EXECUTORS['field.update']({ kind: 'field.update', method: 'PATCH',
      endpoint: '/api/raw/tables/{table_id}/fields/{field_id}', target: { tableId: 875, fieldId: 9006 },
      payload: { description: 'x' } }, { headers: { 'X-Prov': '1' } });
    await r.redo();
    await m.runInverse(r.inverse, { 'X-Prov': '1' });
    check('T2138 field.update apply/redo/undo PATCH all use timeoutMs 150000',
          seen.length === 3 && seen.every(o => o.timeoutMs === 150000));
    check('T2138 the schema write keeps the provenance headers and skips the offline overlay',
          seen.every(o => o.headers && o.headers['X-Prov'] === '1' && o.noOfflineReport === true));
  }

  // T2135: addBrRow parses an HTTP error body instead of throwing -- a 422 must FAIL
  // row.create (status back to proposed), never come back as an applied create
  // with rowId null. And a create that worked carries its page/widget into the
  // add and into the row.delete inverse.
  {
    const adds = [];
    let reply = { detail: { Amount: ['Ensure that there are no more than 0 decimal places.'] } };
    const m = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: { ...inject,
      addBrRow: async (...a) => { adds.push(a); return reply; },
      getBrRecord: async () => ({ id: 19, Amount: 12, order: '1.0', Note: null }) } });
    const create = { kind: 'row.create', method: 'POST', endpoint: '/x',
                     target: { tableId: 1229, pageId: 'pg', widgetId: 'w1' }, payload: { Amount: 12.5 } };
    const bad = await m.applyProposal({ id: 'p1', ops: [create] }, { executors: m.EXECUTORS });
    check('T2135 a 422 body from addBrRow fails row.create (not an applied create without id)',
          bad.ok === false && /not created/.test(bad.error?.message || '') && /decimal places/.test(bad.error?.message || ''));
    reply = { id: 19, Amount: 12 };
    const good = await m.applyProposal({ id: 'p2', ops: [create] }, { executors: m.EXECUTORS });
    check('T2135 the add goes through the proposal widget (pageId, widgetId)',
          adds.length === 2 && adds[1][3] === 'pg' && adds[1][4] === 'w1');
    check('T2135 the row.delete inverse names the new id and the same widget',
          good.ok && JSON.stringify(good.inverseOps) === JSON.stringify([{ kind: 'row.delete', tableId: 1229, rowId: 19, pageId: 'pg', widgetId: 'w1', applied: { Amount: 12, Note: null } }]));
  }

  console.log('');
  if (FAILS.length) {
    console.log(`FAILED ${FAILS.length}:`);
    FAILS.forEach(f => console.log('  - ' + f));
    process.exit(1);
  }
  console.log(`proposal apply OK (${kinds.length} kinds, rollback and stranded-report covered)`);
})();
