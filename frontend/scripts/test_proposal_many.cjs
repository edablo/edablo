// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_proposal_many.cjs -- T2579: the same values in many records, on the
// real executor and inverse with a fake API: one request, the lost answer, Undo that puts
// back all, a part (with the list) or nothing. And a button of a record in the chat.
// Run: node frontend/scripts/test_proposal_many.cjs
const path = require('path');
const fs = require('fs');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const check = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const httpErr = (status, m = 'x') => Object.assign(new Error(m), { status });
const timeout = () => Object.assign(new Error('timed out'), { isTimeout: true });

let db, gone, log, patch;
const rows = [{ id: 1, record: 'A', before: { S: 7 } }, { id: 2, record: 'B', before: { S: null } }];
const reset = () => { db = { 1: 7, 2: null }; gone = new Set(); log = []; patch = null; };
// The server's plan, in short: held = the new value, already = the old one, else left.
const plan = () => {
  const out = { total: rows.length, held: 0, already: 0, back: [], left: [] };
  for (const r of rows) {
    if (gone.has(r.id)) out.left.push({ id: r.id, record: r.record, why: 'no longer there for you' });
    else if (db[r.id] === 'Done') { out.held++; out.back.push({ ...r.before, id: r.id }); }
    else if (db[r.id] === r.before.S) out.already++;
    else out.left.push({ id: r.id, record: r.record, why: 'changed since' });
  }
  return { rows: out };
};
const ops = loadModule(path.join(SRC, 'state/proposalOps.js'), { inject: {} });
const M = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: {
  undoStore: { recordAction: () => {} },
  assertOpAllowed: ops.assertOpAllowed, assertHighRiskAlone: ops.assertHighRiskAlone,
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }), proposalLabel: () => 'AI',
  apiGet: async () => ({}), apiPatch: async () => ({}), apiPut: async () => ({}), apiDelete: async () => ({}), apiPost: async () => ({}), putFieldMeta: async () => ({}),
  patchBrRecord: async () => ({}), addBrRow: async () => ({}), duplicateBrRow: async () => ({}), deleteBrRow: async () => ({}), getBrRecord: async () => ({}),
  getProposalBackup: async () => ({}),
  getProposalUndoPlan: async (id) => { log.push(['PLAN', id]); return plan(); },
  bulkPatchBrRows: async (t, items, p, w, o) => {
    log.push(['BULK', t, items, p, w, o?.headers?.['X-Edablo-Origin']]);
    if (patch && !patch.lands) throw patch.error;
    for (const i of items) db[i.id] = i.S;
    if (patch) throw patch.error;
    return { items };
  },
} });
const { applyProposal, runInverseOps, INVERSE_KINDS } = M;
const op = (x = {}) => ({ kind: 'row.update_many', method: 'POST', endpoint: '/api/baserow/tables/{table_id}/rows/bulk-patch',
  target: { tableId: 9, pageId: 'p', widgetId: 'w', rows, ...x }, payload: { S: 'Done' } });
const bulks = () => log.filter(l => l[0] === 'BULK');

