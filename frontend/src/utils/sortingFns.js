// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/sortingFns.js
// Locale-aware client-side sorting for TanStack table columns.
//
// Why this exists: TanStack's default `auto` sortingFn falls back to
// `alphanumeric` for string columns, which compares raw UTF-16 code points.
// That places Polish (and other non-ASCII) letters AFTER `z` -- e.g. "L"
// with stroke (U+0141) sorts after "Z", "a" with ogonek (U+0105) sorts after
// "z" even mid-word. Users see broken alphabetical order for any language with
// diacritics/extended letters (pl, cs, de, fr, es, ...).
//
// Fix: compare via Intl.Collator, which applies a locale's collation rules.
// Locale is left as `undefined` on purpose so each user gets their own browser
// locale's ordering (a Polish user -> Polish order, a Czech user -> Czech
// order, ...). T1101: the resolved value is exported so the BACKEND can order
// server-decided labels the same way -- see COLLATION_LOCALE below.
// A single shared Collator instance is also markedly faster than per-comparison
// localeCompare calls on large tables.
//
// `numeric: true`  -> "Item 2" sorts before "Item 10".
//
// T1101 dropped `sensitivity: 'base'`. At that level a difference of accent or
// case alone compares EQUAL, so "Zah" vs "Zäh", "Strasse" vs "Straße" and
// "Zak" vs "Żak" outside Polish were ties -- and a tie is resolved by whatever
// order the rows arrived in, which is not stable between refreshes. Default
// (tertiary) strength leaves every alphabet's ordering intact and makes the
// result repeatable.

export const collator = new Intl.Collator(undefined, { numeric: true });

// The locale the collator ACTUALLY resolved to -- not what was requested, and
// not navigator.language, which can name a locale Intl fell back from. This is
// the value the backend needs in order to agree with what this user sees.
export const COLLATION_LOCALE = collator.resolvedOptions().locale;

// Plain comparator (a, b) => number, null/undefined coerced to ''.
export const collatorCompare = (a, b) =>
  collator.compare(a == null ? '' : String(a), b == null ? '' : String(b));

// TanStack SortingFn signature: (rowA, rowB, columnId) => number.
// Used for text-like columns (text, select, multi-select, collaborators,
// linked/lookup, formula-text, ...). The column accessor already returns a
// display string (or '' for blanks), so a straight collator compare is correct.
export function localeTextSort(rowA, rowB, columnId) {
  return collatorCompare(rowA.getValue(columnId), rowB.getValue(columnId));
}

// uidt values whose natural order is NOT lexical and must keep TanStack's
// built-in behaviour:
//   - number-like: accessor yields a JS number -> `auto` uses numeric `basic`.
//   - date-like:   accessor yields an ISO string -> lexical == chronological.
// For these we return `undefined` (no override) so nothing regresses; every
// other column gets the locale-aware text comparator.
const NON_TEXT_UIDTS = new Set([
  // number-like
  'Currency', 'Decimal', 'Number', 'Percent', 'FormulaNumber',
  'Duration', 'Rating', 'AutoNumber', 'ID',
  // date-like (ISO-string accessor -> lexical order is already chronological)
  'Date', 'DateTime', 'CreatedTime', 'LastModifiedTime',
]);

// Returns the SortingFn to attach to a column def for the given field type,
// or undefined to leave TanStack's default in place.
export function sortingFnForUidt(uidt) {
  return NON_TEXT_UIDTS.has(uidt) ? undefined : localeTextSort;
}

// The designer's default sort (view.sort -> config.setupSort) applied client-side
// to plain row objects keyed by field TITLE: select/link objects compare by their
// label, numbers numerically, everything else through the collator; empties last
// whatever the direction. Gallery and Kanban each held this body character for
// character (Gallery's comment even said so) until T1836 made it one.
// Returns the SAME array when no usable sort is configured.
export function sortBySetup(rows, setupSort, schemaMap) {
  const ss = Array.isArray(setupSort) ? setupSort.filter((s) => s && schemaMap[s.id]) : [];
  if (!ss.length) return rows;
  const norm = (v) => { if (v == null) return null; if (typeof v === 'object') return v.value ?? v.title ?? v.name ?? null; return v; };
  return [...rows].sort((a, b) => {
    for (const s of ss) {
      const t = schemaMap[s.id].title;
      const va = norm(a[t]); const vb = norm(b[t]);
      if (va == null && vb == null) continue;
      if (va == null) return 1;
      if (vb == null) return -1;
      const na = Number(va); const nb = Number(vb);
      let cmp;
      if (va !== '' && vb !== '' && !Number.isNaN(na) && !Number.isNaN(nb)) cmp = na - nb;
      else cmp = collatorCompare(va, vb);
      if (cmp !== 0) return s.desc ? -cmp : cmp;
    }
    return 0;
  });
}
