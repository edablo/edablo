// SPDX-License-Identifier: AGPL-3.0-or-later
// api/baserow.js — Baserow data layer (tables, fields, rows, links)
// Backend routes live under /api/baserow/* (renamed from the legacy /api/noco prefix in T892-B, no aliases).

import { recordOpCtxOf } from '../state/recordOpCtx';   // T1243
import { hostWidgetCtxOf } from '../state/hostWidgetCtx';   // T2448 p2
import { loginHref } from '../state/loginReturn';   // T1957
import { apiGet, apiPost, apiPatch, apiFetch, jsonOrThrowQuiet as _jsonOrThrow } from './client';
import { incPendingLinkWrite, decPendingLinkWrite } from '../state/pendingLinkWrites';   // T292: guard the SSE replace-refetch
import { notifyRowsStale } from '../state/rowRefresh';   // T983: refresh fields DERIVED from links (formula/lookup/rollup)

/** Row ids one request may name in its address -- the server's limit (router_links._MAX_IDS, T2512). */
export const MAX_IDS = 500;

/** All Baserow tables accessible in EDABLO. */
export const getBrTables = () => apiGet('/api/baserow/tables');

/**
 * T27: export the current table VIEW (visible columns + active filters) to a
 * file. Server-side for every format (CSV / XLSX / PDF) so output is consistent,
 * permission-stripped (role-blocked columns never leave the server) and covers
 * ALL filtered rows -- not just the <=200 the grid keeps loaded by default.
 * Triggers a browser download; resolves once the file is handed off.
 *   columns: [{ fieldId:'field_123', header:'On-screen label' }]  (visible, ordered)
 *   filters: the same effectiveFilters string the grid passes to /data
 *   scopeRowIds: when the grid is embedded in a linked-records widget, the host
 *     record's linked row ids -> export restricts to those rows (null = whole
 *     table; [] = nothing, mirroring useTableData's empty-scope behaviour).
 */
// T2274: `hierarchy` must be listed too -- it was not, so since T2151 a CSV/XLSX of a
// table hierarchy came out FLAT (only the PDF, which goes through the print registry,
// carried the tree). Same trap as T825/T839: a key this destructuring omits vanishes.
export async function exportTableView({ tableId, pageId = null, widgetId = null, filters = '', scopeRowIds = null, columns = [], groupBy = [], aggregations = [], search = '', sort = [], rowOrder = [], format = 'csv', title = null, filename = null, rowNumbers = 'none', names = null, draft = false, hierarchy = undefined }) {
  // T2411: a record-card grid names the table its record layout belongs to, so the server judges ITS widget's allowExport (like the PDF routes do)
  const recordTableId = recordOpCtxOf(widgetId);
  const hostWidgetId = hostWidgetCtxOf(widgetId);   // T2448 p2: the widget a drill-list panel was opened from
  const res = await apiFetch('/api/export/table', {
    method: 'POST',
    // T839: `names` and `filename` MUST be listed here. The server resolves the
    // designer's template ({today} / {view} / {widget}) and has no other source
    // for those names -- and a key this destructuring omits vanishes without a
    // sound, which is exactly how T825 lost them on the PDF routes.
    // T882: `draft` must travel too. The server resolves the widget through the
    // page config to gate the export (T838) and, without this flag, it reads the
    // LIVE namespace while the designer is looking at the draft -- so a widget
    // added and not yet published refused to export. The four PDF routes have
    // carried the same flag since T58; this one was the odd one out.
    body: JSON.stringify({ tableId, pageId, widgetId, filters, scopeRowIds, columns, groupBy, aggregations, search, sort, rowOrder, format, title, filename, rowNumbers, names, draft, hierarchy, recordTableId, hostWidgetId }),
    timeoutMs: 120000,   // big exports can be slow; don't trip the 15s default
  });
  await downloadFileResponse(res, `export.${format}`, 'Export failed');
}

/**
 * Read a file response and hand back the bytes + the server's file name. Shared by
 * the table export (T27) and the PDF routes (T45) -- all of them stream a binary
 * body with an RFC 5987 Content-Disposition, so the filename/blob dance lives in
 * ONE place.
 *
 * T782: split out of downloadFileResponse. The PDF routes no longer always end in
 * a download -- the export button opens a PREVIEW (PdfPreviewModal) where the user
 * picks Save or Print -- so "read the response" and "deliver the file" had to stop
 * being the same function. The file name matters in both: it is what the viewer's
 * own Download hands to the browser, and since T763 it IS the document title.
 *
 * Returns null when the session expired (the redirect has already been issued).
 */
export async function readFileResponse(res, fallbackName, errPrefix = 'Download failed') {
  if (res.status === 401) { window.location.href = loginHref(); return null; }
  if (!res.ok) {
    let msg = `${errPrefix} (${res.status})`;
    try { const b = await res.json(); if (b?.detail && typeof b.detail === 'string') msg = b.detail; } catch { /* non-JSON error body */ }
    const e = new Error(msg); e.status = res.status; throw e;
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  // Prefer RFC 5987 filename* (UTF-8, carries diacritics) over the ASCII filename= fallback.
  let fn = fallbackName;
  const mStar  = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(cd);
  const mPlain = /filename="?([^";]+)"?/i.exec(cd);
  if (mStar) { try { fn = decodeURIComponent(mStar[1].trim().replace(/^"|"$/g, '')); } catch { fn = mStar[1]; } }
  else if (mPlain) { try { fn = decodeURIComponent(mPlain[1]); } catch { fn = mPlain[1]; } }
  return { blob, filename: fn };
}

/**
 * Read a file response and hand it to the browser as a download (T27/T45).
 */
export async function downloadFileResponse(res, fallbackName, errPrefix = 'Download failed') {
  const file = await readFileResponse(res, fallbackName, errPrefix);
  if (file) saveFile(file);
}

