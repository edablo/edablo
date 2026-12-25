#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_preview_dates.cjs -- T2601 S1: a relative date in the
 * template preview means what it means ON THE SERVER.
 *
 * THE BUG. The preview knew today / yesterday / tomorrow; every other relative
 * date let all rows through, so a tile filtered to "this month" showed 821 where
 * the server counts 434 -- a plausible number with nothing on screen to doubt.
 *
 * HOW THIS TEST KNOWS THE RIGHT ANSWER. It does not carry its own copy of the
 * calendar rules: it asks backend/date_tokens.py (the module the stat tile, the
 * grid and the PDF renderer resolve through) what each operator + token compares
 * against, for a list of "todays" chosen at the borders -- a Monday, a Sunday,
 * the 31st, the last day of a year, the first, a leap day -- and then checks
 * every boundary day against the preview's real matchCondition.
 * Python is needed for that half; without it the test FAILS, it does not skip.
 *
 * Also here: the chart split by a second field and the pivot, which the preview
 * could not draw before, checked on a small table by hand-computed answers.
 */
const path = require('path');
const { execFileSync } = require('child_process');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const REPO = path.join(__dirname, '..', '..');

// A clock the test owns. The resolvers read `new Date()`, so the global is
// replaced BEFORE the modules load and steered per case.
const RealDate = Date;
let FIXED = '2026-12-25';
class FakeDate extends RealDate {
  constructor(...a) {
    if (a.length) super(...a);
    else { const [y, m, d] = FIXED.split('-').map(Number); super(y, m - 1, d, 10, 30, 0); }
  }
  static now() { return new FakeDate().getTime(); }
}
globalThis.Date = FakeDate;

const P = loadModule(path.join(SRC, 'api/previewData.js'));
const U = loadModule(path.join(SRC, 'components/FilterControl/utils.js'));

let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; if (!c || process.env.VERBOSE) console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x)).slice(0, 500)); };

const TODAYS = ['2026-12-25', '2026-12-28' /* Mon */, '2027-01-03' /* Sun */, '2026-08-31', '2026-12-31', '2027-01-01',
  '2028-02-29', '2027-03-31', '2026-03-01', '2027-05-30'];
const OPS = ['date_is', 'date_is_not', 'date_is_within', 'date_is_before', 'date_is_on_or_before', 'date_is_after', 'date_is_on_or_after'];
const TOKENS = [];
for (const o of U.DATE_SUB_OPTIONS) {
  if (o.value === 'exact_date') TOKENS.push('exact_date::2026-12-20');
  else if (o.needsN) TOKENS.push(`${o.value}::1`, `${o.value}::3`, `${o.value}::14`);
  else TOKENS.push(o.value);
}

// ---- the server's reading, from backend/date_tokens.py itself ---------------
const PY = `
import importlib.util, json, sys
from datetime import date
spec = importlib.util.spec_from_file_location("date_tokens", sys.argv[1])
dt = importlib.util.module_from_spec(spec); spec.loader.exec_module(dt)
req = json.load(sys.stdin); out = {}
for today in req["todays"]:
    t = date.fromisoformat(today)
    _real = dt.date
    class _D(_real):
        @classmethod
        def today(cls): return t
    dt.date = _D
    for op in req["ops"]:
        for tok in req["tokens"]:
            out["|".join((today, op, tok))] = dt.date_predicates(op, tok, t)
    dt.date = _real
json.dump(out, sys.stdout)
`;
let SERVER;
try {
  SERVER = JSON.parse(execFileSync('python3', ['-c', PY, path.join(REPO, 'backend', 'date_tokens.py')],
    { input: JSON.stringify({ todays: TODAYS, ops: OPS, tokens: TOKENS }), encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }));
} catch (e) {
  console.log('FAIL  the server date module could not be asked (python3 + backend/date_tokens.py): ' + String(e.message).slice(0, 300));
  process.exit(1);
}

const CMP = { '=': (a, b) => a === b, '!=': (a, b) => a !== b, '<': (a, b) => a < b, '<=': (a, b) => a <= b, '>': (a, b) => a > b, '>=': (a, b) => a >= b };
const serverHit = (pred, day) => {
  const [join, parts] = pred;
  const r = parts.map(([c, d]) => CMP[c](day, d));
  return join === 'OR' ? r.some(Boolean) : r.every(Boolean);
};
const shift = (iso, n) => { const [y, m, d] = iso.split('-').map(Number); const t = new RealDate(RealDate.UTC(y, m - 1, d + n)); return t.toISOString().slice(0, 10); };

