// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ViewTabs.jsx
//
// [T881] The per-tab actions live in a RIGHT-CLICK menu, not in an inline icon
// cluster. The cluster (hide / settings / duplicate / delete) only appeared on
// hover, but its 80px of reserved padding (`pr-20`) did not: every tab in
// Designer carried a permanent hole on its right, so the strip read as a row of
// widely-spaced labels with gaps in between. Moving the actions into a context
// menu drops the reservation, and the tabs sit as tight in Designer as they do
// in Live. Same pattern as SidebarNavMenu (T849) and SectionedCanvas: a virtual
// floating-ui anchor at the cursor + SmartPortal.
//
// Two things deliberately survive the move: dnd-kit's PointerSensor ignores
// non-primary buttons, so right-click can never start a drag; and `hidden`
// stays legible without the eye icon because the tab itself renders
// line-through + opacity-40.
import { useState, useEffect } from 'react';
import { Eye, EyeOff, Settings2, Copy, Plus, Pencil } from 'lucide-react';
import { DndContext, closestCenter, DragOverlay } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, horizontalListSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import SvgIcon from './IconPicker/SvgIcon';
import ConfirmDelete from './ConfirmDelete';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { MenuSurface, MenuItem, MenuSeparator } from './MenuPrimitives';

// T960: the row markup moved to MenuPrimitives -- this file held a className
// string character-identical to SidebarNavMenu's.
function MenuItemRow({ icon, label, onClick }) {
  return <MenuItem icon={icon} onClick={onClick}>{label}</MenuItem>;
}

// ctx: { viewId, x, y, contextElement }. `canDelete` mirrors the old icon rule —
// the last remaining view has no delete affordance at all, rather than a
// disabled row that explains nothing.
function TabContextMenu({ ctx, view, canDelete, onClose, actions }) {
  useEscapeKey(onClose, !!ctx);
  if (!ctx || !view || !actions) return null;
  const anchor = {
    getBoundingClientRect: () => ({
      width: 0, height: 0, x: ctx.x, y: ctx.y,
      top: ctx.y, left: ctx.x, right: ctx.x, bottom: ctx.y,
    }),
    contextElement: ctx.contextElement,
  };
  const run = (fn) => () => { onClose(); fn?.(); };
  return (
    <SmartPortal anchor={anchor} placement="bottom-start" onClose={onClose}>
      <MenuSurface className="min-w-[180px]">
        <MenuItemRow icon={Pencil} label="Rename" onClick={run(actions.onRename)} />
        {actions.onConfigure && <MenuItemRow icon={Settings2} label="Settings" onClick={run(actions.onConfigure)} />}
        <MenuItemRow icon={Copy} label="Duplicate" onClick={run(actions.onDuplicate)} />
        <MenuSeparator />
        <MenuItemRow icon={view.hidden ? Eye : EyeOff} label={view.hidden ? 'Show view' : 'Hide view'}
          onClick={run(actions.onToggleHidden)} />
        {canDelete && (
          <ConfirmDelete
            resetKey={ctx.viewId}
            label="Delete view"
            size={12}
            onConfirm={() => { onClose(); actions.onDelete?.(); }}
            className="text-xs" style={{ gap: 8 }}
          />
        )}
      </MenuSurface>
    </SmartPortal>
  );
}

function SortableTab({ view, activeViewId, editMode, onSelect, startRename, renamingId, renameValue, setRenameValue, commitRename, onOpenCtx }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: view.id, disabled: !editMode });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.3 : 1 };
  const renaming = renamingId === view.id;
  return (
    // The rename input keeps the NATIVE context menu (cut/copy/paste is the only
    // sensible menu over a text field), so the handler stands down while the tab
    // is being renamed.
    <div ref={setNodeRef} style={style} {...(editMode ? attributes : {}) /* T684: a disabled sortable says aria-disabled, and a reader's tab is not disabled */}
      onContextMenu={editMode && !renaming ? (e) => { e.preventDefault(); e.stopPropagation(); onOpenCtx(view, e); } : undefined}
      className="relative flex items-center shrink-0">
      {renaming ? (
        <input autoFocus value={renameValue}
          onChange={e => setRenameValue(e.target.value)}
          onBlur={e => commitRename(view.id, e.target.value)}
          // T1239: Escape used to commit '' (hardcoded), wiping the tab name
          // instead of reverting it -- ViewTabsBar's Escape branch already
          // did this right (commit view.label back), this copy never got it.
          onKeyDown={e => { e.stopPropagation(); if (e.key === 'Enter') commitRename(view.id, renameValue); if (e.key === 'Escape') commitRename(view.id, view.label); }}
          style={{ width: Math.max(renameValue.length * 9 + 32, 140) + 'px' }}
          className="px-3 py-2 text-xs border-b-2 border-accent outline-none"
        />
      ) : (
        <button onClick={() => onSelect(view.id)} onDoubleClick={() => editMode && startRename(view)}
          {...(editMode ? listeners : {})}
          title={editMode ? 'Right-click for view options' : undefined}
          className={`px-4 py-2.5 text-xs font-medium border-b-2 transition-colors
            ${editMode ? 'cursor-grab active:cursor-grabbing' : ''}
            ${view.id === activeViewId ? 'border-accent text-accent' : 'border-transparent text-fg-muted hover:text-fg-2'}
            ${view.hidden ? 'line-through opacity-40' : ''}`}>
          {view.labelIcon && <SvgIcon id={view.labelIcon} size={14} className="inline-flex mr-1.5 -mt-0.5 align-middle text-fg-faint" />}
          {view.label}
        </button>
      )}
    </div>
  );
}

