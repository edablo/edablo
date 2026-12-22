#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_paste.cjs
 * Regression guard for clipboard paste parsing/coercion (T23).
 * Run: node frontend/scripts/test_paste.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL pure functions from source so it tracks the actual code:
 *   tableHelpers.jsx -> parseDuration, parseClipboardGrid, coercePasteValue
 * Asserts: TSV split (CRLF, trailing newline, blank middle rows) and per-type
 * coercion (text / locale-aware number / duration / checkbox / date / dateTime /
 * singleSelect, non-pasteable types skipped, empty -> clear).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const TAB = String.fromCharCode(9);
const CR = String.fromCharCode(13);
const SRC = path.join(__dirname, '..', 'src');

function block(lines, prefix, endLine) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== endLine) j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

const thLines = fs.readFileSync(path.join(SRC, 'components/table/tableHelpers.jsx'), 'utf8').split(NL);
const code =
  block(thLines, 'export const parseDuration', '};').replace(/export /, '') + NL +
  block(thLines, 'export const parseClipboardGrid', '};').replace(/export /, '') + NL +
  block(thLines, 'export const coercePasteValue', '};').replace(/export /, '');
const { parseClipboardGrid, coercePasteValue } =
  new Function(code + NL + '; return { parseClipboardGrid, coercePasteValue };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

console.log('=== parseClipboardGrid ===');
eq('2x2 grid', parseClipboardGrid('a' + TAB + 'b' + NL + 'c' + TAB + 'd'), [['a', 'b'], ['c', 'd']]);
eq('single cell', parseClipboardGrid('hello'), [['hello']]);
eq('trailing newline dropped', parseClipboardGrid('a' + TAB + 'b' + NL), [['a', 'b']]);
eq('CRLF rows', parseClipboardGrid('a' + TAB + 'b' + CR + NL + 'c' + TAB + 'd'), [['a', 'b'], ['c', 'd']]);
eq('blank middle row kept', parseClipboardGrid('a' + NL + NL + 'b'), [['a'], [''], ['b']]);
eq('empty string', parseClipboardGrid(''), []);
eq('null safe', parseClipboardGrid(null), []);

console.log('=== coercePasteValue: texty ===');
eq('text trims', coercePasteValue('  hi  ', 'text', []), { ok: true, value: 'hi' });
eq('longText', coercePasteValue('note', 'longText', []), { ok: true, value: 'note' });
eq('empty text clears to empty', coercePasteValue('', 'text', []), { ok: true, value: '' });
eq('empty number clears to null', coercePasteValue('', 'number', []), { ok: true, value: null });

console.log('=== coercePasteValue: number (locale-aware) ===');
eq('plain int', coercePasteValue('1234', 'number', []), { ok: true, value: 1234 });
eq('US thousands+decimal', coercePasteValue('1,234.56', 'number', []), { ok: true, value: 1234.56 });
eq('EU thousands+decimal', coercePasteValue('1.234,56', 'number', []), { ok: true, value: 1234.56 });
eq('EU decimal comma', coercePasteValue('12,5', 'number', []), { ok: true, value: 12.5 });
eq('comma thousands 3-digit', coercePasteValue('1,234', 'number', []), { ok: true, value: 1234 });
eq('multi comma thousands', coercePasteValue('1,234,567', 'number', []), { ok: true, value: 1234567 });
eq('currency stripped', coercePasteValue('$2,000.00', 'number', []), { ok: true, value: 2000 });
eq('percent stripped', coercePasteValue('45%', 'number', []), { ok: true, value: 45 });
eq('negative', coercePasteValue('-12.5', 'number', []), { ok: true, value: -12.5 });
eq('non-number skipped', coercePasteValue('abc', 'number', []), { ok: false });
eq('rating numeric', coercePasteValue('3', 'rating', []), { ok: true, value: 3 });

console.log('=== coercePasteValue: duration / checkbox / date ===');
eq('duration hh:mm', coercePasteValue('1:30', 'duration', []), { ok: true, value: 5400 });
eq('checkbox yes', coercePasteValue('yes', 'checkbox', []), { ok: true, value: true });
eq('checkbox x', coercePasteValue('x', 'checkbox', []), { ok: true, value: true });
eq('checkbox 0', coercePasteValue('0', 'checkbox', []), { ok: true, value: false });
eq('checkbox junk skipped', coercePasteValue('maybe', 'checkbox', []), { ok: false });
eq('date iso', coercePasteValue('2026-01-09', 'date', []), { ok: true, value: '2026-01-09' });
eq('date invalid skipped', coercePasteValue('not a date', 'date', []), { ok: false });

console.log('=== coercePasteValue: singleSelect + non-pasteable ===');
eq('select exact match', coercePasteValue('Open', 'singleSelect', ['Open', 'Closed']), { ok: true, value: 'Open' });
eq('select case-insensitive -> canonical', coercePasteValue('open', 'singleSelect', ['Open', 'Closed']), { ok: true, value: 'Open' });
eq('select no match skipped', coercePasteValue('Pending', 'singleSelect', ['Open', 'Closed']), { ok: false });
eq('linkedRecord skipped', coercePasteValue('x', 'linkedRecord', []), { ok: false });
eq('file skipped', coercePasteValue('x', 'file', []), { ok: false });
eq('multiSelect skipped', coercePasteValue('a', 'multiSelect', []), { ok: false });
eq('readonly skipped', coercePasteValue('x', 'readonly', []), { ok: false });

const dt = coercePasteValue('2026-01-09', 'dateTime', []);
eq('dateTime ok', dt.ok, true);
eq('dateTime date part', dt.value && dt.value.slice(0, 10), '2026-01-09');

console.log(NL + 'RESULT: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