/** {blob, filename} -> the browser's Downloads. */
export function saveFile(file) {
  const url = URL.createObjectURL(file.blob);
  const a = document.createElement('a');
  a.href = url; a.download = file.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

/**
 * T45: PDF of a PAGE (or one section of it) -- the LAYOUT, printed server-side.
 *
 * Different beast from exportTableView: that one dumps a table's ROWS to a file;
 * this one prints the page as laid out (sections, tiles, charts, tables) through
 * Chromium/Gotenberg. What they SHARE is the data layer -- the server rebuilds every
 * table with the same role-gated, all-rows fetch the export uses.
 *
 * widgetStates = snapshotPrintStates(): each mounted widget's own query payload, so
 * the printout reflects the user's live view (filters/sort/columns) while the ROWS
 * are re-fetched server-side (the virtualized grid only holds a window of them).
 */
export async function generatePagePdf({ pageId, viewId = null, sectionId = null, orientation = 'auto', title = null, filename = null, widgetStates = {}, draft = false, colors = true, names = null, breadcrumb = null, preview = false }) {
  const res = await apiFetch('/api/pdf/page', {
    method: 'POST',
    // T825: `names` MUST travel. {section} / {view} have no other source on the
    // server, and _inherited_base reads names.section to name a SECTION export.
    // It was passed by PdfButton from T763 on and dropped right here, because a
    // key the destructuring above does not list vanishes without a sound -- no
    // error, no warning, just tokens that quietly resolve to nothing.
    body: JSON.stringify({ pageId, viewId, sectionId, orientation, title, filename, widgetStates, draft, colors, names, breadcrumb }),
    timeoutMs: 180000,   // Chromium + a few thousand rows: give it room
  });
  // T782: preview -> {blob, filename} for PdfPreviewModal; otherwise straight to disk.
  if (preview) return readFileResponse(res, 'page.pdf', 'PDF failed');
  await downloadFileResponse(res, 'page.pdf', 'PDF failed');
  return null;
}

/**
 * T45 S5: PDF of one RECORD through its record layout (the other print root).
 *
 * Same engine, same trust model as generatePagePdf: the layout is read server-side
 * from record_layouts/{tableId}.json and the row through get_table_data (tenant guard
 * + role strip), so a field the role may not read never reaches the paper. widgetStates
 * carries the linked grids' live view state -- they render through ViewRouter/TableGrid
 * under widgetId = recordWidgetId, so they are already in the print registry.
 */
export async function generateRecordPdf({ tableId, rowId, layoutId = null, viewId = null, sectionId = null, orientation = 'auto', title = null, filename = null, widgetStates = {}, draft = false, colors = true, includeHeader = null, names = null, breadcrumb = null, preview = false }) {
  const res = await apiFetch('/api/pdf/record', {
    method: 'POST',
    // T315: includeHeader null = server default (header on a whole-record print,
    // off for a single section); true/false overrides it.
    body: JSON.stringify({ tableId, rowId, layoutId, viewId, sectionId, orientation, title, filename, widgetStates, draft, colors, includeHeader, names, breadcrumb }),   // T825: see generatePagePdf
    timeoutMs: 180000,
  });
  if (preview) return readFileResponse(res, 'record.pdf', 'PDF failed');   // T782
  await downloadFileResponse(res, 'record.pdf', 'PDF failed');
  return null;
}

/**
 * T839: PDF of ONE WIDGET on a page -- the fourth print root, and the scope the
 * other three could not express. A table sharing a section with other widgets had
 * no way to reach paper alone, which was the last reason the toolbar's second
 * (ReportLab) PDF renderer existed. Same trust model as the drill route: the
 * widget is read from the page config server-side and gated against the real
 * role; widgetStates carries only view state, the rows are re-fetched.
 */
export async function generateWidgetPdf({ pageId, widgetId, orientation = 'auto', title = null, filename = null, widgetStates = {}, draft = false, colors = true, names = null, breadcrumb = null, preview = false }) {
  // T1275: the same host-table hint every write route already sends (_ctxQS). On
  // the RECORD surface pageId names the HOST page and widgetId names a widget that
  // page does not contain, so the server could only answer 404 'Widget not found on
  // this page' -- which is what made this button look dead on a record sheet (a
  // pivot inside "Podsumowanie rejestru pracy", reported by the maintainer 2026-08-30). It
  // is read here, not at each call site, so every widget-scope export gets it: the
  // table's toolbar PDF was broken on that surface for exactly the same reason.
  // A HINT, not a permission -- see state/recordOpCtx: the server re-reads the
  // stored layout, so a wrong table can only lose context, never widen a gate.
  const recordTableId = recordOpCtxOf(widgetId);
  const res = await apiFetch('/api/pdf/widget', {
    method: 'POST',
    body: JSON.stringify({ pageId, widgetId, orientation, title, filename, widgetStates, draft, colors, names, breadcrumb, recordTableId }),
    timeoutMs: 180000,
  });
  if (preview) return readFileResponse(res, 'export.pdf', 'PDF failed');
  await downloadFileResponse(res, 'export.pdf', 'PDF failed');
  return null;
}

/**
 * T797: PDF of a DRILL panel -- the spawning stat/chart plus the drill list as
 * ONE document, through the third route. Same trust model as the other two: the
 * widget is read from the page config server-side; widgetStates carries only view
 * state (the page under the overlay is still mounted, so the widget's own registry
 * entry is live) and the drill grid's payload under tableKey.
 */
export async function generateDrillPdf({ pageId, widgetId, tableKey, orientation = 'auto', title = null, filename = null, widgetStates = {}, draft = false, colors = true, names = null, breadcrumb = null, preview = false }) {
  const res = await apiFetch('/api/pdf/drill', {
    method: 'POST',
    body: JSON.stringify({ pageId, widgetId, tableKey, orientation, title, filename, widgetStates, draft, colors, names, breadcrumb }),   // T825: one contract for all three routes
    timeoutMs: 180000,
  });
  if (preview) return readFileResponse(res, 'drill.pdf', 'PDF failed');
  await downloadFileResponse(res, 'drill.pdf', 'PDF failed');
  return null;
}

// ── Session schema cache (perf: record switching / linked widgets) ─────────
// getBrFields / getFieldMeta / getRecordLayouts are pure per-table CONFIG reads,
// yet every record switch and every linked-view widget refetched them from
// scratch (a record layout with 5 linked sections = 10+ redundant schema
// requests per click). Cache the PROMISE per key: in-flight dedupe (N widgets
// targeting the same table share one request) + short TTL. Panel-side schema
// mutations invalidate via the existing events (`edablo:schema-changed` from the
// field editor / grid ops, `edablo:record-layouts-changed` from the record-layout
// designer) plus the PUT helpers below, so own edits are never stale; the TTL
// is only the backstop for ANOTHER user's schema edit mid-session. Rejections
// are evicted immediately -- a failure is never cached.
const _SCHEMA_TTL_MS = 30_000;
const _schemaCache = new Map();   // key -> { t, p }
export const _schemaCached = (key, fetcher) => {
  const e = _schemaCache.get(key);
  if (e && (Date.now() - e.t) < _SCHEMA_TTL_MS) return e.p;
  const p = fetcher();
  const entry = { t: Date.now(), p };
  _schemaCache.set(key, entry);
  p.catch(() => { if (_schemaCache.get(key) === entry) _schemaCache.delete(key); });
  return p;
};
export const _schemaInvalidate = (prefix) => {
  for (const k of _schemaCache.keys()) if (k.startsWith(prefix)) _schemaCache.delete(k);
};
// Hard refresh for UI that is about to SHOW the column list (record-detail field
// picker, table-widget columns panel). Re-reading through _schemaCached is not
// enough there: same-tab mutations invalidate via the events below, but a field
// created in ANOTHER WINDOW fires no event in this one, so a plain re-read serves
// the cached snapshot for the whole TTL -- and a component that fetches once per
// tableId serves it until it remounts, i.e. potentially forever. Call this first
// when the user opens a picker; that click is rare and explicit, so the cost of
// forcing a real request is nil next to showing columns that no longer match the
// table.
export const invalidateTableSchema = (tableId) => {
  if (tableId == null) { _schemaCache.clear(); return; }
  _schemaInvalidate(`fields:${tableId}:`);
  _schemaInvalidate(`fmeta:${tableId}`);
};
if (typeof window !== 'undefined') {
  window.addEventListener('edablo:schema-changed', (e) => {
    const t = e?.detail?.tableId;
    if (t == null) { _schemaCache.clear(); return; }
    _schemaInvalidate(`fields:${t}:`);
    _schemaInvalidate(`fmeta:${t}`);
  });
  window.addEventListener('edablo:record-layouts-changed', (e) => {
    const t = e?.detail?.tableId;
    if (t == null) return;
    _schemaInvalidate(`layouts:${t}:`);
  });
}

/** Field schema for a table (id, title, uidt, options). Cached per
 *  (table, pageId, widgetId) -- the response is permission-stripped per widget
 *  context, so the context is part of the key (see _schemaCached above). */
export const getBrFields = (tableId, pageId = null, widgetId = null) =>
  _schemaCached(`fields:${tableId}:${pageId ?? ''}:${widgetId ?? ''}`, () =>
    apiGet(`/api/baserow/tables/${tableId}/fields` + ((pageId && widgetId) ? `?pageId=${encodeURIComponent(pageId)}&widgetId=${encodeURIComponent(widgetId)}` : ``)));

/** Row data. filters = Baserow filters JSON string. */
export const getBrTableData = (tableId, limit = 200, fields = '', filters = '', pageId = null, widgetId = null, rowIds = '', offset = 0, withCount = false, signal = undefined) => {
  let url = `/api/baserow/tables/${tableId}/data?limit=${limit}`;
  if (offset)    url += `&offset=${offset}`;        // T108: windowed row loading
  if (withCount) url += `&count=1`;                 // T108: ask for total (first window only)
  if (fields)  url += `&fields=${encodeURIComponent(fields)}`;
  if (filters) url += `&filters=${encodeURIComponent(filters)}`;
  if (pageId && widgetId) url += `&pageId=${encodeURIComponent(pageId)}&widgetId=${encodeURIComponent(widgetId)}`;
  if (rowIds) url += `&row_ids=${encodeURIComponent(rowIds)}`;
  return apiGet(url, signal ? { signal } : {});     // T108: abortable (table switch cancels in-flight load)
};

/** T2274: the ancestors a viewer filter dropped from a table hierarchy. `ids` = the
 *  parent ids the loaded rows point at but do not contain; the server climbs from
 *  there to the roots in ONE request, every level read through /data with `filters`
 *  (the BASE WHERE: developer filter, no viewer layer) and `rowIds` (the scope). */
export const getBrTableAncestors = (tableId, ids, parentFieldId, filters = '', pageId = null, widgetId = null, rowIds = '', signal = undefined) => {
  let url = `/api/baserow/tables/${tableId}/ancestors?ids=${encodeURIComponent(ids.join(','))}&parent=${encodeURIComponent(parentFieldId)}`;
  if (filters) url += `&filters=${encodeURIComponent(filters)}`;
  if (pageId && widgetId) url += `&pageId=${encodeURIComponent(pageId)}&widgetId=${encodeURIComponent(widgetId)}`;
  if (rowIds) url += `&row_ids=${encodeURIComponent(rowIds)}`;
  return apiGet(url, signal ? { signal } : {});
};

/** T17 List Levels: lazy children of a tree node — the linked rows of the
 *  target table for (parentTableId, rowId, linkFieldId), returned in the SAME
 *  shape as /data ({list:[...]}, title-keyed, role-gated). The target table's
 *  schema is fetched separately (getBrFields) since this endpoint returns rows
 *  only, no columns.
 *  T1114: `filter` is the level's serialized filter tree, compiled server-side
 *  against the DESCENT TARGET and ANDed with the child ids. Omitted/empty =
 *  every linked child, the pre-T1114 behaviour. */
// T1869: `ctx` = { pageId, widgetId } of the List widget. The level's filter is
// DESIGNER configuration; the server finds it in that widget's config and lets
// it through even when the reader may not see the field it filters on.
const _levelCtx = (ctx) => (ctx && ctx.pageId && ctx.widgetId
  ? { pageId: ctx.pageId, widgetId: ctx.widgetId } : {});

export const getLinkChildren = (tableId, rowId, linkFieldId, filter = '', ctx = null) =>
  apiPost(`/api/baserow/tables/${tableId}/link-children`,
    { ...(filter ? { rowId, linkFieldId, filter } : { rowId, linkFieldId }), ..._levelCtx(ctx) });

/** T1157: children-per-parent AFTER the level's filter, for a WHOLE level in one
 *  request. The parent's link cell can count its children only while nothing
 *  narrows them (utils/levelsChain.childCountOf), so a filtered level has to ask
 *  the server -- and asking per node would be one request per row on screen.
 *  Resolves to { "<rowId>": n }; a parent with no surviving child is absent from
 *  the map, which the caller reads as zero. */
export const getLinkChildrenCounts = (tableId, rowIds, linkFieldId, filter = '', ctx = null) =>
  apiPost(`/api/baserow/tables/${tableId}/link-children-count`,
    { ...(filter ? { rowIds, linkFieldId, filter } : { rowIds, linkFieldId }), ..._levelCtx(ctx) })
    .then((r) => (r && r.counts) || {});

/** T2252: row counts for a data widget's filter tabs, in ONE request.
 *  `filters` = { tabKey: WHERE string } (each built like the grid's own fetch);
 *  answers { tabKey: count }. COUNT only, no rows; cached server-side ~45 s. */
export const getTabCounts = (tableId, filters, { pageId = null, widgetId = null, scopeRowIds = null } = {}) =>
  apiPost(`/api/baserow/tables/${tableId}/tab-counts`, {
    filters,
    ...(pageId && widgetId ? { pageId, widgetId } : {}),
    ...(Array.isArray(scopeRowIds) ? { scopeRowIds } : {}),
  }).then((r) => (r && r.counts) || {});

// T1243: every write route also learns the HOST TABLE when the widget lives in a
// record layout. Without it the server cannot find the widget at all (the pageId
// belongs to the host PAGE, the widget id to the record) and every per-operation
// role gate returned early. The id comes from the registry the widget publishes
// into -- see state/recordOpCtx for why it is a registry and why a wrong entry
// can only lose context, never grant anything.
// T1958: an explicit recordTableId (record-card button; undo after the card closed)
// wins, and widgetId + recordTableId alone suffice -- the record branch needs no page.
const _ctxQS = (pageId, widgetId, recordTableId = null) => {
  const rec = widgetId ? (recordTableId ?? recordOpCtxOf(widgetId)) : null;
  if (!widgetId || (!pageId && !rec)) return '';
  return `?widgetId=${encodeURIComponent(widgetId)}`
    + (pageId ? `&pageId=${encodeURIComponent(pageId)}` : '')
    + (rec ? `&recordTableId=${encodeURIComponent(rec)}` : '');
};

// T1352: how many row writes are in the air right now.
//
// WHY THIS EXISTS. Row edits are OPTIMISTIC by design -- RecordLayoutEngine's
// commitField paints the new value and THEN awaits the PATCH, which is what makes
// the panel feel instant and is not something to undo. But an operation that asks
// the SERVER to read the row back (the PDF export: /api/pdf/record fetches the row
// itself through get_table_data) can start inside that window and render the
// pre-edit row -- correctly, from the server's point of view, and wrongly from the
// user's. Reported by the maintainer 2026-09-03: change Rodzaj UW -> UB, export, and the
// PDF still says UW; press it again and it is right. "Czasem za 3cim razem" is the
// signature of a race, and this is the race.
//
// So writers count themselves, and a reader that needs the server to be current
// awaits them first. Deliberately NOT a queue and NOT a lock: nothing is delayed
// or serialised, the reader simply does not start early.
let _pendingWrites = 0;
let _writeWaiters = [];

const _writeStarted = () => { _pendingWrites += 1; };
const _writeSettled = () => {
  _pendingWrites = Math.max(0, _pendingWrites - 1);
  if (_pendingWrites === 0 && _writeWaiters.length) {
    const waiting = _writeWaiters;
    _writeWaiters = [];
    waiting.forEach(fn => fn());
  }
};

/** How many row writes have not answered yet. Exported for tests and diagnostics. */
export const pendingRowWrites = () => _pendingWrites;

/**
 * Resolve once no row write is in the air. `true` = the server has heard every
 * edit; `false` = we gave up waiting.
 *
 * FAIL-OPEN on purpose: a write that hangs (dead network, a 30 s timeout) must not
 * hold a document hostage. After `timeoutMs` the caller proceeds and prints what
 * the server has -- the same outcome as before this ticket, never worse.
 */
export function awaitRowWrites({ timeoutMs = 5000 } = {}) {
  if (_pendingWrites === 0) return Promise.resolve(true);
  return new Promise((resolve) => {
    let settled = false;
    const finish = (ok) => { if (!settled) { settled = true; resolve(ok); } };
    _writeWaiters.push(() => finish(true));
    setTimeout(() => finish(false), timeoutMs);
  });
}

/** Partial-update a single row. Optimistic write: a lost/slow response must not raise the
 *  offline overlay (the /api/health poll owns real outages), so suppress offline-report.
 *  T1352: counted, so a server-side read can wait for it -- see awaitRowWrites.
 *  T2052: `opts.timeoutMs` for a caller that queues its writes (calendar drag) --
 *  the tail of a queued burst legitimately waits past the 15 s default. */
export const patchBrRecord = (tableId, rowId, fields, pageId = null, widgetId = null, recordTableId = null, opts = {}) => {
  _writeStarted();
  // opts: timeoutMs, and headers (T2071 -- a proposal's apply tags its writes with provenance).
  return apiPatch(`/api/baserow/tables/${tableId}/data/${rowId}` + _ctxQS(pageId, widgetId, recordTableId), fields,
    { noOfflineReport: true, timeoutMs: opts?.timeoutMs, headers: opts?.headers })
    .finally(_writeSettled);
};

// T2728: for api/rowEdits.js, the same edit for several rows at once.
export const rowCtxQS = _ctxQS;
export const countedWrite = (run) => { _writeStarted(); return run().finally(_writeSettled); };

/** T195 kind=native: move a row inside Baserow's OWN global row order -- the
 *  `order` column every read already sorts by (this panel AND n8n). beforeId =
 *  the row it should land in FRONT of; null = move to the end. No carrier
 *  field: Baserow recomputes the order value (and rebalances) server-side. */
/** T1319: move a timeline bar together with its dependency ladder -- one server
 *  operation (backend/router_timeline.py), one undo step. `body`: {rowId, days,
 *  mode, startField, endField, dependsField, rootPatch, dryRun}; the page/widget
 *  context rides in the body because the plan is permission-checked per row. */
export const timelineShift = (tableId, body, pageId = null, widgetId = null) =>
  apiPost(`/api/baserow/tables/${tableId}/timeline-shift`, { ...body, pageId, widgetId }, { noOfflineReport: true });

export const moveBrRow = (tableId, rowId, beforeId = null, pageId = null, widgetId = null, opts = {}) =>   // opts.headers: T2580 provenance
  apiPatch(`/api/baserow/tables/${tableId}/rows/${rowId}/move` + _ctxQS(pageId, widgetId), { beforeId }, opts);

/** Single row by integer ID. opts.silent -> background fetch (prefetch / SWR
 *  revalidate): a transient failure must not raise the offline overlay. */
// T2579: opts.exact -- selects as {id, value}, decimals as text: what a write takes back.
export const getBrRecord = (tableId, rowId, pageId = null, widgetId = null, opts = {}) =>
  apiGet(`/api/baserow/tables/${tableId}/data/${rowId}`
    + ((pageId && widgetId) ? `?pageId=${encodeURIComponent(pageId)}&widgetId=${encodeURIComponent(widgetId)}${opts.exact ? '&exact=1' : ''}` : (opts.exact ? '?exact=1' : '')), opts.silent ? { noOfflineReport: true } : {});

/** Add a link-row relationship.
 *  T292: counted as an in-flight link write for the whole round-trip, so the
 *  SSE replace-refetch cannot land mid-write and wipe the optimistic chip.
 *  T300: timeoutMs 30s -- same-cell writes now queue on the backend per-cell
 *  lock, so the tail of a 20-click burst can legitimately run past the 15s
 *  default; 30s matches the backend urllib ceiling. */
export const addBrLink = (tableId, fieldId, rowId, targetId, pageId = null, widgetId = null) => {
  incPendingLinkWrite();
  return apiPost(`/api/baserow/tables/${tableId}/links/${fieldId}/${rowId}` + _ctxQS(pageId, widgetId), { targetId }, { timeoutMs: 30_000 })
    .then(res => { notifyRowsStale([{ tableId, rowId }]); return res; })   // T983
    .finally(() => { decPendingLinkWrite(); });
};

/** Apply MANY link adds/removes to one cell in ONE request (T307).
 *  Deltas, not a full set, so a concurrent edit of the same cell by another
 *  user is merged rather than clobbered; idempotent, so a retry is safe.
 *  This is the path the picker uses -- one request per burst instead of one
 *  per click, which is what kept exhausting the PG pool. */
export const batchBrLinks = (tableId, fieldId, rowId, { add = [], remove = [] } = {}, pageId = null, widgetId = null) => {
  incPendingLinkWrite();
  return apiPost(`/api/baserow/tables/${tableId}/links/${fieldId}/${rowId}/batch` + _ctxQS(pageId, widgetId),
                 { add, remove }, { timeoutMs: 30_000 })
    .then(res => { notifyRowsStale([{ tableId, rowId }]); return res; })   // T983
    .finally(() => { decPendingLinkWrite(); });
};

/** Remove a link-row relationship. T292: see addBrLink (same write guard).
 *  T300: timeoutMs 30s -- burst tail queues on the backend per-cell lock. */
export const removeBrLink = async (tableId, fieldId, rowId, targetId, pageId = null, widgetId = null) => {
  incPendingLinkWrite();
  try {
    const res = await apiFetch(`/api/baserow/tables/${tableId}/links/${fieldId}/${rowId}` + _ctxQS(pageId, widgetId), {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ targetId }),
      credentials: 'include',
      timeoutMs: 30_000,
    });
    if (!res.ok) {
      let msg = `Remove link failed: ${res.status}`;
      try { const j = await res.json(); msg = j?.detail ?? j?.error ?? msg; } catch {}
      throw new Error(msg);
    }
    const out = await res.json().catch(() => ({}));
    notifyRowsStale([{ tableId, rowId }]);   // T983
    return out;
  } finally {
    decPendingLinkWrite();
  }
};

