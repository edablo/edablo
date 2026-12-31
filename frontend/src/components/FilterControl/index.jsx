// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/index.jsx
import { useState, useEffect } from 'react';
import { DndContext, DragOverlay, pointerWithin, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { getBrFields } from '../../api/baserow';
import { holdsData } from '../../utils/readOnlyFields';   // T2733
import { Copy, Clipboard, Trash2, Sparkles, Loader2 } from 'lucide-react';
import { apiPost } from '../../api/client';
import { showToast } from '../../utils/toast';
import FilterGroup from './FilterGroup';
import { buildItemGroupMap, findItem, removeItem, insertAfter, reorderInGroup, getFieldKind, FORMULA_SAFE_KINDS, stampFieldLabels, ensureIds } from './utils';
import { pruneToVisibilityOps } from './visibilityOps';
import useConfigIntegrity from '../../hooks/useConfigIntegrity';

const EMPTY = { logicalOperator: 'and', conditions: [] };

function useFields(tableId) {
  const [fields, setFields] = useState([]);
  useEffect(() => {
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId)
      .then(r => setFields((r?.fields || []).filter(holdsData)))
      .catch(() => setFields([]));
  }, [tableId]);
  return fields;
}

function MiniPreview({ id, filter }) {
  const item = findItem(filter, id);
  if (!item) return null;
  const label = item.type === 'group'
    ? `Group \u00b7 ${item.conditions.length}`
    : [item.field, item.operator, item.value].filter(Boolean).join(' \u00b7 ').slice(0, 40) || 'condition';
  return (
    <div className={"bg-popover border border-accent rounded-lg px-3 py-1.5 shadow-menu text-xs font-medium text-fg-2 max-w-[260px] truncate" /* edablo-lint-allow-radius: drag ghost of one filter condition -- one line, ~28px tall, so a CONTROL (lg) despite riding bg-popover. */}>
      {label}
    </div>
  );
}

// Najmniejszy rect = najbardziej konkretny element (warunek < grupa < root)
// pointerWithin = precyzyjne trafienie kursorem, closestCenter jako fallback
function collisionDetection(args) {
  const pw = pointerWithin(args);
  if (!pw.length) return closestCenter(args);
  const sorted = pw.map(c => {
    const r = args.droppableRects.get(c.id);
    return { ...c, _area: r ? r.width * r.height : Infinity };
  }).sort((a, b) => a._area - b._area);
  return [sorted[0]];
}

