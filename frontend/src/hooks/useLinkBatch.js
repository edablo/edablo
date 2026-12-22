// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLinkBatch.js
// One buffered writer for link_row edits (T654, extracted from the pattern
// LinkedRecordCell has carried since T307).
//
// Why buffer at all: LinkedRecordPicker calls onSave once PER CLICK, so linking
// eight rows in a burst used to mean eight round-trips to
// /links/<field>/<row> -- the stampede that kept exhausting the PG pool. The
// batch endpoint takes DELTAS (add/remove lists), so a burst collapses into one
// request while still merging with a concurrent edit of the same cell by
// somebody else, and stays idempotent under a retry.
//
// The contract that makes this drop-in for a caller that used to await the
// write: queue() returns a promise that settles when the batch it joined lands.
// Callers can therefore keep registering undo steps (and reverting optimistic
// state) after the await, exactly as with the single-shot endpoints -- they just
// wait up to LINK_BATCH_MS longer.
//
// A buffered delta belongs to the row it was QUEUED on, never to the row on
// screen when the timer happens to fire. That distinction is not academic:
// RecordLayoutEngine performs a deliberate no-remount row switch (its "Perf
// (no-remount switch)" comment), so this hook stays mounted and simply receives
// a new rowId prop -- and with a warm SWR cache that swap can land inside the
// debounce window. The first cut of this hook read the row id at SEND time, so
// clicking Unlink and immediately pressing "Next record" wrote the delta to the
// NEXT record: silent, no error, and the undo step pointed at the wrong row too.
// Hence: the context is frozen into the buffer at queue time, and a queue for a
// different context ships the pending one first instead of joining it.
import { useCallback, useEffect, useRef } from 'react';
import { batchBrLinks } from '../api/baserow';

export const LINK_BATCH_MS = 400;   // matches LinkedRecordCell's window

/** True for failures worth one retry: the batch is idempotent server-side, so a
 *  lost RESPONSE (503, restart, blip) must not surface as "link update failed"
 *  and roll healthy chips back (T316). A clear 4xx is a real rejection. */
const _isTransient = (err) =>
  !/\b(400|401|403|404|422)\b|access|permission|not found/i.test(String(err?.message ?? ''));

/** Identity of a write target. pageId/widgetId ride along because they carry the
 *  permission context the endpoint is evaluated under, so a delta must not be
 *  merged across them either. */
const _ctxKey = (c) => [c.tableId, c.fieldId, c.rowId, c.pageId ?? null, c.widgetId ?? null].join('|');

const _post = (ctx, add, remove) =>
  batchBrLinks(ctx.tableId, ctx.fieldId, ctx.rowId, { add, remove }, ctx.pageId, ctx.widgetId);

/** Detach the pending buffer (and disarm its timer) so nothing can join it.
 *  Module-level so the callbacks below close over stable refs only. */
const _take = (bufRef, timerRef) => {
  if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
  const buf = bufRef.current;
  bufRef.current = null;
  return buf;
};

/** Send a detached buffer against ITS OWN context, not the one on screen now. */
const _deliver = async (buf) => {
  if (!buf) return null;
  const { ctx, add, remove, waiters } = buf;
  if (!add.length && !remove.length) { waiters.forEach((w) => w.resolve(null)); return null; }
  try {
    let res;
    try {
      res = await _post(ctx, add, remove);
    } catch (err) {
      if (!_isTransient(err)) throw err;
      res = await _post(ctx, add, remove);
    }
    waiters.forEach((w) => w.resolve(res));
    return res;
  } catch (err) {
    waiters.forEach((w) => w.reject(err));
    throw err;
  }
};

export default function useLinkBatch({ tableId, fieldId, rowId, pageId = null, widgetId = null }) {
  // { ctx, key, add, remove, waiters } or null. The ctx inside is a SNAPSHOT
  // taken when the first delta of this batch was queued.
  const bufRef   = useRef(null);
  const timerRef = useRef(null);
  const ctxRef   = useRef(null);
  // Refreshed every render, read only at CALL time (queue / one-shot send) --
  // never at send time, see the file header.
  ctxRef.current = { tableId, fieldId, rowId, pageId, widgetId };

  /** Send whatever is buffered right now. Call it before any write whose
   *  ordering matters (clear, replace, an undo replay) so buffered clicks cannot
   *  land after it. Resolves immediately when the buffer is empty. */
  const flushLinks = useCallback(() => _deliver(_take(bufRef, timerRef)), []);

  /** Buffer a delta and get back a promise for the batch it will ride in.
   *  A re-add cancels a pending remove of the same id and vice versa, so a
   *  double-click never sends contradictory deltas in one request. */
  const queueLinks = useCallback(({ add = [], remove = [] } = {}) => {
    const ctx = ctxRef.current;
    const key = _ctxKey(ctx);
    // A delta for a DIFFERENT row/field cannot join this batch: ship the pending
    // one against the row it was queued on, then open a fresh buffer.
    if (bufRef.current && bufRef.current.key !== key) _deliver(_take(bufRef, timerRef)).catch(() => {});
    if (!bufRef.current) bufRef.current = { ctx, key, add: [], remove: [], waiters: [] };
    const buf = bufRef.current;
    for (const id of add) {
      buf.remove = buf.remove.filter((x) => x !== id);
      if (!buf.add.includes(id)) buf.add.push(id);
    }
    for (const id of remove) {
      buf.add = buf.add.filter((x) => x !== id);
      if (!buf.remove.includes(id)) buf.remove.push(id);
    }
    const settled = new Promise((resolve, reject) => { buf.waiters.push({ resolve, reject }); });
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => { _deliver(_take(bufRef, timerRef)).catch(() => {}); }, LINK_BATCH_MS);
    return settled;
  }, []);

  /** Send a delta as its own request, after draining the buffer. Used by the
   *  one-shot actions and undo/redo replays, which want no debounce. The context
   *  is the one live at CALL time -- that is the row the user is acting on. */
  const sendLinks = useCallback(async (delta) => {
    const ctx = ctxRef.current;
    await flushLinks();
    const { add = [], remove = [] } = delta || {};
    if (!add.length && !remove.length) return null;
    return _post(ctx, add, remove);
  }, [flushLinks]);

  // Deliberately NO flush on a row switch: the pending batch already carries the
  // ctx it was queued with, so letting its own timer fire writes it to the right
  // row anyway. Flushing eagerly would only shorten the wait -- and it would make
  // the mismatch branch in queueLinks unreachable, i.e. untestable, which is how
  // this class of bug stayed invisible the first time.
  //
  // Unmounting mid-burst (navigation, record switch, layout change): fire the
  // pending delta without touching state -- the surface is gone, there is nothing
  // left to revert, and dropping it silently would lose the user's clicks.
  useEffect(() => () => {
    const buf = _take(bufRef, timerRef);
    if (!buf) return;
    if (buf.add.length || buf.remove.length) _post(buf.ctx, buf.add, buf.remove).catch(() => {});
    buf.waiters.forEach((w) => w.resolve(null));
  }, []);

  return { queueLinks, flushLinks, sendLinks };
}
