// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/timelineHierarchy.js
// T1541: parent/child task hierarchy, and the row layout it has to interleave
// with swimlanes.
//
// SCOPE IS NARROWER THAN THE TICKET TITLE, deliberately. The maintainer's decision
// (2026-09-08) is "build the hierarchy, do NOT build the critical path" -- the
// latter sits on T1316's "not done" list as a DECISION, not an oversight, so it
// must not come back as a finding in the next audit.
//
// REUSE, NOT A SECOND IMPLEMENTATION: the forest, the cycle guard, the
// "filtered-out parent makes its children roots rather than orphans" rule and
// the depth-first flatten with collapse state all already exist in
// Tree/treeModel.js, which is dependency-free and already imported from outside
// widgets/Tree (navConfig, SiblingSortCfg). Writing a second hierarchy builder
// for the same self-link shape is the duplication the project's first rule
// forbids.
//
// WHAT THIS DOES NOT DO, so nobody reads the absence as a bug:
//   * A parent with NO start date is not drawn. It has no bar -- it is in the
//     unscheduled panel, exactly as before this ticket -- and treeModel already
//     promotes its children to roots, so they stay visible instead of vanishing
//     with it. Synthesising a bar for a dateless parent would be inventing a task
//     that has no dates in the data, which is a product decision nobody made.
//   * No critical path. See above.
import { parentIdsOf, buildTree, flatten } from '../Tree/treeModel';
import { collatorCompare } from '../../utils/sortingFns';

/** Collapse-state key for a TASK, kept apart from the swimlane keys that share
 *  the same Set: a group whose value happened to equal a row id would otherwise
 *  collapse a task, and the two are indistinguishable once they are strings. */
export const taskKey = (id) => 'task:' + String(id);

/**
 * Is this task's subtree open?
 * The persisted Set holds the EXCEPTIONS to the configured default, not the
 * closed set: with "start folded" on, membership means OPEN; with it off,
 * membership means CLOSED. One Set either way, so the existing per-widget
 * persistence and its toggle keep working untouched, and flipping the setting
 * does not strand a stored state that now means its opposite.
 */
export function isOpen(collapsed, id, defaultCollapsed = false) {
  const inSet = collapsed.has(taskKey(id));
  return defaultCollapsed ? inSet : !inSet;
}

const idOf = (row) => String(row?.Id ?? row?.id);

/**
 * Order bars parent-first, depth-annotated, with collapsed subtrees dropped.
 * Returns the bars unchanged (same objects, plus `depth`/`hasChildren`/`count`)
 * when there is no parent field -- the un-configured widget keeps its old path.
 */
/**
 * Replace a parent's dates with the span of its subtasks.
 * ⚠ MUST RUN BEFORE THE GEOMETRY. The widget turns start/end into pixels in its
 * `laid` memo; rewriting the dates after that point changes numbers nothing reads
 * again, and the parent bar stays exactly as wide as its own day -- which is what
 * shipped the first time and is invisible in any test that does not measure the
 * rendered bar. Ordering is the opposite: it needs the collapse state and so runs
 * later. The two halves of "bracket mode" therefore live at different points in
 * the pipeline, on purpose.
 */
export function applyBracketSpans(bars, parentTitle) {
  if (!parentTitle || !bars.length) return bars;
  const rows = bars.map((b) => b.row);
  const tree = buildTree(rows, idOf, (r) => parentIdsOf(r[parentTitle]));
  const barById = new Map(bars.map((b) => [idOf(b.row), b]));
  return withBracketSpans(
    bars.map((b) => ({ ...b, hasChildren: (tree.children.get(idOf(b.row)) || []).length > 0 })),
    tree, barById);
}

