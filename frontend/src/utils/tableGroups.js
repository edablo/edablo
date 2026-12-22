// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/tableGroups.js
// T38-S4: base grouping for the data-source picker. Since S3 the table-list
// endpoints (/api/baserow/tables, /api/raw/tables) tag every table with
// base_id + base_label, because a tenant may own several Baserow bases
// (primary + extras). When a tenant spans >1 base the picker groups tables by
// base; with a single base (the default, e.g. northwind) we return no labels so the
// picker stays flat — byte for byte the pre-multi-base list (SectionNav
// pattern: hide grouping when <=1).

/**
 * Build a { [tableId]: baseLabel } map used to tag picker options with their
 * base group. Returns labels ONLY when the tables span more than one base;
 * with a single base — or untagged legacy rows (no base_id) — it returns an
 * empty object so callers render a flat list. The select primitives (FS,
 * SearchableSelect) only show group headers when at least one option carries a
 * `group`, so an empty map == the flat picker, unchanged.
 *
 * @param {Array<{id:(number|string), base_id?:number, base_label?:string}>} tables
 * @returns {Object<string, string>}
 */
export function baseGroupLabels(tables) {
  const list = Array.isArray(tables) ? tables : [];
  const baseIds = new Set();
  for (const t of list) {
    if (t && t.base_id != null) baseIds.add(t.base_id);
  }
  // <=1 distinct base -> flat picker (no group labels at all).
  if (baseIds.size <= 1) return {};
  const out = {};
  for (const t of list) {
    if (t && t.base_id != null) {
      out[t.id] = t.base_label || `Database ${t.base_id}`;
    }
  }
  return out;
}
