// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ButtonBarEditor.jsx
// T2057 S3: the designer for a record block's action-button BAR -- buttons and
// dropdowns in one list, in the left-to-right order they render, several
// dropdowns allowed. Each dropdown is a card with its own label and icon; open
// it and it holds its buttons, loose or in named groups (the S2 group frames:
// add a group once, drag buttons into it).
//
// Two drag levels, each its own sortable list: the bar (buttons + dropdown
// cards) and, inside every dropdown, its rows (buttons + group frames). Moving
// a button BETWEEN levels is the "Place" field in its editor (bar or a named
// dropdown) -- reliable, and visible on the button itself.
//
// The model is utils/buttonBar (normalize / serialize, every edit pure);
// the group rows inside a dropdown are utils/buttonGroups. The button row and
// the new-button factory come in as props from ButtonsTab, so this file never
// imports it back (no import cycle).
import { useState, useEffect } from 'react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { GripVertical, ChevronRight, ChevronDown, Trash2, FolderOpen, FolderPlus, Plus, ListPlus } from 'lucide-react';
import useDndSensors from '../../hooks/useDndSensors';
import IconPickerButton from '../IconPicker';
import IconDisplay from '../IconDisplay';
import { showToast } from '../../utils/toast';
import { HelpTip } from '../../help/HelpText';   // T2151
import { toRows, fromRows, moveRow, renameGroup, setGroupIcon, removeGroup, newGroupName } from '../../utils/buttonGroups';
import {
  normalizeBar, serializeBar, placeButton, setDropdownContent, patchDropdown,
  addDropdown, removeDropdown, moveOnBar, buttonsOf, barButtonKey, barDropdownKey,
} from '../../utils/buttonBar';

const ADD_BTN = 'flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border border-dashed border-line-2 text-fg-muted hover:border-accent hover:text-accent transition-colors';
const GRIP = 'text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0';
const INPUT = 'flex-1 min-w-0 text-xs font-medium px-1.5 py-1 rounded-lg border border-line bg-surface text-fg-2 focus:outline-none focus:border-accent';
const sortStyle = (transform, transition, isDragging) => ({
  transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1,
});

// S2: one group frame inside a dropdown. Name and icon are edited ONCE for every
// button in the group; the name commits on blur/Enter and a duplicate or empty
// name is refused (two groups with one name would render as one).
function SortableGroup({ row, count, onRename, onIcon, onRemove }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: row.id });
  const [draft, setDraft] = useState(row.name);
  useEffect(() => { setDraft(row.name); }, [row.name]);
  const commit = () => { if (draft.trim() !== row.name && !onRename(row.name, draft)) setDraft(row.name); };
  return (
    <div ref={setNodeRef} style={sortStyle(transform, transition, isDragging)}
      className="flex items-center gap-2 px-2 py-1.5 mt-2 rounded-lg border border-line-2 bg-surface-2">
      <span {...attributes} {...listeners} className={GRIP} style={{ lineHeight: 0 }}><GripVertical size={14} /></span>
      <IconPickerButton currentIcon={row.icon} onSelect={(icon) => onIcon(row.name, icon)} />
      {row.icon ? <IconDisplay iconName={row.icon} size={14} className="text-fg-muted shrink-0" /> : <FolderOpen size={14} className="text-fg-faint shrink-0" />}
      <input value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }}
        title="Group heading in the dropdown" className={INPUT} placeholder="Group name" />
      <span className="text-2xs text-fg-faint shrink-0" title="Buttons in this group">{count}</span>
      <button onClick={() => onRemove(row.name)} title="Remove the group (its buttons stay in the dropdown)"
        className="shrink-0 text-fg-faint hover:text-danger" style={{ lineHeight: 0 }}><Trash2 size={14} /></button>
    </div>
  );
}

