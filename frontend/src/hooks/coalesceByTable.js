// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/coalesceByTable.js
// T1450: collapse a burst of same-table events into one delivery per window.
//
// Extracted from usePageSSE so it can be TESTED rather than described: the
// behaviour has three parts that are easy to get subtly wrong (leading edge,
// re-arming while the burst continues, and clearing timers on teardown), and a
// source-contract assertion cannot tell a correct implementation from a plausible
// one. frontend/scripts/test_sse_coalesce.cjs exercises THIS file.
//
// Why it exists: every subscriber answers an event with a full (column-narrowed)
// refetch of its table, so N widgets on one table turned a single cell edit into N
// requests -- and a Scheduler drag, an import or a bulk edit multiplied that by the
// number of changed rows, with the requests overlapping in flight.
//
// LEADING EDGE is deliberate: the first event of a burst goes out immediately, so a
// single edit is exactly as fast as it was. What the window collapses is the second
// and later events, which is where the storm lives.
//
// Dropping the older payload WAS lossless while `.table` was the only field read.
// T1984: events now carry row ids (`changed` / `deleted`), and the row-merging
// consumers (useTableData) DO read them -- so pending events are MERGED with
// mergeRowEvents (union of ids) instead of overwritten. The newest-wins rule
// would have dropped every row but the last of a burst.
export const COALESCE_MS = 250;

// T1984: a row-level event names its rows; a table-only event does not.
export const hasRowIds = (e) => !!e && (Array.isArray(e.changed) || Array.isArray(e.deleted));

// T1984: merge two events of ONE table, `next` arriving after `prev`. Row ids are
// unioned; an id's last word wins (changed after deleted = changed, and vice
// versa). If EITHER side is table-only the result is table-only: a full reload
// covers everything, and a partial merge would claim to know what changed.
// Over MERGE_MAX_IDS ids the result degrades to table-only for the same reason
// the server caps its frames.
export const MERGE_MAX_IDS = 500;
export function mergeRowEvents(prev, next) {
  if (!prev) return next;
  if (!hasRowIds(prev) || !hasRowIds(next)) {
    const { changed: _c, deleted: _d, ...rest } = next;   // table-only, newest metadata
    return rest;
  }
  const changed = new Set((prev.changed || []).map(Number));
  const deleted = new Set((prev.deleted || []).map(Number));
  (next.changed || []).forEach((id) => { deleted.delete(Number(id)); changed.add(Number(id)); });
  (next.deleted || []).forEach((id) => { changed.delete(Number(id)); deleted.add(Number(id)); });
  if (changed.size + deleted.size > MERGE_MAX_IDS) {
    const { changed: _c, deleted: _d, ...rest } = next;
    return rest;
  }
  return { ...next, changed: [...changed], deleted: [...deleted] };
}

// T1981: a SUSTAINED burst widens the window -- 250, 500, 1000, 2000, 4000,
// capped at COALESCE_MAX_MS. A fixed 250 ms window collapsed nothing against an
// n8n backfill writing one BOM row per second: the window closed empty between
// writes, so every write was a fresh leading edge and a full limit=0 refetch in
// every widget of every open tab (~1400 full loads/h). LIVE was OOM-killed at its
// 4 GB cgroup limit (2026-10-21 21:37, 2026-10-22 08:12 and 08:16).
// "Sustained" is measured in TIME, not by the window: a table that delivered
// within the last BUSY_GAP_MS is busy, so its next event is held (not instant)
// in a window twice as wide as the last one. A table quiet for BUSY_GAP_MS is
// back to an instant leading edge at the base window -- a lone human edit is
// exactly as fast as before.
export const COALESCE_MAX_MS = 5000;
export const BUSY_GAP_MS = 3000;

// T1963: the default timers are WRAPPED. `{ set: setTimeout }` called as
// `timers.set(...)` runs setTimeout with `this` = that object, which a browser
// refuses ("Illegal invocation") -- node does not, so the harness (which injects
// its own timers anyway) stayed green while every server refresh threw right
// after its leading-edge delivery: no window ever opened (no coalescing at all),
// and whatever the caller did after push() never ran.
const DEFAULT_TIMERS = { set: (fn, ms) => setTimeout(fn, ms), clear: (t) => clearTimeout(t), now: () => Date.now() };

export function createCoalescer(deliver, windowMs = COALESCE_MS, timers = DEFAULT_TIMERS, maxMs = COALESCE_MAX_MS, merge = mergeRowEvents) {
  const open = new Map();     // table -> { pending, timer, ms }
  const recent = new Map();   // T1981: table -> { at, ms } of its last delivery/window
  const now = () => (timers.now ? timers.now() : Date.now());
  const cap = Math.max(maxMs, windowMs);
  const grow = (ms) => Math.min(ms * 2, cap);

  function push(data) {
    const table = String(data?.table);
    const w = open.get(table);
    if (w) { w.pending = merge(w.pending, data); return; }   // burst: merged (T1984), newest metadata wins
    const r = recent.get(table);
    const busy = r && (now() - r.at) < BUSY_GAP_MS;   // T1981
    let ms = windowMs, pending = null;
    if (busy) {                             // sustained burst: hold it, wider window
      ms = grow(r.ms);
      pending = data;
    } else {
      deliver(data);                        // leading edge: no delay
    }
    const close = () => {
      const cur = open.get(table);
      if (!cur) return;
      if (cur.pending) {                    // something arrived during the window
        const next = cur.pending;
        cur.pending = null;
        deliver(next);
        recent.set(table, { at: now(), ms: cur.ms });
        cur.ms = grow(cur.ms);              // still bursting -> wider window
        cur.timer = timers.set(close, cur.ms);   // keep collapsing while it lasts
        return;
      }
      timers.clear(cur.timer);
      recent.set(table, { at: now(), ms: cur.ms });
      open.delete(table);                   // quiet window: closed; BUSY_GAP_MS of silence -> instant again
    };
    open.set(table, { pending, ms, timer: timers.set(close, ms) });
  }

  // A pending window holds a live timer, so a torn-down subscription must clear
  // them -- otherwise a closed entry keeps firing into listeners already gone.
  function clear() {
    open.forEach(w => timers.clear(w.timer));
    open.clear();
    recent.clear();   // T1981
  }

  return { push, clear, get openCount() { return open.size; } };
}
