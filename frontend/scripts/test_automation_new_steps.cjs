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
for (const [t, k] of Object.entries(KINDS)) eq('kind ' + t, S.nodeKind(t), k);
eq('manual is not a row trigger', S.isRowTrigger('manual'), false);

for (const t of ['local_baserow_create_rows', 'local_baserow_update_rows']) {
  const svc = { table_id: 5, rows: F("get('previous_node.7')") };
  eq('round trip ' + t, trip(t, svc), { type: t, ...svc });
}
eq('literal rows stay a quoted literal', trip('local_baserow_create_rows', { table_id: 5, rows: F("'[{\"A\": \"it''s\"}]'") }).rows,
  F("'[{\"A\": \"it''s\"}]'"));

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

console.log(`${fail ? 'FAIL' : 'PASS'} automation new steps — ${pass} ok, ${fail} failed`);
process.exit(fail ? 1 : 0);
