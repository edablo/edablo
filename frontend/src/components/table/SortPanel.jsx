// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/SortPanel.jsx
// Sort configuration popover for the Table widget. Extracted from TableGrid.jsx (Step 10).
import { holdsData } from '../../utils/readOnlyFields';
import { useState } from 'react';
import SmartPortal from '../SmartPortal';
import SortableRow from './SortableRow';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import { GripVertical, Trash2, RotateCcw, ListOrdered } from 'lucide-react';
import { dirLabel } from '../../utils/sortDirLabels';   // T1093 S2

// T1093 S2: SORT_NUM_TYPES stays local and untouched. It decides the DEFAULT
// direction of a newly added sort row (numbers and dates start descending),
// which is a different question from what the direction is called -- folding it
// into the shared module would silently flip the default for rating, currency
// and count columns.
const SORT_NUM_TYPES = new Set(['number','date','duration','autoNumber']);

export default function SortPanel({ sorting, visibleCols, fieldTypes, handleSortingChange, resetUserSort, setSortPanelOpen, sortBtnRef, hasUserSort, manualOrderAvailable = false, onManualOrderReset = null, onSortToManual = null }) {
  // T195: when the view has a manual order bound, expose it as a first-class
  // sort option; picking it makes the grid follow the manual order and shows
  // the row drag handle.
  const dataCols = visibleCols.filter(holdsData);   // T2733
  const sortableCols = manualOrderAvailable ? [{ id: '__manual__', label: 'Manual order' }, ...dataCols] : dataCols; // list every visible column that holds data (sort is client-side; read-only/date/computed fields sort fine)
  const getDir = s => {
    if (s.id === '__manual__') return 'drag order';
    // fieldTypes is TableGrid's runtime vocabulary (lowercase 'number',
    // 'datetime'); dirLabel normalises case and accepts it alongside uidts.
    return dirLabel(fieldTypes[s.id], s.desc);
  };
  const sensors = useDndSensors();
  const [q, setQ] = useState('');
  const activeSorts = sorting.map(s => sortableCols.find(c => c.id === s.id)).filter(Boolean);
  const inactiveCols = sortableCols.filter(c => !sorting.find(s => s.id === c.id));
  const shownInactive = inactiveCols.filter(c => !q || (c.label || '').toLowerCase().includes(q.toLowerCase()));

  const handleDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oldIndex = sorting.findIndex(s => s.id === active.id);
    const newIndex = sorting.findIndex(s => s.id === over.id);
    if (oldIndex === -1 || newIndex === -1) return;
    handleSortingChange(arrayMove(sorting, oldIndex, newIndex));
  };

  return (
    <SmartPortal anchor={sortBtnRef} onClose={() => setSortPanelOpen(false)}>
      <div className="bg-popover border border-line rounded-xl shadow-menu py-1" style={{ minWidth: 200, width: "max-content" }}>
        <div className="px-2 pt-1 pb-1.5 border-b border-line">
          <input autoFocus value={q} onChange={e => setQ(e.target.value)} placeholder="Search fields..."
            className="w-full text-xs px-2 py-1 border border-line rounded-lg outline-none focus:border-accent bg-surface" />
        </div>
        <div style={{ maxHeight: 360, overflowY: 'auto' }}>
          {activeSorts.length > 0 && (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
              <SortableContext items={activeSorts.map(c => c.id)} strategy={verticalListSortingStrategy}>
                {activeSorts.map(col => {
                  const s = sorting.find(r => r.id === col.id);
                  return (
                    <SortableRow key={col.id} id={col.id}>
                      {listeners => (
                        <div className="flex items-center px-3 py-1 hover:bg-accent-bg group/rule transition-colors">
                          <span {...listeners} className="text-fg-faint hover:text-fg-faint mr-2 cursor-grab shrink-0" style={{ lineHeight:0 }}>
                            <GripVertical size={14} />
                          </span>
                          <span className="flex-1 text-xs text-fg-2 whitespace-nowrap">{col.label}</span>
                          <button
                            onClick={e => { e.stopPropagation(); handleSortingChange(sorting.map(r => r.id === col.id ? {...r, desc:!r.desc} : r)); }}
                            className="text-xs text-fg-faint hover:text-accent ml-4 mr-2 whitespace-nowrap transition-colors shrink-0">
                            {getDir(s)}
                          </button>
                          {/* T758: named group -- same shape as GroupPanel, same fix. */}
                          <button
                            onClick={e => { e.stopPropagation(); handleSortingChange(sorting.filter(r => r.id !== col.id)); }}
                            className="text-fg-faint hover:text-red-400 shrink-0 opacity-0 pointer-events-none group-hover/rule:opacity-100 group-hover/rule:pointer-events-auto focus-visible:opacity-100 focus-visible:pointer-events-auto [@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto transition-opacity" style={{ lineHeight:0 }}>
                            <Trash2 size={12} />
                          </button>
                        </div>
                      )}
                    </SortableRow>
                  );
                })}
              </SortableContext>
            </DndContext>
          )}
          {activeSorts.length > 0 && inactiveCols.length > 0 && (
            <div style={{ height:1, background:'var(--surface-2)', margin:'4px 0' }} />
          )}
          {shownInactive.map(col => (
            <div key={col.id}
              className={'flex items-center px-3 py-1 hover:bg-accent-bg cursor-pointer transition-colors' + (col.id === '__manual__' ? ' border-b border-line' : '')}
              onClick={() => handleSortingChange(col.id === '__manual__'
                ? [{ id: '__manual__', desc: false }] // T195: manual order is exclusive -- it IS the whole order, mixing it with field sorts is meaningless and would hide the drag handle
                : [...sorting, { id: col.id, desc: SORT_NUM_TYPES.has(fieldTypes[col.id]) }])}>
              {col.id === '__manual__' && <GripVertical size={12} className="text-fg-faint mr-2 shrink-0" />}
              <span className="flex-1 text-xs text-fg-2 whitespace-nowrap">{col.label}</span>
            </div>
          ))}
        </div>
        <div className="pt-2 mt-1 border-t border-line flex justify-end gap-1">
          {/* T2028: a long list is ordered by a sort first, then touched up by dragging */}
          {onSortToManual && (
            <button data-sort-to-manual="1"
              onClick={async () => {
                setSortPanelOpen(false);
                if (await onSortToManual()) handleSortingChange([{ id: '__manual__', desc: false }]);
              }}
              title="Store the rows in the order you see now as the manual order. Everyone who uses this order sees it. Undo takes it back."
              className="flex items-center gap-1 text-xs text-fg-faint hover:text-fg-2 cursor-pointer transition-colors px-2 py-1">
              <ListOrdered size={12} /> Save as manual order
            </button>
          )}
          {onManualOrderReset && sorting.some(r => r.id === '__manual__') && (
            <button
              onClick={() => { onManualOrderReset(); setSortPanelOpen(false); }}
              title="Clear this record's saved order; rows fall back to the global sort"
              className="flex items-center gap-1 text-xs text-fg-faint hover:text-fg-2 cursor-pointer transition-colors px-2 py-1">
              <RotateCcw size={12} /> Reset manual order
            </button>
          )}
          <button
            onClick={() => { if (hasUserSort) { resetUserSort(); setSortPanelOpen(false); } }}
            className={'flex items-center gap-1 text-xs transition-colors px-2 py-1 ' + (hasUserSort ? 'text-fg-faint hover:text-fg-2 cursor-pointer' : 'text-fg-faint cursor-default')}>
            <RotateCcw size={12} /> Reset to default
          </button>
        </div>
      </div>
    </SmartPortal>
  );
}