/** Workspace users for MultipleCollaborators picker. */
export const getBrWorkspaceUsers = () => apiGet('/api/baserow/workspace-users');

export const addBrRow = (tableId, body = {}, beforeId = null, pageId = null, widgetId = null, opts = {}) =>
  // timeoutMs:60s — Baserow INSERT with formulas/triggers can be slow; the default
  // 15s would fire _notifyDbError("network") and show the Reconnecting overlay
  // prematurely. noOfflineReport:true — errors are handled locally by useRowOps
  // (optimistic rollback + toast), so we never disrupt the UI with a full-screen
  // overlay just because a row creation failed or timed out.
  apiFetch(`/api/baserow/tables/${tableId}/rows` + _ctxQS(pageId, widgetId), {
    method: 'POST',
    body: JSON.stringify(beforeId ? { ...body, __before_id: beforeId } : body),
    timeoutMs: 60_000,
    noOfflineReport: true, headers: opts?.headers,   // headers: T2071 provenance
  }).then(_jsonOrThrow);   // T2140: was r.json() -> a 422/403 body resolved as a "row" without Id

export const duplicateBrRow = (tableId, rowId, pageId = null, widgetId = null, opts = {}) =>
  // noOfflineReport + _jsonOrThrow: the old `.then(r => r.json())` resolved even on an HTTP
  // error body -> the caller saw success with no Id. Same posture as add.
  // timeoutMs 0 (T2578): the server copies every file of the record, one by one, before it
  // answers; its own limits end that (router_baserow_write._copy_baserow_file). Giving up
  // after 60 s left a finished copy that nobody was told about, and no Undo for it.
  apiFetch(`/api/baserow/tables/${tableId}/rows/${rowId}/duplicate` + _ctxQS(pageId, widgetId), {
    method: 'POST',
    timeoutMs: 0,
    noOfflineReport: true, headers: opts?.headers,   // headers: T2071 provenance
  }).then(_jsonOrThrow);

