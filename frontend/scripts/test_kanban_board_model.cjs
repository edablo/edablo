#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_kanban_board_model.cjs
 * T1479 action 3: the Kanban board model, asked directly.
 * Run: node frontend/scripts/test_kanban_board_model.cjs   (plain node, stubs only)
 *
 * `computeBoard` was a 104-line useMemo inside a 1095-line component, so the
 * only way to ask "what board does this data produce?" was to mount a widget.
 * Nobody did, and so these rules -- every one of them load-bearing, every one
 * explained in a comment that a later tidy-up would read as redundant -- had no
 * test at all:
 *
 *   - hideEmptyStacks is GLOBAL, not per lane, so columns stay aligned
 *   - with no swimlane the cell-order key is the BARE column key (1-D saved
 *     orders keep working; this is the "byte-identical" claim in the source)
 *   - manual order first, then view order, and a sort override beats both
 *   - single-select sorts by the field's DEFINED option order, not the alphabet
 *   - empties go last in BOTH directions
 *   - a swimlane value that is not an option of the field is read-only
 *
 * Each is paired with a case that must come out DIFFERENT. A model returning
 * the same board for both would satisfy a one-sided test and prove nothing.
 */
const fs = require('fs');
const path = require('path');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

// The real source with its imports stubbed -- the logic under test is the
// file's, not a copy that can drift from it.
let src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'Kanban', 'boardModel.js'), 'utf8');
src = src.split('\n').filter(l => !l.startsWith('import ')).join('\n').replace(/^export /gm, '');
const computeBoard = new Function('UNCAT_KEY', 'brHex', 'collatorCompare',
  src + '\n; return computeBoard;')(
  '__uncat__', (c) => (c ? '#' + c : null),
  (a, b) => String(a).localeCompare(String(b)));

const OPTS = [{ title: 'Todo', color: 'red' }, { title: 'Doing', color: 'blue' }, { title: 'Done', color: 'green' }];
const stackField = { uidt: 'SingleSelect', options: OPTS };
const layout = (titles) => ({
  visible: [{ id: 'u', key: '__uncat__', title: 'Uncategorized', uncategorized: true }]
    .concat(titles.map((t) => ({ id: 'c' + t, key: 'opt:' + t, title: t, color: 'x' }))),
});
const row = (id, stack, extra = {}) => ({ Id: id, stack, ...extra });

const base = {
  stackField, swimlaneField: null,
  stackValOf: (r) => r.stack || '',
  laneKeyOf: (r) => ({ ks: r.lane || '__empty__', title: r.lane || 'Uncategorized', hex: null }),
  colLayout: layout(['Todo', 'Doing', 'Done']),
  hideEmptyStacks: false, showEmptyLanes: false,
  orderMap: {}, colSort: {}, fieldVal: (r, fid) => r[fid],
  schema: { map: {} }, allowSort: true,
  sortedRows: [row(1, 'Todo'), row(2, 'Doing'), row(3, '')],
};
const call = (over = {}) => computeBoard({ ...base, ...over });
const cell = (b, laneIdx, key) => b.lanes[laneIdx].columns.find((c) => c.key === key);
const ids = (c) => c.rows.map((r) => r.Id);

// -- the shape of a board ---------------------------------------------------
ok('no stack field yields an empty board rather than a crash',
   JSON.stringify(call({ stackField: null })) === '{"lanes":[],"columns":[]}');

const b1 = call();
ok('one headerless lane when there is no swimlane', b1.lanes.length === 1 && b1.lanes[0].headerless === true);
ok('Uncategorized is the first column', b1.columns[0].key === '__uncat__');
ok('every row lands in exactly one cell',
   b1.lanes[0].columns.reduce((n, c) => n + c.rows.length, 0) === 3);
ok('a row whose value is not an option falls to Uncategorized', ids(cell(b1, 0, '__uncat__')).join() === '3');

