#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_date_tokens.cjs
 * Regression guard for the date_sub token resolvers (T884).
 * Run: node frontend/scripts/test_date_tokens.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL resolvers from components/FilterControl/utils.js (pure, no
 * imports) and pins the contract every date filter depends on:
 *   POINT tokens  (today / yesterday / one_*_ago / <unit>_ago::N / exact_date)
 *                 -> start === end, a single day
 *   PERIOD tokens (last|this|next week/month/year) -> the FULL calendar span
 *   "is within"   -> duration tokens reach to/from today; period tokens keep
 *                    their period (resolveWithinRange delegates to the range)
 *   COVERAGE      -> every entry in DATE_SUB_OPTIONS resolves to real ISO dates
 *
 * Why this file exists: `one_month_ago` is a single DAY (today minus a month),
 * NOT the previous calendar month -- a distinction with no test until T884, and
 * one that reads as "the filter is broken" when a user picks it meaning "last
 * month". The last_* trio is the period version. Both are pinned below so a
 * future edit cannot quietly collapse one into the other.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// T1654: the module family -- see the note in test_condition_eval_coverage.cjs.
const _fcDir = path.join(SRC, 'components/FilterControl');
const src = fs.readdirSync(_fcDir).filter(f => f.endsWith('.js')).sort()
  .map(f => fs.readFileSync(path.join(_fcDir, f), 'utf8')).join(String.fromCharCode(10))
  // T1654: a RE-EXPORT (`export { X } from './y';`) is not an export DECLARATION.
  // Stripping the leading `export ` leaves `{ X } from './y';`, a syntax error --
  // so the harness died on a seam that changed no behaviour. Drop the whole line:
  // the symbol arrives from the sibling file, which this now reads.
  .replace(/^export\s*\{[^}]*\}\s*from\s*'[^']*';?\s*$/gm, '')
  // T2275: same reasoning for an IMPORT from a sibling (`import { X } from './y';`):
  // the sibling is concatenated above, so the line is dropped, trailing comment and all.
  .replace(/^import\s*\{[^}]*\}\s*from\s*'\.\/[^']*';?.*$/gm, '')
  .replace(/^export /gm, '');
const { DATE_SUB_OPTIONS, resolveDateValue, resolveDateRange, resolveWithinRange } =
  new Function(src + '\n; return { DATE_SUB_OPTIONS, resolveDateValue, resolveDateRange, resolveWithinRange };')();

let pass = 0, fail = 0;
const chk = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; }
  else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};

// The resolvers read `new Date()`, so freeze it to make every case deterministic.
const RealDate = Date;
const freeze = (iso) => {
  const fixed = new RealDate(iso + 'T12:00:00');
  globalThis.Date = class extends RealDate {
    constructor(...a) { if (a.length === 0) super(fixed.getTime()); else super(...a); }
    static now() { return fixed.getTime(); }
  };
};
const thaw = () => { globalThis.Date = RealDate; };

