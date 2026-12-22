#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_chart_number_format.cjs
 * Regression guard for T1183 — chart axis ticks print the SOURCE FIELD's format.
 * Run: node frontend/scripts/test_chart_number_format.cjs   (plain node, no build)
 *
 * Extracts the REAL functions from source, so it tracks the actual code:
 *   utils/numberFormat.js -> fmtNumber      (the grid's own formatter, T1344)
 *   widgets/Chart/index -> affixStr, makeAxisTick
 * The rule under guard is the one that is easy to "simplify" away later: a tick
 * drops its decimals only when the TICK VALUE is whole, so a currency axis reads
 * "250 000 EUR" while a 0..1 axis keeps "0,25". Exit 0 = all pass, 1 = any fail.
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

const chLines = fs.readFileSync(path.join(SRC, 'components/table/columnHelpers.jsx'), 'utf8').split(NL);
// T1344: fmtNumber moved out of columnHelpers.jsx into the import-free leaf
// utils/numberFormat.js, so the StatTile could stop keeping a second copy of it
// (statValue.js is evaluated as TEXT by test_group_aggregate.cjs and cannot carry
// an import to a .jsx module). Same function, same text -- only the file changed;
// `export ` is stripped so the block still evaluates as a bare declaration.
const nfLines = fs.readFileSync(path.join(SRC, 'utils/numberFormat.js'), 'utf8')
  .replace(/^export /gm, '').split(NL);
// T1654: read the widget's DIRECTORY. Measured: moving the marker this file
// looks for into a sibling -- behaviour identical, and what the function-size
// ratchet pushes a growing widget to do -- turned this red. The extraction below
// searches for a marker, so extra files are harmless; only the block it finds is
// ever evaluated.
const _chartDir = path.join(SRC, 'widgets/Chart');
const _chartSrc = fs.readdirSync(_chartDir).filter(f => /\.(js|jsx)$/.test(f)).sort()
  .map(f => fs.readFileSync(path.join(_chartDir, f), 'utf8')).join(String.fromCharCode(10));
const chartLines = _chartSrc.split(NL);

const code = block(nfLines, 'const fmtNumber', '};') + NL
  + block(chartLines, 'const affixStr', "  (prefix ? prefix + '\\u00a0' : '') + numStr + (suffix ? '\\u00a0' + suffix : '');") + NL
  + block(chartLines, 'const makeAxisTick', '});') + NL
  + '; return { affixStr, makeAxisTick };';
const { affixStr, makeAxisTick } = new Function(code)();

let pass = 0, fail = 0;
function eq(label, got, exp) {
  const ok = got === exp;
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + JSON.stringify(got) + (ok ? '' : '   expected ' + JSON.stringify(exp)));
}

const NB = String.fromCharCode(160);    // U+00A0, the affix joiner affixStr uses
// U+202F NARROW NO-BREAK SPACE: what toLocaleString('fr-FR') groups thousands
// with, and therefore what the GRID has always printed. Spelled out here so a
// future reader does not "fix" the test by pasting a plain space that renders
// identically and compares false.
const GS = String.fromCharCode(8239);
// The field behind the maintainer's report: "Cena sprzedaży" (northwind table 857) —
// 2 decimals, SPACE_COMMA, suffix EUR.
const EUR = { decimals: 2, separator: 'SPACE_COMMA', prefix: '', suffix: 'EUR' };

console.log('=== affixStr ===');
eq('bare number when there is no affix', affixStr('807 419', '', ''), '807 419');
eq('the grid groups with U+202F, not a plain space', (807419).toLocaleString('fr-FR'), '807' + GS + '419');
eq('suffix joins with a non-breaking space', affixStr('807 419', '', 'EUR'), '807 419' + NB + 'EUR');
eq('prefix joins on the left', affixStr('12', '$', ''), '$' + NB + '12');
eq('both affixes', affixStr('12', '$', 'net'), '$' + NB + '12' + NB + 'net');

console.log('=== makeAxisTick ===');
eq('no format -> no formatter at all', makeAxisTick(null), undefined);
const tick = makeAxisTick(EUR);
// The bug as reported: 1000000 on the axis, 807419 in the tooltip.
eq('a whole tick drops the decimals', tick(1000000), '1' + GS + '000' + GS + '000' + NB + 'EUR');
eq('zero stays zero', tick(0), '0' + NB + 'EUR');
eq('a fractional tick keeps the field decimals', tick(0.25), '0,25' + NB + 'EUR');
eq('negatives group the same way', tick(-250000), '-250' + GS + '000' + NB + 'EUR');
const plain = makeAxisTick({ decimals: 2, separator: 'SPACE_COMMA', prefix: '', suffix: '' });
eq('no suffix -> no trailing space', plain(1000), '1' + GS + '000');
const noSep = makeAxisTick({ decimals: 2, separator: '', prefix: '', suffix: '' });
eq('no separator falls through to toFixed', noSep(1000.5), '1000.50');
eq('a non-numeric tick is passed through, never NaN', tick('n/a'), 'n/a');
eq('null tick prints empty, not "null"', tick(null), '0' + NB + 'EUR');

console.log('');
console.log('passed ' + pass + ', failed ' + fail);
process.exit(fail ? 1 : 0);
