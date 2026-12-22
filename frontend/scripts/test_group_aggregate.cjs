#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_group_aggregate.cjs
 * Regression guard for group-header subtotal chips -- T1244.
 * Run: node frontend/scripts/test_group_aggregate.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/groupAggregate.js        -> aggregateValues, aggregateRows,
 *                                         isEmptyValue, toNumber, toEpoch
 *   src/widgets/StatTile/statValue.js  -> evalColorRules (the chip's silence rule),
 *                                         fmtStatNum (T1344)
 *   src/utils/numberFormat.js          -> fmtNumber (T1344, the grid's own)
 *
 * Asserts:
 *   - the numeric family over Baserow's STRING numbers, with blanks SKIPPED
 *     (an average divides by the values it has, a sum is not dragged to zero);
 *   - population variance/stddev, matching the server's VAR_POP/STDDEV_POP --
 *     the sample forms would make footer and chip disagree on one column;
 *   - empty/filled/percentages counting a blank as blank, with 0 and false
 *     staying VALUES (an unchecked box and a zero amount both say something);
 *   - unique over select/link shapes, not over [object Object];
 *   - count_records ignores the column entirely, and answers 0 for an empty
 *     group where every other aggregation answers null (nothing to say);
 *   - aggregateRows reads the DATA KEY, not the field id -- reading rows by
 *     `field_9165` would find undefined everywhere and answer a confident 0;
 *   - the `otherwise` rule (no `value`, matches anything) and its `hide`
 *     outcome, which is what makes a chip stay quiet rather than print an
 *     em dash. `otherwise` is a sentinel, not a comparison operator.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const strip = (code) => code.replace(/export function/g, 'function').replace(/export const/g, 'const');

const ga = fs.readFileSync(path.join(SRC, 'utils/groupAggregate.js'), 'utf8');
const { aggregateValues, aggregateRows, isEmptyValue, toNumber, toEpoch, AGG_IN_UNIT } =
  new Function(strip(ga) + NL +
    'return { aggregateValues, aggregateRows, isEmptyValue, toNumber, toEpoch, AGG_IN_UNIT };')();

// T1344: statValue.js now takes the grid's fmtNumber from utils/numberFormat.js
// (ONE formatter, not two). This harness evaluates FILE TEXT, so an import line
// cannot survive it -- and simply dropping the line would leave fmtStatNum
// calling an undefined binding, which is the kind of hole the harness exists to
// close. So the leaf is prepended as source, the import is removed, and the
// assertions at the end check the tile and the grid against EACH OTHER.
const dropImports = (code) => code.replace(/^[ \t]*import[^\n]*\n/gm, '');
const nf = fs.readFileSync(path.join(SRC, 'utils/numberFormat.js'), 'utf8');
const cc = fs.readFileSync(path.join(SRC, 'utils/categoricalColors.js'), 'utf8');   // T954: evalColorRules tones the stored colour
const sv = fs.readFileSync(path.join(SRC, 'widgets/StatTile/statValue.js'), 'utf8');
const { evalColorRules, fmtStatNum, fmtNumber, effNumberFormat } =
  new Function(strip(nf) + NL + strip(cc) + NL + strip(dropImports(sv)) + NL +
    'return { evalColorRules, fmtStatNum, fmtNumber, effNumberFormat };')();

let pass = 0, fail = 0;
function eq(label, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (ok) { pass++; }
  else { fail++; console.log('FAIL ' + label + ' -> got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want)); }
}
function near(label, got, want, eps) {
  const ok = got != null && Math.abs(got - want) < (eps ?? 1e-9);
  if (ok) { pass++; }
  else { fail++; console.log('FAIL ' + label + ' -> got ' + got + ', want ~' + want); }
}

// T954: a colour saved before the tone was pinned is drawn toned; the rule itself is not touched
const _saved = [{ operator: '=', value: 1, color: '#22c55e' }, { operator: 'otherwise', color: '#123456' }];
eq('rule colour is drawn toned', evalColorRules(1, _saved).color, '#309d58');
eq('a custom colour passes through', evalColorRules(2, _saved).color, '#123456');
eq('the saved rule keeps its colour', _saved[0].color, '#22c55e');

// --- value coercion -------------------------------------------------------
eq('toNumber: Baserow decimal string', toNumber('597.72'), 597.72);
eq('toNumber: select object', toNumber({ id: 3, value: '12.5' }), 12.5);
eq('toNumber: boolean refused', toNumber(true), null);
eq('toNumber: blank', toNumber('   '), null);
eq('toNumber: text', toNumber('n/a'), null);
eq('toNumber: array refused', toNumber([1, 2]), null);
eq('isEmptyValue: zero is a value', isEmptyValue(0), false);
eq('isEmptyValue: false is a value', isEmptyValue(false), false);
eq('isEmptyValue: empty string', isEmptyValue('  '), true);
eq('isEmptyValue: empty array', isEmptyValue([]), true);
eq('isEmptyValue: empty select', isEmptyValue({ id: 1, value: '' }), true);
eq('toEpoch: ISO date', toEpoch('2025-01-07'), Date.parse('2025-01-07'));
eq('toEpoch: junk', toEpoch('not a date'), null);

// --- numeric family -------------------------------------------------------
const money = ['597.72', '791.00', null, '741.24', ''];
near('sum skips blanks', aggregateValues(money, 'sum'), 2129.96, 1e-9);
near('avg divides by present values', aggregateValues(money, 'avg'), 2129.96 / 3, 1e-9);
eq('min', aggregateValues(money, 'min'), 597.72);
eq('max', aggregateValues(money, 'max'), 791);
eq('median odd', aggregateValues(['1', '3', '2'], 'median'), 2);
eq('median even', aggregateValues(['1', '2', '3', '4'], 'median'), 2.5);
// mean 4, deviations -2,-1,0,1,2 -> VAR_POP = 10/5 = 2
near('variance is POPULATION', aggregateValues([2, 3, 4, 5, 6], 'variance'), 2, 1e-9);
near('stddev is POPULATION', aggregateValues([2, 3, 4, 5, 6], 'stddev'), Math.sqrt(2), 1e-9);
eq('numeric over a column with no numbers', aggregateValues(['a', 'b'], 'sum'), null);
eq('in-unit set carries the currency family', AGG_IN_UNIT.has('sum') && AGG_IN_UNIT.has('avg'), true);
eq('in-unit set excludes counts', AGG_IN_UNIT.has('filled') || AGG_IN_UNIT.has('unique'), false);

// --- counting family ------------------------------------------------------
const mixed = ['ACME', '', null, 'ACME', []];
eq('filled', aggregateValues(mixed, 'filled'), 2);
eq('empty', aggregateValues(mixed, 'empty'), 3);
eq('pct_filled', aggregateValues(mixed, 'pct_filled'), 40);
eq('pct_empty', aggregateValues(mixed, 'pct_empty'), 60);
eq('unique ignores blanks', aggregateValues(mixed, 'unique'), 1);
eq('unique over select objects', aggregateValues(
  [{ id: 1, value: 'ACME' }, { id: 2, value: 'GLOBEX' }, { id: 1, value: 'ACME' }], 'unique'), 2);
eq('checked', aggregateValues([true, false, true, null], 'checked'), 2);
eq('unchecked counts the blanks too', aggregateValues([true, false, true, null], 'unchecked'), 2);
eq('pct_checked', aggregateValues([true, false, true, false], 'pct_checked'), 50);

// --- dates and attachments ------------------------------------------------
eq('earliest', String(aggregateValues(['2025-06-11', '2025-01-07', null], 'earliest')).slice(0, 10), '2025-01-07');
eq('latest', String(aggregateValues(['2025-06-11', '2025-01-07', null], 'latest')).slice(0, 10), '2025-06-11');
eq('earliest with no dates', aggregateValues([null, ''], 'earliest'), null);
eq('total_size', aggregateValues([[{ size: 100 }, { size: 50 }], null, [{ size: 7 }]], 'total_size'), 157);

// --- shape of "nothing to say" -------------------------------------------
eq('empty group: count_records is 0', aggregateValues([], 'count_records'), 0);
eq('empty group: sum is null', aggregateValues([], 'sum'), null);
eq('unsupported agg', aggregateValues([1, 2], 'distribution'), null);
eq('unknown agg', aggregateValues([1, 2], 'nonsense'), null);

// --- rows path ------------------------------------------------------------
// The row carries the field TITLE ("Wartosc netto"), never `field_9165`.
const rows = [
  { Id: 1, 'Wartosc netto': '597.72', Kontrahent: 'ACME' },
  { Id: 2, 'Wartosc netto': '791.00', Kontrahent: 'ACME' },
];
near('aggregateRows sums by data key', aggregateRows(rows, 'Wartosc netto', 'sum'), 1388.72, 1e-9);
eq('aggregateRows with the FIELD ID finds nothing', aggregateRows(rows, 'field_9165', 'sum'), null);
eq('aggregateRows: count_records ignores the key', aggregateRows(rows, null, 'count_records'), 2);
eq('aggregateRows: no key, no answer', aggregateRows(rows, null, 'sum'), null);

// --- the silence rule the chip depends on --------------------------------
const RULES = [{ id: 'a', operator: '=', value: '0', color: '#16a34a' },
               { id: 'b', operator: 'otherwise', color: '#dc2626', hide: true }];
eq('otherwise is a sentinel, not a comparison', evalColorRules(1234, RULES).id, 'b');
eq('otherwise carries hide', !!evalColorRules(1234, RULES).hide, true);
eq('first match wins over otherwise', evalColorRules(0, RULES).id, 'a');
eq('null value matches nothing (no flicker)', evalColorRules(null, RULES), null);
// A date aggregation returns a STRING; the rule list must not blow up on it.
eq('rules over a non-numeric value fall to otherwise',
   evalColorRules('2025-01-07T00:00:00.000Z', RULES).id, 'b');

// --- T1344: one number formatter, not two ---------------------------------
// The tile used to build its own from Intl + string replaces and disagreed with
// the grid on the thousands separator. Assert per separator name that the tile
// prints byte-for-byte what the column beside it prints, and that the tile's OWN
// contract (em dash before a number arrives, text passing through) survived the
// merge -- those two are the tile's, not the grid's.
const SEPS = [['space_comma', 'SPACE_COMMA'], ['space_period', 'SPACE_PERIOD'],
              ['comma_period', 'COMMA_PERIOD'], ['period_comma', 'PERIOD_COMMA']];
for (const [lo, hi] of SEPS) {
  eq('fmtStatNum ' + lo + ' == grid ' + hi,
     fmtStatNum(1234567.891, 2, lo), fmtNumber(1234567.891, 2, hi));
}
eq('fmtStatNum no_formatting is ungrouped', fmtStatNum(1234567.891, 2, 'no_formatting'), '1234567.89');
eq('fmtStatNum null -> em dash (not 0.00)', fmtStatNum(null), String.fromCharCode(0x2014));
eq('fmtStatNum passes non-numeric text through', fmtStatNum('n/a'), 'n/a');
// The two space characters are DIFFERENT and both are the grid's (see the leaf).
eq('space_comma groups with U+202F', fmtStatNum(1000, 0, 'space_comma').charCodeAt(1), 0x202f);
eq('space_period groups with U+00A0', fmtStatNum(1000, 0, 'space_period').charCodeAt(1), 0x00a0);

// --- T1357: the panel and the tile must mean the same thing by "not set" -------
// The config panel showed a hard '2' / 'Space, comma' while the tile, with no key
// set, formatted from the FIELD. The rule is now one named function both sides use,
// and "not set" is null OR absent -- absent alone was not enough, because a merged
// config patch can carry the key with an undefined value.
const FM = { decimalPlaces: 0, separator: 'comma_period' };
eq('unset -> the field wins', effNumberFormat({}, FM), { decimals: 0, separator: 'comma_period' });
eq('null  -> the field wins (this is what Auto writes)',
   effNumberFormat({ decimals: null, separator: null }, FM), { decimals: 0, separator: 'comma_period' });
eq('undefined value -> the field wins (a merged patch looks like this)',
   effNumberFormat({ decimals: undefined, separator: undefined }, FM), { decimals: 0, separator: 'comma_period' });
eq('a real choice beats the field',
   effNumberFormat({ decimals: 3, separator: 'period_comma' }, FM), { decimals: 3, separator: 'period_comma' });
eq('0 decimals is a CHOICE, not "unset"', effNumberFormat({ decimals: 0 }, { decimalPlaces: 4 }).decimals, 0);
eq('no field metadata at all -> the documented defaults',
   effNumberFormat({}, null), { decimals: 2, separator: 'space_comma' });
eq('an EMPTY field separator is a value, not a gap -- it is what stops grouping',
   effNumberFormat({}, { separator: '' }).separator, '');

console.log((fail ? 'FAIL' : 'PASS') + ' -- ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
