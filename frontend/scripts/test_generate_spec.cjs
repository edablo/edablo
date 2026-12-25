#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_generate_spec.cjs
 * Regression guard for the T21 S3 NL->automation spec mapping.
 * Run: node frontend/scripts/test_generate_spec.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL pure functions from source so it tracks the actual code:
 *   components/automations/generateSpec.js -> valToField, subText, subField,
 *                                             triggerToDraft, actionToDraft, TRIGGER_TOKEN
 *   components/automations/editorSerde.js  -> draftToService (the single source of
 *                                             truth for service payload shapes)
 *   components/automations/formula.js      -> FORMULA_VERSION, litFormula, writeFormula
 * Asserts: V -> {text,advanced} coercion, {{trigger}} substitution ONLY inside
 * formula expressions, spec-action -> serde-draft shapes, and the full
 * spec -> draft -> Baserow service pipeline (upsert echo, quoted literals with
 * \' escaping, verbatim advanced formulas, raw router edge conditions).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

function readLines(rel) {
  return fs.readFileSync(path.join(SRC, rel), 'utf8').split(NL);
}
// A top-level function block: from the line starting with `prefix` to the first
// bare `}` line (column 0). All extracted functions are top-level in source.
function fnBlock(lines, prefix) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== '}') j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}
function lineOf(lines, prefix) {
  const l = lines.find(x => x.startsWith(prefix));
  if (!l) throw new Error('source line not found: ' + prefix);
  return l;
}

const fml = readLines('components/automations/formula.js');
const srd = readLines('components/automations/editorSerde.js');
const gen = readLines('components/automations/generateSpec.js');

const source = [
  lineOf(fml, 'export const FORMULA_VERSION'),
  fnBlock(fml, 'export function quoteText'),
  fnBlock(fml, 'export function litFormula'),
  fnBlock(fml, 'export function writeFormula'),
  fnBlock(srd, 'function draftToService'),
  lineOf(gen, 'const TRIGGER_TOKEN'),
  fnBlock(gen, 'function valToField'),
  lineOf(gen, 'const subText'),
  fnBlock(gen, 'function subField'),
  fnBlock(gen, 'function triggerToDraft'),
  fnBlock(gen, 'function actionToDraft'),
].join(NL).replace(/^export /gm, '');

const G = new Function(source + NL +
  'return { TRIGGER_TOKEN, FORMULA_VERSION, valToField, subText, subField, ' +
  'triggerToDraft, actionToDraft, draftToService, litFormula, writeFormula };')();

let failed = 0;
function check(name, cond) {
  if (cond) { console.log('  ok  ' + name); }
  else { failed++; console.error('FAIL  ' + name); }
}
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- valToField: V -> {text, advanced} --------------------------------------
check('valToField(null) -> empty literal', eq(G.valToField(null), { text: '', advanced: false }));
check('valToField(bare string) -> literal', eq(G.valToField('abc'), { text: 'abc', advanced: false }));
check('valToField({formula:true}) -> advanced', eq(G.valToField({ text: 'today()', formula: true }), { text: 'today()', advanced: true }));
check('valToField coerces non-string text', eq(G.valToField({ text: 5, formula: false }), { text: '5', advanced: false }));

// ---- {{trigger}} substitution ------------------------------------------------
const REF = "get('previous_node." + G.TRIGGER_TOKEN + ".0.id')";
check('subText substitutes the token', G.subText(REF, 42) === "get('previous_node.42.0.id')");
check('subText substitutes every occurrence',
  G.subText(G.TRIGGER_TOKEN + '/' + G.TRIGGER_TOKEN, 7) === '7/7');
check('subField leaves plain literals verbatim',
  eq(G.subField({ text: G.TRIGGER_TOKEN, advanced: false }, 7), { text: G.TRIGGER_TOKEN, advanced: false }));
check('subField substitutes inside formulas',
  G.subField({ text: REF, advanced: true }, 7).text === "get('previous_node.7.0.id')");

// ---- triggerToDraft ----------------------------------------------------------
check('periodic trigger defaults', eq(G.triggerToDraft({ type: 'periodic' }),
  { kind: 'trigger', interval: 'DAY', minute: 0, hour: 9 }));
check('periodic trigger keeps explicit zeros', eq(
  G.triggerToDraft({ type: 'periodic', interval: 'HOUR', hour: 0, minute: 30 }),
  { kind: 'trigger', interval: 'HOUR', minute: 30, hour: 0 }));
check('row trigger carries tableId', eq(
  G.triggerToDraft({ type: 'local_baserow_rows_updated', tableId: 853, tableName: 'Orders' }),
  { kind: 'trigger', tableId: 853 }));

// ---- actionToDraft: spec action -> serde draft -------------------------------
const httpDraft = G.actionToDraft({
  type: 'http_request', method: 'POST',
  url: { text: 'https://x.example/hook', formula: false },
  headers: [{ key: 'X-Row', value: { text: REF, formula: true } }],
  bodyType: 'json', body: { text: '{"a":1}', formula: false },
}, 5);
check('http draft kind/method/bodyType', httpDraft.kind === 'http' && httpDraft.method === 'POST' && httpDraft.bodyType === 'json');
check('http url literal untouched', eq(httpDraft.url, { text: 'https://x.example/hook', advanced: false }));
check('http header formula substituted', httpDraft.headers[0].key === 'X-Row' &&
  httpDraft.headers[0].value.advanced === true &&
  httpDraft.headers[0].value.text === "get('previous_node.5.0.id')");
