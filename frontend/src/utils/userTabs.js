// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/userTabs.js
// Single source for the filter-strip ORDER vocabulary: the synthetic 'all'
// entry, its position marker, and the one move used by every surface that
// reorders a strip -- the config panel's vertical list and, since T1015, the
// rendered strip itself in Designer.
//
// Single source for prepending the synthetic 'all' filter tab to a widget's
// user-defined filter tabs. The 'all' tab always shows everything (its WHERE is
// hardcoded empty in useUserFilters when activeTabId === 'all'); only its LABEL
// and ICON are designer-customizable, stored on the view's typeConfig as
// `allTab: { label, icon }`. Absent / blank allTab -> fallback label + no icon
// (verbatim legacy behavior). Shared by every filter-tab render site
// (TableToolbar, UserFilterBar, Chart) so they stay byte-identical.

export function withAllTab(userTabs = [], allTab = null, fallbackLabel = 'All') {
  const label = (allTab && typeof allTab.label === 'string' && allTab.label.trim())
    ? allTab.label.trim()
    : fallbackLabel;
  const icon = (allTab && allTab.icon != null) ? allTab.icon : null;
  const rest = Array.isArray(userTabs) ? userTabs : [];
  const allEntry = { id: 'all', label, icon };
  // T132: 'all' may now be an explicit position-marker entry inside userTabs
  // (dragged there by the designer in UserFiltersTab) -- if present, splice the
  // real tab object in at that spot instead of always prepending. Legacy widgets
  // (no marker yet) keep today's behavior: All always first.
  const hasMarker = rest.some((t) => t && t.id === 'all');
  if (!hasMarker) return [allEntry, ...rest];
  return rest.map((t) => (t && t.id === 'all' ? allEntry : t));
}

// The marker convention (T132) had TWO definitions -- this file's withAllTab for
// the runtime strip and UserFiltersTab's own mergedTabs for the editor. T1015
// added a third caller, so it became one function instead: 'all' is materialised
// as a bare position marker only when the config does not carry one yet, which
// is exactly what withAllTab reads back.
export function withAllMarker(userTabs = []) {
  const rest = Array.isArray(userTabs) ? userTabs : [];
  return rest.some((t) => t && t.id === 'all') ? rest : [{ id: 'all' }, ...rest];
}

// Move `activeId` into `overId`'s slot. ALWAYS call this with the FULL config
// list, never with what a bar renders: a strip shows only the entries this user
// may see (hidden + role allowlist -- hooks/useVisibleUserFilters), so a list
// rebuilt from the visible order would drop every hidden or role-scoped entry.
// Because filtering preserves order, "A was left of B" holds identically in both
// lists, and moving inside the full list lands A next to B on screen while the
// invisible entries keep their neighbours.
//
// Returns null for a no-op (unknown id, or dropped on itself) so callers can
// skip the write instead of pushing an identical config through the undo stack.
export function moveById(list, activeId, overId) {
  const arr = Array.isArray(list) ? list : [];
  const from = arr.findIndex((e) => e && e.id === activeId);
  const to   = arr.findIndex((e) => e && e.id === overId);
  if (from === -1 || to === -1 || from === to) return null;
  const next = [...arr];
  next.splice(to, 0, next.splice(from, 1)[0]);
  return next;
}

// Tabs go through the marker first, so dragging 'all' out of position 0 writes
// the marker that pins it there -- the same write the config panel makes.
export function reorderUserTabs(userTabs, activeId, overId) {
  return moveById(withAllMarker(userTabs), activeId, overId);
}
