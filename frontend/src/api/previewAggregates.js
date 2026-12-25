// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewAggregates.js -- the aggregate half of the in-browser preview data
// layer (T2294, split out of previewData.js in T2601): stat tile values, the
// chart endpoint and the pivot endpoint, computed over rows held in memory.
//
// SERVER TWINS, read before changing an answer here:
//   chartAggregate  backend/router_chart.py  _chart_aggregate
//   pivotAggregate  backend/router_pivot.py  _pivot_aggregate
//   bucket labels   backend/dim_sql.py       _DATE_FMT
// The response SHAPES are the server's, key for key, because the real widgets
// read them. What is deliberately not reproduced: number formats inherited from
// the field (a preview field carries none), the collation locale header (the
// browser's own collator orders labels) and the size caps.

import { fieldKey, cellText, cellEmpty, cellDay, filterRows } from './previewFilters';

export const EMPTY = '(empty)';

// Baserow's option colours as the hexes the chart draws (a handful is enough
// for a preview; an unknown name falls back to gray).
const _HEX = { blue: '#5b8def', green: '#4caf7d', red: '#e5605a', yellow: '#e8c547', orange: '#f0965a',
  purple: '#9b7fe6', cyan: '#4fc3d9', pink: '#ec7fb0', brown: '#a98467', gray: '#9aa3ad' };
const _hex = (name) => _HEX[String(name || '').replace(/^(light|dark)-/, '')] || _HEX.gray;

const _field = (table, ref) => table.fields.find(f => f.id === fieldKey(ref)) || null;
const _round = (v) => (typeof v === 'number' && Number.isFinite(v) ? (Number.isInteger(v) ? v : Math.round(v * 100) / 100) : v);
const _collator = new Intl.Collator(undefined, { sensitivity: 'base', numeric: false });

/** A stat tile's value over `rows`. */
export function aggregate(table, rows, aggregation, fieldRef) {
  const agg = String(aggregation || 'count_records');
  if (agg === 'count_records' || agg === 'count') return rows.length;
  const field = _field(table, fieldRef);
  if (!field) return rows.length;
  const vals = rows.map(r => r[field.title]).filter(v => !cellEmpty(v));
  if (agg === 'count_filled' || agg === 'not_empty') return vals.length;
  if (agg === 'count_empty' || agg === 'empty') return rows.length - vals.length;
  if (agg === 'count_unique' || agg === 'unique' || agg === 'distinct') return new Set(vals.map(cellText)).size;
  const nums = vals.map(Number).filter(n => !Number.isNaN(n));
  if (!nums.length) return agg === 'sum' ? 0 : null;
  if (agg === 'sum') return nums.reduce((a, b) => a + b, 0);
  if (agg === 'avg' || agg === 'average') return nums.reduce((a, b) => a + b, 0) / nums.length;
  if (agg === 'min') return Math.min(...nums);
  if (agg === 'max') return Math.max(...nums);
  if (agg === 'median') {
    const s = [...nums].sort((a, b) => a - b); const m = Math.floor(s.length / 2);
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }
  return rows.length;
}

// The chart and pivot vocabulary: count, distinct, sum, avg, median, min, max.
const _ZERO_FILL = new Set(['count', 'distinct', 'sum']);
const _metric = (table, rows, agg, fieldRef) => _round(aggregate(table, rows, agg === 'count' ? 'count_records' : agg, fieldRef));

// ------------------------------------------------------------- dimensions --

const _isDate = (f) => !!f && /^(Date|CreatedTime|LastModifiedTime)/.test(f.uidt || '');

/** A day as the server's bucket label (dim_sql._DATE_FMT over date_trunc). */
export function dateBucket(iso, bucket) {
  const d = cellDay(iso);
  if (!d) return null;
  if (bucket === 'year') return d.slice(0, 4);
  if (bucket === 'day') return d;
  if (bucket === 'quarter') return `${d.slice(0, 4)}-Q${Math.floor((Number(d.slice(5, 7)) - 1) / 3) + 1}`;
  if (bucket === 'week') {                 // date_trunc('week') = the ISO Monday
    const t = new Date(Date.UTC(Number(d.slice(0, 4)), Number(d.slice(5, 7)) - 1, Number(d.slice(8, 10))));
    t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7));
    return t.toISOString().slice(0, 10);
  }
  return d.slice(0, 7);                    // month, the default
}

const _BUCKETS = new Set(['day', 'week', 'month', 'quarter', 'year']);
const _bucketOf = (b) => (_BUCKETS.has(String(b || '').toLowerCase()) ? String(b).toLowerCase() : 'month');

