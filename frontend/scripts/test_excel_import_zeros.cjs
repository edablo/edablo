#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_excel_import_zeros.cjs -- T2314.
 *
 * An Excel cell holding 0 with number format "000" shows 000, but the importer
 * read the raw number and wrote "0" into a text field (BOM "Nazwa konfiguracji":
 * 195 rows "0" instead of "000", 30 rows "1" instead of "001").
 *
 * readMatrix now records the SHOWN text of numeric cells that are the same number
 * written differently (leading / trailing zeros) in matrix.formatted, and
 * buildRows hands that text to TEXT fields only.
 *
 * Run: node frontend/scripts/test_excel_import_zeros.cjs
 */
'use strict';
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const COERCE = path.join(ROOT, 'frontend/src/components/excelImport/coerce.js');
const PARSE = path.join(ROOT, 'frontend/src/utils/xlsxParse.js');

let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

// coerce.js imports isBlankRow from xlsxParse.js, which cannot load under node
// (import.meta); inject the same one-liner so buildRows sees real blank-row logic.
const isBlankRow = (row) => !row || !row.some(c => c != null && String(c).trim() !== '');
const C = loadModule(COERCE, { inject: { isBlankRow } });
if (C.__error) { console.log('FAIL  could not load coerce.js: ' + C.__error); process.exit(1); }
// xlsxParse.js uses import.meta (worker URL), so it cannot be loaded here. The
// predicate is self-contained: take its REAL source from the file and run that.
const psrc = require('fs').readFileSync(PARSE, 'utf8');
const pm = /export function isSameNumberText\(w, v\) \{[\s\S]*?\n\}/.exec(psrc);
if (!pm) { console.log('FAIL  isSameNumberText not found in xlsxParse.js'); process.exit(1); }
const P = { isSameNumberText: new Function(pm[0].replace('export ', '') + '\nreturn isSameNumberText;')() };

console.log('\n1. isSameNumberText: only the same number written with zeros');
chk('"000" for 0', P.isSameNumberText('000', 0));
chk('"001" for 1', P.isSameNumberText('001', 1));
chk('"1.10" for 1.1', P.isSameNumberText('1.10', 1.1));
chk('"0" for 0 is not an override', !P.isSameNumberText('0', 0));
chk('percent is left alone', !P.isSameNumberText('50%', 0.5));
chk('grouped number is left alone', !P.isSameNumberText('1 234', 1234));
chk('currency is left alone', !P.isSameNumberText('12,50 zl', 12.5));
chk('a different number is left alone', !P.isSameNumberText('002', 1));

console.log('\n2. buildRows: text field gets the shown text, others keep the number');
const FIELDS = [
  { field_key: 'field_1', name: 'Konfiguracja', type: 'textfield' },
  { field_key: 'field_2', name: 'Ilosc',        type: 'numberfield' },
];
const HEADERS = [{ index: 0, label: 'Konfiguracja' }, { index: 1, label: 'Ilosc' }];
const matrix = [['Konfiguracja', 'Ilosc'], [0, 0], [1, 1], [12, 12], ['M8', 3]];
matrix.formatted = new Map([['1:0', '000'], ['1:1', '000'], ['2:0', '001'], ['2:1', '001']]);
const built = C.buildRows({
  matrix, headers: HEADERS, mapping: { 0: 'field_1', 1: 'field_2' }, fields: FIELDS, fromRow: 2, toRow: 5,
});
const cfg = built.rows.map(r => r.payload['Konfiguracja']);
chk('0 shown as 000 -> "000"', cfg[0] === '000', cfg);
chk('1 shown as 001 -> "001"', cfg[1] === '001', cfg);
chk('12 with no override stays text of the number', String(cfg[2]) === '12', cfg);
chk('real text is untouched', cfg[3] === 'M8', cfg);
const qty = built.rows.map(r => r.payload['Ilosc']);
chk('a NUMBER field keeps the number (0, 1, 12, 3)', JSON.stringify(qty) === JSON.stringify([0, 1, 12, 3]), qty);

console.log('\n3. a matrix without .formatted behaves as before');
const plain = [['Konfiguracja'], [0]];
const b2 = C.buildRows({ matrix: plain, headers: [HEADERS[0]], mapping: { 0: 'field_1' }, fields: FIELDS, fromRow: 2, toRow: 2 });
chk('no formatted map -> "0"', String(b2.rows[0].payload['Konfiguracja']) === '0', b2.rows[0].payload);

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
