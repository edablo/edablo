// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/timeGrid.js -- T2608: the rules of the calendar's hour grid (days as
// columns, hours at the side). PURE: no React, no DOM; frontend/scripts/test_calendar_time_grid.cjs
// calls every function here.
//
// The arithmetic is the scheduler's (utils/timeMath.js, utils/timeFields.js) -- reading and
// writing a start and an end, lane packing, wall-clock hours. What is the calendar's own is
// below: which entries stand in the hour grid and which in the all-day strip, where a block
// sits in its day column, and what a drag writes.
//
// One rule runs through all of it: POSITIONS ARE WALL TIME, LENGTHS ARE ELAPSED TIME
// (timeMath.js says why). A block's top is the minute the clock shows; a move keeps the
// clock time and the length; the two only disagree on the two days a year the clock changes.

import { MIN_MS, DAY_MS, startOfDay, atMinute, minuteOfDay, addDays, dayDiff, snapMinutes, packLanes, overlapGroups } from '../../utils/timeMath';
import { isDayField, readStart, readEnd, writeStart, writeEnd } from '../../utils/timeFields';

export const STEP_CHOICES = [5, 10, 15, 30, 60];
export const DEFAULT_STEP = 15;
export const DEFAULT_LENGTH_MIN = 30;
export const HOUR_PX = { S: 40, M: 56, L: 80 };

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const int = (v, fallback) => { const n = parseInt(v, 10); return Number.isFinite(n) ? n : fallback; };

/** The settings as the grid uses them: every value checked, every default in ONE place. */
export function gridSettings(cfg = {}) {
  const first = clamp(int(cfg.dayStart, 8), 0, 23);
  const last = clamp(int(cfg.dayEnd, 18), first + 1, 24);
  const step = STEP_CHOICES.includes(int(cfg.snapMinutes, DEFAULT_STEP)) ? int(cfg.snapMinutes, DEFAULT_STEP) : DEFAULT_STEP;
  return {
    first, last, step,
    hourPx: HOUR_PX[cfg.hourSize] ?? HOUR_PX.M,
    defaultLength: clamp(int(cfg.defaultMinutes, DEFAULT_LENGTH_MIN), step, 24 * 60),
    lengthUnit: ['seconds', 'minutes', 'hours'].includes(cfg.lengthUnit) ? cfg.lengthUnit : 'minutes',
  };
}

// A length field holds a number; what one unit is worth is a setting, except for a
// Duration field, which Baserow always stores in seconds.
const unitMs = (f, unit) => (f?.uidt === 'Duration' ? 1000 : unit === 'hours' ? 60 * MIN_MS : unit === 'seconds' ? 1000 : MIN_MS);

/**
 * One row as an entry of the grid, or null when it has no start.
 *   fields = { startF, endF, lengthF, lengthUnit, defaultLength }   (schema fields; endF OR lengthF OR neither)
 * allDay: the start has no time, or the entry lasts a day or longer -- it stands in the strip.
 * hasEnd: the end is real (a field said so); false = the default length, shown but never written.
 * endDay: that end is a whole DAY (a date field without a time), so it has no hour to drag.
 */
export function readEntry(row, fields) {
  const { startF, endF = null, lengthF = null, lengthUnit = 'minutes', defaultLength = DEFAULT_LENGTH_MIN } = fields || {};
  if (!row || !startF) return null;
  const start = readStart(row[startF.title], startF);
  if (!Number.isFinite(start)) return null;
  const dayOnly = isDayField(startF);
  let end = NaN;
  if (endF) end = readEnd(row[endF.title], endF);
  else if (lengthF) {
    const n = Number(row[lengthF.title]);
    if (row[lengthF.title] != null && row[lengthF.title] !== '' && Number.isFinite(n) && n > 0) end = start + n * unitMs(lengthF, lengthUnit);
  }
  const hasEnd = Number.isFinite(end) && end > start;
  if (!hasEnd) end = dayOnly ? addDays(start, 1) : start + defaultLength * MIN_MS;
  return { id: row.Id ?? row.id, start, end, hasEnd, endDay: hasEnd && isDayField(endF), allDay: dayOnly || end - start >= DAY_MS, row };
}

