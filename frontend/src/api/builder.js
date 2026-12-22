// SPDX-License-Identifier: AGPL-3.0-or-later
// api/builder.js -- T2153: the design-time / owner-config half of the Baserow data layer,
// carved out of api/baserow.js (900/900 lines). Record layouts and forms, manual orders,
// field-meta overlay, conditional rollups, AI-fill endpoints, database provisioning.
// Direction is ONE way: this file imports baserow.js (the session schema cache lives there,
// next to getBrFields), never the reverse.

import { apiGet, apiPost, apiPut, apiFetch } from './client';
import { withDraft } from '../state/interfaceView';
import { signalInterfaceDirty } from '../state/interfaceDirty';
import { _schemaCached, _schemaInvalidate } from './baserow';

/** Owner: attach an additional base to the tenant — create a new empty base
 *  (name) or connect an existing UNASSIGNED base (app_id). Returns
 *  {ok,mode,app_id,...}; throws Error(serverMessage) on failure. T38-S5. */
export async function addDatabase({ name = '', app_id = null } = {}) {
  const body = app_id != null ? { app_id } : { name };
  const res = await apiFetch('/api/provision/database', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail || data?.error || 'Failed to add database');
  return data;
}

/** Owner: DETACH an extra base from the tenant — removes the association only,
 *  the Baserow base and its data survive and can be re-connected later by id.
 *  The primary (home) base is refused server-side. Returns {ok,app_id,bases,
 *  max_databases}; throws Error(serverMessage) on failure. T1145. */
export async function detachDatabase(appId) {
  const res = await apiFetch('/api/provision/database/detach', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ app_id: appId }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail || data?.error || 'Failed to detach database');
  return data;
}

/** Owner: start a WRITABLE clone of one of the tenant's own bases via
 *  Baserow's native duplicate job (T30). Returns {ok, job_id, source_app_id};
 *  the clone consumes a database slot when it finishes. */
export async function cloneDatabase(sourceAppId) {
  const res = await apiFetch('/api/provision/database/clone', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_app_id: sourceAppId }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail || data?.error || 'Failed to start duplicate');
  return data;
}

/** Poll a clone job (T30). Returns {state, progress} while running; on
 *  'finished' the base is attached server-side and {app_id, name} come back. */
