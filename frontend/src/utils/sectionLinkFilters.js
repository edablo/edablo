// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/sectionLinkFilters.js
// T2168: which of a section's filters reach a given widget.
//
// D1 (T1142) stays the rule: tabs and dropdowns of a section filter the widgets
// that read `header.filterTableId`. ONE exception, the maintainer 2026-11-10: a dropdown
// on a LINK field (to table P) also filters a widget on ANOTHER table, through
// that table's own link field to the same P. Which field that is was decided at
// design time and stored on the dropdown:
//
//   userDropdowns[i].alsoTables = [{ table: '123', fieldId: 'field_9' }, ...]
//
// `fieldId: null` = the designer switched that table off. A table with no entry
// is not filtered. The key is `table`, not `tableId`, on purpose: the server
// counts every `tableId` in a page config as a table the page leads to
// (table_reach), and a mapping must not open a table to a role by itself.
//
// Pure functions, no imports: the cascade (InterfaceCanvas), the setup panel and
// the node test all read the same answer from here.

const LINK_UIDT = 'LinkToAnotherRecord';

/** A plain dropdown on a link field -- the only kind that may reach other tables. */
export function isLinkDropdown(dd) {
  return !!dd && dd.fieldUidt === LINK_UIDT && !!dd.fieldId
    && !dd.rangeEndFieldId && !Array.isArray(dd.choices);
}

/** The stored entry for `tableId` on a dropdown, or null. */
export function alsoEntry(dd, tableId) {
  const list = Array.isArray(dd?.alsoTables) ? dd.alsoTables : [];
  return list.find((e) => e && String(e.table) === String(tableId)) ?? null;
}

/** The link field of `tableId` this dropdown filters by, or null (not filtered). */
export function alsoFieldFor(dd, tableId) {
  if (!isLinkDropdown(dd)) return null;
  const e = alsoEntry(dd, tableId);
  return e && e.fieldId ? String(e.fieldId) : null;
}

/** `alsoTables` with the entry for `tableId` set to `fieldId` (null = switched off). */
export function withAlsoField(dd, tableId, fieldId) {
  const rest = (Array.isArray(dd?.alsoTables) ? dd.alsoTables : [])
    .filter((e) => e && String(e.table) !== String(tableId));
  return [...rest, { table: String(tableId), fieldId: fieldId || null }];
}

/**
 * What the section's filters mean for ONE widget.
 *   conditions -- FilterControl conditions to AND into the widget (may be empty)
 *   uncovered  -- labels of ACTIVE link dropdowns that do not reach this widget
 *                 (drives the "outside the section filter" marker)
 * `result` = what SectionHeader reported: { tabFilters, conditions }.
 */
export function sectionFiltersForTable(header, result, widgetTableId) {
  const none = { conditions: [], uncovered: [] };
  const src = header?.filterTableId;
  if (!header || src == null || src === '') return none;
  if (widgetTableId == null || widgetTableId === '') return none;
  const drops = Array.isArray(result?.conditions) ? result.conditions : [];
  if (String(widgetTableId) === String(src)) {
    const out = [];
    const tf = result?.tabFilters;
    if (tf && Array.isArray(tf.conditions) && tf.conditions.length) {
      // The TAB enters as a group: it may be OR-ed inside, and splicing its
      // conditions into this AND list would quietly widen it.
      out.push({ type: 'group', logicalOperator: tf.logicalOperator || 'and', conditions: tf.conditions });
    }
    out.push(...drops);
    return { conditions: out, uncovered: [] };
  }
  // Another table: only link dropdowns, each re-pointed at this table's field.
  const defs = Array.isArray(header.userDropdowns) ? header.userDropdowns : [];
  const conditions = [];
  const uncovered = [];
  drops.forEach((cond) => {
    if (!cond || cond.type === 'group') return;
    const dd = defs.find((d) => d && String(d.id) === String(cond.id));
    if (!isLinkDropdown(dd)) return;
    const fieldId = alsoFieldFor(dd, widgetTableId);
    if (fieldId) conditions.push({ ...cond, field: fieldId });
    else uncovered.push(dd.label || 'filter');
  });
  return { conditions, uncovered };
}

/**
 * Setup panel: the state of one section table against one link dropdown.
 * `linkFields` = that table's link fields pointing at the dropdown's table P
 * ([{ id, title }]). Returns { state, fieldId } with state one of
 *   'filtered' | 'off' | 'choose' | 'none'.
 */
export function alsoTableState(dd, tableId, linkFields) {
  const fields = Array.isArray(linkFields) ? linkFields : [];
  if (!fields.length) return { state: 'none', fieldId: null };
  const e = alsoEntry(dd, tableId);
  if (e && e.fieldId && fields.some((f) => String(f.id) === String(e.fieldId))) {
    return { state: 'filtered', fieldId: String(e.fieldId) };
  }
  if (e && !e.fieldId) return { state: 'off', fieldId: null };
  return { state: 'choose', fieldId: null };
}

/**
 * Setup panel: the entries to write so every table with exactly ONE candidate
 * field is mapped without a click. Never touches a table that already has an
 * entry (a picked field or an explicit off). Returns the new list, or null when
 * nothing changes. `candidates` = { [tableId]: [{ id, title }] }.
 */
export function autoAlsoTables(dd, candidates) {
  let next = null;
  Object.keys(candidates || {}).forEach((tid) => {
    const fields = candidates[tid] || [];
    if (fields.length !== 1 || alsoEntry({ alsoTables: next ?? dd?.alsoTables }, tid)) return;
    next = withAlsoField({ alsoTables: next ?? dd?.alsoTables }, tid, String(fields[0].id));
  });
  return next;
}
