#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_kanban_drop_plan.cjs
 * T1479 action 3: what a dropped Kanban card is supposed to DO.
 * Run: node frontend/scripts/test_kanban_drop_plan.cjs   (plain node, stubs only)
 *
 * `handleDragEnd` was 116 lines of arithmetic and effects tangled together, so
 * every rule below was reachable only by dragging a card in a browser -- and
 * therefore never checked by anything. Splitting the DECISION out as planDrop()
 * makes each one a question with an answer:
 *
 *   - removing the source first, when it sits ABOVE the target slot (the -1)
 *   - a column change writes the option TEXT, and Uncategorized writes null
 *   - a lane change writes ONLY when the swimlane field is a single select;
 *     any other lane type is read-only and the card snaps back
 *   - both writes ride in ONE payload and ONE undo entry, so Ctrl+Z reverts
 *     the whole two-axis move
 *   - the manual slot is pinned in the TARGET cell, same lane only
 *   - taking manual control of a sorted column drops its sort override
 *
 * The plan is DATA, so each assertion compares a plan with an expected plan.
 * That is the reason for the split: a callback can only be run and hoped about.
 */
const fs = require('fs');
const path = require('path');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

let src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'Kanban', 'useKanbanDrop.js'), 'utf8');
src = src.split('\n').filter(l => !l.startsWith('import ')).join('\n').replace(/^export /gm, '');
const planDrop = new Function('rid', 'useCallback', 'patchBrRecord', 'undoStore', 'showToast',
  src + '\n; return planDrop;')((r) => r?.Id ?? r?.id, () => {}, () => {}, {}, () => {});

const R = (id) => ({ Id: id });
const cell = (ock, key, laneKey, ids) => ({ ock, key, laneKey, rows: ids.map(R) });
const stackField = { title: 'Status', uidt: 'SingleSelect' };

function world(cells) {
  return { cells, cellByOck: new Map(cells.map((c) => [c.ock, c])) };
}
const drag = (row, fromOck, fromColKey, fromLaneKey, overId) => ({
  active: { data: { current: { row, fromOck, fromColKey, fromLaneKey } } },
  over: { id: overId },
});
const run = (over = {}) => {
  const cells = over.cells || [cell('opt:A', 'opt:A', '__all__', [1, 2, 3])];
  const w = world(cells);
  return planDrop({
    event: over.event, hint: over.hint ?? null, stackField, swimlaneField: over.swimlaneField ?? null,
    twoD: !!over.swimlaneField, board: over.board || { lanes: [], columns: [] },
    cells: w.cells, cellByOck: w.cellByOck, orderMap: over.orderMap || {},
    colSort: over.colSort || {}, svalOf: over.svalOf || ((r) => (r.Id === 1 ? 'A' : '')),
  });
};

// -- nothing to do ----------------------------------------------------------
ok('a drop on nothing is a no-op', run({ event: { active: {}, over: null } }).action === 'none');
ok('a drag carrying no row is a no-op',
   run({ event: { active: { data: { current: {} } }, over: { id: 'opt:A' } } }).action === 'none');

// -- reorder inside one cell ------------------------------------------------
// Source at index 0, dropped into the gap at index 2: removing it first shifts
// everything up, so it must land at 1. This is the -1 the source comments warn
// about, and it had no test.
const up = run({ event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'row:3'), hint: { ock: 'opt:A', index: 2 } });
ok('dragging DOWN accounts for removing the source first',
   up.action === 'reorder' && up.order.ids.join() === '2,1,3', up.order);
const down = run({ event: drag(R(3), 'opt:A', 'opt:A', '__all__', 'row:1'), hint: { ock: 'opt:A', index: 0 } });
ok('CONTROL: dragging UP does not apply that adjustment',
   down.order.ids.join() === '3,1,2', down.order);
ok('a drop onto the slot it already occupies changes nothing',
   run({ event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'row:1'), hint: { ock: 'opt:A', index: 0 } }).action === 'none');
ok('a manual reorder drops the sort override on that column',
   run({ event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'row:3'), hint: { ock: 'opt:A', index: 2 },
         colSort: { 'opt:A': { field: 'x', dir: 'asc' } } }).clearSortKey === 'opt:A');
ok('CONTROL: with no override there is nothing to clear',
   run({ event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'row:3'), hint: { ock: 'opt:A', index: 2 } }).clearSortKey === null);

// -- moving between columns -------------------------------------------------
const two = [cell('opt:A', 'opt:A', '__all__', [1]), cell('opt:B', 'opt:B', '__all__', [9])];
const moved = run({ cells: two, event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'opt:B'), hint: { ock: 'opt:B', index: 1 } });
ok('a column change writes the option TEXT, not the column key',
   moved.patch && moved.patch.payload.Status === 'B', moved.patch);
