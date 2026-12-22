#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_sort_to_manual.cjs (T2028) -- "Save as manual order": the current sort
 * becomes the manual order. Runs the REAL plans (utils/manualOrderPlan.js) and the
 * REAL hook (React stubbed, writes spied), for all three homes of an order.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const J = JSON.stringify;
const read = rel => fs.readFileSync(path.join(SRC, rel), 'utf8')
  .replace(/^import .*$/gm, '').replace(/export function/g, 'function').replace(/export const/g, 'const');

const plan = new Function(read('utils/manualOrderPlan.js') + '\nreturn { renumberOrder, mergeIntoList, planNativeMoves, applyMoves };')();

// ── list: only the rows on screen change place ──────────────────────────────
ok('list: an empty order becomes the sorted ids', plan.mergeIntoList('', [3, 1, 2]) === '3,1,2');
ok('list: rows a filter hides keep their slots', plan.mergeIntoList('9,1,8,2,3', [3, 2, 1]) === '9,3,8,2,1', plan.mergeIntoList('9,1,8,2,3', [3, 2, 1]));
ok('list: a row the order never held is appended, none is lost', plan.mergeIntoList('1,2', [5, 2, 1]) === '5,2,1', plan.mergeIntoList('1,2', [5, 2, 1]));

// ── field: existing numbers are re-dealt ────────────────────────────────────
{
  const raw = { 1: '10', 2: '20', 3: '30' };
  ok('field: distinct numbers are re-dealt, not replaced by 1..N',
    J(plan.renumberOrder([3, 2, 1], id => raw[id])) === '[{"id":3,"oldVal":"30","newVal":10},{"id":1,"oldVal":"10","newVal":30}]', J(plan.renumberOrder([3, 2, 1], id => raw[id])));
  ok('field: missing numbers -> 1..N', J(plan.renumberOrder([2, 1], () => null).map(c => c.newVal)) === '[1,2]');
}

// ── native: replaying the moves really yields the target ─────────────────────
const replay = (cur, moves) => {
  const a = [...cur];
  for (const m of moves) { a.splice(a.indexOf(m.id), 1); a.splice(m.beforeId == null ? a.length : a.indexOf(m.beforeId), 0, m.id); }
  return a;
};
{
  let bad = null, seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let k = 0; k < 300 && !bad; k++) {
    const cur = Array.from({ length: 1 + Math.floor(rnd() * 12) }, (_, i) => i + 1);
    const next = [...cur].map(v => [rnd(), v]).sort((a, b) => a[0] - b[0]).map(x => x[1]);
    const there = plan.planNativeMoves(cur, next);
    if (J(replay(cur, there)) !== J(next) || J(replay(next, plan.planNativeMoves(next, cur))) !== J(cur)) bad = { cur, next, there };
  }
  ok('native: 300 random orders, there and back', !bad, J(bad));
  ok('native: an order already right costs no move', plan.planNativeMoves([1, 2, 3], [1, 2, 3]).length === 0);
  ok('native: one displaced row costs one move', plan.planNativeMoves([1, 2, 3, 4, 5], [5, 1, 2, 3, 4]).length === 1);
}

// ── the hook ────────────────────────────────────────────────────────────────
function build(over) {
  const spy = { list: [], native: [], bulk: [], actions: [], records: [], toasts: [], reloads: 0 };
  const rows = over.rows;            // rows as SORTED on screen
  const args = ['useMemo', 'useCallback', 'undoStore', 'moveBrRow', 'renumberOrder', 'mergeIntoList', 'planNativeMoves', 'applyMoves', 'showToast'];
  const { useManualOrder } = new Function(...args, read('components/table/useManualOrder.js') + '\nreturn { useManualOrder };')(
    f => f(), f => f,
    { recordAction: a => spy.actions.push(a), record: (items, label, opts) => spy.records.push({ items, label, opts }) },
    async (t, id, before, page, wid) => { spy.native.push({ id, before, page, wid }); if (over.failMove === true || spy.native.length === over.failMove) throw new Error('403'); },
    plan.renumberOrder, plan.mergeIntoList, plan.planNativeMoves, plan.applyMoves, m => spy.toasts.push(m));
  const hook = useManualOrder({
    manualOrderEnabled: true, manualOrderFieldId: over.kind === 'native' ? null : 'field_1', manualOrderKind: over.kind,
    manualListValue: over.csv ?? '', onManualListSave: over.noSave ? null : async csv => { spy.list.push(csv); return !over.failList; },
    manualSortSelected: false, sorting: [{ id: 'field_2', desc: false }], activeGrouping: null,
    effectiveData: over.loaded ?? rows, dataKeyRef: { current: { field_1: 'Ord' } }, tableId: 5,
    patchCell: () => {}, bulkPatchCells: async (t, items) => { spy.bulk.push(items); if (over.failBulk) throw Object.assign(new Error('x'), { reported: true }); },
    reloadBrData: async () => { spy.reloads++; }, moveRowNative: () => {}, pageId: 'p', widgetId: 'w', allowBulkEdit: true,
    tableInstRef: { current: { getRowModel: () => ({ rows: rows.map(r => ({ original: r })) }) } },
    ...over.props,
  });
  return { hook, spy };
}
const row = (Id, Ord) => ({ Id, Ord });

