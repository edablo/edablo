// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/coerce.js — T72 S1 (Import from Excel: coercion engine)
//
// Pure, no React, no I/O. Turns a raw Excel cell value (string | number | Date |
// boolean | null, as produced by SheetJS readMatrix) into a Baserow write value
// for a given target field, and builds the per-row payloads the modal POSTs.
// Reused as-is by the dry-run preview (T72 S4). Kept framework-free so the values
// stay unit-testable; the only import is the canonical model→UIDT map (DRY — we
// do NOT restate field-type knowledge here) and the blank-row test from the parser.
import { modelUidt } from '../FieldDependenciesModal';
import { isBlankRow } from '../../utils/xlsxParse';

// UIDTs we can WRITE from a scalar / comma-separated cell. Link fields are
// handled separately (S4 — LINK_UIDTS + coerceLink). Still excluded: read-only
// computed/system types and the remaining rich types (attachments /
// collaborators / duration). The server strips read-only types on create anyway;
// this is that list intersected with "has a sane cell representation".
export const WRITABLE_UIDTS = new Set([
  'Text', 'LongText', 'URL', 'Email', 'PhoneNumber',
  'Number', 'Rating', 'Boolean', 'Date', 'SingleSelect', 'MultipleSelect',
]);

// Targets that store the cell as TEXT (T2314: they get the shown text, not the number).
const _TEXT_UIDTS = new Set(['Text', 'LongText', 'URL', 'Email', 'PhoneNumber']);

export const fieldUidt  = (field) => modelUidt(field?.type);
export const isWritable = (field) => WRITABLE_UIDTS.has(fieldUidt(field));

// Link fields become import targets from S4 on — resolved against the linked
// table's primary/display field, which needs a prefetched label→id index (see
// coerceLink + buildRows({linkIndexes})). isMappable = the full set the column
// mapper offers as targets (scalars ∪ links).
export const LINK_UIDTS  = new Set(['LinkToAnotherRecord']);
export const isLinkField = (field) => LINK_UIDTS.has(fieldUidt(field));
export const isMappable  = (field) => isWritable(field) || isLinkField(field);

// Fields that can serve as the upsert KEY ("Match on"). The SERVER decides this
// set, in MODEL vocabulary (validate._UNIQUE_MODELS); this is the same set in
// UIDT vocabulary, the only one the modal speaks. One set written twice in two
// vocabularies is exactly how the previous copy drifted: it listed
// 'SingleLineText' where the model map says 'Text', so a plain text column was
// never offered as a key and an upsert on a NIP, a code or an order number was
// impossible -- the five other names in it were right, which is why nobody
// noticed (T1741). It lives HERE, next to the other uidt sets, and
// test_excel_import_coerce.cjs reads _UNIQUE_MODELS straight out of
// backend/validate.py and asserts the two still describe the same set, so the
// next divergence fails a test instead of quietly emptying a dropdown.
export const KEY_UIDTS = new Set(['Text', 'LongText', 'Number', 'Email', 'URL', 'PhoneNumber']);
export const canBeKey  = (field) => KEY_UIDTS.has(fieldUidt(field));

// Human reason a field can't be an import target (dropdown hint), or null.
const _READONLY = new Set([
  'Formula', 'Rollup', 'Lookup', 'Count', 'AutoNumber',
  'CreatedOn', 'LastModifiedOn', 'CreatedBy', 'LastModifiedBy', 'UUID', 'Password', 'Button',
]);
export function unsupportedReason(field) {
  const u = fieldUidt(field);
  if (WRITABLE_UIDTS.has(u) || LINK_UIDTS.has(u)) return null;
  if (_READONLY.has(u))               return 'read-only field';
  if (u === 'Attachment')             return 'file / attachment — not importable';
  if (u === 'MultipleCollaborators')  return 'collaborators — not importable';
  if (u === 'Duration')               return 'duration — not yet supported';
  return 'not supported';
}

const _norm = (s) => String(s ?? '').trim().toLowerCase().replace(/\s+/g, ' ');
// Same normalizer, exported so the importer builds its link label→id map with the
// SAME key coerceLink looks up by (they must agree). String()-coerces first —
// linked-option labels can be numeric (autonumber/number display fields).
export const normLabel = _norm;

