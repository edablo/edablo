// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/levelsChain.js
// T17 S4/S5 -- pure helpers for the List "Levels" (tree) mode, shared by the
// config builder (ListLevelsCfg: picker filtering, cascade-truncate, add cap)
// and the renderer (LevelsTree / ListView: is-levels-on, child counts,
// hide-empty-branches). Deliberately DEPENDENCY-FREE (no React, no imports) so
// frontend/scripts/test_levels_chain.cjs can extract the source text and run it
// headless -- the same trick test_color_rule_groups.cjs uses on tableHelpers.
//
// Model (DESIGN_list_levels.md S2):
//   levels = { enabled, maxDepth, hideEmptyBranches, chain: [...] }
//   chain[i] = { linkFieldId: "field_XXXX", tableId: <descent target>, card: {},
//                filter: <serialized filter tree|null>,    // T1114
//                recordLayoutId: <layout of the DESCENT TARGET|null> }   // T1579
//   Level 0 = the list's own table (root card config; NOT in chain).

// Levels mode is live only with a non-empty chain -- an enabled-but-empty
// config still renders the ordinary flat list (never a broken tree).
export function levelsActive(levels) {
  return !!(levels && levels.enabled === true && Array.isArray(levels.chain) && levels.chain.length > 0);
}

// Parent table of chain level i = root for the first step, else the previous
// level's descent target.
export function parentTableOf(chain, i, rootTableId) {
  if (i === 0) return rootTableId ?? null;
  const prev = chain[i - 1];
  return (prev && prev.tableId != null) ? prev.tableId : null;
}

// The table we descended FROM to reach level i's parent (used to hide the
// immediate back-link in the picker). Undefined for the root step.
export function prevTableOf(chain, i, rootTableId) {
  if (i === 0) return null;
  if (i === 1) return rootTableId ?? null;
  const pp = chain[i - 2];
  return (pp && pp.tableId != null) ? pp.tableId : null;
}

// Link fields of the parent table that may be used to descend one level:
// link_row fields only, minus the one pointing straight back at the table we
// just came from (prevTableId) -- the immediate U-turn (D-D anti-loop). The
// currently saved selection is NEVER filtered out, so an existing config keeps
// rendering even if the schema changed under it.
export function pickerLinkFields(fields, prevTableId, selectedFieldId) {
  return (Array.isArray(fields) ? fields : []).filter((f) =>
    f && f.uidt === 'LinkToAnotherRecord' && f.link_row_table_id != null &&
    (f.link_row_table_id !== prevTableId || f.id === selectedFieldId));
}

// Result of picking `fieldId` (target `targetTableId`) at level i. Levels BELOW
// i descend from the OLD target table, so changing the target -- or clearing the
// field -- orphans them: the tail is truncated. Same target = the level's card
// config survives and the tail is kept.
export function chainAfterLinkChange(chain, i, fieldId, targetTableId) {
  const src = Array.isArray(chain) ? chain : [];
  const old = src[i] || {};
  const nextTid = fieldId ? (targetTableId ?? null) : null;
  const sameTarget = !!fieldId && old.tableId === nextTid && nextTid != null;
  // T1114: the level's filter is compiled against its DESCENT TARGET, so it
  // survives exactly as long as the card does -- same target, same table to
  // filter. A new target makes the tree conditions reference fields of a table
  // that is no longer there, which the backend answers with a 400; the pivot
  // and chart pickers drop their trees on the same reasoning.
  // T1579: the level's record layout is keyed by the DESCENT TARGET exactly like
  // its card and its filter, so it lives and dies with them. A new target makes
  // the stored layoutId name a layout of a table that is no longer under this
  // node -- which is precisely the "open a child in someone else's layout"
  // mistake this level exists to prevent, so it must not survive the change.
  const level = {
    linkFieldId: fieldId || null,
    tableId: nextTid,
    card: sameTarget ? (old.card || {}) : {},
    filter: sameTarget ? (old.filter ?? null) : null,
    recordLayoutId: sameTarget ? (old.recordLayoutId ?? null) : null,
  };
  const head = src.slice(0, i).concat([level]);
  return sameTarget ? head.concat(src.slice(i + 1)) : head;
}

// T1114 -- does this descent step carry conditions on its target table?
// The one place that question is answered, because it drives THREE behaviours
// that must agree: the request carries the tree, the count badge goes silent,
// and hideEmptyBranches stops dropping nodes at this level.
export function descentFilterActive(descent) {
  const f = descent && descent.filter;
  if (!f) return false;
  if (typeof f === 'string') return f.trim() !== '';
  return Array.isArray(f.conditions) && f.conditions.length > 0;
}

