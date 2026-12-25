// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewFilters.js -- the filter half of the in-browser preview data layer
// (T2294, split out of previewData.js in T2601).
//
// A preview answers from memory what the server answers from SQL, so every
// condition here has a SERVER TWIN and must mean the same:
//   dates      backend/date_tokens.py (date_predicates, date_hit, cell_day)
//   operators  backend/filter_ops.py  (OP_ALIASES)
// The date TOKENS are not re-implemented: FilterControl/utils.js already holds
// the client twin of date_tokens.py (resolveDateValue / resolveDateRange /
// resolveWithinRange, pinned by test_date_tokens.cjs), and this module calls it.
//
// T2601 S1, THE BUG THIS FIXES. Only today / yesterday / tomorrow were known,
// and an unknown relative date let every row THROUGH: a tile filtered to "this
// month" showed 821 where the server says 434, with nothing on screen to tell.
// Now every relative date the panel offers is resolved, and one that cannot be
// resolved is not guessed: PreviewUncountable is thrown, and the router answers
// with an error the widget shows instead of a number.
//
// An unknown OPERATOR on a non-date field still lets the row through (the old,
// documented choice: a preview that shows a little too much says so by being a
// preview). That is a different case from a known operator with an operand we
// cannot read, which is the one that produced a confident wrong number.

import { resolveDateValue, resolveDateRange, resolveWithinRange } from '../components/FilterControl/utils';

export class PreviewUncountable extends Error {
  constructor(what) {
    super(`The preview cannot count this filter (${what}).`);
    this.name = 'PreviewUncountable';
    this.uncountable = true;
  }
}

export const fieldKey = (ref) => { const m = String(ref ?? '').match(/(\d+)$/); return m ? `field_${m[1]}` : ''; };

export const cellText = (v) => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object' ? (x.value ?? x.name ?? '') : x)).join(', ');
  if (typeof v === 'object') return String(v.value ?? v.name ?? '');
  return String(v);
};
export const cellEmpty = (v) => v == null || v === '' || (Array.isArray(v) && v.length === 0);

// ------------------------------------------------------------------ dates --

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
/** A real calendar day written YYYY-MM-DD (date_tokens.is_day: shape AND calendar). */
export function isDay(v) {
  const s = String(v ?? '');
  if (!ISO_DAY.test(s)) return false;
  const [y, m, d] = s.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}

/** A cell's day by STRING SLICE, never by parsing (date_tokens.cell_day). */
export function cellDay(v) {
  if (v == null || v === '') return '';
  if (Array.isArray(v)) v = v.length ? v[0] : '';
  if (v && typeof v === 'object') v = v.value || v.date || '';
  const s = String(v).trim();
  return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : '';
}

// operator -> comparison base (date_tokens.DATE_OP_BASE)
const DATE_OP_BASE = {
  date_is: 'equal', date_is_not: 'equal', date_is_within: 'within',
  date_is_before: 'before', date_is_on_or_before: 'on_or_before',
  date_is_after: 'after', date_is_on_or_after: 'on_or_after',
};
// Baserow's own date filter types (filter_ops.OP_ALIASES, the date half).
const DATE_OP_ALIASES = {
  date_equals: 'date_is', date_not_equal: 'date_is_not',
  date_after: 'date_is_after', date_after_or_equal: 'date_is_on_or_after',
  date_before: 'date_is_before', date_before_or_equal: 'date_is_on_or_before',
  date_after_today: 'date_is_after', date_within_days: 'date_is_within', date_equals_year: 'date_is',
};
const NATIVE_TOKEN_ALIASES = {
  nr_days_ago: 'days_ago', nr_days_from_now: 'days_from_now',
  nr_weeks_ago: 'weeks_ago', nr_weeks_from_now: 'weeks_from_now',
  nr_months_ago: 'months_ago', nr_months_from_now: 'months_from_now',
  nr_years_ago: 'years_ago', nr_years_from_now: 'years_from_now',
};
const ARG_TOKENS = new Set([...Object.values(NATIVE_TOKEN_ALIASES), 'exact_date']);

/** Baserow's `<timezone>?<argument>?<token>` value -> our token vocabulary
 *  (date_tokens.parse_native_view_value). A value without '?' is already ours. */
