// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/inferTypes.js -- T2440 S1
//
// Proposes a field type for a column of a spreadsheet that has no field yet, so
// the importer can offer "+ Create field" (existing table) and build a whole new
// table from a file. Pure, no React, no I/O, rules only (no AI -- the maintainer's scope).
//
// The proposal is a SUGGESTION the person can change before anything is created;
// the rules therefore err towards Text whenever a column is not clearly one
// thing, because a text field never loses what was in the file and a wrong
// Number or Date silently does (000123 -> 123, "1/2" -> a date).
//
// Order of the rules, first match wins (all over the NON-EMPTY cells only):
//    1. nothing at all             -> Text
//    2. every cell is a yes/no     -> Boolean
//    3. any number with leading 0  -> Text   (codes, postcodes, 000123: T2314)
//    4. e-mail / URL               -> Email / URL
//    5. phone (format or header)   -> Phone number
//    6. every cell a number        -> Number, decimals = the most seen
//    7. every cell a date          -> Date (+ time when any cell has one)
//    8. a newline or > 255 chars   -> Long text
//    9. few distinct values        -> Single select with those options
//   10. anything else / mixed      -> Text
// A column that is 95% numbers and one "n/a" is MIXED and stays Text: the spec
// says so, and a Number field would reject the one cell nobody looks at.
import { parseSheetDate } from './coerce';
import { isBlankRow } from '../../utils/xlsxParse';
import { DEFAULT_NUMBER_SEPARATOR } from '../../utils/numberFormat';

// The types the importer offers for a NEW field. `type` is Baserow's create
// type, `model` the schema's ct.model (what `fields[].type` carries and what
// coerce.js keys on), `label` the picker text.
export const NEW_FIELD_TYPES = [
  { type: 'text',          model: 'textfield',         label: 'Single line text' },
  { type: 'long_text',     model: 'longtextfield',     label: 'Long text' },
  { type: 'number',        model: 'numberfield',       label: 'Number' },
  { type: 'date',          model: 'datefield',         label: 'Date' },
  { type: 'boolean',       model: 'booleanfield',      label: 'Boolean' },
  { type: 'single_select', model: 'singleselectfield', label: 'Single select' },
  { type: 'email',         model: 'emailfield',        label: 'Email' },
  { type: 'url',           model: 'urlfield',          label: 'URL' },
  { type: 'phone_number',  model: 'phonenumberfield',  label: 'Phone number' },
];
const _BY_TYPE = new Map(NEW_FIELD_TYPES.map(t => [t.type, t]));
export const newTypeLabel = (type) => _BY_TYPE.get(type)?.label || 'Single line text';

// Types Baserow refuses or that make a poor PRIMARY field (the record's name):
// a checkbox or a pick-list cannot name a record. A primary column proposed as
// one of these is created as text instead (T2440 decision, see ticket).
const _NOT_PRIMARY = new Set(['boolean', 'single_select']);
export const primaryType = (type) => (_NOT_PRIMARY.has(type) ? 'text' : type);

// Limits. MAX_DECIMALS is Baserow's number_decimal_places ceiling; the select
// limits keep a column of 300 customer names from becoming 300 options.
export const MAX_DECIMALS = 10;
export const SELECT_MAX_OPTIONS = 20;
const SELECT_MAX_LEN = 60;
const SELECT_MIN_FILLED = 4;
const LONG_TEXT_LEN = 255;
export const NAME_MAX = 255;

