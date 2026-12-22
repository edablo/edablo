// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/GroupPanel.jsx
// Grouping configuration popover for the Table widget. Extracted from TableGrid.jsx (Step 10).
import { useState } from 'react';
import SmartPortal from '../SmartPortal';
import SortableRow from './SortableRow';
import { USER_GROUP_UNSET } from './constants';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import { GripVertical, Trash2, RotateCcw } from 'lucide-react';
import { dirLabel } from '../../utils/sortDirLabels';   // T1093 S2

export default function GroupPanel({ curUG, groupableVis, schemaMapRef, setUG, userGroupingState, setUserGrouping, setGroupPanelOpen, groupBtnRef }) {
  // T1093 S2: _GN/_GD were a drifted copy of the designer's sets (no Rollup, no
  // FormulaDate), so the same field could read "A→Z" here and "1→9" in the
  // widget config. One vocabulary now, in utils/sortDirLabels.
  const getGDir = g => dirLabel(schemaMapRef.current[g.fieldId]?.uidt ?? '', g.desc);
  const sensors = useDndSensors();
  const [q, setQ] = useState('');
  const activeIds = new Set(curUG.map(g => g.fieldId));
  const inactiveCols = groupableVis.filter(c => !activeIds.has(c.id));
  const shownInactive = inactiveCols.filter(c => !q || (c.label || '').toLowerCase().includes(q.toLowerCase()));
  const handleDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oi = curUG.findIndex(g => g.fieldId === active.id);
    const ni = curUG.findIndex(g => g.fieldId === over.id);
    if (oi !== -1 && ni !== -1) setUG(arrayMove(curUG, oi, ni));
  };
  return (
    <SmartPortal anchor={groupBtnRef} onClose={() => setGroupPanelOpen(false)}>
      <div className="bg-popover border border-line rounded-xl shadow-menu py-1" style={{ minWidth: 200, width: 'max-content' }}>
        <div className="px-2 pt-1 pb-1.5 border-b border-line">
          <input autoFocus value={q} onChange={e => setQ(e.target.value)} placeholder="Search fields..."
            className="w-full text-xs px-2 py-1 border border-line rounded-lg outline-none focus:border-accent bg-surface" />
        </div>
        <div style={{ maxHeight: 360, overflowY: 'auto' }}>
          {curUG.length > 0 && (
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
              <SortableContext items={curUG.map(g => g.fieldId)} strategy={verticalListSortingStrategy}>
                {curUG.map((g, idx) => (
                  <SortableRow key={g.fieldId} id={g.fieldId}>
                    {listeners => (
                      <div className="flex items-center px-3 py-1 hover:bg-accent-bg group/rule transition-colors">
                        <span {...listeners} className="text-fg-faint hover:text-fg-faint mr-2 cursor-grab shrink-0" style={{ lineHeight:0 }}>
                          <GripVertical size={14} />
                        </span>
                        <span className="flex-1 text-xs text-fg-2 whitespace-nowrap">{g.fieldName}</span>
                        <button
                          onClick={e => { e.stopPropagation(); setUG(curUG.map((x, i) => i === idx ? { ...x, desc: !x.desc } : x)); }}
                          className="text-xs text-fg-faint hover:text-accent ml-4 mr-2 whitespace-nowrap transition-colors shrink-0">
                          {getGDir(g)}
                        </button>
                        {/* T758: named group -- TableToolbar renders this panel inline
                            (no portal), so a bare `group-hover:` matched the canvas
                            <section> and every rule showed its delete button at once. */}
                        <button
                          onClick={e => { e.stopPropagation(); setUG(curUG.filter((_, i) => i !== idx)); }}
                          className="text-fg-faint hover:text-red-400 shrink-0 opacity-0 pointer-events-none group-hover/rule:opacity-100 group-hover/rule:pointer-events-auto focus-visible:opacity-100 focus-visible:pointer-events-auto [@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto transition-opacity" style={{ lineHeight:0 }}>
                          <Trash2 size={12} />
                        </button>
                      </div>
                    )}
                  </SortableRow>
                ))}
              </SortableContext>
            </DndContext>
          )}
          {curUG.length > 0 && inactiveCols.length > 0 && (
            <div style={{ height:1, background:'var(--surface-2)', margin:'4px 0' }} />
          )}
          {shownInactive.map(col => (
            <div key={col.id}
              className="flex items-center px-3 py-1 hover:bg-accent-bg cursor-pointer transition-colors"
              onClick={() => setUG([...curUG, { fieldId: col.id, fieldName: col.label, defaultCollapsed: false, desc: false }])}>
              <span className="flex-1 text-xs text-fg-2 whitespace-nowrap">{col.label}</span>
            </div>
          ))}
        </div>
        <div className="pt-2 mt-1 border-t border-line flex justify-end">
          <button
            onClick={() => { if (userGroupingState !== USER_GROUP_UNSET) { setUserGrouping(USER_GROUP_UNSET); setGroupPanelOpen(false); } }}
            className={'flex items-center gap-1 text-xs transition-colors px-2 py-1 ' + (userGroupingState !== USER_GROUP_UNSET ? 'text-fg-faint hover:text-fg-2 cursor-pointer' : 'text-fg-faint cursor-default')}>
            <RotateCcw size={12} /> Reset to default
          </button>
        </div>
      </div>
    </SmartPortal>
  );
}
