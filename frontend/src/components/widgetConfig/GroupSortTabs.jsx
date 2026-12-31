// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/GroupSortTabs.jsx
// Grouping + developer Sort tab blocks, extracted from WidgetConfigPanel.
// Internal helpers: SortableGroupRow, SortableDevSortRow. Direction labels come
// from utils/sortDirLabels (T1093 S2), not from a local copy.

import { useState, useEffect } from 'react';
import { HelpTip, HelpNote } from '../../help/HelpText';   // T1112: shared help registry
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, arrayMove, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { getBrFields } from '../../api/baserow';
import { getFieldMeta } from '../../api/builder';
import { applyFieldMeta, fieldLabel } from '../../utils/fieldMeta';   // T1347: labels follow "Edit field…" here too
import { GripVertical, Search, Trash2, X, AlertTriangle } from 'lucide-react';
import { GroupRow, FieldPickerPanel } from './GroupingRow';   // T1031 S15
import { dirLabel } from '../../utils/sortDirLabels';   // T1093 S2
import useConfigIntegrity from '../../hooks/useConfigIntegrity';
import { isGroupableUidt } from '../../utils/groupableFields';
import { holdsData } from '../../utils/readOnlyFields';   // T2733
import GroupChipsEditor from './GroupChipsEditor';   // T1244
import { SetupGroup } from './PanelPrimitives';      // T1244

// T1347: the pickers read the raw schema (getBrFields) and so never saw the
// global displayLabel the grid shows. Merge field_meta the way every renderer
// does (applyFieldMeta) -- one extra GET, cached by the client like the schema.
async function _loadEnrichedFields(tableId) {
  const [res, fm] = await Promise.all([
    getBrFields(tableId),
    getFieldMeta(tableId).catch(() => null),
  ]);
  const meta = fm?.fields ?? {};
  return (res?.fields ?? []).map(f => applyFieldMeta(f, meta[f.id] ?? {}));
}

/** The Grouping picker's field list (T778/T876/T1972). Exported for the harness. */
export function groupingFieldList(columns, brFields) {
  const hasColumnsCfg = columns && Object.keys(columns).length > 0;
  return hasColumnsCfg
    ? [
        ...Object.entries(columns ?? {})
          .map(([fid, cfg]) => {
            const brField = brFields.find(f => f.id === fid);
            return { id: fid, uidt: cfg.uidt || brField?.uidt || '', label: fieldLabel(brField, cfg) || cfg.label || fid, hidden: cfg.visible === false };
          }),
        ...brFields.filter(f => !f.system && f.uidt !== 'ID' && !(f.id in columns))
          .map(f => ({ id: f.id, uidt: f.uidt || '', label: fieldLabel(f), hidden: true })),
      ]
    : brFields.filter(f => !f.system)  // T876: ID no longer excluded here either
        .map(f => ({ id: f.id, uidt: f.uidt || '', label: fieldLabel(f), hidden: false }));
}

// T68 S3 tombstone: a sort / group-by row whose field the resolver flagged as
// dead (deleted, or -- group only -- a type that can no longer be grouped).
// Shows the last-known label + reason and a Remove action instead of a row that
// silently affects nothing. Rendered outside the DnD context (a dead field is
// not reorderable); re-pointing = Remove, then re-add via the field picker.
function RefTombstone({ label, detail, onRemove }) {
  return (
    <div className="flex items-center gap-2 px-2 py-1.5 rounded-lg border border-amber-300 bg-amber-50">
      <AlertTriangle size={14} className="text-amber-600 shrink-0" />
      <div className="min-w-0 flex-1">
        <div className="text-xs text-amber-800 font-medium truncate">{label}</div>
        <div className="text-xs text-amber-600 truncate">{detail || 'this field no longer matches the data model'}</div>
      </div>
      <button onClick={onRemove} title="Remove" className="p-1 text-amber-600 hover:text-red-500 shrink-0 transition-colors" style={{ lineHeight: 0 }}>
        <Trash2 size={14} />
      </button>
    </div>
  );
}

