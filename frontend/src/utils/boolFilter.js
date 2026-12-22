// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/boolFilter.js
// T1943: ONE answer to "is this user-filter dropdown a yes/no field, and what
// yes/no state does it hold" -- read by the runtime bar (UserDropdownBar) and by
// the designer's default-value editor (UserFiltersTab), so the two can never
// disagree about the same dropdown.

/**
 * A Checkbox or a FormulaBoolean by its STORED type -- or, for a dropdown saved
 * as a plain "Lookup", by the field's CURRENT schema type. router_baserow_schema
 * reports a lookup whose array element is boolean as FormulaBoolean, but a
 * dropdown created before that (BiR, field_9335) still carries "Lookup" and got
 * the text-lookup operators. `liveBool` = the set of field ids the schema calls
 * boolean (or null while it is unknown).
 */
export const isBoolDrop = (drop, liveBool) =>
  drop?.fieldUidt === 'Checkbox' || drop?.fieldUidt === 'FormulaBoolean' || !!liveBool?.has(drop?.fieldId);

/** Field ids a schema list reports as boolean. */
export const boolFieldIds = (fields) =>
  new Set((fields ?? []).filter(f => f?.uidt === 'FormulaBoolean').map(f => f.id));

/**
 * The yes/no state of a stored {condition, value}: the `boolean` operator's own
 * 'true'/'false', or the lookup-era has_value_equal / has_not_value_equal with
 * 'true' that the BiR filter was saved with -- so existing settings keep their
 * meaning. '' = any.
 */
export const boolStateOf = (cur) => {
  const v = String(cur?.value ?? '').toLowerCase();
  if (v !== 'true' && v !== 'false') return '';
  if (/^has_not_/.test(cur?.condition || '')) return v === 'true' ? 'false' : 'true';
  return v;
};
