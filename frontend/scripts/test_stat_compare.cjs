#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_compare.cjs -- T1527 "comparison": the period maths
 * and what a difference MEANS. Real functions, executed -- not a source scan.
 *
 * These are the cases that are wrong quietly: an off-by-one at a month boundary
 * shows a plausible number for the wrong window, and a percentage against zero
 * reads as a rate when it is arithmetic. Neither announces itself on screen.
 */
const path = require('path');
const src = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'comparePeriod.js');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x))); };

// Loaded through the SHARED helper, not by slicing the file's text. My first
// version cut the source with a regex on `export const|function` -- which is the
// exact defect T1655 repaired in 36 harnesses: the anchor assumes one spelling,
// so any seam that moves the declaration takes the harness with it, and it fails
// saying "not found" rather than "the file moved". The gate caught it.
const { requireExport } = require('./src_module.cjs');
const periodRange   = requireExport(src, 'periodRange');
const previousRange = requireExport(src, 'previousRange');
const rangeConditions = requireExport(src, 'rangeConditions');
const withRange     = requireExport(src, 'withRange');
const rangeLabel    = requireExport(src, 'rangeLabel');
const compare       = requireExport(src, 'compare');

// The REAL serializer the widget will call, not a stand-in. What this harness
// has to prove is that the two vocabularies agree, and a local re-implementation
// of toWhereString would agree with itself by construction.
const tf = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'timeField.js');
const resolveTimeField = requireExport(tf, 'resolveTimeField');
const utils = path.join(__dirname, '..', 'src', 'components', 'FilterControl', 'utils.js');
const toWhereString = requireExport(utils, 'toWhereString');

const D = (s) => new Date(s + 'T12:00:00Z');

console.log('== the window containing a date ==');
ok('month', JSON.stringify(periodRange('month', D('2026-09-12'))) === '{"start":"2026-09-01","end":"2026-10-01"}', periodRange('month', D('2026-09-12')));
ok('quarter (Sep is Q3)', JSON.stringify(periodRange('quarter', D('2026-09-12'))) === '{"start":"2026-07-01","end":"2026-10-01"}', periodRange('quarter', D('2026-09-12')));
ok('year', JSON.stringify(periodRange('year', D('2026-09-12'))) === '{"start":"2026-01-01","end":"2027-01-01"}', periodRange('year', D('2026-09-12')));

console.log('\n== the PREVIOUS window, at the boundaries that break naive maths ==');
ok('January -> December of the year before', JSON.stringify(previousRange('month', D('2026-01-15'))) === '{"start":"2025-12-01","end":"2026-01-01"}', previousRange('month', D('2026-01-15')));
// 31 March minus "one month" is the classic way to land in March again.
ok('31 March -> February, not March', JSON.stringify(previousRange('month', D('2026-03-31'))) === '{"start":"2026-02-01","end":"2026-03-01"}', previousRange('month', D('2026-03-31')));
ok('leap February is a whole month', JSON.stringify(previousRange('month', D('2024-03-10'))) === '{"start":"2024-02-01","end":"2024-03-01"}', previousRange('month', D('2024-03-10')));
ok('Q1 -> Q4 of the year before', JSON.stringify(previousRange('quarter', D('2026-02-02'))) === '{"start":"2025-10-01","end":"2026-01-01"}', previousRange('quarter', D('2026-02-02')));
ok('first day of a period belongs to it', JSON.stringify(previousRange('month', D('2026-09-01'))) === '{"start":"2026-08-01","end":"2026-09-01"}', previousRange('month', D('2026-09-01')));

console.log('\n== the window is half-open, so no row is counted twice ==');
const DATE_UIDT = 'Date';
const cs = rangeConditions(11780, { start: '2026-08-01', end: '2026-09-01' }, DATE_UIDT);
ok('two bounds, not one', cs.length === 2, cs);
ok('a bare id is prefixed to field_<id>', cs[0].field === 'field_11780', cs[0]);
ok('an already-prefixed id is left alone', rangeConditions('field_9', { start: 'a', end: 'b' }, DATE_UIDT)[0].field === 'field_9');
ok('dates are PINNED, not relative tokens', cs[0].value === 'exact_date::2026-08-01', cs[0]);
ok('no field -> no window (never an unbounded query)', rangeConditions(null, { start: 'a', end: 'b' }, DATE_UIDT).length === 0);
// Without the uidt the operators are not recognised as dates, and the two paths
// would resolve the same condition differently. Refusing beats disagreeing.
ok('no fieldUidt -> no window at all', rangeConditions(11780, { start: 'a', end: 'b' }, '').length === 0);

console.log('\n== ...and the SQL side sees the same half-open window ==');
// Round-tripped through the real toWhereString: this is the half the endpoint
// compiles to SQL, and the assertion that it AGREES with the raw conditions the
// Python post-filter reads is the whole point of building the window at this level.
const w = JSON.parse(toWhereString({ logicalOperator: 'and', conditions: cs }));
ok('lower bound is inclusive (gte)', w.filters[0].type === 'gte', w.filters[0]);
ok('upper bound is EXCLUSIVE (lt, not lte)', w.filters[1].type === 'lt', w.filters[1]);
ok('the pinned date survives serialization', w.filters[0].value === '2026-08-01', w.filters[0]);
ok('the end date is NOT shifted', w.filters[1].value === '2026-09-01', w.filters[1]);
ok('the serialized field matches the condition', w.filters[0].field === 'field_11780', w.filters[0]);