/**
 * The hours the grid shows: the configured ones, widened to whole hours so that no timed
 * entry of the visible days is cut off. An entry over midnight opens the day to its edge.
 */
export function hourRange(entries, days, first, last) {
  let lo = first * 60, hi = last * 60;
  (days || []).forEach((day) => {
    const d0 = startOfDay(day), d1 = addDays(d0, 1);
    (entries || []).forEach((e) => {
      if (e.allDay || e.end <= d0 || e.start >= d1) return;
      lo = Math.min(lo, e.start < d0 ? 0 : minuteOfDay(e.start));
      hi = Math.max(hi, e.end >= d1 ? 24 * 60 : (minuteOfDay(e.end) || 24 * 60));
    });
  });
  return { first: Math.floor(lo / 60), last: Math.ceil(hi / 60) };
}

/**
 * The timed entries of ONE day, side by side: [{...entry, from, to, lane, lanes, cutTop, cutBottom}].
 * from/to are minutes of that day (an entry over midnight is cut at the day's edge and stands in
 * both days). lane/lanes: the scheduler's packing, per group of entries that touch each other, so
 * each group shares the column width among as many lanes as IT needs.
 */
export function layoutDay(entries, day) {
  const d0 = startOfDay(day), d1 = addDays(d0, 1);
  const segs = (entries || []).filter((e) => !e.allDay && e.end > d0 && e.start < d1).map((e) => {
    const from = e.start < d0 ? 0 : minuteOfDay(e.start);
    const to = e.end >= d1 ? 24 * 60 : minuteOfDay(e.end);
    return { ...e, from, to: Math.max(to, from + 1), cutTop: e.start < d0, cutBottom: e.end > d1 };
  });
  // packed on the WALL minutes: what overlaps on screen is what must stand side by side
  const out = [];
  overlapGroups(segs.map((s) => ({ ...s, _s: s.start, _e: s.end, start: s.from, end: s.to }))).forEach((g) => {
    const { blocks, lanes } = packLanes(g);
    blocks.forEach((b) => { const { _s, _e, ...rest } = b; out.push({ ...rest, start: _s, end: _e, lanes }); });
  });
  return out;
}

/** The all-day entries that touch the visible days: [{...entry, col, span, cutLeft, cutRight, lane}], and how many lanes. */
export function layoutAllDay(entries, days) {
  if (!days?.length) return { items: [], lanes: 0 };
  const firsts = days.map((d) => startOfDay(d));
  const items = [];
  (entries || []).filter((e) => e.allDay).forEach((e) => {
    // the days an entry covers: from the day of its start to the day of its last moment
    const a = startOfDay(e.start), b = startOfDay(e.end - 1);
    const cols = firsts.map((d, i) => (d >= a && d <= b ? i : -1)).filter((i) => i >= 0);
    if (!cols.length) return;
    items.push({ ...e, col: cols[0], span: cols[cols.length - 1] - cols[0] + 1, cutLeft: a < firsts[0], cutRight: b > firsts[firsts.length - 1] });
  });
  const { blocks, lanes } = packLanes(items.map((it) => ({ ...it, _s: it.start, _e: it.end, start: it.col, end: it.col + it.span })));
  return { items: blocks.map(({ _s, _e, ...rest }) => ({ ...rest, start: _s, end: _e })), lanes: items.length ? lanes : 0 };
}

/** Pixels from the top of the hour grid for a minute of the day. */
export const minuteToPx = (minute, firstHour, hourPx) => ((minute - firstHour * 60) / 60) * hourPx;
/** The minute of the day under a y offset, snapped to the step and kept inside the shown hours.
 *  `lowest`: how early it may get; an entry that began the day before starts below zero. */
export function pxToMinute(y, firstHour, lastHour, hourPx, step, lowest = firstHour * 60) {
  return clamp(snapMinutes(firstHour * 60 + (y / hourPx) * 60, step), lowest, lastHour * 60);
}
/** Where an entry STARTS, in minutes of `day`: -120 for one that began at 22:00 the evening before.
 *  A drag is measured from here, not from the top of the part that was grabbed (T2624). */
export const startMinute = (entry, day) => dayDiff(day, entry.start) * 24 * 60 + minuteOfDay(entry.start);

