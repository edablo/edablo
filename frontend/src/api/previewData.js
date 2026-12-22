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
// FIDELITY. Counts, sums, select/date grouping and the filter operators the
// shipped templates use are computed for real; an operator this module does not
// know lets the row THROUGH (a preview that shows a little too much is honest
// about being a preview; one that silently shows nothing is not).

export const PREVIEW_ID_FLOOR = 900000000;

let _tables = null;            // { [tableId]: { fields, rows } }

export function setPreviewData(payload) {
  const next = {};
  for (const t of (payload && payload.tables) || []) next[String(t.id)] = { fields: t.fields || [], rows: t.rows || [] };
  _tables = next;
}
export function clearPreviewData() { _tables = null; }
export const isPreviewTableId = (id) => Number(id) >= PREVIEW_ID_FLOOR;

// ---------------------------------------------------------------- filters --

const _fid = (ref) => { const m = String(ref ?? '').match(/(\d+)$/); return m ? `field_${m[1]}` : ''; };
const _iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** A relative-date token ("today", "tomorrow", an ISO date, or Baserow's
 *  "Europe/Warsaw??today" wire form) as YYYY-MM-DD, or null when unknown. */
export function resolveDay(value, now = new Date()) {
  const parts = String(value ?? '').split('?').filter(Boolean);
  for (const p of parts.length ? parts : ['']) {
    if (/^\d{4}-\d{2}-\d{2}/.test(p)) return p.slice(0, 10);
    const shift = { today: 0, yesterday: -1, tomorrow: 1 }[p];
    if (shift !== undefined) { const d = new Date(now); d.setDate(d.getDate() + shift); return _iso(d); }
  }
  return null;
}

const _text = (v) => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object' ? (x.value ?? x.name ?? '') : x)).join(', ');
  if (typeof v === 'object') return String(v.value ?? v.name ?? '');
  return String(v);
};
const _empty = (v) => v == null || v === '' || (Array.isArray(v) && v.length === 0);

const DATE_OPS = {
  eq: (d, x) => d === x, date_is: (d, x) => d === x,
  neq: (d, x) => d !== x, date_is_not: (d, x) => d !== x,
  lt: (d, x) => d < x, date_is_before: (d, x) => d < x,
  lte: (d, x) => d <= x, date_is_on_or_before: (d, x) => d <= x,
  gt: (d, x) => d > x, date_is_after: (d, x) => d > x,
  gte: (d, x) => d >= x, date_is_on_or_after: (d, x) => d >= x,
};

/** One condition against one row. Unknown operator -> true (see header). */
export function matchCondition(row, table, cond, now = new Date()) {
  const field = table.fields.find(f => f.id === _fid(cond.field));
  if (!field) return true;
  const raw = row[field.title];
  const op = String(cond.operator || cond.type || '');
  const val = cond.value;
  const num = (x) => Number(x);
  // On a DATE field the wire form compares days with the plain comparison names
  // (FilterControl resolves "today" to an ISO day and sends eq/gte/lte/...), and
  // the calendar's month window arrives the same way.
  if (/^Date/.test(field.uidt || '') && DATE_OPS[op]) {
    const day = resolveDay(val, now);
    if (!day) return true;
    if (_empty(raw)) return false;
    return DATE_OPS[op](String(raw).slice(0, 10), day);
  }
  switch (op) {
    case 'empty': case 'is_empty': return _empty(raw);
    case 'not_empty': case 'is_not_empty': return !_empty(raw);
    case 'equal': case 'eq': case 'is': case 'single_select_equal': case 'anyof':
      return _text(raw).toLowerCase() === _text(val).toLowerCase() || String(raw?.id ?? '') === String(val);
    case 'not_equal': case 'neq': case 'is_not': case 'single_select_not_equal':
      return _text(raw).toLowerCase() !== _text(val).toLowerCase();
    case 'contains': case 'like': return _text(raw).toLowerCase().includes(_text(val).toLowerCase());
    case 'contains_not': case 'not_like': case 'unlike': return !_text(raw).toLowerCase().includes(_text(val).toLowerCase());
    case 'higher_than': case 'gt': return !_empty(raw) && num(raw) > num(val);
    case 'higher_than_or_equal': case 'gte': return !_empty(raw) && num(raw) >= num(val);
    case 'lower_than': case 'lt': return !_empty(raw) && num(raw) < num(val);
    case 'lower_than_or_equal': case 'lte': return !_empty(raw) && num(raw) <= num(val);
    case 'boolean': return !!raw === (val === true || val === '1' || val === 'true' || val === 1);
    default: return true;
  }
}

