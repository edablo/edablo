#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_manual_order_undo.cjs
 * Regression guard: dragging a row to a new Manual-order position is UNDOABLE — T1176.
 * Run: node frontend/scripts/test_manual_order_undo.cjs   (plain node, no framework)
 *
 * Extracts the REAL handleManualDrop out of src/components/table/useManualOrder.js
 * (React stubbed to identity, undoStore and the persist callbacks spied) so this
 * tracks the actual code rather than a copy of it.
 *
 * Why it exists: a drop was the ONE data write in the grid that never reached
 * the undo stack, so Ctrl+Z after dragging undid the previous, unrelated edit --
 * silently, and looking exactly like undo "not working". Every other drag in the
 * panel (Kanban, Calendar, Timeline) has always been undoable, so the grid was
 * breaking a rule users had already learnt elsewhere.
 *
 * The three persist branches need three different notions of "back", and NONE of
 * them can be reconstructed after the array is mutated -- which is the actual
 * trap in this file:
 *   kind=list   -> the previous csv (the order lives in one string on the parent row)
 *   kind=native -> the row that USED to follow the moved one (null = it was last)
 *   kind=field  -> the old ordinal; or, when there is no gap to bisect, the old
 *                  ordinal of every row the renumber touched
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const raw = fs.readFileSync(path.join(SRC, 'components/table/useManualOrder.js'), 'utf8');
const code = raw
  .replace(/^import .*$/gm, '')   // trailing comments live after the `;`, so match the LINE
  .replace(/export function/g, 'function')
  .replace(/export const/g, 'const');

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
// A missing undo entry must report as ONE red line, not a TypeError that kills
// the file: "the drop recorded nothing" is the exact regression this guard
// exists to catch, so it has to be legible among the other results.
const fire = (a, dir) => { try { a && a[dir] && a[dir](); } catch (e) { console.log('  (' + dir + ' threw: ' + e.message + ')'); } };

function ok(label, cond, detail) {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS  ' : 'FAIL  ') + label + (cond || detail === undefined ? '' : '   got ' + J(detail)));
}

// ── harness ────────────────────────────────────────────────────────────────
function build({ kind, rows, listValue = '', title = 'Ord' }) {
  const spy = { list: [], native: [], patch: [], bulk: [], actions: [], records: [] };
  const undoStore = {
    recordAction: (a) => spy.actions.push(a),
    record: (items, label) => spy.records.push({ items, label }),
  };
  const useMemo = (fn) => fn();
  const useCallback = (fn) => fn;
  const table = { getRowModel: () => ({ rows: rows.map(r => ({ original: r })) }) };

  const { useManualOrder } = new Function(
    'useMemo', 'useCallback', 'undoStore',   // T2028's writers are not reached by a drop
    code + NL + 'return { useManualOrder };')(useMemo, useCallback, undoStore);

  const hook = useManualOrder({
    manualOrderEnabled: true,
    manualOrderFieldId: kind === 'field' ? 'field_1' : null,
    manualOrderKind: kind,
    manualListValue: listValue,
    onManualListSave: (csv) => spy.list.push(csv),
    manualSortSelected: true,
    sorting: [],
    effectiveData: rows,
    activeGrouping: null,
    dataKeyRef: { current: { field_1: title } },
    tableId: 55,
    patchCell: (tid, rid, payload) => spy.patch.push({ tid, rid, payload }),
    bulkPatchCells: (tid, items) => { spy.bulk.push({ tid, items }); return Promise.resolve(); },
    reloadBrData: () => {},
    moveRowNative: (tid, rid, beforeId) => spy.native.push({ tid, rid, beforeId }),
    tableInstRef: { current: table },
  });
  return { hook, spy };
}

const R = (id, ord) => ({ Id: id, Ord: ord });

// ── kind=list: undo restores the PREVIOUS csv, redo the new one ────────────
{
  const rows = [R(1), R(2), R(3), R(4)];
  const { hook, spy } = build({ kind: 'list', rows, listValue: '1,2,3,4' });
  hook.handleManualDrop(3, 1, true);           // drag row 3 above row 1
  ok('list: the new order is saved', spy.list[0] === '3,1,2,4', spy.list[0]);
  ok('list: an undo action was recorded', spy.actions.length === 1, spy.actions.length);
  ok('list: the label says what is undone', spy.actions[0]?.label === 'Reorder row', spy.actions[0]?.label);
  fire(spy.actions[0], 'undo');
  ok('list: undo restores the PREVIOUS csv', spy.list[1] === '1,2,3,4', spy.list[1]);
  fire(spy.actions[0], 'redo');
  ok('list: redo re-applies the new csv', spy.list[2] === '3,1,2,4', spy.list[2]);
}

// ── kind=native: undo puts it back in front of the row that used to follow ─
{
  const rows = [R(1), R(2), R(3), R(4)];
  const { hook, spy } = build({ kind: 'native', rows });
  hook.handleManualDrop(3, 1, true);           // 3 moves to the front
  ok('native: the move is persisted', spy.native.length === 1, spy.native.length);
  ok('native: ...before the row it now precedes', spy.native[0].beforeId === 1, spy.native[0]);
  fire(spy.actions[0], 'undo');
  ok('native: undo sends it back before its ORIGINAL follower (4)',
     spy.native[1] && spy.native[1].beforeId === 4, spy.native[1]);
  fire(spy.actions[0], 'redo');
  ok('native: redo repeats the move', spy.native[2] && spy.native[2].beforeId === 1, spy.native[2]);
}
{
  // The moved row was LAST: "back" is the end of the list, i.e. beforeId null.
  const rows = [R(1), R(2), R(3)];
  const { hook, spy } = build({ kind: 'native', rows });
  hook.handleManualDrop(3, 1, true);
  fire(spy.actions[0], 'undo');
  ok('native: a row dragged FROM the end goes back to the end (beforeId null)',
     spy.native[1] && spy.native[1].beforeId === null, spy.native[1]);
}

