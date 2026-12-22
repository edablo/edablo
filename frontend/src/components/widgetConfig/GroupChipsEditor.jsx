// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/GroupChipsEditor.jsx
// T1244: the designer's list of subtotal chips for a grouped table.
//
// Deliberately the same tile recipe as BadgesTab / ButtonsTab / UserFiltersTab
// (SetupTile + grip + expand), so a designer who has configured section badges
// already knows how this works. What it is NOT is a second editor over the
// badges' config: a badge is a SECTION setting (section.header.badges[]) fetched
// from the server, a chip is a VIEW setting (typeConfig.groupChips[]) computed
// from rows in memory. They share the pill they draw (components/AggPill) and
// nothing else -- two editors writing one key is the shape that produced T1221
// and T1242.
//
// StatTileConfig is not reused here either, and that is the point: a tile picks a
// SOURCE (table + filters), while a chip is handed its rows by the group it sits
// on. The only questions left are which column, which aggregation, and how it
// should read.
import { useState } from 'react';
import { ChevronDown, ChevronRight, Trash2, GripVertical } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, arrayMove, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import IconPickerButton from '../IconPicker';
import ColorRulesEditor from '../../widgets/StatTile/ColorRulesEditor';
import { aggsForUidt, AGG_LABELS } from '../table/AggregationPicker';
import { MAX_GROUP_CHIPS } from '../table/GroupChips';
import { F, FS, RolePicker, SetupGroup, SetupRow, SetupTile, Toggle } from './PanelPrimitives';

const genId = () => Math.random().toString(36).slice(2, 8);

// "Records" is offered first and needs no column: it is the row count the header
// already shows, but with a name and an icon of the designer's choosing
// ("Invoices", "Items"), which is what turns a bare 13 into a sentence.
const COUNT_OPT = { value: 'count_records', label: 'Records (count)' };

// AGG_LABELS is the footer's dictionary and knows nothing about the fieldless
// row count, which exists only here -- without this the collapsed row read
// "count_records", the raw key, in a list where every neighbour read "Sum".
const aggLabel = (a) => (a === 'count_records' ? 'Records' : (AGG_LABELS[a] || a));

const newChip = () => ({ id: genId(), fieldId: '', agg: 'count_records',
                         label: '', showLabel: true, icon: null, colorRules: [],
                         visibleTo: [], ownerOnly: false });

// `distribution` is dropped on purpose: it answers with a map of values, and a
// chip has room for exactly one number.
function aggOptionsFor(uidt) {
  return [COUNT_OPT, ...aggsForUidt(uidt)
    .filter(a => a !== 'distribution')
    .map(a => ({ value: a, label: AGG_LABELS[a] || a }))];
}

