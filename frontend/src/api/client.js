// SPDX-License-Identifier: AGPL-3.0-or-later
// api/client.js — bazowy wrapper fetch dla wszystkich requestów API
import { noteDroppedConditions } from '../state/droppedConditions';   // T2301
import { previewRespond } from './previewData';
import { assertApiPath } from '../utils/apiPath';   // T2693
import { mayHoldLinks, noteFileLinks } from '../state/fileLinks';   // T2615
import { COLLATION_LOCALE } from '../utils/sortingFns';   // T1101: reader's alphabet, sent on every request
import { clearInterfaceMode, isReadDraft } from '../state/interfaceView';   // T2232: isReadDraft
import i18next from '../i18n';
import { loginHref } from '../state/loginReturn';
import { readSessionJSON, writeSessionJSON, removeSessionKey, SNAPSHOT_KEY as _SNAP_KEY } from '../utils/storage';   // T2413: raw sessionStorage threw in private windows
import { showToast } from '../utils/toast';

// T2396: the zone this viewer reads clocks in; '' when the browser cannot say.
const VIEWER_TZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch { return ''; } })();

// A 401 means the session ended (expired/revoked) WITHOUT going through the
// explicit logout() flow — which is the ONLY caller of clearInterfaceMode. Tear
// down the same session-scoped UI state logout does (interface-mode markers:
// _preview / edablo_iface_mode / edablo_read_draft) before bouncing to /login, so a
// stale 'Designer' choice (_preview='0') can't survive into the next sign-in and
// re-enable edit mode on a "fresh" login. Stays a full-document navigation so the
// providers re-init clean.
function _redirectToLogin() {
  clearInterfaceMode();
  window.location.href = loginHref();   // T1957: back to this page after sign-in
}

// T897: a 401 must never look like DATA. Every verb below starts the redirect to
// /panel/login AND throws this error, because returning null let callers written
// as `res?.list ?? []` read "the session blinked" as "the server said empty" --
// on 2026-08-06 a sub-second 401 on the record-layout designer's autosave GET was
// mapped to an empty list and PUT straight back over a 196 KB configuration.
// isAuthRedirect marks it expected-and-already-handled: telemetry drops it
// (observability/sentry.js) and no caller needs to render it, because the page is
// already leaving. A caller that legitimately tolerates "not logged in" must use
// raw apiFetch and read res.status itself (see api/auth.js getMe).
function _authRedirectError(path) {
  const e = new Error("Session expired -- redirecting to sign in");
  e.status = 401;
  e.isAuthRedirect = true;
  e.path = path;
  return e;
}

// DB error reporter — registered by DbHealthContext on mount
let _dbErrorReporter = null;
export const setDbErrorReporter = (fn) => { _dbErrorReporter = fn; };
function _notifyDbError(status) {
  // "network" = fetch rejected (refused/DNS/offline) or our own request timeout.
  if (status === "network" || [502, 503, 504].includes(status)) _dbErrorReporter?.(status);
}

// T34 S3: the server is language-agnostic — 422 bodies carry {code, params}
// instead of a rendered sentence (backend/validate.py, backend/baserow_admin.py
// _humanize_br_error). This resolves a single such payload into a display-ready
// string via i18next (namespace-less dotted key -> nested under `errors` in
// common.json), so every existing consumer of err.fieldErrors/err.message keeps
// receiving plain strings unchanged. Unmapped/unknown codes (e.g. Baserow
// passthrough) fall back to params.message (today's raw text) or the bare code.
// T1596: exported, not copied. The anonymous public-form transport
// (api/publicLinks.js) needs the SAME code -> sentence resolution, and a second
// copy of it is a second place for the errors.* contract to drift.
export function resolveErrPayload(payload) {
  if (payload && typeof payload === "object" && typeof payload.code === "string") {
    const params = payload.params || {};
    return i18next.t(`errors.${payload.code}`, { ...params, defaultValue: params.message ?? payload.code });
  }
  return typeof payload === "string" ? payload : null;
}

// T1907: a per-field 422 detail {fieldTitle: {code,params}|string} -> the display
// strings AND the code per field, so a caller can branch on the CAUSE (not_unique)
// without parsing the sentence. Shared by _throwApiError and jsonOrThrowQuiet.
function resolveFieldErrors(detail) {
  const resolved = {};
  const codes = {};
  for (const [k, v] of Object.entries(detail || {})) {
    resolved[k] = resolveErrPayload(v) ?? String(v);
    if (v && typeof v === "object" && typeof v.code === "string") codes[k] = v.code;
  }
  return { resolved, codes };
}