// ── kind=field, bisect: one ordinal, so an ordinary cell-edit undo ─────────
{
  const rows = [R(1, 10), R(2, 20), R(3, 30), R(4, 40)];
  const { hook, spy } = build({ kind: 'field', rows });
  hook.handleManualDrop(4, 2, true);           // 4 between 1 and 2 -> (10+20)/2
  ok('field: the bisected value is patched', spy.patch[0]?.payload?.Ord === 15, spy.patch[0]);
  ok('field: an undo entry was recorded', spy.records.length === 1, spy.records.length);
  const it = spy.records[0]?.items?.[0];
  ok('field: it names the moved row', it && it.rowId === 4, it);
  ok('field: it carries the OLD ordinal', it && it.oldVal === 40, it);
  ok('field: ...and the new one', it && it.newVal === 15, it);
  ok('field: it targets the right table and column',
     it && it.tableId === 55 && it.ft === 'Ord', it);
  ok('field: the label reads as a reorder', spy.records[0]?.label === 'Reorder row', spy.records[0]?.label);
}

// ── kind=field, renumber: N positions, and only the ones that MOVED ────────
{
  // The renumber branch is reached only when there is NO GAP to bisect, i.e. the
  // neighbours either side of the drop hold the SAME ordinal -- a real state after
  // an import or a half-finished earlier renumber. Ordinals 1,2,3,4 always leave a
  // gap, so a naive fixture silently exercises the bisect branch instead and the
  // case reads green while testing nothing.
  const rows = [R(1, 1), R(2, 2), R(3, 2), R(4, 4)];
  const { hook, spy } = build({ kind: 'field', rows });
  hook.handleManualDrop(4, 3, true);           // 4 between the two ordinal-2 rows
  ok('renumber: no bisect was possible, so a bulk patch went out',
     spy.bulk.length === 1 && spy.patch.length === 0, { b: spy.bulk.length, p: spy.patch.length });
  ok('renumber: it renumbers the visible list 1..N',
     J((spy.bulk[0]?.items || []).map(i => i.Ord)) === J([1, 2, 3, 4]), spy.bulk[0]?.items);
  ok('renumber: an undo entry was recorded', spy.records.length === 1, spy.records.length);

  const items = spy.records[0]?.items || [];
  const moved = items.map(i => i.rowId).sort();
  ok('renumber: rows whose ordinal did NOT change are left off the entry',
     J(moved) === J([3, 4]), items);
  const back = Object.fromEntries(items.map(i => [i.rowId, i.oldVal]));
  ok('renumber: the old ordinals are the pre-drag ones', J(back) === J({ 3: 2, 4: 4 }), back);
  const fwd = Object.fromEntries(items.map(i => [i.rowId, i.newVal]));
  ok('renumber: the new ordinals are the post-drag positions', J(fwd) === J({ 4: 3, 3: 4 }), fwd);
  ok('renumber: the label counts the rows it will restore',
     spy.records[0]?.label === 'Reorder 2 rows', spy.records[0]?.label);
  ok('renumber: every entry names the table and the column',
     items.every(i => i.tableId === 55 && i.ft === 'Ord'), items);
}
// ── kind=field: to the very top, and an order nobody has used yet (T2494) ──
{
  const { hook, spy } = build({ kind: 'field', rows: [R(1, '1.0000000000'), R(2, 2), R(3, 3)] });
  hook.handleManualDrop(3, 1, true);
  ok('top: the value stays above zero (the field takes no negative number)',
     spy.patch[0]?.payload?.Ord === 0.5 && spy.bulk.length === 0, { p: spy.patch, b: spy.bulk.length });
}
{
  const { hook, spy } = build({ kind: 'field', rows: [R(1, 0), R(2, 2), R(3, 3)] });
  hook.handleManualDrop(3, 1, true);
  ok('top: no room above zero, so the list is renumbered',
     spy.patch.length === 0 && J((spy.bulk[0]?.items || []).map(i => [i.id, i.Ord])) === J([[3, 1], [1, 2], [2, 3]]), { p: spy.patch, b: spy.bulk });
}
for (const [where, target, want] of [['the top', 1, [3, 1, 2]], ['the middle', 2, [1, 3, 2]]]) {
  const { hook, spy } = build({ kind: 'field', rows: [R(1, null), R(2, null), R(3, null)] });
  hook.handleManualDrop(3, target, true);
  ok(`new order, first drag to ${where}: empty positions are not zeros, the list gets 1..N`,
     spy.patch.length === 0 && J((spy.bulk[0]?.items || []).map(i => i.id)) === J(want), { p: spy.patch, b: spy.bulk });
}
{
  // A row dropped where it already is must not push a no-op onto the stack.
  const rows = [R(1, 1), R(2, 2), R(3, 3)];
  const { hook, spy } = build({ kind: 'field', rows });
  hook.handleManualDrop(2, 2, true);
  ok('a drop onto itself records nothing at all',
     spy.records.length === 0 && spy.actions.length === 0 && spy.bulk.length === 0,
     { r: spy.records.length, a: spy.actions.length, b: spy.bulk.length });
}

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