export function dateToken(value, filterType = '') {
  const s = value == null ? '' : String(value);
  if (filterType === 'date_after_today') return 'today';
  if (filterType === 'date_equals_year') return 'this_year';
  if (!s.includes('?') && filterType !== 'date_within_days') {
    return /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : s;
  }
  const parts = s.split('?');
  let tok = parts.length >= 3 ? parts[2].trim() : '';
  let arg = parts.length >= 2 ? parts[1].trim() : '';
  if (filterType === 'date_within_days') return /^-?\d+$/.test(arg) ? `days_from_now::${arg}` : 'today';
  if (!tok) {
    tok = arg; arg = '';
    if (!tok || tok.includes('/')) return '';
  }
  if (/^\d{4}-\d{2}-\d{2}/.test(tok)) return tok.slice(0, 10);
  tok = NATIVE_TOKEN_ALIASES[tok] || tok;
  if (ARG_TOKENS.has(tok) && arg) return `${tok}::${arg}`;
  return tok;
}

/** One day against an inclusive span (date_tokens.date_hit). */
function dateHit(day, base, a, b) {
  if (!day) return false;
  if (base === 'equal' || base === 'within') return a === b ? day === a : (a <= day && day <= b);
  if (base === 'before') return day < a;
  if (base === 'on_or_before') return day <= b;
  if (base === 'after') return day > b;
  if (base === 'on_or_after') return day >= a;
  return false;
}

const PLAIN_DATE_OPS = {
  eq: (d, x) => d === x, neq: (d, x) => d !== x,
  lt: (d, x) => d < x, lte: (d, x) => d <= x,
  gt: (d, x) => d > x, gte: (d, x) => d >= x,
};
const PLAIN_ALIASES = { equal: 'eq', not_equal: 'neq', is: 'eq', is_not: 'neq',
  higher_than: 'gt', higher_than_or_equal: 'gte', lower_than: 'lt', lower_than_or_equal: 'lte' };

// A calculated date (uidt FormulaDate...) is compared as a date too: 'before today' on it
// fell through to a number comparison and matched nothing (found by T2602).
const isDateField = (field) => /^((Formula)?Date|CreatedTime|LastModifiedTime)/.test(field.uidt || '');

/** A date condition, or undefined when `op` is not one a date field decides. */
function matchDate(raw, field, op, val) {
  const canon = DATE_OP_ALIASES[op] || op;
  const base = DATE_OP_BASE[canon];
  if (base) {
    // "is today" is what the server assumes for a date operator with no operand.
    const token = dateToken(val, op) || 'today';
    const [lo, hi] = canon === 'date_is_within' ? resolveWithinRange(token) : resolveDateRange(token);
    if (!isDay(lo) || !isDay(hi)) throw new PreviewUncountable(`date "${token}"`);
    const day = cellDay(raw);
    const hit = dateHit(day, base, lo, hi);
    // "is not" on an empty cell stays false: an absent date is SQL NULL.
    return canon === 'date_is_not' ? (!!day && !hit) : hit;
  }
  if (!isDateField(field)) return undefined;
  if (canon === 'day_of_month_is' || canon === 'day_of_month') {
    const day = cellDay(raw);
    return !!day && Number(day.slice(8, 10)) === Number(val);
  }
  const plain = PLAIN_DATE_OPS[PLAIN_ALIASES[canon] || canon];
  if (!plain) return undefined;
  // The wire form: FilterControl resolved the token already and sends a day
  // with a plain comparison name; the calendar's window arrives the same way.
  const token = dateToken(val);
  if (!token) return true;                       // no operand yet = no condition
  const day = resolveDateValue(token);
  if (!isDay(day)) throw new PreviewUncountable(`date "${token}"`);
  const cell = cellDay(raw);
  if (!cell) return false;
  return plain(cell, day);
}

// ------------------------------------------------------------- conditions --

const _list = (val) => {
  const s = String(val ?? '');
  if (s.startsWith('[')) {
    try {
      const p = JSON.parse(s);
      if (Array.isArray(p)) return p.map(x => (x && typeof x === 'object' ? String(x.label ?? x.title ?? x.value ?? x.id ?? '') : String(x)));
    } catch { /* not JSON: a plain comma list */ }
  }
  return s.split(',').map(x => x.trim()).filter(Boolean);
};
const _labels = (raw) => (Array.isArray(raw) ? raw : [raw]).filter(x => !cellEmpty(x)).map(x => cellText(x).toLowerCase());
const _hasAny = (raw, val) => { const have = _labels(raw); return _list(val).some(w => have.includes(w.toLowerCase())); };