// THE 1-D PERSISTENCE CLAIM: cell-order key is the BARE column key.
ok('with no swimlane the cell-order key is the bare column key',
   b1.lanes[0].columns.every((c) => c.ock === c.key), b1.lanes[0].columns.map((c) => [c.key, c.ock]));

// -- hideEmptyStacks is global, not per lane --------------------------------
const twoLane = {
  swimlaneField: { uidt: 'SingleSelect', options: [{ title: 'A' }, { title: 'B' }] },
  laneKeyOf: (r) => ({ ks: r.lane, title: r.lane, hex: null }),
  sortedRows: [row(1, 'Todo', { lane: 'A' }), row(2, 'Doing', { lane: 'B' })],
};
const kept = call({ ...twoLane, hideEmptyStacks: true });
ok('a column empty in THIS lane but filled in another is kept, so lanes stay aligned',
   kept.columns.some((c) => c.key === 'opt:Doing') && ids(cell(kept, 0, 'opt:Doing')).length === 0);
ok('CONTROL: a column empty in EVERY lane is dropped',
   !kept.columns.some((c) => c.key === 'opt:Done'), kept.columns.map((c) => c.key));
ok('CONTROL: and with hideEmptyStacks off it comes back',
   call({ ...twoLane, hideEmptyStacks: false }).columns.some((c) => c.key === 'opt:Done'));

// -- ordering ---------------------------------------------------------------
const four = { sortedRows: [row(1, 'Todo'), row(2, 'Todo'), row(3, 'Todo'), row(4, 'Todo')] };
ok('view order is kept when there is no manual order',
   ids(cell(call(four), 0, 'opt:Todo')).join() === '1,2,3,4');
const manual = call({ ...four, orderMap: { 'opt:Todo': [3, 1] } });
ok('a manual order wins, and unlisted rows keep view order after it',
   ids(cell(manual, 0, 'opt:Todo')).join() === '3,1,2,4', ids(cell(manual, 0, 'opt:Todo')));

const ranked = {
  sortedRows: [row(1, 'Todo', { p: 'Done' }), row(2, 'Todo', { p: 'Todo' }), row(3, 'Todo', { p: '' })],
  schema: { map: { p: { uidt: 'SingleSelect', options: OPTS } } },
  colSort: { 'opt:Todo': { field: 'p', dir: 'asc' } },
};
ok('a sort override beats the manual order',
   ids(cell(call({ ...ranked, orderMap: { 'opt:Todo': [1] } }), 0, 'opt:Todo')).join() === '2,1,3');
ok('single-select sorts by DEFINED option order, not the alphabet',
   ids(cell(call(ranked), 0, 'opt:Todo')).slice(0, 2).join() === '2,1');
ok('empties are last ascending', ids(cell(call(ranked), 0, 'opt:Todo')).pop() === 3);
ok('empties are last DESCENDING too, not merely reversed',
   ids(cell(call({ ...ranked, colSort: { 'opt:Todo': { field: 'p', dir: 'desc' } } }), 0, 'opt:Todo')).pop() === 3);
ok('CONTROL: the descending order is otherwise the reverse',
   ids(cell(call({ ...ranked, colSort: { 'opt:Todo': { field: 'p', dir: 'desc' } } }), 0, 'opt:Todo')).slice(0, 2).join() === '1,2');
ok('allowSort false ignores the override and keeps the manual order',
   ids(cell(call({ ...ranked, allowSort: false, orderMap: { 'opt:Todo': [3] } }), 0, 'opt:Todo')).join() === '3,1,2');

// -- swimlanes --------------------------------------------------------------
const lanes = call({ ...twoLane, sortedRows: [row(1, 'Todo', { lane: '__empty__' }), row(2, 'Todo', { lane: 'B' })] });
ok('the Uncategorized lane comes first', lanes.lanes[0].key === '__uncat__');
ok('an empty lane is dropped unless asked for', !lanes.lanes.some((l) => l.key === 'lane:A'));
ok('CONTROL: showEmptyLanes brings it back',
   call({ ...twoLane, showEmptyLanes: true, sortedRows: [row(2, 'Todo', { lane: 'B' })] })
     .lanes.some((l) => l.key === 'lane:A'));
