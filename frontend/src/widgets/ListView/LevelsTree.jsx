// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ListView/LevelsTree.jsx
// T17 S3/S4 — List "Levels" tree renderer. When view.typeConfig.levels.enabled,
// ListView renders THIS instead of its flat virtualized stack (flat path stays
// byte-identical). Root rows — already filtered/sorted/searched by ListView's
// pipeline — become collapsible nodes; expanding a node lazily fetches its
// linked children via the S1 endpoint (getLinkChildren -> get_table_data shape,
// {list:[]}, title-keyed) and renders them as indented MiniatureCards per
// chain[i].card, recursively down to maxDepth. Child-table schemas are fetched
// once per tableId (getBrFields) and cached, since link-children returns rows
// only (no columns). Expansions persist per-user in localStorage. Photos are
// <img loading=lazy> via MiniatureCard (lesson 191f8ed). No virtualization
// (S0 decision D-B): only expanded nodes are in the DOM — known limitation.
//
// Descent indexing: a node at depth d descends via chain[d] — a link field on
// the node's OWN table whose target (chain[d].tableId) children render with
// chain[d].card. Node's own table/card: depth 0 = root table + root card;
// depth d>=1 = chain[d-1].tableId + chain[d-1].card. Expandable iff chain[d]
// exists AND d < maxDepth. Path-keys are row-id chains from root (D-C) so the
// persisted expansion set is stable across renders and refetches.
//
// S4 polish:
//   - CLICK = open the record. Depth 0 delegates to ListView's own card-click
//     contract (master-detail onRecordSelect / edablo:open-record WITH the root
//     prev-next row ids); deeper nodes open their own table's record (no nav
//     ids — a child list is a link value, not a view row model) IN THE LAYOUT
//     PICKED FOR THEIR LEVEL (T1579). Whether a node opens at all is asked per
//     NODE, from the chain this tree already holds — each level is a different
//     table with its own layout, and a level with none offers no affordance
//     rather than a click that lands on a designer's modal.
//   - COUNT badge per expandable node, derived from the node's OWN link value
//     (childCountOf) — zero extra requests, works before the first expand.
//     Unknown (gated/odd shape) = no badge, chevron still offered (fail-open).
//   - hideEmptyBranches: an expandable node with a known count of 0 is dropped
//     from the tree entirely; leaves (deepest level) are always kept.

import { useState, useEffect, useRef, useCallback, memo } from 'react';
import { ChevronRight, Loader2 } from 'lucide-react';
import MiniatureCard from '../../components/MiniatureCard';
import { getLinkChildren, getLinkChildrenCounts, getBrFields } from '../../api/baserow';
import { getFieldMeta } from '../../api/builder';
import { readJSON, writeJSON } from '../../utils/storage';
import { applyFieldMeta } from '../../utils/fieldMeta';   // T981: single field_meta enrichment
import { childCountOf, nodeHidden, levelLabelOf, descentFilterActive, levelLayoutOf } from '../../utils/levelsChain';
import { cardDefOf } from '../../utils/printState';   // T1487: was a local twin
import { toWhereString } from '../../components/FilterControl/utils';
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

const INDENT_PX = 18;

// T1114: a level's filter is stored as the FilterControl tree and travels as
// the serialized string every other filter uses -- one serializer, so the tree
// a designer builds here compiles exactly like the same tree on a widget.
const descentWhere = (descent) => toWhereString(descent && descent.filter) || '';

// chain[i].card -> MiniatureCard def (pass-through; same v2 card model).

// getBrFields() rows -> schemaMap keyed by field_XXXX (MiniatureCard contract).
// T264: optionally enriched with field_meta (displayLabel for the card slot-label
// fallback chain local > global > title, plus glyph styles — E18-S9-cards parity).
const schemaMapOf = (fields, fm = {}) => {
  const m = {};
  (Array.isArray(fields) ? fields : []).forEach((f) => {
    if (!f || !f.id) return;
    m[f.id] = applyFieldMeta(f, fm[f.id] ?? {});   // T981 (T829 S5 cont.): one enrichment allowlist, see utils/fieldMeta.js
  });
  return m;
};

const rowIdOf = (row) => row?.Id ?? row?.id;