export default function ViewTabs({ views = [], activeId, onSelect, editMode = false, onAddView, onUpdateView, onRenameView, onDeleteView, onCopyView, onConfigureView, onReorderViews }) {
  const [renamingId, setRenamingId] = useState(null);
  const [renameValue, setRenameValue] = useState('');
  const [dragActiveId, setDragActiveId] = useState(null);
  const [ctx, setCtx] = useState(null);
  const sensors = useDndSensors();

  // Leaving Designer drops any in-flight menu / rename state, the same way
  // SidebarNav does — an open menu outliving edit mode would offer actions the
  // page can no longer perform.
  useEffect(() => { if (!editMode) { setCtx(null); setRenamingId(null); } }, [editMode]);

  function startRename(view) { setRenamingId(view.id); setRenameValue(view.label); }
  function commitRename(id, val) {
    const label = val.trim();
    // T1051: an empty view name commits. It used to be dropped silently, so the
    // rename simply appeared not to work. A nameless tab is still reachable --
    // it keeps its padding and its optional icon.
    onUpdateView?.(id, { label });
    if (!onUpdateView) onRenameView?.(id, label);
    setRenamingId(null);
  }
  function handleDragEnd({ active, over }) {
    setDragActiveId(null);
    if (!over || active.id === over.id) return;
    onReorderViews?.(arrayMove(views, views.findIndex(v => v.id === active.id), views.findIndex(v => v.id === over.id)));
  }
  const openCtx = (view, e) => setCtx({ viewId: view.id, x: e.clientX, y: e.clientY, contextElement: e.currentTarget });
  const closeCtx = () => setCtx(null);

  const ctxView = ctx ? views.find(v => v.id === ctx.viewId) : null;
  const ctxActions = ctxView ? {
    onRename: () => startRename(ctxView),
    onConfigure: onConfigureView ? () => onConfigureView(ctxView.id) : null,   // T684: a record tab has no settings window
    onDuplicate: () => onCopyView?.(ctxView.id),
    onToggleHidden: () => onUpdateView?.(ctxView.id, { hidden: !ctxView.hidden }),
    onDelete: () => onDeleteView?.(ctxView.id),
  } : null;

  const tabProps = { activeViewId: activeId, editMode, onSelect, startRename, renamingId, renameValue, setRenameValue, commitRename, onOpenCtx: openCtx };
  const dragView = views.find(v => v.id === dragActiveId);
  return (
    <div className="flex items-center border-b border-line px-4 bg-surface overflow-x-auto">
      <DndContext sensors={sensors} collisionDetection={closestCenter}
        onDragStart={({ active }) => { setCtx(null); setDragActiveId(active.id); }} onDragEnd={handleDragEnd}>
        <SortableContext items={views.map(v => v.id)} strategy={horizontalListSortingStrategy}>
          {views.map(view => <SortableTab key={view.id} view={view} {...tabProps} />)}
        </SortableContext>
        <DragOverlay>
          {dragView && <div className={"px-4 py-2.5 text-xs font-medium border-b-2 border-accent text-accent bg-popover shadow-menu rounded-t-lg" /* edablo-lint-allow-radius: drag ghost of a TAB -- control-sized, and only its top corners round, which is what makes it read as a tab. */}>{dragView.labelIcon && <SvgIcon id={dragView.labelIcon} size={14} className="inline-flex mr-1.5 -mt-0.5 align-middle" />}{dragView.label}</div>}
        </DragOverlay>
      </DndContext>
      {editMode && (
        <button onClick={onAddView} title="Add view"
          className="ml-2 flex items-center gap-1 px-3 py-2 text-xs text-fg-faint hover:text-accent transition-colors shrink-0">
          <Plus size={16} />
          <span>Add view</span>
        </button>
      )}
      {editMode && (
        <TabContextMenu ctx={ctx} view={ctxView} canDelete={views.length > 1}
          onClose={closeCtx} actions={ctxActions} />
      )}
    </div>
  );
}
