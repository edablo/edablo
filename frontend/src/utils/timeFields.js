// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * utils/timeFields.js -- T2508, moved out of widgets/Scheduler/dayDates.js by T2608 so the
 * calendar's hour grid reads and writes a start and an end the same way. The scheduler
 * still imports it through Scheduler/dayDates.js, which re-exports this file.
 *
 * Start and End may be plain date fields (no time). A plain date is a whole DAY in the
 * viewer's own time zone, and an end date is the LAST day of the block, so 22..24 covers
 * three days. Date.parse would read '2026-12-22' as midnight UTC, i.e. the evening before
 * in America and one o'clock in Warsaw -- hence the explicit local parts below.
 *
 * Everything that reads or writes a block time goes through here; a field with a time
 * behaves exactly as before.
 */
import { DAY_MS, isoAt, startOfDay } from './timeMath';

/** A date field that stores no time. */
export const isDayField = (f) => !!f && f.uidt === 'Date' && !f.date_include_time;

const HALF_DAY = DAY_MS / 2;
// The midnight nearest to `ms`: a day of 23 or 25 hours must not push a date to its neighbour.
const nearestMidnight = (ms) => startOfDay(ms + HALF_DAY);
const pad = (n) => String(n).padStart(2, '0');
const dayText = (ms) => { const d = new Date(ms); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); };

function dayStart(v, plusDays) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v ?? ''));
  return m ? new Date(+m[1], +m[2] - 1, +m[3] + plusDays).getTime() : NaN;
}

export const readStart = (v, f) => (isDayField(f) ? dayStart(v, 0) : Date.parse(v));
/** The moment the block ends: for a plain date the midnight AFTER that day. */
export const readEnd = (v, f) => (isDayField(f) ? dayStart(v, 1) : Date.parse(v));

export const writeStart = (ms, f) => (isDayField(f) ? dayText(nearestMidnight(ms)) : isoAt(ms));
export const writeEnd = (ms, f) => (isDayField(f) ? dayText(nearestMidnight(ms) - 1) : isoAt(ms));

/** How far a drag moves at least: whole days as soon as one of the two fields has no time. */
export const minStepMs = (startF, endF) => (isDayField(startF) || isDayField(endF) ? DAY_MS : 15 * 60 * 1000);
export const snapDelta = (deltaMs, startF, endF) =>
  (minStepMs(startF, endF) === DAY_MS ? Math.round(deltaMs / DAY_MS) * DAY_MS : deltaMs);

/** The times in a block's tooltip; days instead of hours when there are no hours. */
export function blockTimes(b, startF, endF, hhmm) {
  const day = (ms) => new Date(ms).toLocaleDateString();
  const from = isDayField(startF) ? day(b.start) : hhmm(b.start);
  if (isDayField(startF) && !b.hasEnd) return from;
  const to = isDayField(endF) ? day(b.end - 1) : hhmm(b.end);
  return from === to ? from : from + ' \u2013 ' + to;
}
