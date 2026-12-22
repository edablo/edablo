#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1972 -- the designer's Grouping picker lists every field the Columns tab lists,
 * including schema fields this widget never persisted in c.columns (they show as
 * hidden there, so they are offered as hidden here).
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');

let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const box = loadModule(path.join(__dirname, '..', 'src', 'components', 'widgetConfig', 'GroupSortTabs.jsx'));
ok('the module loaded at all', !box.__error, box.__error || '');
const { groupingFieldList } = box;
ok('groupingFieldList is exported', typeof groupingFieldList === 'function', typeof groupingFieldList);

const schema = [
  { id: 'field_1', title: 'Id', uidt: 'ID', system: false },
  { id: 'field_2', title: 'Name', uidt: 'SingleLineText' },
  { id: 'field_3', title: 'Qty', uidt: 'Number' },
  { id: 'field_8661', title: 'Projekt pelna nazwa', uidt: 'Lookup' },
  { id: 'field_9', title: 'Created', uidt: 'CreatedTime', system: true },
];
// The BOM normalia shape: c.columns persisted only some fields.
const columns = { field_2: { visible: true, customLabel: 'Nazwa' }, field_3: { visible: false } };
const list = groupingFieldList(columns, schema);
const ids = list.map(f => f.id);
ok('a schema field absent from c.columns is offered', ids.includes('field_8661'), ids);
ok('...as hidden', list.find(f => f.id === 'field_8661')?.hidden === true, JSON.stringify(list));
ok('...with its schema title as label', list.find(f => f.id === 'field_8661')?.label === 'Projekt pelna nazwa', JSON.stringify(list));
ok('c.columns entries keep their order and come first', ids[0] === 'field_2' && ids[1] === 'field_3', ids);
ok('a c.columns label survives', list[0].label === 'Nazwa', list[0].label);
ok('a c.columns hidden flag survives', list[1].hidden === true && list[0].hidden === false, JSON.stringify(list.slice(0, 2)));
ok('no duplicates', new Set(ids).size === ids.length, ids);
ok('system fields are not appended (same filter as the Columns tab)', !ids.includes('field_9'), ids);
ok('the ID field is not appended (same filter as the Columns tab)', !ids.includes('field_1'), ids);

// No column config at all (Gallery): unchanged -- the whole non-system schema, visible.
const g = groupingFieldList({}, schema);
ok('without c.columns: the schema minus system fields, ID included (T876)',
   g.map(f => f.id).join() === 'field_1,field_2,field_3,field_8661' && g.every(f => !f.hidden), JSON.stringify(g));
ok('undefined columns behaves like an empty map', groupingFieldList(undefined, schema).length === 4, '');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
