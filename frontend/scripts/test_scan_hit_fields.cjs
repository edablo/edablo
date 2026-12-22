#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_scan_hit_fields.cjs (T2311) -- "scan the product -> see its price".
 * Pulls the REAL functions out of widgets/Scanner/scanHit.js (as
 * test_scan_and_drop.cjs does), with the shared formatters handed in as stubs.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const src = fs.readFileSync(path.join(SRC, 'widgets/Scanner/scanHit.js'), 'utf8')
  .replace(/^import[^;]+;$/gm, '').replace(/export function/g, 'function');
const cellText = v => (Array.isArray(v) ? v.map(x => x.value ?? x).join(', ') : v && typeof v === 'object' ? String(v.value ?? '') : String(v ?? ''));
const fieldFormatter = f => (f.uidt === 'Decimal' ? (x => 'EUR ' + Number(x).toFixed(2)) : null);
const fieldLabel = f => f.displayLabel || f.title;
const { hitCells, hitText, scanPrintState } = new Function('cellText', 'fieldFormatter', 'fieldLabel',
  src + '\nreturn { hitCells, hitText, scanPrintState };')(cellText, fieldFormatter, fieldLabel);

const schema = [
  { id: 'field_1', title: 'Name', uidt: 'SingleLineText' },
  { id: 'field_2', title: 'Price', uidt: 'Decimal' },
  { id: 'field_3', title: 'Status', uidt: 'SingleSelect', displayLabel: 'State' },
];
const pick = [{ fieldId: 'field_3', label: '' }, { fieldId: 'field_2', label: 'Now' }, { fieldId: 'field_9', label: 'Secret' }];
const cells = hitCells(pick, schema);

ok('cells keep the setup order, not the schema order', cells.map(c => c.field.id).join() === 'field_3,field_2', JSON.stringify(cells));
ok('own label wins; an empty one falls back to the field label', cells.map(c => c.label).join() === 'State,Now', cells.map(c => c.label).join());
ok('a field missing from the viewer schema (deleted / withheld from the role) leaves no trace, its label included',
   !JSON.stringify(cells).includes('Secret'), JSON.stringify(cells));
ok('no setup -> no cells (a scanner saved before T2311 is unchanged)', hitCells(null, schema).length === 0 && hitCells(undefined, []).length === 0);

ok('a number prints through the field format', hitText(schema[1], '12.5') === 'EUR 12.50', hitText(schema[1], '12.5'));
ok('a lookup array of numbers does too', hitText(schema[1], [{ id: 1, value: '3' }]) === 'EUR 3.00', hitText(schema[1], [{ id: 1, value: '3' }]));
ok('zero is a value, not an empty cell', hitText(schema[1], 0) === 'EUR 0.00', hitText(schema[1], 0));
ok('empty stays empty', hitText(schema[1], null) === '' && hitText(schema[1], '') === '' && hitText(schema[1], []) === '');

const hit = { code: 'A', rows: [{ id: 7, label: 'Ball', row: { Name: 'Ball', Price: 9.99, Status: { value: 'New' } } }] };
ok('nothing scanned -> null state', scanPrintState({ hit: null, recent: [], codeField: null, cells }) === null);
const st = scanPrintState({ hit, recent: [], codeField: schema[0], cells });
ok('paper carries label + picked values', JSON.stringify(st.scanner.hit.records) ===
  '[{"label":"Ball","fields":[{"label":"State","text":"New"},{"label":"Now","text":"EUR 9.99"}]}]', JSON.stringify(st.scanner.hit));
ok('without picked fields the print state is the old one',
   JSON.stringify(scanPrintState({ hit, recent: [], codeField: schema[0], cells: [] }).scanner.hit) === '{"code":"A","count":1}');
ok('an appended row (never read) prints no record line',
   scanPrintState({ hit: { code: 'B', rows: [{ id: 8, label: 'B' }], added: true }, recent: [], codeField: null, cells }).scanner.hit.records.length === 0);

// The wiring: the widget must ASK for the picked columns, or every value is blank.
const w = fs.readFileSync(path.join(SRC, 'widgets/Scanner/index.jsx'), 'utf8');
ok('the lookup requests the picked columns', /rowFieldsParam\(schema, \[[^\]]*\.\.\.cells\.map\(c => c\.field\.id\)\]\)/.test(w));
ok('the schema is enriched with field_meta', /applyFieldMeta\(f, m\?\.fields/.test(w));

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