// JSON-or-throw for row writes that handle their own failures (optimistic rollback +
// toast) and so must NOT raise the offline overlay the way _throwApiError does.
export const jsonOrThrowQuiet = async (res) => {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    let fe = null;
    try {
      const b = await res.json();
      // T1907: a per-field 422 ({Name: {code: 'not_unique'}}) resolves like every other
      // write (_throwApiError) instead of reaching the toast as raw JSON.
      if (res.status === 422 && b?.detail && typeof b.detail === 'object' && typeof b.detail.code !== 'string') fe = resolveFieldErrors(b.detail);
      if (fe) msg = Object.values(fe.resolved)[0] ?? msg;
      else if (res.status !== 422 && b?.detail && typeof b.detail === 'object' && typeof b.detail.code === 'string') msg = resolveErrPayload(b.detail) || msg;   // T2150
      else if (b?.detail) msg = typeof b.detail === 'string' ? b.detail : JSON.stringify(b.detail);
    } catch { /* non-JSON error body */ }
    const e = new Error(msg); e.status = res.status;
    if (fe) { e.fieldErrors = fe.resolved; e.fieldCodes = fe.codes; }
    throw e;
  }
  return res.json().catch(() => ({}));
};

// Throw a rich Error from a non-OK response. For HTTP 422 (write-time field
// validation) the body is { detail: { fieldTitle: message|{code,params} } }
// (per-field, backend/validate.py) OR { detail: {code,params} } (single error,
// e.g. schema/admin ops via _humanize_br_error) — expose a STRING map as
// err.fieldErrors either way so callers can surface it inline on the offending
// cell without knowing about the code contract.
async function _throwApiError(res) {
  _notifyDbError(res.status);
  let body = null;
  try { body = await res.json(); } catch {}
  const detail = body?.detail ?? body?.error ?? null;
  // T2150: a coded detail on a non-422 (423 maintenance) resolves in the user's language
  // instead of reaching the toast as the server's English sentence or "API 423".
  if (res.status !== 422 && detail && typeof detail === "object" && typeof detail.code === "string") {
    const e = new Error(resolveErrPayload(detail) || `API ${res.status}`);
    e.status = res.status;
    e.code = detail.code;
    e.params = detail.params;   // T2466: the snapshot dialog names the date of the restore
    throw e;
  }
  if (res.status === 422 && detail && typeof detail === "object") {
    if (typeof detail.code === "string") {
      const msg = resolveErrPayload(detail) || `API ${res.status}`;
      const e = new Error(msg);
      e.status = 422;
      e.fieldErrors = { _general: msg };
      throw e;
    }
    const { resolved, codes } = resolveFieldErrors(detail);
    const first = Object.values(resolved)[0];
    const e = new Error(typeof first === "string" ? first : `API ${res.status}`);
    e.status = 422;
    e.fieldErrors = resolved;
    e.fieldCodes = codes;
    e.detail = detail;   // T2150: callers that know a list shape ({problems:[...]}, TemplatePickerModal) read it raw
    throw e;
  }
  // A structured error the backend raised on purpose: {error: "<code>", message,
  // ...}. Without this branch an object detail falls through to the generic throw
  // below and the user reads "API 409" while the server was holding a sentence
  // explaining exactly what happened (T1025 stale_collection, T897
  // collection_emptied). The code travels on e.code so a caller can branch on the
  // CAUSE instead of parsing prose.
  if (detail && typeof detail === "object" && typeof detail.error === "string") {
    const e = new Error(typeof detail.message === "string" ? detail.message : detail.error);
    e.status = res.status;
    e.code = detail.error;
    e.detail = detail;
    throw e;
  }
  const e = new Error(typeof detail === "string" ? detail : `API ${res.status}`);
  e.status = res.status;
  if ([502,503,504].includes(res.status)) e.isDbError = true;
  throw e;
}