// A level may be appended only when the tail is fully resolved (its descent
// target is known) and the chain is below the depth cap: chain.length <= maxDepth - 1.
export function canAddLevel(chain, rootTableId, maxDepth = 5) {
  const src = Array.isArray(chain) ? chain : [];
  const cap = Math.max(1, maxDepth || 5);
  const tailReady = src.length === 0 ? !!rootTableId : !!src[src.length - 1]?.tableId;
  return tailReady && src.length < cap - 1;
}

// S4 -- child count WITHOUT a request. Rows are title-keyed and a link_row cell
// is an array of {id,value}, so the parent's own link value already carries its
// children. Returns null = UNKNOWN (field gated out of the payload, schema not
// loaded yet, or an unexpected shape) -> callers show a chevron with no badge
// and never hide the node (fail-open).
//
// T1114 -- this is exactly why a filtered level reports UNKNOWN rather than a
// number. The count comes from the parent's link cell, which holds ids and
// labels and nothing else, so it CANNOT know whether a child passes conditions
// on the target table; the filter is resolved server-side, on expand. A badge
// reading 5 above a node that opens to 2 is the "footer drifting from its
// matrix" failure in tree form, and hideEmptyBranches would keep a node whose
// children all fail and render it empty. Unknown is the honest answer, and the
// two fail-open behaviours it already triggers are the correct ones.
export function childCountOf(row, schemaMap, linkFieldId, descent = null) {
  if (descent && descentFilterActive(descent)) return null;
  if (!row || !linkFieldId) return null;
  const f = schemaMap ? schemaMap[linkFieldId] : null;
  const key = f && f.title ? f.title : null;
  if (!key || !(key in row)) return null;
  const v = row[key];
  if (v == null || v === '') return 0;
  if (Array.isArray(v)) return v.length;
  return null;
}

// T1131 -- WHAT this level descends into, in words. The renderer already holds
// the answer: a node's schemaMap is keyed by field id and the descent is
// chain[d].linkFieldId, so the link field's own title names the level with no
// extra request and no new key in the levels model.
//
// The link FIELD title, not the target TABLE name, and that is a decision, not
// a shortcut: the same table can be reached by two different link fields from
// the same parent, where the table name is ambiguous and the field name is
// exactly the disambiguator ("Related BOM item" says which relation was
// descended, "BOM" does not). The table name would also mean pulling table
// schemas into the renderer -- a request per widget for a caption.
//
// T264 display label wins when the owner renamed the field globally, so the
// caption says what the same field is called everywhere else in the panel.
// Returns null = UNKNOWN (schema not loaded yet, field gated out, no title) ->
// callers fall back to generic wording and never invent a name.
export function levelLabelOf(schemaMap, linkFieldId) {
  if (!schemaMap || !linkFieldId) return null;
  const f = schemaMap[linkFieldId];
  if (!f) return null;
  const label = f.displayLabel || f.title;
  return (typeof label === 'string' && label.trim()) ? label : null;
}

// T1579 -- WHICH record layout opens a node at `depth`, and the answer for the
// whole tree in one place.
//
// The question this file exists to answer once: a node at depth d>=1 belongs to
// chain[d-1].tableId, so the layout that serves it is chain[d-1].recordLayoutId
// -- read off the SAME shelf as its card and its filter, with no resolving "by
// tableId" anywhere in the host. Depth 0 is the widget's own table and its own
// `recordLayoutId`, which the caller passes as `rootLayoutId`.
//
// Returns null = NO LAYOUT PICKED for this level, and the caller must then offer
// NO AFFORDANCE (T1464's contract, one level further down). Null is never a
// licence to fall back to something plausible: the root layout belongs to the
// root table, and the table pin is deliberately last in "explicit > widget >
// pin" (RecordHostStack) precisely so it cannot answer a question a designer was
// never asked. Both fallbacks would open a child record in a foreign layout,
// which is the mistake ListView's own comment has been warning about since T17.
export function levelLayoutOf(chain, depth, rootLayoutId = null) {
  if (!(depth > 0)) return rootLayoutId ?? null;
  const src = Array.isArray(chain) ? chain : [];
  const lvl = src[depth - 1];
  return (lvl && lvl.recordLayoutId) ? lvl.recordLayoutId : null;
}

// hideEmptyBranches (S4): suppress a node that COULD have children but has none.
// Leaves (no descent configured at this depth) are always kept -- otherwise the
// deepest level would vanish entirely. Unknown count (null) = keep.
export function nodeHidden(count, canExpand, hideEmptyBranches) {
  return !!(hideEmptyBranches && canExpand && count === 0);
}
