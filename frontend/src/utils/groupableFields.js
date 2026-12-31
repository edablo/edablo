// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/groupableFields.js
// T876: the ONE rule for "can this field be grouped on", shared by the designer
// picker (widgetConfig/GroupSortTabs GroupingTab) and both runtime pickers
// (useTableColumns -> table/GroupPanel, ListView). Before T876 the designer kept
// a private UNGROUPABLE blacklist of ~19 uidts while the runtime had no filter at
// all, so an end user could group by a formula column the designer was forbidden
// to pick.
//
// The blacklist was built on a false premise ("types Baserow cannot group on").
// Grouping in this app never touches Baserow's group_by: useTableSortGroup's
// buildGroupTree groups client-side on row.original[dataKey] over rows that were
// already fetched, so a formula / rollup / lookup / count value groups exactly
// like a plain number -- and buildGroupTree's own comparators already special-case
// FormulaNumber / Count / AutoNumber / CreatedTime.
//
// So the rule is now: a field is ungroupable only when there is no value to group
// BY: Password -- its content is never serialised to the client -- and Button
// (T2733), a field without any value, so
// every row would land in the same __empty__ bucket. Everything else is offered
// and the user decides: grouping by ID or UUID yields one row per group, grouping
// by an Attachment buckets rows by their joined file names. Useless-but-honest
// beats hidden-with-no-explanation.
//
// Mirrored server-side by _UNGROUPABLE_MODELS in backend/config_integrity.py
// (Baserow model names, since the resolver reads the DB, not the UI schema).
// backend/scripts/check_groupable_sync.py fails if the two drift. KEEP THE TWO IN
// THE SAME COMMIT: a uidt allowed here but still blacklisted there comes back as a
// type_incompatible tombstone the moment the config is re-validated.

/** uidts with no groupable value at all. Keep this set as small as it is true. */
export const UNGROUPABLE_UIDTS = new Set(['Password', 'Button']);

/**
 * @param {string} uidt field type as served by /api/baserow (NocoDB-compatible)
 * @returns {boolean} whether the field may be offered in a group-by picker
 */
export function isGroupableUidt(uidt) {
  return !UNGROUPABLE_UIDTS.has(uidt || '');
}

/**
 * Filter a column list ({ id, uidt, ... }) down to the groupable ones. Used by
 * the runtime pickers, which work on visible columns.
 * @param {Array<{uidt?: string}>} cols
 */
export function groupableCols(cols) {
  return (Array.isArray(cols) ? cols : []).filter(c => isGroupableUidt(c?.uidt));
}
