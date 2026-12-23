// SPDX-License-Identifier: AGPL-3.0-or-later
// api/linkOptionsIndex.js
// T991: ONE index fetch per linked-record COLUMN, not per row.
//
// The picker's index mode (T99) fetches the whole candidate set once and filters
// locally. The request -- and therefore the cache key -- carried the host row:
// `keep` (this row's own linked ids), `rowId` and `ctx`. `keep` alone differs in
// every row by definition, so every row of a linked column was a cache miss: N
// visible rows meant N fetches, N PG connections and N copies of an identical
// list. Measured on dev (2026-08-10, 8h of ordinary use): 216 index requests
// against 21 distinct column keys once rowId/keep/ctx were stripped -- one column
// alone fired 79 of them while scrolling, and the endpoint topped the slow-call
// list at 179ms avg.
//
// The row context is only ever needed when the server's candidate scope actually
// depends on the row: a developer link-filter with dynamic values (T111-S3a /
// T253), or any narrowing at all -- because when the set is narrowed, `keep`
// re-admits THIS row's own links. Who knows that? Only the server: the scope is
// assembled from the link-limit view plus a filter that may live in the page
// config, a record layout or a create form. Mirroring that rule in JS is exactly
// the drift trap of T876, so instead the server labels each index response
// (`X-Link-Index-Scope: static | row`) and this module remembers the label per
// column.
//
// Three states per column:
//   unknown -- the first caller probes WITH its row context; every other row
//              awaits that verdict instead of firing its own request.
//   static  -- one shared entry per column; keep/rowId/ctx are not even sent.
//   row     -- per-row entries exactly as before. Correctness wins; the waiters
//              simply proceed one round trip later.
//
// Single-flight is part of the point: two components mounting the same column
// within the same tick (and the same row hovered twice) used to fire two
// identical requests -- visible in the log as back-to-back duplicates.

import { loginHref } from '../state/loginReturn';   // T1957
// T2514: apiFetch, not a raw fetch: it sends the open snapshot, the draft flag and the
// reader's alphabet (T1994: the server orders the candidates with it), and it gives up in time.
import { apiFetch, tableWrites } from './client';

const TTL = 60_000; // 60s, unchanged from the picker's own cache

const _cache = new Map();    // cacheKey -> { data, t }
const _scope = new Map();    // columnKey -> 'static' | 'row'
const _inflight = new Map(); // cacheKey -> Promise<result>
const _probe = new Map();    // columnKey -> Promise<result> (scope not yet known)

// T2532: `writes` = tableWrites() of the LINKED table when the list was asked for. Your own
// edit there (a new name, a new or deleted record) makes the list old at once, not after TTL.
function readCache(key) {
  const e = _cache.get(key);
  if (!e) return null;
  if (Date.now() - e.t > TTL || e.writes !== tableWrites(e.linkTableId)) { _cache.delete(key); return null; }
  return e.data;
}
function writeCache(key, data, linkTableId, writes) { _cache.set(key, { data, t: Date.now(), linkTableId, writes }); }

// Everything the server uses to resolve the scope EXCEPT the host row. Two rows
// of one column share this; two widgets on one page do not (the developer filter
// is per widget instance).
function columnKey(req) {
  const surface = `${req.pageId ?? ''}:${req.widgetId ?? ''}:${req.layoutId ?? ''}:`
    + `${req.recordWidgetId ?? ''}:${req.formId ?? ''}:${req.draft ? 1 : 0}`;
  return `${req.brTableId ?? req.field}__${req.brFieldId ?? ''}__${surface}`;
}
// The host-row part: what made every row unique before.
function rowContextKey(req) {
  return `${req.keep ?? ''}__${req.rowId ?? ''}__${req.ctx ?? ''}`;
}

