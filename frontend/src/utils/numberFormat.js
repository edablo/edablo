// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/numberFormat.js -- T1344: the ONE grouped-number formatter, and it is
// the grid's. Moved here VERBATIM from components/table/columnHelpers.jsx.
//
// Why it had to move to reach a second caller: widgets/StatTile/statValue.js is
// IMPORT-FREE by contract -- frontend/scripts/test_group_aggregate.cjs reads that
// file's TEXT and evaluates it with `new Function`, so a single `import` line
// makes the whole test throw -- and columnHelpers is a .jsx module carrying
// react-table and lucide behind it. So the tile grew its own copy from Intl plus
// string replaces, and the two disagreed on the thousands separator: fr-FR emits
// U+202F (narrow no-break space), the tile's hand-rolled en-US + replace emitted
// U+00A0. The same number, under the same tenant setting, printed with a
// different glyph in the table and in the tile beside it. T1188 merged how the
// setting is READ and left the formatting itself doubled; this closes that half.
//
// A leaf with no imports of its own is the smallest thing both sides can share:
// columnHelpers re-exports it, so every existing caller is untouched, and
// statValue takes it directly.
//
// Two different space characters live in here on purpose, and both are the
// grid's: SPACE_COMMA goes through fr-FR (U+202F, narrow no-break space) while
// SPACE_PERIOD post-processes en-US into U+00A0. That asymmetry predates this
// move and is NOT being tidied by it -- changing either one would reformat every
// existing table.

// Accepts separator in Baserow-schema form (uppercase 'SPACE_COMMA') or
// config-level form (lowercase 'space_comma'); 'no_formatting' falls to toFixed.
// T2281: one cached Intl.NumberFormat per (locale, decimals). Number#toLocaleString
// with options builds a NEW formatter on every call and that setup is the expensive
// part -- profiled at 328 ms of main thread in one run of the master-detail replica
// at CPU 4x (section badges + grid cells). Intl.NumberFormat(l, o).format(n) is
// specified to return exactly n.toLocaleString(l, o), so the output is unchanged.
// The cache hangs off the function itself because three regression harnesses
// evaluate ONLY this block's text (scripts/test_view_formatting.cjs et al.).
export const fmtNumber = (n, decimals, sep) => {
  const d = decimals ?? 2;
  const s = (sep ?? '').toUpperCase();
  const nf = (locale) => {
    const cache = fmtNumber._nf || (fmtNumber._nf = new Map());
    const k = locale + '|' + d;
    let f = cache.get(k);
    if (!f) { f = new Intl.NumberFormat(locale, { minimumFractionDigits: d, maximumFractionDigits: d }); cache.set(k, f); }
    return f;
  };
  if (s === 'SPACE_COMMA') {
    return nf('fr-FR').format(n);
  } else if (s === 'SPACE_PERIOD') {
    return nf('en-US').format(n).replace(/,/g, ' ');
  } else if (s === 'COMMA_PERIOD') {
    return nf('en-US').format(n);
  } else if (s === 'PERIOD_COMMA') {
    return nf('de-DE').format(n);
  } else {
    return n.toFixed(d);
  }
};

// T2660 (the maintainer, 2026-12-28): a NEW number field groups thousands with a space.
// An existing field keeps its own setting -- the prefill writes it over this.
export const DEFAULT_NUMBER_SEPARATOR = 'SPACE_COMMA';