/** A filter in either wire form: the panel's tree ({logicalOperator,
 *  conditions:[{type:'condition'|'group',...}]}) or Baserow's
 *  ({filter_type, filters:[{field,type,value}], groups}). */
export function matchFilter(row, table, filter, now = new Date()) {
  if (!filter || typeof filter !== 'object') return true;
  const any = String(filter.logicalOperator || filter.filter_type || 'and').toLowerCase() === 'or';
  // A group can sit among the leaves in BOTH forms ({type:'group'} inside
  // `conditions` or inside `filters`) as well as in Baserow's own `groups` list.
  const all = (filter.conditions || []).concat(filter.filters || []).filter(Boolean);
  const leaves = all.filter(c => c.type !== 'group');
  const groups = all.filter(c => c.type === 'group').concat(filter.groups || []);
  const results = leaves.map(c => matchCondition(row, table, c, now))
    .concat(groups.map(g => matchFilter(row, table, g, now)));
  if (!results.length) return true;
  return any ? results.some(Boolean) : results.every(Boolean);
}

const _parse = (s) => {
  if (!s) return null;
  if (typeof s === 'object') return s;
  try { return JSON.parse(s); } catch { return null; }
};

export function filterRows(table, ...filters) {
  const fs = filters.map(_parse).filter(Boolean);
  if (!fs.length) return table.rows;
  const now = new Date();
  return table.rows.filter(r => fs.every(f => matchFilter(r, table, f, now)));
}

// ------------------------------------------------------------- aggregates --

/** A stat tile's value over `rows`. */
export function aggregate(table, rows, aggregation, fieldRef) {
  const agg = String(aggregation || 'count_records');
  if (agg === 'count_records' || agg === 'count') return rows.length;
  const field = table.fields.find(f => f.id === _fid(fieldRef));
  if (!field) return rows.length;
  const vals = rows.map(r => r[field.title]).filter(v => !_empty(v));
  if (agg === 'count_filled' || agg === 'not_empty') return vals.length;
  if (agg === 'count_empty' || agg === 'empty') return rows.length - vals.length;
  if (agg === 'count_unique' || agg === 'unique') return new Set(vals.map(_text)).size;
  const nums = vals.map(Number).filter(n => !Number.isNaN(n));
  if (!nums.length) return agg === 'sum' ? 0 : null;
  if (agg === 'sum') return nums.reduce((a, b) => a + b, 0);
  if (agg === 'avg' || agg === 'average') return nums.reduce((a, b) => a + b, 0) / nums.length;
  if (agg === 'min') return Math.min(...nums);
  if (agg === 'max') return Math.max(...nums);
  return rows.length;
}

// Baserow's option colours as the hexes the chart draws (a handful is enough
// for a preview; an unknown name falls back to gray).
const _HEX = { blue: '#5b8def', green: '#4caf7d', red: '#e5605a', yellow: '#e8c547', orange: '#f0965a',
  purple: '#9b7fe6', cyan: '#4fc3d9', pink: '#ec7fb0', brown: '#a98467', gray: '#9aa3ad' };
const _hex = (name) => _HEX[String(name || '').replace(/^(light|dark)-/, '')] || _HEX.gray;
const EMPTY = '(empty)';

const _bucket = (iso, bucket) => {
  const d = String(iso).slice(0, 10);
  if (bucket === 'year') return d.slice(0, 4);
  if (bucket === 'day') return d;
  return d.slice(0, 7);                    // month, the chart's default
};