// The inside of one dropdown: its loose buttons, then its group frames with
// their buttons -- sortable on their own, membership by position (S2).
function DropdownBody({ dd, buttons, onContent, ButtonRow, rowProps, onAddButton }) {
  const sensors = useDndSensors();
  const rows = toRows(buttons, dd.groups);
  const commit = (next) => { const r = fromRows(next); onContent(r.buttons, r.buttonGroups); };
  const onRename = (oldName, newName) => {
    const next = renameGroup(rows, oldName, newName);
    if (!next) { showToast('A group needs a name no other group in this dropdown has'); return false; }
    commit(next);
    return true;
  };
  const reorder = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const next = moveRow(rows, active.id, over.id);
    if (next !== rows) commit(next);
  };
  let inGroup = false;
  return (
    <div className="ml-4 pl-2 border-l-2 border-line-2 space-y-1.5 pt-1.5">
      {!rows.length && <p className="text-xs text-fg-faint italic px-1 py-1">Empty -- add a button, or pick this dropdown as a button’s Place.</p>}
      {rows.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorder}>
          <SortableContext items={rows.map(r => r.id)} strategy={verticalListSortingStrategy}>
            <div className="space-y-1.5">
              {rows.map(r => {
                if (r.kind === 'group') {
                  inGroup = true;
                  const at = rows.indexOf(r);
                  const end = rows.findIndex((x, i) => i > at && x.kind === 'group');
                  return (
                    <SortableGroup key={r.id} row={r} count={(end === -1 ? rows.length : end) - at - 1} onRename={onRename}
                      onIcon={(name, icon) => commit(setGroupIcon(rows, name, icon))}
                      onRemove={(name) => commit(removeGroup(rows, name))} />
                  );
                }
                const item = <ButtonRow key={r.id} id={r.id} btn={r.button} {...rowProps(r.button)} />;
                return inGroup ? <div key={r.id} className="ml-4 pl-2 border-l-2 border-line-2">{item}</div> : item;
              })}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <div className="flex flex-wrap gap-1.5">
        <button onClick={onAddButton} className={ADD_BTN}><Plus size={14} /> Add button</button>
        <button onClick={() => commit([...rows, { kind: 'group', id: 'grp::new', name: newGroupName(rows) }])}
          title="A named section of this dropdown -- drag buttons into it" className={ADD_BTN}>
          <FolderPlus size={14} /> Add group
        </button>
      </div>
    </div>
  );
}

// One dropdown on the bar: a sortable card with its label and icon (what the
// trigger shows), opened to edit what is inside.
function DropdownCard({ id, dd, count, open, onToggle, onPatch, onRemove, children }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} style={sortStyle(transform, transition, isDragging)}
      className="rounded-lg border border-line-2 bg-surface">
      <div className="flex items-center gap-2 px-2 py-1.5 bg-surface-2 rounded-lg">
        <span {...attributes} {...listeners} className={GRIP} style={{ lineHeight: 0 }}><GripVertical size={14} /></span>
        <button onClick={onToggle} className="text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRight size={14} style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        </button>
        <IconPickerButton currentIcon={dd.icon} onSelect={(icon) => onPatch({ icon: icon || '' })} />
        {dd.icon ? <IconDisplay iconName={dd.icon} size={14} className="text-fg-muted shrink-0" /> : <ChevronDown size={14} className="text-fg-faint shrink-0" />}
        <input value={dd.label} onChange={(e) => onPatch({ label: e.target.value })}
          title="Text on the dropdown button" className={INPUT} placeholder="Dropdown label (optional)" />
        <span className="text-2xs text-fg-faint shrink-0" title="Buttons in this dropdown">{count}</span>
        <button onClick={onRemove} title="Remove the dropdown (its buttons stay, back on the bar)"
          className="shrink-0 text-fg-faint hover:text-danger" style={{ lineHeight: 0 }}><Trash2 size={14} /></button>
      </div>
      {open && <div className="px-2 pb-2">{children}</div>}
    </div>
  );
}

