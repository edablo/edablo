// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/sparkline.js — T1527 "sparkline": which buckets, over which
// window. Pure; the fetch and the drawing live next door.
//
// the maintainer, chat, 2026-09-12, chose the two open fields the ticket named (zakres i
// gestosc): the range is "12 ostatnich, za okresem porownania" and the shape is
// "Linia". REJECTED for the range: a fixed 12 months regardless of the
// comparison (a tile comparing quarters would carry a monthly line underneath --
// two units, one tile), and a "how many periods" input (more control, one more
// field). REJECTED for the shape: a filled area, which at the ~28px a tile can
// spare turns into a block, and bars, which read single periods well and a trend
// badly. So a sparkline that does NOT follow the comparison's period is a bug
// here, not a simplification.
import { periodRange } from './comparePeriod';

export const SPARK_COUNT = 12;

/** The chart-aggregate date bucket for a comparison period. They are the same
 *  word for month and year; "quarter" exists as a bucket only since T1527 added
 *  it to dim_sql, which is what lets this be a lookup instead of a fold. */
export function bucketFor(period) {
  return period === 'year' ? 'year' : period === 'quarter' ? 'quarter' : 'month';
}

/** [start, end) covering the last `count` periods INCLUDING the current one.
 *  Built by stepping back one period at a time from the current window rather
 *  than by subtracting months: 12 months back from the 31st is the same trap
 *  previousRange() exists to avoid, and quarters make it worse. */
export function sparkWindow(period, count = SPARK_COUNT, ref = new Date()) {
  const cur = periodRange(period, ref);
  let start = cur.start;
  for (let i = 1; i < count; i++) {
    const dayBefore = new Date(new Date(start + 'T00:00:00Z').getTime() - 86400000);
    start = periodRange(period, dayBefore).start;
  }
  return { start, end: cur.end };
}

/** The categories chart-aggregate will return, in order, for that window --
 *  every bucket, including the ones with no rows.
 *
 *  Needed because the endpoint answers with the buckets it FOUND. A month with
 *  no rows is simply absent, so a line drawn straight from its categories joins
 *  August to November as if nothing happened in between: the gap becomes a slope,
 *  which is a shape the data never had. The series is re-keyed onto this axis so
 *  an empty bucket stays empty. */
export function sparkAxis(period, count = SPARK_COUNT, ref = new Date()) {
  const out = [];
  let win = periodRange(period, ref);
  for (let i = 0; i < count; i++) {
    out.unshift(bucketKey(period, win.start));
    const dayBefore = new Date(new Date(win.start + 'T00:00:00Z').getTime() - 86400000);
    win = periodRange(period, dayBefore);
  }
  return out;
}

/** The label chart-aggregate produces for the bucket starting on `isoStart`.
 *  Mirrors _DATE_FMT in backend/dim_sql.py -- 'YYYY-MM', 'YYYY-Qn', 'YYYY'. */
export function bucketKey(period, isoStart) {
  const [y, m] = isoStart.split('-').map(Number);
  if (period === 'year')    return String(y);
  if (period === 'quarter') return `${y}-Q${Math.floor((m - 1) / 3) + 1}`;
  return `${y}-${String(m).padStart(2, '0')}`;
}

/** Re-key a chart-aggregate answer onto the full axis.
 *  A bucket the endpoint did not mention becomes null, NOT zero: "no rows that
 *  month" and "the total that month was zero" are different facts, and only one
 *  of them should draw a point on the floor. */
export function alignSeries(axis, categories, values) {
  const by = new Map();
  (categories || []).forEach((c, i) => { by.set(String(c), (values || [])[i]); });
  return axis.map(k => {
    const v = by.get(k);
    return (v === undefined || v === null || v === '') ? null : Number(v);
  });
}

/** The chart-aggregate summary for a StatTile aggregation, or '' when the chart
 *  cannot express it.
 *
 *  '' IS THE IMPORTANT RETURN. The tile's vocabulary is wider than the chart's:
 *  percent_filled, std_dev, range and the date_range_* family have no equivalent,
 *  and the tempting fallback -- "draw a count instead" -- is the one failure on
 *  this whole chapter that looks completely normal. A tile titled "Percent
 *  filled" would carry a line of ROW COUNTS: right shape, right colour, right
 *  place, measuring something else entirely, and nothing on screen to say so.
 *  So an unsupported summary draws NO line, and the chapter says why instead.
 *  Mirrors _ALL_AGGS in backend/router_chart.py. */
const _DIRECT = new Set(['sum', 'avg', 'median', 'min', 'max']);
export function sparkAggFor(aggregation) {
  const a = String(aggregation || '').toLowerCase();
  if (_DIRECT.has(a)) return a;
  if (a === 'count_records') return 'count';
  if (a === 'count_unique')  return 'distinct';
  return '';
}