/** Bulk duplicate N rows in ONE request (was: N parallel duplicateBrRow whose
 *  tail aborted on the 15s call-time timer behind the browser conn cap). Server
 *  reads each source row and batch-creates the copies. Returns {items, errors}. */
export const bulkDuplicateBrRows = (tableId, ids, pageId = null, widgetId = null, { mode } = {}) =>
  apiFetch(`/api/baserow/tables/${tableId}/rows/bulk-duplicate` + _ctxQS(pageId, widgetId), {
    method: 'POST',
    body: JSON.stringify(mode ? { ids, mode } : { ids }),
    // T1116 S4: 60s was chosen for the SYNCHRONOUS path, where the client had to
    // outlast one REST read per source row plus the batch create. In async mode
    // the server answers as soon as it has accepted the job, so this ceiling
    // stops mattering -- which was the point.
    timeoutMs: mode === 'async' ? 30_000 : 60_000,
    noOfflineReport: true,
  }).then(_jsonOrThrow);

// Row-write response handling: raw apiFetch does NOT throw on !res.ok (only
// the apiGet/apiPost wrappers do), so the old `.then(r => r.json())` chains
// resolved "successfully" on a 500 error body -- the callers' optimistic
// rollbacks never fired on real HTTP failures. Parse the detail and throw.
// _jsonOrThrow lives in client.js (T1907) next to the 422 resolver it shares.

