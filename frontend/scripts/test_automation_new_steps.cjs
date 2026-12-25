#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_automation_new_steps.cjs — T1057.
 * The step types added after the first catalogue: how they are recognised and
 * what is written back to Baserow (shapes read from the 2.4.1 source).
 *
 * The trap it guards: 'local_baserow_create_rows' CONTAINS 'create_row', so a
 * substring test reads a batch step as a single-row one and saves it without its
 * `rows` — nothing errors, the step just stops doing anything.
 *
 * Run: node frontend/scripts/test_automation_new_steps.cjs   Exit 0 = pass.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const DIR = path.join(__dirname, '..', 'src', 'components', 'automations');
const S = loadModule(path.join(DIR, 'editorSerde.js'));
const C = loadModule(path.join(DIR, 'conditionTree.js'));

let fail = 0, pass = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};
const F = (formula) => ({ formula, version: '0.1', mode: 'simple' });
const trip = (type, service) => {
  const node = { type, service: { type, ...service } };
  return S.draftToService(node, S.serviceToDraft(node));
};

const KINDS = {
  local_baserow_create_rows: 'batch', local_baserow_update_rows: 'batch',
  local_baserow_create_row: 'row', local_baserow_update_row: 'row', local_baserow_delete_row: 'row',
  csv_file_reader: 'csv', start_workflow: 'start', manual: 'trigger',
  local_baserow_fields_updated: 'trigger', local_baserow_rows_created: 'trigger',
  local_baserow_rows_updated: 'trigger', local_baserow_list_rows: 'read', response: 'other_ro',
};
// T2623: an automation that writes what starts it is told so in the editor
{
  const { selfStart } = loadModule(path.join(DIR, 'selfStart.js'));
  const T = (type, extra) => [{ id: 1, type: 'local_baserow_' + type }, { kind: 'trigger', tableId: 5, ...extra }];
  const said = ([node, draft], type, step) => !!selfStart(node, draft, [node, { id: 2, type: 'local_baserow_' + type }], { 1: draft, 2: step });
  const row = (tableId, ...ids) => ({ kind: 'row', tableId, mappings: ids.map(fieldId => ({ fieldId, enabled: true })) });
  eq('updated + update, same table', said(T('rows_updated'), 'update_row', row('5', 9)), true);
  eq('updated + update many, same table', said(T('rows_updated'), 'update_rows', { kind: 'batch', tableId: 5, rows: { text: '' } }), true);
  eq('updated + another table', said(T('rows_updated'), 'update_row', row(6, 9)), false);
  eq('updated + create', said(T('rows_updated'), 'create_row', row(5, 9)), false);
  eq('created + create', said(T('rows_created'), 'create_row', row(5, 9)), true);
  eq('created + update', said(T('rows_created'), 'update_row', row(5, 9)), false);
  eq('watched field written', said(T('fields_updated', { fieldIds: [9] }), 'update_row', row(5, 9)), true);
  eq('another field written', said(T('fields_updated', { fieldIds: [9] }), 'update_row', row(5, 8)), false);
  eq('reading the table is fine', said(T('rows_updated'), 'list_rows', { kind: 'read', tableId: 5 }), false);
  eq('no table yet', said([{ type: 'local_baserow_rows_updated' }, { tableId: null }], 'update_row', row(null)), false);
}
for (const [t, k] of Object.entries(KINDS)) eq('kind ' + t, S.nodeKind(t), k);
eq('manual is not a row trigger', S.isRowTrigger('manual'), false);

for (const t of ['local_baserow_create_rows', 'local_baserow_update_rows']) {
  const svc = { table_id: 5, rows: F("get('previous_node.7')") };
  eq('round trip ' + t, trip(t, svc), { type: t, ...svc });
}
eq('literal rows stay a quoted literal', trip('local_baserow_create_rows', { table_id: 5, rows: F("'[{\"A\": \"it\\'s\"}]'") }).rows,
  F("'[{\"A\": \"it\\'s\"}]'"));

const csv = { input_type: 'file', separator: '\t', encoding: 'latin-1', first_line_is_header: false };
eq('csv from a file', trip('csv_file_reader', { ...csv, file: F("get('previous_node.7.0.field_3.0')"), csv: F("'old'") }),
  { type: 'csv_file_reader', ...csv, file: F("get('previous_node.7.0.field_3.0')") });
