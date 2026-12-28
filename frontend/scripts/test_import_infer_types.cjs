#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_import_infer_types.cjs -- T2440 S1.
 *
 * The importer proposes a type for every column that has no field yet. The
 * proposal is only a suggestion, but the cost of a wrong one is not symmetric:
 * a Number that should have been Text drops "000123" to 123 and nothing says
 * so, while a Text that should have been a Number loses nothing. So besides the
 * happy cases (number with decimals, date, yes/no, select, e-mail, URL, phone)
 * these assertions pin the CONSERVATIVE side: leading zeros, mixed columns,
 * unique names and a "1,234" that is not a decimal.
 *
 * Run: node frontend/scripts/test_import_infer_types.cjs
 */
'use strict';
const path = require('path');

const TZ = 'Europe/Warsaw';
if (process.env.TZ !== TZ) {
  const { spawnSync } = require('child_process');
  const r = spawnSync(process.execPath, [__filename], { stdio: 'inherit', env: { ...process.env, TZ } });
  process.exit(r.status === null ? 1 : r.status);
}

const { loadModule } = require('./src_module.cjs');
const ROOT = path.resolve(__dirname, '..', '..');
// xlsxParse.js reads import.meta (vite worker URL) and cannot load in node, so
// its one-line blank-row test is injected; the copy is checked against the
// source text below so it cannot drift silently.
const fs = require('fs');
const isBlankRow = (row) => !row || !row.some(c => c != null && String(c).trim() !== '');
const XLSX_SRC = fs.readFileSync(path.join(ROOT, 'frontend/src/utils/xlsxParse.js'), 'utf8');
const inject = { isBlankRow };
const M = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/inferTypes.js'), { inject });
if (M.__error) { console.log('FAIL  could not load inferTypes.js: ' + M.__error); process.exit(1); }
const C = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/coerce.js'), { inject });
if (C.__error) { console.log('FAIL  could not load coerce.js: ' + C.__error); process.exit(1); }

let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}
chk('injected isBlankRow matches xlsxParse.js', XLSX_SRC.includes("return !row || !row.some(c => c != null && String(c).trim() !== '');"));
const t = (vals, header) => M.inferColumn(vals, header);

// ── the types the ticket lists ──────────────────────────────────────────────
let r = t(['12,50', '3,75', '100', '0,5']);
chk('comma decimals -> number, 2 places', r.type === 'number' && r.decimals === 2, r);
r = t([12.5, 3.25, 7]);
chk('real numbers -> number, decimals from the data', r.type === 'number' && r.decimals === 2, r);
r = t(['1 234,56 zł', '99,00 zł', '-5,10 zł']);
chk('amounts with currency and grouping -> number, negative allowed', r.type === 'number' && r.decimals === 2 && r.negative === true, r);
r = t([1, 2, 3, 40]);
chk('whole numbers -> number, 0 places', r.type === 'number' && r.decimals === 0, r);
r = t(['1.234.567', '2.000.000']);
chk('dot grouping only -> 0 places', r.type === 'number' && r.decimals === 0, r);
r = t([0.1 + 0.2, 1.5]);
chk('binary noise does not become 10 decimals', r.type === 'number' && r.decimals === 1, r);

r = t(['01.02.2026', '15.03.2026', '']);
chk('dotted dates -> date EU, no time', r.type === 'date' && r.dateFormat === 'EU' && !r.includeTime, r);
r = t(['2026-02-01', '2026-03-15 13:45']);
chk('ISO dates with a time -> date ISO with time', r.type === 'date' && r.dateFormat === 'ISO' && r.includeTime, r);
r = t(['2026-05-06', '2026-05-07', '2026-05-08']);
chk('plain ISO dates are dates, not phone numbers (beta, T2440)', r.type === 'date' && r.dateFormat === 'ISO', r);
r = t(['06.05.2026', '07.05.2026'], 'Delivered');
chk('dotted dates under any title are dates', r.type === 'date', r);
r = t([new Date(2026, 1, 1), new Date(2026, 2, 3)]);
chk('sheet Date cells -> date without time', r.type === 'date' && !r.includeTime, r);

r = t(['tak', 'nie', 'TAK', '']);
chk('tak/nie -> boolean', r.type === 'boolean', r);
r = t([true, false, true]);
chk('sheet booleans -> boolean', r.type === 'boolean', r);
r = t(['Yes', 'No', 'no']);
chk('yes/no -> boolean', r.type === 'boolean', r);
r = t(['0', '1', '1', '0']);
chk('0/1 is a number, not a yes/no', r.type === 'number', r);

