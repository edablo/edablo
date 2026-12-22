// SPDX-License-Identifier: AGPL-3.0-or-later
// api/recordCache.js — small LRU + stale-while-revalidate cache for single
// record fetches (perf: sub-second record switching in master-detail / modal,
// Airtable-style).
//
// Why a SEPARATE explicit cache instead of caching getBrRecord at the source:
// getBrRecord has callers that MUST bypass any cache (useRecordLiveSync refetches
// on an SSE change event -- serving a cached copy there would defeat live sync;
// RowPickerPopover / RecordLayoutDesigner want the freshest row). Only the
// record-detail read path (RecordLayoutEngine) opts in, via getRecordSWR:
//   fresh cache hit  -> { fast: cachedPromise, fresh: networkPromise }
//                       caller commits `fast` immediately (instant paint) and
//                       re-commits `fresh` when it lands (revalidate).
//   miss / stale     -> { fast: networkPromise, fresh: null }
// prefetchRecord() warms the cache (master-detail list neighbours) and no-ops
// when a fresh entry already exists. Entries are promises, so an in-flight
// prefetch and a click on the same record share ONE request.
//
// Consumers must NOT mutate the resolved record object (RecordLayoutEngine
// clones before its role-strip `delete`). Rejected fetches are evicted
// immediately -- a failure is never cached.

import { getBrRecord } from './baserow';

const MAX_ENTRIES = 40;
const TTL_MS = 30_000;

const store = new Map();   // key -> { t, p }  (Map insertion order = LRU order)

const keyOf = (tableId, rowId, pageId, widgetId) =>
  `${tableId}:${rowId}:${pageId ?? ''}:${widgetId ?? ''}`;

const isFresh = (e) => !!e && (Date.now() - e.t) < TTL_MS;

function put(key, entry) {
  store.delete(key);              // refresh LRU position
  store.set(key, entry);
  if (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value;
    if (oldest !== undefined) store.delete(oldest);
  }
}

function fetchInto(key, tableId, rowId, pageId, widgetId, silent = false) {
  const p = getBrRecord(tableId, rowId, pageId, widgetId, silent ? { silent: true } : {});
  const entry = { t: Date.now(), p };
  put(key, entry);
  p.catch(() => { if (store.get(key) === entry) store.delete(key); });
  return p;
}

/** Warm the cache. No-op when a fresh entry (or in-flight fetch) exists.
 *  Always silent -- a prefetch failure must never raise the offline overlay. */
export function prefetchRecord(tableId, rowId, pageId = null, widgetId = null) {
  if (tableId == null || rowId == null) return;
  const key = keyOf(tableId, rowId, pageId, widgetId);
  if (isFresh(store.get(key))) return;
  fetchInto(key, tableId, rowId, pageId, widgetId, true).catch(() => {});
}

/** Stale-while-revalidate read. Always returns { fast, fresh } (fresh may be null). */
export function getRecordSWR(tableId, rowId, pageId = null, widgetId = null) {
  const key = keyOf(tableId, rowId, pageId, widgetId);
  const e = store.get(key);
  if (isFresh(e)) {
    // Serve the cached promise instantly; revalidate SILENTLY in the background
    // (a stale-revalidate failure must not raise the offline overlay -- the
    // already-shown `fast` copy is still valid) so the displayed record
    // converges to server truth within one roundtrip.
    const fresh = fetchInto(key, tableId, rowId, pageId, widgetId, true);
    return { fast: e.p, fresh };
  }
  // Cache miss = the user is waiting on THIS record: foreground fetch, reports
  // offline normally so a real outage still surfaces.
  return { fast: fetchInto(key, tableId, rowId, pageId, widgetId, false), fresh: null };
}

/** Store a known-fresh record (e.g. delivered by SSE live sync). */
export function primeRecord(tableId, rowId, pageId, widgetId, rec) {
  if (tableId == null || rowId == null || !rec) return;
  put(keyOf(tableId, rowId, pageId, widgetId), { t: Date.now(), p: Promise.resolve(rec) });
}

/** Drop every cached variant of one record (any pageId/widgetId context). */
export function invalidateRecord(tableId, rowId) {
  const prefix = `${tableId}:${rowId}:`;
  for (const k of store.keys()) if (k.startsWith(prefix)) store.delete(k);
}