// Parse a JSON body defensively. An OK (2xx) response can still arrive with an
// empty or truncated body when the backend is SIGKILLed mid-stream during a
// restart/deploy (fast-stop): Caddy forwards the 200 headers, then the socket
// closes before the body lands. A bare res.json() would throw
// "Unexpected end of JSON input" — which is NOT flagged isDbError, so it leaks as
// raw red text into every widget (e.g. StatTile tiles) and never triggers the
// offline overlay. Treat it as a transient connection blip instead:
//   empty body            -> null (graceful; next poll refills)
//   non-empty-unparseable -> quiet isDbError so the offline overlay owns the UX.
async function _parseJson(res, noOfflineReport = false, source = null) {
  let text;
  try { text = await res.text(); }
  catch (e) {
    // Body-read cancelled by an AbortController (navigation away / component
    // unmount mid-fetch) is NOT a connection blip -- rethrow as-is so callers'
    // `e?.name === 'AbortError'` guards (e.g. useTableData.jsx loadBrData) can
    // swallow it silently instead of logging a false console error and
    // triggering the offline overlay below.
    if (e?.name === "AbortError") throw e;
    // T1351: our OWN deadline firing during the body read arrives here already
    // named ("Request timed out", isTimeout) and already reported. Re-wrapping it
    // as "Connection interrupted" would lose the one bit that separates a
    // client-side deadline from a truncated response -- and would report twice.
    if (e?.isTimeout) throw e;
    if (!noOfflineReport) _notifyDbError("network");
    const err = new Error("Connection interrupted"); err.isDbError = true; throw err;
  }
  if (!text) return null;
  try {
    const json = JSON.parse(text);
    if (mayHoldLinks(text)) noteFileLinks(json, source);   // T2615: the page keeps its file links alive
    return json;
  }
  catch { if (!noOfflineReport) _notifyDbError("network"); const e = new Error("Connection interrupted"); e.isDbError = true; throw e; }
}
// Snapshot mode — when browsing a read-only data snapshot, every request
// carries X-EDABLO-Snapshot so the backend redirects reads to the frozen schema.
// State lives in sessionStorage so it survives the reload used to (re)apply it.
let _snapshotHeader = null;
{
  const _s = readSessionJSON(_SNAP_KEY, null);
  if (_s && _s.schema) _snapshotHeader = _s.schema;
}

// T2232: read per request -- the flag is reconciled from /me on every load.
function _readDraftHeader() {
  return isReadDraft() ? { "X-Edablo-Read-Draft": "1" } : {};
}

export function getActiveSnapshot() {
  return readSessionJSON(_SNAP_KEY, null);
}
export function enterSnapshot(snap) {
  writeSessionJSON(_SNAP_KEY, {
    id: snap.id, schema: snap.schema_name, label: snap.label, created_at: snap.created_at,
  });
  // T2413: the state has to survive the reload below. Storage blocked (private
  // window, site data off) -> say so instead of reloading into LIVE data.
  if (readSessionJSON(_SNAP_KEY, null)?.schema !== snap.schema_name) {
    showToast('Browser storage is blocked, so the snapshot cannot be opened in this window.');
    return;
  }
  _snapshotHeader = snap.schema_name;
  window.location.reload();
}
export function exitSnapshot() {
  removeSessionKey(_SNAP_KEY);
  _snapshotHeader = null;
  window.location.reload();
}

// Default per-request timeout (ms). Pass { timeoutMs: 0 } (or null) to disable —
// needed for large FormData uploads. A timeout aborts the request and is treated
// as a network/offline condition (overlay shown via _notifyDbError("network")).
// An externally supplied options.signal (e.g. LinkedRecordPicker cancelling a
// stale search) aborts WITHOUT triggering the offline overlay.
// T1028: EXPORTED because anything that watches a request from the outside has to
// know when the request layer itself gives up. The grid's stuck-load marker used a
// second literal (12s) and sat UNDER this ceiling, so it reported loads that the
// abort path below was still about to resolve. Derive from this const, never retype it.
export const DEFAULT_TIMEOUT_MS = 15_000;

// T136 S5: per-tab schema-undo session. Sent as X-Edablo-Session on schema
// mutations and on the /api/raw/schema/undo|redo proxy; the backend forwards
// it to Baserow as ClientSessionId, so native undo is scoped to THIS tab.
let _schemaSessionId = null;
export function schemaSessionId() {
  if (!_schemaSessionId) {
    const rnd = (typeof crypto !== 'undefined' && crypto.randomUUID)
      ? crypto.randomUUID()
      : Math.random().toString(36).slice(2) + Date.now().toString(36);
    _schemaSessionId = ('edablo-' + rnd).replace(/[^A-Za-z0-9-]/g, '').slice(0, 64);
  }
  return _schemaSessionId;
}
// T136 S5 tail: the one canonical header bundle for schema mutations. Every
// endpoint that mutates schema (field editor save, field duplicate, select
// option add/manage, import option create) attaches this so the backend tags
// the Baserow action with THIS tab's ClientSessionId.
export const schemaMutationHeaders = () => ({ 'X-Edablo-Session': schemaSessionId() });

