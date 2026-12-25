// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewData.js -- T2294: the template gallery's LIVE preview runs the real
// page widgets on sample data held in the browser. This module is the seam.
//
// HOW. The server renders a template against FAKE table and field ids, far above
// anything Baserow hands out (>= 900,000,000 -- app_templates.PREVIEW_BASE), and
// sends the sample rows along. While a preview is open that dataset is
// registered here, and apiFetch asks previewRespond() first: a request that
// names one of the fake tables is answered from memory and never leaves the
// browser. Everything else passes through untouched -- the page under the
// gallery keeps working.
//
// WHY BY ID RANGE and not a "preview mode" flag: a flag would have to be
// threaded through every widget and hook, and the one that forgot it would
// query the tenant. An id no real table can have needs no cooperation -- the
// widgets do not know they are in a preview, which is the point of previewing
// with the REAL ones.
//
// ZERO WRITES (Verify 2 of the ticket). A non-read request that names a preview
// id is refused HERE with a 403 -- it is never sent, so the network log of a
// preview holds no POST/PATCH/DELETE to the tenant. Several READS are POSTs
// (chart-aggregate, the stat batch, footers, tab counts), so requests are
// classified by URL, never by method.
//
// FIDELITY. Counts, sums, grouping, the chart (with a second field) and the
// pivot are computed for real, and a date condition means what it means on the
// server. An OPERATOR this module does not know lets the row THROUGH (a preview
// that shows a little too much is honest about being a preview; one that
// silently shows nothing is not). A relative DATE it cannot resolve is the
// opposite case (T2601): letting rows through gave a confident wrong number, so
// the request is answered with an error and the widget says it cannot count.

import { filterRows, parseJson as _parse } from './previewFilters';
import { aggregate, chartAggregate, pivotAggregate } from './previewAggregates';
import { previewWrite } from './previewWrites';

export const PREVIEW_ID_FLOOR = 900000000;

let _tables = null;            // { [tableId]: { id, fields, rows } }
let _writable = false;         // T2601 S3: the public demo page keeps changes in memory
let _closed = false;           // T2601 S2: nothing at all may leave the browser
const _writeListeners = new Set();

/** Register the sample data. `opts.writable` (the public demo page only) lets
 *  row changes be applied to these rows in memory; without it every write is
 *  refused, as in the gallery preview. */
export function setPreviewData(payload, opts = {}) {
  const next = {};
  for (const t of (payload && payload.tables) || []) next[String(t.id)] = { id: String(t.id), fields: t.fields || [], rows: t.rows || [], fieldMeta: t.fieldMeta || {}, recordLayouts: t.recordLayouts || null, recordForms: t.recordForms || null };
  _tables = next;
  _writable = !!opts.writable;
}
export function clearPreviewData() { _tables = null; _writable = false; }

/** T2601 S2: the CLOSED data layer of the public demo page. Once on, a request
 *  that is not answered from the sample data gets an empty answer HERE and is
 *  never sent -- there is no server behind that page to ask, and a 401 from one
 *  would send the visitor to a sign-in form. Never switched on inside the panel. */
export function setClosedLayer(on) { _closed = !!on; }
export const isClosedLayer = () => _closed;

/** Told after every change in memory: fn(tableIds). The demo page turns this
 *  into the refresh event the widgets already listen for. */
export function onPreviewWrite(fn) { _writeListeners.add(fn); return () => _writeListeners.delete(fn); }
export const isPreviewTableId = (id) => Number(id) >= PREVIEW_ID_FLOOR;

// The filter and aggregate halves live beside this file (T2601): previewFilters.js
// (conditions, relative dates) and previewAggregates.js (tiles, chart, pivot).
export { matchCondition, matchFilter, filterRows, PreviewUncountable } from './previewFilters';
export { aggregate, chartAggregate, pivotAggregate } from './previewAggregates';

// ------------------------------------------------------------- the router --

const _json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'Content-Type': 'application/json' },
});
const READ_ONLY = () => _json({ detail: 'This is a preview on sample data - nothing here can be changed.' }, 403);

// A filter the preview cannot count (previewFilters.PreviewUncountable) becomes
// an error ANSWER, never a number: 422 with the reason as `detail`.
const _guard = (fn) => {
  try { return fn(); } catch (e) {
    if (e && e.uncountable) return _json({ detail: e.message }, 422);
    throw e;
  }
};

function _stat(q) {
  const table = _tables[String(q.tableId)];
  if (!table) return { error: 'Not found', status: 404 };
  try {
    return { value: aggregate(table, filterRows(table, q.filters, q.where), q.aggregation, q.field), fieldMeta: null };
  } catch (e) {
    if (e && e.uncountable) return { error: e.message, status: 422 };
    throw e;
  }
}

function _data(table, url) {
  const p = url.searchParams;
  const ids = (p.get('row_ids') || p.get('row_id') || '').split(',').filter(Boolean).map(Number);
  let rows = filterRows(table, p.get('filters'));
  if (ids.length) rows = rows.filter(r => ids.includes(Number(r.id)));
  const total = rows.length;
  const offset = Number(p.get('offset') || 0);
  // limit=0 is the panel's "every row" (the calendar asks that way), not "none".
  const limit = Number(p.get('limit') || 0);
  return { list: limit > 0 ? rows.slice(offset, offset + limit) : rows.slice(offset), total };
}

function _tableRoute(table, rest, url, method, body) {
  return _guard(() => _tableRouteRaw(table, rest, url, method, body));
}