r = t(['New', 'Done', 'New', 'In progress', 'Done', 'New']);
chk('few repeating values -> single select', r.type === 'single_select', r);
chk('select options keep first-seen order and spelling', JSON.stringify(r.options) === JSON.stringify(['New', 'Done', 'In progress']), r.options);
r = t(['Anna', 'Bartek', 'Celina', 'Darek', 'Ewa']);
chk('all-distinct names stay text', r.type === 'text', r);
r = t(['a', 'a', 'b']);
chk('three cells are too few to call it a select', r.type === 'text', r);

r = t(['jan@example.org', 'ANNA@example.com']);
chk('e-mails -> email', r.type === 'email', r);
r = t(['https://edablo.com', 'www.example.com/a?b=1']);
chk('URLs -> url', r.type === 'url', r);
r = t(['+48 000 100 200', '(22) 123-45-67']);
chk('formatted phones -> phone_number', r.type === 'phone_number', r);
r = t(['600100200', '501222333'], 'Telefon');
chk('bare digits under a phone title -> phone_number', r.type === 'phone_number', r);
r = t(['600100200', '501222333'], 'Kwota');
chk('bare digits under any other title stay number', r.type === 'number', r);

// ── the conservative side ───────────────────────────────────────────────────
r = t(['000123', '000456', '789']);
chk('leading zeros -> text', r.type === 'text' && /leading zeros/.test(r.reason), r);
r = t(['12', '15', 'n/a', '7']);
chk('numbers and one "n/a" -> text (mixed)', r.type === 'text' && r.reason === 'mixed values', r);
r = t(['01.02.2026', 'soon']);
chk('a date and a word -> text', r.type === 'text', r);
r = t(['', null, '  ']);
chk('empty column -> text', r.type === 'text' && r.reason === 'empty column', r);
r = t(['line one\nline two', 'x']);
chk('a newline -> long text', r.type === 'long_text', r);
r = t(['12 kg', '3 kg']);
chk('a unit glued to the number keeps it text', r.type === 'text', r);

// ── columnValues uses what Excel SHOWS (T2314) ──────────────────────────────
const matrix = [['Code', 'N'], [123, 1], [45, 2], [null, null], [7, 3]];
matrix.formatted = new Map([['1:0', '000123'], ['2:0', '000045'], ['4:0', '000007']]);
const vals = M.columnValues(matrix, 0, 2, 5);
chk('columnValues swaps in the shown text and drops blank rows', JSON.stringify(vals) === JSON.stringify(['000123', '000045', '000007']), vals);
chk('...so a zero-padded number column is proposed as text', t(vals).type === 'text');

// ── names ───────────────────────────────────────────────────────────────────
const names = M.proposeNames([{ index: 0, label: 'Name' }, { index: 1, label: '' }, { index: 2, label: 'name' },
                              { index: 3, label: 'Status' }, { index: 4, label: 'id' }], ['Status']);
chk('a title the table already has gets " 2"', names[3] === 'Status 2', names);
chk('an empty title becomes "Column N" by position', names[1] === 'Column 2', names);
chk('a duplicate title in the file gets " 2" (case-insensitive)', names[2] === 'name 2', names);
chk('a reserved Baserow name is never proposed as-is', names[4] === 'id 2', names);
chk('nameTaken is case-insensitive', M.nameTaken('STATUS', ['Status']) && !M.nameTaken('Other', ['Status']));
chk('table name from the file', M.proposeTableName('klienci_2026.xlsx') === 'klienci 2026');
chk('table name carries the sheet when there are several', M.proposeTableName('a.xlsx', 'Arkusz2', 3) === 'a - Arkusz2');

// ── bodies and pending fields ───────────────────────────────────────────────
let b = M.fieldBody({ name: 'Kwota', type: 'number', decimals: 2 });
chk('number body: decimals + negatives allowed', b.number_decimal_places === 2 && b.number_negative === true, b);
chk('T2660: numbers with decimals import with the thousands space', b.number_separator === 'SPACE_COMMA', b);
b = M.fieldBody({ name: 'D', type: 'date', dateFormat: 'EU', includeTime: true });
chk('date body: format and time', b.date_format === 'EU' && b.date_include_time === true, b);
b = M.fieldBody({ name: 'S', type: 'single_select', options: ['A', 'B'] });
chk('select body: options with colours', b.select_options.length === 2 && b.select_options[0].value === 'A' && b.select_options[0].color, b);
b = M.fieldBody({ name: 'T', type: 'number' });
chk('a type changed by hand still gets a valid body', b.number_decimal_places === 0, b);
chk('T2660: whole numbers (years, codes) import without a thousands sign', !('number_separator' in b), b);
chk('primary column never a checkbox or select', M.primaryType('boolean') === 'text' && M.primaryType('single_select') === 'text' && M.primaryType('date') === 'date');

