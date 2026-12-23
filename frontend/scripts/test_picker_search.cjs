#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_picker_search.cjs
 * Regression guard for "typing narrows the list" — T1170.
 * Run: node frontend/scripts/test_picker_search.cjs   (plain node, no framework)
 *
 * Extracts the REAL matcher out of src/utils/textFold.js (fold + matches, moved
 * there in T1248 and imported by the picker) and the REAL threshold out of src/components/FieldPrimitives.jsx, so
 * this tracks the shipped code rather than a copy of it.
 * Asserts:
 *   - a fragment from the MIDDLE of a label matches ("projek" -> "Baza
 *     projektow"), which is the whole complaint that opened the ticket;
 *   - diacritics fold BOTH ways (query without them finds a label with them,
 *     and the reverse), because these are tenant names, not English;
 *   - a multi-word query matches in ANY order, and a token that appears in no
 *     label rejects the row;
 *   - empty query keeps everything (an opened list is not an empty list);
 *   - the switch threshold is a real number >= 2 and the source says WHY it is
 *     not 1 -- a "Search..." box over three options is noise.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

// T1248: the matcher moved to src/utils/textFold.js -- SearchableSelect imports
// it now instead of owning it, because the Users panel needed the same answers.
// This guard follows the code rather than the file it used to live in; the
// assertions below still describe the PICKER's requirements, which is why they
// stay here next to the picker's threshold rather than moving too.
const foldSrc = fs.readFileSync(path.join(SRC, 'utils/textFold.js'), 'utf8');
if (!/const fold =/.test(foldSrc) || !/function matches\(/.test(foldSrc)) {
  console.error('FAIL: could not extract fold/matches from utils/textFold.js'); process.exit(1);
}
const { fold, matches } = new Function(
  foldSrc.replace(/export const/g, 'const').replace(/export function/g, 'function') + NL +
  'return { fold, matches };')();
// The picker still calls matches(option.label, query) -- assert the import is
// really wired, so deleting it there could never leave this guard green.
const sel = fs.readFileSync(path.join(SRC, 'components/SearchableSelect.jsx'), 'utf8');
const rowsSrc = fs.readFileSync(path.join(SRC, 'utils/pickerRows.js'), 'utf8');   // T2540: the list is built there
if (!/pickerRows\(options, query, clearable\)/.test(sel) || !/from '\.\/textFold\.js'/.test(rowsSrc) || !/matches\(o\.label, query\)/.test(rowsSrc)) {
  console.error('FAIL: SearchableSelect no longer uses the shared matcher'); process.exit(1);
}

const prim = fs.readFileSync(path.join(SRC, 'components/FieldPrimitives.jsx'), 'utf8');
const minSrc = prim.match(/export const SEARCH_MIN = (\d+);/);
if (!minSrc) { console.error('FAIL: SEARCH_MIN not found in FieldPrimitives.jsx'); process.exit(1); }
const SEARCH_MIN = Number(minSrc[1]);

let pass = 0, fail = 0;
const ok = (name, cond) => { if (cond) { pass++; } else { fail++; console.error('FAIL: ' + name); } };

// The reported case, verbatim: the northwind table list, typing into the picker.
ok('middle-of-label fragment matches', matches('Baza projektow', 'projek') === true);
ok('non-matching fragment rejects',    matches('Baza kontrahentow', 'projek') === false);

// Tenant names carry Polish marks; a reader typing without them is not typing a typo.
ok('query without marks finds marked label', matches('Zamówienia przychodzące', 'przychodzace') === true);
ok('query with marks finds plain label',     matches('Zamowienia przychodzace', 'przychodzące') === true);
ok('fold is case-insensitive',               matches('BAZA PROJEKTOW', 'baza') === true);
ok('fold strips marks on both sides',        fold('Łódź') === fold('Lodz'.replace('L', 'Ł')));

// Multi-word labels are the norm here ("Baza projektow", "Oferta - bloki").
ok('two tokens, natural order',  matches('Baza projektow', 'baza proj') === true);
ok('two tokens, any order',      matches('Baza projektow', 'proj baza') === true);
ok('one bad token rejects row',  matches('Baza projektow', 'baza faktury') === false);

// An opened list shows everything until something is typed.
ok('empty query keeps the row',      matches('Baza projektow', '') === true);
ok('whitespace query keeps the row', matches('Baza projektow', '   ') === true);

// The threshold is a decision, not an accident: below it the native control stays.
ok('SEARCH_MIN is a sane threshold', Number.isInteger(SEARCH_MIN) && SEARCH_MIN >= 2 && SEARCH_MIN <= 20);
ok('SEARCH_MIN carries its reason',  /Search\.\.\.|noise/.test(prim.slice(Math.max(0, prim.indexOf('export const SEARCH_MIN') - 700), prim.indexOf('export const SEARCH_MIN'))));

// T2540: the empty option clears the field, and says what "nothing chosen" means.
const { pickerRows, boxText } = new Function('matches',
  rowsSrc.replace(/^import .*$/m, '').replace(/export function/g, 'function') + NL + 'return { pickerRows, boxText };')(matches);
const opts = [{ value: '', label: '(none)' }, { value: '1', label: 'Nonstop' }, { value: '2', label: 'End' }];
const vals = r => r.map(o => o.value).join('|');
ok('the empty option is in the list, first',         vals(pickerRows(opts, '')) === '|1|2');
ok('while typing it goes after the real matches',    vals(pickerRows(opts, 'non')) === '1|');
ok('it leaves when it does not match',               vals(pickerRows(opts, 'end')) === '2');
ok('a clearable picker has its own clear row',       vals(pickerRows(opts, '', true)) === '1|2');
ok('no empty option, no such row',                   vals(pickerRows(opts.slice(1), '')) === '1|2');
ok('nothing chosen: the box reads the empty label',  ['', null, undefined].every(v => boxText(opts, v, 'PH') === '(none)'));
ok('chosen: the box reads the choice',               boxText(opts, '2', 'PH') === 'End');
ok('no empty option: the placeholder',               boxText(opts.slice(1), '', 'PH') === 'PH');
ok('the box shows that text',                        /\{boxText\(options, value, placeholder\)\}/.test(sel));

// The list opens at the current choice, so a clearing row inside the scrolling part is out of sight.
const scroller = sel.indexOf('max-h-52 overflow-y-auto');
ok('both clearing rows stand above the scrolling list', scroller > 0
  && ['Clear selection\n', '{pinned && opt(pinned)}'].every(t => { const at = sel.indexOf(t); return at > 0 && at < scroller; }));

console.log((fail === 0 ? 'PASS' : 'FAIL') + ': picker search — ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail === 0 ? 0 : 1);
