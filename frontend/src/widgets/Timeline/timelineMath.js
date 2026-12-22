// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/timelineMath.js
// Pure date-math for the Timeline (Gantt) view (T37). Zero React/DOM deps so it
// is unit-testable in plain node (frontend/scripts/test_timeline_layout.cjs) and
// reusable by the S4 drag-edit pass. Inputs/outputs are native Date objects
// (local time, midnight-normalized) or numbers -- never TZ-bearing strings.

export const DAY_MS = 86400000;
export const ZOOM_LEVELS = ['day', 'week', 'month', 'quarter'];
// How many buckets (columns) the visible window spans, per zoom.
export const WINDOW_BUCKETS = { day: 14, week: 8, month: 6, quarter: 8 };
// How far prev/next moves the window, in buckets (half a window, page-ish).
export const NAV_STEP = { day: 7, week: 4, month: 3, quarter: 4 };
// Bar-lane height in px, per rowHeight token.
export const ROW_PX = { S: 28, M: 36, L: 48 };

// Midnight (local) of the given date, as a new Date.
export function atMidnight(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

// Whole days from a to b (b - a), both midnight-normalized. May be negative.
export function dayDiff(a, b) {
  return Math.round((atMidnight(b).getTime() - atMidnight(a).getTime()) / DAY_MS);
}

// Monday-of-week for d (ISO week start; Mon=0).
function startOfWeek(d) {
  const m = atMidnight(d);
  const off = (m.getDay() + 6) % 7; // Sun=0 -> 6, Mon=1 -> 0, ...
  m.setDate(m.getDate() - off);
  return m;
}
function startOfMonth(d) { return new Date(d.getFullYear(), d.getMonth(), 1); }
function startOfQuarter(d) { return new Date(d.getFullYear(), Math.floor(d.getMonth() / 3) * 3, 1); }

// Start (midnight) of the bucket containing d, for the given zoom.
export function startOfBucket(zoom, d) {
  switch (zoom) {
    case 'day':     return atMidnight(d);
    case 'week':    return startOfWeek(d);
    case 'month':   return startOfMonth(d);
    case 'quarter': return startOfQuarter(d);
    default:        return atMidnight(d);
  }
}

// Start of the bucket n buckets after the bucket containing d (n may be < 0).
export function addBuckets(zoom, d, n) {
  const s = startOfBucket(zoom, d);
  switch (zoom) {
    case 'day':     return new Date(s.getFullYear(), s.getMonth(), s.getDate() + n);
    case 'week':    return new Date(s.getFullYear(), s.getMonth(), s.getDate() + 7 * n);
    case 'month':   return new Date(s.getFullYear(), s.getMonth() + n, 1);
    case 'quarter': return new Date(s.getFullYear(), s.getMonth() + 3 * n, 1);
    default:        return new Date(s.getFullYear(), s.getMonth(), s.getDate() + n);
  }
}

// Ordered bucket start-dates for a window of `count` buckets starting at winStart
// (which should already be a bucket start for this zoom).
export function bucketStarts(zoom, winStart, count) {
  const out = [];
  for (let i = 0; i < count; i++) out.push(addBuckets(zoom, winStart, i));
  return out;
}

// Total day-span of the window: winStart .. start-of-bucket(count), exclusive end.
export function windowDays(zoom, winStart, count) {
  return dayDiff(winStart, addBuckets(zoom, winStart, count));
}

// Fractional [0..1] x-position of date d within the window [winStart, +winDays).
export function dayFraction(d, winStart, winDays) {
  return dayDiff(winStart, d) / winDays;
}

// Geometry for one bar. `start` required (Date). `end` optional (Date|null) ->
// a single-day bar. End is treated as INCLUSIVE (a task ending on day X covers
// through the end of day X). Returns percentages across the window plus clamp
// flags (true = the bar continues past that edge of the visible window).
// widthPct is floored to minPct so even a milestone stays clickable; `visible`
// is false when the bar lies entirely outside the window.
// Shift the DATE PART of a Baserow date/datetime string by whole days, keeping
// any time/zone suffix verbatim (a datetime keeps its clock time across a move).
// Returns the shifted string, or null when the value has no leading YYYY-MM-DD.
// Used by the S4 drag-edit PATCH so a reschedule never destroys time-of-day.
export function shiftDateString(raw, days) {
  const s = raw == null ? '' : String(raw);
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})([\s\S]*)$/);
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + days);
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}${m[4]}`;
}

export function barGeometry(start, end, winStart, winDays, minPct = 0.6) {
  const s = atMidnight(start);
  let eIncl = end ? atMidnight(end) : s;
  if (eIncl.getTime() < s.getTime()) eIncl = s;            // bad data: end < start
  const eExcl = new Date(eIncl.getFullYear(), eIncl.getMonth(), eIncl.getDate() + 1);
  const rawLeft  = dayFraction(s, winStart, winDays);
  const rawRight = dayFraction(eExcl, winStart, winDays);
  const visible  = rawRight > 0 && rawLeft < 1;
  const clampLeft  = rawLeft < 0;
  const clampRight = rawRight > 1;
  const leftF  = Math.max(0, Math.min(1, rawLeft));
  const rightF = Math.max(0, Math.min(1, rawRight));
  let widthPct = (rightF - leftF) * 100;
  if (visible && widthPct < minPct) widthPct = minPct;
  let leftPct = leftF * 100;
  if (leftPct + widthPct > 100) leftPct = Math.max(0, 100 - widthPct);
  return { leftPct, widthPct, clampLeft, clampRight, visible };
}

// T1318: where a timeline OPENS. The old rule ("anchor on the earliest record so
// the timeline opens showing the data") was written for small sets and fails on
// real ones: a support contract from four months ago dragged the opening window
// to May with one bar, no Today marker and fourteen records off-screen. The rule
// now: if any bar intersects the window that contains today -> that window (the
// user's frame of reference); otherwise -> the bucket of the bar nearest to
// today, so an all-future or all-past plan still opens on its data. `bars` are
// {start, end|null} with Dates; returns the anchor (a bucket start).
export function openingAnchor(bars, zoom, today, count) {
  const t = atMidnight(today);
  const todayWin = startOfBucket(zoom, t);
  if (!bars || !bars.length) return todayWin;
  const winEnd = addBuckets(zoom, todayWin, count);
  let nearest = null, nearestDist = Infinity;
  for (const b of bars) {
    const s = atMidnight(b.start);
    const eIncl = b.end ? atMidnight(b.end) : s;
    const eExcl = new Date(eIncl.getFullYear(), eIncl.getMonth(), eIncl.getDate() + 1);
    if (eExcl.getTime() > todayWin.getTime() && s.getTime() < winEnd.getTime()) return todayWin;
    // distance from today to the bar's nearest day (0 when today lies inside it)
    const d = s.getTime() > t.getTime() ? dayDiff(t, s) : (eIncl.getTime() < t.getTime() ? dayDiff(eIncl, t) : 0);
    if (d < nearestDist) { nearestDist = d; nearest = s.getTime() > t.getTime() ? s : eIncl; }
  }
  return startOfBucket(zoom, nearest || t);
}

// T1318 "Fit": the finest zoom whose window still holds the whole data span
// (min start .. max end, inclusive), and the anchor that puts the span at the
// window's start. Falls back to the coarsest zoom when even that is too small.
export function fitWindow(bars) {
  if (!bars || !bars.length) return null;
  let lo = null, hi = null;
  for (const b of bars) {
    const s = atMidnight(b.start);
    const e = b.end ? atMidnight(b.end) : s;
    if (!lo || s.getTime() < lo.getTime()) lo = s;
    if (!hi || e.getTime() > hi.getTime()) hi = e;
  }
  for (const zoom of ZOOM_LEVELS) {
    const anchor = startOfBucket(zoom, lo);
    const days = windowDays(zoom, anchor, WINDOW_BUCKETS[zoom]);
    if (dayDiff(anchor, hi) + 1 <= days) return { zoom, anchor };
  }
  const zoom = ZOOM_LEVELS[ZOOM_LEVELS.length - 1];
  return { zoom, anchor: startOfBucket(zoom, lo) };
}

// T1320: a resize handle narrower than the bar it sits on is a trap -- at Month
// zoom a milestone was 12 px wide with a 6 px handle, so "grab the middle" was
// a resize. Below this width the bar has no handle at all (the end date is still
// editable in the record).
export const MIN_HANDLE_PX = 24;

// T1496: the milestone diamond's side, in px. It lived as a bare 12 twice over
// in the render (width AND height) next to a bare borderRadius, which is how a
// shape ends up describing itself in three magic numbers. MIN_HANDLE_PX above
// is measured AGAINST it -- a milestone this wide gets no resize handle -- so
// the two belong in one file, not one here and one in the markup.
export const MILESTONE_PX = 12;

// T1320: can `label` be read INSIDE a bar `widthPx` wide? A conservative glyph
// estimate for the 11 px meta size (no measuring pass, no layout thrash); when
// false the label is drawn to the right of the bar, as every Gantt does.
export function labelFits(widthPx, label, charPx = 6.2, padPx = 12) {
  const n = String(label ?? '').length;
  if (!n) return true;
  return widthPx >= n * charPx + padPx;
}

// T2479: a label too long for its bar stays INSIDE it, cut with "..." (the hover
// card has the whole text). Only a bar too narrow to show a readable piece sends
// it to the right -- a long name beside a short bar ran across months of chart.
export const MIN_INSIDE_LABEL_PX = 64;
export function labelOutside(widthPx, label) {
  return widthPx > 0 && widthPx < MIN_INSIDE_LABEL_PX && !labelFits(widthPx, label);
}