// ── Thu 2026-08-06 (ISO week starts Mon 2026-08-03) ──────────────────
freeze('2026-08-06');
chk('last_month = the whole previous calendar month', resolveDateRange('last_month'), ['2026-07-01', '2026-07-31']);
chk('last_month point resolves to its first day', resolveDateValue('last_month'), '2026-07-01');
chk('within last_month keeps the period', resolveWithinRange('last_month'), ['2026-07-01', '2026-07-31']);
chk('last_week = the previous Mon..Sun', resolveDateRange('last_week'), ['2026-07-27', '2026-08-02']);
chk('last_year = the whole previous year', resolveDateRange('last_year'), ['2025-01-01', '2025-12-31']);
// The distinction that motivated T884 -- do not let these collapse into each other.
chk('one_month_ago stays a SINGLE day', resolveDateRange('one_month_ago'), ['2026-07-06', '2026-07-06']);
chk('within one_month_ago stays a rolling window', resolveWithinRange('one_month_ago'), ['2026-07-06', '2026-08-06']);
chk('one_week_ago stays a SINGLE day', resolveDateRange('one_week_ago'), ['2026-07-30', '2026-07-30']);
// Unchanged neighbours (guard against a period edit spilling sideways).
chk('this_month unchanged', resolveDateRange('this_month'), ['2026-08-01', '2026-08-31']);
chk('this_week unchanged', resolveDateRange('this_week'), ['2026-08-03', '2026-08-09']);
chk('next_year unchanged', resolveDateRange('next_year'), ['2027-01-01', '2027-12-31']);
chk('today is a point', resolveDateRange('today'), ['2026-08-06', '2026-08-06']);
chk('exact_date is a point', resolveDateRange('exact_date::2026-03-09'), ['2026-03-09', '2026-03-09']);
chk('within days_ago::14 reaches to today', resolveWithinRange('days_ago::14'), ['2026-07-23', '2026-08-06']);
chk('within months_from_now::3 reaches from today', resolveWithinRange('months_from_now::3'), ['2026-08-06', '2026-11-06']);

// Coverage: a token offered in the picker but forgotten in the resolvers would
// echo back as its own name and reach SQL as garbage. Every option must produce
// real ISO dates.
const ISO = /^\d{4}-\d{2}-\d{2}$/;
for (const o of DATE_SUB_OPTIONS) {
  const v = o.needsN ? o.value + '::2' : (o.isExact ? o.value + '::2026-03-09' : o.value);
  const [s, e] = resolveDateRange(v);
  chk('coverage: ' + o.value + ' resolves to ISO dates', [ISO.test(s), ISO.test(e), s <= e], [true, true, true]);
  const [ws, we] = resolveWithinRange(v);
  chk('coverage: within ' + o.value + ' resolves to ISO dates', [ISO.test(ws), ISO.test(we), ws <= we], [true, true, true]);
}
thaw();

// ── Mon 2026-08-31: month arithmetic must not overflow ───────────────
// setMonth(+1) on the 31st lands on the 31st of a 30-day month and rolls over
// into the month AFTER it, so month shifts always start from the 1st.
freeze('2026-08-31');
chk('next_month on the 31st is September, not October', resolveDateRange('next_month'), ['2026-09-01', '2026-09-30']);
chk('last_month on the 31st is July', resolveDateRange('last_month'), ['2026-07-01', '2026-07-31']);
thaw();

freeze('2026-03-31');
chk('last_month on the 31st of March is February', resolveDateRange('last_month'), ['2026-02-01', '2026-02-28']);
thaw();

// ── Year boundaries ──────────────────────────────────────────────────
freeze('2026-01-15');
chk('last_month in January is the previous December', resolveDateRange('last_month'), ['2025-12-01', '2025-12-31']);
chk('last_year in January', resolveDateRange('last_year'), ['2025-01-01', '2025-12-31']);
thaw();

freeze('2026-01-02');   // Friday; this week started Mon 2025-12-29
chk('last_week crossing into the previous year', resolveDateRange('last_week'), ['2025-12-22', '2025-12-28']);
thaw();

// ── T886: the picker label must carry the point-vs-period distinction ─
// `one month ago` and `last month` sit next to each other and mean different
// things; the suffix is what tells them apart at a glance, so it is part of the
// contract, not decoration.
const POINT_MARK = '(that day)';
for (const o of DATE_SUB_OPTIONS) {
  if (/^one_(week|month|year)_ago$/.test(o.value))
    chk('label marks ' + o.value + ' as a single day', o.label.includes(POINT_MARK), true);
  if (/^(last|this|next)_(week|month|year)$/.test(o.value))
    chk('label leaves the period ' + o.value + ' unmarked', o.label.includes(POINT_MARK), false);
}

if (fail) { console.error('\ntest_date_tokens: ' + fail + ' FAILED, ' + pass + ' passed'); process.exit(1); }
console.log('test_date_tokens: ' + pass + ' passed');
