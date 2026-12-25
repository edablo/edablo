// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/timeMath.js -- T2608: the time arithmetic the scheduler and the calendar share.
//
// It lived in widgets/Scheduler/schedulerMath.js (T1307) until the calendar got hours of
// its own; schedulerMath now imports it from here, so there is one copy. DEPENDENCY-FREE
// (no React, no imports): a node harness loads it as it is.
//
// TWO KINDS OF TIME, and which one a function uses is its whole meaning:
//   ELAPSED  -- milliseconds on the epoch axis. A visit of 45 minutes is 45 * MIN_MS
//               wherever it stands. Lengths and overlaps are elapsed.
//   WALL     -- what the viewer's clock shows. "09:00 on Tuesday" is wall time, and on
//               the two days a year the clock changes it is NOT midnight + 9 hours.
//               Positions in a day and moves between days are wall time.
// `atMinute` is the one bridge from wall to elapsed; everything that says "hour of the day"
// goes through it.

export const MIN_MS = 60 * 1000;
export const HOUR_MS = 60 * MIN_MS;
export const DAY_MS = 24 * HOUR_MS;

// Local midnight of a moment (the viewer's clock).
export function startOfDay(ms) { const d = new Date(ms); d.setHours(0, 0, 0, 0); return d.getTime(); }
export function startOfWeek(ms) { const d = new Date(startOfDay(ms)); const dow = (d.getDay() + 6) % 7; d.setDate(d.getDate() - dow); return d.getTime(); }
export function startOfMonth(ms) { const d = new Date(startOfDay(ms)); d.setDate(1); return d.getTime(); }

// WALL: the moment the clock shows `minutes` after midnight on the day of `dayMs`.
// Built from calendar parts, never midnight + minutes * MIN_MS: on a 23-hour day that sum
// is one hour late for every time after the change, on a 25-hour day one hour early.
export function atMinute(dayMs, minutes) {
  const d = new Date(dayMs);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate(), 0, minutes, 0, 0).getTime();
}
export function atHour(dayMs, hours) { return atMinute(dayMs, Math.round(hours * 60)); }

// WALL: minutes after midnight the clock shows at `ms` (0..1439).
export function minuteOfDay(ms) { const d = new Date(ms); return d.getHours() * 60 + d.getMinutes(); }

// WALL: the same clock time `days` days later (or earlier). 09:00 stays 09:00 across a
// change of the clock, which a sum of DAY_MS does not give.
export function addDays(ms, days) {
  const d = new Date(ms);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days, d.getHours(), d.getMinutes(), d.getSeconds(), d.getMilliseconds()).getTime();
}

// Whole days from the day of `a` to the day of `b` (negative when b is earlier).
// Rounded: the two midnights are 23 or 25 hours apart in the weeks the clock changes.
export function dayDiff(a, b) { return Math.round((startOfDay(b) - startOfDay(a)) / DAY_MS); }

// ELAPSED: round to a multiple of `unitMs`.
export function snapTo(ms, unitMs) { return unitMs > 0 ? Math.round(ms / unitMs) * unitMs : ms; }
// WALL: round minutes of the day to a multiple of `step` minutes.
export function snapMinutes(minutes, step) { return step > 0 ? Math.round(minutes / step) * step : minutes; }

// ISO 8601 (UTC) for a moment -- what Baserow stores for a date with a time.
export function isoAt(ms) { return new Date(ms).toISOString(); }

// Greedy lane packing: blocks sorted by start, each takes the first lane whose last
// block ended before it starts. Returns [{...block, lane}] and the lane count (>= 1, so
// an empty row is still a row).
export function packLanes(blocks) {
  const sorted = [...blocks].sort((a, b) => a.start - b.start || a.end - b.end);
  const laneEnd = [];
  const out = sorted.map(b => {
    let lane = laneEnd.findIndex(end => end <= b.start);
    if (lane < 0) { lane = laneEnd.length; laneEnd.push(b.end); } else laneEnd[lane] = b.end;
    return { ...b, lane };
  });
  return { blocks: out, lanes: Math.max(1, laneEnd.length) };
}

// Groups of blocks that touch each other in time, directly or through a third one. Two
// blocks that only meet (one ends when the next starts) are NOT one group. The scheduler
// gives a whole row one lane count; a day column gives each group its own, so a quiet
// afternoon is not squeezed by a crowded morning.
export function overlapGroups(blocks) {
  const sorted = [...blocks].sort((a, b) => a.start - b.start || a.end - b.end);
  const out = []; let cur = null, curEnd = -Infinity;
  sorted.forEach(b => {
    if (!cur || b.start >= curEnd) { cur = []; out.push(cur); curEnd = -Infinity; }
    cur.push(b); curEnd = Math.max(curEnd, b.end);
  });
  return out;
}
