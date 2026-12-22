// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aggregateBatch.js
// T984 S5: transport-level batching for SINGLE-mode StatTile aggregates.
//
// Every single-source StatTile used to issue its own GET /api/widget-aggregate;
// all tiles on a page mount in the same render tick, so one screen fired 20+
// HTTP requests carrying 20+ backend threadpool threads (2026-08-10 incident
// window: 22 aggregate GETs in 80s from ONE browser). The T218 S1 gate caps
// concurrency at 4 but cannot collapse volume. This module can: callers that
// arrive within one flush window (FLUSH_MS) are folded into ONE
// POST /api/widget-aggregate/batch and fanned back out by index. The backend
// runs each item through the exact single-GET code path with the item's OWN
// pageId/widgetId, so per-widget role gating is unchanged.
//
// Backpressure here is strictly stronger than the gate for this path, so
// callers bypass withAggregateGate: at most ONE batch request is in flight
// browser-wide; requests arriving while it flies accumulate into the NEXT
// batch. Identical queries inside a window share one slot (key = param
// string), which also gives per-tile burst coalescing (poll + SSE +
// visibilitychange landing in the same window = one query on the wire).
//
// Error parity with the single GET: a per-item {error, status} rejects that
// caller's promise with Error(message) + .status; a transport failure of the
// batch POST rejects every caller with the apiPost error (isDbError intact),
// so StatTile's existing catch branches behave unchanged.
import { apiPost } from '../api/client';

const FLUSH_MS = 40;
const MAX_BATCH = 40;   // mirrors _BATCH_MAX_QUERIES server-side

let _pending = [];            // [{ key, query, silent, resolvers: [{resolve, reject}] }]
const _byKey = new Map();     // key -> pending entry (only while not yet flushed)
let _timer = null;
let _inFlight = false;

function _keyOf(q) {
  // T1032: the record-scope triple MUST be part of the identity — two tiles on
  // different host rows of the same table are different queries; without these
  // keys they would share one batch slot and render the same value.
  return [q.tableId, q.aggregation, q.field, q.where, q.filters, q.pageId, q.widgetId,
          q.hostTable, q.hostRow, q.linkField]
    .map(v => (v == null ? '' : String(v))).join('\u0000');
}

function _flush() {
  _timer = null;
  if (_inFlight || !_pending.length) return;
  const batch = _pending.splice(0, MAX_BATCH);
  for (const e of batch) _byKey.delete(e.key);
  _inFlight = true;
  // T1451: a batch is ONE request, so it has ONE offline posture, and the
  // members disagree -- a StatTile wants a failed read to raise the
  // "Reconnecting…" overlay, an Alert board polling in the background does
  // not. Report iff at least one member would have reported ALONE: every
  // caller then gets what its own GET gave it, or louder, never quieter.
  const silent = batch.every(e => e.silent);
  apiPost('/api/widget-aggregate/batch', { queries: batch.map(e => e.query) },
          { noOfflineReport: silent })
    .then(r => {
      const results = (r && r.results) || [];
      batch.forEach((e, i) => {
        const item = results[i];
        if (item && item.error) {
          const err = new Error(item.error);
          err.status = item.status;
          e.resolvers.forEach(rs => rs.reject(err));
        } else {
          e.resolvers.forEach(rs => rs.resolve(item || {}));
        }
      });
    })
    .catch(err => { batch.forEach(e => e.resolvers.forEach(rs => rs.reject(err))); })
    .finally(() => {
      _inFlight = false;
      if (_pending.length) _schedule();
    });
}

function _schedule() {
  if (_timer == null) _timer = setTimeout(_flush, FLUSH_MS);
}

// batchedAggregateGet(query, opts) -> Promise resolving with the same payload
// shape as apiGet('/api/widget-aggregate?...'): { value, fieldMeta }.
// opts.noOfflineReport mirrors the apiGet option (T1451): a background poller
// asks not to raise the offline overlay on a transient miss. It is a request,
// not a guarantee -- see _flush: a batch stays silent only if EVERY member
// asked for silence.
export function batchedAggregateGet(query, opts = {}) {
  const silent = !!opts.noOfflineReport;
  return new Promise((resolve, reject) => {
    const key = _keyOf(query);
    let entry = _byKey.get(key);
    if (!entry) {
      entry = { key, query, silent, resolvers: [] };
      _byKey.set(key, entry);
      _pending.push(entry);
    } else {
      entry.silent = entry.silent && silent;
    }
    entry.resolvers.push({ resolve, reject });
    _schedule();
  });
}