// Auto-propose header → field by case/whitespace-insensitive name match.
// Returns { [headerIndex]: field_key | '' }; each field is used at most once.
export function proposeMapping(headers, fields) {
  const byNorm = new Map();
  for (const f of (fields || [])) {
    // isMappable, not isWritable (T1741): the manual mapper offers scalars UNION
    // links, so auto-mapping by name had a strictly smaller target set than the
    // dropdown beside it -- a column called "Projekt" matching a link field was
    // silently left unmapped and the person had to find it by hand every time.
    if (!isMappable(f)) continue;
    const k = _norm(f.name);
    if (k && !byNorm.has(k)) byNorm.set(k, f);
  }
  const used = new Set();
  const out = {};
  for (const h of (headers || [])) {
    const f = h.label ? byNorm.get(_norm(h.label)) : null;
    if (f && !used.has(f.field_key)) { out[h.index] = f.field_key; used.add(f.field_key); }
    else out[h.index] = '';
  }
  return out;
}

// Build a mapping { headerIndex: field_key } from a saved preset (T72-S2) for a
// freshly-inspected sheet. Re-match each preset column to a live header by NAME
// (case/whitespace-insensitive), with a positional fallback to the column index
// stored at save time. Only fields still present AND writable in the live schema
// are applied; one field per column; anything unmatched stays '' (skip). Pure.
export function mappingFromPreset(preset, headers, fields) {
  const out = {};
  for (const h of (headers || [])) out[h.index] = '';
  // isMappable (T1741): a preset that SAVED a link column dropped it on reload,
  // so the mapping the person deliberately stored came back incomplete and the
  // loss was invisible -- the column just read "skip".
  const mappableKeys = new Set((fields || []).filter(isMappable).map(f => f.field_key));
  // header lookup by normalized label (first header wins on duplicate labels)
  const byNorm = new Map();
  for (const h of (headers || [])) {
    const k = _norm(h.label);
    if (k && !byNorm.has(k)) byNorm.set(k, h);
  }
  const usedFields = new Set();
  const usedIdx    = new Set();
  const deferred   = [];
  for (const col of (preset?.columns || [])) {
    const key = col?.field_key;
    if (!key || !mappableKeys.has(key) || usedFields.has(key)) continue; // field gone / not mappable / dup
    const h = byNorm.get(_norm(col.header));
    if (h && !usedIdx.has(h.index)) {
      out[h.index] = key; usedFields.add(key); usedIdx.add(h.index);
    } else {
      deferred.push(col);                       // try positional fallback after the name pass
    }
  }
  for (const col of deferred) {
    const key = col.field_key;
    if (usedFields.has(key)) continue;
    const idx = col.index;
    // out[idx] === '' is true only when idx is a real (initialized) header slot
    // that's still unmapped — out-of-range idx yields undefined and is skipped.
    if (idx != null && out[idx] === '' && !usedIdx.has(idx)) {
      out[idx] = key; usedFields.add(key); usedIdx.add(idx);
    }
  }
  return out;
}

// Capture the current mapping as a preset payload (T72-S2). Keeps only mapped,
// resolvable columns; each stores the header label (for name re-match) and its
// column index (positional fallback). Pure — the caller adds name/header_row/
// decimal_mode and POSTs.
export function presetFromMapping({ headers, mapping, fields }) {
  const byKey = new Map((fields || []).map(f => [f.field_key, f]));
  const columns = [];
  for (const h of (headers || [])) {
    const key = mapping?.[h.index];
    if (!key || !byKey.has(key)) continue;
    columns.push({ header: h.label || '', field_key: key, index: h.index });
  }
  return columns;
}

// ── value coercion ──────────────────────────────────────────────────────────

