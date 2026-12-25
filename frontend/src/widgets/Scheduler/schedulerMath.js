// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scheduler/schedulerMath.js -- T1307: pure geometry for the Resource
// scheduler. DEPENDENCY-FREE (no React, no imports) so
// frontend/scripts/test_scheduler_math.cjs can extract the source and run it
// headless (the levelsChain trick). Everything is in milliseconds since the
// epoch on the time axis and in PERCENT of the window on screen, so the
// widget never has to know how wide it is.

export const HOUR_MS = 3600 * 1000;
export const DAY_MS = 24 * HOUR_MS;
export const SNAP_MS = { day: 15 * 60 * 1000, week: HOUR_MS, month: DAY_MS };
export const LANE_PX = 28;       // one lane of blocks inside a resource row
export const ROW_PAD_PX = 6;
// T1495: the two numbers the render used to carry itself. A block does not fill
// its lane -- it sits inset by BLOCK_INSET_PX top and bottom, which is where the
// literal `+ 2` and `- 4` in index.jsx came from (the 4 being twice the 2, a
// relationship no reader could see while both were typed by hand, in two places).
// MIN_PLOT_PX is the floor under a plot with no blocks, so an empty resource row
// is still a row and not a hairline.
export const BLOCK_INSET_PX = 2;
export const MIN_PLOT_PX = 40;
// Derived on purpose rather than written down: change the inset and the height
// follows. DESIGN_style T968 -- the call site knows the ROLE, not the pixels.
export const BLOCK_H_PX = LANE_PX - 2 * BLOCK_INSET_PX;

// Local-midnight of a date (the viewer's clock, which is what a scheduler
// board is read in).
export function startOfDay(ms) { const d = new Date(ms); d.setHours(0, 0, 0, 0); return d.getTime(); }
export function startOfWeek(ms) { const d = new Date(startOfDay(ms)); const dow = (d.getDay() + 6) % 7; d.setDate(d.getDate() - dow); return d.getTime(); }
export function startOfMonth(ms) { const d = new Date(startOfDay(ms)); d.setDate(1); return d.getTime(); }

// The visible window for a scale anchored at `anchor` (any ms inside it).
// day: dayStart..dayEnd hours of that day; week: Monday..Sunday; month: 1st..last.
export function windowFor(scale, anchor, dayStart = 6, dayEnd = 22) {
  if (scale === 'day') { const s = startOfDay(anchor); return { start: s + dayStart * HOUR_MS, end: s + dayEnd * HOUR_MS }; }
  if (scale === 'month') { const s = startOfMonth(anchor); const d = new Date(s); d.setMonth(d.getMonth() + 1); return { start: s, end: d.getTime() }; }
  const s = startOfWeek(anchor); return { start: s, end: s + 7 * DAY_MS };
}

// Step to the neighbouring window.
export function stepAnchor(scale, anchor, dir) {
  const d = new Date(anchor);
  if (scale === 'day') d.setDate(d.getDate() + dir);
  else if (scale === 'month') d.setMonth(d.getMonth() + dir);
  else d.setDate(d.getDate() + 7 * dir);
  return d.getTime();
}

// Column ticks for the header: one per hour (day), per day (week/month).
export function ticks(scale, win) {
  const out = [];
  if (scale === 'day') { for (let t = win.start; t < win.end; t += HOUR_MS) out.push({ at: t, pct: pctOf(t, win), label: new Date(t).getHours() + ':00' }); return out; }
  for (let t = win.start; t < win.end; t += DAY_MS) out.push({ at: t, pct: pctOf(t, win), label: String(new Date(t).getDate()) });
  return out;
}

export function pctOf(ms, win) { return ((ms - win.start) / (win.end - win.start)) * 100; }

// Screen geometry of one block inside the window; null when it is outside.
// A block with no end (or end <= start) is drawn one snap-unit wide.
export function blockGeometry(startMs, endMs, win, scale) {
  if (!isFinite(startMs)) return null;
  let e = isFinite(endMs) && endMs > startMs ? endMs : startMs + (SNAP_MS[scale] || HOUR_MS);
  if (e <= win.start || startMs >= win.end) return null;
  const s = Math.max(startMs, win.start), ee = Math.min(e, win.end);
  return { leftPct: pctOf(s, win), widthPct: Math.max(0.6, pctOf(ee, win) - pctOf(s, win)), clampLeft: startMs < win.start, clampRight: e > win.end };
}

