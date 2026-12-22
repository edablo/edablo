// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/groupAggregate.js
// T1244: the arithmetic behind subtotal chips on table group headers.
//
// Deliberately IMPORT-FREE and side-effect-free: the regression test
// (frontend/scripts/test_group_aggregate.cjs) pulls these functions out of the
// source with `new Function`, the way test_levels_chain.cjs does, so it tracks
// the real code instead of a copy of it. Adding an import here breaks that.
//
// WHY CLIENT-SIDE AT ALL. The footer asks the server (POST .../aggregate) because
// it summarises the whole filtered table and the browser may not hold it. A GROUP
// knows something better: buildGroupTree (useTableSortGroup) hands every node its
// own `rows`, and useTableData runs unwindowed (`_windowed = false`, one limit=0),
// so the grid holds every row it is grouping. Computing here costs no request, no
// poll and -- the part that matters for a chip -- has no "not yet known" state, so
// nothing flickers in and out as answers arrive (the trap T1081 named for badges).
//   THE STANDING CONDITION: if T108 windowing is ever switched back on, these
//   numbers silently start describing the loaded PREFIX of the table instead of
//   the group. Nothing here can detect that -- the caller must stop asking.
//
// KNOWN DIVERGENCE FROM THE FOOTER, stated rather than discovered later: SQL
// COUNT(col) counts an EMPTY STRING as filled, so a text column full of '' reads
// as filled on the server and as empty here. This module answers what the reader
// sees on screen (a blank cell is blank). It matters only for empty/filled/pct_*
// on text columns; the numeric family agrees exactly.

// Aggregations that stay in the column's own unit, so a chip must render them
// with that column's number format -- decimals, separator, prefix/suffix (the
// currency). Counts and percentages are NOT money and keep plain rendering.
// TableFooter imports this set rather than keeping its own copy: the two must
// answer "does this inherit the column's format" identically or one of them
// prints a bare 2287434 where the other prints 2 287 434,00 EUR.
export const AGG_IN_UNIT = new Set(['sum', 'avg', 'min', 'max', 'median', 'stddev', 'variance']);

// Percent-valued aggregations (render with a % sign, never the column format).
export const AGG_PERCENT = new Set(['pct_empty', 'pct_filled', 'pct_checked', 'pct_unchecked']);

// Aggregations whose result is a DATE, not a number.
export const AGG_DATE = new Set(['earliest', 'latest']);

// Aggregations that need no field at all -- they describe the group itself.

// Everything this module can compute. `distribution` is deliberately absent: it
// answers with a map, and a chip has room for one value.
export const AGG_SUPPORTED = new Set([
  'count_records',
  'empty', 'filled', 'pct_empty', 'pct_filled', 'unique',
  'min', 'max', 'sum', 'avg', 'median', 'stddev', 'variance',
  'earliest', 'latest',
  'checked', 'unchecked', 'pct_checked', 'pct_unchecked',
  'total_size',
]);

// A cell is empty when it LOOKS empty. false and 0 are values, not blanks --
// an unchecked checkbox and a zero amount both have something to say.
export function isEmptyValue(v) {
  if (v == null) return true;
  if (typeof v === 'string') return v.trim() === '';
  if (Array.isArray(v)) return v.length === 0;
  if (typeof v === 'object') {
    if ('value' in v) return v.value == null || String(v.value).trim() === '';
    return Object.keys(v).length === 0;
  }
  return false;
}

