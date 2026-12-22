// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ProdTreeDisplayCfg.jsx
// T2243: the production tree's "View display" chapter -- where the hierarchy comes
// from, which fields are operations (and in what order), and how the tree is drawn.
// The operation list is the widget's whole model: its ORDER is the order work is
// done in, "Parallel" puts an operation on the same stage as the one above it.
import { useState } from 'react';
import { ArrowUp, ArrowDown, Trash2, Plus, Wand2, GripVertical } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, useSortable, arrayMove, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import useDndSensors from '../../../hooks/useDndSensors';
import { useBrMeta } from '../../../hooks/useBrMeta';
import { Select } from '../../FieldPrimitives';
import { F, FI, SetupGroup, Seg, ToggleRow, EMPTY_OPTION } from '../PanelPrimitives';
import { labelFieldOptions } from '../labelFieldOptions';
import HeightModeControl from '../HeightModeControl';
import { LayoutPicker } from '../MasterDetailConfig';   // round 4: the same record-layout picker every other widget uses
import ColorSwatchGrid from '../../ColorSwatchGrid';
import IconPickerButton from '../../IconPicker';
import { selfLinkFields } from './HierarchyCfg';
import { detectOperations, isOrderOperation, orderStateMap, counterList, operationIcon, markerOf, simpleRowsOf, PT_GROUP_TEXT, PT_ELEMENT_WORDS, PT_STATUS_TABS, PT_PERSON_PREFIX,
  PT_ORDER_WORDS, PT_ORDER_WORD_KEYS, PT_PERSON_WORDS, PT_PERSON_WORD_KEYS, statusTabOf } from '../../../widgets/ProdTree/prodTreeModel';
import FilterControl from '../../FilterControl';   // round 6: "Skip rows where" = the same condition builder as a widget filter
import { operationColor, PROD_TREE_START_DEPTH } from '../../../widgets/ProdTree/operationColor';

const VIEWS = [{ value: 'simple', label: 'Simple' }, { value: 'advanced', label: 'Advanced' }, { value: 'work', label: 'By operation' }];   // T2250
// T2250 round 4: how an operation is marked on screen and on paper. Icon is the default
// (also for a widget saved before the setting existed): no coloured pallets on the hall yet.
// T2250 round 6: how the Simple view's opened operation reads -- groups of elements (each line says it is one) or the elements themselves.
const SIMPLE_ROWS = [{ value: 'group', label: 'Group by assembly' }, { value: 'elements', label: 'List elements' }];
const listText = v => (Array.isArray(v) ? v.join(', ') : '');
const textList = t => String(t || '').split(',').map(x => x.trim()).filter(Boolean);
const SKIP_MODES = [{ value: 'grey', label: 'Greyed container' }, { value: 'hide', label: 'Hide, children up a level' }];
const MARKERS = [{ value: 'icon', label: 'Icon' }, { value: 'color', label: 'Colour' }, { value: 'iconColor', label: 'Icon in colour' }];
const COUNTER_HINT = {
  start: 'Everything before it is done, this operation is not. Never on an order.',
  waiting: 'Something before it is not done yet (an order not delivered waits too).',
  done: 'Elements done, of all that carry the operation (the Simple rows always show it).',
  pct: 'The same as a percentage.',
  inOrder: 'Not done and on an outgoing order, waiting for the contractor.',
  check: 'Marked done while the parts below are not (the warning marker).',
};
const LAYOUTS = [{ value: 'chart', label: 'Tree' }, { value: 'outline', label: 'Outline' }];
const DEPTHS = [
  { value: '0', label: 'Top assembly only' }, { value: '1', label: 'One level open' },
  { value: '2', label: 'Two levels open' }, { value: '3', label: 'Three levels open' }, { value: '99', label: 'Everything open' },
];
const S = ({ v, o, opts }) => <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
const icoBtn = 'rounded-lg border border-line h-7 w-7 shrink-0 flex items-center justify-center text-fg-2 hover:bg-surface-2 disabled:opacity-40 cursor-pointer';