ok('...carries one undo item with the old value',
   moved.patch.undoItems.length === 1 && moved.patch.undoItems[0].oldVal === 'A', moved.patch.undoItems);
ok('...and pins the card at the dropped slot in the target cell',
   moved.order.ock === 'opt:B' && moved.order.ids.join() === '9,1', moved.order);

const uncat = [cell('opt:A', 'opt:A', '__all__', [1]), cell('__uncat__', '__uncat__', '__all__', [])];
ok('dropping into Uncategorized clears the field with null, not the string "__uncat__"',
   run({ cells: uncat, event: drag(R(1), 'opt:A', 'opt:A', '__all__', '__uncat__') }).patch.payload.Status === null);

ok('a move that would write the value it already has sends no patch',
   run({ cells: two, event: drag(R(1), 'opt:A', 'opt:A', '__all__', 'opt:B'),
         svalOf: () => 'B' }).patch === null);

// -- swimlanes --------------------------------------------------------------
const lanes = [cell('L1##opt:A', 'opt:A', 'L1', [1]), cell('L2##opt:A', 'opt:A', 'L2', [])];
const board = { lanes: [{ key: 'L1', swimVal: 'One' }, { key: 'L2', swimVal: 'Two' }], columns: [] };
const swimSel = { title: 'Lane', uidt: 'SingleSelect' };
const crossSel = run({ cells: lanes, board, swimlaneField: swimSel,
                       event: drag(R(1), 'L1##opt:A', 'opt:A', 'L1', 'L2##opt:A') });
ok('a lane change on a single-select swimlane writes that field',
   crossSel.patch && crossSel.patch.payload.Lane === 'Two', crossSel.patch);
ok('...in the SAME payload as the column write when both changed',
   Object.keys(run({ cells: [cell('L1##opt:A', 'opt:A', 'L1', [1]), cell('L2##opt:B', 'opt:B', 'L2', [])],
                     board, swimlaneField: swimSel,
                     event: drag(R(1), 'L1##opt:A', 'opt:A', 'L1', 'L2##opt:B') }).patch.payload).sort().join() === 'Lane,Status');
ok('...as ONE undo step, so Ctrl+Z reverts the whole two-axis move',
   run({ cells: [cell('L1##opt:A', 'opt:A', 'L1', [1]), cell('L2##opt:B', 'opt:B', 'L2', [])],
         board, swimlaneField: swimSel,
         event: drag(R(1), 'L1##opt:A', 'opt:A', 'L1', 'L2##opt:B') }).patch.undoItems.length === 2);
const crossFree = run({ cells: lanes, board, swimlaneField: { title: 'Lane', uidt: 'SingleLineText' },
                        event: drag(R(1), 'L1##opt:A', 'opt:A', 'L1', 'L2##opt:A') });
ok('CONTROL: a non-single-select swimlane is read-only -- no lane write at all',
   !crossFree.patch || crossFree.patch.payload.Lane === undefined, crossFree.patch);
ok('a cross-lane move does NOT pin a manual slot (the card snaps back if read-only)',
   crossSel.order === null, crossSel.order);

// -- the hook's interface ---------------------------------------------------
// 22 values crossing one boundary. Read by AST from both sides so a name that
// stops being passed, or one that is passed and never read, fails here rather
// than becoming `undefined` inside a drag handler nobody runs in a test.
const { callArgObjectKeys, unreadParams } = require('./lib/freeVars.cjs');
const given = callArgObjectKeys(fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'Kanban', 'index.jsx'), 'utf8'), 'useKanbanDrop');
const takenAll = unreadParams(src, 'useKanbanDrop');
ok('the widget call site could be read at all', Array.isArray(given), given);
ok('the hook signature could be read at all', takenAll.params.length > 0, takenAll.params.length);
ok('every value the hook reads is handed to it',
   takenAll.params.every((n) => (given || []).includes(n)), takenAll.params.filter((n) => !(given || []).includes(n)));
ok('and nothing is handed over that the hook never reads',
   (given || []).every((n) => takenAll.params.includes(n)), (given || []).filter((n) => !takenAll.params.includes(n)));
ok('no dependency is declared and then ignored', takenAll.unread.length === 0, takenAll.unread);
ok('planDrop declares nothing it does not read either',
   unreadParams(src, 'planDrop').unread.length === 0, unreadParams(src, 'planDrop').unread);

// The writer moved out of index.jsx, so the eslint allowlist for the restricted
// PATCH import has to point HERE. Named in the guard because a stale allowlist
// entry fails as a lint error in an unrelated session's push, far from the move.
const eslintCfg = fs.readFileSync(path.join(__dirname, '..', 'eslint.config.js'), 'utf8');
ok('the undo-stack allowlist follows the write to this file',
   /Kanban\/useKanbanDrop\.js/.test(eslintCfg) && !/Kanban\/index\.jsx',\s+\/\/ kanban move registrar/.test(eslintCfg));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
