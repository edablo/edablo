#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_formula_highlight.cjs
 * Regression guard for T10 S2 FormulaEditor — the pure highlight + insertion
 * helpers. Run: node frontend/scripts/test_formula_highlight.cjs   (plain node)
 *
 * Extracts the REAL pure functions from source so it tracks the actual code:
 *   FormulaEditor.jsx -> BLUE, escapeHtml, highlightHtml, quoteTitle
 * Asserts: field('…')/field("…") name wrapped in the blue span; &<> escaped
 * BEFORE wrapping (no markup injection); non-field text untouched; multiple
 * field() calls each highlighted; and field-title quote selection / escaping.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

function block(lines, prefix, endLine) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== endLine) j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

const feLines = fs.readFileSync(path.join(SRC, 'components/FormulaEditor.jsx'), 'utf8').split(NL);
const blueLine = feLines.find(l => l.startsWith('const BLUE'));
if (!blueLine) throw new Error('BLUE constant not found');
const code = blueLine + NL
  + block(feLines, 'function escapeHtml', '}') + NL
  + block(feLines, 'function highlightHtml', '}') + NL
  + block(feLines, 'function quoteTitle', '}') + NL
  + '; return { BLUE, escapeHtml, highlightHtml, quoteTitle };';
const { BLUE, escapeHtml, highlightHtml, quoteTitle } = new Function(code)();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}
function has(label, got, needle) {
  const ok = typeof got === 'string' && got.indexOf(needle) !== -1;
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok ? '' : '   missing ' + J(needle) + ' in ' + J(got)));
}

const SPAN = (inner) => '<span style="color:' + BLUE + '">' + inner + '</span>';

console.log('=== BLUE constant ===');
eq('blue is blue-600', BLUE, '#2563eb');

console.log('=== escapeHtml ===');
eq('amp/lt/gt escaped', escapeHtml('a < b & c > d'), 'a &lt; b &amp; c &gt; d');
eq('plain unchanged', escapeHtml("concat(x, y)"), 'concat(x, y)');

console.log('=== highlightHtml: field() name → blue span ===');
eq("single-quote field", highlightHtml("field('Status')"), 'field(' + "'" + SPAN('Status') + "'" + ')');
eq("double-quote field", highlightHtml('field("Status")'), 'field(' + '"' + SPAN('Status') + '"' + ')');
has('spaced field( still matches', highlightHtml("field(  'Name'  )"), SPAN('Name'));
eq('non-field text untouched', highlightHtml("concat(a, b)"), 'concat(a, b)');

console.log('=== highlightHtml: escape happens BEFORE wrapping (no injection) ===');
has('name html-escaped inside span', highlightHtml("field('A<b>&c')"), SPAN('A&lt;b&gt;&amp;c'));
has('non-field markup escaped', highlightHtml("1 < field('X')"), '1 &lt; ' + 'field(' + "'" + SPAN('X'));

console.log('=== highlightHtml: multiple calls each highlighted ===');
const multi = highlightHtml("if(field('A'), field('B'), 0)");
has('first field A', multi, SPAN('A'));
has('second field B', multi, SPAN('B'));

console.log('=== quoteTitle: pick a safe quote / escape ===');
eq('plain → single quotes', quoteTitle('First name'), "'First name'");
eq("apostrophe → double quotes", quoteTitle("O'Brien"), '"O\'Brien"');
eq('double-quote → single quotes', quoteTitle('Say "hi"'), '\'Say "hi"\'');
eq('both → escaped single', quoteTitle("a'b\"c"), "'a\\'b\"c'");

console.log(NL + (fail ? 'FAIL ' + fail + ' / ' + (pass + fail) : 'OK ' + pass + ' passed'));
process.exit(fail ? 1 : 0);