/** One condition against one row. */
export function matchCondition(row, table, cond) {
  const field = table.fields.find(f => f.id === fieldKey(cond.field));
  if (!field) return true;
  const raw = row[field.title];
  const op = String(cond.operator || cond.type || '');
  const val = cond.value;
  const num = (x) => Number(String(x).replace(',', '.'));

  const dated = matchDate(raw, field, op, val);
  if (dated !== undefined) return dated;

  switch (op) {
    case 'empty': case 'is_empty': return cellEmpty(raw);
    case 'not_empty': case 'is_not_empty': case 'notempty': return !cellEmpty(raw);
    case 'equal': case 'eq': case 'is': case 'single_select_equal':
      return cellText(raw).toLowerCase() === cellText(val).toLowerCase() || String(raw?.id ?? '') === String(val);
    case 'not_equal': case 'neq': case 'is_not': case 'single_select_not_equal':
      return cellText(raw).toLowerCase() !== cellText(val).toLowerCase();
    case 'anyof': case 'single_select_is_any_of': case 'multiselect_has_any_of': case 'multiple_select_has':
      return _hasAny(raw, val);
    case 'nanyof': case 'single_select_is_none_of': case 'multiselect_has_none_of': case 'multiple_select_has_not':
      return !_hasAny(raw, val);
    case 'contains': case 'like': case 'link_row_contains':
      return cellText(raw).toLowerCase().includes(cellText(val).toLowerCase());
    case 'contains_not': case 'not_like': case 'unlike': case 'nlike': case 'link_row_not_contains':
      return !cellText(raw).toLowerCase().includes(cellText(val).toLowerCase());
    case 'starts_with': return cellText(raw).toLowerCase().startsWith(cellText(val).toLowerCase());
    case 'higher_than': case 'gt': return !cellEmpty(raw) && num(raw) > num(val);
    case 'higher_than_or_equal': case 'gte': return !cellEmpty(raw) && num(raw) >= num(val);
    case 'lower_than': case 'lt': return !cellEmpty(raw) && num(raw) < num(val);
    case 'lower_than_or_equal': case 'lte': return !cellEmpty(raw) && num(raw) <= num(val);
    case 'boolean': return !!raw === (val === true || val === '1' || val === 'true' || val === 1);
    case 'boolean_true': return !!raw;
    case 'boolean_false': return !raw;
    case 'link_row_has': return _hasAny(raw, val);
    case 'link_row_has_not': return !_hasAny(raw, val);
    case 'always_true': return true;
    case 'always_false': return false;
    default: return true;
  }
}

/** A filter in either wire form: the panel's tree ({logicalOperator,
 *  conditions:[{type:'condition'|'group',...}]}) or Baserow's
 *  ({filter_type, filters:[{field,type,value}], groups}). */
export function matchFilter(row, table, filter) {
  if (!filter || typeof filter !== 'object') return true;
  const any = String(filter.logicalOperator || filter.filter_type || 'and').toLowerCase() === 'or';
  // A group can sit among the leaves in BOTH forms ({type:'group'} inside
  // `conditions` or inside `filters`) as well as in Baserow's own `groups` list.
  const all = (filter.conditions || []).concat(filter.filters || []).filter(Boolean);
  const leaves = all.filter(c => c.type !== 'group');
  const groups = all.filter(c => c.type === 'group').concat(filter.groups || []);
  const results = leaves.map(c => matchCondition(row, table, c))
    .concat(groups.map(g => matchFilter(row, table, g)));
  if (!results.length) return true;
  return any ? results.some(Boolean) : results.every(Boolean);
}

export const parseJson = (s) => {
  if (!s) return null;
  if (typeof s === 'object') return s;
  try { return JSON.parse(s); } catch { return null; }
};

/** `rows` (default: the whole table) narrowed by every filter given. */
export function filterRows(table, ...filters) {
  const fs = filters.map(parseJson).filter(Boolean);
  if (!fs.length) return table.rows;
  return table.rows.filter(r => fs.every(f => matchFilter(r, table, f)));
}