// T1351: the request deadline must cover the BODY, not just the headers.
// `fetch()` settles as soon as the response HEADERS arrive; the body is read
// afterwards, by `_parseJson` / `res.blob()` / a call site's own `res.json()`.
// The deadline used to be cleared the moment `fetch()` settled, so a body that
// stalled after a clean 200 had no deadline at all: no abort, no rejection, no
// catch -- the promise simply never settled.
// Measured 2026-09-02 22:02 (beta channel, table 861 / pg_102545): uvicorn
// logged 200 OK for all three legs of the table load within 2 s, and 21 s later
// the client still reported `phase:'fetch'`, `rows_landed:null` and
// `colsReady:false` with the tab VISIBLE -- the `raw-load-stuck` shape (T1028).
// The user reloaded the page 86 s later. T1028's ceiling argument ("every
// phase-1 request carries DEFAULT_TIMEOUT_MS, so above it the load can only
// have resolved into nothing") was derived from THIS timeout and was true only
// of its header half.
// So: keep the SAME controller armed across the body read, and release it when
// the body is consumed -- by shadowing the body readers on this one Response
// instance, so no call site has to remember. A response whose body is never
// read keeps the deadline; the abort then discards a stream nobody was reading,
// which is the right outcome. `res.clone()` returns an unshadowed Response --
// acceptable, clone() is only used where the body is read immediately.
const _BODY_READERS = ["json", "text", "blob", "arrayBuffer", "formData"];
function _guardBody(res, disarm, mapError) {
  for (const m of _BODY_READERS) {
    const orig = res[m];
    if (typeof orig !== "function") continue;
    res[m] = function (...args) {
      let p;
      try { p = orig.apply(res, args); }
      catch (e) { disarm(); throw mapError(e); }
      return Promise.resolve(p).then(
        (v) => { disarm(); return v; },
        (e) => { disarm(); throw mapError(e); },
      );
    };
  }
}

// T2322: a fetch()-shaped call over XMLHttpRequest, only for uploads that report
// progress. Resolves with a real Response (status, headers, body), so callers
// read it exactly like a fetch() result; rejects with AbortError on abort and a
// TypeError on a network failure, the way fetch() does.
function _xhrFetch(onProgress) {
  return (path, { method = "GET", headers = {}, body, signal, credentials } = {}) =>
    new Promise((resolve, reject) => {
      // T2514: abort() on a request that was not sent fires no event -- answer it here.
      if (signal?.aborted) { reject(new DOMException("Aborted", "AbortError")); return; }
      const xhr = new XMLHttpRequest();
      xhr.open(method, path);
      xhr.withCredentials = credentials === "include";
      xhr.responseType = "blob";
      for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v);
      xhr.upload.onprogress = e => { if (e.lengthComputable) onProgress(e.loaded, e.total); };
      xhr.onload = () => {
        const h = new Headers();
        for (const line of xhr.getAllResponseHeaders().trim().split(/[\r\n]+/)) {
          const i = line.indexOf(":");
          if (i > 0) h.append(line.slice(0, i).trim(), line.slice(i + 1).trim());
        }
        // These answers have no body, and Response throws when it is given one.
        const body_ = [204, 205, 304].includes(xhr.status) ? null : xhr.response;
        resolve(new Response(body_, { status: xhr.status, statusText: xhr.statusText, headers: h }));
      };
      xhr.onerror = () => reject(new TypeError("Failed to fetch"));
      xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
      signal?.addEventListener("abort", () => xhr.abort(), { once: true });
      xhr.send(body);
    });
}

// T2532: how many row writes of this tab each table has had. A list kept in memory that
// shows a table's records (the link picker's) compares the number it was loaded at.
const _tableWrites = new Map();
const tableWrites = (tableId) => _tableWrites.get(String(tableId)) ?? 0;
function _noteTableWrite(path, method) {
  if (!method || method === "GET") return;
  const id = /^\/api\/baserow\/tables\/(\d+)\/(?!links\/|link-children|tab-counts|(chart-)?aggregate)/.exec(path)?.[1];   // links and POSTed reads change no record here
  if (id) _tableWrites.set(id, tableWrites(id) + 1);
}