export const deleteBrRow = (tableId, rowId, pageId = null, widgetId = null, recordTableId = null, opts = {}) =>
  // timeoutMs:60s + noOfflineReport: same posture as addBrRow -- deletes with
  // link/formula cascades can be slow, and failures are handled locally by
  // useRowOps (optimistic rollback + toast), never by the Reconnecting overlay.
  apiFetch(`/api/baserow/tables/${tableId}/rows/${rowId}` + _ctxQS(pageId, widgetId, recordTableId), {
    method: 'DELETE',
    timeoutMs: 60_000,
    noOfflineReport: true, headers: opts?.headers,   // headers: T2071 provenance
  }).then(_jsonOrThrow);

/** Baserow's hard cap for /batch/ and /batch-delete/ items, mirrored from the
 *  server's _BR_BATCH_MAX. Client-side chunking uses the SAME number so a chunk
 *  boundary here is a chunk boundary there -- a progress counter built on these
 *  boundaries reports work that actually completed upstream. */
export const BR_BATCH_MAX = 200;

/** Bulk row delete, chunked CLIENT-side at <=BR_BATCH_MAX ids per request.
 *
 *  T1092 -- why the caller no longer sends one big list: the server enters
 *  heavy_write_slot, which waits up to 120s for a free slot, and each 200-row
 *  batch can then run 40-55s of its own (write_fairshare.py says so in as many
 *  words). A single 431-id request therefore asked for ~2-3 minutes of work
 *  behind the 60s timeoutMs below: the browser aborted, useRowOps rolled the
 *  rows back into the grid and toasted a failure -- while the server calmly
 *  finished deleting. Chunking keeps every request far under the ceiling AND
 *  gives a progress callback something honest to report. SSE cannot supply the
 *  counter: sse_manager.broadcast sends the table id and no payload at all.
 *
 *  onProgress(done, total) fires after each chunk SETTLES, failures included.
 *  Per-chunk errors are collected, not thrown, so a partial success stays
 *  reportable; the call throws only when nothing at all was deleted -- the
 *  all-or-nothing case the callers' optimistic rollbacks were written for.
 *  Returns { deleted, errors, deletedIds, failedIds }. */