function ChipRow({ chip, fields, expanded, onToggle, onChange, onRemove }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: chip.id });
  const dragStyle = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.5 : 1 };

  const fieldless = chip.agg === 'count_records';
  const col = fields.find(f => f.id === chip.fieldId);
  const uidt = col?.uidt ?? '';
  const aggOpts = aggOptionsFor(uidt);
  // A saved aggregation the current column can no longer do (the field's type
  // changed under it) must stay VISIBLE in the list rather than silently reading
  // as whatever sits first -- otherwise the panel shows a setting the table is
  // not using.
  if (!aggOpts.some(o => o.value === chip.agg)) {
    aggOpts.push({ value: chip.agg, label: aggLabel(chip.agg) + ' (unavailable)' });
  }

  // With no label the row still has to identify itself, so fall back to the
  // column, then the icon name -- three rows all reading "unnamed" is a list
  // that tells you nothing about which is which.
  const preview = (chip.label || '').trim()
    || (fieldless ? 'Records' : (col?.label || ''))
    || chip.icon || 'unnamed';

  return (
    <SetupTile
      innerRef={setNodeRef}
      style={dragStyle}
      expanded={expanded}
      header={<>
        <button {...attributes} {...listeners} title="Drag to reorder" aria-label="Drag to reorder subtotal"
          className="shrink-0 cursor-grab active:cursor-grabbing text-fg-faint hover:text-fg-2 transition-colors">
          <GripVertical size={14} className="shrink-0" />
        </button>
        <button onClick={onToggle} className="shrink-0 text-fg-muted hover:text-fg transition-colors">
          {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <span className="text-xs text-fg-2 truncate flex-1">{preview}</span>
        <span className="text-2xs text-fg-faint shrink-0">{aggLabel(chip.agg)}</span>
        <button onClick={onRemove} className="p-1 text-fg-faint hover:text-red-500 transition-colors"
          aria-label="Remove subtotal">
          <Trash2 size={14} />
        </button>
      </>}
    >
      {expanded && (
        <div className="space-y-3">
          <F label="Column">
            <FS
              value={fieldless ? '' : (chip.fieldId ?? '')}
              onChange={fid => {
                const u = fields.find(f => f.id === fid)?.uidt ?? '';
                const opts = aggOptionsFor(u).filter(o => o.value !== 'count_records');
                // Re-point rather than keep an aggregation the new column cannot
                // do: Sum on a text column is not a setting, it is a blank chip.
                // The fallback is NOT "whatever is first" -- that is `empty`, and
                // picking Amount only to be shown how many of its cells are blank
                // is an answer to a question nobody asked. Sum where the column
                // can be summed, otherwise how many rows have a value.
                const keep = opts.some(o => o.value === chip.agg) ? chip.agg
                  : (['sum', 'filled'].find(a => opts.some(o => o.value === a)) ?? opts[0]?.value ?? 'filled');
                onChange({ ...chip, fieldId: fid, agg: fid ? keep : 'count_records' });
              }}
              options={[{ value: '', label: '— no column (count rows) —' },
                        ...fields.map(f => ({ value: f.id, label: f.label }))]}
            />
          </F>
          <F label="Aggregation">
            <FS value={chip.agg ?? 'count_records'}
                onChange={a => onChange({ ...chip, agg: a, fieldId: a === 'count_records' ? '' : chip.fieldId })}
                options={fieldless ? [COUNT_OPT] : aggOpts} />
          </F>

          <SetupGroup label="Appearance">
            <div className="flex items-center gap-2">
              <IconPickerButton currentIcon={chip.icon ?? null}
                                onSelect={icon => onChange({ ...chip, icon })} />
              <input
                type="text"
                value={chip.label ?? ''}
                onChange={e => onChange({ ...chip, label: e.target.value })}
                placeholder="Label (e.g. Value EUR)"
                className="flex-1 min-w-0 text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"
              />
            </div>
            {/* The label is NAMED even when it is not SHOWN. Hiding the text must
                not destroy the meaning -- an icon-only chip still answers on
                hover, which is what keeps four icons in a row from becoming four
                unexplained numbers. */}
            <SetupRow label="Show label"
                      hint={(chip.label || '').trim()
                        ? 'Off: icon and number only; the label still shows on hover.'
                        : 'Give the chip a label to be able to hide it.'}>
              <Toggle checked={chip.showLabel !== false}
                      onChange={v => onChange({ ...chip, showLabel: v })} />
            </SetupRow>
          </SetupGroup>

          <SetupGroup label="Access">
            {/* The canonical RolePicker, the canonical {visibleTo, ownerOnly}.
                The hint is not decoration: without it this control reads as
                protection, and it is not -- see the note in GroupChips. */}
            <SetupRow label="Visible to roles"
                      hint="Keeps the header uncluttered for roles that do not need this number. To keep a value CONFIDENTIAL, restrict the field itself in Edit field — the server drops it there, and the chip then goes silent on its own.">
              <RolePicker title="Roles that see this subtotal"
                          value={{ visibleTo: chip.visibleTo, ownerOnly: chip.ownerOnly }}
                          onChange={v => onChange({ ...chip, visibleTo: v.visibleTo, ownerOnly: v.ownerOnly })} />
            </SetupRow>
          </SetupGroup>

          <SetupGroup label="Rules">
            {/* Same editor the tile and the section badge use, so the `hide`
                outcome means the same thing here: a chip that matches a hide rule
                draws nothing. That is what makes "show only the groups over
                budget" one setting instead of a feature. */}
            <ColorRulesEditor rules={chip.colorRules ?? []}
                              onChange={v => onChange({ ...chip, colorRules: v })} />
          </SetupGroup>
        </div>
      )}
    </SetupTile>
  );
}

/**
 * @param list    typeConfig.groupChips
 * @param fields  [{id, uidt, label}] -- the widget's columns, same source the
 *                grouping picker above uses
 */
export default function GroupChipsEditor({ list, onListChange, fields = [] }) {
  const arr = Array.isArray(list) ? list : [];
  const [expanded, setExpanded] = useState(null);
  const sensors = useDndSensors();
  const atCap = arr.length >= MAX_GROUP_CHIPS;

  const update = (id, next) => onListChange(arr.map(x => (x.id === id ? next : x)));
  const remove = (id) => { onListChange(arr.filter(x => x.id !== id)); if (expanded === id) setExpanded(null); };
  const add = () => { const c = newChip(); onListChange([...arr, c]); setExpanded(c.id); };
  const onDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = arr.findIndex(x => x.id === active.id);
    const to = arr.findIndex(x => x.id === over.id);
    if (from !== -1 && to !== -1) onListChange(arrayMove(arr, from, to));
  };

  return (
    <div className="space-y-1.5">
      {arr.length === 0 ? (
        <p className="text-xs text-fg-faint italic px-1">
          No subtotals. Each group header shows only its row count.
        </p>
      ) : (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
          <SortableContext items={arr.map(c => c.id)} strategy={verticalListSortingStrategy}>
            <div className="space-y-1.5">
              {arr.map(c => (
                <ChipRow
                  key={c.id} chip={c} fields={fields}
                  expanded={expanded === c.id}
                  onToggle={() => setExpanded(expanded === c.id ? null : c.id)}
                  onChange={next => update(c.id, next)}
                  onRemove={() => remove(c.id)}
                />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <button
        onClick={add}
        disabled={atCap}
        title={atCap ? `A group header shows at most ${MAX_GROUP_CHIPS} subtotals` : undefined}
        className={'flex items-center gap-1.5 text-xs px-1 py-1 '
          + (atCap ? 'text-fg-faint/50 cursor-not-allowed' : 'text-accent hover:text-accent-strong')}>
        <span className="text-sm" style={{ lineHeight: 0 }}>+</span> Add subtotal
      </button>
    </div>
  );
}
