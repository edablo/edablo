// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/filterSets.js (T2517) -- what "Save these filters as mine" stores.
//
// A set used to hold the active tab's conditions only, so a dropdown pick or the
// filter button on screen was silently missing from it. It now holds:
//   filters    the tab's (or the picked own set's) conditions AND the filter
//              button's AND the quick filters', as one tree;
//   dropdowns  the values of the dropdowns the person sees. They are put back into
//              the dropdowns when the set is picked, not merged into `filters`, so
//              the bar always shows what narrows the rows. A set saved earlier has
//              no `dropdowns` key and leaves the dropdowns alone, as it always did.

const asGroup = (f) => ({ type: 'group', logicalOperator: f.logicalOperator || 'and', conditions: f.conditions });
const has = (f) => Array.isArray(f?.conditions) && f.conditions.length > 0;

/** AND of several filter trees. One alone keeps its shape; none = null. */
export function mergeFilterTrees(...trees) {
  const live = trees.filter(has);
  if (live.length < 2) return live[0] || null;
  return { logicalOperator: 'and', conditions: live.map(asGroup) };
}

/** The `saved` prop of a widget that also has a filter button and quick filters. */
export function withToolbarFilters(saved, userConditions, quickConditions) {
  if (!saved) return saved;
  return { ...saved, currentFilters: mergeFilterTrees(
    saved.currentFilters, userConditions, { logicalOperator: 'and', conditions: quickConditions }) };
}

/** Values of the visible dropdowns, or undefined when there is none. */
export function dropdownSnapshot(dropdowns, values) {
  const out = {};
  for (const d of dropdowns || []) if (values?.[d.id]) out[d.id] = values[d.id];
  return Object.keys(out).length ? out : undefined;
}

/** Dropdown values after picking a set: the set's own, defaults for a dropdown it
 *  does not know, nothing for one that is gone. null = leave them alone. */
export function dropdownsOfSet(set, dropdowns, defaults) {
  if (!set?.dropdowns) return null;
  const out = {};
  for (const d of dropdowns || []) out[d.id] = set.dropdowns[d.id] ?? defaults?.[d.id];
  return out;
}