export const bulkDeleteBrRows = async (tableId, ids, pageId = null, widgetId = null, { onProgress, mode } = {}) => {
  const all = Array.from(ids ?? []);
  if (!all.length) return { deleted: 0, errors: [], deletedIds: [], failedIds: [] };

  // T1116 S3: async mode hands the whole list to the server in ONE request and
  // gets a job id back. No client-side chunking here -- the worker owns the chunk
  // loop now, and the progress counter comes from the job row rather than from
  // boundaries this file happened to know about.
  if (mode === 'async') {
    return apiFetch(`/api/baserow/tables/${tableId}/rows/bulk-delete` + _ctxQS(pageId, widgetId), {
      method: 'POST',
      body: JSON.stringify({ ids: all, mode: 'async' }),
      timeoutMs: 30_000,
      noOfflineReport: true,
    }).then(_jsonOrThrow);
  }

  const deletedIds = [], failedIds = [], errors = [];
  let deleted = 0;
  for (let i = 0; i < all.length; i += BR_BATCH_MAX) {
    const chunk = all.slice(i, i + BR_BATCH_MAX);
    try {
      const res = await apiFetch(`/api/baserow/tables/${tableId}/rows/bulk-delete` + _ctxQS(pageId, widgetId), {
        method: 'POST',
        body: JSON.stringify({ ids: chunk }),
        timeoutMs: 60_000,
        noOfflineReport: true,
      }).then(_jsonOrThrow);
      // res.deleted can be < chunk.length: the server skips ids already trashed
      // by someone else. Those ids are still "not there any more" as far as this
      // grid is concerned, so they count as handled, not as failures.
      deleted += (res?.deleted ?? chunk.length);
      deletedIds.push(...chunk);
      if (res?.errors?.length) errors.push(...res.errors);
    } catch (e) {
      failedIds.push(...chunk);
      errors.push({ ids: chunk, error: e?.message || 'request failed' });
    }
    onProgress?.(Math.min(i + BR_BATCH_MAX, all.length), all.length);
  }
  if (!deletedIds.length) {
    const err = new Error(errors[0]?.error || 'Bulk delete failed');
    err.errors = errors;
    throw err;
  }
  return { deleted, errors, deletedIds, failedIds };
};