// Module-level (STABLE type) so React never remounts the subtree on re-render.
const TreeNode = memo(function TreeNode({ row, depth, parentPathKey, ownTableId, cardDef, schemaMap, cardStyleFn, selected = false, ctx }) {
  const { chain, maxDepth, expanded, toggle, ensureSchema, schemaFor, children, loadChildren, inflight, onOpenRecord, rootCanOpen, hideEmpty } = ctx;
  const rowId = rowIdOf(row);
  const pathKey = parentPathKey ? `${parentPathKey}/${rowId}` : `r${rowId}`;
  const descent = (depth < maxDepth && depth < chain.length) ? chain[depth] : null; // chain[depth] descends FROM this node
  // T1579: does THIS node open? Asked HERE rather than handed down as a
  // predicate, because the tree already holds both inputs -- the node's depth
  // and the chain -- so a callback would only move the same lookup one file away
  // and give it a second place to drift. Depth 0 is the widget's own table and
  // therefore the owner's answer (rootCanOpen); deeper nodes read their level.
  const opens = !!onOpenRecord && (depth === 0 ? rootCanOpen !== false : !!levelLayoutOf(chain, depth));
  const canExpand = !!(descent && descent.linkFieldId);
  const isOpen = canExpand && expanded.has(pathKey);
  const kids = children[pathKey];

  // Child count straight off the node's own link value — no request, available
  // before the first expand. null = unknown (gated field / unexpected shape).
  // T1114: also null when this level carries a filter — the link cell holds ids
  // and labels only, so it cannot know which children pass conditions on the
  // target table. Unknown is honest, and it is what already suppresses the
  // badge AND stops hideEmptyBranches from dropping the node; a "5" above a
  // node that opens to two is the worse outcome.
  const localCount = canExpand ? childCountOf(row, schemaMap, descent.linkFieldId, descent) : null;
  // T1157: `null` here means the link cell CANNOT know -- the level carries a
  // filter, and the cell holds ids, not the conditions those ids pass. The
  // server can, for a whole level in one request, so ask it and let the badge
  // and hideEmptyBranches work on a real number instead of a shrug. Still null
  // while that answer is in flight: unknown stays unknown, and unknown keeps
  // the node visible (nodeHidden fails open) rather than blinking it away.
  const serverCount = (canExpand && localCount == null && descentFilterActive(descent))
    ? ctx.countFor(ownTableId, rowId, descent) : null;
  useEffect(() => {
    if (canExpand && localCount == null && descentFilterActive(descent)) {
      ctx.needCount(ownTableId, rowId, descent);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canExpand, localCount, rowId, ownTableId, descent && descent.linkFieldId, descentWhere(descent)]);
  const count = localCount != null ? localCount : serverCount;

  // T1131: the level's NAME, read off this node's own schemaMap (link field
  // title / T264 display label). A number alone says how much is under the
  // chevron but never what it is -- "92" above a project is unreadable until
  // you have already clicked. Unknown label (schema still loading, field gated)
  // = generic wording on the badge and NO caption: nothing to name.
  const levelLabel = canExpand ? levelLabelOf(schemaMap, descent.linkFieldId) : null;
  // The caption counts what is actually on screen once the children are here,
  // which is also the only honest number for a FILTERED level: childCountOf
  // goes silent there (the parent's link cell cannot know what passes
  // server-side conditions), while the loaded rows are exactly what is listed.
  const captionCount = Array.isArray(kids?.rows) ? kids.rows.length : count;

  // Lazy-load children when the node is open — covers a fresh chevron-open AND
  // an expansion restored from localStorage on mount (cascades down as ancestors
  // load). The inflight ref guards against a double fetch; cached kids skip it.
  useEffect(() => {
    if (!isOpen || !canExpand) return;
    ensureSchema(descent.tableId);
    if (children[pathKey] === undefined && !inflight.current.has(pathKey)) {
      loadChildren(pathKey, ownTableId, rowId, descent.linkFieldId, descentWhere(descent));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  // hideEmptyBranches (S4): drop expandable-but-childless nodes; leaves stay.
  if (nodeHidden(count, canExpand, hideEmpty)) return null;

  const childTableId = descent ? descent.tableId : null;
  const childDef = descent ? cardDefOf(descent.card) : null;
  const childSchema = descent ? schemaFor(descent.tableId) : null;

  return (
    <div>
      <div className="flex items-stretch gap-1" style={{ paddingLeft: depth * INDENT_PX, paddingBottom: 6 }}>
        <button
          type="button"
          onClick={(e) => { e.stopPropagation(); if (canExpand) toggle(pathKey); }}
          tabIndex={canExpand ? 0 : -1}
          aria-label={canExpand ? (isOpen ? 'Collapse' : 'Expand') : undefined}
          className={'shrink-0 self-stretch flex items-center justify-center w-5 ' +
            (canExpand ? 'text-fg-muted hover:text-accent cursor-pointer' : 'cursor-default opacity-0 pointer-events-none')}
        >
          <ChevronRight size={14} style={{ transform: isOpen ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        </button>
        <div className="shrink-0 self-stretch flex items-center justify-end" style={{ width: 22 }}>
          {canExpand && count != null && (
            <span title={levelLabel ? `${count} ${levelLabel}` : `${count} linked record${count === 1 ? '' : 's'}`}
              className="text-2xs" style={{ lineHeight: '14px', minWidth: 16, textAlign: 'center', padding: '0 4px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 600, color: 'var(--fg-muted)', background: 'var(--line)' }}>
              {count}
            </span>
          )}
        </div>
        <div className="flex-1 min-w-0">
          {/* T1579: the affordance is asked PER NODE, not per tree. A tree draws
              levels of different tables and each level names its own record
              layout, so "can this card be opened" has a different answer at
              different depths -- one boolean for the whole tree either promised
              a click the deeper level could not honour, or refused one the root
              could. `opens` is that per-depth answer, and it drives the click,
              the cursor, the hover AND the tag: a card that does not open is a
              <div>, not a <button> with nothing behind it. */}
          <MiniatureCard
            as={opens ? 'button' : 'div'}
            def={cardDef}
            row={row}
            schemaMap={schemaMap || {}}
            onClick={opens ? () => onOpenRecord(ownTableId, rowId, row, depth) : undefined}
            className={
              (selected ? 'ring-2 ring-accent border-accent ' : (opens ? 'hover:border-accent/60 hover:shadow-sm ' : '')) +
              (opens ? 'cursor-pointer ' : 'cursor-default ') + 'transition-all'
            }
            style={cardStyleFn ? cardStyleFn(row) : undefined}
          />
        </div>
      </div>
      {isOpen && (
        <>
        {/* T1131 S2 -- the caption states the level AFTER the click, where the
            badge stated it only before. Sits at the children's own indent, so
            it reads as a heading for the block it introduces rather than as a
            line belonging to the parent card. */}
        {levelLabel && (
          <div className="text-2xs text-fg-faint"
            style={{ paddingLeft: (depth + 1) * INDENT_PX + 24, paddingBottom: 4 }}>
            <span className="font-semibold text-fg-muted">{levelLabel}</span>
            {captionCount != null && <span>{' \u00b7 ' + captionCount}</span>}
          </div>
        )}
        {kids?.loading ? (
          <div className="flex items-center gap-1.5 text-2xs text-fg-faint"
            style={{ paddingLeft: (depth + 1) * INDENT_PX + 24, paddingBottom: 6 }}>
            <Loader2 size={12} className="animate-spin" /> Loading…
          </div>
        ) : kids && Array.isArray(kids.rows) && kids.rows.length === 0 ? (
          <div className="text-2xs text-fg-faint italic"
            style={{ paddingLeft: (depth + 1) * INDENT_PX + 24, paddingBottom: 6 }}>
            {kids.error ? 'Could not load linked records' : 'No linked records'}
          </div>
        ) : kids && Array.isArray(kids.rows) ? (
          kids.rows.map((cr) => (
            <TreeNode
              key={`${pathKey}/${rowIdOf(cr)}`}
              row={cr}
              depth={depth + 1}
              parentPathKey={pathKey}
              ownTableId={childTableId}
              cardDef={childDef}
              schemaMap={childSchema}
              cardStyleFn={null}
              ctx={ctx}
            />
          ))
        ) : null}
        </>
      )}
    </div>
  );
});

export default function LevelsTree({
  rootRows = [], rootTableId, rootSchemaMap = EMPTY_OBJECT, rootCardDef = {},
  rootCardStyle = null, chain = [], maxDepth = 5, hideEmptyBranches = false,
  storageKey = null, onOpenRecord = null, rootCanOpen = true, selectedRowId = null,
  pageId = null, widgetId = null,   // T1869: lets the server find the level filters in this widget's config
}) {
  // A ref, not a dep: the fetchers below are stable callbacks keyed on nothing.
  const ctxRef = useRef({ pageId, widgetId });
  useEffect(() => { ctxRef.current = { pageId, widgetId }; }, [pageId, widgetId]);
  // Per-user expansion set (path-keys), persisted.
  const [expanded, setExpanded] = useState(() => {
    if (!storageKey) return new Set();
    const arr = readJSON(storageKey, null);
    return new Set(Array.isArray(arr) ? arr : []);
  });
  useEffect(() => {
    if (storageKey) writeJSON(storageKey, [...expanded]);
  }, [expanded, storageKey]);

  const toggle = useCallback((pathKey) => {
    setExpanded((prev) => {
      const n = new Set(prev);
      if (n.has(pathKey)) n.delete(pathKey); else n.add(pathKey);
      return n;
    });
  }, []);

  // Schema cache per tableId (link-children returns rows only). Root schema is
  // supplied by ListView; chain tables are fetched lazily + cached.
  const [schemas, setSchemas] = useState({});
  const schemaInflight = useRef(new Set());
  const ensureSchema = useCallback((tid) => {
    if (tid == null) return;
    const key = String(tid);
    if (schemaInflight.current.has(key)) return;
    setSchemas((cur) => {
      if (cur[key] !== undefined) return cur; // already cached
      schemaInflight.current.add(key);
      Promise.all([getBrFields(tid), getFieldMeta(tid).catch(() => ({}))])   // T264: field_meta enrich (fail-open)
        .then(([r, fmRes]) => setSchemas((c) => ({ ...c, [key]: schemaMapOf(r?.fields, fmRes?.fields ?? {}) })))
        .catch(() => setSchemas((c) => ({ ...c, [key]: {} })))
        .finally(() => schemaInflight.current.delete(key));
      return cur;
    });
  }, []);
  const schemaFor = useCallback((tid) => {
    if (String(tid) === String(rootTableId)) return rootSchemaMap;
    return schemas[String(tid)] ?? null;
  }, [schemas, rootTableId, rootSchemaMap]);

  // Child-count badges + hideEmptyBranches read chain[d] off a node's OWN
  // schema, so a collapsed child level still needs its table schema. Prefetch
  // every chain table once (cheap, cached) instead of only on expand.
  useEffect(() => {
    (Array.isArray(chain) ? chain : []).forEach((lvl) => { if (lvl?.tableId != null) ensureSchema(lvl.tableId); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify((Array.isArray(chain) ? chain : []).map((l) => l?.tableId ?? null))]);

  // Children cache keyed by node path-key.
  const [children, setChildren] = useState({});
  const inflight = useRef(new Set());
  const loadChildren = useCallback((pathKey, parentTid, rowId, linkFieldId, filter = '') => {
    if (inflight.current.has(pathKey)) return;
    inflight.current.add(pathKey);
    setChildren((c) => ({ ...c, [pathKey]: { loading: true, rows: null, error: false } }));
    getLinkChildren(parentTid, rowId, linkFieldId, filter, ctxRef.current)
      .then((r) => setChildren((c) => ({ ...c, [pathKey]: { loading: false, rows: Array.isArray(r?.list) ? r.list : [], error: false } })))
      .catch(() => setChildren((c) => ({ ...c, [pathKey]: { loading: false, rows: [], error: true } })))
      .finally(() => inflight.current.delete(pathKey));
  }, []);

  // T1114: the cache is keyed by node path, which says nothing about the
  // conditions the rows were fetched UNDER. Editing a level's filter in the
  // designer would otherwise leave every already-expanded node showing its
  // pre-edit children -- the designer changes the filter, nothing moves, and
  // the obvious conclusion is that the feature is broken. Drop the cache when
  // the chain's filters change; expanded nodes refetch on their next render.
  const chainFiltersKey = JSON.stringify(
    (Array.isArray(chain) ? chain : []).map((l) => l?.filter ?? null));
  useEffect(() => {
    setChildren({});
    inflight.current.clear();
  }, [chainFiltersKey]);

  // ── T1157: one request per LEVEL for filtered child counts ────────────────
  // Keyed by (parent table, link field, serialized filter) so two levels that
  // descend the same link with different conditions never share an answer, and
  // editing a filter invalidates only its own level. Requests are collected for
  // one tick and flushed together: a list of N parents paints N nodes, and N
  // requests before the first paint is the thing this ticket exists to avoid.
  const [counts, setCounts] = useState({});          // "<tid>|<fid>|<where>" -> { rowId: n }
  const pending = useRef(new Map());                 // same key -> Set(rowId)
  const asked = useRef(new Set());                   // key + rowId already requested
  const flushTimer = useRef(null);
  const flushCounts = useCallback(() => {
    const batch = pending.current;
    pending.current = new Map();
    batch.forEach((ids, key) => {
      const [tid, fid, where] = key.split('|');
      const rowIds = [...ids];
      if (!rowIds.length) return;
      getLinkChildrenCounts(tid, rowIds, fid, where, ctxRef.current)
        .then((res) => setCounts((c) => ({ ...c, [key]: { ...(c[key] || {}), ...res,
          // a parent the server did not mention has zero survivors -- the map is
          // sparse on purpose, so fill the gaps here rather than teaching every
          // reader the convention
          ...Object.fromEntries(rowIds.filter((r) => res[String(r)] == null).map((r) => [String(r), 0])) } })))
        .catch(() => { rowIds.forEach((r) => asked.current.delete(key + '#' + r)); });
    });
  }, []);
  const needCount = useCallback((parentTid, rowId, descent) => {
    if (!descent || !descent.linkFieldId || parentTid == null || rowId == null) return;
    const key = `${parentTid}|${descent.linkFieldId}|${descentWhere(descent)}`;
    const mark = key + '#' + rowId;
    if (asked.current.has(mark)) return;
    asked.current.add(mark);
    if (!pending.current.has(key)) pending.current.set(key, new Set());
    pending.current.get(key).add(rowId);
    clearTimeout(flushTimer.current);
    flushTimer.current = setTimeout(flushCounts, 40);
  }, [flushCounts]);
  const countFor = useCallback((parentTid, rowId, descent) => {
    if (!descent || !descent.linkFieldId) return null;
    const key = `${parentTid}|${descent.linkFieldId}|${descentWhere(descent)}`;
    const v = counts[key];
    return v && v[String(rowId)] != null ? v[String(rowId)] : null;
  }, [counts]);
  // Same reason the children cache is dropped: an answer counted under the old
  // conditions is worse than no answer.
  //
  // The ref is not a style choice. A mount-time reset EATS THE FIRST BATCH:
  // React runs child effects before parent effects, so every visible node has
  // already enqueued its id by the time this runs, and clearing `pending` here
  // leaves the scheduled flush with an empty map -- while `asked` says the ids
  // were requested, so nothing ever asks again. Measured exactly that way on
  // the beta: the endpoint existed, the tree wanted the numbers, and ZERO
  // requests left the page. Invalidate only when the key actually CHANGES.
  const chainKeyRef = useRef(chainFiltersKey);
  useEffect(() => {
    if (chainKeyRef.current === chainFiltersKey) return;
    chainKeyRef.current = chainFiltersKey;
    setCounts({});
    pending.current = new Map();
    asked.current = new Set();
  }, [chainFiltersKey]);

  const ctx = {
    chain: Array.isArray(chain) ? chain : [],
    needCount, countFor,
    maxDepth: maxDepth || 5,
    expanded, toggle,
    ensureSchema, schemaFor,
    children, loadChildren, inflight,
    onOpenRecord,
    rootCanOpen,
    hideEmpty: !!hideEmptyBranches,
  };

  return (
    <div>
      {rootRows.map((row) => (
        <TreeNode
          key={`r${rowIdOf(row)}`}
          row={row}
          depth={0}
          parentPathKey={null}
          ownTableId={rootTableId}
          cardDef={rootCardDef}
          schemaMap={rootSchemaMap}
          cardStyleFn={rootCardStyle}
          selected={selectedRowId != null && String(rowIdOf(row)) === String(selectedRowId)}
          ctx={ctx}
        />
      ))}
    </div>
  );
}
