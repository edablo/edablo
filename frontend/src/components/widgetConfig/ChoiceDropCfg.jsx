// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ChoiceDropCfg.jsx -- T2275: the setup row of a CHOICE
// dropdown (utils/choiceDropdown). Twin of SortableDropItem in UserFiltersTab,
// kept in its own file because the body is different in kind: instead of one
// field's default value, a choice dropdown edits a short list of NAMED options,
// each a condition set written with the very FilterControl a filter tab uses --
// so a designer writes "In progress" here exactly as they would write a tab.
//
// One option is the default (what a new visitor, and the bar's Reset, gets).
// An option with no conditions narrows nothing -- that is how "Everything" is
// spelled, and the list says so next to it.

import { useState } from 'react';
import { useSortable } from '@dnd-kit/sortable';
import { ChevronRight, Eye, EyeOff, GripVertical, ListChecks, Plus, Trash2, ArrowUp } from 'lucide-react';
import { RolePicker, SetupTile, InlineRename } from './PanelPrimitives';
import FilterControl from '../FilterControl';
import IconPickerButton from '../IconPicker';
import IconDisplay from '../IconDisplay';
import { newChoiceId, CHOICE_CONDITION } from '../../utils/choiceDropdown';

const EMPTY_FILTERS = { logicalOperator: 'and', conditions: [] };
const NEW_OPTION_LABEL = 'New option';

// The default of a choice dropdown in the shape every other dropdown stores it:
// the runtime compares and resets through defaultCondition/defaultValue.
export const choiceDefaults = (choiceId) => ({ defaultCondition: CHOICE_CONDITION, defaultValue: choiceId ?? '' });

// A fresh choice dropdown: two options to start from, the first one the default
// and empty ("everything"), so adding it changes nothing until it is configured.
export function newChoiceDrop() {
  const all = newChoiceId();
  return {
    id: 'drop_' + Math.random().toString(36).slice(2, 7),
    label: 'Choice', choices: [{ id: all, label: 'All', filters: EMPTY_FILTERS },
      { id: newChoiceId(), label: NEW_OPTION_LABEL, filters: EMPTY_FILTERS }],
    ...choiceDefaults(all),
  };
}

function ChoiceRow({ ch, isDefault, first, tableId, onPatch, onDefault, onUp, onDelete }) {
  const [open, setOpen] = useState(false);
  const n = ch.filters?.conditions?.length ?? 0;
  return (
    <div className="border border-line rounded-lg bg-surface">
      <div className="flex flex-wrap items-center gap-1.5 px-2 py-1">
        <button onClick={() => setOpen(o => !o)} className="text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRight size={12} style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }}/>
        </button>
        <InlineRename value={ch.label} onCommit={label => onPatch({ label })} placeholder="Option name"
          selectDefaults={NEW_OPTION_LABEL} className="text-xs text-fg-2 !min-w-[8rem]"/>
        <span className="text-xs text-fg-faint shrink-0">{n ? `${n} cond.` : 'no filter (all rows)'}</span>
        <button onClick={onDefault} title={isDefault ? 'Default option' : 'Set as default option'}
          className={'shrink-0 text-2xs font-medium uppercase tracking-wide px-1.5 py-0.5 rounded-lg whitespace-nowrap '
            + (isDefault ? 'text-accent bg-accent-bg' : 'text-fg-faint hover:text-fg-2')}>
          {isDefault ? 'Default' : 'Set default'}
        </button>
        {!first && (
          <button onClick={onUp} title="Move up" className="shrink-0 text-fg-faint hover:text-fg-2" style={{ lineHeight: 0 }}><ArrowUp size={12}/></button>
        )}
        <button onClick={onDelete} disabled={isDefault} title={isDefault ? 'The default option cannot be removed' : 'Remove option'}
          className="shrink-0 text-fg-faint hover:text-danger disabled:opacity-30" style={{ lineHeight: 0 }}><Trash2 size={12}/></button>
      </div>
      {open && (
        <div className="px-2 pb-2">
          <FilterControl tableId={tableId} value={ch.filters ?? EMPTY_FILTERS} onChange={v => onPatch({ filters: v })}/>
        </div>
      )}
    </div>
  );
}

