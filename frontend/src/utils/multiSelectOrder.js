// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/multiSelectOrder.js
// T2036 follow-up: a multiple-select cell keeps its values in the order the user
// CLICKED them, so "Bez laktozy, Bez kolendry" and "Bez kolendry, Bez laktozy" are
// the same set stored two ways. Grouping by that field turned them into two groups
// (the maintainer, 2026-10-24, kitchen view of orders). Groups must be built from the SET,
// in the order the field's options are defined -- the order the designer wrote
// them, which is also the order the picker lists them in.
//
// `values`  the cell value: an array of {value|title, ...} objects or strings.
// `options` the schema's option list [{title, ...}] in definition order (may be
//           missing -- then values are sorted alphabetically, still a stable set key).
// Returns a NEW array; anything that is not an array comes back untouched.

const _label = (x) => (x && typeof x === 'object') ? String(x.value ?? x.title ?? '') : String(x ?? '');

export function sortByOptionOrder(values, options) {
  if (!Array.isArray(values) || values.length < 2) return values;
  const rank = new Map();
  (Array.isArray(options) ? options : []).forEach((o, i) => {
    const t = _label(o);
    if (t && !rank.has(t)) rank.set(t, i);
  });
  const big = Number.MAX_SAFE_INTEGER;
  return [...values].sort((a, b) => {
    const la = _label(a), lb = _label(b);
    const ra = rank.has(la) ? rank.get(la) : big;
    const rb = rank.has(lb) ? rank.get(lb) : big;
    if (ra !== rb) return ra - rb;
    return la < lb ? -1 : la > lb ? 1 : 0;
  });
}