export function orderByHierarchy(bars, parentTitle, collapsed, { defaultCollapsed = false } = {}) {
  if (!parentTitle || !bars.length) return bars.map((b) => ({ ...b, depth: 0, hasChildren: false, count: 0 }));
  const rows = bars.map((b) => b.row);
  const tree = buildTree(rows, idOf, (r) => parentIdsOf(r[parentTitle]));
  // treeModel.flatten asks `expanded.has(id)`; our Set stores what is CLOSED.
  // A duck-typed object inverts it without materialising the complement, which
  // would have to be rebuilt on every render just to be read once per row.
  const expanded = { has: (id) => isOpen(collapsed, id, defaultCollapsed) };
  const barById = new Map(bars.map((b) => [idOf(b.row), b]));
  const out = [];
  for (const n of flatten(tree, expanded, null, collatorCompare)) {
    const b = barById.get(n.id);
    if (b) out.push({ ...b, depth: n.depth, hasChildren: n.hasChildren, count: n.count });
  }
  // A row can be absent from `out` for two very different reasons: it sits in a
  // COLLAPSED subtree (correct -- the reader folded it away), or it is trapped in
  // a parent CYCLE and is reachable from no root at all. treeModel builds roots
  // from rows whose parent is outside the set, so a 1<->2 loop produces NO roots
  // and both rows disappear. On a Tree that is a missing branch; on a schedule it
  // is a task silently absent from the plan, which is the worse failure. Anything
  // unreachable is appended flat, so bad data costs the NESTING, never the bar.
  const reachable = new Set();
  const walk = (ids, path) => {
    for (const id of ids) {
      if (path.has(id)) continue;
      reachable.add(id);
      path.add(id); walk(tree.children.get(id) || [], path); path.delete(id);
    }
  };
  walk(tree.roots, new Set());
  for (const b of bars) {
    const id = idOf(b.row);
    if (!reachable.has(id)) out.push({ ...b, depth: 0, hasChildren: false, count: 0, orphanedByCycle: true });
  }
  return out;
}

/**
 * Bracket mode: a parent's bar spans its descendants instead of showing its own
 * dates. `bad` is cleared on a spanned bar -- an end-before-start warning belongs
 * to the row's OWN dates and would be a lie about a computed span.
 */
function withBracketSpans(ordered, tree, barById) {
  const spanOf = (id, seen) => {
    if (seen.has(id)) return null;
    seen.add(id);
    const self = barById.get(id);
    let lo = self ? self.start : null;
    let hi = self ? (self.end || self.start) : null;
    for (const kid of tree.children.get(id) || []) {
      const s = spanOf(kid, seen);
      if (!s) continue;
      if (!lo || s.lo < lo) lo = s.lo;
      if (!hi || s.hi > hi) hi = s.hi;
    }
    return lo ? { lo, hi } : null;
  };
  return ordered.map((b) => {
    if (!b.hasChildren) return b;
    const s = spanOf(idOf(b.row), new Set());
    return s ? { ...b, start: s.lo, end: s.hi, bracket: true, bad: false } : b;
  });
}

/**
 * The rendered row list: swimlane headers + bars, with hierarchy applied INSIDE
 * each lane. Lanes come first because a swimlane is a property of the row, not
 * of its place in the tree -- a subtask in another lane belongs to that lane,
 * and nesting it under a parent it cannot sit next to would move it.
 */
export function buildRenderRows({ laid, collapsed, rowPx, headerPx, group, hierarchy }) {
  const order = (list) => (hierarchy
    ? orderByHierarchy(list, hierarchy.parentTitle, collapsed, { defaultCollapsed: hierarchy.defaultCollapsed })
    : list.map((b) => ({ ...b, depth: 0, hasChildren: false, count: 0 })));

  if (!group) {
    const rows = order(laid);
    return { renderRows: rows.map((b, i) => ({ kind: 'bar', b, top: i * rowPx })), plotPx: rows.length * rowPx };
  }

  const byKey = new Map();
  for (const b of laid) {
    const k = group.keyOf(b.row);
    if (!byKey.has(k)) byKey.set(k, []);
    byKey.get(k).push(b);
  }
  // Order: SingleSelect follows the field's option order; anything else is
  // alphabetical. The "No group" lane always goes last.
  const gf = group.field;
  const hasNoGroup = byKey.has('');
  let keys = [...byKey.keys()].filter((k) => k !== '');
  if (gf?.uidt === 'SingleSelect' && Array.isArray(gf.options)) {
    const pos = new Map(gf.options.map((o, i) => [String(o?.title ?? ''), i]));
    keys.sort((a, b) => ((pos.get(a) ?? 1e9) - (pos.get(b) ?? 1e9)) || collatorCompare(a, b));
  } else {
    keys.sort((a, b) => collatorCompare(a, b));
  }
  if (hasNoGroup) keys.push('');

  const out = [];
  let top = 0;
  for (const k of keys) {
    const gkey = k === '' ? group.noGroupKey : k;
    const laneBars = byKey.get(k);
    const isCollapsed = collapsed.has(gkey);
    out.push({ kind: 'header', gkey, label: k === '' ? group.noGroupLabel : k, count: laneBars.length, isCollapsed, top });
    top += headerPx;
    if (!isCollapsed) {
      for (const b of order(laneBars)) { out.push({ kind: 'bar', b, top }); top += rowPx; }
    }
  }
  return { renderRows: out, plotPx: top };
}
