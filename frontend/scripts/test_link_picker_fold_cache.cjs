#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_link_picker_fold_cache.cjs
 * Regression guard for T2421 (GlitchTip #115): typing in the link picker's
 * search box blocked the page ~160 ms per key on northwind, because every keystroke
 * folded (NFD + regex) the whole candidate index again -- ~16 MB of text for
 * table 875, whose text fields carry mail history.
 * Run: node frontend/scripts/test_link_picker_fold_cache.cjs   (plain node)
 *
 * Extracts the REAL helpers out of src/components/LinkedRecordPicker.jsx and the
 * REAL fold out of src/utils/textFold.js, then asserts:
 *   - the T2082 behaviour survives: every word, any order, diacritics folded
 *     both ways (incl. the stroke letter l), label hits in zone A, other-field
 *     hits in zone B with matchedField set, empty query keeps everything;
 *   - each candidate is folded ONCE: a second query over the same results does
 *     not fold any haystack again (counted through the injected fold);
 *   - the component really calls splitZones under useMemo (so deleting the
 *     wiring cannot leave this guard green).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const foldSrc = fs.readFileSync(path.join(SRC, 'utils/textFold.js'), 'utf8');
const { fold } = new Function(
  foldSrc.replace(/export const/g, 'const').replace(/export function/g, 'function') + NL +
  'return { fold };')();

const picker = fs.readFileSync(path.join(SRC, 'components/LinkedRecordPicker.jsx'), 'utf8');
const start = picker.indexOf('function _wordsOf(');
const endMark = picker.indexOf('return { zoneA, zoneB };', picker.indexOf('function splitZones('));
if (start < 0 || endMark < 0) { console.error('FAIL: could not extract the search helpers'); process.exit(1); }
const block = picker.slice(start, picker.indexOf(NL + '}', endMark) + 2);

let foldCalls = 0;
const countingFold = (s) => { foldCalls++; return fold(s); };
const { splitZones, _folded } = new Function('fold', block + NL + 'return { splitZones, _folded };')(countingFold);

let pass = 0, fail = 0;
const ok = (name, cond) => { if (cond) { pass++; } else { fail++; console.error('FAIL: ' + name); } };

const rows = [
  { id: 1, label: 'Nakrętka sześciokątna DIN 934 M5', search: 'nakrętka sześciokątna din 934 m5 stal' },
  { id: 2, label: 'Śruba M5x20', search: 'śruba m5x20 pasuje do nakrętki z zamówienia' },
  { id: 3, label: 'Łożysko 6204', search: 'łożysko 6204 skf' },
  { id: 4, label: 'Legacy row' },
];
const ids = (l) => l.map((o) => o.id).join(',');

let z = splitZones(rows, 'm5 nakretka');
ok('words in any order, diacritics folded: label hit -> zone A', ids(z.zoneA) === '1');
ok('label miss but blob hit -> zone B', ids(z.zoneB) === '' );
z = splitZones(rows, 'nakretki');
ok('other-field hit lands in zone B', ids(z.zoneA) === '' && ids(z.zoneB) === '2');
ok('zone B row carries matchedField', z.zoneB[0] && z.zoneB[0].matchedField === true);
ok('zone B does not mutate the cached candidate', rows[1].matchedField === undefined);
ok('stroke letter folds (lozysko finds Łożysko)', ids(splitZones(rows, 'lozysko').zoneA) === '3');
ok('legacy row without blob matches on label', ids(splitZones(rows, 'legacy').zoneA) === '4');
ok('a word that is nowhere rejects', splitZones(rows, 'm5 zzz').zoneA.length + splitZones(rows, 'm5 zzz').zoneB.length === 0);
z = splitZones(rows, '   ');
ok('empty query keeps everything, same array', z.zoneA === rows && z.zoneB.length === 0);

// Fold once per candidate: warm, then count folds of a fresh query.
splitZones(rows, 'a');
foldCalls = 0;
splitZones(rows, 'ab');
ok('second keystroke folds only the query, never a haystack (folds=' + foldCalls + ')', foldCalls === 1);
ok('cache entry is per object', _folded(rows[0]) === _folded(rows[0]));

// Scale check on the shape that blocked northwind: 1200 rows x ~13 KB blob.
const big = [];
const filler = 'historia mailowa zamówienia ' + 'x'.repeat(13000);
for (let i = 0; i < 1200; i++) big.push({ id: i, label: 'ZW ' + i, search: 'zw ' + i + ' ' + filler });
splitZones(big, 'z');               // the one-time fold
const t0 = process.hrtime.bigint();
for (const q of ['zw', 'zw 1', 'zw 11', 'zw 117']) splitZones(big, q);
const perKey = Number(process.hrtime.bigint() - t0) / 1e6 / 4;
ok('warm keystroke over 1200 x 13 KB stays under 50 ms (was ' + perKey.toFixed(1) + ' ms)', perKey < 50);

ok('component computes zones through splitZones under useMemo',
  /useMemo\(\(\) => splitZones\(results, _qlc\), \[results, _qlc\]\)/.test(picker));
ok('component prefolds the index in slices when results arrive',
  /useEffect\(\(\) => prefoldInSlices\(results\), \[results\]\)/.test(picker) && /function prefoldInSlices\(/.test(picker));

// The fast fold (per non-ASCII code point, memoised) must give the SAME answer as the
// whole-string pipeline it replaced, on text full of what that pipeline handles.
const slowRef = (s) => String(s ?? '').toLowerCase()
  .replace(/[łđðøħŧıßæœ]/g, (c) => ({ 'ł': 'l', 'đ': 'd', 'ð': 'd', 'ø': 'o', 'ħ': 'h', 'ŧ': 't', 'ı': 'i', 'ß': 'ss', 'æ': 'ae', 'œ': 'oe' })[c])
  .normalize('NFD').replace(/\p{Diacritic}/gu, '');
const samples = ['Zamówienie ŻÓŁTE gięcie', 'Straße Œuvre ÅNGSTRÖM', 'İstanbul ñ ü ø đ ŧ ħ ı æ', 'e\u0301 a\u0328 \u{2F800}\u{1D15E}𝔸', 'plain ascii 123', '', null];
ok('fast fold == whole-string fold on mixed scripts', samples.every((x) => fold(x) === slowRef(x)), samples.map((x) => [fold(x), slowRef(x)]));
ok('component imports the shared fold', /import \{ fold \} from "\.\.\/utils\/textFold"/.test(picker));

console.log(`test_link_picker_fold_cache: ${pass} passed, ${fail} failed (warm keystroke ${perKey.toFixed(1)} ms)`);
process.exit(fail ? 1 : 0);