// T1471: how wide a block has to be drawn, in percent, once we know how many
// pixels a percent is worth.
//
// blockGeometry's own floor is `Math.max(0.6, ...)` -- a PERCENTAGE, and a
// percentage floor does not buy pixels. At week scale (168 h) a one-hour block
// on a 1000px plot is 6px; at month scale 1.4px. What the viewer sees is a
// pastille with one letter in it, and on a touch screen there is nothing to
// catch: the block is narrower than a fingertip, and the tooltip that would
// have named it needs a hover that does not exist there.
//
// `nextLeftPct` is the left edge of the next block in the SAME lane. Widening
// past it would draw an overlap that is not in the data -- two bookings an hour
// apart at week scale would read as a conflict -- so the floor yields to the
// neighbour rather than lying about the schedule. A block with no neighbour
// ahead of it (the common case) gets the full MIN_BLOCK_PX.
export const MIN_BLOCK_PX = 24;   // visible, and catchable with a finger
export const LABEL_MIN_PX = 44;   // below this, a label inside is one letter

export function blockWidthPct(widthPct, leftPct, plotWidthPx, nextLeftPct = Infinity) {
  if (!(plotWidthPx > 0)) return widthPct;
  const minPct = (MIN_BLOCK_PX / plotWidthPx) * 100;
  const room = isFinite(nextLeftPct) ? Math.max(0, nextLeftPct - leftPct) : Infinity;
  return Math.max(widthPct, Math.min(minPct, room));
}

// Whether the label still says something INSIDE the block. Below the threshold
// the caller draws it beside the block instead -- an unreadable letter inside is
// worse than no label, because it looks like the answer.
export function labelFitsInside(widthPct, plotWidthPx) {
  if (!(plotWidthPx > 0)) return true;
  return (widthPct / 100) * plotWidthPx >= LABEL_MIN_PX;
}

// For each block, the left edge (in percent) of the next block in its lane --
// what blockWidthPct needs to avoid inventing an overlap. Keyed by the block's
// index in the array it was given, so the caller does not need stable ids.
export function nextLeftPcts(blocks, win) {
  const byLane = new Map();
  blocks.forEach((b, i) => {
    const lane = b.lane ?? 0;
    if (!byLane.has(lane)) byLane.set(lane, []);
    byLane.get(lane).push(i);
  });
  const out = new Array(blocks.length).fill(Infinity);
  for (const idxs of byLane.values()) {
    idxs.sort((a, b) => blocks[a].start - blocks[b].start);
    for (let k = 0; k < idxs.length - 1; k++) out[idxs[k]] = pctOf(blocks[idxs[k + 1]].start, win);
  }
  return out;
}

// Greedy lane packing: blocks sorted by start, each takes the first lane
// whose last block ended before it starts. Returns [{...block, lane}] and the
// lane count (>= 1 so an empty resource still has a row).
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

export function snapMs(ms, scale) { const u = SNAP_MS[scale] || HOUR_MS; return Math.round(ms / u) * u; }

// Convert a horizontal drag (px) into a snapped ms delta for the window drawn
// at `widthPx`.
export function dragDeltaMs(dxPx, widthPx, win, scale) {
  if (!widthPx) return 0;
  const raw = (dxPx / widthPx) * (win.end - win.start);
  return snapMs(raw, scale);
}

// ISO 8601 (UTC) for a ms value -- what Baserow stores for a date with time.
export function isoAt(ms) { return new Date(ms).toISOString(); }

// The resource key of a row value: single select -> its text; link_row ->
// ONE key per linked target (a record on two resources sits in both rows);
// empty -> [] (the "Unassigned" row).
export function resourceKeys(v) {
  if (v == null || v === '') return [];
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object') ? String(x.id) : String(x)).filter(Boolean);
  if (typeof v === 'object') return v.id != null ? [String(v.id)] : (v.value != null ? [String(v.value)] : []);
  return [String(v)];
}

// T2593: the blocks of the window as a list by hour -- [{at, blocks}], only the hours
// that hold something. A block that began before the window stands under its first hour.
// `only` keeps one resource; `who` names the row a block came from. A record linked to
// two resources stays two entries, as it is two blocks on the board.
export function byHour(board, win, only = '') {
  const hours = new Map();
  board.filter(r => !only || String(r.key) === only).flatMap(r => (r.blocks || []).map(b => ({ ...b, who: r.label })))
    .filter(b => b.end > win.start && b.start < win.end)
    .sort((a, b) => a.start - b.start || a.end - b.end)   // a tie keeps the order of the rows
    .forEach(b => {
      const at = new Date(Math.max(b.start, win.start)).setMinutes(0, 0, 0);
      if (!hours.has(at)) hours.set(at, []);
      hours.get(at).push(b);
    });
  return [...hours].map(([at, blocks]) => ({ at, blocks }));
}

// T2593: the pixels a label beside a block may use before it runs into the next block of
// the lane or out of the plot. Two labels drawn over each other can be read by nobody.
export function labelRoomPx(leftPct, widthPct, plotWidthPx, nextLeftPct = Infinity) {
  const room = (Math.min(nextLeftPct, 100) - leftPct - widthPct) / 100 * plotWidthPx - 6;
  return room < LABEL_MIN_PX ? 0 : Math.min(140, Math.floor(room));
}