// T2505: the names Detect looks for, in the words set below ("Order field words").
const orderFieldName = (words, k) => {
  const w = (words && words[k]) || PT_ORDER_WORDS[k];
  return k === 'sent' ? '<operation>' + w : w + '<operation>';
};

function OperationRow({ op, i, n, fieldOpts, marker, words, onChange, onMove, onRemove }) {
  const [pick, setPick] = useState(false);
  const label = op.label || fieldOpts.find(f => f.value === op.fieldId)?.label || '';
  return (
    <div className="rounded-lg border border-line p-1.5 space-y-1.5" data-pt-op={op.id}>
      <div className="flex items-center gap-1">
        <span data-pt-op-icon={operationIcon({ icon: op.icon, label })} title={'Icon' + (marker === 'color' ? ' (used with Icon / Icon in colour)' : '')}
          className={marker === 'color' ? 'opacity-50' : ''}>
          <IconPickerButton currentIcon={operationIcon({ icon: op.icon, label })} onSelect={v => onChange({ icon: v })} />
        </span>
        <button type="button" data-tap onClick={() => setPick(p => !p)} title={'Colour' + (marker === 'icon' ? ' (used with Colour / Icon in colour)' : '')} aria-label="Colour"
          className={'h-7 w-7 shrink-0 rounded-lg border border-line cursor-pointer' + (marker === 'icon' ? ' opacity-50' : '')} style={{ background: operationColor(op) }} />
        <div className="min-w-0 flex-1"><FI value={op.label} onChange={v => onChange({ label: v })} placeholder="Operation name" /></div>
        <button type="button" data-tap className={icoBtn} disabled={i === 0} onClick={() => onMove(-1)} title="Earlier"><ArrowUp size={14} /></button>
        <button type="button" data-tap className={icoBtn} disabled={i === n - 1} onClick={() => onMove(1)} title="Later"><ArrowDown size={14} /></button>
        <button type="button" data-tap className={icoBtn} onClick={onRemove} title="Remove"><Trash2 size={14} /></button>
      </div>
      {pick && <ColorSwatchGrid value={op.color || ''} pinned={operationColor({ hue: op.hue })} onChange={hex => { onChange({ color: hex }); setPick(false); }} />}
      <div className="grid grid-cols-2 gap-1.5">
        <S v={op.fieldId} o={v => onChange({ fieldId: v })} opts={fieldOpts} />
        <S v={op.statusFieldId} o={v => onChange({ statusFieldId: v })} opts={fieldOpts} />
      </div>
      {i > 0 && (
        <label className="flex items-center gap-2 text-2xs text-fg-2 cursor-pointer">
          <input type="checkbox" checked={!!op.parallel} onChange={e => onChange({ parallel: e.target.checked })} />
          Parallel with the operation above
        </label>
      )}
      <label className="flex items-center gap-2 text-2xs text-fg-2 cursor-pointer" title='A purchase, not shop work: it shows its done / total only and is never marked "can start"'>
        <input type="checkbox" data-pt-op-order checked={isOrderOperation(op, op.label || fieldOpts.find(f => f.value === op.fieldId)?.label)} onChange={e => onChange({ order: e.target.checked })} />
        This is an order (a purchase), not shop work
      </label>
      {isOrderOperation(op, op.label || fieldOpts.find(f => f.value === op.fieldId)?.label) && (
        <div className="space-y-1" data-pt-op-orderfields>
          <div className="text-2xs text-fg-muted">Ordered when this field is filled · order status · order number (all optional; left empty,
            {' '}&quot;{orderFieldName(words, 'sent')}&quot;, &quot;{orderFieldName(words, 'status')}&quot; and &quot;{orderFieldName(words, 'number')}&quot; are found by name)</div>
          <div className="grid grid-cols-3 gap-1.5">
            <S v={op.sentFieldId || ''} o={v => onChange({ sentFieldId: v })} opts={fieldOpts} />
            <S v={op.orderStatusFieldId || ''} o={v => onChange({ orderStatusFieldId: v })} opts={fieldOpts} />
            <S v={op.orderNoFieldId || ''} o={v => onChange({ orderNoFieldId: v })} opts={fieldOpts} />
          </div>
        </div>
      )}
      {!isOrderOperation(op, op.label || fieldOpts.find(f => f.value === op.fieldId)?.label) && (
        <div className="space-y-1" data-pt-op-personfield>
          {/* T2271: who does it -- a link to the people table; left empty, "<prefix><operation>" is found by name. */}
          <div className="text-2xs text-fg-muted">Person field (optional; left empty, the person prefix + the operation name is found by name)</div>
          <S v={op.personFieldId || ''} o={v => onChange({ personFieldId: v || undefined })} opts={fieldOpts} />
        </div>
      )}
    </div>
  );
}

