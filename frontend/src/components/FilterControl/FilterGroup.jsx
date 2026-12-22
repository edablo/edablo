// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/FilterGroup.jsx
import { useDroppable } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import ConditionRow from './ConditionRow';
import { genId } from './utils';
import { Plus, GripVertical, Trash2 } from 'lucide-react';

const PlusIcon  = () => <Plus size={12} />;

const DragDots  = (props) => <div {...props} className="flex items-center justify-center w-5 h-7 shrink-0 text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing"><GripVertical size={14} /></div>;

const TrashIcon = () => <Trash2 size={14} />;

// Orange drop-indicator line — replaces full ItemPreview ghost
const DropLine = () => (
  <div className="flex items-start gap-1.5 py-0.5">
    <div className="w-11 shrink-0" />
    <div className="flex-1 min-w-0 h-0.5 rounded-full bg-accent" />
  </div>
);

function SortableItem({ id, children }) {
  const { attributes, listeners, setNodeRef, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} style={{ opacity: isDragging ? 0 : 1 }}>
      {children({ dragHandleProps: { ...attributes, ...listeners } })}
    </div>
  );
}

export default function FilterGroup({ group, fields, tableId, sourceFields, sourceTableId, onChange, onDelete, depth, dragHandleProps, dragState, issueById = {}, variables = [], formulaSafe = false, visibilitySafe = false }) {
  const groupId = group.id || 'root';
  const isOr = group.logicalOperator === 'or';
  const { setNodeRef } = useDroppable({ id: groupId });
  const { activeId, dragOver, activeItem } = dragState || {};
  const draggingGroup     = activeItem?.type === 'group';

  const isTarget          = !!(activeId && dragOver?.containerId === groupId);
  const isCrossTarget     = isTarget && !group.conditions.some(c => c.id === activeId);
  const isGroupDropTarget = !!(activeId && dragOver?.overId === groupId);
  // While dragging a whole group, never show the orange "insert into" box — a
  // group only reorders among its siblings (indicator = the before/after line).
  const showHighlight     = depth > 0 && !draggingGroup && (isCrossTarget || isGroupDropTarget);

  // Index of dragged item within THIS group (-1 = item originates from another group)
  const activeIdxInGroup  = activeId ? group.conditions.findIndex(c => c.id === activeId) : -1;

  function update(fn) { onChange({ ...group, conditions: fn(group.conditions) }); }
  function addCond()  { update(cs => [...cs, { id: genId(), type: 'condition', field: '', fieldUidt: '', operator: 'eq', value: '' }]); }
  function addGroup() { update(cs => [...cs, { id: genId(), type: 'group', logicalOperator: 'and', conditions: [] }]); }
  function updateChild(id, next) { update(cs => cs.map(c => c.id === id ? next : c)); }
  function deleteChild(id)       { update(cs => cs.filter(c => c.id !== id)); }
  function toggleLogic()         { onChange({ ...group, logicalOperator: isOr ? 'and' : 'or' }); }

  const logicCls = 'text-xs font-semibold px-1.5 py-0.5 rounded-lg border cursor-pointer select-none transition-colors '
    + (isOr ? 'bg-purple-50 text-purple-600 border-purple-200 hover:bg-purple-100'
             : 'bg-info-bg text-blue-600 border-blue-200 hover:bg-blue-100');

  const wrapCls = depth > 0
    ? `border rounded-lg p-2 space-y-1 transition-colors ${showHighlight ? 'border-accent bg-accent-bg/40' : 'border-line bg-canvas/50'}`
    : 'space-y-1';

  return (
    <div ref={setNodeRef} className={wrapCls}>
      {depth > 0 && dragHandleProps && (
        <div className="flex items-center gap-1 mb-0.5">
          <DragDots {...dragHandleProps} />
          <span className="text-xs text-fg-faint select-none">Group</span>
          {onDelete && (
            <button onClick={onDelete} className="ml-auto p-1.5 text-fg-faint hover:text-red-400 transition-colors" title="Delete group">
              <TrashIcon />
            </button>
          )}
        </div>
      )}
      {group.conditions.length === 0 && (
        (!draggingGroup && (isCrossTarget || isGroupDropTarget))
          ? <DropLine />
          : <div className="flex items-center justify-between py-1.5 px-2 border border-dashed border-line rounded-lg">
              <span className="text-xs text-fg-faint">No conditions yet</span>
              {onDelete && (
                <button onClick={onDelete} className="p-1.5 text-fg-faint hover:text-red-400 transition-colors" title="Delete group">
                  <TrashIcon />
                </button>
              )}
            </div>
      )}
      <SortableContext id={groupId} items={group.conditions.map(c => c.id)} strategy={verticalListSortingStrategy}>
        {group.conditions.map((cond, i) => {
          // Condition drags: line around a hovered condition (not over a group — a
          // condition drops INTO a group). Group drags: line around a hovered
          // sibling group (its own droppable OR anything inside it via containerId).
          const isCondHover  = !draggingGroup && isTarget && dragOver?.overId === cond.id && cond.id !== activeId && cond.type !== 'group';
          const isGroupHover = draggingGroup && cond.type === 'group' && cond.id !== activeId
                               && (dragOver?.overId === cond.id || dragOver?.containerId === cond.id);
          const isHoveredOver = isCondHover || isGroupHover;
          const isSameGroup   = activeIdxInGroup !== -1;
          // Drag from below (higher index → lower index): item lands BEFORE hovered → show line above
          const showBefore = isHoveredOver && isSameGroup && activeIdxInGroup > i;
          // Drag from above (lower index → higher index) OR cross-group: item lands AFTER hovered → show line below
          const showAfter  = isHoveredOver && (!isSameGroup || activeIdxInGroup < i);
          return (
            <div key={cond.id}>
              {showBefore && <DropLine />}
              <div className="flex items-start gap-1.5 py-0.5">
                <div className="w-11 shrink-0 flex items-center justify-end" style={{ paddingTop: '7px' }}>
                  {i === 0
                    ? <span className="text-xs text-fg-faint">Where</span>
                    : <span className={logicCls} onClick={toggleLogic}>{isOr ? 'OR' : 'AND'}</span>}
                </div>
                <div className="flex-1 min-w-0">
                  <SortableItem id={cond.id}>
                    {({ dragHandleProps: dh }) =>
                      cond.type === 'group'
                        ? <FilterGroup group={cond} fields={fields} tableId={tableId} sourceFields={sourceFields} sourceTableId={sourceTableId} onChange={n => updateChild(cond.id, n)}
                            onDelete={() => deleteChild(cond.id)}
                            depth={depth + 1} dragHandleProps={dh} dragState={dragState} issueById={issueById} variables={variables} formulaSafe={formulaSafe} visibilitySafe={visibilitySafe} />
                        : <ConditionRow condition={cond} fields={fields} tableId={tableId} sourceFields={sourceFields} sourceTableId={sourceTableId}
                            onChange={n => updateChild(cond.id, n)}
                            onDelete={() => deleteChild(cond.id)} dragHandleProps={dh} issue={issueById[cond.id]} variables={variables} formulaSafe={formulaSafe} visibilitySafe={visibilitySafe} />
                    }
                  </SortableItem>
                </div>
              </div>
              {showAfter && <DropLine />}
            </div>
          );
        })}
      </SortableContext>
      {isGroupDropTarget && group.conditions.length > 0 && (depth === 0 || !draggingGroup) && <DropLine />}
      <div className="flex gap-3 pt-1 pl-12">
        <button onClick={addCond} className="flex items-center gap-1 text-xs text-accent hover:text-accent-strong font-medium">
          <PlusIcon /> Add condition
        </button>
        {depth === 0 && (
          <button onClick={addGroup} className="flex items-center gap-1 text-xs text-fg-faint hover:text-fg-2">
            <PlusIcon /> Add group
          </button>
        )}
      </div>
    </div>
  );
}