// T1031 S15: the row itself now lives in GroupingRow.jsx (shared with the
// pivot's grouping tab); what stays here is the dnd wrapper -- multi-level
// grouping is the only place where the order of the levels is editable.
function SortableGroupRow({ g, idx, uidt, hidden = false, onRemove, onToggleCollapsed, onToggleDesc }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: g.fieldId });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.5 : 1 };
  return (
    <GroupRow
      innerRef={setNodeRef} style={style} dragHandleProps={{ ...attributes, ...listeners }}
      idx={idx} label={g.fieldName} hidden={hidden}
      dirLabel={dirLabel(uidt, g.desc)} dirActive={!!g.desc} onToggleDesc={onToggleDesc}
      collapsed={!!g.defaultCollapsed} onToggleCollapsed={onToggleCollapsed}
      onRemove={onRemove}
    />
  );
}

// T1130 S2: `levelsOn` -- a list view running in Levels mode. Grouping and the
// tree are the same axis and only one can be in force, so the rows below are
// shown but not editable while the tree owns it. This tab used to VANISH from
// the rail instead (T17 D-A), which was legible only while the levels toggle
// sat two blocks under these rows in one tab; as separate chapters a tab that
// disappears when you flip a switch elsewhere teaches nothing, because the rail
// greys silently by design (ConfigNavRail mutes the tooltip of a disabled item).
// The grouping is KEPT, not cleared -- switching levels back off restores it.
function GroupingTab({ c, ch, tableId, levelsOn = false }){
  const [showPicker, setShowPicker] = useState(false);
  const [pickerSearch, setPickerSearch] = useState('');
  const [brFields, setBrFields] = useState([]);
  const grouping = c.grouping ?? [];
  useEffect(() => {
    if (!c.tableId) return;
    _loadEnrichedFields(c.tableId).then(setBrFields).catch(() => {});
  }, [c.tableId]);
  // T68 S3: flag group-by rows whose field is gone / no longer groupable.
  const groupRefs = grouping
    .filter(g => g && typeof g.fieldId === 'string' && g.fieldId.startsWith('field_'))
    .map(g => ({ refId: g.fieldId, field: g.fieldId, role: 'group', lastKnownLabel: g.fieldName || null, source: 'group' }));
  const { issues: groupIssues } = useConfigIntegrity({ tableId: c.tableId, refs: groupRefs, enabled: true });
  const groupIssueById = {};
  groupIssues.forEach(i => { if (i && i.refId != null) groupIssueById[i.refId] = i; });
  const liveGrouping = grouping.filter(g => !groupIssueById[g.fieldId]);
  const deadGrouping = grouping.filter(g => groupIssueById[g.fieldId]);
  const sensors = useDndSensors();
  const handleDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oldIdx = grouping.findIndex(g => g.fieldId === active.id);
    const newIdx = grouping.findIndex(g => g.fieldId === over.id);
    if (oldIdx !== -1 && newIdx !== -1) ch({ grouping: arrayMove(grouping, oldIdx, newIdx) });
  };
  // T876: groupability is no longer decided here. isGroupableUidt is the single
  // rule shared with the runtime pickers -- it excludes only Password (no value
  // ever reaches the client). Formulas, rollups, lookups, counts, ID/UUID,
  // attachments and system dates are all offered; grouping runs client-side over
  // fetched values, so they work, and whether a given one is USEFUL is the
  // designer's call, not the picker's.
  // Field source: widgets with a Columns tab (Table/List) take their fields from
  // c.columns. Widgets with NO Columns tab (Gallery -- own field-picking model via
  // card "lines", no per-column config ever gets created) fall back to the live
  // table schema, same source SortTab already uses -- otherwise the picker is
  // permanently empty ("No fields available") for any columns-less widget.
  //
  // T778: HIDDEN columns are listed too (they used to be filtered out here). Group-
  // by on a column that is not shown IS the useful case -- the value lives in the
  // group header, so no row has to spend width repeating it. This is a DESIGNER-only
  // capability: at runtime GroupPanel's groupableVis is visibleCols, so a user can
  // never pick a hidden field; if the designer grouped by one, the user may drop
  // that row from their own panel and gets it back with "Reset to default".
  // Values for a hidden group field ride along with the fetch (groupFieldsRef in
  // useTableData) -- without that half the tree would group on undefined.
  //
  // T1972: c.columns is NOT the field list. It holds only what this widget has
  // persisted -- the Columns tab merges the rest of the schema in as hidden but
  // deliberately does not write it back -- so a field the Columns tab lists under
  // "hidden" could be missing here (the maintainer 2026-10-21, BOM normalia: "Projekt
  // pelna nazwa"). The schema fields c.columns has no entry for are appended as
  // hidden, with the Columns tab's own filter (no system, no ID).
  const visCols = groupingFieldList(c.columns, brFields);
  const uidtMap = Object.fromEntries(visCols.map(f => [f.id, f.uidt]));
  const hiddenMap = Object.fromEntries(visCols.map(f => [f.id, !!f.hidden]));
  const usedIds = new Set(grouping.map(g => g.fieldId));
  const filteredFields = visCols.filter(f =>
    !usedIds.has(f.id) && isGroupableUidt(f.uidt) &&
    (!pickerSearch || f.label.toLowerCase().includes(pickerSearch.toLowerCase()))
  );
  // Visible columns first, hidden ones after (stable) -- on a table with many
  // hidden fields the common case should not be buried under the exception.
  const pickerFields = [...filteredFields.filter(f => !f.hidden), ...filteredFields.filter(f => f.hidden)];
  if (!tableId) return <p className="text-xs text-fg-faint italic px-1 py-4">Select a table in the Data tab first.</p>;
  return (
    <div className="space-y-2">
      {levelsOn && <HelpNote id="grouping.levelsOn" />}
      <div className={'space-y-2' + (levelsOn ? ' opacity-40 pointer-events-none select-none' : '')}>
      {grouping.length === 0 ? (
        <p className="text-xs text-fg-faint italic px-1 py-2">No grouping configured. Add a field below.</p>
      ) : (
        <div className="space-y-1.5">
          {liveGrouping.length > 0 && (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
              <SortableContext items={liveGrouping.map(g => g.fieldId)} strategy={verticalListSortingStrategy}>
                <div className="space-y-1.5">
                  {liveGrouping.map((g, idx) => (
                    <SortableGroupRow
                      key={g.fieldId} g={g} idx={idx} uidt={uidtMap[g.fieldId] ?? ''} hidden={hiddenMap[g.fieldId] === true}
                      onRemove={() => ch({ grouping: grouping.filter(x => x.fieldId !== g.fieldId) })}
                      onToggleCollapsed={() => ch({ grouping: grouping.map(x => x.fieldId === g.fieldId ? { ...x, defaultCollapsed: !x.defaultCollapsed } : x) })}
                      onToggleDesc={() => ch({ grouping: grouping.map(x => x.fieldId === g.fieldId ? { ...x, desc: !x.desc } : x) })}
                    />
                  ))}
                </div>
              </SortableContext>
            </DndContext>
          )}
          {deadGrouping.map(g => (
            <RefTombstone
              key={g.fieldId}
              label={groupIssueById[g.fieldId]?.lastKnownLabel || g.fieldName || g.fieldId}
              detail={groupIssueById[g.fieldId]?.detail}
              onRemove={() => ch({ grouping: grouping.filter(x => x.fieldId !== g.fieldId) })}
            />
          ))}
        </div>
      )}
      {!showPicker ? (
        <button
          onClick={() => setShowPicker(true)}
          className="flex items-center gap-1.5 text-xs text-accent hover:text-accent-strong px-1 py-1">
          <span className="text-sm" style={{ lineHeight:0 }}>+</span> Add grouping field
        </button>
      ) : (
        <FieldPickerPanel
          fields={pickerFields}
          search={pickerSearch} onSearch={setPickerSearch}
          onClose={() => { setShowPicker(false); setPickerSearch(''); }}
          onPick={(f) => { ch({ grouping: [...grouping, { fieldId: f.id, fieldName: f.label, defaultCollapsed: false, desc: false }] }); setShowPicker(false); setPickerSearch(''); }}
        />
      )}

      {/* T1244: subtotals. A group header shows a row count out of the box, which
          answers "how many" and nothing else -- these answer "how much". They sit
          in this tab rather than in Columns because they are a property of the
          GROUPING: with no grouping field above, there is no header to draw them
          on. The section stays present and says so instead of disappearing (the
          T1123 house rule: absence would mean both "does not exist" and "cannot
          be used here"). */}
      <SetupGroup label="Subtotals">
        {grouping.length === 0 && (
          <p className="text-xs text-fg-faint italic px-1">
            Add a grouping field above first — subtotals are drawn on group headers.
          </p>
        )}
        <GroupChipsEditor
          list={c.groupChips ?? []}
          onListChange={v => ch({ groupChips: v })}
          fields={visCols}
        />
      </SetupGroup>
      </div>
    </div>
  );
}

