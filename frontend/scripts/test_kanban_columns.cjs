// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_kanban_columns.cjs
// T86 S0 regression: the Kanban board column layout (order + visibility).
// Pulls the REAL functions out of widgets/Kanban/columnLayout.js (strip the
// `export` keywords, eval as CJS) so the test can never drift from the source.
// Plain node, no framework -- same contract as the other test_*.cjs gates.

const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'widgets', 'Kanban', 'columnLayout.js');
const code = fs.readFileSync(SRC, 'utf8')
  .replace(/^export default .*$/m, '')
  .replace(/^export /gm, '');
const mod = {};
new Function('module', 'exports', code + '\nmodule.exports = { stackColumnLayout, moveColumn, toggleHidden, optionKey, UNCAT_ID, UNCAT_KEY };')(mod, {});
const { stackColumnLayout, moveColumn, toggleHidden, UNCAT_ID, UNCAT_KEY } = mod.exports;

let failed = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got); const b = JSON.stringify(want);
  if (a !== b) { failed++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
  else console.log('ok   ' + name);
};

const OPTS = [
  { id: 11, title: 'Todo', color: 'blue' },
  { id: 12, title: 'Doing', color: 'green' },
  { id: 13, title: 'Done', color: 'red' },
];
const ids = (r) => r.map((c) => c.id);
const titles = (r) => r.map((c) => c.title);

// 1. No config -> Uncategorized first, then the field's own option order.
eq('default order', titles(stackColumnLayout(OPTS, {}).visible), ['Uncategorized', 'Todo', 'Doing', 'Done']);
eq('default ids', ids(stackColumnLayout(OPTS, {}).visible), [UNCAT_ID, '11', '12', '13']);
eq('uncat column key', stackColumnLayout(OPTS, {}).visible[0].key, UNCAT_KEY);
eq('option column key', stackColumnLayout(OPTS, {}).visible[1].key, 'opt:Todo');

// 2. Saved order is honored (keyed by option id).
eq('saved order', titles(stackColumnLayout(OPTS, { columnOrder: ['13', '11', UNCAT_ID, '12'] }).visible),
  ['Done', 'Todo', 'Uncategorized', 'Doing']);

// 3. Rename-safe: the layout keys on ids, so a renamed option keeps its slot.
const RENAMED = [{ id: 11, title: 'Backlog', color: 'blue' }, { id: 12, title: 'Doing', color: 'green' }, { id: 13, title: 'Done', color: 'red' }];
eq('rename keeps slot', titles(stackColumnLayout(RENAMED, { columnOrder: ['13', '11', UNCAT_ID, '12'] }).visible),
  ['Done', 'Backlog', 'Uncategorized', 'Doing']);

// 4. New option appends at the end; a deleted one drops out.
const PLUS = [...OPTS, { id: 14, title: 'Blocked', color: 'gray' }];
eq('new option appended', titles(stackColumnLayout(PLUS, { columnOrder: ['13', '12', '11', UNCAT_ID] }).visible),
  ['Done', 'Doing', 'Todo', 'Uncategorized', 'Blocked']);
eq('deleted option dropped', titles(stackColumnLayout([OPTS[0], OPTS[2]], { columnOrder: ['13', '12', '11', UNCAT_ID] }).visible),
  ['Done', 'Todo', 'Uncategorized']);

// 5. hiddenColumns removes from `visible` but stays in `all` (reorder basis).
const hid = stackColumnLayout(OPTS, { columnOrder: [UNCAT_ID, '11', '12', '13'], hiddenColumns: ['12'] });
eq('hidden not visible', titles(hid.visible), ['Uncategorized', 'Todo', 'Done']);
eq('hidden kept in all', ids(hid.all), [UNCAT_ID, '11', '12', '13']);
eq('hidden flagged', hid.all.map((c) => !!c.hidden), [false, false, true, false]);

// 6. Uncategorized is a first-class column: hideable, movable.
eq('uncat hideable', titles(stackColumnLayout(OPTS, { hiddenColumns: [UNCAT_ID] }).visible), ['Todo', 'Doing', 'Done']);
eq('uncat movable', titles(stackColumnLayout(OPTS, { columnOrder: ['11', '12', '13', UNCAT_ID] }).visible),
  ['Todo', 'Doing', 'Done', 'Uncategorized']);

// 7. showUncategorized:false drops it entirely; re-enabling on an existing order
//    restores the DEFAULT LEADING placement (not appended at the far right).
eq('showUncategorized off', titles(stackColumnLayout(OPTS, { showUncategorized: false }).visible), ['Todo', 'Doing', 'Done']);
eq('uncat re-enabled leads', titles(stackColumnLayout(OPTS, { columnOrder: ['13', '12', '11'] }).visible),
  ['Uncategorized', 'Done', 'Doing', 'Todo']);

// 8. Options with no id (stale cached schema) degrade to a title key, no crash.
eq('no-id fallback', ids(stackColumnLayout([{ title: 'X', color: 'blue' }], {}).visible), [UNCAT_ID, 'title:X']);

// 9. moveColumn / toggleHidden.
const all = stackColumnLayout(OPTS, {}).all;
eq('move right of', moveColumn(all, '11', '13', 'right'), [UNCAT_ID, '12', '13', '11']);
eq('move left of', moveColumn(all, '13', UNCAT_ID, 'left'), ['13', UNCAT_ID, '11', '12']);
eq('move onto self', moveColumn(all, '11', '11', 'right'), [UNCAT_ID, '11', '12', '13']);
eq('hide toggles on', toggleHidden([], '12'), ['12']);
eq('hide toggles off', toggleHidden(['12', UNCAT_ID], '12'), [UNCAT_ID]);

if (failed) { console.error('\n' + failed + ' kanban column-layout test(s) FAILED'); process.exit(1); }
console.log('\nall kanban column-layout tests passed');