export async function apiFetch(path, options = {}) {
  const { headers: extraHeaders, timeoutMs, signal: extSignal, noOfflineReport = false, skipPreview = false, onUploadProgress, ...rest } = options;
  assertApiPath(path);
  // T2294: while the template gallery shows a live preview, requests that name
  // one of its FAKE tables are answered from the sample data in memory and never
  // leave the browser (api/previewData.js). Null for everything else -- and
  // always null when no preview is open, so this costs one check.
  if (!skipPreview) {
    const previewed = previewRespond(path, rest, (p, o) => apiFetch(p, { ...options, ...o, skipPreview: true }));
    if (previewed) return previewed;
  }
  const to = timeoutMs === undefined ? DEFAULT_TIMEOUT_MS : timeoutMs;
  // FormData -> let the browser set multipart Content-Type (boundary); never force JSON.
  const isFormData = typeof FormData !== "undefined" && rest.body instanceof FormData;

  let signal = extSignal;
  let ctrl = null;
  let timer = null;
  let timedOut = false;

  if (to) {
    ctrl = new AbortController();
    signal = ctrl.signal;
    if (extSignal) {
      if (extSignal.aborted) ctrl.abort();
      else extSignal.addEventListener("abort", () => ctrl.abort(), { once: true });
    }
    timer = setTimeout(() => { timedOut = true; ctrl.abort(); }, to);
  }

  // T1351: set once the deadline has been handed over to the body read, so the
  // `finally` below does not immediately clear the timer it just handed on.
  let armed = false;
  const _disarm = () => { if (timer) { clearTimeout(timer); timer = null; } };
  // Our own deadline firing during the body read surfaces as an AbortError out
  // of `res.text()`, which `_parseJson` rethrows verbatim -- and every caller
  // reads a bare AbortError as "superseded, ignore" (loadBrData returns without
  // setColsReady(true)). That would leave the grid stuck with a REJECTED promise
  // instead of a pending one. Map it to the same timeout error the header half
  // throws, so the distinction survives the layer boundary.
  // Keyed on the FLAG, not on the error's name. Measured on beta 2026-09-03: a body
  // stream torn down mid-read surfaces as `TypeError: Failed to fetch`, NOT as an
  // AbortError -- the name only survives when the abort lands before the headers.
  // `timedOut` can only be set by our own timer firing on a request that had not
  // finished, so there is nothing else this rejection could be.
  const _mapError = (e) => {
    if (timedOut) {
      if (!noOfflineReport) _notifyDbError("network");
      const te = new Error(`Request timed out: ${path}`);
      te.isTimeout = true;
      te.isDbError = true;
      return te;
    }
    return e;
  };

  try {
    // T2322: fetch() has no upload progress, so a caller that wants a percentage
    // (a 600 MB attachment takes minutes) gets the same request over XHR. Same
    // headers, same credentials, same error mapping below.
    const send = (onUploadProgress && isFormData) ? _xhrFetch(onUploadProgress) : fetch;
    const res = await send(path, {
      credentials: "include",
      cache: "no-store",
      headers: {
        ...(isFormData ? {} : { "Content-Type": "application/json" }),
        ...(_snapshotHeader ? { "X-EDABLO-Snapshot": _snapshotHeader } : {}),
        // T2232: this tab reads the DRAFT interface (Designer / View-As), so the
        // data gates must judge by the draft pages too -- else a View-As preview
        // gets 403 on a widget only the draft opens. The server honours it for a
        // designer only (permissions_common.gate_namespace).
        ..._readDraftHeader(),
        // T1101: the locale this browser's collator resolved to. Endpoints that
        // decide label ORDER server-side (chart axes, pivot groups, grouped
        // exports) sort with it, so the server's alphabet matches the one this
        // same user sees in the grid. Accept-Language is the fallback, but it
        // states a preference, not what Intl actually resolved to.
        "X-Collation-Locale": COLLATION_LOCALE,
        // T2396: the clock on a printed sheet is this viewer's, whatever is on the sheet.
        ...(VIEWER_TZ ? { "X-Time-Zone": VIEWER_TZ } : {}),
        ...extraHeaders,
      },
      ...rest,
      ...(signal ? { signal } : {}),
    });
    if (timer) { armed = true; _guardBody(res, _disarm, _mapError); }
    return res;
  } catch (err) {
    if (err && err.name === "AbortError") {
      // Our own timeout fired -> offline. External cancellation -> re-throw quietly.
      if (timedOut) {
        if (!noOfflineReport) _notifyDbError("network");
        const e = new Error(`Request timed out: ${path}`);
        e.isTimeout = true;
        e.isDbError = true;
        throw e;
      }
      throw err;
    }
    // fetch rejected without an abort = network failure (refused / DNS / offline).
    if (!noOfflineReport) _notifyDbError("network");
    if (err) err.isNetworkError = true;
    throw err;
  } finally {
    if (!armed) _disarm();
    _noteTableWrite(path, rest.method);   // also after a failure: the server may have written it
  }
}

