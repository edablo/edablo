// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_fresh_before_batches.cjs -- T2149
// DataProposalCard re-reads every row.update's before-state ahead of Apply. A proposal
// can carry hundreds of ops, so the reads go out in batches, in op order. Runs the REAL
// withFreshBefore with stubbed reads.
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const withFreshBefore = requireExport(path.join(__dirname, '../src/components/assistant/freshBefore.js'), 'withFreshBefore');

let live = 0, peak = 0, calls = 0;
const getBrRecord = async (_tableId, rowId) => {
  calls++; live++; peak = Math.max(peak, live);
  await new Promise((r) => setTimeout(r, 1));
  live--;
  return { a: rowId === 2 ? 'moved' : 'old' };
};

let fails = 0;
const ok = (cond, msg) => { if (cond) console.log('ok  ', msg); else { fails++; console.error('FAIL', msg); } };

(async () => {
  const ops = Array.from({ length: 60 }, (_, i) => ({
    kind: 'row.update', target: { tableId: 1, rowId: i, before: { a: 'old' } }, payload: { a: 'new' },
  }));
  ops.splice(30, 0, { kind: 'field.create', target: {} });
  const row = { id: 'p', proposal: { ops } };
  const out = await withFreshBefore(row, getBrRecord);
  const fresh = out.row.proposal.ops;
  ok(calls === 60, `one read per row.update, none for other ops (${calls})`);
  ok(peak <= 6, `at most six reads at once (peak ${peak})`);
  ok(fresh.length === 61 && fresh[30].kind === 'field.create', 'keeps every op in its place');
  ok(fresh[59 + 1].target.rowId === 59 && fresh[0].target.rowId === 0, 'keeps op order across batches');
  ok(out.moved.length === 1 && out.moved[0] === 'a', 'reports the field that moved since the proposal');
  ok((await withFreshBefore({ proposal: {} }, getBrRecord)).row.proposal.ops.length === 0, 'a proposal without ops is fine');
  if (fails) { console.error(`\n${fails} failed`); process.exit(1); }
  console.log('\nall passed');
})();
