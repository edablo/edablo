// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/primarySeed.js
// T2077: the link picker's "+ Add "<typed text>"" row. When a search finds
// nothing, the text the user already typed becomes the new record's PRIMARY
// field, so they do not type the supplier name twice (the maintainer 2026-10-28).
//
// It joins the WEAKEST seed layer (initialValues, T915): a value the caller
// inferred explicitly for the same field wins, and the form's own default and
// its locked/role rules still decide (RecordFormModal gates every seed key on
// `seedable`). The primary is found on the TARGET table's schema, never named
// by the picker, which does not know that table's field titles.
export function withPrimarySeed(initialValues, primarySeed, schemaMap) {
  const text = typeof primarySeed === 'string' ? primarySeed.trim() : '';
  if (!text) return initialValues;
  const pf = Object.values(schemaMap || {}).find(f => f && f.primary === true);
  if (!pf || !pf.title) return initialValues;
  return { [pf.title]: text, ...(initialValues || {}) };
}