eq('csv from text', trip('csv_file_reader', { ...csv, input_type: 'content', csv: F("'a,b'") }),
  { type: 'csv_file_reader', ...csv, input_type: 'content', csv: F("'a,b'") });
eq('a new csv step saves', trip('csv_file_reader', {}),
  { type: 'csv_file_reader', input_type: 'file', separator: ',', encoding: 'utf-8', first_line_is_header: true, file: F("''") });

eq('start', trip('start_workflow', { workflow_id: 44 }), { type: 'start_workflow', workflow_id: 44 });
eq('start, empty', trip('start_workflow', {}), { type: 'start_workflow', workflow_id: null });
eq('manual sends no table', trip('manual', { wait_for_response: true }), { type: 'manual' });
eq('watched fields', trip('local_baserow_fields_updated', { table_id: 5, field_ids: [3, 4] }),
  { type: 'local_baserow_fields_updated', table_id: 5, field_ids: [3, 4] });
eq('rows_updated has no field_ids', trip('local_baserow_rows_updated', { table_id: 5 }),
  { type: 'local_baserow_rows_updated', table_id: 5 });

const fields = [{ id: 'field_3', title: 'Doc', uidt: 'Attachment' }, { id: 'field_4', title: 'Name', uidt: 'SingleLineText' }];
eq('only watched fields are readable',
  S.triggerRowFields('local_baserow_fields_updated', { fieldIds: [4] }, fields).map(f => f.title), ['Name']);
eq('other triggers read all', S.triggerRowFields('local_baserow_rows_updated', {}, fields).length, 2);
eq('file of a trigger row', C.fileSources(7, fields, 'Trigger row', true),
  [{ label: 'Trigger row: Doc', expr: "get('previous_node.7.0.field_3.0')" }]);
eq('file of a single row', C.fileSources(8, fields, 'Get row', false)[0].expr, "get('previous_node.8.field_3.0')");

// T2494: weekday, day of month and time zone survive; a draft without them sends none
eq('weekly schedule', trip('periodic', { interval: 'WEEK', minute: 0, hour: 7, day_of_week: 2, day_of_month: 5, timezone: 'Europe/Berlin' }),
  { type: 'periodic', interval: 'WEEK', minute: 0, hour: 7, day_of_week: 2, day_of_month: 5, timezone: 'Europe/Berlin' });
eq('an old schedule stays Monday, the 1st, UTC', trip('periodic', { interval: 'DAY', minute: 0, hour: 7 }),
  { type: 'periodic', interval: 'DAY', minute: 0, hour: 7, day_of_week: 0, day_of_month: 1, timezone: 'UTC' });
// T2494: a literal filter value goes out quoted (a bare word is refused with 422), a formula as it is
const list = trip('local_baserow_list_rows', { table_id: 5, default_result_count: 20, filters: [
  { field: 3, type: 'single_select_equal', value: F("'9010'") }, { field: 4, type: 'equal', value: F("get('previous_node.7.0.field_4')") }] });
eq('filter values', list.filters.map(f => [f.value, f.value_is_formula]), [["'9010'", false], ["get('previous_node.7.0.field_4')", true]]);
eq('a saved step keeps its row limit', list.default_result_count, 20);
eq('a new step reads 200 rows', trip('local_baserow_list_rows', { default_result_count: 20 }).default_result_count, 200);
eq('AI choices', trip('ai_agent', { ai_output_type: 'choice', ai_choices: ['A', 'B c'] }).ai_choices, ['A', 'B c']);
eq('all rows of a list', C.listVariables(9, [{ id: 'field_4', title: 'Name', uidt: 'SingleLineText' }, { id: 'field_5', title: 'Status', uidt: 'SingleSelect' },
  { id: 'field_6', title: 'Customer', uidt: 'Links' }], 'List').map(v => v.expr),
  ["join(get('previous_node.9.*.field_4'), '\n')", "join(get('previous_node.9.*.field_5.value'), '\n')"]);
eq('names of the last call', C.requestVariables(7, [{ event_payload: { body: { company: 'A', qty: 2, deep: {}, "o'k": 1 } } }]).map(v => v.expr),
  ["get('previous_node.7')", "get('previous_node.7.body.company')", "get('previous_node.7.body.qty')"]);

console.log(`${fail ? 'FAIL' : 'PASS'} automation new steps — ${pass} ok, ${fail} failed`);
process.exit(fail ? 1 : 0);
