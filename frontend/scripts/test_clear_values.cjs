#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_clear_values.cjs
 * Regression guard for "what empties a cell of this type" — T1291.
 * Run: node frontend/scripts/test_clear_values.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/components/table/tableHelpers.jsx -> clearValueFor, isEmptyCellValue
 *
 * Why this file exists at all: every value below was PATCHed against a live
 * sandbox column before it was written down, and two of them contradicted the
 * obvious guess. Those two are the ones that will silently regress, because
 * nothing in the type name hints at them:
 *   - rating clears with 0. `null` comes back 422 "This field may not be null."
 *     (validate.py). The bulk-edit "Clear field" button sent null for years and
 *     had simply never worked on a rating column.
 *   - duration clears with null, and had no inline clear path anywhere in the
 *     tree, so nothing had ever exercised it.
 * A stringify-compare against clearValueFor is deliberately NOT how emptiness is
 * decided (display shape != wire shape for multiSelect and singleSelect), so
 * isEmptyCellValue is asserted against DISPLAY shapes as they arrive from the
 * API, not against the clear values.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'components/table/tableHelpers.jsx'), 'utf8');
// Pull just the two declarations out of a file that also imports React bits.
const grab = (name) => {
  const m = src.match(new RegExp('export const ' + name + ' = [\\s\\S]*?' + NL + '};'));
  if (!m) { console.error('FAIL  could not extract ' + name + ' from tableHelpers.jsx'); process.exit(1); }
  return m[0].replace('export const', 'const');
};
const { clearValueFor, isEmptyCellValue } = new Function(
  grab('clearValueFor') + NL + grab('isEmptyCellValue') + NL +
  'return { clearValueFor, isEmptyCellValue };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

// ── clearValueFor: the wire value that empties each type ────────────────────
// Measured against the sandbox (tenant sandbox, table 938) on 2026-08-31.
eq('clear text',          clearValueFor('text'),          '');
eq('clear longText',      clearValueFor('longText'),      '');
eq('clear email',         clearValueFor('email'),         '');
eq('clear phone',         clearValueFor('phone'),         '');
eq('clear url',           clearValueFor('url'),           '');
eq('clear multiSelect',   clearValueFor('multiSelect'),   '');
eq('clear checkbox',      clearValueFor('checkbox'),      false);
eq('clear collaborators', clearValueFor('collaborators'), []);
eq('clear file',          clearValueFor('file'),          []);
eq('clear linkedRecord',  clearValueFor('linkedRecord'),  []);
eq('clear singleSelect',  clearValueFor('singleSelect'),  null);
eq('clear number',        clearValueFor('number'),        null);
eq('clear date',          clearValueFor('date'),          null);
eq('clear dateTime',      clearValueFor('dateTime'),      null);
// The two that cost a live probe to learn:
eq('clear rating is 0, NOT null', clearValueFor('rating'),   0);
eq('clear duration is null',      clearValueFor('duration'), null);
// An unknown/future type falls back to null rather than throwing.
eq('clear unknown type',  clearValueFor('somethingNew'),  null);

// ── isEmptyCellValue: display shapes, as the API hands them back ────────────
eq('null is empty',            isEmptyCellValue('text', null),            true);
eq('undefined is empty',       isEmptyCellValue('text', undefined),       true);
eq('empty string is empty',    isEmptyCellValue('text', ''),              true);
eq('empty array is empty',     isEmptyCellValue('linkedRecord', []),      true);
eq('cleared multiSelect reads back as [] and is empty',
   isEmptyCellValue('multiSelect', []), true);
eq('non-empty text is not empty',   isEmptyCellValue('text', 'x'),        false);
eq('populated link is not empty',
   isEmptyCellValue('linkedRecord', [{ id: 1, value: 'A' }]),             false);
eq('populated singleSelect object is not empty',
   isEmptyCellValue('singleSelect', { id: 5014, value: 'Active' }),       false);

// 0 / false are REAL values almost everywhere — the exceptions are exactly the
// two types whose cleared state IS that value. Getting this wrong would make
// Delete write pointlessly (or skip a cell the user asked to clear).
eq('checkbox false is empty',        isEmptyCellValue('checkbox', false),  true);
eq('checkbox true is not empty',     isEmptyCellValue('checkbox', true),   false);
eq('rating 0 is empty',              isEmptyCellValue('rating', 0),        true);
eq('rating 3 is not empty',          isEmptyCellValue('rating', 3),        false);
eq('number 0 is a REAL value',       isEmptyCellValue('number', 0),        false);
eq('number 0 stays real on duration too',
   isEmptyCellValue('duration', 0), false);

console.log(NL + (fail ? 'FAIL' : 'OK') + '  ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