// T2250 round 2: the counters -- a checkbox each, dragged into the order they are shown in.
// Round 5 (the maintainer's addendum: the view is for any company): each counter's own label and icon,
// the default shown as the placeholder / picked icon until one is set.
function CounterRow({ c, onToggle, onEdit }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: c.key });
  return (
    <div ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.5 : 1 }}
      data-pt-counter-cfg={c.key} className="flex items-center gap-2 rounded-lg border border-line px-1.5 py-1 text-xs text-fg-2 bg-surface">
      <button type="button" {...attributes} {...listeners} title="Drag to reorder" aria-label={'Drag to reorder ' + c.label}
        className="shrink-0 cursor-grab active:cursor-grabbing text-fg-faint hover:text-fg-2"><GripVertical size={14} /></button>
      <input type="checkbox" checked={c.on} onChange={e => onToggle(e.target.checked)} title={COUNTER_HINT[c.key]} aria-label={c.defaultLabel} />
      <span title="Icon"><IconPickerButton currentIcon={c.icon} onSelect={v => onEdit({ icon: v === c.defaultIcon ? null : v })} /></span>
      <div className="min-w-0 flex-1" title={COUNTER_HINT[c.key]}><FI value={c.label === c.defaultLabel ? '' : c.label} onChange={v => onEdit({ label: v })} placeholder={c.defaultLabel} /></div>
    </div>
  );
}
function CountersCfg({ value, onChange }) {
  const list = counterList(value);
  const sensors = useDndSensors();
  const save = next => onChange(next.map(x => ({ key: x.key, on: x.on,
    ...(x.label && x.label !== x.defaultLabel ? { label: x.label } : {}), ...(x.icon && x.icon !== x.defaultIcon ? { icon: x.icon } : {}) })));
  const edit = (key, p) => save(list.map(x => (x.key === key ? { ...x, label: 'label' in p ? (p.label || x.defaultLabel) : x.label, icon: 'icon' in p ? (p.icon || x.defaultIcon) : x.icon } : x)));
  const onDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = list.findIndex(x => x.key === active.id); const to = list.findIndex(x => x.key === over.id);
    if (from !== -1 && to !== -1) save(arrayMove(list, from, to));
  };
  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      <SortableContext items={list.map(x => x.key)} strategy={verticalListSortingStrategy}>
        <div className="space-y-1" data-pt-counters-cfg>
          {list.map(c => <CounterRow key={c.key} c={c} onToggle={on => save(list.map(x => (x.key === c.key ? { ...x, on } : x)))} onEdit={p => edit(c.key, p)} />)}
        </div>
      </SortableContext>
    </DndContext>
  );
}