// Baserow hands numbers over as STRINGS ("597.72") and single-selects as
// {id,value,color}, so a bare Number() would turn most real columns into NaN.
// Booleans are refused on purpose: summing checkboxes as 1/0 is what the
// checked/unchecked family is for, and letting them through here would make
// "Sum" quietly mean two different things depending on the column.
export function toNumber(v) {
  if (v == null || typeof v === 'boolean') return null;
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (Array.isArray(v)) return null;
  if (typeof v === 'object') return 'value' in v ? toNumber(v.value) : null;
  const s = String(v).trim();
  if (s === '') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

// Epoch ms, or null. Accepts the ISO strings Baserow returns for both Date and
// DateTime fields.
export function toEpoch(v) {
  if (v == null) return null;
  if (v instanceof Date) return Number.isNaN(v.getTime()) ? null : v.getTime();
  const s = String(v).trim();
  if (s === '') return null;
  const t = Date.parse(s);
  return Number.isNaN(t) ? null : t;
}

// Stable identity for `unique`. Mirrors the group-key rule in useTableSortGroup:
// what the reader would call "the same value".
function uniqueKey(v) {
  if (Array.isArray(v)) return v.map(uniqueKey).join(',');
  if (v && typeof v === 'object') return String(v.value ?? v.title ?? v.id ?? v.Id ?? JSON.stringify(v));
  return String(v);
}

function percent(part, total) {
  if (!total) return 0;
  return Math.round((part / total) * 1000) / 10;   // one decimal, as the footer does
}

/**
 * aggregateValues(values, aggType) -> number | ISO date string | null
 *
 * `values` is the raw cell value of every row in the group, in row order, blanks
 * included -- empty/filled and the percentages need the denominator, so callers
 * must NOT pre-filter. null means "this aggregation has nothing to say here"
 * (no numbers in the column, unsupported type); the chip then renders nothing,
 * which is the same silence rule the badges use.
 */
export function aggregateValues(values, aggType) {
  const vals = Array.isArray(values) ? values : [];
  const total = vals.length;
  const type = String(aggType || '').toLowerCase();

  if (type === 'count_records') return total;
  if (!AGG_SUPPORTED.has(type)) return null;
  if (total === 0) return null;

  if (type === 'empty' || type === 'filled' || type === 'pct_empty' || type === 'pct_filled') {
    let filled = 0;
    for (const v of vals) if (!isEmptyValue(v)) filled++;
    if (type === 'filled') return filled;
    if (type === 'empty') return total - filled;
    if (type === 'pct_filled') return percent(filled, total);
    return percent(total - filled, total);
  }

  if (type === 'unique') {
    const seen = new Set();
    for (const v of vals) if (!isEmptyValue(v)) seen.add(uniqueKey(v));
    return seen.size;
  }

  if (type === 'checked' || type === 'unchecked' || type === 'pct_checked' || type === 'pct_unchecked') {
    let on = 0;
    for (const v of vals) if (v === true || v === 1 || v === '1' || v === 'true') on++;
    if (type === 'checked') return on;
    if (type === 'unchecked') return total - on;
    if (type === 'pct_checked') return percent(on, total);
    return percent(total - on, total);
  }

  if (type === 'total_size') {
    let bytes = 0;
    for (const v of vals) {
      if (!Array.isArray(v)) continue;
      for (const f of v) { const n = toNumber(f?.size); if (n != null) bytes += n; }
    }
    return bytes;
  }

  if (AGG_DATE.has(type)) {
    let best = null;
    for (const v of vals) {
      const t = toEpoch(v);
      if (t == null) continue;
      if (best == null || (type === 'earliest' ? t < best : t > best)) best = t;
    }
    return best == null ? null : new Date(best).toISOString();
  }

  // The numeric family. Rows whose cell holds no number are SKIPPED, not read as
  // zero: an average over a half-filled column must divide by the values it
  // actually has, and a sum must not be dragged toward zero by blanks.
  const nums = [];
  for (const v of vals) { const n = toNumber(v); if (n != null) nums.push(n); }
  if (nums.length === 0) return null;

  if (type === 'min') return Math.min(...nums);
  if (type === 'max') return Math.max(...nums);

  let sum = 0;
  for (const n of nums) sum += n;
  if (type === 'sum') return sum;

  const mean = sum / nums.length;
  if (type === 'avg') return mean;

  if (type === 'median') {
    const s = [...nums].sort((a, b) => a - b);
    const mid = s.length >> 1;
    return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
  }

  // POPULATION variance/stddev, matching the server's VAR_POP/STDDEV_POP. The
  // sample forms differ by 1/(n-1) and would make the same column answer two
  // different numbers in the footer and in a group chip.
  let acc = 0;
  for (const n of nums) acc += (n - mean) * (n - mean);
  const varp = acc / nums.length;
  if (type === 'variance') return varp;
  if (type === 'stddev') return Math.sqrt(varp);

  return null;
}

/**
 * aggregateRows(rows, dataKey, aggType) -- the same thing over raw row objects.
 * `dataKey` is the key the row actually carries (dataKeyRef in useTableData),
 * NOT the field id: the fetched row is keyed by field TITLE for most columns,
 * and reading it by `field_9165` would find undefined in every row and answer a
 * confident zero. count_records ignores the key entirely.
 */
export function aggregateRows(rows, dataKey, aggType) {
  const list = Array.isArray(rows) ? rows : [];
  if (String(aggType || '').toLowerCase() === 'count_records') return list.length;
  if (!dataKey) return null;
  return aggregateValues(list.map(r => (r == null ? null : r[dataKey])), aggType);
}
