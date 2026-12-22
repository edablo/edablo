// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/writeQueue.js
// T2052: the date writes one calendar makes when chips are dragged, sent ONE AT
// A TIME, with the newest drop of a chip winning.
//
// WHY A QUEUE. Measured on wingtip 2026-10-25 (client K-160, days of one
// order): a single day PATCH takes 1.1-1.9 s; three dragged in quick
// succession took 3.1 s, 8.7 s, 21.4 s and 33.6 s. Every day of one order
// recomputes formulas on the SAME order and client rows, so parallel writes
// collide in Baserow (409 ERROR_DATABASE_DEADLOCK), the backend retries
// (baserow_client.py), and each attempt waits on the others. Sent one after
// another they never collide -- the queue makes the burst cost the sum of the
// single writes instead of a pile-up of retries.
//
// LATEST WINS. A chip dropped again while its earlier move has not been SENT
// yet does not queue a second write: the waiting one takes the newer value,
// and the older caller is told `superseded` so it registers no undo entry. The
// write that does go out remembers the value from BEFORE the first move, so a
// single undo puts the chip back where the user first picked it up.
//
// THE OVERLAY. A refetch (SSE echo of an earlier write, a window slide) returns
// the server's rows, which do not yet contain a queued move. `overlay(rows)`
// re-applies every pending move to them, so a chip does not flicker back to its
// old day while its write is still waiting its turn.
//
// Pure module: no React, no imports -- the harness drives it by calling it
// (test_calendar_write_queue.cjs), not by reading this file.

/** Drag writes are queued, so the tail of a burst legitimately waits for the
 *  writes ahead of it; 60 s instead of the 15 s request default. */
export const DRAG_WRITE_TIMEOUT_MS = 60_000;

const keyOf = (rowId) => String(rowId);
const rowIdOf = (row) => row?.Id ?? row?.id;

export function createWriteQueue() {
  const waiting = [];          // not sent yet: { key, rowId, patch, before, send, waiters }
  const inFlight = new Map();  // key -> number of sent, unsettled writes
  const latest = new Map();    // key -> every field still on its way, newest value
  let running = false;

  const pendingKey = (key) => waiting.some((w) => w.key === key) || (inFlight.get(key) || 0) > 0;

  /**
   * Queue `patch` for `rowId`. `before` = the field values on screen before this
   * move (used for undo and for a revert). `send(rowId, patch)` performs the
   * write and returns a Promise.
   * Resolves { superseded: true } when a newer move of the same chip took this
   * one over before it was sent, otherwise { before, patch, stillPending }.
   * Rejects with the send error, carrying `writeInfo = { before, patch, stillPending }`.
   */
  function enqueue(rowId, patch, before, send) {
    const key = keyOf(rowId);
    return new Promise((resolve, reject) => {
      latest.set(key, { ...(latest.get(key) || {}), ...patch });
      const w = waiting.find((x) => x.key === key);
      if (w) {
        for (const f of Object.keys(before || {})) if (!(f in w.before)) w.before[f] = before[f];
        w.patch = { ...w.patch, ...patch };
        w.send = send;
        for (const old of w.waiters) old.resolve({ superseded: true });
        w.waiters = [{ resolve, reject }];
      } else {
        waiting.push({ key, rowId, patch: { ...patch }, before: { ...(before || {}) }, send, waiters: [{ resolve, reject }] });
      }
      pump();
    });
  }

  async function pump() {
    if (running) return;
    running = true;
    try {
      while (waiting.length) {
        const it = waiting.shift();
        inFlight.set(it.key, (inFlight.get(it.key) || 0) + 1);
        let failed = null;
        try { await it.send(it.rowId, it.patch); } catch (e) { failed = e instanceof Error ? e : new Error(String(e)); }
        const n = (inFlight.get(it.key) || 1) - 1;
        if (n > 0) inFlight.set(it.key, n); else inFlight.delete(it.key);
        const stillPending = pendingKey(it.key);
        if (!stillPending) latest.delete(it.key);
        const info = { before: it.before, patch: it.patch, stillPending };
        if (failed) {
          failed.writeInfo = info;
          for (const w of it.waiters) w.reject(failed);
        } else {
          for (const w of it.waiters) w.resolve(info);
        }
      }
    } finally {
      running = false;
    }
  }

  /** The server's rows with every pending move re-applied. Same array when nothing is pending. */
  function overlay(rows) {
    if (!latest.size || !Array.isArray(rows)) return rows;
    return rows.map((r) => {
      const p = latest.get(keyOf(rowIdOf(r)));
      return p ? { ...r, ...p } : r;
    });
  }

  const isPending = (rowId) => pendingKey(keyOf(rowId));
  const size = () => waiting.length + [...inFlight.values()].reduce((a, b) => a + b, 0);

  return { enqueue, overlay, isPending, size };
}
