// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_formula_insert_glue.cjs — T2205.
// Inserting at the caret must never glue a reference onto a typed name:
// `equal` + get('…') became `equalget(…)` on trial2 and Baserow answered 500.
// Extracts the REAL helpers from FormulaEditor.jsx (no JSX needed for them).
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '../src/components/FormulaEditor.jsx'), 'utf8');
function grab(re) { const m = src.match(re); if (!m) throw new Error('not found: ' + re); return m[0]; }
const code = grab(/function inString\(before\) \{[\s\S]*?\n\}\n/) +
  grab(/function separateFromTypedName\([\s\S]*?\n\}\n/);
const separateFromTypedName = new Function(code + '; return separateFromTypedName;')();

const fns = ['equal', 'get', 'concat', 'and'];
const get = "get('previous_node.5.field_9')";
const cases = [
  ['equal', get, '(' + get, 'typed function name -> open its bracket'],
  ['EQUAL', get, '(' + get, 'case-insensitive like Baserow'],
  ['foo', get, ' ' + get, 'unknown word -> kept apart'],
  ['equal(', get, get, 'after a bracket -> unchanged'],
  ['equal(x, ', get, get, 'after a space -> unchanged'],
  ['', get, get, 'empty formula -> unchanged'],
  ["concat('equal", get, get, 'inside a string -> unchanged'],
  ['equal', "'Done'", "'Done'", 'insert not starting with a name -> unchanged'],
  ['a1', 'concat(', ' concat(', 'digit-ended identifier -> kept apart'],
];
let fail = 0;
for (const [before, text, want, label] of cases) {
  const got = separateFromTypedName(before, text, fns);
  if (got !== want) { fail++; console.log('FAIL', label, JSON.stringify({ before, got, want })); }
}
if (fail) { console.log(fail + ' failing'); process.exit(1); }
console.log('PASS formula insert glue — ' + cases.length + ' cases');
