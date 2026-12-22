// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/comparePeriod.js — T1527 "comparison": which window is the
// PREVIOUS one, and what the difference means.
//
// Pure on purpose. The second aggregate request is the part that needs a browser
// and real dated rows to believe; everything decidable without them lives here so
// it can be guarded now rather than asserted later.
//
// the maintainer confirmed the chapter shape on 2026-09-12: "previous period" is a FIELD
// INSIDE `comparison`, and the choice of which direction counts as good sits
// right next to it -- because it is one decision ("what am I comparing with, and
// what does a rise mean"), not two.

const pad = (n) => String(n).padStart(2, '0');
const iso = (d) => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;

export const PERIODS = ['month', 'quarter', 'year'];

/** [start, end) for the period CONTAINING `ref`, as ISO dates.
 *  Half-open on purpose: a closed upper bound has to name the last day, which
 *  differs by month and by leap year, and every such calculation is a place to
 *  be wrong by one day twice a year. */
export function periodRange(period, ref = new Date()) {
  const y = ref.getUTCFullYear(), m = ref.getUTCMonth();
  if (period === 'year')    return { start: iso(new Date(Date.UTC(y, 0, 1))),        end: iso(new Date(Date.UTC(y + 1, 0, 1))) };
  if (period === 'quarter') { const q = Math.floor(m / 3) * 3;
                              return { start: iso(new Date(Date.UTC(y, q, 1))),      end: iso(new Date(Date.UTC(y, q + 3, 1))) }; }
  return { start: iso(new Date(Date.UTC(y, m, 1))), end: iso(new Date(Date.UTC(y, m + 1, 1))) };
}

/** The window immediately BEFORE the one containing `ref`. Derived by stepping
 *  the reference date back into the previous period rather than by subtracting
 *  days: "a month earlier" is not a fixed number of days, and 31 January minus
 *  one month is the classic way to land on 3 March. */
export function previousRange(period, ref = new Date()) {
  const cur = periodRange(period, ref);
  const startOfCur = new Date(cur.start + 'T00:00:00Z');
  const dayBefore = new Date(startOfCur.getTime() - 86400000);
  const prev = periodRange(period, dayBefore);
  return prev;
}

/** The two filter CONDITIONS that bound `fieldId` to [start, end), in the
 *  FilterControl vocabulary the rest of the panel already speaks.
 *
 *  Deliberately NOT the backend envelope, though that is what the SQL engine
 *  consumes. The aggregate endpoint takes the window TWICE -- `where` (compiled
 *  to SQL) and `filters` (the raw object the Python post-filter reads when the
 *  SQL path is unavailable) -- and honours whichever it can. Emitting the
 *  backend form would fill only the first, so on any request that fell back the
 *  date bound would vanish while the tile's own filters survived: a "previous
 *  period" number computed over ALL time, arriving with no error and looking
 *  entirely plausible. Built at this level, ONE source feeds both, because
 *  `where` is derived from these same conditions by toWhereString().
 *
 *  `exact_date::` is what keeps the window still. The relative tokens
 *  ("today", "this_month") re-resolve on every request, which is right for a
 *  filter a human set and wrong for the fixed half-open window of a comparison.
 *
 *  Returns [] without `fieldUidt`, and that refusal is the point: the date
 *  operators are only recognised as dates when the field's type says so
 *  (getFieldKind). Without it the same condition resolves one way through SQL
 *  and another through Python -- so no comparison beats a disagreeing one. */
export function rangeConditions(fieldId, range, fieldUidt) {
  if (!fieldId || !fieldUidt || !range?.start || !range?.end) return [];
  const f = String(fieldId).startsWith('field_') ? String(fieldId) : `field_${fieldId}`;
  const cond = (operator, value) => ({
    id: `cmp_${operator}_${value}`, type: 'condition',
    field: f, fieldUidt, operator, value: `exact_date::${value}`,
  });
  return [
    cond('date_is_on_or_after', range.start),   // >= start
    cond('date_is_before',      range.end),     // <  end
  ];
}

/** The tile's own filters AND the window -- never merely concatenated.
 *  A root set to `or` makes appending a silent widening: "A or B" plus the
 *  range reads as "A or B or in-window", which matches rows outside the window
 *  entirely. An `or` root is therefore nested into a group of its own first, so
 *  the window is ANDed with the whole of it rather than added as one more
 *  alternative. */
export function withRange(filters, conditions) {
  if (!conditions || !conditions.length) return filters;
  const existing = filters?.conditions || [];
  if (!existing.length) return { logicalOperator: 'and', conditions: [...conditions] };
  const base = (filters.logicalOperator || 'and') === 'or'
    ? [{ id: 'cmp_scope', type: 'group', logicalOperator: 'or', conditions: existing }]
    : existing;
  return { logicalOperator: 'and', conditions: [...base, ...conditions] };
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** A human name for a window, read from the window itself rather than from the
 *  period token plus today's date. The tile has to SAY which months it compared:
 *  a bare "vs previous month" leaves the reader to work out whether a tile drawn
 *  on the 1st means this month (nearly empty) or the last complete one, and that
 *  is exactly the doubt a comparison exists to remove. */
export function rangeLabel(period, range) {
  if (!range?.start) return '';
  const [y, m] = range.start.split('-').map(Number);
  if (period === 'year')    return String(y);
  if (period === 'quarter') return `Q${Math.floor((m - 1) / 3) + 1} ${y}`;
  return `${MONTHS[m - 1]} ${y}`;
}

/** What changed, and whether that is good news.
 *  `goodDirection` is 'up' or 'down' -- the designer's call, because the code
 *  cannot know it: a fall in costs is good and a fall in revenue is not, and
 *  guessing from the field name would be wrong quietly. */
export function compare(current, previous, goodDirection = 'up') {
  // null / undefined / '' are NOT zero. Number(null) is 0 and finite, so the
  // obvious guard lets "no value yet" through as a real baseline: the tile would
  // show a confident rise against a number that never arrived. Caught by the
  // test, not by reading -- the coercion is invisible at the call site.
  const missing = (v) => v === null || v === undefined || v === '';
  if (missing(current) || missing(previous)) return null;
  const c = Number(current), p = Number(previous);
  if (!Number.isFinite(c) || !Number.isFinite(p)) return null;
  const abs = c - p;
  // No percentage against a zero baseline: "+100%" from nothing is arithmetic,
  // not information, and reads as a real rate. The absolute difference still is.
  const pct = p === 0 ? null : (abs / Math.abs(p)) * 100;
  const dir = abs > 0 ? 'up' : abs < 0 ? 'down' : 'flat';
  const tone = dir === 'flat' ? 'flat' : (dir === goodDirection ? 'good' : 'bad');
  return { abs, pct, dir, tone };
}
