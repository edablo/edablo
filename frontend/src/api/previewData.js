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
import { recompute } from './previewCompute';
import { importSchema } from './previewImport';
import { collatorCompare } from '../utils/sortingFns';

export const PREVIEW_ID_FLOOR = 900000000;

let _tables = null;            // { [tableId]: { id, fields, rows } }
let _writable = false;         // T2601 S3: the public demo page keeps changes in memory
let _closed = false;           // T2601 S2: nothing at all may leave the browser
let _pages = [];              // the template's pages: where a page button's action is read
let _compute = null;          // T2663: { steps, today }: how the computed cells are worked out again
let _codes = {};              // T2663: the barcodes of the sample data, drawn when the demo was built
let _me = '';                 // the demo's made-up person, for a button that writes "me"
const _writeListeners = new Set();

/** Register the sample data. `opts.writable` (the public demo page only) lets
 *  row changes be applied to these rows in memory; without it every write is
 *  refused, as in the gallery preview. */
export function setPreviewData(payload, opts = {}) {
  const next = {};
  for (const t of (payload && payload.tables) || []) next[String(t.id)] = { id: String(t.id), fields: t.fields || [], rows: t.rows || [], fieldMeta: t.fieldMeta || {}, recordLayouts: t.recordLayouts || null, recordForms: t.recordForms || null };
  const { steps, pairs } = (payload && payload.compute) || {};
  for (const [t, field, , back] of pairs || []) if (next[t]) (next[t].pairs ||= {})[field] = back;
  for (const [, back, t, field] of pairs || []) if (next[t]) (next[t].pairs ||= {})[field] = back;
  _compute = opts.writable && steps ? { steps, today: payload.today || payload.builtOn } : null;
  _tables = next;
  _writable = !!opts.writable;
  _pages = (payload && payload.pages) || [];
  _codes = (payload && payload.codes) || {};
  _me = (payload && payload.me && (payload.me.email || payload.me.name)) || '';
}
export function clearPreviewData() { _tables = null; _writable = false; _pages = []; _codes = {}; _compute = null; _me = ''; }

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

let _noPdf = 'PDF';
/** What the demo page says when a PDF is asked for: a server prints it, and there is none here. */
export function setClosedWords({ noPdf }) { _noPdf = noPdf || _noPdf; }

