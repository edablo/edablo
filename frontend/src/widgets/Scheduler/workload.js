// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/workload.js -- T1539
 *
 * How loaded is each resource in the window the viewer is looking at.
 * The planner's question is not "where is the block" but "who is overbooked
 * next week", and today they add it up in their head.
 *
 * ── WHERE A BLOCK'S HOURS COME FROM (the maintainer's decision, 2026-09-11) ───────────
 * FROM A FIELD ON THE ROW, named in the widget's config. NOT from the block's
 * length on the calendar. A block whose hours field is empty does not count.
 *
 * This file previously did the opposite -- it measured the block's length,
 * clipped to the window and to dayStart..dayEnd -- and argued for it at length.
 * The argument was wrong in a way worth keeping written down, because it is
 * persuasive: length LOOKS like the honest measure, since it is the thing the
 * viewer can see. The measurement that settles it comes from the bench
 * `x_t1572sched`, where one multi-day block (2026-09-02..09-29) yields
 *   168 h in a week whose capacity is 40 h.
 * That is not "420% overloaded". It is the clock being counted as work. Clipping
 * to dayStart..dayEnd only softens it to 112 h, and costs a second wrong thing:
 * those hours take part in the window ONLY at scale `day` (schedulerMath.js:34),
 * so applying them at `week` and `month` was new behaviour smuggled in as reuse.
 *
 * ⚠ AND THE CASE THE OLD ANSWER LOST IN SILENCE: a block with no end date has no
 * LENGTH, so it contributed exactly zero, with nothing on screen to say so. It
 * does have HOURS if the field is filled -- which is the whole point of taking
 * them from the row.
 *
 * ── HOW MUCH OF IT LANDS IN THIS WINDOW (decision 2) ─────────────────────────
 * PROPORTIONALLY. A 40-hour block lying half inside this week contributes 20 h.
 * The bar answers "how much work falls on THIS week", so the same block must not
 * be counted in full by every week it crosses; scroll one week and it contributes
 * the other half. A block with no end has no span to divide, so it lands whole in
 * the window its start falls in, and nowhere else.
 *
 * -- WHAT IT IS MEASURED AGAINST (the decision of 2026-09-08, second half) -----
 * Capacity is a CONSTANT for the whole board, or a FIELD ON THE RESOURCE, and
 * both had to exist rather than one standing in for the other. The constant
 * works on every board; the field works only where the resource is a LINK,
 * because a text or select resource has no row for a number to live on -- that
 * is measured, not assumed (lanes.js: those lanes are built from a field's
 * options, which carry no record). A board whose resource is text therefore has
 * the constant and nothing else, and the setup says so instead of offering a
 * picker that could never be filled.
 *
 * The per-resource number WINS where it exists, and the constant is what the
 * rest of the board falls back to. That order is the useful one: a designer sets
 * "40" once and then gives the two part-timers their own figure, rather than
 * filling a column for everybody to make the feature work at all. An EMPTY cell
 * therefore means "this resource is ordinary", not "this resource has no
 * capacity" -- the second reading would blank the bar for every row the designer
 * had not got to yet, which looks exactly like the feature being broken.
 */
import { durationSeconds } from '../Timer/timerModel';

const HOUR_S = 3600;

/* The hours the row says this block takes, or NULL when the field is empty or
   not configured. Null is not zero: "nobody entered it" and "it takes no time"
   lead to different bars, and only one of them is honest. */
export function blockHours(block, cfg) {
  const { field, uidt, unit } = cfg || {};
  if (!field || !block || !block.raw) return null;
  const secs = durationSeconds(block.raw[field], uidt, unit);
  return secs === null ? null : secs / HOUR_S;
}

/* What fraction of the block falls inside the window, 0..1.
   A block without a real end has no span to divide: it is wholly in the window
   that contains its start, and absent from every other. */
export function windowShare(block, win) {
  if (!block || !win) return 0;
  const start = block.start;
  if (!block.hasEnd || !(block.end > start)) {
    return start >= win.start && start < win.end ? 1 : 0;
  }
  const lo = Math.max(start, win.start);
  const hi = Math.min(block.end, win.end);
  if (!(hi > lo)) return 0;
  return (hi - lo) / (block.end - start);
}

/* Hours booked per lane inside the window, and how that sits against capacity.
   `board` rows already carry the blocks the viewer can see (filters included),
   which is deliberate: the bar must agree with the blocks on screen, or the
   viewer is told they are overbooked by work they cannot see.

   `uncounted` is returned, not swallowed. Blocks with no hours are excluded by
   the decision above, and a sum that quietly drops rows is the failure this
   whole ticket is about -- the caller can say "3 blocks not counted" instead of
   showing a number that is short for reasons nobody can see. */
/* The capacity of ONE lane, in hours: the resource's own number when it has a
   usable one, else the board-wide constant, else 0 meaning "no denominator".

   A lane only has `values` when its row was actually read (useLinkedLanes), so
   the absence of one is not a missing number -- it is a lane that never had a
   row. Both arrive here as "fall back to the constant", and deliberately: the
   difference matters to the SETUP, which greys the picker, and not to the sum. */
export function laneCapacity(row, field, fallback = 0) {
  const raw = field && row && row.values ? row.values[field] : undefined;
  const own = Number(raw);
  // `Number(null)`, `Number('')` and `Number([])` are all 0, and 0 is exactly the
  // value that must NOT be trusted here -- it would read as "this resource can
  // take no work", turning every unfilled cell into a division by zero dressed
  // up as a decision. Hence the emptiness test before the number test.
  if (raw !== undefined && raw !== null && raw !== '' && Number.isFinite(own) && own > 0) return own;
  const flat = Number(fallback);
  return Number.isFinite(flat) && flat > 0 ? flat : 0;
}

export function laneLoad(board, win, { hours: hoursCfg, capacityHours = 0, capacityField = '' } = {}) {
  const out = new Map();
  for (const row of board) {
    let hours = 0, uncounted = 0;
    for (const b of row.blocks || []) {
      if (b.preview) continue;          // a drag in flight is not a booking yet
      const share = windowShare(b, win);
      if (share <= 0) continue;         // outside the window entirely: not "uncounted", absent
      const h = blockHours(b, hoursCfg);
      if (h === null) { uncounted++; continue; }
      hours += h * share;
    }
    const cap = laneCapacity(row, capacityField, capacityHours);
    out.set(row.key, {
      hours,
      uncounted,
      capacity: cap,
      // No capacity configured = no percentage. Showing hours alone is honest;
      // inventing a denominator is not.
      pct: cap > 0 ? (hours / cap) * 100 : null,
    });
  }
  return out;
}
