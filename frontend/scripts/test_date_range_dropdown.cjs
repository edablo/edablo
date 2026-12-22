#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_date_range_dropdown.cjs
 * Regression guard for the DATE-RANGE dropdown (T2036).
 * Run: node frontend/scripts/test_date_range_dropdown.cjs   (plain node, no build / no framework)
 *
 * A dropdown with `rangeEndFieldId` answers ONE question -- "does the record's
 * period [start, end] cover the picked day?" -- from ONE picked value, so
 * dropdownsToConditions must emit start <= day AND end >= day. `workdaysOnly`
 * turns a Saturday/Sunday into a pair no row can satisfy. A plain dropdown must
 * come out exactly as before (one condition, the user's own operator).
 * Exit 0 = all pass, 1 = any fail.
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const dropdownsToConditions = requireExport(
  path.join(__dirname, '..', 'src', 'components', 'FilterControl', 'utils.js'), 'dropdownsToConditions');

let pass = 0, fail = 0;
const chk = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; }
  else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};
const pick = (conds) => conds.map(c => [c.field, c.operator, c.value]);

const RANGE = { id: 'd1', fieldId: 'field_10', fieldUidt: 'Date', rangeEndFieldId: 'field_11',
                rangeEndFieldUidt: 'FormulaDate' };
const WORK = Object.assign({}, RANGE, { workdaysOnly: true });

// a plain dropdown is untouched
chk('plain dropdown: one condition, user operator',
  pick(dropdownsToConditions([{ id: 'p', fieldId: 'field_5', fieldUidt: 'Date' }],
    { p: { condition: 'date_is', value: 'exact_date::2026-11-03' } })),
  [['field_5', 'date_is', 'exact_date::2026-11-03']]);

// range: start <= day AND end >= day, whatever operator the popover showed
chk('range: covers the picked day',
  pick(dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: 'exact_date::2026-11-03' } })),
  [['field_10', 'date_is_on_or_before', 'exact_date::2026-11-03'],
   ['field_11', 'date_is_on_or_after', 'exact_date::2026-11-03']]);
chk('range: end field keeps its own type',
  dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: 'exact_date::2026-11-03' } })
    .map(c => c.fieldUidt), ['Date', 'FormulaDate']);
chk('range: condition ids stay unique',
  dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: 'today' } }).map(c => c.id), ['d1', 'd1__end']);

// workdaysOnly: Tue unchanged, Sat/Sun -> before AND after the same day (no row satisfies both)
chk('workdays: Tuesday covers normally',
  pick(dropdownsToConditions([WORK], { d1: { condition: 'date_is', value: 'exact_date::2026-11-03' } })),
  [['field_10', 'date_is_on_or_before', 'exact_date::2026-11-03'],
   ['field_11', 'date_is_on_or_after', 'exact_date::2026-11-03']]);
chk('workdays: Saturday matches nothing',
  pick(dropdownsToConditions([WORK], { d1: { condition: 'date_is', value: 'exact_date::2026-10-31' } })),
  [['field_10', 'date_is_before', 'exact_date::2026-10-31'], ['field_10', 'date_is_after', 'exact_date::2026-10-31']]);
chk('workdays: Sunday matches nothing',
  pick(dropdownsToConditions([WORK], { d1: { condition: 'date_is', value: 'exact_date::2026-11-01' } }))[0][1],
  'date_is_before');

// untouched rules around it: empty value and disabled entries emit nothing
chk('range: no value -> nothing', dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: '' } }), []);
chk('range: disabled -> nothing',
  dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: 'today', disabled: true } }), []);

// T2040: "exact date" picked, day not typed yet. The bare token is NOT a value:
// before this it went out as eq/lte/gte 'exact_date' on a Date column, the
// backend dropped it, and the dashboard listed every order (25 LIVE issues).
chk('T2040: day-less exact_date -> nothing (range)',
  dropdownsToConditions([RANGE], { d1: { condition: 'date_is', value: 'exact_date' } }), []);
chk('T2040: day-less exact_date -> nothing (plain)',
  dropdownsToConditions([{ id: 'p', fieldId: 'field_5', fieldUidt: 'Date' }],
    { p: { condition: 'date_is_on_or_before', value: 'exact_date::' } }), []);
const resolveDateValue = requireExport(
  path.join(__dirname, '..', 'src', 'components', 'FilterControl', 'utils.js'), 'resolveDateValue');
chk('T2040: resolveDateValue(exact_date) is empty, never the raw token', resolveDateValue('exact_date'), '');
chk('T2040: a typed exact date still resolves', resolveDateValue('exact_date::2026-11-03'), '2026-11-03');

// T2036 follow-up: the designer UI writes EXACTLY the keys the runtime above reads.
{
  const fs = require('fs');
  const ui = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'widgetConfig', 'DateRangeDropCfg.jsx'), 'utf8');
  const tab = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'widgetConfig', 'UserFiltersTab.jsx'), 'utf8');
  chk('UI writes rangeEndFieldId + rangeEndFieldUidt from the picked column',
    /rangeEndFieldId: col\.id, rangeEndFieldUidt: col\.uidt/.test(ui), true);
  chk('UI writes workdaysOnly', /workdaysOnly: e\.target\.checked \? true : undefined/.test(ui), true);
  chk('clearing the end field removes all three keys',
    /rangeEndFieldId: undefined, rangeEndFieldUidt: undefined, workdaysOnly: undefined/.test(ui), true);
  chk('offered only for date dropdowns, end != start field',
    /if \(!RANGE_DATE_UIDT\.has\(drop\.fieldUidt/.test(ui) && /c\.id !== drop\.fieldId/.test(ui), true);
  chk('UserFiltersTab mounts it inside each dropdown with the date columns',
    /<DateRangeDropCfg drop=\{drop\} dateCols=\{dateCols\}/.test(tab) && /dateCols=\{dateCols\}\/>/.test(tab), true);
}
console.log(`test_date_range_dropdown: ${pass} pass, ${fail} fail`);
process.exit(fail ? 1 : 0);
