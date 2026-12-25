// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/ownEdits.js
// T2596: what this screen has just written itself, and what it held back because of that.
//
// For HOLD_MS after a save the saved place keeps its own value: an answer that was read before the save must not
// put the old value back (T1292). The same protection threw away the news of somebody else's save in that time,
// and nothing read the row again: the screen kept its own value while the server had the other one. So whoever
// ignores a value for a protected key says so (`hold`), and at the end of the protection `onLate(keys)` reads again.
// The protection does not end while a write is still in the air (`writing`), and `onLate` returning false means
// "not now" (an open editor, say): it is asked again a moment later.
export const HOLD_MS = 5000;
export const LATE_RETRY_MS = 300;

const DEFAULT_TIMERS = { set: (fn, ms) => setTimeout(fn, ms), clear: (t) => clearTimeout(t) };

export function createOwnEdits({ onLate, writing = () => false, timers = DEFAULT_TIMERS }) {
  const open = new Map();   // key -> timer of its protection
  const held = new Set();   // keys whose news was ignored
  let late = new Set(), lateTimer = null;

  const askLate = () => {
    lateTimer = null;
    const keys = [...late].filter((k) => !open.has(k));   // written again meanwhile: its new protection answers for it
    late = new Set();
    if (keys.length && onLate(keys) === false) { keys.forEach((k) => late.add(k)); lateTimer = timers.set(askLate, LATE_RETRY_MS); }
  };
  const end = (key) => {
    if (writing()) { open.set(key, timers.set(() => end(key), LATE_RETRY_MS)); return; }
    open.delete(key);
    if (!held.delete(key)) return;
    late.add(key);
    if (lateTimer == null) lateTimer = timers.set(askLate, 0);   // one read for all that end together
  };
  return {
    mark(key) { timers.clear(open.get(key)); open.set(key, timers.set(() => end(key), HOLD_MS)); },
    has: (key) => open.has(key),
    get size() { return open.size; },
    [Symbol.iterator]: () => open.keys(),
    hold(key) { if (open.has(key)) held.add(key); },
    holdAll(test = () => true) { for (const k of open.keys()) if (test(k)) held.add(k); },
    clear() { open.forEach((t) => timers.clear(t)); open.clear(); held.clear(); late = new Set(); timers.clear(lateTimer); lateTimer = null; },
  };
}

/** The same question for a board, whose own moves lie OVER the rows: which of them do these rows replace?
 *  A move goes when the rows were read after its write had been answered. Rows read earlier do not know it. */
export function createOwnMoves(onLate = () => {}) {
  let reads = 0;
  const open = new Map();      // key -> { n: writes in the air, at: reads begun before the move }
  const settled = new Map();   // key -> reads begun before the answer
  return {
    add(key) { const o = open.get(key); open.set(key, { n: (o?.n || 0) + 1, at: o ? o.at : reads }); settled.delete(key); },
    delete(key) {
      const o = open.get(key); if (!o) return;
      if (o.n > 1) { o.n -= 1; return; }
      open.delete(key); settled.set(key, reads);
      if (reads > o.at) onLate();   // a read ran beside the write: its news may be the last one, so read once more
    },
    readBegins: () => ++reads,
    /** The moves that stay over rows of read number `read`. */
    keep(moves, read) {
      const n = {};
      for (const k of Object.keys(moves)) if (open.has(k) || (settled.has(k) && settled.get(k) >= read)) n[k] = moves[k];
      return n;
    },
  };
}