async function fetchIndex(req, withRow) {
  const params = new URLSearchParams();
  params.set('index', '1');
  if (req.pageId) params.set('pageId', req.pageId);
  if (req.widgetId) params.set('widgetId', req.widgetId);
  if (req.layoutId) params.set('layoutId', req.layoutId);
  if (req.recordWidgetId) params.set('recordWidgetId', req.recordWidgetId);
  // T948: formId is what tells the server to resolve the per-instance picker
  // filter against record_forms instead of record_layouts; draft reaches the
  // form's DRAFT namespace (interface_namespace still gates who may ask).
  if (req.formId) params.set('formId', req.formId);
  if (req.draft) params.set('draft', '1');
  if (withRow) {
    // Sent only while the scope is unknown or known to be row-dependent. Leaving
    // them out otherwise is not just cosmetic: it makes the request itself
    // identical across rows, so the log (and any future HTTP cache) can see it.
    if (req.keep) params.set('keep', req.keep);
    if (req.rowId != null) params.set('rowId', req.rowId);
    if (req.ctx) params.set('ctx', req.ctx);
  }
  const qs = `?${params.toString()}`;
  // T1497: there used to be a fallback to `/api/linked-options/${req.field}` here.
  // That route was removed on 2026-05-21 (NocoDB era), so the branch could only
  // ever 404 -- and the 404 surfaced as a generic `API 404`, which reads as "the
  // server is broken" when the truth is "this call was made without its table
  // context". Reachable, too: LinkedRecordCell passes brTableId/brFieldId only
  // when brSourceId is set. So it fails LOUDLY and as itself now; the single
  // real caller (LinkedRecordPicker) always has both.
  if (!req.brTableId || !req.brFieldId) {
    throw new Error('link index needs brTableId and brFieldId (got '
      + `${req.brTableId ?? 'undefined'}/${req.brFieldId ?? 'undefined'})`);
  }
  const url = `/api/baserow/tables/${req.brTableId}/links/${req.brFieldId}/options${qs}`;
  const res = await apiFetch(url, { noOfflineReport: true });
  if (res.status === 401) {
    window.location.href = loginHref();
    const err = new Error('unauthorized');
    err.unauthorized = true;
    throw err;
  }
  if (!res.ok) throw new Error(`API ${res.status}`);
  const data = await res.json();
  // Fail closed: only an explicit `static` label makes a payload shareable across
  // rows. A missing header -- an older backend, a proxy that strips it -- falls
  // back to today's per-row behaviour instead of silently widening a scoped
  // candidate set.
  const scope = res.headers.get('X-Link-Index-Scope') === 'static' ? 'static' : 'row';
  return { data, scope };
}

// Runs one request and files the result under the key it is actually valid for.
// Returns { data, scope, forRowKey } where forRowKey is the row this payload was
// resolved for, or null when it does not depend on any row.
async function runFetch(req, colKey, rowKey, withRow) {
  const writes = tableWrites(req.linkTableId);
  const { data, scope } = await fetchIndex(req, withRow);
  _scope.set(colKey, scope);
  if (scope === 'static') {
    writeCache(colKey, data, req.linkTableId, writes);
    return { data, scope, forRowKey: null };
  }
  if (withRow) {
    writeCache(`${colKey}__${rowKey}`, data, req.linkTableId, writes);
    return { data, scope, forRowKey: rowKey };
  }
  // We assumed the column was row-agnostic and the server says otherwise (the
  // developer added a dynamic condition mid-session). This payload was resolved
  // WITHOUT a row, so it is valid for nobody -- do not cache it. The caller sees
  // an unusable result, the scope is now 'row', and the next pass fetches
  // properly.
  return { data, scope, forRowKey: null };
}

const usable = (r, rowKey) => r.scope === 'static' || r.forRowKey === rowKey;

/**
 * Load the candidate index for one link field. Resolves to the array of
 * { id, label, search } the picker filters locally.
 */
export async function loadLinkIndex(req) {
  const colKey = columnKey(req);
  const rowKey = rowContextKey(req);

  // Bounded: each pass either returns or learns something (the scope becomes
  // known, or flips). Four is far more than the two transitions that exist.
  for (let pass = 0; pass < 4; pass++) {
    const scope = _scope.get(colKey);

    if (scope === undefined) {
      const running = _probe.get(colKey);
      if (running) {
        // Somebody is already asking. Waiting costs one round trip; firing our
        // own costs a PG connection per visible row, which is the whole bug.
        await running.catch(() => {});
        continue;
      }
      const p = runFetch(req, colKey, rowKey, true);
      _probe.set(colKey, p);
      p.catch(() => {}).then(() => { if (_probe.get(colKey) === p) _probe.delete(colKey); });
      const r = await p;
      if (usable(r, rowKey)) return r.data;
      continue;
    }

    const key = scope === 'static' ? colKey : `${colKey}__${rowKey}`;
    const hit = readCache(key);
    if (hit) return hit;

    let p = _inflight.get(key);
    if (!p) {
      p = runFetch(req, colKey, rowKey, scope !== 'static');
      _inflight.set(key, p);
      p.catch(() => {}).then(() => { if (_inflight.get(key) === p) _inflight.delete(key); });
    }
    const r = await p;
    if (usable(r, rowKey)) return r.data;
  }

  // The scope kept flipping under us (a filter being edited live). Answer this
  // one caller correctly and cache nothing.
  const { data } = await fetchIndex(req, true);
  return data;
}

/**
 * Synchronous cache peek, so a warm picker still opens without a spinner --
 * awaiting even an already-resolved promise would defer setResults by a
 * microtask, and the instant open is exactly what T99/T154 bought.
 */
export function peekLinkIndex(req) {
  const colKey = columnKey(req);
  const scope = _scope.get(colKey);
  if (scope === undefined) return null;
  return readCache(scope === 'static' ? colKey : `${colKey}__${rowContextKey(req)}`);
}

/**
 * Drop every cached candidate list. Called when a record is created in a linked
 * table: that new record IS a new candidate, and with a shared per-column entry
 * no per-row key changes any more to force the refetch the way `keep` used to.
 * The scope labels survive -- creating a row does not change who filters what.
 */
export function dropLinkIndexCache() {
  _cache.clear();
}