export default function ButtonBarEditor({ list, owner, onOwnerPatch, meta, ButtonRow, newButton }) {
  const norm = normalizeBar(list, owner);
  const [expanded, setExpanded] = useState(null);    // the open button editor
  const [closed, setClosed] = useState(() => new Set());   // collapsed dropdown cards (open by default)
  const sensors = useDndSensors();
  const save = (next) => onOwnerPatch(serializeBar(next));

  const placements = [{ value: '', label: 'On the bar' },
    ...norm.dropdowns.map(d => ({ value: d.id, label: 'In dropdown: ' + (d.label || '(no label)') }))];
  const update = (b, nb) => {
    if ((nb.dropdown || '') !== (b.dropdown || '')) {
      const swapped = { ...norm, buttons: norm.buttons.map(x => (x.buttonId === b.buttonId ? { ...nb, dropdown: b.dropdown } : x)) };
      save(placeButton(swapped, b.buttonId, nb.dropdown || null));
      return;
    }
    save({ ...norm, buttons: norm.buttons.map(x => (x.buttonId === b.buttonId ? nb : x)) });
  };
  const remove = (b) => {
    save({ ...norm, buttons: norm.buttons.filter(x => x.buttonId !== b.buttonId), barOrder: norm.barOrder.filter(k => k !== barButtonKey(b)) });
    if (expanded === b.buttonId || expanded === barButtonKey(b)) setExpanded(null);
  };
  const rowProps = (b) => ({
    expanded, setExpanded, meta: { ...meta, placements },
    onChange: (nb) => update(b, nb), onRemove: () => remove(b),
  });
  const addToBar = () => {
    const b = newButton();
    save({ ...norm, buttons: [...norm.buttons, b], barOrder: [...norm.barOrder, barButtonKey(b)] });
    setExpanded(barButtonKey(b));
  };
  const addToDropdown = (ddId) => {
    const b = { ...newButton(), dropdown: ddId, visibility: 'dropdown' };
    save({ ...norm, buttons: [...norm.buttons, b] });
    setExpanded(b.buttonId);
  };
  const reorderBar = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const next = moveOnBar(norm, active.id, over.id);
    if (next !== norm) save(next);
  };
  const toggle = (ddId) => setClosed(s => { const n = new Set(s); if (n.has(ddId)) n.delete(ddId); else n.add(ddId); return n; });
  const byKey = new Map(norm.buttons.filter(b => !b.dropdown).map(b => [barButtonKey(b), b]));

  return (
    <div className="space-y-2">
      <p className="text-2xs text-fg-faint px-0.5">Left to right on the bar. Drag to reorder; open a dropdown to edit what is inside.<HelpTip id="buttons.barLayout" /></p>
      {!norm.barOrder.length && <p className="text-xs text-fg-faint italic px-1 py-2">No buttons yet.</p>}
      {norm.barOrder.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorderBar}>
          <SortableContext items={norm.barOrder} strategy={verticalListSortingStrategy}>
            <div className="space-y-1.5">
              {norm.barOrder.map(k => {
                if (k.startsWith('b:')) {
                  const b = byKey.get(k);
                  return b ? <ButtonRow key={k} id={k} btn={b} {...rowProps(b)} /> : null;
                }
                const dd = norm.dropdowns.find(d => barDropdownKey(d) === k);
                if (!dd) return null;
                const inside = buttonsOf(norm, dd.id);
                return (
                  <DropdownCard key={k} id={k} dd={dd} count={inside.length} open={!closed.has(dd.id)}
                    onToggle={() => toggle(dd.id)}
                    onPatch={(p) => save(patchDropdown(norm, dd.id, p))}
                    onRemove={() => save(removeDropdown(norm, dd.id))}>
                    <DropdownBody dd={dd} buttons={inside} ButtonRow={ButtonRow} rowProps={rowProps}
                      onContent={(bs, groups) => save(setDropdownContent(norm, dd.id, bs, groups))}
                      onAddButton={() => addToDropdown(dd.id)} />
                  </DropdownCard>
                );
              })}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <div className="flex flex-wrap gap-1.5">
        <button onClick={addToBar} className={ADD_BTN}><Plus size={14} /> Add button</button>
        <button onClick={() => save(addDropdown(norm))} title="A dropdown button on the bar, with its own label, icon and groups" className={ADD_BTN}>
          <ListPlus size={14} /> Add dropdown
        </button>
      </div>
    </div>
  );
}