// `variables` (T142, automations): when non-empty, every condition's value can be
// switched from a constant to one of these variables (e.g. a field of the row
// that fired the trigger). Views and rollups pass nothing -> unchanged behaviour.
// `allowedFieldIds` / `excludeFieldIds` (T947) narrow the picker by field ID
// rather than by title: conditional visibility may only reference fields that
// are ON the form (and never the field the rule belongs to), and a title-based
// allowlist would break the moment someone renamed one of them.
// `visibilitySafe` is the sibling of `formulaSafe`: same control, a vocabulary
// bounded by what the two visibility evaluators implement. Tri-state, because
// the two visibility TARGETS do not share one vocabulary (T1073): `true` is the
// form-field target, the string 'section' is the record-section target, which
// additionally executes the date family. A boolean here would have forced the
// two to move together, and they must not -- see form_visibility.py.
export default function FilterControl({ tableId, value, onChange, allowedTitles, showToolbar = true, aiAssist = true, formulaSafe = false, sourceTableId = null, variables = [], allowedFieldIds = null, excludeFieldIds = null, visibilitySafe = false, toolbarLabel = 'Filters' }) {
  const allFields = useFields(tableId);
  const sourceFields = useFields(sourceTableId);
  const titleFiltered = allowedTitles && allowedTitles.length > 0
    ? allFields.filter(f => allowedTitles.includes(f.title))
    : allFields;
  // formulaSafe (conditional rollup): only fields whose operators the formula
  // compiler supports — hides date / linked-record / file / collaborator fields.
  // T885: the kind test alone is not enough. A LOOKUP whose target is a
  // checkbox / number / date is reported with the refined uidt
  // (FormulaBoolean / FormulaNumber / FormulaDate), so it slipped through as a
  // "safe" scalar -- and the compiler would emit `lookup(...) = true` over an
  // ARRAY (a lookup inside a lookup), which the formula dialect cannot express.
  // base_uidt still says Lookup for those, so it is the honest discriminator.
  const kindFiltered = formulaSafe
    ? titleFiltered.filter(f => f.base_uidt !== 'Lookup' && FORMULA_SAFE_KINDS.has(getFieldKind(f.uidt)))
    : titleFiltered;
  const fields = (allowedFieldIds || excludeFieldIds)
    ? kindFiltered.filter(f => (!allowedFieldIds || allowedFieldIds.includes(f.id))
                            && (!excludeFieldIds || !excludeFieldIds.includes(f.id)))
    : kindFiltered;
  // ensureIds: a tree can reach this control from outside the builder (a rule
  // upgraded from the pre-T947 shape, a pasted filter), and every row here is
  // addressed by id. Id-less rows collide on key `undefined` and edits land on
  // the wrong one -- silently.
  const filter  = ensureIds(value?.conditions ? value : EMPTY);
  const [activeId, setActiveId] = useState(null);
  const [dragOver, setDragOver] = useState(null);
  const [aiQuery, setAiQuery] = useState('');
  const [aiBusy, setAiBusy] = useState(false);

  const sensors = useDndSensors();

  // T68 S2: validate the filter against the live schema/domain (owner/designer
  // editor context) and key the issues by condition id so each dead row renders
  // as a tombstone. emit() stamps last-known field labels on every change, so
  // the tree saved by the parent always carries fresh labels for live fields.
  const { issues: integrityIssues } = useConfigIntegrity({ tableId, trees: [{ source: 'filter', tree: filter }], enabled: true });
  const issueById = {};
  integrityIssues.forEach(i => { if (i && i.conditionId != null) issueById[i.conditionId] = i; });
  const emit = (next) => onChange(stampFieldLabels(next, fields));

  function handleDragStart({ active }) { setActiveId(active.id); setDragOver(null); }

  function handleDragOver({ over }) {
    if (!over) return;
    const s = over.data.current?.sortable;
    setDragOver({ overId: over.id, containerId: s?.containerId ?? over.id });
  }

  function handleDragEnd({ active, over }) {
    const last = dragOver;
    setActiveId(null); setDragOver(null);
    const s = over?.data.current?.sortable;
    const fromOver = over ? { overId: over.id, containerId: s?.containerId ?? over.id } : null;
    const eff = last || fromOver;
    if (!eff || eff.overId === active.id) return;

    const itemMap = buildItemGroupMap(filter);
    const srcGroup = itemMap[active.id];
    if (srcGroup == null) return;

    // Dragging a whole group: reorder among its siblings only. Never nest a group
    // into another group via drag; deliberate nesting is done via "Add group".
    const activeItem = findItem(filter, active.id);
    if (activeItem?.type === 'group') {
      // Resolve the sibling group under the pointer: climb from the drop target
      // up to whichever ancestor is a direct child of srcGroup.
      let sib = eff.overId;
      for (let i = 0; i < 50 && sib != null && itemMap[sib] !== srcGroup; i++) sib = itemMap[sib];
      if (sib != null && itemMap[sib] === srcGroup && sib !== active.id) {
        const nf = reorderInGroup(filter, srcGroup, active.id, sib);
        if (buildItemGroupMap(nf)[active.id] == null) return;
        onChange(nf);
        return;
      }
      // Dropped in the container's own gap (the "below all groups" line) -> move to end.
      if (eff.overId === srcGroup || eff.containerId === srcGroup) {
        const nf = insertAfter(removeItem(filter, active.id), srcGroup, activeItem, null);
        if (buildItemGroupMap(nf)[active.id] == null) return;
        onChange(nf);
        return;
      }
      return;
    }

    // Dropping on a group item → insert at end of that group
    const overItem = findItem(filter, eff.overId);
    if (overItem?.type === 'group') {
      const item = findItem(filter, active.id);
      if (!item) return;
      const nf = insertAfter(removeItem(filter, active.id), eff.overId, item, null);
      if (buildItemGroupMap(nf)[active.id] == null) return;
      onChange(nf); return;
    }

    const tgtGroup = eff.containerId;
    let nf;
    if (srcGroup === tgtGroup) {
      nf = reorderInGroup(filter, srcGroup, active.id, eff.overId);
    } else {
      const item = findItem(filter, active.id);
      if (!item) return;
      nf = insertAfter(removeItem(filter, active.id), tgtGroup, item, eff.overId);
    }
    if (buildItemGroupMap(nf)[active.id] == null) return;
    onChange(nf);
  }

  async function paste() {
    try {
      const t = await navigator.clipboard.readText();
      const p = JSON.parse(t);
      if (!p?.conditions) return;
      if (!visibilitySafe) { emit(p); return; }
      const { tree, dropped } = pruneToVisibilityOps(p, visibilitySafe === 'section');
      if (dropped) showToast(dropped + (dropped > 1 ? ' conditions were' : ' condition was') + ' dropped — not supported here', 'error');
      emit(tree);
    } catch { /* not JSON / clipboard denied — nothing to paste */ }
  }

  async function runAi() {
    const q = aiQuery.trim();
    if (!q || aiBusy || !tableId) return;
    setAiBusy(true);
    try {
      const r = await apiPost('/api/ai/nl-filter', { tableId, query: q });
      const conds = Array.isArray(r?.conditions) ? r.conditions : [];
      if (!conds.length) { showToast(r?.note || "Couldn't understand that — try rephrasing", 'error'); return; }
      const lo = r.logicalOperator === 'or' ? 'or' : 'and';
      if (r.mode === 'append') {
        emit({ logicalOperator: filter.logicalOperator || lo, conditions: [...filter.conditions, ...conds] });
      } else {
        emit({ logicalOperator: lo, conditions: conds });
      }
      setAiQuery('');
    } catch (e) {
      const code = e?.status;
      if (code === 501) showToast('AI not configured', 'error');
      else if (code === 502) showToast('AI unavailable — try again', 'error');
      else showToast('AI request failed', 'error');
    } finally {
      setAiBusy(false);
    }
  }

  function aiKeyDown(e) {
    if (e.key === 'Enter') { e.preventDefault(); runAi(); }
    else if (e.key === 'Escape') { e.stopPropagation(); setAiQuery(''); }
  }

  if (!tableId) return <p className="text-xs text-fg-faint italic">Select a table first</p>;

  const dragState = { activeId, dragOver, activeItem: activeId ? findItem(filter, activeId) : null };

  return (
    <div className="space-y-2">
      {showToolbar && (
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-fg-muted uppercase tracking-wide">{toolbarLabel}</span>
          <div className="flex">
            <button onClick={() => navigator.clipboard.writeText(JSON.stringify(filter, null, 2)).then(() => showToast('Copied to clipboard', 'success')).catch(() => showToast('Could not copy', 'error'))} title="Copy"
              className="p-1 text-fg-faint hover:text-fg-2 rounded-lg">
              <Copy size={14} />
            </button>
            <button onClick={paste} title="Paste" className="p-1 text-fg-faint hover:text-fg-2 rounded-lg">
              <Clipboard size={14} />
            </button>
            {filter.conditions.length > 0 && (
              <button onClick={() => onChange(EMPTY)} title="Clear all filters" className="p-1 text-fg-faint hover:text-red-400 rounded-lg">
                <Trash2 size={14} />
              </button>
            )}
          </div>
        </div>
      )}
      {aiAssist && tableId && (
        <div className="flex items-center gap-1.5 px-2 py-1.5 border border-line rounded-lg bg-surface focus-within:border-accent">
          <Sparkles size={14} className="text-accent shrink-0" />
          <input
            value={aiQuery}
            onChange={e => setAiQuery(e.target.value)}
            onKeyDown={aiKeyDown}
            placeholder="Describe a filter in your own words..."
            className="flex-1 min-w-0 bg-transparent text-xs text-fg focus:outline-none placeholder:text-fg-faint"
          />
          {aiBusy && <Loader2 size={14} className="animate-spin text-accent shrink-0" />}
        </div>
      )}
      <DndContext sensors={sensors} collisionDetection={collisionDetection}
        onDragStart={handleDragStart} onDragOver={handleDragOver} onDragEnd={handleDragEnd}>
        <FilterGroup group={filter} fields={fields} tableId={tableId} sourceFields={sourceFields} sourceTableId={sourceTableId} onChange={emit} issueById={issueById} depth={0} dragState={dragState} variables={variables} formulaSafe={formulaSafe} visibilitySafe={visibilitySafe} />
        <DragOverlay dropAnimation={null}>
          {activeId ? <MiniPreview id={activeId} filter={filter} /> : null}
        </DragOverlay>
      </DndContext>
    </div>
  );
}