// T2662: a file the visitor adds (a signature, a photo) stays in this tab's memory.
// The answer has the shape of POST /api/upload-file; closedFile() finds it by its name.
const _files = new Map();
export const closedFile = (name) => _files.get(String(name)) || null;
function _keepFile(form) {
  const file = form.get('file');
  if (!file || typeof file === 'string') return _json({ detail: 'No file' }, 422);
  const ext = (/\.[a-z0-9]{1,8}$/i.exec(file.name || '') || [''])[0].toLowerCase();
  const name = `demofile-${_files.size + 1}${ext}`;
  _files.set(name, { blob: file, url: URL.createObjectURL(file) });
  return _json({ name, visible_name: file.name || name, original_name: file.name || name, size: file.size, mime_type: file.type || '', is_image: /^image\//.test(file.type || ''), uploaded_at: new Date().toISOString() });
}
// T2663: a server draws barcodes (POST /api/codes/qr). The demo brings those of its sample data;
// for any other text the cell shows the text and why there are no bars.
function _closedCodes(body) {
  const drawn = _codes[(body && body.kind) || 'qr'] || {};
  return _json({ codes: ((body && body.items) || []).map(({ id, text }) => (drawn[text] ? { id, uri: drawn[text] } : { id, error: 'The demo draws the barcodes of its sample data only' })) });
}
// The printout of a record: a template may bring one as a file of that record, named
// print-<...>.pdf. For every other record the page says why there is none.
function _closedPdf(path, body) {
  const table = path === '/api/pdf/record' && body && _tables && _tables[String(body.tableId)];
  const row = table && table.rows.find(r => Number(r.id) === Number(body.rowId));
  const file = row && Object.values(row).flatMap(v => (Array.isArray(v) ? v : [])).find(f => /^tplfile\.[a-z0-9_-]+\.print-[a-z0-9-]+\.pdf$/.test((f && f.name) || ''));
  return file ? fetch(`/api/file?name=${file.name}`) : _json({ detail: _noPdf }, 422);
}

// A filter the preview cannot count (previewFilters.PreviewUncountable) becomes
// an error ANSWER, never a number: 422 with the reason as `detail`.
const _guard = (fn) => {
  try { return fn(); } catch (e) {
    if (e && e.uncountable) return _json({ detail: e.message }, 422);
    throw e;
  }
};

// The number format a tile gets with its value (router_stat): the field's own
// prefix, suffix, decimals and separator, so money reads as money.
const _SEP = { SPACE_COMMA: 'space_comma', SPACE_PERIOD: 'space_period', COMMA_PERIOD: 'comma_period' };
function _numberMeta(table, ref) {
  const key = String(ref || '');
  const f = table.fields.find(x => x.id === key || x.id === `field_${key}` || x.title === key);
  if (!f || f.number_decimal_places == null) return null;
  return { prefix: f.number_prefix || '', suffix: f.number_suffix || '', decimalPlaces: Number(f.number_decimal_places) || 0,
    separator: _SEP[f.number_separator || ''] || 'no_formatting' };
}

function _stat(q) {
  const table = _tables[String(q.tableId)];
  if (!table) return { error: 'Not found', status: 404 };
  try {
    return { value: aggregate(table, filterRows(table, q.filters, q.where), q.aggregation, q.field), fieldMeta: _numberMeta(table, q.field) };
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
    // The panel sends { filters: { tabKey: WHERE string } } (api/baserow.js getTabCounts)
    // and reads { counts: { tabKey: n } }; scopeRowIds narrows to the rows of a record's list.
    const scope = Array.isArray(body?.scopeRowIds) ? new Set(body.scopeRowIds.map(Number)) : null;
    for (const [key, where] of Object.entries((body?.filters && typeof body.filters === 'object' && !Array.isArray(body.filters)) ? body.filters : {})) {
      const rows = filterRows(table, null, typeof where === 'string' ? where : '');
      counts[key] = scope ? rows.filter(r => scope.has(Number(r.id))).length : rows.length;
    }
    return _json({ counts });
  }
  // Candidates of a link picker: the rows of the linked table, named by its first
  // field. The same list shapes the server gives ([{id,label}], with `search` in
  // index mode); `q` narrows by name.
  const lo = method === 'GET' && rest.match(/^links\/(?:field_)?([^/]+)\/options$/);
  if (lo) {
    const field = table.fields.find(f => String(f.id).replace(/^field_/, '') === lo[1]);
    const target = field && _tables[String(field.link_row_table_id)];
    if (!target) return _json([]);
    const first = target.fields.find(f => f.primary) || target.fields[0];
    const q = (url.searchParams.get('q') || '').trim().toLowerCase();
    const index = url.searchParams.get('index');
    const list = target.rows.map((r) => {
      const v = first ? r[first.title] : '';
      const label = (v == null || v === '') ? 'Unnamed row' : String(v);
      return index ? { id: r.id, label, search: label.toLowerCase() } : { id: r.id, label };
    }).filter(o => !q || o.label.toLowerCase().includes(q));
    return _json(list.sort((x, y) => collatorCompare(x.label, y.label)));
  }
  if (method === 'GET') { _unheld(method, url.pathname); return _json({ list: [], fields: {}, counts: {} }); }
  if (_writable) {
    const w = _write(table, rest, method, _withPerson(table, rest, method, body, url), url);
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
// What was asked and is not held, for the proof and for whoever extends this file:
// "METHOD /path" with ids blanked, each once.
export const closedUnheld = [];
function _unheld(method, path) {
  const key = `${method || 'GET'} ${String(path || '').split('?')[0].replace(/\d{3,}/g, 'N')}`;
  if (closedUnheld.length < 200 && !closedUnheld.includes(key)) closedUnheld.push(key);
}
const _closedAnswer = (method, path) => { _unheld(method, path); return _json(_CLOSED_EMPTY); };

// ---- buttons (POST /api/actions/run) -------------------------------------
// In the panel the server reads the button from the stored page or record card
// and answers WHAT to do; the page then does it through the ordinary routes.
// Here the stored config is the template's own, already in memory.
const _ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const _plus = (days) => { const d = new Date(); d.setDate(d.getDate() + days); return d; };
const _WEEKS = { oneWeekAfterValue: 1, twoWeeksAfterValue: 2, fourWeeksAfterValue: 4 };
function _dynamic(val, current) {
  if (!val || typeof val !== 'object') return val;
  const now = new Date();
  switch (val.mode === 'dynamic' ? val.src : null) {
    case 'today': return _ymd(now);
    case 'now': return `${_ymd(now)}T${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    case 'tomorrow': return _ymd(_plus(1));
    case 'inOneWeek': return _ymd(_plus(7));
    case 'inOneMonth': { const d = new Date(); d.setMonth(d.getMonth() + 1); return _ymd(d); }
    case 'firstOfNextMonth': return _ymd(new Date(now.getFullYear(), now.getMonth() + 1, 1));
    case 'nextMonday': return _ymd(_plus(((8 - now.getDay()) % 7) || 7));
    case 'nextFridayAfterValue': {
      const cur = current ? new Date(String(current).slice(0, 10)) : null;
      const base = cur && !Number.isNaN(cur.getTime()) && cur > now ? cur : now;
      const d = new Date(base); d.setDate(d.getDate() + (((5 - d.getDay() + 7) % 7) || 7)); return _ymd(d);
    }
    case 'oneWeekAfterValue': case 'twoWeeksAfterValue': case 'fourWeeksAfterValue': {
      const cur = String(current || '').slice(0, 10);          // plain dates compare as text
      const [y, m, d] = (cur > _ymd(now) ? cur : _ymd(now)).split('-').map(Number);
      return _ymd(new Date(y, m - 1, d + 7 * _WEEKS[val.src]));
    }
    case 'otherField': return current === undefined || (current && typeof current === 'object') ? undefined : current;
    case 'currentUser': return _me;
    default: return undefined;                    // unknown source: the button refuses, as on the server
  }
}
function _findButton(node, id) {
  if (!node || typeof node !== 'object') return null;
  if (!Array.isArray(node) && node.action && (node.buttonId === id || node.id === id)) return node;
  for (const v of Array.isArray(node) ? node : Object.values(node)) { const hit = _findButton(v, id); if (hit) return hit; }
  return null;
}
const _fieldOf = (table, key) => table.fields.find(f => String(f.id).replace(/^field_/, '') === String(key).replace(/^field_/, ''));
// The made-up person as a value for `field`: their own row where it is a link (T2628).
function _meFor(field) {
  if (!_me || !/^Link/.test(field.uidt || '')) return _me || undefined;
  const people = _tables[String(field.link_row_table_id)];
  const row = people && people.rows.find(r => Object.values(r).includes(_me));
  return row ? [row.id] : undefined;
}
function _findWidget(node, id) {
  if (!node || typeof node !== 'object') return null;
  if (!Array.isArray(node) && node.type && node.config && node.id === id) return node;
  for (const v of Array.isArray(node) ? node : Object.values(node)) { const hit = _findWidget(v, id); if (hit) return hit; }
  return null;
}
// T2628, twin of backend/timer_person.py: a row added by a timer gets who made it.
function _withPerson(table, rest, method, body, url) {
  if (rest !== 'rows' || method !== 'POST') return body;
  const w = _findWidget(_pages, url.searchParams.get('widgetId'));
  const field = w && w.type === 'timer' && w.config.personFieldId ? _fieldOf(table, w.config.personFieldId) : null;
  return field ? { ...body, [field.title]: _meFor(field) } : body;
}
// {field id: value} -> {title: value} into `out`; false when the demo cannot set one of them.
function _named(table, byId, row, out) {
  for (const [key, val] of Object.entries(byId || {})) {
    const field = _fieldOf(table, key);
    const from = val && val.src === 'otherField' ? _fieldOf(table, val.field) : field;   // T2624: "paid" takes "amount"
    const v = field && from ? _dynamic(val, row[from.title]) : undefined;
    if (v === undefined) return false;
    out[field.title] = v;
  }
  return true;
}
// T2602: "Also set in linked records" (backend/also_set.py), over the rows held here.
function _alsoSet(host, also, row) {
  const out = [];
  for (const [via, byId] of Object.entries(also || {})) {
    const link = _fieldOf(host, via);
    const target = link && _tables[String(link.link_row_table_id)];
    for (const item of (target && Array.isArray(row[link.title])) ? row[link.title] : []) {
      const there = target.rows.find(r => Number(r.id) === Number(item.id));
      const values = {};
      if (there && _named(target, byId, there, values)) out.push({ tableId: String(target.id), rowId: Number(item.id), values });
    }
  }
  return out;
}
// T2035 / T2607: a button of a table that writes the rows the visitor ticked
// (backend/action_selected.py): every row gets the value worked out from its own.
function _runSelected(action, context) {
  const table = _tables[String(context.tableId)];
  if (context.rowIds.length > 200) return _json({ detail: { error: 'Too many rows selected for this button', max: 200 } }, 422);
  const rows = [];
  for (const rowId of [...new Set(context.rowIds.map(Number))]) {
    const values = {};
    const row = table && table.rows.find(r => Number(r.id) === rowId);
    if (!row || !_named(table, action.values, row, values)) return _json({ detail: 'This button names a row, a field or a value the demo cannot set' }, 422);
    rows.push({ rowId, values });
  }
  return _json({ ok: true, kind: 'setValues', scope: 'selected', tableId: String(context.tableId), rows });
}
function _runButton(body) {
  const rl = body && body.recordLayout;
  const host = rl && _tables[String(rl.tableId)];
  const button = _findButton(host ? host.recordLayouts : _pages, body && body.buttonId)
    || _findButton(Object.values(_tables).map(t => t.recordLayouts), body && body.buttonId);
  const action = button && button.action;
  if (!action) return _json({ detail: 'Button not found' }, 404);
  if (action.kind === 'setValues' && action.scope === 'selected' && action.values && body.context?.rowIds?.length) return _runSelected(action, body.context);
  const rowId = Number(body.context && body.context.rowId);
  if (action.kind === 'form' && action.tableId) return _json({ ok: true, kind: 'form', tableId: String(action.tableId), formId: action.formId || null });
  if (action.kind === 'delete' && host && rowId > 0) return _json({ ok: true, kind: 'delete', tableId: String(host.id), rowId });
  if (action.kind === 'setValues' && host && rowId > 0 && action.values) {
    const row = host.rows.find(r => Number(r.id) === rowId) || {};
    const values = {};
    if (!_named(host, action.values, row, values)) return _json({ detail: 'This button names a field or a value the demo cannot set' }, 422);
    return _json({ ok: true, kind: 'setValues', tableId: String(host.id), rowId, values, also: _alsoSet(host, action.alsoSet, row) });
  }
  // A web address or a webhook: nothing leaves the demo page.
  return _json({ ok: false, kind: 'none' });
}

// ---- forms (POST /api/record-forms/<table>/submit) -------------------------
// A form saves through its own route. The values the form itself owns (a locked
// field: the record the form was opened from, today, now, a fixed value) are
// set here as the server sets them; the rest is the visitor's input.
function _lockedFields(node, out = []) {
  if (!node || typeof node !== 'object') return out;
  if (!Array.isArray(node) && node.type === 'field' && node.config && node.config.locked) out.push(node.config);
  for (const v of Array.isArray(node) ? node : Object.values(node)) _lockedFields(v, out);
  return out;
}
// One change, and everything that is counted from it (T2663).
function _write(table, ...rest) {
  const w = previewWrite(_tables, table, ...rest);
  if (!w || !_compute || !w.tables.length) return w;
  w.tables = [...new Set([...w.tables, ...recompute(_tables, _compute.steps, _compute.today, (step, row, e) => console.warn(`demo: "${step.title}" of row ${row.id} keeps its value: ${e.message}`), w.tables)])];
  const fresh = (r) => { const now = r && r.id != null && table.rows.find(x => Number(x.id) === Number(r.id)); if (now) Object.assign(r, JSON.parse(JSON.stringify(now))); };
  if (w.body && !w.body.deleted) [w.body, w.body.row, ...(Array.isArray(w.body.items) ? w.body.items : [])].forEach(r => r && typeof r === 'object' && ('Id' in r) && fresh(r));
  return w;
}
function _submitForm(table, body) {
  const data = { ...((body && body.data) || {}) };
  const forms = table.recordForms;
  const list = forms && (forms.forms || forms.layouts);
  const form = (Array.isArray(list) && list.find(f => f && (f.formId === body.formId || f.id === body.formId))) || (Array.isArray(list) ? list[0] : null);
  const pctx = (body && body.parentCtx) || {};
  for (const cfg of _lockedFields(form)) {
    const field = table.fields.find(f => f.id === cfg.fieldId || f.id === `field_${cfg.fieldId}`);
    if (!field) continue;
    const src = cfg.defaultMode === 'dynamic' ? cfg.dynamicSource : null;
    if (src === 'parentRecord') {
      const rid = Number(pctx.rowId);
      data[field.title] = rid > 0 && (pctx.tableId == null || String(field.link_row_table_id) === String(pctx.tableId)) ? [rid] : (data[field.title] || []);
    } else if (src === 'today' || src === 'tomorrow' || src === 'now') data[field.title] = _dynamic({ mode: 'dynamic', src });
    else if (src === 'currentUser') { if (_me) data[field.title] = _meFor(field); }
    else data[field.title] = cfg.defaultValue;
  }
  const w = _write(table, 'rows', 'POST', data);
  const links = Object.fromEntries(Object.entries(data).map(([k, v]) => [k, Array.isArray(v) ? v.map(x => (x && typeof x === 'object' ? x : { id: x })) : v]));
  for (const t of (w.status || 200) < 400 ? _alsoSet(table, form && form.alsoSet, links) : []) {   // T2602
    const x = _write(_tables[t.tableId], `data/${t.rowId}`, 'PATCH', t.values);
    w.tables = [...new Set([...w.tables, ...x.tables])];
  }
  if (w.tables.length) _writeListeners.forEach(fn => { try { fn(w.tables); } catch { /* a listener must not undo the change */ } });
  return _json({ ...w.body, created: true, rowId: w.body.id }, w.status);
}

/** apiFetch's first question. Returns a Response (or a Promise of one) when the
 *  request belongs to the preview, else null. `realFetch` sends the part of a
 *  mixed stat batch that belongs to the real page under the gallery. */
export function previewRespond(path, options = {}, realFetch = null) {
  if (_closed && options.method === 'POST') {          // T2662: what a server does with files, sample data or not
    const route = String(path).split('?')[0];
    if (route === '/api/upload-file' && options.body instanceof FormData) return Promise.resolve(_keepFile(options.body));
    if (route === '/api/codes/qr') return Promise.resolve(_closedCodes(typeof options.body === 'string' ? _parse(options.body) : null));
    if (/^\/api\/pdf\//.test(route)) return Promise.resolve(_closedPdf(route, typeof options.body === 'string' ? _parse(options.body) : null));
  }
  if (!_tables) return _closed ? _closedAnswer(options.method, path) : null;
  const method = String(options.method || 'GET').toUpperCase();
  let url;
  try { url = new URL(path, 'http://preview.local'); } catch { return _closed ? _closedAnswer(method, path) : null; }
  const body = typeof options.body === 'string' ? _parse(options.body) : null;

  const sub = _writable && method === 'POST' && url.pathname.match(/^\/api\/record-forms\/(\d+)\/submit\/?$/);
  if (sub && _tables[sub[1]]) return _guard(() => _submitForm(_tables[sub[1]], body || {}));
  if (_writable && method === 'POST' && url.pathname === '/api/actions/run') return _guard(() => _runButton(body || {}));
  const m = url.pathname.match(/^\/api\/baserow\/tables\/(\d+)\/(.+?)\/?$/);
  if (m && isPreviewTableId(m[1])) {
    const table = _tables[m[1]];
    return table ? _tableRoute(table, m[2], url, method, body) : _json({ detail: 'Not found' }, 404);
  }

  if (url.pathname === '/api/widget-aggregate/batch' && Array.isArray(body?.queries)) {
    const mine = body.queries.map(q => isPreviewTableId(q.tableId));
    if (!mine.some(Boolean)) return _closed ? _closedAnswer(method, path) : null;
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
  if (!named) return _closed ? _closedAnswer(method, path) : null;
  if (method !== 'GET') return _writable ? _closedAnswer(method, path) : READ_ONLY();
  // Field settings the template carries (T2593 E1): required, select colours, ...
  const fm = url.pathname.match(/^\/api\/field-meta\/(\d+)\/?$/);
  // Record cards and forms of the template (T2593 E2): the envelope those routes answer.
  // The importer (T2626): its schema and the saved mappings, of which a demo has none.
  const im = url.pathname.match(/^\/api\/import-presets\/tables\/(\d+)(\/schema)?\/?$/);
  if (im && _tables[im[1]]) return _json(im[2] ? importSchema(_tables[im[1]]) : { table_id: Number(im[1]), presets: [] });
  const rl = url.pathname.match(/^\/api\/record-(layouts|forms)\/(\d+)\/?$/);
  if (rl && _tables[rl[2]]) {
    const env = rl[1] === 'layouts' ? _tables[rl[2]].recordLayouts : _tables[rl[2]].recordForms;
    if (env) return _json(env);
  }
  if (fm && _tables[fm[1]]) return _json({ fields: _tables[fm[1]].fieldMeta, cells: {}, list: [], forms: [], layouts: [] });
  _unheld(method, url.pathname);
  return _json({ fields: {}, cells: {}, list: [], forms: [], layouts: [] });
}