// Round 8: which values of the outgoing order's status mean what. Five lists, comma
// separated; an untouched list shows (and uses) the default. Stored as typeConfig.orderStates.
const ORDER_BUCKETS = [
  ['notOrdered', 'Not ordered yet', 'No order, or one still being prepared, offered or cancelled.'],
  ['ordered', 'Ordered', 'Sent to the supplier, not delivered yet.'],
  ['toCheck', 'Delivered, to check', ''],
  ['completed', 'Order completed', 'Shown as "ordered, not ticked" while the row itself is not marked done.'],
  ['problem', 'Problem', 'Marked with the red warning.'],
];
function OrderStatesCfg({ value, onChange }) {
  const map = orderStateMap(value);
  const set = (key, text) => onChange({ ...(value || {}), [key]: text.split(',').map(x => x.trim()).filter(Boolean) });
  return (
    <div className="space-y-1.5" data-pt-orderstates>
      {ORDER_BUCKETS.map(([key, label, hint]) => (
        <F key={key} label={label} hint={hint} children={<FI value={map[key].join(', ')} onChange={v => set(key, v)} placeholder="status values, comma separated" />} />
      ))}
      <div className="text-2xs text-fg-muted">A status that is in none of the lists reads &quot;not ordered&quot; and is named in the chip&apos;s tooltip as unmapped.
        {value && <button type="button" data-tap className="ml-2 text-accent cursor-pointer" onClick={() => onChange(null)}>Back to the defaults</button>}</div>
    </div>
  );
}