(async () => {
  {
    const { hook, spy } = build({ kind: 'field', rows: [row(3, 30), row(1, 10), row(2, 20)] });
    ok('field: resolves true', (await hook.onSortToManual()) === true);
    ok('field: ONE bulk write', spy.bulk.length === 1 && spy.bulk[0].length === 3, J(spy.bulk));
    ok('field: ONE undo step carrying the old numbers and the widget context', spy.records.length === 1 && spy.records[0].items[0].oldVal === 30 && spy.records[0].opts.ctx.widgetId === 'w', J(spy.records));
  }
  {
    const { hook, spy } = build({ kind: 'field', failBulk: true, rows: [row(2, 2), row(1, 1)] });
    ok('field: a refused write resolves false and leaves no undo step', (await hook.onSortToManual()) === false && spy.records.length === 0);
    ok('field: an outcome already reported is not announced twice', spy.toasts.length === 0, J(spy.toasts));
  }
  {
    const { hook, spy } = build({ kind: 'list', csv: '1,2,3', rows: [row(3), row(2), row(1)] });
    await hook.onSortToManual();
    await spy.actions[0].undo();
    ok('list: saved once, undo restores the previous list', J(spy.list) === '["3,2,1","1,2,3"]', J(spy.list));
  }
  {
    const { hook, spy } = build({ kind: 'list', csv: '1,2', failList: true, rows: [row(2), row(1)] });
    ok('list: a failed save resolves false, no undo step', (await hook.onSortToManual()) === false && spy.actions.length === 0);
  }
  {
    const { hook, spy } = build({ kind: 'native', loaded: [row(1), row(2), row(3)], rows: [row(3), row(1), row(2)] });
    await hook.onSortToManual();
    ok('native: the least moves, with the widget context, one reload', J(spy.native) === '[{"id":3,"before":1,"page":"p","wid":"w"}]' && spy.reloads === 1, J(spy));
    await spy.actions[0].undo();
    ok('native: undo moves it back to the end', spy.native[1].id === 3 && spy.native[1].before === null, J(spy.native));
  }
  {
    const { hook, spy } = build({ kind: 'native', failMove: true, loaded: [row(1), row(2)], rows: [row(2), row(1)] });
    ok('native: a refused move resolves false, says so, and re-reads the real order', (await hook.onSortToManual()) === false && spy.toasts.length === 1 && spy.reloads === 1, J(spy));
  }
  {
    // 5,4,3,2,1 from 1..5 = four moves; the third is refused.
    const up = [1, 2, 3, 4, 5].map(i => row(i));
    const { hook, spy } = build({ kind: 'native', failMove: 3, loaded: up, rows: [...up].reverse() });
    const res = await hook.onSortToManual();
    const sent = spy.native.slice(0, 2).map(m => ({ id: m.id, beforeId: m.before }));
    const left = replay([1, 2, 3, 4, 5], sent);
    ok('native: refused halfway -> false, one message, one undo step', res === false && spy.toasts.length === 1 && /in part \(2 of 4/.test(spy.toasts[0]) && spy.actions.length === 1, J(spy));
    ok('native: ...and the order really was left partly changed', J(left) !== '[1,2,3,4,5]', J(left));
    spy.native.length = 0; await spy.actions[0].undo();
    const back = spy.native.map(m => ({ id: m.id, beforeId: m.before }));
    ok('native: ...which that undo step takes back', J(replay(left, back)) === '[1,2,3,4,5]', J({ left, back }));
  }
  {
    const n = 500, up = Array.from({ length: n }, (_, i) => row(i + 1));
    const { hook, spy } = build({ kind: 'native', loaded: up, rows: [...up].reverse() });
    ok('native: over the limit nothing is sent and the reason is shown', (await hook.onSortToManual()) === false && spy.native.length === 0 && /Too many rows/.test(spy.toasts[0]), J(spy.toasts));
  }
  // ── when it is offered ────────────────────────────────────────────────────
  const offered = (kind, props, extra = {}) => !!build({ kind, rows: [row(1, 1)], props, ...extra }).hook.onSortToManual;
  ok('offered under a field sort', offered('field', {}));
  ok('NOT when the role may not reorder (manualOrderEnabled arrives gated)', !offered('field', { manualOrderEnabled: false }));
  ok('field: NOT without Bulk edit -- the server would refuse the write', !offered('field', { allowBulkEdit: false }));
  ok('native: Bulk edit is not needed', offered('native', { allowBulkEdit: false }));
  ok('NOT while Manual order itself is the sort', !offered('field', { manualSortSelected: true, sorting: [{ id: '__manual__' }] }));
  ok('NOT without a sort', !offered('field', { sorting: [] }));
  ok('NOT in a grouped table', !offered('field', { activeGrouping: [{ id: 'g' }] }));
  ok('NOT on a linked list the viewer cannot save', !offered('list', {}, { noSave: true }));

  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