export async function apiGet(path, opts = {}) {
  // noOfflineReport: background GETs (record prefetch / SWR revalidate) must NOT
  // raise the full-screen "Reconnecting…" overlay on a transient miss or a slow
  // response — real outages are owned by the /api/health poll in DbHealthContext.
  // Foreground reads leave it false so a genuine failure still surfaces.
  const { noOfflineReport = false } = opts;
  const res = await apiFetch(path, opts);
  if (res.status === 401) { _redirectToLogin(); throw _authRedirectError(path); }
  if (!res.ok) { if (!noOfflineReport) _notifyDbError(res.status); const _e = new Error(`API ${res.status}`); _e.status = res.status; _e.path = path; if ([502,503,504].includes(res.status)) _e.isDbError = true; throw _e; }
  const json = await _parseJson(res, false, { path });
  noteDroppedConditions(path, null, json);   // T2301: a skipped filter condition -> widget marker
  return json;
}

export async function apiPost(path, data = {}, opts = {}) {
  // timeoutMs: schema writes (field create/type-change) can run far past the
  // 15s default — thread a per-call ceiling through. noOfflineReport: same
  // contract as apiPatch (a slow schema op must not raise the offline overlay).
  // headers: T136 S5 fix — these helpers rebuild the apiFetch options from an
  // explicit allow-list, so every new option MUST be threaded here or it is
  // silently dropped (X-Edablo-Session never left the browser; the schema action
  // registered with an empty session and the undo proxy 400'd).
  const { noOfflineReport = false, timeoutMs, headers, signal } = opts;
  const res = await apiFetch(path, { method: "POST", body: JSON.stringify(data), noOfflineReport, timeoutMs, headers, signal });
  if (res.status === 401) { _redirectToLogin(); throw _authRedirectError(path); }
  if (!res.ok) {
    await _throwApiError(res);
  }
  // T2615: the one POST that only reads rows; every other one writes and is never sent again.
  const json = await _parseJson(res, noOfflineReport, /\/link-children(\?|$)/.test(path) ? { path, body: data } : null);
  noteDroppedConditions(path, data, json);   // T2301
  return json;
}

export async function apiPatch(path, data = {}, opts = {}) {
  // noOfflineReport: for optimistic single-cell writes — a lost/slow response must NOT
  // trigger the full-screen "Reconnecting…" overlay. Real DB outages are owned by the
  // /api/health poll in DbHealthContext (every 15s); a single write is not a health signal.
  const { noOfflineReport = false, timeoutMs, headers } = opts;
  const res = await apiFetch(path, { method: "PATCH", body: JSON.stringify(data), noOfflineReport, timeoutMs, headers });
  if (res.status === 401) { _redirectToLogin(); throw _authRedirectError(path); }
  if (!res.ok) {
    await _throwApiError(res);
  }
  return _parseJson(res, noOfflineReport);
}

export async function apiPut(path, data = {}, opts = {}) {
  // timeoutMs: some PUTs (conditional-rollup save -> Baserow formula-field
  // recompute across every row) run far past the 15s default; thread a per-call
  // ceiling through. noOfflineReport/headers mirror apiPost/apiPatch -- every
  // option MUST be threaded explicitly here or apiFetch silently drops it.
  const { noOfflineReport = false, timeoutMs, headers } = opts;
  const res = await apiFetch(path, { method: "PUT", body: JSON.stringify(data), noOfflineReport, timeoutMs, headers });
  if (res.status === 401) { _redirectToLogin(); throw _authRedirectError(path); }
  if (!res.ok) {
    await _throwApiError(res);
  }
  return _parseJson(res, noOfflineReport);
}


export async function apiDelete(path, data = undefined, { headers } = {}) {
  // headers: T2071 -- the inverse of a proposal op (delete the field/page it
  // created) carries the same provenance headers as the op; same explicit
  // threading rule as the helpers above.
  const opts = { method: "DELETE", headers };
  if (data !== undefined) opts.body = JSON.stringify(data);
  const res = await apiFetch(path, opts);
  if (res.status === 401) { _redirectToLogin(); throw _authRedirectError(path); }
  if (!res.ok) {
    await _throwApiError(res);
  }
  return _parseJson(res);
}

export { tableWrites };   // T2532, defined next to apiFetch