/**
 * MOVE: the entry dropped so that it starts at `minute` on `day`. The clock time is what the
 * user chose; the LENGTH is kept in elapsed time, so a 45-minute visit stays 45 minutes even
 * when it is moved across the change of the clock. An all-day entry moves by whole days only.
 * `minute` may be negative: the entry then starts on the day before. An end that is a whole day
 * follows by days, never by hours.
 */
export function movedEntry(entry, day, minute) {
  const len = entry.end - entry.start;
  if (entry.allDay) {
    const start = addDays(entry.start, dayDiff(entry.start, day));
    return { start, end: addDays(entry.end, dayDiff(entry.start, day)) };
  }
  const start = atMinute(startOfDay(day), minute);
  return { start, end: entry.endDay ? addDays(entry.end, dayDiff(entry.start, start)) : start + len };
}

/** RESIZE: the lower edge pulled to `minute` on `day`, the day of the part whose edge was
 *  grabbed (an entry over midnight ends on its second day); never shorter than one step. */
export function resizedEntry(entry, day, minute, step) {
  const end = Math.max(atMinute(startOfDay(day), minute), entry.start + step * MIN_MS);
  return { start: entry.start, end };
}

/** CREATE: a drag from one minute to another on `day`, in either direction; a click is one default length. */
export function createdRange(day, minuteA, minuteB, step, defaultLength) {
  const d0 = startOfDay(day);
  const lo = Math.min(minuteA, minuteB), hi = Math.max(minuteA, minuteB);
  const to = hi - lo < step ? lo + Math.max(step, defaultLength) : hi;
  return { start: atMinute(d0, lo), end: atMinute(d0, Math.min(to, 24 * 60)) };
}

/**
 * What a new start and end are WRITTEN as: { [field title]: value }. The start always; the
 * end through the end field, or as a length in the unit of the length field; with neither
 * field only the start (the length shown was a default, there is nowhere to keep it).
 * `only` = 'end' writes the end side alone (a resize must not touch the start).
 * A date field without a time gets the day the range STANDS on. writeStart/writeEnd round to
 * the nearest midnight, which is right for the scheduler's whole days and wrong for an hour:
 * 15:00 became the next day, an end at 09:30 the day before (T2624).
 */
export function writePatch(range, fields, only = null) {
  const { startF, endF = null, lengthF = null, lengthUnit = 'minutes' } = fields || {};
  const out = {};
  if (only !== 'end') out[startF.title] = writeStart(isDayField(startF) ? startOfDay(range.start) : range.start, startF);
  if (endF) out[endF.title] = writeEnd(isDayField(endF) ? addDays(startOfDay(range.end - 1), 1) : range.end, endF);
  else if (lengthF && only !== 'start') {
    const n = (range.end - range.start) / unitMs(lengthF, lengthUnit);
    out[lengthF.title] = Math.round(n * 100) / 100;
  }
  return out;
}

/**
 * May this viewer change the time of entries by dragging -- and why not. The reasons are
 * separate so the grid can say which one applies; the server judges every write anyway.
 *   move:   the start (and an end field, which moves with it) must be writable
 *   resize: an end or a length field must exist and be writable, and hold an hour (not a whole day)
 */
const COMPUTED = ['Formula', 'FormulaDate', 'CreatedTime', 'LastModifiedTime', 'Lookup', 'Rollup', 'Count', 'AutoNumber'];
export function dragRights({ allowDragEdit = true, startF, endF = null, lengthF = null, canEdit = () => true } = {}) {
  const writable = (f) => !!f && !COMPUTED.includes(f.uidt) && !f.read_only && canEdit(f);
  if (allowDragEdit === false || !startF) return { move: false, resize: false, create: false };
  const start = writable(startF), end = endF ? writable(endF) : lengthF ? writable(lengthF) : false;
  // an end FIELD has to follow a move; a length does not change when the start moves
  const move = start && (!endF || end);
  return { move, resize: end && !isDayField(endF), create: start && (!(endF || lengthF) || end) };
}

/** The label of a time span for the drag badge and the block: "09:00 – 09:45". */
export function spanLabel(start, end, hhmm) { return hhmm(start) + ' \u2013 ' + hhmm(end); }