/** The chart endpoint's answer for an X field and one Y aggregate. */
export function chartAggregate(table, rows, body) {
  const xf = table.fields.find(f => f.id === _fid(body?.x?.fieldId));
  const yAgg = body?.y?.agg || 'count';
  const isDate = xf && xf.uidt === 'Date';
  const groups = new Map();
  for (const r of rows) {
    const raw = xf ? r[xf.title] : null;
    const keys = _empty(raw) ? [EMPTY]
      : isDate ? [_bucket(raw, body?.x?.dateBucket)]
        : Array.isArray(raw) ? raw.map(_text) : [_text(raw)];
    for (const k of keys) { if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
  }
  let cats = [...groups.keys()];
  const order = xf && xf.options ? xf.options.map(o => o.title) : null;
  if (order) cats = order.filter(c => groups.has(c)).concat(groups.has(EMPTY) ? [EMPTY] : []);
  else if (isDate) cats.sort();
  const data = cats.map(c => aggregate(table, groups.get(c) || [], yAgg === 'count' ? 'count_records' : yAgg, body?.y?.fieldId));
  return {
    categories: cats,
    categoryKeys: cats.map(c => (c === EMPTY ? null : c)),
    categoryColors: cats.map(c => (order ? (c === EMPTY ? _HEX.gray : _hex((xf.options.find(o => o.title === c) || {}).color)) : null)),
    series: [{ name: body?.y?.label || (yAgg === 'count' ? 'Count' : yAgg), key: '__y__', axis: 'left', color: null, data }],
    meta: { xType: isDate ? 'date' : (order ? 'select' : 'text'), grouped: false, agg: yAgg,
      bucket: isDate ? (body?.x?.dateBucket || 'month') : null, dualAxis: false, format: null, formatY2: null },
  };
}

// ------------------------------------------------------------- the router --

const _json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'Content-Type': 'application/json' },
});
const READ_ONLY = () => _json({ detail: 'This is a preview on sample data - nothing here can be changed.' }, 403);

function _stat(q) {
  const table = _tables[String(q.tableId)];
  if (!table) return { error: 'Not found', status: 404 };
  return { value: aggregate(table, filterRows(table, q.filters, q.where), q.aggregation, q.field), fieldMeta: null };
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
  if (rest === 'fields') return _json({ fields: table.fields });
  if (rest === 'data') return _json(_data(table, url));
  const one = rest.match(/^data\/(\d+)$/);
  if (one && method === 'GET') {
    const row = table.rows.find(r => Number(r.id) === Number(one[1]));
    return row ? _json(row) : _json({ detail: 'Not found' }, 404);
  }
  if (rest === 'chart-aggregate') return _json(chartAggregate(table, filterRows(table, body?.filters), body));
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
  return READ_ONLY();
}

/** apiFetch's first question. Returns a Response (or a Promise of one) when the
 *  request belongs to the preview, else null. `realFetch` sends the part of a
 *  mixed stat batch that belongs to the real page under the gallery. */
export function previewRespond(path, options = {}, realFetch = null) {
  if (!_tables) return null;
  const method = String(options.method || 'GET').toUpperCase();
  let url;
  try { url = new URL(path, 'http://preview.local'); } catch { return null; }
  const body = typeof options.body === 'string' ? _parse(options.body) : null;

  const m = url.pathname.match(/^\/api\/baserow\/tables\/(\d+)\/(.+?)\/?$/);
  if (m && isPreviewTableId(m[1])) {
    const table = _tables[m[1]];
    return table ? _tableRoute(table, m[2], url, method, body) : _json({ detail: 'Not found' }, 404);
  }

  if (url.pathname === '/api/widget-aggregate/batch' && Array.isArray(body?.queries)) {
    const mine = body.queries.map(q => isPreviewTableId(q.tableId));
    if (!mine.some(Boolean)) return null;
    const local = body.queries.map((q, i) => (mine[i] ? _stat(q) : null));
    if (mine.every(Boolean) || !realFetch) return _json({ results: local.map(r => r || { error: 'preview', status: 503 }) });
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
  if (!named) return null;
  if (method !== 'GET') return READ_ONLY();
  return _json({ fields: {}, cells: {}, list: [], forms: [], layouts: [] });
}
