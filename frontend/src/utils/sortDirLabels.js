// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/sortDirLabels.js
// T1093 S1: the ONE vocabulary for "which way does this sort", shared by every
// panel that renders a direction toggle.
//
// GroupingRow.groupDirLabel already claimed to be that one vocabulary ("One
// vocabulary for which way does this sort across every panel") -- but three
// panels kept private copies of its type sets and two more never looked. The
// copies had drifted: GroupSortTabs and GroupPanel both omitted Rollup and
// FormulaDate, so a rollup column's toggle read "A→Z" while the identical
// control one panel over read "1→9". Meanwhile PivotDisplayCfg hardcoded
// "Newest first"/"Oldest first" onto a row axis that is usually text (the maintainer
// 2026-08-21, a pivot grouped by surname promising a chronology), and
// ChartSortCfg said a bare "Ascending"/"Descending".
//
// TWO TYPE VOCABULARIES, BOTH LEGAL. The designer panels read `uidt` as served
// by /api/baserow (PascalCase: 'Number', 'DateTime', 'SingleSelect'). The runtime
// grid panels read TableGrid's `fieldTypes` state (lowercase: 'number', 'date',
// 'singleSelect'). Neither is wrong, so this module does not pick a winner --
// it lowercases before matching and accepts both. That is also why the sets
// below list some members that only one vocabulary can ever produce
// (FormulaNumber has no runtime equivalent; 'datetime' has no uidt spelling):
// a superset costs nothing and a missing member is exactly the drift this
// module exists to end.
//
// SCOPE: labels only. The persisted value stays desc/asc -- nothing here may
// leak into stored config.
//
// NOT IN SCOPE: the *default* direction for a newly added sort row
// (SortPanel's SORT_NUM_TYPES, which makes numbers and dates default to desc).
// That is a different question -- "which way first", not "what to call it" --
// and folding it in here would silently flip the default for rating, currency
// and count columns. Left alone deliberately.

const _norm = (t) => String(t ?? '').toLowerCase();

const _DATE = new Set([
  'date', 'datetime', 'createdtime', 'lastmodifiedtime', 'formuladate',
]);

const _NUM = new Set([
  'number', 'decimal', 'currency', 'percent', 'formulanumber',
  'rating', 'duration', 'autonumber', 'count', 'rollup',
]);

const _BOOL = new Set(['boolean', 'checkbox']);

const _SELECT = new Set(['singleselect', 'multiselect']);

/** Ordering by an aggregated number, whatever the underlying field type is. */
export const NUMERIC_DIR_LABELS = Object.freeze({ asc: '1→9', desc: '9→1' });

const _TEXT_LABELS = Object.freeze({ asc: 'A→Z', desc: 'Z→A' });

/**
 * The pair of direction labels for a field type.
 * @param {string} fieldType uidt ('DateTime') or runtime type ('datetime')
 * @returns {{asc: string, desc: string}} frozen label pair
 */
export function dirLabels(fieldType) {
  const t = _norm(fieldType);
  if (_DATE.has(t)) return Object.freeze({ asc: 'earliest→latest', desc: 'latest→earliest' });
  if (_NUM.has(t)) return NUMERIC_DIR_LABELS;
  if (_BOOL.has(t)) return Object.freeze({ asc: 'no→yes', desc: 'yes→no' });
  // Selects sort by the option's position in the field's own option list, not
  // by the option label -- so A→Z would be a lie for a Low/Medium/High field.
  if (_SELECT.has(t)) return Object.freeze({ asc: 'first→last', desc: 'last→first' });
  // Text, and everything with no better answer: link rows, collaborators and
  // attachments all sort by their joined display labels, so A→Z is honest.
  return _TEXT_LABELS;
}

/**
 * One direction's label.
 * @param {string} fieldType uidt or runtime type
 * @param {boolean} desc true for the descending direction
 * @returns {string}
 */
export function dirLabel(fieldType, desc) {
  const pair = dirLabels(fieldType);
  return desc ? pair.desc : pair.asc;
}