function _tableRouteRaw(table, rest, url, method, body) {
  if (rest === 'fields') return _json({ fields: table.fields });
  if (rest === 'data') return _json(_data(table, url));
  const one = rest.match(/^data\/(\d+)$/);
  if (one && method === 'GET') {
    const row = table.rows.find(r => Number(r.id) === Number(one[1]));
    return row ? _json(row) : _json({ detail: 'Not found' }, 404);
  }
  if (rest === 'chart-aggregate') return _json(chartAggregate(table, filterRows(table, body?.filters), body));
  if (rest === 'pivot-aggregate') return _json(pivotAggregate(table, filterRows(table, body?.filters), body));
  if (rest === 'aggregate') {
    const rows = filterRows(table, body?.filters);
    const results = {};
    for (const a of body?.aggregations || []) {
      results[a.key || `${a.fieldId}:${a.aggType}`] = { type: a.aggType, value: aggregate(table, rows, a.aggType, a.fieldId) };
    }
    return _json({ results, rowCount: rows.length });
  }
  if (rest === 'tab-counts') {
    const counts = {};
    for (const tab of body?.tabs || []) counts[tab.id ?? tab.key] = filterRows(table, body?.filters, tab.filters).length;
    return _json({ counts });
  }
  if (method === 'GET') return _json({ list: [], fields: {}, counts: {} });
  if (_writable) {
    const w = previewWrite(_tables, table, rest, method, body, url);
    if (w) {
      if (w.tables.length) _writeListeners.forEach(fn => { try { fn(w.tables); } catch { /* a listener must not undo the change */ } });
      return _json(w.body, w.status);
    }
  }
  return READ_ONLY();
}

// What the closed layer says to a request nothing in memory answers: an empty
// success. Not an error -- an error would raise toasts and offline overlays for
// things a demo simply does not have (preferences, comments, history).
const _CLOSED_EMPTY = { fields: {}, cells: {}, list: [], forms: [], layouts: [], items: [], results: [], counts: {}, users: [], value: null };
const _closedAnswer = () => _json(_CLOSED_EMPTY);

/** apiFetch's first question. Returns a Response (or a Promise of one) when the
 *  request belongs to the preview, else null. `realFetch` sends the part of a
 *  mixed stat batch that belongs to the real page under the gallery. */
export function previewRespond(path, options = {}, realFetch = null) {
  if (!_tables) return _closed ? _closedAnswer() : null;
  const method = String(options.method || 'GET').toUpperCase();
  let url;
  try { url = new URL(path, 'http://preview.local'); } catch { return _closed ? _closedAnswer() : null; }
  const body = typeof options.body === 'string' ? _parse(options.body) : null;

  const m = url.pathname.match(/^\/api\/baserow\/tables\/(\d+)\/(.+?)\/?$/);
  if (m && isPreviewTableId(m[1])) {
    const table = _tables[m[1]];
    return table ? _tableRoute(table, m[2], url, method, body) : _json({ detail: 'Not found' }, 404);
  }

  if (url.pathname === '/api/widget-aggregate/batch' && Array.isArray(body?.queries)) {
    const mine = body.queries.map(q => isPreviewTableId(q.tableId));
    if (!mine.some(Boolean)) return _closed ? _closedAnswer() : null;
    const local = body.queries.map((q, i) => (mine[i] ? _stat(q) : null));
    if (mine.every(Boolean) || !realFetch || _closed) return _json({ results: local.map(r => r || { error: 'preview', status: 503 }) });
    // A mixed batch: the tiles of the real page under the gallery share the
    // 20 s poll. Send only THEIR queries on, then stitch the answers back in.
    const rest = body.queries.filter((_q, i) => !mine[i]);
    return realFetch(path, { ...options, body: JSON.stringify({ ...body, queries: rest }) }).then(async (res) => {
      if (!res.ok) return res;
      const real = ((await res.json()).results) || [];
      let k = 0;
      return _json({ results: local.map(r => r || real[k++] || {}) });
    });
  }
  if (url.pathname === '/api/widget-aggregate/multi' && (body?.sources || []).some(s => isPreviewTableId(s.tableId))) {
    return _json({ value: null, partials: [] });
  }

  // Anything else that names a preview table (field meta, record layouts,
  // provenance, link options, ...): an empty read, or a refused write.
  const tail = url.pathname.match(/\/(\d{9,})(?:\/|$)/);
  const named = (tail && isPreviewTableId(tail[1])) || isPreviewTableId(url.searchParams.get('tableId'))
    || (body && isPreviewTableId(body.tableId));
  if (!named) return _closed ? _closedAnswer() : null;
  if (method !== 'GET') return _writable ? _closedAnswer() : READ_ONLY();
  // Field settings the template carries (T2593 E1): required, select colours, ...
  const fm = url.pathname.match(/^\/api\/field-meta\/(\d+)\/?$/);
  // Record cards and forms of the template (T2593 E2): the envelope those routes answer.
  const rl = url.pathname.match(/^\/api\/record-(layouts|forms)\/(\d+)\/?$/);
  if (rl && _tables[rl[2]]) {
    const env = rl[1] === 'layouts' ? _tables[rl[2]].recordLayouts : _tables[rl[2]].recordForms;
    if (env) return _json(env);
  }
  if (fm && _tables[fm[1]]) return _json({ fields: _tables[fm[1]].fieldMeta, cells: {}, list: [], forms: [], layouts: [] });
  return _json({ fields: {}, cells: {}, list: [], forms: [], layouts: [] });
}
