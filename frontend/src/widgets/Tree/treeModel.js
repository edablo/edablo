// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Tree/treeModel.js -- T1308: pure helpers for the Tree widget.
// DEPENDENCY-FREE (no React, no imports) so frontend/scripts/test_tree_model.cjs
// can extract the source text and run it headless (the levelsChain trick).

// Parent id(s) of a row from a self-link value: [{id, value}] | [id] | null.
export function parentIdsOf(v) {
  if (v == null || v === '') return [];
  const arr = Array.isArray(v) ? v : [v];
  return arr.map(x => (x && typeof x === 'object') ? x.id : x).filter(x => x != null).map(String);
}

// Build the forest: roots = rows whose parent is empty OR points outside the
// row set (a filtered-out parent makes its children roots, not orphans that
// vanish). A row on several parents appears under each. A cycle is broken by
// never descending into an ancestor already on the path.
export function buildTree(rows, idOf, parentsOf) {
  const byId = new Map(rows.map(r => [String(idOf(r)), r]));
  const children = new Map();
  const roots = [];
  for (const r of rows) {
    const id = String(idOf(r));
    const parents = parentsOf(r).filter(p => byId.has(p) && p !== id);
    if (!parents.length) { roots.push(id); continue; }
    for (const p of parents) { if (!children.has(p)) children.set(p, []); children.get(p).push(id); }
  }
  return { byId, children, roots };
}

// Depth-first flatten with expansion state -> [{id, depth, hasChildren, count}].
// `expanded` is a Set of ids (or `null` for "everything open"). Siblings are
// ordered by `sortKey` through `compare` -- the widget hands in the shared
// collator (utils/sortingFns.collatorCompare); this file stays import-free.
export function flatten(tree, expanded, sortKey = null, compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0)) {
  const out = [];
  const sorter = sortKey ? (a, b) => compare(sortKey(tree.byId.get(a)), sortKey(tree.byId.get(b))) : null;
  const walk = (ids, depth, path) => {
    const list = sorter ? [...ids].sort(sorter) : ids;
    for (const id of list) {
      if (path.has(id)) continue;   // cycle guard
      const kids = tree.children.get(id) || [];
      const count = descendantCount(tree, id, new Set(path));
      out.push({ id, depth, hasChildren: kids.length > 0, count });
      if (kids.length && (expanded == null || expanded.has(id))) { path.add(id); walk(kids, depth + 1, path); path.delete(id); }
    }
  };
  walk(tree.roots, 0, new Set());
  return out;
}

export function descendantCount(tree, id, path = new Set()) {
  const kids = tree.children.get(id) || [];
  let n = 0;
  for (const k of kids) { if (path.has(k)) continue; path.add(k); n += 1 + descendantCount(tree, k, path); path.delete(k); }
  return n;
}

// Ids whose subtree contains a row matching `pred` (for a search box: keep
// the matches and every ancestor so the path to a hit stays visible).
export function matchingIds(tree, pred) {
  const keep = new Set();
  const walk = (id, path) => {
    const kids = tree.children.get(id) || [];
    let any = pred(tree.byId.get(id));
    for (const k of kids) { if (path.has(k)) continue; path.add(k); if (walk(k, path)) any = true; path.delete(k); }
    if (any) keep.add(id);
    return any;
  };
  tree.roots.forEach(r => walk(r, new Set([r])));
  return keep;
}

// T2121 (decision 2026-10-31): the row's card. null = no card configured, the
// renderer then uses the legacy labelFieldId/extraFieldId pair (T1381 fallback).
// A card's TITLE falls back slot1FieldId -> legacy labelFieldId -> the table's
// primary field: before this a card set through slot2Fields or a photo alone left
// every row without a title, while the same tree with no card showed the primary.
export function treeCard({ photoFieldId, photoSide, slot1FieldId, slot2Fields, labelFieldId, primaryFieldId }) {
  const extras = Array.isArray(slot2Fields) ? slot2Fields.filter(x => x?.fieldId) : [];
  if (!photoFieldId && !slot1FieldId && !extras.length) return null;
  return { photoFieldId, photoSide, slot1FieldId: slot1FieldId || labelFieldId || primaryFieldId || '', slot2Fields: extras };
}

// T2494: the search looks at every value the row SHOWS. Before this it read only
// the legacy label/extra pair, so a tree whose card shows the Name answered
// "Nothing matches" to a name standing on the screen. `titles` = the shown fields.
export function rowHasText(row, needle, titles, textOf) {
  const s = String(needle ?? '').trim().toLowerCase();
  return !!s && titles.some(k => k && String(textOf(row[k]) ?? '').toLowerCase().includes(s));
}
// The titles of the fields a row shows: the card's slots, else the legacy pair.
export function shownTitles(card, schemaMap, labelF, extraF) {
  return [labelF, extraF, schemaMap[card?.slot1FieldId], ...(card?.slot2Fields || []).map(x => schemaMap[x.fieldId])].map(f => f?.title).filter(Boolean);
}
