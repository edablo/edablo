// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewCompute.js -- T2663: formulas, counts and lookups of the public demo, worked out
// again after a visitor's change. In the installed app the database does this; before, a demo
// kept the numbers of the morning it was built, so a picked article did not leave the stock.
//
// The browser does not read formulas. backend/template_compute.py (steps) sends each one as the
// parsed tree, in the order to work them out, and this file is the twin of its evaluate() and of
// backend/formula_eval.py. scripts/test_demo_compute.cjs works out every cell of every demo here
// and compares it with what the server wrote.

const DAY = 86400000;
const _pad = (n) => String(n).padStart(2, '0');
const _day = (d) => `${d.getUTCFullYear()}-${_pad(d.getUTCMonth() + 1)}-${_pad(d.getUTCDate())}`;
const _time = (d) => `${_pad(d.getUTCHours())}:${_pad(d.getUTCMinutes())}:${_pad(d.getUTCSeconds())}`;

function toDate(v) {
  if (v instanceof Date) return v;
  const m = String(v ?? '').trim().match(/^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(:\d{2})?)?/);
  if (!m) throw new Error('not a date');
  return new Date(`${m[1]}T${m[2] || '00:00'}${m[3] || ':00'}Z`);
}
function toNum(v) {
  if (v === true) return 1;
  if (v == null || v === '' || v === false) return 0;
  const n = typeof v === 'number' ? v : (typeof v === 'string' && v.trim() ? Number(v) : NaN);
  if (!Number.isFinite(n)) throw new Error('not a number');
  return n;
}
function toText(v) {
  if (v == null) return '';
  if (typeof v === 'number') return String(Number(v.toPrecision(15)));
  if (v instanceof Date) return `${_day(v)}T${_time(v)}`;
  return Array.isArray(v) ? v.map(toText).join(', ') : String(v);
}
function toBool(v) {
  if (typeof v === 'string') return !['', 'false', '0'].includes(v.trim().toLowerCase());
  return Array.isArray(v) ? v.length > 0 : !!v;
}
const _blank = (v) => v == null || v === '' || (Array.isArray(v) && !v.length);
const _isNum = (v) => v == null || typeof v === 'number' || typeof v === 'boolean' || (typeof v === 'string' && (v === '' || (v.trim() !== '' && Number.isFinite(Number(v)))));

/** A half goes away from zero, as in the database: 382.50 * 0.19 is 72.68. */
export function roundHalfUp(v, digits = 0) {
  if (Number.isInteger(v)) return v || 0;
  const s = Math.abs(v).toPrecision(15);
  if (s.includes('e')) return v;
  return Math.sign(v) * Number(`${Math.round(Number(`${s}e${digits}`))}e${-digits}`) || 0;
}