/** Restore rows from Baserow trash -- the undo/redo half of every mass row op, and the
 *  "Recently deleted records" list (T2629).
 *
 *  One request per <=200 rows. It used to be one request per ROW: a record of a bulk
 *  delete then came back without its trash entry being touched, and on a wide table every
 *  single restore recalculates the formulas (T1000: seconds per call, not per row).
 *  Never throws: a chunk that fails must not abort the others, because an undo that gives
 *  up entirely over one row fails at exactly the moment it is most needed.
 *  -> { restored, failed: [ids], deadLinks: [{field, links}], error } */
export const restoreBrRows = async (tableId, ids, { onProgress } = {}) => {
  const all = Array.from(ids ?? []);
  const failed = [], dead = new Map();
  let error = null;
  for (let i = 0; i < all.length; i += BR_BATCH_MAX) {
    const chunk = all.slice(i, i + BR_BATCH_MAX);
    try {
      const r = await apiPost('/api/trash/restore-rows', { table_id: tableId, row_ids: chunk }, { timeoutMs: 180_000, noOfflineReport: true });
      failed.push(...(r?.failed ?? []));
      (r?.dead_links ?? []).forEach(l => dead.set(l.field, (dead.get(l.field) || 0) + l.links));
    } catch (e) {
      failed.push(...chunk);
      error = e?.message || null;
    }
    onProgress?.(Math.min(i + BR_BATCH_MAX, all.length), all.length);
  }
  return { restored: all.length - failed.length, failed, deadLinks: [...dead].map(([field, links]) => ({ field, links })), error };
};

/** Batch cell writes: ONE request for a whole fill / paste / undo-redo set.
 *  items = [{ id, <fieldTitle>: value, ... }] -- exactly the value shapes the
 *  single-row PATCH accepts, so callers never re-shape. Returns
 *  {items:[updatedRows]} (role-stripped). Atomic per <=200-row chunk server-side
 *  (native Baserow batch update).
 *  timeoutMs (T1000): must stay ABOVE the backend's own upstream budget
 *  (_BR_WRITE_TIMEOUT, 150 s) -- when the client gives up first, the write is
 *  still running and the UI has to guess. Measured cost of a 200-row link_row
 *  fill on a formula-heavy table is ~27-30 s idle and more under load. */
export const bulkPatchBrRows = (tableId, items, pageId = null, widgetId = null, { mode, headers, importJob } = {}) =>
  apiFetch(`/api/baserow/tables/${tableId}/rows/bulk-patch` + _ctxQS(pageId, widgetId), {
    method: 'POST',
    ...(headers ? { headers } : {}),   // T2579: the provenance of an AI proposal
    // T2626: importJob = the import whose rows these links join (backend/import_links.py)
    body: JSON.stringify({ items, ...(mode ? { mode } : {}), ...(importJob ? { importJob } : {}) }),
    // 180s was chosen for the SYNCHRONOUS path, where the client has to outlast
    // the whole write. In async mode the server answers as soon as it has
    // accepted the job, so this ceiling stops mattering -- which was the point.
    timeoutMs: mode === 'async' ? 30_000 : 180_000,
    noOfflineReport: true,
  }).then(_jsonOrThrow);

/** Batch row INSERT: ONE request for a whole <=200-row import chunk.
 *  rows = [{ <fieldTitle>: value, ... }] -- exactly the shapes addBrRow accepts.
 *  Returns { created:[ids], failures:[{index,msg}] } (index = position in
 *  `rows`). timeoutMs:120s -- a 200-row Baserow batch with formulas can take
 *  several seconds; noOfflineReport for the same reason as addBrRow above. */