// T1093 S2: the local _DEV_SORT_* sets are gone -- they were a copy of
// GroupingRow's that had lost Rollup and FormulaDate, so a rollup sort row read
// "A→Z" while the grouping row one tab over read "1→9". Named dirText, not
// dirLabel, so it cannot shadow the imported helper.
function SortableDevSortRow({ s, idx, visCols, uidt, onChangeDir, onRemove }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: s.id });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.5 : 1 };
  const col = visCols.find(c => c.id === s.id);
  const dirText = dirLabel(uidt, s.desc);
  return (
    <div ref={setNodeRef} style={style} className="flex items-center gap-2 px-2 py-1.5 rounded-lg border border-line bg-surface group">
      <span {...attributes} {...listeners} className="cursor-grab text-fg-faint hover:text-fg-muted shrink-0" style={{ lineHeight:0 }}>
        <GripVertical size={12} />
      </span>
      <span className="text-xs text-fg-faint shrink-0 w-4 text-center font-mono">{idx + 1}</span>
      <span className="text-xs text-fg-2 font-medium flex-1 truncate">{col?.label ?? s.id}</span>
      <button
        onClick={() => onChangeDir(idx)}
        className={'text-xs px-1.5 py-0.5 rounded-lg border transition-colors ' + (s.desc ? 'border-accent/60 bg-accent-bg text-accent' : 'border-line text-fg-faint hover:border-line-2 hover:text-fg-muted')}>
        {dirText}
      </button>
      <button onClick={() => onRemove(idx)} className="text-fg-faint hover:text-red-400 shrink-0 opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-100 transition-opacity" style={{ lineHeight:0 }}>
        <Trash2 size={12} />
      </button>
    </div>
  );
}

