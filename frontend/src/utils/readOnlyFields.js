// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/readOnlyFields.js
// T1364 — ONE reading of "this field type cannot be written", mirroring the
// server. Before this file the same knowledge lived in five frontend copies
// that had drifted apart, and the shortest of them (FieldWidget's RO_EDIT)
// is what let a formula field render as an editable input on a tenant.
//
// TWO predicates, deliberately NOT one Set — collapsing them kills inline
// link/unlink in the record-detail field widget:
//
//   COMPUTED_UIDTS      "the server never writes this column."
//                       Byte-mirror of backend READONLY_UIDT
//                       (router_baserow_write.py, two function-local copies at
//                       the T214 split). A write to one of these is silently
//                       DROPPED server-side (`continue`, not a 422) — so an
//                       affordance offered here is never merely optimistic,
//                       it is a promise the server discards without a word.
//
//   NO_INLINE_EDIT_UIDTS  "no inline value-editor belongs on this field."
//                       COMPUTED_UIDTS plus the two link types, which ARE
//                       writable but edit through the record picker
//                       (FieldWidget canEditLink), never through a text box.
//
// Why the uidt list and not a server flag: the schema endpoint ships no
// read_only flag, and it NARROWS a formula's uidt by result type
// (router_baserow_schema.py: formulafield -> FormulaNumber / FormulaDate /
// FormulaBoolean / FormulaButton). Any list that knows only the bare 'Formula'
// therefore misses every real formula column — which was exactly the bug.
// If a flag is ever added to the schema, this file is the one place to switch.

export const COMPUTED_UIDTS = new Set([
  'AutoNumber', 'ID', 'Formula', 'Rollup', 'Lookup', 'Count',
  'FormulaNumber', 'FormulaBoolean', 'FormulaDate',
  'CreatedTime', 'LastModifiedTime', 'UUID', 'Password',
  'CreatedBy', 'LastModifiedBy', 'Button',
]);

export const NO_INLINE_EDIT_UIDTS = new Set([
  ...COMPUTED_UIDTS, 'LinkToAnotherRecord', 'Links',
]);

// T2733: a native Button has no value at all, so a filter or a sort on it is meaningless
// and the server has no column to run it on. Pickers of fields leave it out.
export const holdsData = (f) => f?.uidt !== 'Button';

// The server never writes this column: no editable affordance may be offered,
// and no "editable" flag may be pasted onto it.
export const isComputedUidt = (uidt) => COMPUTED_UIDTS.has(uidt);

// No inline value-editor belongs here (computed, or a link that edits through
// the picker instead).
export const hasNoInlineEditor = (uidt) => NO_INLINE_EDIT_UIDTS.has(uidt);