export const bulkCreateBrRows = (tableId, rows, pageId = null, widgetId = null,
                                 { mode, keyFieldId, importMode, ignoreCase } = {}) =>
  apiFetch(`/api/baserow/tables/${tableId}/rows/bulk-create` + _ctxQS(pageId, widgetId), {
    method: 'POST',
    // T1166: keyFieldId turns the run into an upsert -- a row whose key already
    // exists is updated instead of added. Omitted = append, exactly as before.
    body: JSON.stringify({ rows, ...(mode ? { mode } : {}), ...(keyFieldId ? { keyFieldId } : {}), ...(importMode ? { importMode } : {}), ...(ignoreCase ? { ignoreCase } : {}) }),
    // T1116 S4: in async mode the whole set goes in ONE request and the server
    // answers as soon as it has accepted the job, so the 120s ceiling (sized for
    // a synchronous 200-row batch with formulas) stops mattering.
    timeoutMs: mode === 'async' ? 30_000 : 120_000,
    noOfflineReport: true,
  }).then(_jsonOrThrow);

/** T959: row options of the table itself (id + primary-field label) for the
 *  record-detail "Pinned row" picker. `ids` (array) resolves labels for
 *  already-saved row ids alongside the search hits. */
export const getBrRowOptions = (tableId, search = '', ids = null) => {
  const p = new URLSearchParams();
  if (search) p.set('q', search);
  if (ids && ids.length) p.set('ids', ids.slice(0, MAX_IDS).join(','));
  const qs = p.toString();
  return apiGet(`/api/baserow/tables/${tableId}/rows/options${qs ? `?${qs}` : ''}`);
};

/** Where these rows are linked, for the delete warning: { links, hidden }.
 *  `hidden` = there are also links this person may not see (T2512, no number).
 *  Asked in parts of MAX_IDS, so a big selection is counted whole. */
export async function getLinkUsage(tableId, rowIds) {
  const out = { links: 0, hidden: false };
  for (let i = 0; i < rowIds.length; i += MAX_IDS) {
    const part = encodeURIComponent(rowIds.slice(i, i + MAX_IDS).join(','));
    const d = await apiGet(`/api/baserow/tables/${tableId}/link-usage?row_ids=${part}`);
    out.links += d.links || 0;
    out.hidden = out.hidden || !!d.hidden_links;
  }
  return out;
}

/** Link-row option search (for record pickers).
 *  T111-S3b: `ctx` carries the source-record context a DYNAMIC picker filter
 *  resolves against -- `rowId` for a saved record, or `ctxValues`
 *  ({field_<n>: value}) for a record still being composed in a create form
 *  (no id yet). Both are optional; the server ignores anything the owner's
 *  filter does not actually reference, and a purely literal filter is
 *  unaffected. */
export const getBrLinkOptions = (tableId, fieldId, search = '', ctx = {}) => {
  const p = new URLSearchParams();
  if (search) p.set('q', search);
  if (ctx.rowId != null) p.set('rowId', String(ctx.rowId));
  if (ctx.ctxValues && Object.keys(ctx.ctxValues).length) p.set('ctx', JSON.stringify(ctx.ctxValues));
  if (Array.isArray(ctx.keep) && ctx.keep.length) p.set('keep', ctx.keep.slice(0, MAX_IDS).join(','));   // T2053: ids kept past the picker filter (server `keep`)
  const qs = p.toString();
  return apiGet(`/api/baserow/tables/${tableId}/links/${fieldId}/options${qs ? `?${qs}` : ''}`);
};

/** Link-row option INDEX — every candidate in ONE fetch (T99 index mode),
 *  [{id,label,search}]. Used by the Excel importer (T72-S4) to build a
 *  label→id map for resolving link cells against the linked table's primary
 *  (or display) field. */
export const getBrLinkOptionIndex = (tableId, fieldId, ctx = null) => {
  // T868: ctx ({pageId,widgetId,layoutId,recordWidgetId,dropId}) identifies ONE
  // runtime filter-dropdown so the server can apply the designer's per-dropdown
  // optionsFilter. Ids only -- the filter itself is read from stored config.
  const p = new URLSearchParams({ index: '1' });
  if (ctx) {
    ['pageId', 'widgetId', 'layoutId', 'recordWidgetId', 'dropId', 'draft'].forEach(k => {
      if (ctx[k] != null && ctx[k] !== '') p.set(k, String(ctx[k]));
    });
  }
  return apiGet(`/api/baserow/tables/${tableId}/links/${fieldId}/options?${p.toString()}`);
};

export const getBrRow = (tableId, rowId, fields = '') =>
  apiGet(`/api/baserow/tables/${tableId}/data?limit=1&fields=${encodeURIComponent(fields)}&row_id=${rowId}`);

/** Design-time "Play test" for an n8n webhook button (designer-only, gated
 *  server-side on can_design). Fires the TEST webhook url (/webhook-test/...,
 *  derived from the production url or an explicit override) with the SAME
 *  payload shape a real press sends, so n8n's "Listen for test event" captures
 *  the true structure. body = { url, testUrl?, method?, awaitResult?, label?,
 *  buttonId?, widgetId?, context?{ tableId, rowId?, recordUuid?, fields? } }. */
export const runTestWebhook = (body) => apiPost('/api/actions/test-webhook', body);

/** Multiple rows by integer IDs -- scoped fetch for linked-record widgets (E1 S4). */
export const getBrRowsByIds = (tableId, ids = [], fields = '') => {
  const list = (Array.isArray(ids) ? ids : []).filter((v) => v != null).join(',');
  let url = `/api/baserow/tables/${tableId}/data?limit=0`;
  if (fields) url += `&fields=${encodeURIComponent(fields)}`;
  if (list)   url += `&row_ids=${encodeURIComponent(list)}`;
  return apiGet(url);
};