// The preview coerces a PENDING field exactly as it will coerce the created one.
const pf = M.pendingField({ name: 'Status', type: 'single_select', options: ['New', 'Done'] }, 'new:3');
chk('pending field is schema-shaped', pf.field_key === 'new:3' && pf.type === 'singleselectfield' && C.isMappable(pf), pf);
let cv = C.coerceValue('done', pf);
chk('pending select resolves the proposed option (no "missing option")', cv.value && cv.value.id === -2 && !cv.missing, cv);
const pn = M.pendingField({ name: 'Kwota', type: 'number', decimals: 2 }, 'new:1');
cv = C.coerceValue('12,50', pn);
chk('pending number coerces like a real one', cv.value === 12.5, cv);
const pd = M.pendingField({ name: 'D', type: 'date', dateFormat: 'EU', includeTime: false }, 'new:2');
cv = C.coerceValue('01.02.2026', pd);
chk('pending date reads with the proposed format', cv.value === '2026-02-01', cv);

// buildRows writes by field NAME, so a pending field and the created one write
// the same payload key -- the server checks titles (T2439).
const built = C.buildRows({ matrix: [['Kwota'], ['12,50']], headers: [{ index: 0, label: 'Kwota' }],
                            mapping: { 0: 'new:1' }, fields: [pn], fromRow: 2, toRow: 2 });
chk('buildRows writes a pending field under its name', built.rows[0].payload.Kwota === 12.5, built.rows[0]);

// A type chosen BY HAND gets its settings from the same cells.
let rt = M.retype(['A', 'b', 'a', '', 'C'], 'single_select');
chk('retype to select: distinct values become the options', JSON.stringify(rt.options) === JSON.stringify(['A', 'b', 'C']), rt);
rt = M.retype(['1,5', '2,25', 'x'], 'number');
chk('retype to number: decimals from the numeric cells', rt.decimals === 2 && rt.negative === true, rt);
rt = M.retype(['2026-01-02 10:00', 'nope'], 'date');
chk('retype to date: format and time from the date cells', rt.dateFormat === 'ISO' && rt.includeTime === true, rt);
chk('retype to text: nothing type-specific', JSON.stringify(M.retype(['a'], 'text')) === '{}');

// proposeSpecs ties it together.
const specs = M.proposeSpecs({ matrix: [['A', 'B'], ['1,5', 'x'], ['2', 'y']], headers: [{ index: 0, label: 'A' }, { index: 1, label: 'B' }],
                               fromRow: 2, toRow: 3, taken: ['B'] });
chk('proposeSpecs: type + unique name + remembers the proposal', specs[0].type === 'number' && specs[1].name === 'B 2' && specs[0].proposed === 'number', specs);

// Release review: Math.max(...column) threw RangeError past ~120k cells and took
// the import window down, even for a plain import into an existing table.
const big = Array.from({ length: 200000 }, (_, i) => `${i % 997}.25`);
let bigR = null, bigErr = null;
try { bigR = M.inferColumn(big, 'Price'); } catch (e) { bigErr = e; }
chk('a 200k-row number column is proposed, not a RangeError', !bigErr && bigR.type === 'number' && bigR.decimals === 2, bigErr ? String(bigErr) : bigR);
bigErr = null; try { bigR = M.retype(big, 'number'); } catch (e) { bigErr = e; }
chk('and retyping it to Number works too', !bigErr && bigR.decimals === 2, bigErr ? String(bigErr) : bigR);
chk('maxOf: empty is 0, never -Infinity', M.maxOf([], x => x) === 0 && M.maxOf([3, 9, 1], x => x) === 9);
const mtx = [['A', 'B'], ['1', 'x'], ['2', 'y']];
const cache = new Map();
const only = M.proposeSpecs({ matrix: mtx, headers: [{ label: 'A', index: 0 }, { label: 'B', index: 1 }], fromRow: 2, toRow: 3, only: [1], cache });
chk('only: other columns are not scanned', !only[0] && only[1] && cache.has(1) && !cache.has(0), only);

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