export default function SortableChoiceDropItem({ id, drop, expandedDrop, setExpandedDrop, updateDrop, deleteDrop, tableId }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = { transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1 };
  const isExp = expandedDrop === id;
  const choices = drop.choices || [];
  const setChoices = (next) => updateDrop(id, { choices: next });
  const patch = (cid, p) => setChoices(choices.map(c => (c.id === cid ? { ...c, ...p } : c)));
  const up = (i) => { const n = [...choices]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; setChoices(n); };
  const add = () => setChoices([...choices, { id: newChoiceId(), label: NEW_OPTION_LABEL, filters: EMPTY_FILTERS }]);
  const perms = { visibleTo: drop.visibleTo, ownerOnly: drop.ownerOnly };
  const setPerms = (p) => updateDrop(id, {
    visibleTo: (Array.isArray(p.visibleTo) && p.visibleTo.length) ? p.visibleTo : undefined,
    ownerOnly: p.ownerOnly ? true : undefined,
  });
  return (
    <SetupTile wrap innerRef={setNodeRef} style={style} expanded={isExp}
      dim={drop.hidden === true ? 'opacity-50' : ''}
      header={<>
        <span {...attributes} {...listeners} className="text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0" style={{ lineHeight: 0 }}><GripVertical size={14}/></span>
        <button onClick={() => setExpandedDrop(isExp ? null : id)} className="text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRight size={14} style={{ transform: isExp ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }}/>
        </button>
        <IconPickerButton onSelect={icon => updateDrop(id, { icon })}/>
        {drop.icon && <IconDisplay iconName={drop.icon} size={14} className="text-accent shrink-0"/>}
        {drop.icon && <button data-tap onClick={() => updateDrop(id, { icon: null })} title="Remove icon" className="shrink-0 flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
        <InlineRename value={drop.label} onCommit={label => updateDrop(id, { label })} placeholder="Dropdown label" className="text-xs text-fg-2 !min-w-[8rem]"/>
        <span className="text-xs text-fg-faint shrink-0 inline-flex items-center gap-1"><ListChecks size={12}/>{choices.length} options</span>
        <RolePicker title="Visible to roles" value={perms} onChange={setPerms} helpId="filters.hiddenDropdown" />
        <button data-tap onClick={() => updateDrop(id, { hidden: !drop.hidden })}
          title={drop.hidden ? 'Hidden for everyone — its filter and default value do not apply (click to show)' : 'Visible (click to hide)'}
          className="shrink-0 flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-2">
          {drop.hidden ? <EyeOff size={14}/> : <Eye size={14}/>}
        </button>
        <button onClick={() => deleteDrop(id)} className="shrink-0 text-fg-faint hover:text-danger" style={{ lineHeight: 0 }}><Trash2 size={14}/></button>
      </>}
    >
      {isExp && (
        <div className="space-y-1.5">
          <p className="text-xs text-fg-faint">Options — each one is a filter, like a tab. The viewer picks one by name.</p>
          {choices.map((ch, i) => (
            <ChoiceRow key={ch.id} ch={ch} first={i === 0} tableId={tableId}
              isDefault={String(drop.defaultValue ?? '') === String(ch.id)}
              onPatch={p => patch(ch.id, p)}
              onDefault={() => updateDrop(id, choiceDefaults(ch.id))}
              onUp={() => up(i)}
              onDelete={() => setChoices(choices.filter(c => c.id !== ch.id))}/>
          ))}
          <button onClick={add} className="flex items-center gap-1 text-xs text-accent hover:text-accent-strong font-medium"><Plus size={12}/> Add option</button>
        </div>
      )}
    </SetupTile>
  );
}