export default function ProdTreeDisplayCfg({ c, ch, fullBleed = false }) {
  const { fields } = useBrMeta(c.tableId);
  if (!c.tableId) return <p className="text-xs text-fg-faint">Pick a table in the Data chapter first.</p>;
  const opt = f => ({ value: f.id, label: f.title });
  const parentOpts = [EMPTY_OPTION, ...selfLinkFields(fields, c.tableId).map(opt)];
  const typeOpts = [{ value: '', label: 'Any row with children' }, ...fields.filter(f => f.uidt === 'SingleSelect').map(opt)];
  const fieldOpts = [EMPTY_OPTION, ...fields.map(opt)];
  const ops = Array.isArray(c.operations) ? c.operations : [];
  const setOps = next => ch({ operations: next });
  const patch = (i, p) => setOps(ops.map((o, j) => (j === i ? { ...o, ...p } : o)));
  const move = (i, d) => { const next = [...ops]; const [x] = next.splice(i, 1); next.splice(i + d, 0, x); setOps(next); };
  // Detect keeps what is already listed (matched by field) and adds the rest in the default order.
  const detect = () => {
    const have = new Set(ops.map(o => o.fieldId));
    setOps([...ops, ...detectOperations(fields).filter(o => !have.has(o.fieldId))]);
  };
  // T2250: the operation the By operation view opens on (by the same key the widget uses).
  const workOpts = [{ value: '', label: c.allTabLabel || 'Everything' },
    ...ops.map(o => ({ value: String(o.id || o.fieldId), label: o.label || fields.find(f => f.id === o.fieldId)?.title || o.fieldId }))];
  const add = () => setOps([...ops, { id: 'op_' + Date.now().toString(36), label: '', fieldId: '', statusFieldId: '', parallel: false, hue: ops.length }]);
  return (
    <div className="space-y-3">
      <SetupGroup label="Structure">
        <F label="Parent field" children={<S v={c.parentFieldId} o={v => ch({ parentFieldId: v })} opts={parentOpts} />}
          hint="The link from a row to the assembly it belongs to (a link to the same table)." />
        <F label="Assemblies are rows where" children={<S v={c.typeFieldId} o={v => ch({ typeFieldId: v })} opts={typeOpts} />} />
        {c.typeFieldId && <F label="…equals" children={<FI value={c.assemblyValue} onChange={v => ch({ assemblyValue: v })} placeholder="e.g. Assembly" />}
          hint="A row that has children is an assembly too. Other rows are parts: they are counted inside their assembly, not drawn on their own." />}
        <F label="Name starts with" children={<S v={c.labelLeadFieldId} o={v => ch({ labelLeadFieldId: v })} opts={labelFieldOptions(fields, '— nothing —')} />}
          hint="A field in front of the name, e.g. the project code on a page over every project: B02 · 1.3.1 · HEB. Leave empty on a project card." />
        <F label="Assembly name" children={<S v={c.labelFieldId} o={v => ch({ labelFieldId: v })} opts={labelFieldOptions(fields)} />} />
        <F label="…followed by" children={<S v={c.label2FieldId} o={v => ch({ label2FieldId: v })} opts={labelFieldOptions(fields, '— nothing —')} />}
          hint="A second field shown after the name, e.g. the number and then the part name." />
        <F label="…or, when that is empty" children={<S v={c.labelFallbackFieldId} o={v => ch({ labelFallbackFieldId: v })} opts={labelFieldOptions(fields, '— nothing —')} />}
          hint="Stands in for the second field on rows where it is blank, e.g. the drawing number when the part name was never filled in." />
        <F label="Project" children={<S v={c.projectFieldId} o={v => ch({ projectFieldId: v })} opts={labelFieldOptions(fields, '— one group —')} />}
          hint="By operation view: the work list is grouped by this field, e.g. the project code of a BOM row. Leave empty on a project card." />
        <F label="Picture" children={<S v={c.thumbFieldId} o={v => ch({ thumbFieldId: v })} opts={[{ value: '', label: '— none —' }, ...fields.filter(f => f.uidt === 'Attachment').map(opt)]} />}
          hint="An attachment field: its first file is shown small next to every assembly, larger on hover or click." />
      </SetupGroup>
      <SetupGroup label="Operations" help="prodtree.operations" aux={
        <span className="flex items-center gap-1">
          <button type="button" data-tap onClick={detect} className="inline-flex items-center gap-1 text-2xs text-accent cursor-pointer" title='Finds every field that has a sibling named "<field> status"'><Wand2 size={12} />Detect</button>
          <button type="button" data-tap onClick={add} className="inline-flex items-center gap-1 text-2xs text-accent cursor-pointer"><Plus size={12} />Add</button>
        </span>}>
        <p className="text-2xs text-fg-faint leading-relaxed">In the order the work is done. Each operation is a field that says it applies (not empty) and a status field that says it is finished.</p>
        <F label="Operation marker" children={<Seg value={markerOf(c.opMarker)} onChange={v => ch({ opMarker: v })} options={MARKERS} />}
          hint="How an operation is marked in every view, on tabs, tiles and paper: its icon, its colour (e.g. the pallet colour on the hall) or its icon in its colour. Pick each one per operation below." />
        {ops.map((o, i) => (
          <OperationRow key={o.id || i} op={o} i={i} n={ops.length} fieldOpts={fieldOpts} marker={markerOf(c.opMarker)} words={c.orderWords}
            onChange={p => patch(i, p)} onMove={d => move(i, d)} onRemove={() => setOps(ops.filter((_, j) => j !== i))} />
        ))}
        <F label="Finished when the status is" children={<FI value={c.doneValue} onChange={v => ch({ doneValue: v })} placeholder="any value" />}
          hint="Leave empty when any filled status means finished." />
        <F label="Skip rows where" hint="Rows matching this are counted nowhere and nothing waits for them (they keep their place in the tree), e.g. standard parts taken from own stock. Empty = every row counts."
          children={<div data-pt-skip-cfg><FilterControl tableId={c.tableId} value={c.skipRowsWhere ?? null} onChange={v => ch({ skipRowsWhere: v && v.conditions && v.conditions.length ? v : undefined })} /></div>} />
        {c.skipRowsWhere && c.skipRowsWhere.conditions && c.skipRowsWhere.conditions.length > 0 && (
          <F label="A skipped assembly" children={<div data-pt-skip-mode><Seg value={c.skipMode === 'hide' ? 'hide' : 'grey'} onChange={v => ch({ skipMode: v === 'hide' ? 'hide' : undefined })} options={SKIP_MODES} /></div>}
            hint="Greyed container: drawn as an empty card with the text below, its sub-assemblies under it. Hide: not drawn at all, its sub-assemblies move up a level (the machine under a hall becomes the top of its branch). Counting is the same either way." />
        )}
        {c.skipRowsWhere && c.skipRowsWhere.conditions && c.skipRowsWhere.conditions.length > 0 && c.skipMode !== 'hide' && (
          <F label="A skipped assembly says" children={<FI value={c.skipLabel} onChange={v => ch({ skipLabel: v || undefined })} placeholder="Not applicable" />}
            hint="An assembly whose own row is skipped is drawn greyed with this text instead of its operations (e.g. a hall or a customer's machine that is not ours to make). Its sub-assemblies show as usual." />
        )}
      </SetupGroup>
      {ops.some(o => isOrderOperation(o, o.label || fields.find(f => f.id === o.fieldId)?.title)) && (
        <SetupGroup label="Order states">
          <div className="text-2xs text-fg-muted">An order operation reads where the order stands from its order status field (per operation above; found by name when not picked). These lists say which status value means what.</div>
          <OrderStatesCfg value={c.orderStates || null} onChange={v => ch({ orderStates: v || undefined })} />
          <F label="Counts as done when the order status is" children={<FI value={listText(c.orderDoneStates)} onChange={v => ch({ orderDoneStates: textList(v) })} placeholder="status values, comma separated" />}
            hint="The order operation is finished when every order of the row is in one of these, even if its own status was never ticked. Empty = only its own status counts." />
          <F label="Ignore orders whose status is" children={<FI value={listText(c.orderIgnoreStates)} onChange={v => ch({ orderIgnoreStates: textList(v) })} placeholder="status values, comma separated" />}
            hint="Such an order does not count; a row whose every order is one of these is left out of the order operation. Empty = every order counts." />
        </SetupGroup>
      )}
      <SetupGroup label="Operation bar">
        <p className="text-2xs text-fg-faint leading-relaxed">
          The bar of operation tabs on top of every view: the second line of each tab shows the ticked counters, in this order (drag to reorder),
          each with its icon; the name is its tooltip. Counted in elements (rows), per operation. The same setting on a page and on a record card.
        </p>
        <CountersCfg value={c.counters || null} onChange={v => ch({ counters: v })} />
        <F label="First tab" children={<FI value={c.allTabLabel || ''} onChange={v => ch({ allTabLabel: v })} placeholder="Everything" />}
          hint="The tab that shows every operation." />
        <ToggleRow label="Hide operations with nothing left to do" on={c.tilesHideZero !== false} set={v => ch({ tilesHideZero: v })} />
      </SetupGroup>
      <SetupGroup label="Status tabs and person">
        {/* T2271: the legend became clickable status tabs; "Only what can start" is the "Can start" tab. */}
        <p className="text-2xs text-fg-faint leading-relaxed">
          Under the operation bar: one tab per state of an element in an operation, each with its count for the picked operation and person.
          Problem = a problem with the order, or a step ticked done while what is below it is not.
        </p>
        <F label="Opens on the status" children={<S v={statusTabOf(c.defaultStatus)} o={v => ch({ defaultStatus: v })} opts={PT_STATUS_TABS.map(t => ({ value: t.key, label: t.label }))} />}
          hint="The viewer picks another; the choice is remembered in their browser." />
        <F label="Tab names" hint="Empty = the default shown in grey." children={
          <div className="grid grid-cols-2 gap-1" data-pt-status-labels>
            {PT_STATUS_TABS.map(t => <FI key={t.key} value={(c.statusLabels && c.statusLabels[t.key]) || ''} placeholder={t.label}
              onChange={v => { const nx = { ...(c.statusLabels || {}) }; if (v && v.trim()) nx[t.key] = v; else delete nx[t.key]; ch({ statusLabels: Object.keys(nx).length ? nx : undefined }); }} />)}
          </div>} />
        <F label="Person field prefix" children={<FI value={c.personPrefix || ''} onChange={v => ch({ personPrefix: v || undefined })} placeholder={PT_PERSON_PREFIX} />}
          hint="A shop operation's person field (a link to the people table) is found by this prefix + the operation name, unless picked on the operation. With a person chosen on the bar, operations without such a field are hidden." />
        <F label="Order field words" children={<div className="grid grid-cols-3 gap-1" data-pt-order-words>
            {PT_ORDER_WORD_KEYS.map(k => <FI key={k} value={(c.orderWords && c.orderWords[k]) || ''} placeholder={PT_ORDER_WORDS[k]}
              onChange={v => { const nx = { ...(c.orderWords || {}) }; if (v) nx[k] = v; else delete nx[k]; ch({ orderWords: Object.keys(nx).length ? nx : undefined }); }} />)}
          </div>}
          hint="How the fields next to an order operation are named: the ending of the sent field, and the start of the order status and order number fields. Each is found as the operation name with these words." />
        <F label="Person filter words" children={<div className="grid grid-cols-3 gap-1">
            {PT_PERSON_WORD_KEYS.map(k => <FI key={k} value={(c.personLabels && c.personLabels[k]) || ''} placeholder={PT_PERSON_WORDS[k]}
              onChange={v => { const nx = { ...(c.personLabels || {}) }; if (v && v.trim()) nx[k] = v; else delete nx[k]; ch({ personLabels: Object.keys(nx).length ? nx : undefined }); }} />)}
          </div>}
          hint="The person filter in the top filter row: its name, the viewer's own entry, and the entry for nobody assigned. It lists every candidate of the operations' person field, so that field's picker filter (e.g. only people still working) decides who is offered." />
      </SetupGroup>
      <SetupGroup label="Layout">
        <F label="Opens as" children={<Seg value={VIEWS.some(x => x.value === c.defaultView) ? c.defaultView : 'simple'} onChange={v => ch({ defaultView: v })} options={VIEWS} />}
          hint="Simple: one line per operation with a bar. Advanced: the tree of assemblies. By operation: every element that still needs one operation, grouped by project. The viewer can switch any way." />
        <F label="Opens on the tab" children={<S v={c.workOperation || ''} o={v => ch({ workOperation: v })} opts={workOpts} />}
          hint="The operation tab picked when the widget opens, in every view. The viewer picks another on the bar; the choice is remembered in their browser." />
        <F label="Rows in Simple" children={<Seg value={simpleRowsOf(c.simpleRows)} onChange={v => ch({ simpleRows: v })} options={SIMPLE_ROWS} />}
          hint="What an opened operation shows: one line per assembly, marked as a group and opening onto its elements, or every element on its own line." />
        {simpleRowsOf(c.simpleRows) === 'group' && (
          <>
            <F label="Group line" children={<FI value={c.groupText || ''} onChange={v => ch({ groupText: v })} placeholder={PT_GROUP_TEXT} />}
              hint="{name} = the assembly (opens its record), {count} = its elements, {elements} = the word below." />
            <F label="Element word (one / many)" children={
              <div className="flex gap-1">
                <FI value={c.elementWord || ''} onChange={v => ch({ elementWord: v })} placeholder={PT_ELEMENT_WORDS[0]} />
                <FI value={c.elementsWord || ''} onChange={v => ch({ elementsWord: v })} placeholder={PT_ELEMENT_WORDS[1]} />
              </div>} />
            <F label="Group icon" children={<IconPickerButton currentIcon={c.groupIcon || 'Layers'} onSelect={v => ch({ groupIcon: v === 'Layers' ? undefined : v })} />} />
          </>
        )}
        <F label="Advanced view drawn as" children={<Seg value={c.layout === 'outline' ? 'outline' : 'chart'} onChange={v => ch({ layout: v })} options={LAYOUTS} />} />
        <F label="Advanced view on open" children={<S v={String(c.startDepth ?? PROD_TREE_START_DEPTH)} o={v => ch({ startDepth: Number(v) })} opts={DEPTHS} />} />
        <ToggleRow label="A click on an operation lists its records" on={c.clickToRecords !== false} set={v => ch({ clickToRecords: v })} />
        <F label="Open records with" children={<LayoutPicker tableId={c.tableId} value={c.recordLayoutId} onChange={v => ch({ recordLayoutId: v })} />}
          hint="A click on an assembly's name or picture, or on a row of a list, opens that record in this layout." />
        {!c.recordLayoutId && (
          <p className="text-2xs text-warn leading-relaxed" data-pt-open-hint>
            No layout picked: names, pictures and rows are not clickable. Pick one above — a default layout is never used.
          </p>
        )}
        <HeightModeControl c={c} ch={ch} defaultAuto fullBleed={fullBleed} />
      </SetupGroup>
    </div>
  );
}
