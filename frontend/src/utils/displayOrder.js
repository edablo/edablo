// SPDX-License-Identifier: AGPL-3.0-or-later
// T1866: the ids of the rows in the order the user SEES them -- sorted, filtered,
// grouped -- independent of group collapse.
//
// Readers: the master-detail shell's auto-select-first, the record view's
// prev/next, and the neighbour prefetch. All three used to read
// `table.getFilteredRowModel()`, which in TanStack is the model BEFORE sorting
// (core -> filtered -> sorted), i.e. Baserow's data order. Measured 2026-10-13 on
// Northwind's "Panel Pracownika" (cards sorted by name A->Z): the page always opened a
// record from the middle of the list instead of the first card on screen.
//
// `rows` = `table.getRowModel().rows` (filtered + sorted). `groupTree` = the tree
// the list renders from, or null when ungrouped; groups reorder rows (empty group
// last, group sort), so with grouping the tree is the truth, not the flat model.
// Collapse is ignored on purpose: a collapsed group still holds its records.
export function displayOrderIds(rows, groupTree) {
  const idOf = (r) => r?.original?.Id ?? r?.original?.id;
  const out = [];
  const walk = (tree) => {
    for (const g of tree) {
      if (Array.isArray(g?.children) && g.children.length) walk(g.children);
      else for (const r of (g?.rows || [])) out.push(idOf(r));
    }
  };
  if (Array.isArray(groupTree) && groupTree.length) walk(groupTree);
  else for (const r of (rows || [])) out.push(idOf(r));
  return out.filter((v) => v != null);
}
