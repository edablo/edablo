// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/spans.js
// T1804 S2. Which DAYS does one event occupy, and where in its own run does a
// given day sit.
//
// Stage 1 changed only what the calendar ASKS THE SERVER FOR: `overlapWhere`
// returns rows whose [start, end] crosses the window, where before `windowWhere`
// returned rows whose single date fell inside it. Those extra rows then landed
// in `byDay` under their START key alone -- so a row that begins on the 3rd and
// ends on the 7th was fetched, and drawn once, on the 3rd. This module is the
// arithmetic that puts it on the 4th, 5th, 6th and 7th as well.
//
// PURE ON PURPOSE. Everything here takes raw field values and returns keys; no
// React, no schema, no row shape. That is what lets test_calendar_spans.cjs pull
// the real functions out of this file rather than re-implementing them next to
// the assertions -- the failure mode T794 recorded for the fetch-field list, and
// the reason that list is a module too.
//
// THE POINT CASE IS THE COMMON CASE AND STAYS EXACT. No calendar has an end
// field configured today (T1804's measurement: the only writer of `endDateField`
// was a panel unreachable from the registry). With no end value, spanKeys()
// returns the single start key -- the same one-element bucket byDay built before
// this file existed -- so every calendar in every tenant groups exactly as it
// did. The multi-day branch is reachable only once a later stage adds the
// control that sets an end field.
import { dayKey, ymd, shiftDays } from './constants';

// A bad end value (a typo'd year, a paste) must not turn one row into a walk of
// ten thousand cells. The grid never shows more than a year at once, so a run
// longer than this cannot be drawn anyway -- it is clipped, not honoured.
// Reachable only when no clamp is given; the grid always gives one.
export const MAX_SPAN_DAYS = 400;

const keyToDate = (k) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(k || '');
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
};

/**
 * Day keys this event occupies, in ascending order.
 *
 * @param startRaw  raw value of the date field (any shape dayKey() accepts)
 * @param endRaw    raw value of the end field, or null/undefined when none is
 *                  configured -- the case every calendar is in today
 * @param clampFrom first day key the caller can draw (inclusive), or null
 * @param clampTo   last  day key the caller can draw (inclusive), or null
 *
 * Returns [] when the start is unreadable -- the row is skipped, exactly as
 * before. Returns [startKey] whenever there is no usable end, INCLUDING an end
 * that lands before the start: a reversed pair is bad data, and drawing the
 * event on its start day is what the calendar did with it yesterday. Dropping
 * the row instead would make a data-entry slip look like a deleted record.
 */
export function spanKeys(startRaw, endRaw, clampFrom = null, clampTo = null) {
  const sK = dayKey(startRaw);
  if (!sK) return [];
  const eK = dayKey(endRaw);
  if (!eK || eK <= sK) return [sK];

  // Clamp to what the caller can actually paint. An event running across three
  // months is fetched whole (the window pads 92 days on each side) but only the
  // visible slice is ever read out of byDay, so walking the rest is work whose
  // result nothing reads.
  const from = clampFrom && clampFrom > sK ? clampFrom : sK;
  const to   = clampTo   && clampTo   < eK ? clampTo   : eK;
  if (from > to) return [];

  const out = [];
  let d = keyToDate(from);
  if (!d) return [sK];
  for (let i = 0; i < MAX_SPAN_DAYS; i++) {
    const k = ymd(d);
    if (k > to) break;
    out.push(k);
    d = shiftDays(d, 1);
  }
  return out;
}

/**
 * The day key `n` days after `key` (negative moves back). Returns null when the
 * key is unreadable, so a caller cannot silently turn a bad value into today.
 *
 * Lives here rather than in the drag hook because moving a RUN means shifting
 * two dates by the same number of days, and "the same number of days" is span
 * arithmetic -- the hook would otherwise grow a second, private copy of the date
 * walking this module already owns.
 */
export function shiftKey(key, n) {
  const d = keyToDate(key);
  if (!d) return null;
  return ymd(shiftDays(d, n));
}

/**
 * Whole days from `fromKey` to `toKey` (negative when `toKey` is earlier).
 * Returns null when either key is unreadable.
 *
 * Computed by WALKING rather than by subtracting timestamps. MEASURED in
 * Europe/Warsaw, not assumed: the spring-forward day is 23 hours long, so
 * `Math.floor((b - a) / 86_400_000)` reports 2026-03-29 -> 2026-03-30 as ZERO
 * days -- a drag across that night would write no move at all, on one night a
 * year, in half the world's timezones. `Math.round` happens to survive that
 * case, and saying so is the honest version: walking is chosen because it reuses
 * this module's own shiftDays and cannot drift for any pair, not because
 * rounding is broken. The walk is bounded by the same cap as a span, so a
 * nonsense pair cannot spin.
 */
export function daysBetween(fromKey, toKey) {
  if (!keyToDate(fromKey) || !keyToDate(toKey)) return null;
  if (fromKey === toKey) return 0;
  const back = toKey < fromKey;
  const [a, b] = back ? [toKey, fromKey] : [fromKey, toKey];
  let d = keyToDate(a);
  for (let i = 1; i <= MAX_SPAN_DAYS; i++) {
    d = shiftDays(d, 1);
    if (ymd(d) === b) return back ? -i : i;
  }
  return null;
}

/**
 * T1804 S4. Where an edge being dragged is allowed to land.
 *
 * @param edge      'start' or 'end' -- which edge the pointer is holding
 * @param targetKey the day it was dropped on
 * @param startK    the run's current start day key
 * @param endK      the run's current end day key (pass startK when there is none)
 *
 * CLAMPED, NOT REFUSED, and not swapped either. Pulling the start past the end
 * gives a ONE-DAY event; so does pulling the end before the start. Refusing would
 * snap the edge back with no explanation. Swapping the two ends would move the
 * edge the user is NOT holding, which is the worst of the three: the gesture said
 * "this end goes here" and the other end moved.
 *
 * Returns null when the inputs are unreadable, which the caller treats as "do
 * not write" -- a resize that cannot be computed must not fall back to today.
 */
export function clampEdge(edge, targetKey, startK, endK) {
  if (!keyToDate(targetKey) || !keyToDate(startK)) return null;
  const end = keyToDate(endK) ? endK : startK;
  if (edge === 'start') return targetKey > end ? end : targetKey;
  if (edge === 'end') return targetKey < startK ? startK : targetKey;
  return null;
}

/**
 * Where `key` sits inside this event's own run -- NOT inside the visible grid.
 *
 * `first`/`last` are the real edges of the event, so a run that starts before
 * the grid begins reports first:false on the grid's first column and the chip
 * there draws as a continuation, which is what it is. Reading the edges off the
 * clamped list instead would round every run off at the month boundary and tell
 * the user an event ends where the page happens to stop.
 *
 * A point event (no end, or an end at or before the start) is first AND last,
 * which is how a chip with no span has always painted.
 */
export function spanSeg(startRaw, endRaw, key) {
  const sK = dayKey(startRaw);
  const eK = dayKey(endRaw);
  if (!sK || !eK || eK <= sK) return { multi: false, first: true, last: true };
  return { multi: true, first: key === sK, last: key === eK };
}