function SortTab({ c, ch }) {
  const [brFields, setBrFields] = useState([]);
  const [showPicker, setShowPicker] = useState(false);
  const [pickerSearch, setPickerSearch] = useState('');
  const sortDef = c.setupSort ?? [];

  useEffect(() => {
    if (!c.tableId) return;
    _loadEnrichedFields(c.tableId).then(setBrFields).catch(() => {});
  }, [c.tableId]);

  // T68 S3: flag sort rows whose field was deleted. Only field_XXXX ids are
  // validated; the synthetic 'nr' row-number column is skipped server-side.
  const sortRefs = sortDef
    .filter(s => s && typeof s.id === 'string' && s.id.startsWith('field_'))
    .map(s => ({ refId: s.id, field: s.id, role: 'sort', lastKnownLabel: s._fieldLabel || null, source: 'sort' }));
  const { issues: sortIssues } = useConfigIntegrity({ tableId: c.tableId, refs: sortRefs, enabled: true });
  const sortIssueById = {};
  sortIssues.forEach(i => { if (i && i.refId != null) sortIssueById[i.refId] = i; });
  const liveSort = sortDef.filter(s => !sortIssueById[s.id]);
  const deadSort = sortDef.filter(s => sortIssueById[s.id]);

  // All fields from Baserow schema — not limited to visible widget columns
  const visCols = brFields.filter(holdsData).map(f => {
    const colCfg = c.columns?.[f.id];
    return { id: f.id, label: fieldLabel(f, colCfg) || colCfg?.label || String(f.id) };
  });

  const addedIds = new Set(sortDef.map(s => s.id));
  const available = visCols.filter(col => !addedIds.has(col.id) &&
    (!pickerSearch || col.label.toLowerCase().includes(pickerSearch.toLowerCase())));
  const sensors = useDndSensors();
  const handleDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oldIdx = sortDef.findIndex(s => s.id === active.id);
    const newIdx = sortDef.findIndex(s => s.id === over.id);
    if (oldIdx !== -1 && newIdx !== -1) ch({ setupSort: arrayMove(sortDef, oldIdx, newIdx) });
  };
  if (!c.tableId)
    return <p className="text-xs text-fg-faint italic px-1 py-4">Configure Data Source first.</p>;
  return (
    <div className="space-y-2">
      <p className="text-xs text-fg-faint">Default sort applied on load.<HelpTip id="sort.defaultOnLoad" /></p>
      {sortDef.length === 0 ? (
        <p className="text-xs text-fg-faint italic px-1 py-2">No sort configured. Add a field below.</p>
      ) : (
        <div className="space-y-1.5">
          {liveSort.length > 0 && (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
              <SortableContext items={liveSort.map(s => s.id)} strategy={verticalListSortingStrategy}>
                <div className="space-y-1.5">
                  {liveSort.map((s, idx) => (
                    <SortableDevSortRow
                      key={s.id} s={s} idx={idx} visCols={visCols}
                      uidt={brFields.find(f => f.id === s.id)?.uidt ?? ''}
                      onChangeDir={i => { const id = liveSort[i]?.id; ch({ setupSort: sortDef.map(r => r.id === id ? { ...r, desc: !r.desc } : r) }); }}
                      onRemove={i => { const id = liveSort[i]?.id; ch({ setupSort: sortDef.filter(r => r.id !== id) }); }}
                    />
                  ))}
                </div>
              </SortableContext>
            </DndContext>
          )}
          {deadSort.map(s => (
            <RefTombstone
              key={s.id}
              label={sortIssueById[s.id]?.lastKnownLabel || s._fieldLabel || s.id}
              detail={sortIssueById[s.id]?.detail}
              onRemove={() => ch({ setupSort: sortDef.filter(r => r.id !== s.id) })}
            />
          ))}
        </div>
      )}
      {!showPicker ? (
        <button
          onClick={() => setShowPicker(true)}
          disabled={visCols.length === addedIds.size}
          className="flex items-center gap-1.5 text-xs text-accent hover:text-accent-strong disabled:opacity-40 px-1 py-1">
          <span className="text-sm" style={{ lineHeight:0 }}>+</span> Add sort field
        </button>
      ) : (
        <div className="border border-line rounded-lg overflow-hidden bg-surface shadow-sm">
          <div className="flex items-center gap-2 px-2 py-1.5 border-b border-line">
            <Search size={12} className="text-fg-faint shrink-0" />
            <input autoFocus value={pickerSearch} onChange={e => setPickerSearch(e.target.value)}
              placeholder="Search fields…" className="flex-1 text-xs outline-none bg-transparent text-fg-2" />
            <button onClick={() => { setShowPicker(false); setPickerSearch(''); }} className="text-fg-faint hover:text-fg-2" style={{ lineHeight:0 }}>
              <X size={12} />
            </button>
          </div>
          <div className="max-h-44 overflow-y-auto">
            {available.map(col => (
              <button key={col.id}
                onClick={() => { ch({ setupSort: [...sortDef, { id: col.id, desc: false, _fieldLabel: col.label }] }); setShowPicker(false); setPickerSearch(''); }}
                className="w-full text-left px-3 py-1.5 text-xs hover:bg-accent-bg text-fg-2 transition-colors">
                {col.label}
              </button>
            ))}
            {available.length === 0 && (
              <p className="px-3 py-2 text-xs text-fg-faint">No fields available</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export { GroupingTab, SortTab };