/** A dimension over one field: how a row lands in its labels. A link or a
 *  multiple select puts the row under EACH of its values (the server's join). */
function dimension(table, fieldRef, bucket) {
  const f = _field(table, fieldRef);
  const kind = !f ? 'raw' : _isDate(f) ? 'date' : (f.uidt === 'SingleSelect' ? 'select' : (/^Link/.test(f.uidt || '') ? 'text' : 'raw'));
  const labels = (row) => {
    const raw = f ? row[f.title] : null;
    if (cellEmpty(raw)) return [EMPTY];
    if (kind === 'date') { const b = dateBucket(raw, bucket); return [b == null ? EMPTY : b]; }
    return Array.isArray(raw) ? raw.map(cellText) : [cellText(raw)];
  };
  const options = kind === 'select' && Array.isArray(f.options) ? f.options : null;
  const order = options ? new Map(options.map((o, i) => [String(o.title), i])) : null;
  const color = (label) => (!options ? null : label === EMPTY ? _HEX.gray : _hex((options.find(o => String(o.title) === label) || {}).color));
  return { field: f, kind, labels, order, color };
}

function groupBy(rows, labelsOf) {
  const out = new Map();
  for (const r of rows) for (const k of labelsOf(r)) { if (!out.has(k)) out.set(k, []); out.get(k).push(r); }
  return out;
}

// Numbers first (numerically), then text by the reader's collation; "(empty)"
// last. The server orders the same way through backend/collation.py.
const _labelCmp = (a, b) => {
  if (a === EMPTY || b === EMPTY) return a === b ? 0 : (a === EMPTY ? 1 : -1);
  const na = Number(a), nb = Number(b);
  const an = a !== '' && !Number.isNaN(na), bn = b !== '' && !Number.isNaN(nb);
  if (an && bn) return na - nb;
  if (an !== bn) return an ? -1 : 1;
  return _collator.compare(a, b);
};

// ------------------------------------------------------------------ chart --

/** The chart endpoint's answer: X, an optional second field (stack / series),
 *  one Y aggregate and an optional second axis. `body.drill` asks for row ids. */
export function chartAggregate(table, rows, body) {
  const x = body?.x || {};
  const y = body?.y || {};
  const xd = dimension(table, x.fieldId, _bucketOf(x.dateBucket));
  const gd = body?.group?.fieldId && _field(table, body.group.fieldId) ? dimension(table, body.group.fieldId, 'month') : null;
  const yAgg = String(y.agg || 'count').toLowerCase();
  const scope = Array.isArray(body?.scopeRowIds) ? new Set(body.scopeRowIds.map(Number)) : null;
  let base = scope ? rows.filter(r => scope.has(Number(r.id))) : rows;

  if (body?.drill && typeof body.drill === 'object') {
    const d = body.drill;
    const want = Array.isArray(d.categories) ? d.categories.map(c => (c == null ? EMPTY : String(c))) : [d.category == null ? EMPTY : String(d.category)];
    let hit = base.filter(r => xd.labels(r).some(l => want.includes(l)));
    if (gd && 'group' in d) { const g = d.group == null ? EMPTY : String(d.group); hit = hit.filter(r => gd.labels(r).includes(g)); }
    return { rowIds: [...new Set(hit.map(r => r.id))] };
  }

  if (!x.includeEmpty) base = base.filter(r => !xd.labels(r).includes(EMPTY));
  const byX = groupBy(base, xd.labels);
  const total = new Map([...byX].map(([c, rs]) => [c, _metric(table, rs, yAgg, y.fieldId)]));
  const num = (c) => (typeof total.get(c) === 'number' ? total.get(c) : 0);

  let cats = [...byX.keys()];
  const sort = String(x.sort || 'x').toLowerCase();
  const desc = String(x.order || 'asc').toLowerCase() === 'desc';
  if (sort === 'value') cats.sort((a, b) => num(a) - num(b));
  else if (sort === 'options' && xd.order) {
    cats.sort((a, b) => (a === EMPTY) - (b === EMPTY) || (xd.order.get(a) ?? 1e9) - (xd.order.get(b) ?? 1e9) || _labelCmp(a, b));
  } else cats.sort(_labelCmp);
  if (desc) cats.reverse();
  const limit = Number(x.limit) || 0;
  if (limit > 0 && cats.length > limit) {
    const top = new Set([...byX.keys()].sort((a, b) => num(b) - num(a)).slice(0, limit));
    cats = cats.filter(c => top.has(c));
  }

  const fill = _ZERO_FILL.has(yAgg) && !body?.sparse ? 0 : null;
  let series;
  if (gd) {
    const names = [...groupBy(base, gd.labels).keys()];
    names.sort((a, b) => (a === EMPTY) - (b === EMPTY) || (gd.order ? (gd.order.get(a) ?? 1e9) - (gd.order.get(b) ?? 1e9) : 0) || _labelCmp(a, b));
    series = names.map(s => ({
      name: s, key: s === EMPTY ? null : s, axis: 'left', color: gd.kind === 'select' ? gd.color(s) : null,
      data: cats.map(c => { const rs = (byX.get(c) || []).filter(r => gd.labels(r).includes(s)); return rs.length ? _metric(table, rs, yAgg, y.fieldId) : fill; }),
    }));
  } else {
    series = [{ name: y.label || (yAgg === 'count' ? 'Count' : yAgg), key: null, axis: 'left', color: null,
      data: cats.map(c => total.get(c) ?? fill) }];
  }

  const y2 = body?.y2 || {};
  const y2Agg = String(y2.agg || '').toLowerCase();
  const y2On = ['count', 'distinct', 'sum', 'avg', 'median', 'min', 'max'].includes(y2Agg);
  if (y2On) {
    series.push({ name: y2.label || (y2Agg === 'count' ? 'Count' : y2Agg), key: '__y2__', axis: 'right', color: null,
      data: cats.map(c => _metric(table, byX.get(c) || [], y2Agg, y2.fieldId) ?? (_ZERO_FILL.has(y2Agg) ? 0 : null)) });
  }

  return {
    categories: cats,
    categoryKeys: cats.map(c => (c === EMPTY ? null : c)),
    categoryColors: cats.map(c => (xd.order ? xd.color(c) : null)),
    series, dropped_conditions: [],
    meta: { xType: xd.kind, grouped: !!gd, agg: yAgg, bucket: xd.kind === 'date' ? _bucketOf(x.dateBucket) : null,
      dualAxis: y2On, format: null, formatY2: null },
  };
}