check('http bodyType default', G.actionToDraft({ type: 'http_request', url: 'u' }, 1).bodyType === 'none');

const updDraft = G.actionToDraft({
  type: 'local_baserow_update_row', tableId: 853, tableName: 'Orders',
  rowId: { text: REF, formula: true },
  mappings: [
    { fieldId: 8497, fieldName: 'Done date', value: { text: 'today()', formula: true } },
    { fieldId: 8496, fieldName: 'Status', value: { text: 'Done', formula: false } },
  ],
}, 5);
check('update draft kind/subtype/tableId', updDraft.kind === 'row' && updDraft.subtype === 'update' && updDraft.tableId === 853);
check('update rowId formula substituted', updDraft.rowId.advanced === true && updDraft.rowId.text === "get('previous_node.5.0.id')");
check('update mappings enabled + ids kept', updDraft.mappings.length === 2 &&
  updDraft.mappings.every(m => m.enabled === true) && updDraft.mappings[0].fieldId === 8497);
check('update literal mapping untouched', eq(updDraft.mappings[1].value, { text: 'Done', advanced: false }));
check('create draft subtype', G.actionToDraft({ type: 'local_baserow_create_row', tableId: 1, mappings: [] }, 1).subtype === 'create');
check('delete draft subtype', G.actionToDraft({ type: 'local_baserow_delete_row', tableId: 1, rowId: 'r' }, 1).subtype === 'delete');

// ---- full pipeline: spec action -> draft -> Baserow service ------------------
// Service `type` must ECHO the node's real service.type (upsert for update/create
// -- S2 live-verified), literals become quoted formulas (\' escaping), advanced
// expressions pass verbatim.
const updNode = { type: 'local_baserow_update_row', service: { type: 'local_baserow_upsert_row' } };
const updSvc = G.draftToService(updNode, updDraft);
check('svc echoes upsert type', updSvc.type === 'local_baserow_upsert_row');
check('svc table_id numeric', updSvc.table_id === 853);
check('svc row_id formula verbatim + versioned', eq(updSvc.row_id,
  { formula: "get('previous_node.5.0.id')", version: G.FORMULA_VERSION, mode: 'simple' }));
check('svc mapping advanced verbatim', eq(updSvc.field_mappings[0],
  { field_id: 8497, enabled: true, value: { formula: 'today()', version: G.FORMULA_VERSION, mode: 'simple' } }));
check('svc mapping literal quoted', updSvc.field_mappings[1].value.formula === "'Done'");

const quoteDraft = G.actionToDraft({
  type: 'local_baserow_update_row', tableId: 1, rowId: { text: '1', formula: false },
  mappings: [{ fieldId: 2, value: { text: "It's", formula: false } }],
}, 1);
const quoteSvc = G.draftToService(updNode, quoteDraft);
check('svc literal writes an apostrophe as \\\'', quoteSvc.field_mappings[0].value.formula === "'It\\'s'");

const createSvc = G.draftToService(
  { type: 'local_baserow_create_row', service: { type: 'local_baserow_upsert_row' } },
  G.actionToDraft({ type: 'local_baserow_create_row', tableId: 9, mappings: [{ fieldId: 3, value: 'x' }] }, 1));
check('create svc has no row_id', !('row_id' in createSvc) && createSvc.field_mappings.length === 1);

const delSvc = G.draftToService(
  { type: 'local_baserow_delete_row', service: { type: 'local_baserow_delete_row' } },
  G.actionToDraft({ type: 'local_baserow_delete_row', tableId: 9, rowId: { text: REF, formula: true } }, 3));
check('delete svc row-only', delSvc.table_id === 9 && !('field_mappings' in delSvc) &&
  delSvc.row_id.formula === "get('previous_node.3.0.id')");

const httpSvc = G.draftToService({ type: 'http_request', service: { type: 'http_request' } }, httpDraft);
check('http svc literal url quoted', httpSvc.url.formula === "'https://x.example/hook'");
check('http svc header formula verbatim', httpSvc.headers[0].value.formula === "get('previous_node.5.0.id')");

// Router edge conditions are RAW formula strings — never auto-quoted.
const routerSvc = G.draftToService({ type: 'router', service: { type: 'router' } }, {
  kind: 'router', defaultLabel: 'Else',
  edges: [{ uid: 'u-1', label: 'Done', order: null, formula: "get('previous_node.5.0.field_8496') = 'Done'" }],
});
check('router svc type + default label', routerSvc.type === 'router' && routerSvc.default_edge_label === 'Else');
check('router edge uid kept + condition raw', routerSvc.edges[0].uid === 'u-1' &&
  eq(routerSvc.edges[0].condition,
    { mode: 'simple', version: G.FORMULA_VERSION, formula: "get('previous_node.5.0.field_8496') = 'Done'" }));

const perSvc = G.draftToService({ type: 'periodic', service: { type: 'periodic' } },
  G.triggerToDraft({ type: 'periodic', interval: 'WEEK', hour: 6, minute: 15 }));
check('periodic svc echo + numbers', eq(perSvc, { type: 'periodic', interval: 'WEEK', minute: 15, hour: 6 }));

const rowTrigSvc = G.draftToService(
  { type: 'local_baserow_rows_updated', service: { type: 'local_baserow_rows_updated' } },
  G.triggerToDraft({ type: 'local_baserow_rows_updated', tableId: '853' }));
check('row trigger svc table_id coerced to number', rowTrigSvc.table_id === 853);

if (failed) { console.error(NL + failed + ' assertion(s) FAILED'); process.exit(1); }
console.log(NL + 'test_generate_spec: all assertions passed');