ok('a lane carries a swimVal only when the swimlane field is a single select',
   lanes.lanes.find((l) => l.key === 'lane:B').swimVal === 'B');
const freeLanes = call({
  swimlaneField: { uidt: 'SingleLineText' },
  laneKeyOf: (r) => ({ ks: r.lane, title: r.lane, hex: null }),
  sortedRows: [row(1, 'Todo', { lane: 'zeta' }), row(2, 'Todo', { lane: 'alpha' })],
});
ok('a non-single-select swimlane is read-only (swimVal null), not editable by accident',
   freeLanes.lanes.every((l) => l.swimVal === null), freeLanes.lanes.map((l) => l.swimVal));
ok('...and its lanes are collated, not left in row order',
   freeLanes.lanes.map((l) => l.title).join() === 'alpha,zeta');
ok('a two-axis cell key is lane##column, so 2-D orders cannot collide with 1-D ones',
   cell(lanes, 0, 'opt:Todo').ock === '__uncat__##opt:Todo');

// -- the interface itself ---------------------------------------------------
// Thirteen values crossing one boundary, named on both sides. Read by AST from
// the code that runs, not from a list a person keeps: what the call site HANDS
// OVER against what the function TAKES, failing on a difference in either
// direction. A dependency object only helps if something checks both ends.
const { callArgObjectKeys, unreadParams } = require('./lib/freeVars.cjs');
const given = callArgObjectKeys(fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets', 'Kanban', 'index.jsx'), 'utf8'), 'computeBoard');
const takenAll = unreadParams(src, 'computeBoard');
const taken = takenAll.params.slice().sort();

ok('the call site could be read at all (null = a spread, or no such call)', Array.isArray(given), given);
ok('the function signature could be read at all', taken.length > 0, taken.length);
ok('every value the model reads is handed to it',
   taken.every((n) => (given || []).includes(n)), taken.filter((n) => !(given || []).includes(n)));
ok('and nothing is handed over that the model never reads',
   (given || []).every((n) => taken.includes(n)), (given || []).filter((n) => !taken.includes(n)));
ok('no dependency is declared and then ignored', takenAll.unread.length === 0, takenAll.unread);
ok('CONTROL: dropping one name would be detected',
   !taken.every((n) => taken.slice(1).includes(n)));
ok('CONTROL: a spread at the call site reports null, not an empty list',
   callArgObjectKeys('computeBoard({ a, ...rest });', 'computeBoard') === null);
ok('CONTROL: an absent call reports null, not agreement',
   callArgObjectKeys('somethingElse(1);', 'computeBoard') === null);

// T2483: the drop placeholder's slot (cards of 100 px, gap 6).
const insertSlot = new Function(src.slice(src.indexOf('function insertSlot')) + '\n; return insertSlot;')();
ok('above the first card\'s middle is slot 0', insertSlot([100, 100], 6, 40) === 0);
ok('past its middle is slot 1', insertSlot([100, 100], 6, 60) === 1);
ok('the gap is counted', insertSlot([100, 100], 6, 155) === 1 && insertSlot([100, 100], 6, 157) === 2);
ok('below the last card appends', insertSlot([100, 100], 6, 999) === 2);
ok('below the placeholder the VISIBLE middle decides', insertSlot([100, 100], 6, 150, { at: 1, height: 100 }) === 1 &&
   insertSlot([100, 100], 6, 270, { at: 1, height: 100 }) === 2);
ok('and once swapped the same position keeps the answer', insertSlot([100, 100], 6, 270, { at: 2, height: 100 }) === 2);
ok('an empty column has one slot', insertSlot([], 6, 500) === 0);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
