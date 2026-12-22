#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_choice_dropdown.cjs (T2275) -- the CHOICE dropdown: a page dropdown whose
 * options are named condition sets (utils/choiceDropdown), loaded as the REAL
 * modules.
 *
 * What it pins: the picked option reaches the WHERE as ONE group carrying its own
 * OR/AND; an option without conditions narrows nothing; an unknown / empty pick
 * narrows nothing; it ANDs with an ordinary field dropdown; the print line names
 * the option, not its id; the tab counts AND it in like every other dropdown.
 * Plus the WIRING, read from source: the setup panel never prunes a choice
 * dropdown for lacking a field, and the bar opens the option list for it.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const SRC = (p) => path.join(ROOT, 'frontend/src', p);
const U = loadModule(SRC('components/FilterControl/utils.js'));
const C = loadModule(SRC('utils/choiceDropdown.js'));
const L = loadModule(SRC('utils/userFilterLabel.js'));
const T = loadModule(SRC('utils/tabCounts.js'));

let PASS = 0, FAIL = 0;
function ok(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

const cond = (id, field, operator, value, fieldUidt = 'SingleLineText') => ({ id, type: 'condition', field, fieldUidt, operator, value });
const stan = {
  id: 'drop_stan', label: 'Stan', defaultCondition: 'choice', defaultValue: 'ch_real',
  choices: [
    { id: 'ch_real', label: 'W realizacji', filters: { logicalOperator: 'or', conditions: [
      cond('a', 'field_1', 'lower_than', '100', 'FormulaNumber'), cond('b', 'field_2', 'equal', 'ZL', 'SingleSelect')] } },
    { id: 'ch_done', label: 'Zrealizowane', filters: { logicalOperator: 'and', conditions: [
      cond('c', 'field_1', 'higher_than_or_equal', '100', 'FormulaNumber')] } },
    { id: 'ch_all', label: 'Wszystko', filters: { logicalOperator: 'and', conditions: [] } },
  ],
};
const proj = { id: 'drop_p', label: 'Projekt', fieldId: 'field_9', fieldUidt: 'SingleLineText' };

ok('isChoiceDrop: choices array -> true', C.isChoiceDrop(stan) === true);
ok('isChoiceDrop: field dropdown -> false', C.isChoiceDrop(proj) === false);

let cs = U.dropdownsToConditions([stan], { drop_stan: { condition: 'choice', value: 'ch_real' } });
ok('picked option -> exactly one entry', cs.length === 1, cs);
ok('...and it is a group', cs[0] && cs[0].type === 'group', cs[0]);
ok('...carrying the option OR', cs[0] && cs[0].logicalOperator === 'or', cs[0]);
ok('...with both of its conditions', cs[0] && cs[0].conditions.length === 2);

const w = JSON.parse(U.toWhereString({ logicalOperator: 'and', conditions: cs }));
ok('WHERE: the OR stays inside its own group', w.groups.length === 1 && w.groups[0].filter_type === 'OR' && w.groups[0].filters.length === 2, w);

ok('option without conditions narrows nothing',
  U.dropdownsToConditions([stan], { drop_stan: { condition: 'choice', value: 'ch_all' } }).length === 0);
ok('unknown option id narrows nothing (deleted since stored)',
  U.dropdownsToConditions([stan], { drop_stan: { condition: 'choice', value: 'ch_gone' } }).length === 0);
ok('empty pick narrows nothing',
  U.dropdownsToConditions([stan], { drop_stan: { condition: 'choice', value: '' } }).length === 0);
ok('disabled narrows nothing',
  U.dropdownsToConditions([stan], { drop_stan: { condition: 'choice', value: 'ch_real', disabled: true } }).length === 0);

cs = U.dropdownsToConditions([stan, proj], {
  drop_stan: { condition: 'choice', value: 'ch_done' }, drop_p: { condition: 'equal', value: 'P1' } });
ok('choice + field dropdown -> two entries, both kept', cs.length === 2 && cs[0].type === 'group' && cs[1].field === 'field_9', cs);
const ws = U.dropdownsToWhere([stan, proj], {
  drop_stan: { condition: 'choice', value: 'ch_done' }, drop_p: { condition: 'equal', value: 'P1' } });
ok('dropdownsToWhere carries both fields', /field_1/.test(ws) && /field_9/.test(ws), ws);

const lbl = L.userFilterLabel({ userDropdowns: [stan], dropdownValues: { drop_stan: { condition: 'choice', value: 'ch_done' } } });
ok('print line names the option, not its id', lbl === 'Stan: Zrealizowane', lbl);

// Tab counts: the dropdown layer is ANDed into every tab's WHERE.
const base = U.dropdownsToWhere([stan], { drop_stan: { condition: 'choice', value: 'ch_real' } });
const tab = { id: 't1', label: 'X', filters: { logicalOperator: 'and', conditions: [cond('d', 'field_5', 'equal', 'TAK')] } };
const tc = T.tabCountFilters([tab], base);
ok('tab count WHERE = tab AND the choice option', /field_5/.test(tc.t1) && /field_1/.test(tc.t1) && /"OR"/.test(tc.t1), tc.t1);

// Wiring, read from source.
const cfgSrc = fs.readFileSync(SRC('components/widgetConfig/UserFiltersTab.jsx'), 'utf8');
ok('setup panel keeps a choice dropdown when pruning orphaned fields', /isChoiceDrop\(d\) \|\| allColIds\.has\(d\.fieldId\)/.test(cfgSrc));
ok('setup panel offers "Choice list" in Add dropdown', /addChoiceDrop/.test(cfgSrc) && /Choice list/.test(cfgSrc));
const barSrc = fs.readFileSync(SRC('components/UserDropdownBar.jsx'), 'utf8');
ok('bar opens the option list for a choice dropdown', /isOpen && isChoice && \(/.test(barSrc) && /<ChoicePopover/.test(barSrc));

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