export async function cloneDatabaseStatus(jobId) {
  const res = await apiFetch(`/api/provision/database/clone-status/${jobId}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail || data?.error || 'Duplicate failed');
  return data;
}

// Record-detail layouts (E1). Per-table designed layouts; normalize-on-GET.
// Cached (see _schemaCached above): keyed on the FULL url so the owner's
// draft/live read-namespace switch never crosses cache entries.
// T1082: `opts.draft` forces the DRAFT namespace regardless of the UI's read
// namespace. An EDIT surface (the Record layouts manager) has to read the store
// its PUT is validated against -- PUT always writes the draft, live is
// publish-only -- otherwise in Live / View-As it reads the live snapshot, sends
// that `baseRev`, and every save on a tenant whose draft has moved on comes back
// 409 stale_collection (the sandbox 938 proof: live rev 2, draft rev 6). Same
// rule saveRecordLayoutDesign below has followed since T897. Readers (record
// detail, pickers) keep withDraft(): they show whichever namespace the UI is in.
export const getRecordLayouts = (tableId, opts = {}) => {
  const url = opts.draft ? `/api/record-layouts/${tableId}?draft=1` : withDraft(`/api/record-layouts/${tableId}`);
  return _schemaCached(`layouts:${tableId}:${url}`, () => apiGet(url));
};
// Owner-only write of the whole {_v,tableId,layouts[]} envelope (E1 S3).
// T897: `allowEmpty` is the caller ASSERTING that an empty layouts[] is intended
// (the designer deleting the last one). Without it the server answers 409 rather
// than let a whole-envelope PUT quietly delete everything -- an envelope write
// carries no evidence of intent, so "the user deleted the last layout" and "the
// client computed [] from a read that failed" arrive looking identical.
// T1025 S2: `baseRev` is the collection revision the caller READ. The server
// refuses (409 stale_collection) when storage has moved past it, instead of
// letting a minutes-old snapshot silently undo whoever saved in between -- a
// whole-envelope PUT cannot tell "the user deleted this layout" from "this
// client never learned it exists". Omit it and the write behaves as before.
const _collQs = (opts) => {
  const q = [];
  if (opts.allowEmpty) q.push('allowEmpty=1');
  if (Number.isInteger(opts.baseRev)) q.push(`baseRev=${opts.baseRev}`);
  return q.length ? `?${q.join('&')}` : '';
};
// Tag the refusal so a caller can say "your change is still here, reload and
// re-apply" rather than dumping a raw error into the UI.
const _tagStale = (e) => {
  if (e?.code === 'stale_collection') e.isStaleCollection = true;
  throw e;
};
export const putRecordLayouts = async (tableId, body, opts = {}) => {
  const r = await apiPut(`/api/record-layouts/${tableId}${_collQs(opts)}`, body).catch(_tagStale);
  _schemaInvalidate(`layouts:${tableId}:`);   // drop cached GETs (see _schemaCached)
  signalInterfaceDirty();   // unpublished interface change -> light Publish badge
  return r;
};
// Record create-forms (F8 Slice B / F9). Same shape as layouts; forms[] envelope.
// T1082: `opts.draft` as on getRecordLayouts -- the Forms tab of the manager
// edits the draft, so it reads the draft.
export const getRecordForms = (tableId, opts = {}) =>
  apiGet(opts.draft ? `/api/record-forms/${tableId}?draft=1` : withDraft(`/api/record-forms/${tableId}`));
// T928: the PUBLISHED list, deliberately WITHOUT withDraft(). A public link is
// rendered for an anonymous client out of the LIVE namespace, so this -- not the
// draft list above -- is the set of forms a link can actually be minted against.
// The two differ until Publish, and the picker has to know which is which.
export const getPublishedRecordForms = (tableId) => apiGet(`/api/record-forms/${tableId}`);
export const putRecordForms = async (tableId, body, opts = {}) => {
  const r = await apiPut(`/api/record-forms/${tableId}${_collQs(opts)}`, body).catch(_tagStale);
  signalInterfaceDirty();   // unpublished interface change -> light Publish badge
  return r;
};

// Manual row orders (T195). Per-table named orders, each bound to a visible
// decimal Baserow field holding row positions. Owner-only write; a PUT may
// create/delete Baserow fields, so it also signals a schema change.
export const getManualOrders = (tableId) => apiGet(withDraft(`/api/manual-orders/${tableId}`));
export const putManualOrders = async (tableId, body) => {
  const r = await apiPut(`/api/manual-orders/${tableId}`, body);
  signalInterfaceDirty();
  window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } }));
  window.dispatchEvent(new CustomEvent('edablo:manual-orders-changed', { detail: { tableId } }));
  return r;
};

// In-place save of ONE layout's design ({grid,widgets,headerGrid,headerWidgets})
// without opening the Manager: load the draft envelope, merge the design into the
// matching layout, then PUT the whole envelope back. Used by the embedded record-
// detail designer autosave. Always reads from draft (?draft=1) so the base state
// is always the draft regardless of the current UI read-namespace.
// T2196 #5: the revision an OPEN embedded designer last saw. Reading the revision
// again right before the PUT meant a designer opened an hour ago, holding an old
// copy of a layout, wrote over somebody else's save without the 409 that exists for
// exactly that. A session pins the revision at open (and moves it only with the
// designer's OWN saves), so a save over a newer one is refused and says so.
const _designRev = new Map();
export const beginLayoutDesignSession = async (tableId) => {
  try {
    const key = String(tableId), cur = _designRev.get(key);
    if (cur) { cur.n += 1; return; }   // a second designer on the table shares the first one's pin
    const res = await apiGet(`/api/record-layouts/${tableId}?draft=1`);
    if (Number.isInteger(res?._rev)) _designRev.set(key, { rev: res._rev, n: 1 });
  } catch { /* no pin: the save falls back to the revision it reads itself */ }   // silent-ok: a failed read only loses the extra guard, the save still validates
};
export const endLayoutDesignSession = (tableId) => {
  const cur = _designRev.get(String(tableId));
  if (cur && --cur.n <= 0) _designRev.delete(String(tableId));   // the pin goes with the LAST designer
};
export const saveRecordLayoutDesign = async (tableId, layoutId, design) => {
  const res = await apiGet(`/api/record-layouts/${tableId}?draft=1`);
  // T897: a read that did not come back with an envelope is UNKNOWN, never
  // "empty". Deriving the next list from that emptiness and PUTting it replaces
  // every stored layout with nothing -- the 2026-08-06 incident, where a
  // sub-second 401 turned a 196 KB layout into {"layouts": []}. A failed read
  // aborts the write; the caller surfaces the error and the draft stays intact.
  if (!Array.isArray(res?.layouts)) {
    const e = new Error('Could not read the saved layouts -- nothing was saved');
    e.isStaleRead = true;
    throw e;
  }
  const next = res.layouts.map(l =>
    l.layoutId === layoutId ? { ...l, ...design } : l
  );
  // The layout being designed missing from the envelope means the read and the
  // designer disagree about what exists (deleted elsewhere, or a stale id): the
  // PUT would drop this design silently, so refuse instead.
  if (!next.some(l => l.layoutId === layoutId)) {
    const e = new Error('That layout is no longer in the saved list -- nothing was saved');
    e.isStaleRead = true;
    throw e;
  }
  // T1025 S2: this read is what the write is based on, so its revision is the
  // base the server checks against. The window between the two is milliseconds,
  // which is exactly the point -- the incident this guards against is a snapshot
  // held for MINUTES by a tab nobody closed.
  const key = String(tableId);
  const pin = _designRev.get(key);
  const out = await putRecordLayouts(tableId, { layouts: next }, { baseRev: pin ? pin.rev : res?._rev });
  if (pin && Number.isInteger(out?.rev)) pin.rev = out.rev;
  return out;
};

/** Panel-side field property overlay (E18 S0/S2). Any authenticated role may read
 *  (widgets need displayLabel / linkReplacementText to render). Fail-open: always
 *  returns an object; callers should .catch(() => ({})) for extra safety. */
export const getFieldMeta = (tableId) =>
  _schemaCached(`fmeta:${tableId}`, () => apiGet(`/api/field-meta/${tableId}`));

/** Owner-only write of the whole field-meta envelope for a table (E18 S2).
 *  body = {fields: {"field_XXXX": {displayLabel?, linkReplacementText?, ...}}} */
export const putFieldMeta = async (tableId, body, opts = {}) => {
  const r = await apiPut(`/api/field-meta/${tableId}`, body, opts);   // opts: T2116 provenance headers
  _schemaInvalidate(`fmeta:${tableId}`);   // drop cached GETs (see _schemaCached)
  return r;
};

/** T24/T25 AI field fill. fieldIds=[] -> config mode (server reads each field's
 *  persisted ai_fill; one source per call -> the caller groups by source).
 *  extra = optional inline-mode body ({source, prompt, instructions}) used by
 *  the T25 WCP extraction mapping. Returns
 *  {values, errors, nulls, model}. Values are field_XXXX-keyed and already in
 *  PATCH shape — the caller writes them through the normal data path so undo /
 *  flash / SSE all apply. */
export const aiFillFields = (tableId, rowId, fieldIds = [], extra = null) =>
  apiPost('/api/ai/fill-fields', { tableId, rowId, fieldIds, ...(extra || {}) });

/** T24 per-cell AI provenance (cosmetic "AI computed" marker).
 *  GET -> {tableId, cells:{rowId:[field_XXXX,...]}}. */
export const getAiProvenance = (tableId) =>
  apiGet(`/api/ai/provenance?tableId=${encodeURIComponent(tableId)}`);

/** Mark (op='set') or clear (op='clear') AI provenance for cells on one row.
 *  Best-effort / cosmetic — never gates data. */
export const setAiProvenance = (tableId, rowId, fields = [], op = 'set') =>
  apiPost('/api/ai/provenance', { tableId, rowId, fields, op });

/** T9 conditional rollups (Airtable-style filtered rollup/count). GET returns
 *  {rollups, status} where status[] re-evaluates broken-state + a fresh formula
 *  preview against the live schema. PUT writes the whole {rollups:[...]} sidecar
 *  and (re)generates the underlying Baserow Formula field for every entry. */
export const getConditionalRollups = (tableId) => apiGet(`/api/raw/tables/${tableId}/conditional-rollups`);
/** T709: {supported: true|false|null, reason} -- can this Baserow keep a joined rollup sorted? */
export const getRollupSortSupport = (tableId) => apiGet(`/api/raw/tables/${tableId}/rollup-sort-support`);
export const putConditionalRollups = (tableId, body) =>
  // Baserow recomputes the generated formula field across every row on save; on
  // a large table that runs well past the 15s default -> a false client "Request
  // timed out" while the write completes server-side. Give it the same long
  // ceiling as schema writes and keep the offline overlay out of it.
  apiPut(`/api/raw/tables/${tableId}/conditional-rollups`, body, { timeoutMs: 150_000, noOfflineReport: true });
