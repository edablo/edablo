// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useTableHierarchy.js -- T2085: a parent/child tree drawn as FULL table rows.
//
// This is the THIRD render-list shape useRenderItems (T1385) was carved out for:
// flat rows, grouped rows, and now rows nested under the row they link to through
// a self-link field (northwind BOM: "Rodzic"). Every row stays a real row -- all its
// columns, inline edit, colour rules, open-record -- and the hierarchy is shown
// in two places that never move a column (the maintainer 2026-10-28: "kolumny muszą stać
// równo"): the chevron in the fixed-width lead column, and the level as an
// indent INSIDE the first data cell only.
//
// The tree model is the Tree widget's own (widgets/Tree/treeModel.js) -- not a
// second implementation. Differences that belong to a TABLE, not to the model:
//   * one parent per row. The model lists a row under EACH of its parents; in a
//     table that would mount the same row twice (duplicate keys, a cell edit
//     painted in two places). The first parent wins.
//   * siblings keep the table's OWN order. `rows` arrives sorted and filtered by
//     TanStack, so the index in it IS the sort -- no second comparator to drift.
//   * nothing may vanish. A row whose parent is filtered out is a root (the
//     model already does that); a row caught in a parent CYCLE is reachable from
//     no root at all and would silently disappear, so it is appended as a root.
//   * a text search opens every branch, so a hit is never hidden under a
//     collapsed parent (the same rule as the Tree widget, T2086).
//
// Open state lives here, per mounted table, all closed on first paint -- the
// same as the Tree widget's "All closed". Not persisted yet (S1).
//
// T2274 (the maintainer 2026-11-23, variant A): a VIEWER filter keeps the FAMILY. A user tab,
// dropdown or search keeps every hit TOGETHER WITH ALL ITS ANCESTORS; an ancestor
// that does not match itself is a muted PATH row (the Tree widget's rule, T1393
// matchingIds: upward only -- a matching parent does not drag in its children).
// Where the rows come from:
//   * a tab / dropdown is a SERVER WHERE, so its dropped ancestors are fetched back
//     by useTreeFamilyRows and arrive marked `__path` (they never count as hits);
//   * a search is CLIENT-side. In tree mode TableGrid takes it away from TanStack and
//     hands it here as `isHit`, because TanStack's filter drops rows BEFORE sorting --
//     the ancestors would be gone and their order with them.
// A developer filter is neither: it still cuts the tree on the server, as before.
import { useMemo, useState, useCallback } from 'react';
import { parentIdsOf, buildTree, flatten } from '../widgets/Tree/treeModel';
import { useTranslation } from 'react-i18next';

// Marker on a row the server sent back only as an ancestor (useTreeFamilyRows).
export const PATH_KEY = '__path';

const idOf = (row) => String(row.original?.Id ?? row.original?.id ?? row.id);

function withStrandedAsRoots(tree) {
  const seen = new Set();
  const walk = (id) => {
    if (seen.has(id)) return;
    seen.add(id);
    (tree.children.get(id) || []).forEach(walk);
  };
  tree.roots.forEach(walk);
  for (const id of tree.byId.keys()) {
    if (!seen.has(id)) { tree.roots.push(id); walk(id); }
  }
  return tree;
}

// The two PURE steps, exported so frontend/scripts/test_table_hierarchy.cjs runs
// the very code the hook runs. `rows` are TanStack rows ({ id, original }).
export function buildTableTree(rows, parentKey) {
  return withStrandedAsRoots(buildTree(rows, idOf, r => parentIdsOf(r.original?.[parentKey]).slice(0, 1)));
}
// T2274: `rows` (table order) cut to the hits and every ancestor of a hit. `isHit`
// = row -> bool, null when every row is a hit (no viewer layer at all: nothing is
// cut and nothing is a path row, the pre-T2274 tree exactly).
// -> { rows: kept rows in table order, path: Set of ids kept only as ancestors, hits }
export function familyRows(rows, parentKey, isHit) {
  if (!isHit) return { rows, path: new Set(), hits: rows.length };
  const byId = new Map(rows.map(r => [idOf(r), r]));
  const kept = new Set(), path = new Set();
  let hits = 0;
  for (const r of rows) {
    if (!isHit(r)) continue;
    hits++;
    const id = idOf(r);
    kept.add(id); path.delete(id);
    const seen = new Set([id]);
    let p = parentIdsOf(r.original?.[parentKey])[0];
    while (p != null && byId.has(p) && !seen.has(p)) {
      seen.add(p);
      if (kept.has(p)) break;            // the rest of this chain is already in
      kept.add(p); path.add(p);
      p = parentIdsOf(byId.get(p).original?.[parentKey])[0];
    }
  }
  for (const id of path) if (isHit(byId.get(id))) path.delete(id);
  return { rows: rows.filter(r => kept.has(idOf(r))), path, hits };
}

