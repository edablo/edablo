// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_found_while_filming.cjs (T2517) -- the pure halves of three repairs:
 *   what "Save these filters as mine" stores and puts back (utils/filterSets.js),
 *   which table Ctrl+F opens (hooks/useFindShortcut.js),
 *   and that a person without an account stays in a cell's own list (CellEditor).
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const eq = (name, got, want) => R.ok(name, JSON.stringify(got) === JSON.stringify(want), JSON.stringify(got));

const F = loadModule(path.join(SRC, 'utils/filterSets.js'));
const tab = { logicalOperator: 'or', conditions: [{ field: 'a' }, { field: 'b' }] };
const btn = { logicalOperator: 'and', conditions: [{ field: 'c' }] };
const none = { logicalOperator: 'and', conditions: [] };

eq('a tab alone keeps its shape', F.mergeFilterTrees(tab, none, null), tab);
eq('nothing at all is null', F.mergeFilterTrees(null, none), null);
const both = F.withToolbarFilters({ currentFilters: tab }, btn, [{ field: 'q' }]).currentFilters;
eq('tab, button and quick filters are ANDed', [both.logicalOperator, both.conditions.length], ['and', 3]);
eq('...and the OR inside the tab stays an OR of its own',
  [both.conditions[0].type, both.conditions[0].logicalOperator], ['group', 'or']);
eq('no feature, no object', F.withToolbarFilters(null, btn, []), null);

const drops = [{ id: 'd1' }, { id: 'd2' }];
const defaults = { d1: { condition: 'equal', value: '' }, d2: { condition: 'equal', value: 'x' } };
const seen = { d1: { condition: 'equal', value: 'Open' }, d2: defaults.d2, gone: { value: 1 } };
eq('the snapshot holds the visible dropdowns only', Object.keys(F.dropdownSnapshot(drops, seen)), ['d1', 'd2']);
eq('no dropdown, nothing stored', F.dropdownSnapshot([], seen), undefined);
eq('a set saved before leaves the dropdowns alone', F.dropdownsOfSet({ filters: tab }, drops, defaults), null);
eq('picking a set puts its values back; one it does not know gets its default',
  F.dropdownsOfSet({ dropdowns: { d1: seen.d1, gone: {} } }, drops, defaults), { d1: seen.d1, d2: defaults.d2 });

const { pickControl } = loadModule(path.join(SRC, 'hooks/useFindShortcut.js'));
const at = (top, left = 0) => ({ top, left });
eq('no table on the screen: the browser keeps its own find', pickControl([{ key: 1, box: null, used: true }]), null);
eq('the first one on the screen', pickControl([{ key: 1, box: at(400) }, { key: 2, box: at(50) }]), 2);
eq('side by side: the left one', pickControl([{ key: 1, box: at(50, 600) }, { key: 2, box: at(50, 10) }]), 2);
eq('the one used last wins', pickControl([{ key: 1, box: at(400), used: true }, { key: 2, box: at(50) }]), 1);
eq('...unless it is covered or scrolled away', pickControl([{ key: 1, box: null, used: true }, { key: 2, box: at(50) }]), 2);

const cell = fs.readFileSync(path.join(SRC, 'components/CellEditor.jsx'), 'utf8');
R.ok('the people picker adds the people standing in the cell to its list',
  /const allUsers = \[\.\.\.offered, \.\.\.current\.filter\(/.test(cell));

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