const UNITS = {
  dd: (a, b) => Math.floor((b - a) / DAY), hh: (a, b) => Math.floor((b - a) / 3600000), mi: (a, b) => Math.floor((b - a) / 60000),
  month: (a, b) => (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth(),
  week: (a, b) => Math.floor((b - a) / DAY / 7), year: (a, b) => b.getUTCFullYear() - a.getUTCFullYear(),
};
const UNIT = { day: 'dd', days: 'dd', d: 'dd', hour: 'hh', hours: 'hh', h: 'hh', minute: 'mi', minutes: 'mi', months: 'month', m: 'month', weeks: 'week', w: 'week', years: 'year', y: 'year', yyyy: 'year' };

function formatDate(d, format) {
  if (/MMM/.test(format)) throw new Error('month names are not known here');
  const parts = { YYYY: d.getUTCFullYear(), MM: _pad(d.getUTCMonth() + 1), DD: _pad(d.getUTCDate()), HH: _pad(d.getUTCHours()), mm: _pad(d.getUTCMinutes()), ss: _pad(d.getUTCSeconds()) };
  return format.replace(/YYYY|MM|DD|HH|mm|ss/g, (x) => parts[x]);
}

const _list = (v) => (Array.isArray(v) ? v : [v]);
const _best = (v, better) => _list(v).filter((x) => x != null).reduce((a, b) => (a == null || better(b, a) ? b : a), null);
const CALLS = {
  not: ([a]) => !toBool(a), isblank: ([a]) => _blank(a), abs: ([a]) => Math.abs(toNum(a)), totext: ([a]) => toText(a), lower: ([a]) => toText(a).toLowerCase(),
  concat: (a) => a.map(toText).join(''), greatest: (a) => Math.max(...a.map(toNum)), least: (a) => Math.min(...a.map(toNum)),
  round: ([a, n]) => roundHalfUp(toNum(a), n === undefined ? 0 : toNum(n)),
  sum: ([a]) => _list(a).reduce((s, x) => s + toNum(x), 0), count: ([a]) => (Array.isArray(a) ? a.length : _blank(a) ? 0 : 1),
  max: ([a]) => _best(a, (x, y) => x > y), min: ([a]) => _best(a, (x, y) => x < y),
  todate: ([a]) => (a === '' ? null : toDate(a)), datetime_format: ([a, f]) => formatDate(toDate(a), toText(f)),
  date_diff: ([unit, a, b]) => {
    if (a == null || b == null) return null;
    const u = toText(unit).toLowerCase(), f = UNITS[UNIT[u] || u];
    if (!f) throw new Error(`date_diff ${u}`);
    return f(toDate(a), toDate(b));
  },
};

function compare(op, a, b) {
  if (op !== '=' && op !== '!=' && (a == null || b == null)) return false;     // empty is neither before nor after
  const as = _isNum(a) && _isNum(b) ? toNum : toText, x = as(a), y = as(b);
  return op === '=' ? x === y : op === '!=' ? x !== y : op === '<' ? x < y : op === '>' ? x > y : op === '<=' ? x <= y : x >= y;
}

/** One node of a parsed formula. `at` = { row, today, linked(link, table, title) }. */
function run(node, at) {
  const [kind, a, b, c] = node;
  switch (kind) {
    case 'num': case 'str': case 'bool': return a;
    case 'null': return null;
    case 'field': return native(at.row[a], b);
    case 'linked': return at.linked(a, b, c).map((v) => native(v, node[4]));
    case 'neg': return -toNum(run(a, at));
    case 'cmp': return compare(a, run(b, at), run(c, at));
    case 'bin': {
      const x = run(b, at), y = run(c, at);
      if (a === '+') return typeof x === 'string' || typeof y === 'string' ? toText(x) + toText(y) : toNum(x) + toNum(y);
      if (a === '-') return toNum(x) - toNum(y);
      if (a === '*') return toNum(x) * toNum(y);
      if (toNum(y) === 0) throw new Error('division by zero');
      return toNum(x) / toNum(y);
    }
    default:
  }
  if (a === 'if') return run(b[toBool(run(b[0], at)) ? 1 : 2], at);
  if (a === 'and') return b.every((x) => toBool(run(x, at)));
  if (a === 'or') return b.some((x) => toBool(run(x, at)));
  if (a === 'today') return at.today;
  if (!CALLS[a]) throw new Error(`${a}() is not known here`);
  return CALLS[a](b.map((x) => run(x, at)));
}

function native(v, kind) {
  if (kind === 'date') return v == null || v === '' ? null : toDate(v);
  if (kind === 'boolean') return !!v;
  return v === undefined ? null : v;
}

function shown(step, v) {
  if (step.result === 'number') return v == null ? null : roundHalfUp(toNum(v), step.digits);
  if (step.result === 'date') return v == null || v === '' ? null : (step.time ? toText(toDate(v)) : _day(toDate(v)));
  return step.result === 'boolean' ? toBool(v) : toText(v);
}

const _same = (a, b) => a === b || (a ?? null) === (b ?? null) || (typeof a === 'object' && typeof b === 'object' && JSON.stringify(a) === JSON.stringify(b));

// The columns a step reads, as "table|title". Read from the tree once and kept with the step.
function readsOf(step) {
  const out = new Set();
  const walk = (n) => {
    if (!Array.isArray(n)) return;
    if (n[0] === 'field') out.add(`${step.table}|${n[1]}`);
    else if (n[0] === 'linked') out.add(`${step.table}|${n[1]}`).add(`${n[2]}|${n[3]}`);
    else n.forEach(walk);
  };
  if (step.tree) walk(step.tree); else out.add(`${step.table}|${step.through}`);
  if (step.kind === 'lookup') out.add(`${step.to}|${step.target}`);
  return [...out];
}

/** Work out every computed cell again. `changed` = ids of the tables a write touched: a step whose
 *  columns nobody changed is left out; without it every step runs. Returns the ids of the tables in which one changed. A cell
 *  that cannot be worked out keeps its value and is named to `onError`. */
export function recompute(tables, steps, today, onError = () => {}, changed = null) {
  const touched = new Set(), byId = {}, moved = new Set();
  // of a table that was written to every column counts as new: a row may have come or gone
  const isNew = (col) => moved.has(col) || changed.includes(col.slice(0, col.indexOf('|')));
  const rowsOf = (id) => (byId[id] ||= new Map(((tables[id] || {}).rows || []).map((r) => [Number(r.id), r])));
  const now = toDate(today);
  for (const step of steps) {
    const table = tables[step.table];
    if (!table || (changed && !changed.includes(String(step.table)) && !(step.reads ||= readsOf(step)).some(isNew))) continue;
    const option = step.kind === 'lookup' ? new Map(((tables[step.to].fields.find((f) => f.title === step.target) || {}).options || []).map((o) => [o.title, o.color])) : null;
    let last = step.kind === 'autonumber' ? table.rows.reduce((m, r) => Math.max(m, Number(r[step.title]) || 0), 0) : 0;
    for (const row of table.rows) {
      const linked = (link, to, title) => _list(row[link] ?? []).map((x) => (rowsOf(to).get(Number(x.id)) || {})[title]);
      let v;
      try {
        if (step.kind === 'count') v = _list(row[step.through] ?? []).length;
        else if (step.kind === 'autonumber') v = row[step.title] ?? (last += 1);
        else if (step.flat) v = _list(row[step.through] ?? []).flatMap((x) => (rowsOf(step.to).get(Number(x.id)) || {})[step.target] || []);   // a lookup of a lookup is one list
        else if (step.kind === 'lookup') v = _list(row[step.through] ?? []).map((x) => { const y = (rowsOf(step.to).get(Number(x.id)) || {})[step.target] ?? null; return { id: x.id, value: option.has(y) ? { value: y, color: option.get(y) } : y }; });
        else v = shown(step, run(step.tree, { row, today: now, linked }));
      } catch (e) { onError(step, row, e); continue; }
      if (!_same(row[step.title], v)) { row[step.title] = v; touched.add(String(step.table)); moved.add(`${step.table}|${step.title}`); }
    }
  }
  return [...touched];
}