// `open` = Set of open ids, or null for "everything open".
// `path` (T2274) = ids drawn as muted path rows.
export function flattenTableTree(tree, rows, open, path = null) {
  const order = new Map(rows.map((r, i) => [idOf(r), i]));
  // T2085 A: the outline number (2, 2.1, 2.1.3) replaces the flat row number in
  // the lead column -- one counter per depth, cut back whenever the walk climbs.
  // Children are listed only under an OPEN parent, and then all of them, so the
  // counters are always complete for every sibling run they number.
  const counters = [];
  return flatten(tree, open, r => order.get(idOf(r)), (a, b) => a - b).map(n => {
    counters.length = n.depth + 1;
    counters[n.depth] = (counters[n.depth] || 0) + 1;
    return {
      type: 'row', row: tree.byId.get(n.id), depth: 0,
      tree: { id: n.id, level: n.depth, hasKids: n.hasChildren, count: n.count, open: open == null || open.has(n.id), outline: counters.join('.'), path: !!path?.has(n.id) },
    };
  });
}

// T2085 (the maintainer 2026-10-29): what the lead column says about a tree row. The
// OUTLINE number (2.1.3) sat beside BOM's own part numbers (1.1.1.2) and the two
// disagree -- so the default is the bare LEVEL digit (1 = root, 2, 3...), which has
// no dot and so cannot pass for a part number (the maintainer). Per view (Hierarchy -> Lead
// column): 'letter' (A, B, C...; past Z: AA, AB...), 'outline', 'none'.
export function treeLeadLabel(node, mode) {
  if (!node) return '';
  if (mode === 'outline') return node.outline;
  if (mode === 'none') return '';
  const l = node.level;
  if (mode === 'letter') return (l >= 26 ? String.fromCharCode(64 + Math.floor(l / 26)) : '') + String.fromCharCode(65 + (l % 26));
  return String(l + 1);
}

// `isHit` (T2274): null = no viewer layer; else row -> bool. `searching` still opens
// every branch, as before.
export default function useTableHierarchy({ on, rows, parentKey, searching, lead = 'level', isHit = null }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [open, setOpen] = useState(() => new Set());

  const fam = useMemo(() => ((on && parentKey && rows) ? familyRows(rows, parentKey, isHit) : null), [on, rows, parentKey, isHit]);
  const tree = useMemo(() => (fam ? buildTableTree(fam.rows, parentKey) : null), [fam, parentKey]);
  const items = useMemo(() => (tree ? flattenTableTree(tree, fam.rows, searching ? null : open, fam.path) : null), [tree, fam, open, searching]);

  const toggle = useCallback((id) => {
    setOpen(prev => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  }, []);
  const expandAll = useCallback(() => { if (tree) setOpen(new Set(tree.children.keys())); }, [tree]);
  const collapseAll = useCallback(() => setOpen(new Set()), []);

  const ctl = useMemo(() => {
    if (!tree) return null;
    const anyCollapsed = !searching && [...tree.children.keys()].some(id => !open.has(id));
    return {
      toggle, lead,
      // T2151: the part of the tree only this client knows, for export_tree.py. A search
      // opens every branch here, so it opens every branch there too.
      openIds: searching ? null : [...open],
      // Same shape TableBody already draws for grouping (T891), so the tree reuses
      // that bar -- expand/collapse all + the counts -- instead of a second one.
      statsRow: {
        anyCollapsed, onExpandAll: expandAll, onCollapseAll: collapseAll,
        // T2274: records = HITS; path rows are structure, not results (the tab counts agree).
        label: `${tc('tree.rootCount', { count: tree.roots.length })} · ${tc('viewState.recordCount', { count: fam.hits })}`,
      },
      // T2274: what the user is LOOKING AT, in table order -- hits and path rows. The
      // grid's other readers of "the visible rows" (navigation, select-all, export
      // order, the empty state) take these instead of TanStack's row model, which in
      // tree mode carries every row. `hitRows` = the path rows left out.
      shownRows: fam.rows,
      hitRows: fam.path.size ? fam.rows.filter(r => !fam.path.has(idOf(r))) : fam.rows,
      family: !!isHit,
    };
  }, [tree, fam, open, searching, toggle, expandAll, collapseAll, lead, isHit, tc]);

  return { items, ctl };
}