// Parse a number that may be text carrying locale separators. A real number
// (SheetJS already gave us a JS number) passes straight through — locale is only
// a *display* concern in Excel. decimalMode: 'auto' | 'dot' | 'comma'.
export function parseNumber(raw, decimalMode = 'auto') {
  if (raw == null || raw === '') return null;
  if (typeof raw === 'number')  return Number.isFinite(raw) ? raw : null;
  if (typeof raw === 'boolean') return raw ? 1 : 0;
  let s = String(raw).trim();
  if (!s) return null;
  // drop grouping: spaces, NBSP, thin space, apostrophe (CH grouping)
  s = s.replace(/[\s\u00a0\u202f'\u2019]/g, '');
  // keep only digits, separators, sign, exponent
  s = s.replace(/[^0-9.,+\-eE]/g, '');
  if (!s || /^[+\-]?$/.test(s)) return null;
  const hasDot = s.includes('.'), hasComma = s.includes(',');
  if (decimalMode === 'dot') {
    s = s.replace(/,/g, '');                              // commas = grouping
  } else if (decimalMode === 'comma') {
    s = s.replace(/\./g, '').replace(',', '.');           // dots = grouping, comma = decimal
  } else { // auto
    if (hasDot && hasComma) {
      // the rightmost separator is the decimal one
      if (s.lastIndexOf(',') > s.lastIndexOf('.')) s = s.replace(/\./g, '').replace(',', '.');
      else s = s.replace(/,/g, '');
    } else if (hasComma) {
      s = s.replace(',', '.');                            // sole comma → decimal
    } // sole dot → already decimal
  }
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

// ── dates ───────────────────────────────────────────────────────────────────
//
// TWO BUGS LIVED IN THE ELEVEN LINES THIS REPLACES (T1741), and both were
// silent -- the import succeeded and the date was simply wrong.
//
// 1. `toISOString()` on a sheet Date. SheetJS hands back LOCAL midnight for a
//    date cell, and east of Greenwich that renders as 22:00 or 23:00Z on the
//    PREVIOUS day. A date-only field then stored the day before. Nothing in the
//    run said so; the person saw 2026-02-01 in Excel and 2026-01-31 in the grid.
// 2. `new Date("01.02.2026")`. The ECMAScript spec leaves non-ISO strings to the
//    implementation, so this is 1 February or 2 January depending on the
//    browser, and neither answer is an error.
//
// The replacement never calls `new Date(<string>)` and never takes UTC
// components from a LOCAL Date. Ambiguity is resolved in a fixed order, most
// certain first, and the one guess that remains says so out loud:
//    a) a part above 12 can only be the day -- arithmetic, not convention;
//    b) the TARGET FIELD's own date_format (EU / US / ISO), which the person
//       already chose when they made the column;
//    c) the import's explicit Day format control, for a sheet that disagrees
//       with the field;
//    d) separator convention, and this one carries a `warn`.
// (b) is why there is no new mandatory question: the field already declares
// this, and asking twice for the same fact is how the two answers start to
// disagree.

// Baserow's display formats (backend/date_display.py) -> day order.
const _FMT_ORDER = { EU: 'dmy', US: 'mdy', ISO: 'ymd' };
const _pad2 = (n) => String(n).padStart(2, '0');

// Y-M-D from a Date's LOCAL components. Never toISOString() for a date-only
// value: see (1) above.
const _localYMD = (d) => `${d.getFullYear()}-${_pad2(d.getMonth() + 1)}-${_pad2(d.getDate())}`;
// ...and from its UTC components, which is what an Excel SERIAL needs: the
// serial is a count of days from an epoch, so the arithmetic below lands on
// midnight UTC and the local reading would shift it back a day west of
// Greenwich. Same output shape, opposite correct source -- the reason the two
// helpers exist side by side.
const _utcYMD = (d) => `${d.getUTCFullYear()}-${_pad2(d.getUTCMonth() + 1)}-${_pad2(d.getUTCDate())}`;

const _serialDate = (n) => new Date(Math.round((n - 25569) * 86400000));

// Split "1.2.2026 13:45" / "2026-02-01T13:45" into [datePart, timePart|null].
function _splitDateTime(str) {
  const m = /^(\S+)(?:[T\s]+(\d{1,2}:\d{2}(?::\d{2})?)\s*)?$/.exec(str);
  return m ? [m[1], m[2] || null] : [str, null];
}

// Decide which of three numbers is the day and which the month. Returns
// { y, m, d, warn? } or null when the parts cannot be a date at all.
function _orderParts(parts, dayOrder, fieldFormat) {
  const [a, b, c] = parts;
  let order = null;
  let warn;
  if (String(parts[0]).length === 4) {
    order = 'ymd';                               // 2026-02-01: unambiguous
  } else if (a > 12 && b <= 12) {
    order = 'dmy';                               // (a) arithmetic beats convention
  } else if (b > 12 && a <= 12) {
    order = 'mdy';
  } else if (dayOrder && dayOrder !== 'auto') {
    order = dayOrder;                            // (c) the person said so
  } else if (fieldFormat && _FMT_ORDER[fieldFormat]) {
    order = _FMT_ORDER[fieldFormat];             // (b) the field already said so
  }
  if (!order) return { ambiguous: true };
  const y = order === 'ymd' ? a : c;
  const d = order === 'mdy' ? b : (order === 'ymd' ? c : a);
  const m = order === 'mdy' ? a : (order === 'ymd' ? b : b);
  return { y, m, d, warn };
}

/**
 * Parse one sheet cell into a Baserow date value.
 * @param raw          string | number | Date | null (as readMatrix produces).
 * @param dayOrder     'auto' | 'dmy' | 'mdy' | 'ymd' -- the import-wide control.
 * @param field        the TARGET field; date_include_time and date_format are read.
 * @returns { value, warn? } | { error }   value is 'YYYY-MM-DD' for a date-only
 *          field and a full ISO instant when the field carries time.
 */
export function parseSheetDate(raw, dayOrder = 'auto', field = null) {
  if (raw == null || raw === '') return { value: null };
  const fieldFormat = field?.date_format || null;
  // THREE-WAY, not two. The field's flag decides when it is THERE; when the
  // schema did not send it, the CELL decides, because dropping a time somebody
  // typed is a loss and inventing one is not. Measured on beta before this
  // shipped: neither schema endpoint carried date_include_time, so a
  // two-way `!!field?.date_include_time` would have quietly truncated every
  // datetime import. Both endpoints send it now (T1741); this is what happens
  // when one of them is old or a caller builds the field list itself.
  const declared = field && 'date_include_time' in field
    ? !!field.date_include_time : null;

  if (raw instanceof Date) {
    if (isNaN(raw)) return { error: 'not a date' };
    const cellHasClock = !!(raw.getHours() || raw.getMinutes() || raw.getSeconds());
    const withTime = declared === null ? cellHasClock : declared;
    return { value: withTime ? raw.toISOString() : _localYMD(raw) };
  }
  if (typeof raw === 'number') {
    const d = _serialDate(raw);
    if (isNaN(d)) return { error: 'not a date' };
    // A whole serial is midnight UTC and carries no time of day; only a
    // fractional one does, and only then is an instant the honest answer.
    const withTime = declared === null ? (Math.abs(raw % 1) > 1e-9) : declared;
    return { value: withTime ? d.toISOString() : _utcYMD(d) };
  }

  const str = String(raw).trim();
  if (!str) return { value: null };
  const [datePart, timePart] = _splitDateTime(str);
  const bits = datePart.split(/[./-]/).filter(x => x !== '');
  if (bits.length !== 3 || bits.some(x => !/^\d{1,4}$/.test(x))) {
    return { error: 'not a date' };
  }
  const nums = bits.map(Number);
  let warn;
  // A two-digit year is a guess no matter what; make it, and say so.
  const yearIdx = String(bits[0]).length === 4 ? 0 : 2;
  if (String(bits[yearIdx]).length <= 2) {
    nums[yearIdx] = nums[yearIdx] + (nums[yearIdx] >= 70 ? 1900 : 2000);
    warn = `two-digit year read as ${nums[yearIdx]}`;
  }
  const ord = _orderParts(nums, dayOrder, fieldFormat);
  if (ord.ambiguous) {
    // (d) Last resort. Dots are European in practice, slashes American; say
    // which way it was read rather than picking one in silence.
    const sep = /\./.test(datePart) ? 'dmy' : (/\//.test(datePart) ? 'mdy' : 'ymd');
    const g = _orderParts(nums, sep, null);
    if (g.ambiguous) return { error: 'not a date' };
    Object.assign(ord, g);
    warn = `read as ${sep === 'dmy' ? 'day.month.year' : sep === 'mdy' ? 'month/day/year' : 'year-month-day'}`
           + ' - set Day format if that is wrong';
  }
  const { y, m, d } = ord;
  if (!(y >= 1 && m >= 1 && m <= 12 && d >= 1 && d <= 31)) return { error: 'not a date' };
  const ymd = `${String(y).padStart(4, '0')}-${_pad2(m)}-${_pad2(d)}`;
  // Reject 31 February and friends: Date rolls them forward without complaint.
  const probe = new Date(`${ymd}T00:00:00Z`);
  if (isNaN(probe) || _utcYMD(probe) !== ymd) return { error: 'not a date' };
  const withTime = declared === null ? !!timePart : declared;
  if (!withTime) return { value: ymd, warn };
  const [hh, mm, ss] = (timePart || '00:00:00').split(':').map(Number);
  // Local components on purpose: a wall-clock time in a sheet is the writer's
  // wall clock, and the instant is derived from it -- the same direction the
  // grid reads it back.
  const local = new Date(y, m - 1, d, hh || 0, mm || 0, ss || 0);
  return { value: local.toISOString(), warn };
}

const _TRUE  = new Set(['true', '1', 'yes', 'y', 'tak', 'x', '✓', '✔', 'checked', 'prawda', 't']);
const _FALSE = new Set(['false', '0', 'no', 'n', 'nie', '', 'unchecked', 'fałsz', 'falsz', 'f']);

function coerceSelect(raw, field) {
  if (raw == null || String(raw).trim() === '') return { value: null };
  const txt = String(raw).trim();
  const hit = (field?.select_options || []).find(o => _norm(o.value) === _norm(txt));
  if (hit) return { value: { id: hit.id } };
  // the write path also accepts text; if it isn't a real option the server 422s
  // and the row is reported — surface it as a soft warning here + expose the
  // unmatched value so the importer can offer to create the option (S7).
  return { value: txt, warn: `no option "${txt}"`, missing: [txt] };
}

// Split a multi-value cell into tokens (comma / semicolon / newline). Shared by
// link and multi-select coercion.
function _splitMulti(raw) {
  if (raw == null) return [];
  return String(raw).split(/[;,\n]+/).map(s => s.trim()).filter(Boolean);
}

// Resolve a link cell against a prebuilt label→id Map (built from the linked
// table's primary/display values). Matched → [ids] (plain ints — Baserow link_row
// shape). Unmatched labels are skipped and surfaced: all unmatched → hard error
// (nothing to link), partial → soft warn. Empty cell → null (no link). `display`
// is the matched labels (for the dry-run grid).
function coerceLink(raw, field, linkIndex) {
  const labels = _splitMulti(raw);
  if (!labels.length) return { value: null, display: '' };
  if (!(linkIndex instanceof Map)) {
    return { value: null, error: 'linked-record options not loaded', display: labels.join(', ') };
  }
  const ids = []; const matched = []; const missing = []; const seen = new Set();
  for (const lab of labels) {
    const id = linkIndex.get(_norm(lab));
    if (id != null) { if (!seen.has(id)) { ids.push(id); matched.push(lab); seen.add(id); } }
    else missing.push(lab);
  }
  if (!ids.length) return { value: null, error: `no linked record: ${missing.join(', ')}`, display: labels.join(', ') };
  if (missing.length) return { value: ids, warn: `no match: ${missing.join(', ')}`, display: matched.join(', ') };
  return { value: ids, display: matched.join(', ') };
}

// T2626: a link to the SAME table may name a row this file brings in (a part and
// the assembly it belongs to). Such a row has no id yet, so the cell is not an
// error: `later` holds the sheet rows it points at and rowLinks.js writes those
// links once the rows exist. A record already in the table wins over a row of the
// file, as before. A name the file carries twice is not guessed.
function coerceSelfLink(raw, field, linkIndex, inFile, sheetRow) {
  const whole = String(raw ?? '').trim();
  if (!whole || !(linkIndex instanceof Map)) return coerceLink(raw, field, linkIndex);
  const known = (l) => linkIndex.has(_norm(l)) || inFile.has(_norm(l));
  // a name may hold a comma ("Leg, turned"): the whole cell is tried before its parts
  const labels = known(whole) ? [whole] : _splitMulti(whole);
  const ids = []; const later = []; const shown = []; const missing = []; const twice = [];
  for (const lab of labels) {
    const id = linkIndex.get(_norm(lab));
    const at = (inFile.get(_norm(lab)) || []).filter(r => r !== sheetRow);
    if (id != null) { if (!ids.includes(id)) { ids.push(id); shown.push(lab); } }
    else if (at.length === 1) { if (!later.includes(at[0])) { later.push(at[0]); shown.push(lab); } }
    else if (at.length > 1) twice.push(lab);
    else missing.push(lab);
  }
  const msg = [missing.length ? `no linked record: ${missing.join(', ')}` : '',
               twice.length ? `more than one row of the file is called: ${twice.join(', ')}` : ''].filter(Boolean).join('; ');
  if (!shown.length) return { value: null, error: msg, display: whole };
  return { value: ids.length ? ids : null, later, display: shown.join(', '), ...(msg ? { warn: msg } : {}) };
}

// Multi-select: split the cell and resolve each token to an EXISTING option id →
// [{id}] (Baserow multi-select write shape). Unmatched tokens are dropped and
// surfaced (partial → warn, all-unmatched → hard error). Empty → null. Matching
// is case/whitespace-insensitive on the option value (numeric values coerced).
function coerceMultiSelect(raw, field) {
  const tokens = _splitMulti(raw);
  if (!tokens.length) return { value: null, display: '' };
  const opts = field?.select_options || [];
  const ids = []; const matched = []; const missing = []; const seen = new Set();
  for (const t of tokens) {
    const hit = opts.find(o => _norm(o.value) === _norm(t));
    if (hit) { if (!seen.has(hit.id)) { ids.push({ id: hit.id }); matched.push(String(hit.value)); seen.add(hit.id); } }
    else missing.push(t);
  }
  if (!ids.length) return { value: null, error: `no option: ${missing.join(', ')}`, display: tokens.join(', '), missing };
  if (missing.length) return { value: ids, warn: `no option: ${missing.join(', ')}`, display: matched.join(', '), missing };
  return { value: ids, display: matched.join(', ') };
}

// Coerce one cell for one field → { value, display, error?, warn? }.
//  error → cell invalid; the builder omits the field and flags the row.
//  warn  → coerced with a caveat (still written).
//  display → human string for the dry-run preview grid.
// linkIndex (Map label→id) is required only for LinkToAnotherRecord fields.
export function coerceValue(raw, field, decimalMode = 'auto', linkIndex = null, dateMode = 'auto') {
  switch (fieldUidt(field)) {
    case 'Text': case 'LongText': case 'URL': case 'Email': case 'PhoneNumber': {
      if (raw == null) return { value: null, display: '' };
      const s = typeof raw === 'string' ? raw : (raw instanceof Date ? raw.toISOString() : String(raw));
      const v = s.trim() === '' ? null : s;
      return { value: v, display: v ?? '' };
    }
    case 'Number': {
      if (raw == null || raw === '') return { value: null, display: '' };
      const n = parseNumber(raw, decimalMode);
      return n == null ? { value: null, error: `"${raw}" is not a number`, display: String(raw) }
                       : { value: n, display: String(n) };
    }
    case 'Rating': {
      if (raw == null || raw === '') return { value: null, display: '' };
      const n = parseNumber(raw, 'auto');
      if (n == null) return { value: null, error: `"${raw}" is not a rating`, display: String(raw) };
      const v = Math.max(0, Math.round(n));
      return { value: v, display: String(v) };
    }
    case 'Boolean': {
      if (raw == null || raw === '') return { value: false, display: 'No' };
      if (typeof raw === 'boolean') return { value: raw, display: raw ? 'Yes' : 'No' };
      const s = _norm(raw);
      if (_TRUE.has(s))  return { value: true,  display: 'Yes' };
      if (_FALSE.has(s)) return { value: false, display: 'No' };
      return { value: false, display: 'No', warn: `"${raw}" read as unchecked` };
    }
    case 'Date': {
      if (raw == null || raw === '') return { value: null, display: '' };
      const r = parseSheetDate(raw, dateMode, field);
      if (r.error) return { value: null, error: `"${raw}" is not a date`, display: String(raw) };
      // The warn rides along: a date read by convention rather than by
      // certainty still imports, but the preview says how it was read.
      return r.warn ? { value: r.value, display: (r.value || '').slice(0, 10), warn: r.warn }
                    : { value: r.value, display: (r.value || '').slice(0, 10) };
    }
    case 'SingleSelect': {
      const r = coerceSelect(raw, field);
      let disp = '';
      if (r.value && typeof r.value === 'object' && r.value.id != null) {
        const opt = (field?.select_options || []).find(o => o.id === r.value.id);
        disp = opt ? String(opt.value) : String(raw ?? '');
      } else if (typeof r.value === 'string') disp = r.value;
      return { ...r, display: disp };
    }
    case 'MultipleSelect':
      return coerceMultiSelect(raw, field);
    case 'LinkToAnotherRecord':
      return coerceLink(raw, field, linkIndex);
    default:
      return { value: null, error: 'unsupported field type', display: '' };
  }
}

// Resolve a per-import DEFAULT editor value (DefaultValuesSection, S5) for one
// field into { value, display, error?, warn? } — the same shape coerceValue
// yields, so buildRows can merge a default like any other cell. Link defaults
// arrive already resolved (JSON [{id,label}] from the picker) → [ids] (no name
// matching needed). Date "dynamic" tokens ({__dyn:'today'|'now'}) resolve at
// build time. Everything else reuses coerceValue (a single-select default
// matches by option name, a number default is locale-parsed, …).
export function resolveDefault(field, raw, decimalMode = 'auto', dateMode = 'auto') {
  if (raw == null || raw === '') return { value: null, display: '' };
  if (isLinkField(field)) {
    let arr = [];
    try { arr = typeof raw === 'string' ? JSON.parse(raw) : raw; } catch { arr = []; }
    if (!Array.isArray(arr) || !arr.length) return { value: null, display: '' };
    const ids = arr.map(x => x?.id).filter(v => v != null);
    if (!ids.length) return { value: null, display: '' };
    return { value: ids, display: arr.map(x => String(x?.label ?? x?.id)).join(', ') };
  }
  if (fieldUidt(field) === 'Date' && raw && typeof raw === 'object' && raw.__dyn) {
    const now = new Date();
    // T1741, same bug as the cells two functions up: "today" on a date-only
    // field was `toISOString().slice(0,10)`, i.e. the UTC day, so anyone east
    // of Greenwich importing after 22:00 stamped TOMORROW on every row.
    if (raw.__dyn !== 'now' && !field?.date_include_time) {
      const ymd = _localYMD(now);
      return { value: ymd, display: ymd };
    }
    const iso = now.toISOString();
    return { value: iso, display: raw.__dyn === 'now' ? iso.slice(0, 16).replace('T', ' ') : iso.slice(0, 10) };
  }
  return coerceValue(raw, field, decimalMode, null, dateMode);
}

/**
 * Build the coerced rows for an import run — serves BOTH the dry-run preview and
 * the commit. Pure — the modal does the POSTs.
 * @param matrix       positional matrix from readMatrix (sheet row 1 = matrix[0]).
 * @param headers      inspect.headers — [{index,label}].
 * @param mapping      { headerIndex: field_key | '' }.
 * @param fields       live schema fields ({field_key,name,type,select_options}).
 * @param fromRow,toRow 1-indexed sheet rows (inclusive) of the data range.
 * @param decimalMode  'auto' | 'dot' | 'comma'.
 * @param dateMode     'auto' | 'dmy' | 'mdy' | 'ymd' -- how to read an ambiguous
 *                     day/month string. 'auto' defers to the target field's own
 *                     date_format before falling back to separator convention.
 * @param linkIndexes  { field_key: Map(label→id) } for mapped link fields (S4).
 * @param defaults     [{fieldKey, raw}] bulk default values (S5) — a constant
 *                     applied to every row for a field not fed by a column.
 * @param tableId      the table being filled: a link field pointing at it may name
 *                     rows of the file itself (T2626); they come back as row.later.
 * @returns {
 *   columns: [{fieldKey,name,uidt}],          // ordered mapped fields (scalar + link)
 *   rows: [{ sheetRow, payload, issues:[{field,msg,hard}],
 *            cells:{ [fieldKey]:{raw,display,error,warn} }, emptyPayload,
 *            later?:[{field, ids, rows}] }],   // links to other rows of the file
 *   blankSkipped,                             // truly-blank source rows (not shown)
 *   missingOptions: [{fieldKey,name,uidt,values}]  // S7: select/multi values with no option yet
 * }
 * Every NON-blank source row is returned (even all-error rows, flagged
 * emptyPayload) so the preview can show problem rows; the caller filters out
 * emptyPayload before POSTing.
 */
export function buildRows({ matrix, headers, mapping, fields, fromRow, toRow, decimalMode = 'auto', dateMode = 'auto', linkIndexes = null, defaults = [], tableId = null }) {
  const fieldByKey = new Map((fields || []).map(f => [f.field_key, f]));
  // active header→field pairs (mapped + resolvable + mappable: scalars ∪ links)
  const pairs = [];
  for (const h of (headers || [])) {
    const key = mapping?.[h.index];
    if (!key) continue;
    const f = fieldByKey.get(key);
    if (f && isMappable(f)) pairs.push([h.index, f]);
  }
  // Bulk defaults (S5): a constant value applied to EVERY row for a field NOT fed
  // by an Excel column. Resolved once (link ids / today-now / coerced scalar) and
  // materialized as a shared cell + payload entry merged into each row. The caller
  // passes only defaults for unmapped fields, so these never collide with `pairs`.
  const defCells = {}; const defPayload = []; const defIssues = []; const defCols = [];
  for (const d of (defaults || [])) {
    const f = d && fieldByKey.get(d.fieldKey);
    if (!f || !isMappable(f)) continue;
    const rr = resolveDefault(f, d.raw, decimalMode, dateMode);
    defCols.push({ fieldKey: f.field_key, name: f.name, uidt: fieldUidt(f) });
    defCells[f.field_key] = { raw: d.raw, display: rr.display ?? '', error: rr.error || null, warn: rr.warn || null };
    if (rr.error) defIssues.push({ field: f.name, msg: rr.error, hard: true });
    else {
      if (rr.warn) defIssues.push({ field: f.name, msg: rr.warn, hard: false });
      if (rr.value !== null && rr.value !== undefined) defPayload.push([f.name, rr.value]);
    }
  }
  const columns = [...pairs.map(([, f]) => ({ fieldKey: f.field_key, name: f.name, uidt: fieldUidt(f) })), ...defCols];
  const isSelf = (f) => tableId != null && isLinkField(f) && String(f.link_row_table_id ?? '') === String(tableId);
  const nameCol = pairs.some(([, f]) => isSelf(f)) ? pairs.find(([, f]) => f.primary) : null;
  const inFile = new Map();      // normalized name -> sheet rows that carry it
  const missByKey = new Map();   // fieldKey -> {fieldKey,name,uidt,vals:Map(norm->original)} — S7 missing-option collection
  const rows = [];
  let blankSkipped = 0;
  const lo = Math.max(1, fromRow | 0);
  const hi = Math.max(lo, toRow | 0);
  // T2314: a number headed for a TEXT field keeps the text Excel shows when it
  // is the same number written with zeros ("000", "001", "1.10"); readMatrix
  // collected those in matrix.formatted. Number / Date / other targets keep raw.
  const cellAt = (r, idx, f) => {
    const raw = matrix[r - 1]?.[idx] ?? null;
    const shown = typeof raw === 'number' && _TEXT_UIDTS.has(fieldUidt(f)) ? matrix.formatted?.get?.(`${r - 1}:${idx}`) : null;
    return shown ?? raw;
  };
  if (nameCol) {
    for (let r = lo; r <= hi; r++) {
      const k = isBlankRow(matrix[r - 1]) ? '' : _norm(cellAt(r, nameCol[0], nameCol[1]));
      if (k) inFile.set(k, [...(inFile.get(k) || []), r]);
    }
  }
  for (let r = lo; r <= hi; r++) {
    const mrow = matrix[r - 1];
    if (isBlankRow(mrow)) { blankSkipped++; continue; }
    const later = [];
    const payload = {};
    const issues  = [...defIssues];
    const cells   = { ...defCells };
    for (const [idx, f] of pairs) {
      const raw = cellAt(r, idx, f);
      const li = (linkIndexes && isLinkField(f)) ? linkIndexes[f.field_key] : null;
      const got = isSelf(f) ? coerceSelfLink(raw, f, li, inFile, r) : coerceValue(raw, f, decimalMode, li, dateMode);
      const { value, error, warn, display, missing } = got;
      cells[f.field_key] = { raw, display: display ?? '', error: error || null, warn: warn || null };
      if (missing && missing.length) {
        let ent = missByKey.get(f.field_key);
        if (!ent) { ent = { fieldKey: f.field_key, name: f.name, uidt: fieldUidt(f), vals: new Map() }; missByKey.set(f.field_key, ent); }
        for (const mv of missing) { const t = String(mv).trim(); if (t && !ent.vals.has(_norm(t))) ent.vals.set(_norm(t), t); }
      }
      if (error) { issues.push({ field: f.name, msg: error, hard: true }); continue; }
      if (warn)  issues.push({ field: f.name, msg: warn, hard: false });
      if (value !== null && value !== undefined) payload[f.name] = value;
      if (got.later?.length) later.push({ field: f.name, ids: value || [], rows: got.later });
    }
    for (const [n, v] of defPayload) payload[n] = v;
    rows.push({ sheetRow: r, payload, issues, cells, emptyPayload: Object.keys(payload).length === 0, ...(later.length ? { later } : {}) });
  }
  const missingOptions = [...missByKey.values()]
    .map(e => ({ fieldKey: e.fieldKey, name: e.name, uidt: e.uidt, values: [...e.vals.values()] }));
  return { columns, rows, blankSkipped, missingOptions };
}