const FID = `field_${P.PREVIEW_ID_FLOOR + 1003}`;
const TABLE = { fields: [{ id: FID, title: 'Date', uidt: 'Date' }], rows: [] };

console.log('== every relative date of the panel, against the server ==');
let cases = 0, wrong = [];
for (const today of TODAYS) {
  FIXED = today;
  for (const op of OPS) {
    for (const tok of TOKENS) {
      const pred = SERVER[[today, op, tok].join('|')];
      if (!pred) { wrong.push([today, op, tok, 'server gave no predicate']); continue; }
      const days = new Set([today, shift(today, -400), shift(today, 400)]);
      for (const [, d] of pred[1]) for (const n of [-1, 0, 1]) days.add(shift(d, n));
      for (const day of days) {
        cases++;
        const got = P.matchCondition({ Date: day }, TABLE, { field: FID, operator: op, value: tok });
        if (got !== serverHit(pred, day)) wrong.push([today, op, tok, day, got]);
        // a date WITH a time is compared by its day, as the server slices it
        const gotT = P.matchCondition({ Date: day + 'T23:30:00Z' }, TABLE, { field: FID, operator: op, value: tok });
        if (gotT !== got) wrong.push([today, op, tok, day + 'T23:30', gotT]);
      }
      // an empty cell matches no date operator, "is not" included (SQL NULL)
      if (P.matchCondition({ Date: null }, TABLE, { field: FID, operator: op, value: tok }) !== false) wrong.push([today, op, tok, 'empty cell matched']);
    }
  }
}
ok(`${TOKENS.length} relative dates x ${OPS.length} operators x ${TODAYS.length} days (${cases} comparisons) agree with backend/date_tokens.py`, wrong.length === 0, wrong.slice(0, 6));
ok('the list of relative dates is the panel\'s own and complete', TOKENS.length >= 30 && U.DATE_SUB_OPTIONS.length >= 24, TOKENS.length);

console.log('== the wire forms ==');
FIXED = '2026-12-25';
const m = (row, cond) => P.matchCondition(row, TABLE, { field: FID, ...cond });
// a CALCULATED date is a date too (T2602 found "before today" on one matching nothing)
{
  const CALC = { fields: [{ id: FID, title: 'Date', uidt: 'FormulaDate' }], rows: [] };
  const iso = (d) => d.toISOString().slice(0, 10); const now = new Date();
  const past = iso(new Date(now.getTime() - 9 * 864e5)); const next = iso(new Date(now.getTime() + 9 * 864e5));
  const c = (day) => P.matchCondition({ Date: day }, CALC, { field: FID, operator: 'lower_than', value: iso(now) });
  ok('calculated date: "before today" compares days', c(past) === true && c(next) === false, [c(past), c(next)]);
}
ok('what the grid sends ("is within this month" -> gte + lte days) keeps the same rows as the saved tree',
  ['2026-11-30', '2026-12-01', '2026-12-31', '2027-01-01'].every(day => {
    const wire = JSON.parse(U.toWhereString({ logicalOperator: 'and', conditions: [{ type: 'condition', field: FID, fieldUidt: 'Date', operator: 'date_is_within', value: 'this_month' }] }));
    return P.matchFilter({ Date: day }, TABLE, wire) === m({ Date: day }, { operator: 'date_is_within', value: 'this_month' });
  }));
ok("Baserow's own value form: Europe/Warsaw??this_month", m({ Date: '2026-12-02' }, { type: 'date_is', value: 'Europe/Warsaw??this_month' }) === true
  && m({ Date: '2026-11-30' }, { type: 'date_is', value: 'Europe/Warsaw??this_month' }) === false);
ok("...with an argument: ?30?nr_days_ago, is on or after", m({ Date: '2026-11-25' }, { type: 'date_is_on_or_after', value: 'Europe/Warsaw?30?nr_days_ago' }) === true
  && m({ Date: '2026-11-24' }, { type: 'date_is_on_or_after', value: 'Europe/Warsaw?30?nr_days_ago' }) === false);
ok("...and Baserow's operator names: date_before_or_equal", m({ Date: '2026-12-25' }, { type: 'date_before_or_equal', value: '??today' }) === true
  && m({ Date: '2026-12-26' }, { type: 'date_before_or_equal', value: '??today' }) === false);