// ------------------------------------------------------------------ pivot --

function monthAxis(lo, hi) {
  const out = []; let [y, m] = lo.split('-').map(Number); const [hy, hm] = hi.split('-').map(Number);
  while ((y < hy || (y === hy && m <= hm)) && out.length < 600) { out.push(`${y}-${String(m).padStart(2, '0')}`); m += 1; if (m > 12) { m = 1; y += 1; } }
  return out;
}
const yearAxis = (lo, hi) => { const out = []; for (let y = Number(lo); y <= Number(hi) && out.length < 600; y += 1) out.push(String(y)); return out; };
const _RANGE_RE = { month: /^\d{4}-\d{2}$/, year: /^\d{4}$/ };

/** The pivot endpoint's answer: a rows dimension, an optional parent group and
 *  a list of metrics, each with its own optional filter. */
export function pivotAggregate(table, rows, body) {
  const rc = body?.rows || {};
  const gc = rc.group && typeof rc.group === 'object' ? rc.group : {};
  const bucket = _bucketOf(rc.dateBucket);
  const xd = dimension(table, rc.fieldId, bucket);
  const gd = gc.fieldId && _field(table, gc.fieldId) ? dimension(table, gc.fieldId, bucket) : null;
  const desc = String(rc.order || 'desc').toLowerCase() !== 'asc';
  const scope = Array.isArray(body?.scopeRowIds) ? new Set(body.scopeRowIds.map(Number)) : null;
  let base = scope ? rows.filter(r => scope.has(Number(r.id))) : rows;
  if (!rc.includeEmpty) base = base.filter(r => !xd.labels(r).includes(EMPTY));

  const cfg = Array.isArray(body?.metrics) ? body.metrics : [];
  const metricOut = cfg.map((m, i) => ({
    key: String((m && m.key) || `m${i}`), label: String((m && m.label) || (m && m.agg) || 'count'),
    suffix: String((m && m.suffix) || ''), prefix: String((m && m.prefix) || ''), agg: String((m && m.agg) || 'count').toLowerCase(),
  }));
  // A metric's own filter narrows the rows IT aggregates (the server's FILTER (WHERE ...)).
  const passes = cfg.map(m => { const f = m && m.filter; if (!f) return null; const keep = new Set(filterRows(table, f)); return (r) => keep.has(r); });
  const vals = (rs) => cfg.map((m, i) => _metric(table, passes[i] ? rs.filter(passes[i]) : rs, metricOut[i].agg, m && m.fieldId));
  const fills = metricOut.map(mo => (_ZERO_FILL.has(mo.agg) ? 0 : null));
  const cell = (v, i) => (v == null ? fills[i] : v);

  const byX = groupBy(base, xd.labels);
  const hasEmpty = byX.has(EMPTY);
  const dataCats = [...byX.keys()].filter(c => c !== EMPTY).sort(_labelCmp);
  let cats = dataCats; let filled = false;
  if (xd.kind === 'date' && rc.fillEmpty !== false && (bucket === 'month' || bucket === 'year')) {
    const re = _RANGE_RE[bucket];
    const lo = re.test(String(rc.rangeFrom || '')) ? String(rc.rangeFrom) : (dataCats[0] || '');
    const hi = re.test(String(rc.rangeTo || '')) ? String(rc.rangeTo) : (dataCats[dataCats.length - 1] || '');
    if (lo && hi && lo <= hi) { cats = bucket === 'month' ? monthAxis(lo, hi) : yearAxis(lo, hi); filled = true; }
  }
  if (desc) cats = [...cats].reverse();
  if (hasEmpty) cats = cats.concat([EMPTY]);

  const meta = { xType: xd.kind, bucket: xd.kind === 'date' ? bucket : null, filled, truncated: false, axisTrimmed: false };
  const totals = vals(base);

  if (!gd) {
    const perCat = new Map([...byX].map(([c, rs]) => [c, vals(rs)]));
    metricOut.forEach((mo, i) => { mo.data = cats.map(c => (perCat.has(c) ? cell(perCat.get(c)[i], i) : fills[i])); });
    return { categories: cats, metrics: metricOut, totals, dropped_conditions: [], meta };
  }

  const byG = groupBy(base, gd.labels);
  const subs = new Map([...byG].map(([g, rs]) => [g, vals(rs)]));
  let glabels = [...byG.keys()];
  const order = String(gc.order || 'label').toLowerCase();
  let dir = String(gc.dir || '').toLowerCase();
  if (dir !== 'asc' && dir !== 'desc') dir = order === 'value' ? 'desc' : 'asc';
  if (order === 'value') {
    const mi = Math.max(0, metricOut.findIndex(mo => mo.key === String(gc.metricKey || '')));
    const sign = dir === 'desc' ? -1 : 1;
    glabels.sort((a, b) => (a === EMPTY) - (b === EMPTY) || (subs.get(a)[mi] == null) - (subs.get(b)[mi] == null)
      || sign * ((subs.get(a)[mi] || 0) - (subs.get(b)[mi] || 0)) || _labelCmp(a, b));
  } else {
    glabels.sort(_labelCmp);
    if (dir === 'desc') glabels = glabels.filter(g => g !== EMPTY).reverse().concat(glabels.filter(g => g === EMPTY));
  }
  const pos = new Map(cats.map((c, i) => [c, i]));
  const groups = glabels.map(g => {
    const mine = groupBy(byG.get(g), xd.labels);
    let gcats;
    if (filled) {
      // A continuous axis: the run from the group's first to its last bucket,
      // so an empty month INSIDE the group still prints as 0.
      const hit = [...mine.keys()].filter(c => c !== EMPTY && pos.has(c)).map(c => pos.get(c)).sort((a, b) => a - b);
      gcats = hit.length ? cats.slice(hit[0], hit[hit.length - 1] + 1) : [];
      if (mine.has(EMPTY) && pos.has(EMPTY)) gcats = gcats.filter(c => c !== EMPTY).concat([EMPTY]);
    } else {
      gcats = [...mine.keys()].filter(c => c !== EMPTY).sort(_labelCmp);
      if (desc) gcats.reverse();
      if (mine.has(EMPTY)) gcats.push(EMPTY);
    }
    const per = new Map([...mine].map(([c, rs]) => [c, vals(rs)]));
    return {
      key: g, label: g, cats: gcats,
      metrics: metricOut.map((mo, i) => ({ key: mo.key, data: gcats.map(c => (per.has(c) ? cell(per.get(c)[i], i) : fills[i])) })),
      subtotals: subs.get(g) || metricOut.map(() => null),
    };
  });
  return {
    categories: cats, metrics: metricOut, groups, totals, dropped_conditions: [],
    meta: { ...meta, grouped: true, sparse: !filled, groupsShown: groups.length, groupsTotal: groups.length, groupType: gd.kind },
  };
}