(async () => {
  reset();
  let r = await applyProposal({ id: 'prp_1', ops: [op()] });
  check('one request for all, through the widget, with the AI headers', r.ok && bulks().length === 1
    && JSON.stringify(bulks()[0]) === '["BULK",9,[{"S":"Done","id":1},{"S":"Done","id":2}],"p","w","ai"]', [r, log]);
  const inv = r.inverseOps;
  check('one stored inverse, on the shared list', inv.length === 1 && inv[0].kind === 'row.patch_many' && INVERSE_KINDS.includes('row.patch_many'), inv);
  let u = await runInverseOps(inv, { 'X-Edablo-Origin': 'ai' }, { precheck: true });
  check('Undo: each record gets its own earlier value, nothing to say', !u.stranded.length && db[1] === 7 && db[2] === null && !u.notes.length && bulks()[1][5] === 'ai', [u, db]);
  log = [];
  u = await runInverseOps(inv, {}, { precheck: true });
  check('Undo again: nothing is written a second time', !u.stranded.length && !bulks().length, [u, log]);

  reset(); await applyProposal({ id: 'prp_1', ops: [op()] });
  db[2] = 'Lost';
  u = await runInverseOps(inv, {}, { precheck: true });
  check('one edited since: it is left, the other goes back, both are said', !u.stranded.length && db[1] === 7 && db[2] === 'Lost'
    && u.notes.join() === '1 record of 2 put back. Left as they are: "B" (changed since).', [u, db]);

  reset(); await applyProposal({ id: 'prp_1', ops: [op()] });
  db[1] = 'x'; gone.add(2); log = [];
  u = await runInverseOps(inv, {}, { precheck: true });
  check('none can go back: refused as edited, every record named, nothing written', u.refused && u.stranded[0].error.status === 409 && u.stranded[0].error.named
    && /"A" \(changed since\); "B" \(no longer there/.test(u.stranded[0].error.message) && !bulks().length, u);

  reset(); patch = { lands: true, error: timeout() };
  r = await applyProposal({ id: 'prp_1', ops: [op()] });
  check('no answer, but every record holds the values: applied, with its Undo', r.ok && r.inverseOps.length === 1, r);
  u = await runInverseOps(inv, {}, {});
  check('no answer to the Undo, but all is back: undone', !u.stranded.length && db[1] === 7, u);
  reset(); patch = { error: timeout() };
  r = await applyProposal({ id: 'prp_1', ops: [op()] });
  check('no answer and the values are not there: unknown, never "nothing was changed"', !r.ok && r.unknown === true, r);
  reset(); patch = { error: httpErr(422, 'no') };
  r = await applyProposal({ id: 'prp_1', ops: [op()] });
  check('refused: nothing changed, no Undo owed', !r.ok && !r.unknown && db[1] === 7 && !r.stranded?.length, r);
  reset(); await applyProposal({ id: 'prp_1', ops: [op()] }); patch = { error: httpErr(422, 'no') };
  u = await runInverseOps(inv, {}, { precheck: true });
  check('an Undo the server refuses is reported, not swallowed', u.stranded.length === 1 && db[1] === 'Done', u);

  // T2580: a shift -- the dates stand with each record, there is no payload.
  const day = (id, b, a) => ({ id, record: `R${id}`, before: { S: b }, after: { S: a } });
  const shift = (x = {}, payload) => ({ kind: 'row.shift', method: 'POST', endpoint: '/api/baserow/tables/{table_id}/rows/bulk-patch',
    target: { tableId: 9, pageId: 'p', widgetId: 'w', rowId: 1, days: 3, rows: [day(1, '2026-01-01', '2026-01-04'), day(2, '2026-02-27', '2026-03-02')], ...x }, ...(payload ? { payload } : {}) });
  reset(); r = await applyProposal({ id: 'prp_1', ops: [shift()] });
  check('shift: one request, every record its own date, the same stored inverse', r.ok && bulks().length === 1
    && JSON.stringify(bulks()[0][2]) === '[{"S":"2026-01-04","id":1},{"S":"2026-03-02","id":2}]' && r.inverseOps[0].kind === 'row.patch_many', [r, log]);

  const refuses = async (list) => { log = []; const x = await applyProposal({ id: 'x', ops: list }).then(y => (y.ok ? null : 'no'), e => e.message); return x && !log.length ? x : null; };
  reset();
  check('with another change: refused before the first request', /never goes together/.test(await refuses([op(), op()])));
  check('201 records / none / no values: refused', await refuses([op({ rows: Array.from({ length: 201 }, (_, i) => ({ id: i + 1 })) })])
    && await refuses([op({ rows: [] })]) && await refuses([{ ...op(), payload: {} }]));

  check('shift: alone, with dates, without a payload', await refuses([shift(), op()]) && await refuses([shift({ rows: [{ id: 1, before: { S: 'x' } }] })])
    && await refuses([shift({}, { S: 'x' })]) && await refuses([shift({ rows: [] })]));

  // The owner without a widget that has Bulk edit: Raw Data. Through the REAL URL builder --
  // it drops a context without a widget id, and the route then refuses (403).
  const api = loadModule(path.join(SRC, 'api/baserow.js'), { inject: { recordOpCtxOf: () => null } });
  const realFetch = globalThis.fetch, urls = [];
  globalThis.fetch = async (u) => { urls.push(String(u)); return { ok: true, status: 200, headers: { get: () => 'application/json' }, json: async () => ({ items: [] }), text: async () => '{"items":[]}' }; };
  for (const w of ['__raw', null]) {
    reset(); await applyProposal({ id: 'prp_1', ops: [op({ pageId: '__raw', widgetId: w })] });
    u = await runInverseOps([{ kind: 'row.patch_many', tableId: 9, pageId: '__raw', widgetId: w, proposalId: 'prp_1' }], {}, { precheck: true });
    urls.length = 0;
    for (const b of bulks()) await api.bulkPatchBrRows(b[1], b[2], b[3], b[4]);
    check(`Raw Data${w ? '' : ', a card stored without the widget'}: Apply and Undo both say where they write`, bulks().length === 2 && !u.stranded.length
      && urls.length === 2 && urls.every(x => /widgetId=__raw&pageId=__raw/.test(x)), [urls, bulks(), u]);
  }
  globalThis.fetch = realFetch;

  const ev = loadModule(path.join(SRC, 'components/assistant/chatEvents.js'), { inject: { i18next: { t: k => k }, refusalText: e => e.message } });
  const b = { id: '9/1/l/w/b', ref: { tableId: 9 }, button: { label: 'Send' } };
  let m = ev.startTurn([], 'send it');
  m = ev.applyEvent(ev.applyEvent(ev.applyEvent(m, { type: 'button', data: b }), { type: 'button', data: b }), { type: 'button', data: { id: 'x' } });
  check('a button event: one button on the answer, a malformed one is dropped', m[1].buttons.length === 1, m[1]);
  check('an answer that is only a button is an answer', !ev.endTurn(m)[1].error, ev.endTurn(m)[1]);
  check('a stored conversation brings it back', ev.fromThread({ messages: [{ role: 'assistant', buttons: [b] }] })[0].buttons[0] === b);
  const dir = path.join(SRC, 'components/assistant');
  const runs = fs.readdirSync(dir).filter(f => /actions\/run|useActions/.test(fs.readFileSync(path.join(dir, f), 'utf8')));
  const card = fs.readFileSync(path.join(dir, 'RecordActionCard.jsx'), 'utf8');
  check('only the button itself can run an action, by a click', runs.join() === 'RecordActionCard.jsx' && /onRun=\{run\}/.test(card)
    && !/useEffect/.test(card) && (card.match(/\brun\b/g) || []).length === 2 + (card.match(/\/run looks/g) || []).length, [runs, card.match(/\brun\b/g)]);

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