ok('a plain comparison with a relative date resolves it (gte this_week = from Monday)', m({ Date: '2026-12-21' }, { type: 'gte', value: 'this_week' }) === true
  && m({ Date: '2026-12-20' }, { type: 'gte', value: 'this_week' }) === false);
ok('day of month', m({ Date: '2026-03-25' }, { operator: 'day_of_month_is', value: '25' }) === true && m({ Date: '2026-03-24' }, { operator: 'day_of_month_is', value: '25' }) === false);
ok('a date operator with no value yet means today, as on the server', m({ Date: '2026-12-25' }, { operator: 'date_is', value: '' }) === true && m({ Date: '2026-12-24' }, { operator: 'date_is', value: '' }) === false);

console.log('== a date the preview cannot read is never a number ==');
const throws = (cond) => { try { m({ Date: '2026-12-02' }, cond); return false; } catch (e) { return e.uncountable === true; } };
ok('an unknown relative date is refused, not let through', throws({ operator: 'date_is', value: 'next_fortnight' }));
ok('...also in the plain comparison form', throws({ type: 'lte', value: 'next_fortnight' }));
ok('...and a day that is not on the calendar', throws({ operator: 'date_is_before', value: 'exact_date::2026-99-99' }));

(async () => {
  const T1 = String(P.PREVIEW_ID_FLOOR + 1);
  const F = (n) => `field_${P.PREVIEW_ID_FLOOR + 1000 + n}`;
  // 60 appointments, one a day from 2026-11-20; statuses and people in a fixed pattern.
  const rows = [];
  for (let i = 0; i < 60; i++) {
    rows.push({ id: i + 1, Id: i + 1, Name: `A${i + 1}`, Day: shift('2026-11-20', i), Status: ['Booked', 'Done', 'Done'][i % 3],
      Who: [{ id: 1 + (i % 2), value: ['Ellen', 'Tom'][i % 2] }], Price: 10 * (1 + (i % 4)) });
  }
  rows.push({ id: 61, Id: 61, Name: 'no day', Day: null, Status: null, Who: [], Price: null });
  P.setPreviewData({ tables: [{ id: T1, fields: [
    { id: F(1), title: 'Name', uidt: 'SingleLineText', primary: true },
    { id: F(2), title: 'Day', uidt: 'Date' },
    { id: F(3), title: 'Status', uidt: 'SingleSelect', options: [{ id: 1, title: 'Booked', color: 'blue' }, { id: 2, title: 'Done', color: 'green' }] },
    { id: F(4), title: 'Who', uidt: 'LinkToAnotherRecord' },
    { id: F(5), title: 'Price', uidt: 'Number' },
  ], rows }] });
  const J = async (r) => (await r).json();
  const post = (p, body) => P.previewRespond(p, { method: 'POST', body: JSON.stringify(body) });
  const tree = (operator, value) => JSON.stringify({ logicalOperator: 'and', conditions: [{ type: 'condition', field: F(2), operator, value }] });
  const count = async (operator, value) => (await J(post('/api/widget-aggregate/batch', { queries: [{ tableId: T1, aggregation: 'count_records', filters: tree(operator, value) }] }))).results[0];

  console.log('== a tile counts what the filter says (today = 2026-12-25) ==');
  ok('rows with a day: 60 of 61', (await count('not_empty', '')).value === 60);
  ok('is within this month: 31, not all 61', (await count('date_is_within', 'this_month')).value === 31, await count('date_is_within', 'this_month'));
  ok('is within the last 14 days: 15', (await count('date_is_within', 'days_ago::14')).value === 15, await count('date_is_within', 'days_ago::14'));
  ok('is next week: 7', (await count('date_is', 'next_week')).value === 7, await count('date_is', 'next_week'));
  ok('is before today: 35', (await count('date_is_before', 'today')).value === 35, await count('date_is_before', 'today'));
  const bad = await count('date_is', 'next_fortnight');
  ok('an unknown relative date: the tile gets an ERROR, not a number', bad.value === undefined && bad.status === 422 && /cannot count/.test(bad.error), bad);
  const badList = await P.previewRespond(`/api/baserow/tables/${T1}/data?limit=0&filters=${encodeURIComponent(tree('date_is', 'next_fortnight'))}`, { method: 'GET' });
  ok('...and the list answers 422 with the reason', badList.status === 422 && /cannot count/.test((await badList.json()).detail), badList.status);
  const badChart = await post(`/api/baserow/tables/${T1}/chart-aggregate`, { filters: tree('date_is', 'next_fortnight'), x: { fieldId: F(3) }, y: { agg: 'count' } });
  ok('...and so does the chart', badChart.status === 422);

  console.log('== chart split by a second field ==');
  let c = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), dateBucket: 'month' }, y: { agg: 'count' }, group: { fieldId: F(3) } }));
  ok('one series per value of the second field, in option order', c.meta.grouped === true && c.series.map(s => s.name).join() === 'Booked,Done', c.series.map(s => s.name));
  ok('months on the axis, in order', c.categories.join() === '2026-11,2026-12,2027-01', c.categories);
  ok('each series counts its own rows', c.series[0].data.join() === '4,10,6' && c.series[1].data.join() === '7,21,12', c.series.map(s => s.data));
  ok('a select series carries its option colour', c.series.every(s => /^#/.test(s.color)), c.series.map(s => s.color));
  c = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(3), sort: 'options', includeEmpty: true }, y: { agg: 'sum', fieldId: F(5) }, group: { fieldId: F(4) } }));
  ok('split by a linked record: the series are the linked names', c.series.map(s => s.name).join() === 'Ellen,Tom,(empty)', c.series.map(s => s.name));
  ok('...sums per cell, 0 where no record is', JSON.stringify(c.series.map(s => s.data)) === JSON.stringify([[200, 400, 0], [300, 600, 0], [0, 0, 0]]), c.series.map(s => s.data));
  ok('"(empty)" joins the axis only when asked', c.categories.join() === 'Booked,Done,(empty)', c.categories);
  c = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), dateBucket: 'week' }, y: { agg: 'count' } }));
  ok('weeks start on Monday (2026-11-20 is a Friday -> 2026-11-16)', c.categories[0] === '2026-11-16' && c.series[0].data[0] === 3, [c.categories[0], c.series[0].data[0]]);
  c = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), dateBucket: 'quarter' }, y: { agg: 'count' }, y2: { agg: 'avg', fieldId: F(5) } }));
  ok('quarters, and a second axis', c.categories.join() === '2026-Q4,2027-Q1' && c.meta.dualAxis === true && c.series[1].axis === 'right', c);
  const dr = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), dateBucket: 'month' }, y: { agg: 'count' }, group: { fieldId: F(3) }, drill: { category: '2026-11', group: 'Booked' } }));
  ok('a click on a segment gets the rows behind it', dr.rowIds.join() === '1,4,7,10', dr);

  console.log('== pivot ==');
  let p = await J(post(`/api/baserow/tables/${T1}/pivot-aggregate`, { rows: { fieldId: F(3), order: 'asc' },
    metrics: [{ key: 'm0', agg: 'count' }, { key: 'm1', agg: 'sum', fieldId: F(5) }, { key: 'm2', agg: 'count', filter: tree('date_is_within', 'this_month') }] }));
  ok('flat: one row per value, a column per metric', p.categories.join() === 'Booked,Done' && p.metrics.length === 3, p);
  ok('...count and sum', p.metrics[0].data.join() === '20,40' && p.metrics[1].data.join() === '500,1000', p.metrics.map(x => x.data));
  ok('...a metric with its own date filter counts only this month', p.metrics[2].data.join() === '10,21', p.metrics[2].data);
  ok('...grand totals', p.totals.join() === '60,1500,31', p.totals);
  p = await J(post(`/api/baserow/tables/${T1}/pivot-aggregate`, { rows: { fieldId: F(2), dateBucket: 'month', order: 'asc', group: { fieldId: F(4) } },
    metrics: [{ key: 'm0', agg: 'count' }] }));
  ok('grouped: a group per linked person with its own months and subtotal', p.meta.grouped === true && p.groups.map(g => g.label).join() === 'Ellen,Tom'
    && p.groups[0].cats.join() === '2026-11,2026-12,2027-01' && p.groups[0].subtotals.join() === '30', p.groups);
  ok('...cells', p.groups[0].metrics[0].data.join() === '6,15,9' && p.groups[1].metrics[0].data.join() === '5,16,9', p.groups.map(g => g.metrics[0].data));

  P.clearPreviewData();
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