const _TRUE  = new Set(['true', 'yes', 'y', 'tak', 't', 'prawda', '✓', '✔', 'x', 'checked']);
const _FALSE = new Set(['false', 'no', 'n', 'nie', 'f', 'fałsz', 'falsz', 'unchecked']);
const _EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const _URL   = /^(https?:\/\/|www\.)[^\s]+$/i;
// Baserow's own phone validation accepts these characters; at least 7 digits so
// a "12-3" is not a phone.
const _PHONE_CHARS = /^\+?[0-9 ().\-/]{7,30}$/;
const _PHONE_HEADER = /(phone|tel\b|tel\.|telefon|mobile|komórk|komork|gsm|fax)/i;
// A number as a person types it: optional sign and currency, grouped thousands
// (space, NBSP, dot, comma, apostrophe), one decimal separator, optional % or
// currency after. Everything else (units glued to digits, two numbers, "1-2") is
// not a number and keeps the column text.
const _NUM = /^[+-]?(?:[$€£]\s?)?(?:\d{1,3}(?:[ \u00a0\u202f.,'’]\d{3})+|\d+)(?:[.,]\d+)?(?:\s?(?:%|zł|pln|eur|usd|€|\$|£))?$/i;
const _LEADING_ZERO = /^[+-]?0\d/;
const _DATE_TEXT = /^\d{1,4}[./-]\d{1,2}[./-]\d{1,4}(?:[T\s]+\d{1,2}:\d{2}(?::\d{2})?)?$/;

const _norm = (s) => String(s ?? '').trim().toLowerCase().replace(/\s+/g, ' ');

/**
 * The column's cells as the importer will read them: one per data row in
 * [fromRow, toRow], blank sheet rows dropped (they are never imported), a number
 * Excel SHOWS with zeros ("000123", "1.10") replaced by that text -- exactly the
 * substitution buildRows makes for a text target (T2314), so the proposal sees
 * what the person sees.
 */
// Blank-row mask per matrix, computed once: testing the whole row again for
// every column made a wide file quadratic.
const _blank = new WeakMap();
function blankMask(matrix) {
  let m = _blank.get(matrix);
  if (!m) { m = matrix.map(row => isBlankRow(row)); _blank.set(matrix, m); }
  return m;
}

export function columnValues(matrix, index, fromRow, toRow) {
  const out = [];
  const lo = Math.max(1, fromRow | 0);
  const hi = Math.min(matrix?.length || 0, Math.max(lo, toRow | 0));
  const blank = hi >= lo ? blankMask(matrix) : null;
  for (let r = lo; r <= hi; r++) {
    const row = matrix[r - 1];
    if (blank[r - 1]) continue;
    let v = row ? (row[index] ?? null) : null;
    if (typeof v === 'number') {
      const shown = matrix.formatted?.get?.(`${r - 1}:${index}`);
      if (shown != null) v = shown;
    }
    out.push(v);
  }
  return out;
}

// Decimal places a number cell is written with. A JS number from Excel carries
// binary noise (0.1+0.2), so it is rounded at MAX_DECIMALS before counting.
function _decimals(v) {
  if (typeof v === 'number') {
    if (!Number.isFinite(v) || Number.isInteger(v)) return 0;
    const s = String(Number(v.toFixed(MAX_DECIMALS)));
    const i = s.indexOf('.');
    return i < 0 ? 0 : s.length - i - 1;
  }
  const s = String(v).trim().replace(/[^\d.,]/g, '');
  // The last separator is the decimal one when it is followed by 1-2 digits or
  // by anything other than exactly three (1,234 is ambiguous: grouping wins only
  // when another separator says so -- mirror of parseNumber's 'auto').
  const last = Math.max(s.lastIndexOf('.'), s.lastIndexOf(','));
  if (last < 0) return 0;
  const tail = s.length - last - 1;
  const seps = (s.match(/[.,]/g) || []).length;
  const mixed = s.includes('.') && s.includes(',');
  if (seps > 1 && !mixed) return 0;          // 1.234.567 -> grouping only
  return tail;
}

function _isNumber(v) {
  if (typeof v === 'number') return Number.isFinite(v);
  return _NUM.test(String(v).trim());
}

function _isBoolean(v) {
  if (typeof v === 'boolean') return true;
  if (typeof v !== 'string') return false;
  const s = _norm(v);
  return _TRUE.has(s) || _FALSE.has(s);
}

// Largest f(x) over a whole column, at least 0. A loop, never Math.max(...arr):
// spreading ~120k cells as arguments throws RangeError in V8 (release review).
export function maxOf(arr, f) {
  let m = 0;
  for (const x of arr) { const v = f(x); if (v > m) m = v; }
  return m;
}

function _dateInfo(v) {
  if (v instanceof Date) {
    if (isNaN(v)) return null;
    return { time: !!(v.getHours() || v.getMinutes() || v.getSeconds()), fmt: null };
  }
  if (typeof v !== 'string') return null;
  const s = v.trim();
  if (!_DATE_TEXT.test(s)) return null;
  const r = parseSheetDate(s, 'auto', null);
  if (r.error || !r.value) return null;
  const datePart = s.split(/[T\s]/)[0];
  const parts = datePart.split(/[./-]/).map(Number);
  let fmt = null;
  if (/^\d{4}/.test(datePart)) fmt = 'ISO';
  else if (parts[0] > 12) fmt = 'EU';
  else if (parts[1] > 12) fmt = 'US';
  else if (datePart.includes('.')) fmt = 'EU';
  return { time: /\d:\d/.test(s), fmt };
}

/**
 * Propose a type for one column.
 * @param values  cells from columnValues() (string | number | Date | boolean | null)
 * @param header  the column title -- used only as a tie-breaker for phones
 * @returns {{ type, reason, decimals?, negative?, dateFormat?, includeTime?, options? }}
 *   `type` is a NEW_FIELD_TYPES type; `reason` one short English sentence the
 *   picker shows so the person can see WHY (and disagree).
 */
export function inferColumn(values, header = '') {
  const filled = (values || []).filter(v => !(v == null || (typeof v === 'string' && v.trim() === '')));
  if (!filled.length) return { type: 'text', reason: 'empty column' };

  if (filled.every(_isBoolean)) return { type: 'boolean', reason: 'only yes / no values' };

  const strs = filled.map(v => (v instanceof Date ? null : String(v).trim()));
  if (strs.some(s => s != null && _LEADING_ZERO.test(s) && /^[+-]?\d+$/.test(s))) {
    return { type: 'text', reason: 'numbers with leading zeros stay text' };
  }
  if (strs.every(s => s != null && _EMAIL.test(s))) return { type: 'email', reason: 'e-mail addresses' };
  if (strs.every(s => s != null && _URL.test(s)))   return { type: 'url', reason: 'web addresses' };

  // T2440: 2026-05-06 and 06.05.2026 are phone-shaped too (digits, dashes, dots);
  // a column whose every value reads as a date is a date unless its title says phone.
  let dates = null;   // parseSheetDate is the costly test: run it once, and only when asked
  const datesOf = () => {
    if (dates) return dates;
    const seen = new Map();   // a date column repeats its values: parse each distinct one once
    return (dates = filled.map(v => {
      if (typeof v !== 'string') return _dateInfo(v);
      if (!seen.has(v)) seen.set(v, _dateInfo(v));
      return seen.get(v);
    }));
  };
  const allDates = () => datesOf().every(Boolean);
  const phoneShaped = strs.every(s => s != null && _PHONE_CHARS.test(s) && (s.match(/\d/g) || []).length >= 7)
    && !(!_PHONE_HEADER.test(header || '') && allDates());
  if (phoneShaped && (_PHONE_HEADER.test(header || '') || strs.some(s => /^\+|[\s()-]/.test(s)))
      && !filled.some(v => typeof v === 'number' && !_PHONE_HEADER.test(header || ''))) {
    return { type: 'phone_number', reason: _PHONE_HEADER.test(header || '') ? 'phone numbers (by column title)' : 'phone numbers' };
  }

  if (filled.every(_isNumber)) {
    const decimals = Math.min(MAX_DECIMALS, maxOf(filled, _decimals));
    const negative = filled.some(v => (typeof v === 'number' ? v < 0 : /^\s*-/.test(String(v))));
    return { type: 'number', reason: decimals ? `numbers with ${decimals} decimal place${decimals === 1 ? '' : 's'}` : 'whole numbers',
             decimals, negative };
  }

  if (allDates()) {
    const includeTime = dates.some(d => d.time);
    const fmts = new Set(dates.map(d => d.fmt).filter(Boolean));
    const dateFormat = fmts.size === 1 ? [...fmts][0] : (fmts.has('EU') ? 'EU' : 'ISO');
    return { type: 'date', reason: includeTime ? 'dates with time' : 'dates', dateFormat, includeTime };
  }

  if (strs.some(s => s != null && (s.includes('\n') || s.length > LONG_TEXT_LEN))) {
    return { type: 'long_text', reason: 'long or multi-line text' };
  }

  // Few distinct values that REPEAT: a status, a category, a city.
  const distinct = new Map();
  for (const s of strs) { if (s == null) continue; const k = _norm(s); if (!distinct.has(k)) distinct.set(k, s); }
  if (filled.length >= SELECT_MIN_FILLED && distinct.size <= SELECT_MAX_OPTIONS
      && distinct.size * 2 <= filled.length
      && [...distinct.values()].every(s => s.length <= SELECT_MAX_LEN)) {
    return { type: 'single_select', reason: `${distinct.size} repeating value${distinct.size === 1 ? '' : 's'}`,
             options: [...distinct.values()] };
  }

  const kinds = new Set(filled.map(v => (_isNumber(v) ? 'n' : _dateInfo(v) ? 'd' : 't')));
  return { type: 'text', reason: kinds.size > 1 ? 'mixed values' : 'text' };
}

/**
 * The type-specific settings for a type the PERSON chose (which may not be the
 * proposed one), read from the same cells: decimals for a Number, format and
 * time for a Date, the distinct values as options for a Single select. Without
 * this, switching Text -> Single select would create a select with no options
 * and every cell would land as "no option".
 */
export function retype(values, type) {
  const filled = (values || []).filter(v => !(v == null || (typeof v === 'string' && v.trim() === '')));
  if (type === 'number') {
    const nums = filled.filter(_isNumber);
    return { decimals: Math.min(MAX_DECIMALS, maxOf(nums, _decimals)), negative: true };
  }
  if (type === 'date') {
    const dates = filled.map(_dateInfo).filter(Boolean);
    const fmts = new Set(dates.map(d => d.fmt).filter(Boolean));
    return { dateFormat: fmts.size === 1 ? [...fmts][0] : (fmts.has('EU') ? 'EU' : 'ISO'),
             includeTime: dates.some(d => d.time) };
  }
  if (type === 'single_select') {
    const distinct = new Map();
    for (const v of filled) {
      const s = v instanceof Date ? v.toISOString().slice(0, 10) : String(v).trim();
      const k = _norm(s);
      if (k && !distinct.has(k)) distinct.set(k, s);
    }
    return { options: [...distinct.values()] };
  }
  return {};
}

// Baserow refuses these as field names (its RESERVED_BASEROW_FIELD_NAMES).
const _RESERVED = new Set(['id', 'order']);

/**
 * Field names for the file's columns: an empty title becomes "Column N" (its
 * position in the file), and a name already taken -- by an existing field or by
 * an earlier column -- gets " 2", " 3"... Case-insensitive, like Baserow.
 * @param headers  [{index, label}]
 * @param taken    names already in the table
 * @returns { [index]: name }
 */
export function proposeNames(headers, taken = []) {
  const used = new Set([...(taken || [])].map(_norm));
  for (const r of _RESERVED) used.add(r);
  const out = {};
  for (const h of (headers || [])) {
    let base = String(h.label ?? '').trim().replace(/\s+/g, ' ').slice(0, NAME_MAX - 4);
    if (!base) base = `Column ${h.index + 1}`;
    let name = base; let n = 2;
    while (used.has(_norm(name))) name = `${base} ${n++}`;
    used.add(_norm(name));
    out[h.index] = name;
  }
  return out;
}

/** Same rule for ONE name edited by hand: free when nothing else uses it. */
export function nameTaken(name, takenNames) {
  const k = _norm(name);
  return !k || _RESERVED.has(k) || [...(takenNames || [])].some(t => _norm(t) === k);
}

/** Table name from the file (and sheet when the workbook has several). */
export function proposeTableName(fileName, sheet = null, sheetCount = 1) {
  const base = String(fileName || '').replace(/\.(xlsx|xls|csv)$/i, '').replace(/[_]+/g, ' ').trim() || 'Imported table';
  const withSheet = sheetCount > 1 && sheet ? `${base} - ${sheet}` : base;
  return withSheet.slice(0, NAME_MAX);
}

const _COLORS = ['light-blue', 'light-green', 'light-orange', 'light-red', 'light-gray',
                 'light-cyan', 'light-yellow', 'light-purple', 'light-brown', 'light-pink'];

/**
 * A spec ({name, type, decimals, negative, dateFormat, includeTime, options})
 * -> the body of POST /api/raw/tables/{id}/fields. The person may have changed
 * the type after the proposal, so every type-specific key has a default here.
 */
export function fieldBody(spec) {
  const body = { name: spec.name, type: spec.type };
  if (spec.type === 'number') {
    body.number_decimal_places = Math.min(MAX_DECIMALS, Math.max(0, spec.decimals | 0));
    body.number_negative = true;
    // T2660: amounts get the thousands space of a new number field. Whole numbers
    // stay plain: in a spreadsheet they are often years, codes or numbers of documents.
    if (body.number_decimal_places > 0) body.number_separator = DEFAULT_NUMBER_SEPARATOR;
  } else if (spec.type === 'date') {
    body.date_format = spec.dateFormat || 'ISO';
    body.date_include_time = !!spec.includeTime;
    body.date_time_format = '24';
  } else if (spec.type === 'single_select') {
    body.select_options = (spec.options || []).map((v, i) => ({ value: String(v), color: _COLORS[i % _COLORS.length] }));
  }
  return body;
}

/**
 * The same spec as a schema-shaped field the coercion engine can read BEFORE
 * the field exists, so the preview shows exactly what Import will write.
 * Option ids are negative placeholders; the real ids arrive with the created
 * field and the rows are rebuilt against it.
 */
export function pendingField(spec, key) {
  const t = _BY_TYPE.get(spec.type) || _BY_TYPE.get('text');
  const f = { field_key: key, name: spec.name, type: t.model, pending: true };
  if (spec.type === 'date') { f.date_format = spec.dateFormat || 'ISO'; f.date_include_time = !!spec.includeTime; }
  if (spec.type === 'single_select') f.select_options = (spec.options || []).map((v, i) => ({ id: -(i + 1), value: String(v) }));
  return f;
}

export const NEW_KEY_PREFIX = 'new:';
export const isNewKey = (k) => typeof k === 'string' && k.startsWith(NEW_KEY_PREFIX);
export const newKey = (index) => `${NEW_KEY_PREFIX}${index}`;

/**
 * Specs for the given columns: name proposed from the header (unique against
 * `taken`), type from the data.
 */
export function proposeSpecs({ matrix, headers, fromRow, toRow, taken = [], only = null, cache = null }) {
  const names = proposeNames(headers, taken);
  const out = {};
  // `only`: the columns that need a proposal (a big file's other columns are
  // never scanned); `cache`: a Map column -> inference kept across calls.
  for (const h of (headers || [])) {
    if (only && !only.includes(h.index)) continue;
    let inf = cache?.get(h.index);
    if (!inf) { inf = inferColumn(columnValues(matrix, h.index, fromRow, toRow), h.label); cache?.set(h.index, inf); }
    out[h.index] = { ...inf, name: names[h.index], proposed: inf.type };
  }
  return out;
}