console.log('\n== the window narrows the tile filters, never widens them ==');
const AND = { logicalOperator: 'and', conditions: [{ id: 'a', type: 'condition', field: 'field_1', fieldUidt: 'Number', operator: 'higher_than', value: '5' }] };
const m1 = withRange(AND, cs);
ok('an AND root just gains the two bounds', m1.conditions.length === 3 && m1.logicalOperator === 'and', m1);
// The trap: appending to an OR root reads as "A or B or in-window", which
// matches rows OUTSIDE the window -- a filter that widens as it is narrowed.
const OR = { logicalOperator: 'or', conditions: [
  { id: 'a', type: 'condition', field: 'field_1', fieldUidt: 'Number', operator: 'higher_than', value: '5' },
  { id: 'b', type: 'condition', field: 'field_2', fieldUidt: 'Number', operator: 'higher_than', value: '9' }] };
const m2 = withRange(OR, cs);
ok('an OR root is nested, not appended to', m2.logicalOperator === 'and' && m2.conditions.length === 3, m2);
ok('...and the OR survives intact inside its group', m2.conditions[0].type === 'group' && m2.conditions[0].logicalOperator === 'or' && m2.conditions[0].conditions.length === 2, m2.conditions[0]);
ok('no filters at all -> the window alone', withRange(null, cs).conditions.length === 2);
ok('no window -> the filters are returned untouched', withRange(AND, []) === AND);

console.log('\n== one date field for the whole tile, old configs included ==');
ok('the tile-level field is used', resolveTimeField({ dateField: 'field_1', dateFieldUidt: 'Date' }).id === 'field_1');
// The comparison chapter shipped first and stored the field inside itself.
ok('a config saved by the first version still works', resolveTimeField({ comparison: { dateField: 'field_9', dateFieldUidt: 'Date' } }).id === 'field_9');
ok('the tile level WINS over the old location', resolveTimeField({ dateField: 'field_1', dateFieldUidt: 'Date', comparison: { dateField: 'field_9', dateFieldUidt: 'Date' } }).id === 'field_1');
// Half an answer is no answer: an id without its uidt builds no window at all.
ok('an id with no uidt resolves to nothing', resolveTimeField({ dateField: 'field_1' }).id === '');
ok('a uidt with no id resolves to nothing', resolveTimeField({ dateFieldUidt: 'Date' }).uidt === '');
ok('an empty config is not a crash', resolveTimeField(null).id === '' && resolveTimeField(undefined).uidt === '');

console.log('\n== the tile SAYS which windows it compared ==');
ok('a month is named, not numbered', rangeLabel('month', { start: '2026-08-01', end: '2026-09-01' }) === 'Aug 2026', rangeLabel('month', { start: '2026-08-01', end: '2026-09-01' }));
ok('December is not month 0', rangeLabel('month', { start: '2025-12-01', end: '2026-01-01' }) === 'Dec 2025', rangeLabel('month', { start: '2025-12-01', end: '2026-01-01' }));
ok('January is Q1', rangeLabel('quarter', { start: '2026-01-01', end: '2026-04-01' }) === 'Q1 2026', rangeLabel('quarter', { start: '2026-01-01', end: '2026-04-01' }));
ok('October is Q4', rangeLabel('quarter', { start: '2026-10-01', end: '2027-01-01' }) === 'Q4 2026', rangeLabel('quarter', { start: '2026-10-01', end: '2026-01-01' }));
ok('a year is its own label', rangeLabel('year', { start: '2025-01-01', end: '2026-01-01' }) === '2025');
// The label is read off the WINDOW, so it cannot drift from the number beside it.
ok('the label follows the range, not today', rangeLabel('month', previousRange('month', D('2026-01-15'))) === 'Dec 2025');
ok('no range -> no label', rangeLabel('month', null) === '');

console.log('\n== what the difference means ==');
ok('rise when up is good -> good', compare(120, 100, 'up').tone === 'good');
ok('rise when DOWN is good -> bad (costs)', compare(120, 100, 'down').tone === 'bad');
ok('fall when down is good -> good', compare(80, 100, 'down').tone === 'good');
ok('no change is flat, not good', compare(100, 100, 'up').tone === 'flat');
ok('percent is signed and relative', Math.round(compare(120, 100, 'up').pct) === 20, compare(120, 100, 'up'));
ok('percent uses |previous|, so a rise from -50 is a rise', compare(-25, -50, 'up').pct > 0, compare(-25, -50, 'up'));
ok('NO percent against a zero baseline', compare(5, 0, 'up').pct === null, compare(5, 0, 'up'));
ok('...but the absolute difference still stands', compare(5, 0, 'up').abs === 5);
ok('a missing value compares to nothing', compare(5, null, 'up') === null);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
