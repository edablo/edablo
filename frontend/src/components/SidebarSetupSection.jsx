// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarSetupSection.jsx
// E3 - one section card inside SidebarSetupModal. Section is sortable at top
// level; its subsections are sortable inside a nested SortableContext (cross-
// section moves are resolved by the modal's single DndContext onDragEnd).
// Per item: inline rename (local state + blur/Enter commit, ViewsManager pattern),
// icon (IconPicker), color (sections only), roles, visibility, duplicate, delete.
// Reuses IconPicker / sidebarColors / RolePicker - no reinvention.
import { useState, useEffect } from 'react';
import { useSortable, SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { GripVertical, ChevronDown, ChevronRight, Eye, EyeOff, Copy, Trash2, Plus, Smartphone } from 'lucide-react';
import IconPickerButton from './IconPicker';
import { RolePicker, InlineRename } from './widgetConfig/PanelPrimitives';
import { THUMB_MAX } from './sidebarDraft';   // T1534: the ceiling is stated once, beside the model

function NameInput({ value, onCommit, placeholder }) {
  // T1051: kept as a thin alias so this file's two call sites stay unchanged.
  // The behaviour (empty names commit) and the styling now live in ONE place.
  return <InlineRename value={value} onCommit={onCommit} placeholder={placeholder} />;
}

// T918 -> T1099: the badge + popover this file used to draw privately (icon,
// X/Y counter, "All roles" row over the chip strip) IS the canonical RolePicker
// now -- every other role gate in the app adopted this row's presentation. What
// stays here is only the storage adapter: the sidebar keeps "everyone" as
// visibleTo: null (not []), exactly as the entries it reads were saved.
function RoleSelector({ visibleTo, ownerOnly, onChange }) {
  return (
    <RolePicker value={{ visibleTo, ownerOnly }}
      onChange={(p) => onChange({ visibleTo: p.visibleTo?.length ? p.visibleTo : null, ownerOnly: !!p.ownerOnly })} />
  );
}

function DeleteBtn({ onDelete, title }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => { if (!armed) return; const t = setTimeout(() => setArmed(false), 2500); return () => clearTimeout(t); }, [armed]);
  return (
    <button title={armed ? 'Click again to delete' : title}
      onClick={() => { if (armed) onDelete(); else setArmed(true); }}
      className={'flex items-center justify-center w-6 h-6 rounded-lg flex-shrink-0 ' + (armed ? 'text-white bg-red-500' : 'text-fg-faint hover:text-red-500')}>
      <Trash2 size={14} />
    </button>
  );
}

const DropLine = ({ indent = 4 }) => (
  <div style={{ height: 2, marginLeft: indent, marginRight: 4, borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--accent)', boxShadow: '0 0 6px rgb(var(--accent-rgb) / 0.55)' }} />
);

function SubRow({ sub, onPatch, onDuplicate, onDelete, isSubDragging, showLineAbove, showLineBelow, thumbFull }) {
  const { attributes, listeners, setNodeRef, isDragging } = useSortable({ id: 'B:' + sub.id });
  const style = { opacity: isDragging ? 0.3 : (sub.hidden ? 0.4 : 1) };
  return (
    <>
      {showLineAbove && <DropLine indent={32} />}
      <div ref={setNodeRef} style={style}
        className="flex items-center gap-1 pl-8 pr-1 py-1 rounded-lg hover:bg-canvas">
        <button {...attributes} {...listeners} className="cursor-grab text-fg-faint hover:text-fg-muted flex-shrink-0" title="Reorder"><GripVertical size={12} /></button>
        <IconPickerButton currentIcon={sub.icon ?? null} onSelect={icon => onPatch({ icon })} size={14} />
        <NameInput value={sub.label} onCommit={label => onPatch({ label })} placeholder="Subsection" />
        <RoleSelector visibleTo={sub.visibleTo ?? null} ownerOnly={!!sub.ownerOnly} onChange={p => onPatch(p)} />
        {/* T1534: on the phone's bottom bar. The limit is refused HERE, where the
            fifth is switched on, and the control stays PRESENT and greyed rather
            than disappearing (DESIGN_style, T1123) -- with the reason in the
            title, because a control that simply stops responding teaches nothing.
            Turning one OFF is never blocked, or a full bar could not be changed. */}
        <button
          onClick={() => { if (sub.thumbBar || !thumbFull) onPatch({ thumbBar: !sub.thumbBar }); }}
          aria-pressed={!!sub.thumbBar}
          title={sub.thumbBar ? 'On the thumb bar - remove'
            : thumbFull ? `Thumb bar is full (${THUMB_MAX} of ${THUMB_MAX}) - remove one first`
            : 'Put on the phone thumb bar'}
          className={'flex items-center justify-center w-6 h-6 rounded-lg flex-shrink-0 '
            + (sub.thumbBar ? 'text-accent'
               : thumbFull ? 'text-fg-faint opacity-40 cursor-default'
               : 'text-fg-faint hover:text-fg-muted')}>
          <Smartphone size={12} />
        </button>
        <button onClick={() => onPatch({ hidden: !sub.hidden })} title={sub.hidden ? 'Hidden - show' : 'Visible - hide'}
          className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-muted flex-shrink-0">
          {sub.hidden ? <EyeOff size={12} /> : <Eye size={12} />}
        </button>
        <button onClick={onDuplicate} title="Duplicate" className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-muted flex-shrink-0"><Copy size={12} /></button>
        <DeleteBtn onDelete={onDelete} title="Delete subsection" />
      </div>
      {showLineBelow && <DropLine indent={32} />}
    </>
  );
}

export default function SidebarSetupSection({ sec, thumbFull, onPatch, onPatchSub, onAddSub, onDuplicate, onDelete, onDuplicateSub, onDeleteSub, draggingSubId, overSectionId, isSectionDragging, showLineAbove, showLineBelow, hoverSubId, defaultExpanded = false }) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const { attributes, listeners, setNodeRef } = useSortable({ id: 'S:' + sec.id });
  const style = { opacity: isSectionDragging ? 0.3 : 1 };
  const subs = sec.subs ?? [];
  const isDropTarget = !!(draggingSubId && !subs.some(s => s.id === draggingSubId));
  const sortableItems = subs.map(s => 'B:' + s.id);
  const isDraggingFromHere = !!(draggingSubId && subs.some(s => s.id === draggingSubId));
  const subInsertBeforeId = (() => {
    if (!draggingSubId || !hoverSubId) return null;
    const hovId = hoverSubId.startsWith('B:') ? hoverSubId.slice(2) : null;
    if (!hovId) return null;
    const ti = subs.findIndex(s => s.id === hovId);
    if (ti < 0) return null;
    if (isDraggingFromHere) {
      const fi = subs.findIndex(s => s.id === draggingSubId);
      if (fi < 0 || fi === ti) return null;
      if (fi > ti) return hoverSubId;
      return subs[ti + 1] ? ('B:' + subs[ti + 1].id) : '__SUBEND__';
    }
    return hoverSubId;
  })();
  return (
    <>
      {showLineAbove && <DropLine />}
      <div ref={setNodeRef} style={style} className={"rounded-xl border bg-surface " + (isDropTarget ? "border-accent/60 ring-2 ring-accent/20" : "border-line")}>
      <div className={'flex items-center gap-1 px-1.5 py-1.5 ' + (sec.hidden ? 'opacity-50' : '')}>
        <button {...attributes} {...listeners} className="cursor-grab text-fg-faint hover:text-fg-muted flex-shrink-0" title="Reorder"><GripVertical size={14} /></button>
        <button onClick={() => setExpanded(e => !e)} className="text-fg-faint hover:text-fg-2 flex-shrink-0" title={expanded ? 'Collapse' : 'Expand'}>
          {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <IconPickerButton currentIcon={sec.icon ?? null} onSelect={icon => onPatch({ icon })} />
        <NameInput value={sec.label} onCommit={label => onPatch({ label })} placeholder="Section" />
        <RoleSelector visibleTo={sec.visibleTo ?? null} ownerOnly={!!sec.ownerOnly} onChange={p => onPatch(p)} />
        <button onClick={() => onPatch({ hidden: !sec.hidden })} title={sec.hidden ? 'Hidden - show' : 'Visible - hide'}
          className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-muted flex-shrink-0">
          {sec.hidden ? <EyeOff size={14} /> : <Eye size={14} />}
        </button>
        <button onClick={onDuplicate} title="Duplicate section" className="flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-muted flex-shrink-0"><Copy size={14} /></button>
        <DeleteBtn onDelete={onDelete} title="Delete section" />
      </div>
      {expanded && (
        <div className="pb-1.5 pl-2 pr-1">
          <SortableContext items={sortableItems} strategy={verticalListSortingStrategy}>
            {subs.map((sub, idx) => (
              <SubRow key={sub.id} sub={sub} thumbFull={thumbFull}
                onPatch={f => onPatchSub(sub.id, f)}
                onDuplicate={() => onDuplicateSub(sub.id)}
                onDelete={() => onDeleteSub(sub.id)}
                isSubDragging={isDraggingFromHere && draggingSubId === sub.id}
                showLineAbove={subInsertBeforeId === 'B:' + sub.id}
                showLineBelow={subInsertBeforeId === '__SUBEND__' && idx === subs.length - 1} />
            ))}
          </SortableContext>
          <button onClick={onAddSub} className="flex items-center gap-1 text-2xs text-accent hover:text-accent-strong pl-2 py-1 mt-0.5">
            <Plus size={12} /> Add subsection
          </button>
        </div>
      )}
    </div>
    {showLineBelow && <DropLine />}
    </>
  );
}
