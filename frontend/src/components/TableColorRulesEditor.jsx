// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TableColorRulesEditor.jsx
// Conditional color rules for row-based views (Table, List, Calendar, Kanban,
// Gallery, Miniatures, Timeline). Two independent CHANNELS:
//   - leftBorder : ordered list of rules -> the row's 3px left border
//   - background : ordered list of rules -> the row's background tint
// Each channel is an ORDERED list evaluated FIRST-MATCH-WINS (top -> bottom):
// the first rule whose FilterControl conditions match the row sets the color and
// evaluation stops. Rules with no conditions are inactive (skipped). Drag the
// grip to reorder -> that changes which color wins when two rules overlap.
//
// Data model (per channel): [{ id, color, conditions:{logicalOperator,conditions[]}, blink? }]
// T773 S2: `blink` (optional, default off) makes the rule's colour pulse instead
// of sitting still — the background swings to transparent, the left border to
// transparent. Set by the designer in the swatch popover, next to the colour it
// belongs to; the runtime reads it through resolveChannelColor/channelBlinkStyle.
// Legacy single rule { color, conditions } is normalized to a 1-element list on
// read (normList); the runtime matcher (_normRules/matchRule in
// tableHelpers) accepts both shapes so old persisted configs keep working with
// no migration.
// T276: each channel also carries an optional single-select FALLBACK stored as
// sibling keys colorRules.<channel>Field / <channel>FieldLabel (kept OUTSIDE the
// rules array so normList and the legacy shapes stay untouched). Runtime:
// resolveChannelColor in tableHelpers -- rules win, the option color catches
// every row no rule matched.

import { useState, useRef, useEffect } from 'react';
import { Copy, ClipboardPaste, Check, Plus, Trash2, GripVertical, Zap, ChevronRight } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import SmartPortal from './SmartPortal';
import FilterControl from './FilterControl';
import SearchableSelect from './SearchableSelect';
import StaleFieldNote from './widgetConfig/StaleFieldNote';
import { SetupTile } from './widgetConfig/PanelPrimitives';
import { getBrFields } from '../api/baserow';
import { FieldTypeIcon } from '../utils/fieldTypeIcon';
import { mixWithWhite, ROW_BG_DIM_RATIO } from '../utils/chipColors';
import { CATEGORICAL_PALETTE, CATEGORICAL_BRAND, categoricalTone } from '../utils/categoricalColors';
import { Toggle } from './widgetConfig/PanelPrimitives';   // T1492: the switch this file used to draw itself

const PALETTE = [...CATEGORICAL_PALETTE, CATEGORICAL_BRAND,
  '#fca5a5','#fdba74','#fde68a','#bbf7d0','#bfdbfe','#e9d5ff', // edablo-lint-allow-literal (pastel row for row tints — deliberately light, not toned)
];

const EMPTY_FILTER = { logicalOperator: 'and', conditions: [] };
const CLIP_KEY = 'edablo_color_clip';
const BORDER_DEFAULT = '#f47c20'; // brand orange (literal — color-rule swatches are categorical, not tenant-accent)
const BG_DEFAULT     = '#fef3c7';

const genId = () => 'cr_' + Math.random().toString(36).slice(2, 9);

// Normalize a persisted channel (undefined | legacy object | array) to an array
// of rules with stable ids (needed for React keys + dnd reorder).
function normList(channel) {
  if (!channel) return [];
  const arr = Array.isArray(channel) ? channel : [channel];
  return arr.map(r => ({
    id: r.id || genId(),
    color: r.color ?? '#3b82f6',
    conditions: r.conditions ?? EMPTY_FILTER,
    // T773 S2: carried through explicitly — normList REBUILDS every rule, so a
    // key it does not name is silently dropped on the next save. Spread only
    // when true, so configs that never used it stay clean.
    ...(r.blink ? { blink: true } : {}),
  }));
}

// previewMix: when true, swatches show the pastel tint that will actually render
// (mixWithWhite at ROW_BG_DIM_RATIO — same transform as rowBgColor for the
// Background channel), so the picker is WYSIWYG instead of showing full
// saturation while the row renders pastel. The stored/onChange value is always
// the raw hue — only the on-screen preview is dimmed.
function Swatch({ color: stored, onChange, previewMix = false, blink = false, onBlink }) {
  const color = categoricalTone(stored);   // T954: shown as the row draws it
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  const preview = (c) => previewMix ? mixWithWhite(c, ROW_BG_DIM_RATIO) : c;

  return (
    <div className="relative shrink-0">
      <button ref={btnRef} onClick={() => setOpen(o => !o)}
        title="Pick colour"
        className="w-7 h-7 rounded-lg border-2 border-line-2 hover:border-line-2 transition-colors shadow-sm"
        style={{ background: preview(color) }} />
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div className="bg-surface border border-line rounded-xl shadow-menu p-3">
          <div className="grid grid-cols-8 gap-1.5">
            {PALETTE.map(c => (
              <button key={c}
                onClick={() => { onChange(c); setOpen(false); }}
                className={'w-6 h-6 rounded-lg border-2 transition-all ' + (color === c ? 'border-line-2 scale-110' : 'border-transparent hover:scale-105')}
                style={{ background: preview(c) }} />
            ))}
          </div>
          <div className="mt-2 flex items-center gap-2">
            <label className="text-xs text-fg-muted">Custom</label>
            <input type="color" value={color}
              onChange={e => onChange(e.target.value)}
              className="w-8 h-6 rounded-lg border border-line cursor-pointer p-0" />
            {previewMix && (
              <span className="w-6 h-6 rounded-lg border border-line shrink-0" title="Preview on row"
                style={{ background: preview(color) }} />
            )}
          </div>
          {onBlink && (
            <div className="mt-2 pt-2 border-t border-line flex items-center gap-2">
              <label className="text-xs text-fg-muted flex-1">Blinking</label>
              <Toggle checked={blink} onChange={onBlink}
                title={blink ? 'This colour pulses' : 'This colour sits still'} />
            </div>
          )}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}

// One draggable color rule: grip + swatch + condition-count badge + delete, then
// its FilterControl. Empty conditions => "inactive" (matches no row).
//
// T1051 (the maintainer 2026-08-17): COLLAPSED by default, and the surfaces were inverted
// -- the header carried the grey and the body the white, which is the opposite of
// every other tile in the setup panels. Now it is the house recipe: border on the
// wrapper, white on the header row you grab and open, surface-2 on the body, lift
// while open. The collapse is what actually answers the nesting complaint: a
// channel card holding N rule cards each holding a FilterControl is three frames
// deep no matter how it is coloured, so the fix is to stop showing all of them at
// once rather than to keep shaving borders.
function SortableRule({ rule, onColor, onConditions, onRemove, onBlink, tableId, previewMix, expanded, onToggle }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: rule.id });
  const style = { transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1 };
  const n = rule.conditions?.conditions?.length ?? 0;

  return (
    <SetupTile innerRef={setNodeRef} style={style} expanded={expanded}
      header={<>
        <span {...attributes} {...listeners} title="Drag to reorder"
          className="text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0" style={{ lineHeight: 0 }}>
          <GripVertical size={14} />
        </span>
        <button onClick={onToggle} title={expanded ? 'Collapse' : 'Expand'}
          aria-expanded={expanded} aria-label={expanded ? 'Collapse rule' : 'Expand rule'}
          className="shrink-0 text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRight size={14} style={{ transform: expanded ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        </button>
        <Swatch color={rule.color} onChange={onColor} previewMix={previewMix} blink={rule.blink === true} onBlink={onBlink} />
        {rule.blink && (
          <span title="Blinking" className="shrink-0 text-accent" style={{ lineHeight: 0 }}><Zap size={12} /></span>
        )}
        {n > 0
          ? <span className="text-2xs px-1.5 py-0.5 rounded-full bg-accent-bg text-accent-strong font-medium">{n} condition{n !== 1 ? 's' : ''}</span>
          : <span className="text-2xs px-1.5 py-0.5 rounded-full bg-surface-2 text-fg-faint">inactive</span>}
        <span className="flex-1" />
        <button onClick={onRemove} title="Remove rule" className="shrink-0 text-fg-faint hover:text-red-400" style={{ lineHeight: 0 }}>
          <Trash2 size={14} />
        </button>
      </>}
    >
      <FilterControl
        value={rule.conditions ?? EMPTY_FILTER}
        onChange={onConditions}
        tableId={tableId}
      />
      {n === 0 && (
        <p className="text-2xs text-fg-faint mt-1">Add at least one condition to activate this rule.</p>
      )}
    </SetupTile>
  );
}

// T276: per-channel "Color by single-select" footer -- the field acts as the
// channel's implicit LAST rule (rules win, the option color catches every row
// no rule matched). Stored as colorRules.<channel>Field / <channel>FieldLabel;
// the label survives field deletion so the stale note can name what died.
function ChannelFieldPicker({ fieldId, fieldLabel, onField, selectFields, fieldsLoaded }) {
  // T276b: no '(none)' pseudo-option -- SearchableSelect FILTERS OUT options with
  // value '' (line ~27), so it was invisible and the pick could never be undone.
  // Clearing goes through the component's own `clearable` row instead.
  const opts = selectFields.map(f => ({
    value: f.id, label: f.title,
    icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} />,
  }));
  const dead = fieldId != null && fieldId !== '' && fieldsLoaded
    && !selectFields.some(f => String(f.id) === String(fieldId));
  const titleOf = (id) => selectFields.find(f => String(f.id) === String(id))?.title ?? null;
  return (
    <div className="pt-2 border-t border-line">
      <p className="text-2xs font-medium text-fg-muted uppercase tracking-wide mb-1.5">Colour by single-select</p>
      <SearchableSelect value={dead ? '' : (fieldId ?? '')}
        onChange={v => onField(v || undefined, v ? titleOf(v) : undefined)}
        options={opts} clearable size="sm" />
      {dead && <StaleFieldNote label={fieldLabel} reason="is no longer a single-select" onClear={() => onField(undefined, undefined)} />}
      {!dead && (
        <p className="text-2xs text-fg-faint mt-1">Rules win — rows no rule matched take the option's color.</p>
      )}
    </div>
  );
}

// One channel = an ordered, drag-reorderable list of color rules.
function ChannelSection({ label, icon, rules, defaultColor, onChange, tableId, previewMix = false, fieldId, fieldLabel, onField, selectFields, fieldsLoaded }) {
  const sensors = useDndSensors();
  // T1051: one rule open at a time, same as BadgesTab / ButtonsTab / UserFiltersTab.
  // Per channel, deliberately: opening a background rule should not close the
  // border rule you were comparing it against.
  const [expandedRule, setExpandedRule] = useState(null);

  const setColor = (id, color)      => onChange(rules.map(r => r.id === id ? { ...r, color } : r));
  const setConds = (id, conditions) => onChange(rules.map(r => r.id === id ? { ...r, conditions } : r));
  const setBlink = (id, blink)      => onChange(rules.map(r => r.id === id ? { ...r, blink } : r));
  const remove   = (id)             => { onChange(rules.filter(r => r.id !== id)); if (expandedRule === id) setExpandedRule(null); };
  // A new rule opens immediately. With collapse-by-default it would otherwise add
  // a closed row saying "inactive" and look like the click did nothing.
  const add      = ()               => {
    const r = { id: genId(), color: defaultColor, conditions: EMPTY_FILTER };
    onChange([...rules, r]);
    setExpandedRule(r.id);
  };
  const reorder  = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const from = rules.findIndex(r => r.id === active.id);
    const to   = rules.findIndex(r => r.id === over.id);
    if (from === -1 || to === -1) return;
    onChange(arrayMove(rules, from, to));
  };

  const activeN = rules.filter(r => (r.conditions?.conditions?.length ?? 0) > 0).length;

  return (
    <div className="border border-line rounded-xl overflow-hidden">
      {/* Header: surface-2, not canvas. A channel header is structural, so it must
          not claim the white that means "interactive" -- but on a canvas panel a
          canvas header has no presence at all and leans entirely on its border. */}
      <div className="flex items-center gap-2 px-3 py-2.5 bg-surface-2 border-b border-line">
        <div className="text-sm" style={{ lineHeight: 0 }}>{icon}</div>
        <span className="text-xs font-semibold text-fg-2 flex-1">{label}</span>
        {rules.length > 0 && (
          <span className="text-2xs px-1.5 py-0.5 rounded-full bg-surface-2 text-fg-faint">
            {activeN} active
          </span>
        )}
      </div>
      {/* Rules */}
      <div className="p-3 space-y-2">
        {rules.length === 0 && (
          <p className="text-2xs text-fg-faint italic">No color rules yet — add one below.</p>
        )}
        {rules.length > 1 && (
          <p className="text-2xs text-fg-faint">First matching rule wins (top → bottom) — drag to reorder.</p>
        )}
        {rules.length > 0 && (
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorder}>
            <SortableContext items={rules.map(r => r.id)} strategy={verticalListSortingStrategy}>
              <div className="space-y-2">
                {rules.map(r => (
                  <SortableRule key={r.id} rule={r}
                    onColor={(c) => setColor(r.id, c)}
                    onConditions={(c) => setConds(r.id, c)}
                    onRemove={() => remove(r.id)}
                    onBlink={(b) => setBlink(r.id, b)}
                    tableId={tableId} previewMix={previewMix}
                    expanded={expandedRule === r.id}
                    onToggle={() => setExpandedRule(expandedRule === r.id ? null : r.id)} />
                ))}
              </div>
            </SortableContext>
          </DndContext>
        )}
        <button onClick={add}
          className="flex items-center gap-1.5 px-2.5 py-1.5 text-xs rounded-lg border border-dashed border-line-2 text-fg-muted hover:border-accent hover:text-accent transition-colors">
          <Plus size={14} /> Add colour rule
        </button>
        <ChannelFieldPicker fieldId={fieldId} fieldLabel={fieldLabel} onField={onField}
          selectFields={selectFields} fieldsLoaded={fieldsLoaded} />
      </div>
    </div>
  );
}

// Border icon — vertical bar
function BorderIcon({ color }) {
  return (
    <svg width="14" height="18" viewBox="0 0 14 18">
      <rect x="1" y="1" width="3" height="16" rx="1.5" fill={color} />
      <rect x="5" y="4" width="8" height="2" rx="1" style={{fill:'var(--line-2)'}} />
      <rect x="5" y="8" width="8" height="2" rx="1" style={{fill:'var(--line-2)'}} />
      <rect x="5" y="12" width="6" height="2" rx="1" style={{fill:'var(--line-2)'}} />
    </svg>
  );
}

// Background icon
function BgIcon({ color }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16">
      <rect x="1" y="1" width="14" height="14" rx="2" fill={color} opacity="0.25" stroke={color} strokeWidth="1.5" />
      <rect x="3" y="5" width="6" height="1.5" rx="0.75" style={{fill:'var(--fg-faint)'}} />
      <rect x="3" y="8" width="10" height="1.5" rx="0.75" style={{fill:'var(--fg-faint)'}} />
      <rect x="3" y="11" width="8" height="1.5" rx="0.75" style={{fill:'var(--fg-faint)'}} />
    </svg>
  );
}

export default function TableColorRulesEditor({ colorRules = {}, onChange, tableId }) {   // T1498: `fields` arrived from nobody and reached FilterControl, which fetches its own
  const border = normList(colorRules.leftBorder);
  const bg     = normList(colorRules.background);

  // T276: the select pickers need the table schema, and NO host passes it --
  // every mount (the Colors tab, and the Linked / RawView / MasterDetail
  // configs) provides tableId only, exactly as the old comment here described.
  // T1498: the `fields` prop that this used to prefer had no producer anywhere
  // in the tree, so the fetch that was written as a fallback was always the
  // real path. Keeping the branch meant a reader had to check three call sites
  // to learn that.
  const [fetched, setFetched] = useState(null);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFetched(null); return; }
    getBrFields(tableId).then(r => { if (alive) setFetched(r?.fields ?? []); }).catch(() => { if (alive) setFetched([]); });
    return () => { alive = false; };
  }, [tableId]);
  const allFields = fetched ?? [];
  const selectFields = allFields.filter(f => f.uidt === 'SingleSelect');
  const fieldsLoaded = allFields.length > 0;

  const setField = (key, labelKey) => (id, label) =>
    onChange({ ...colorRules, [key]: id || undefined, [labelKey]: id ? label : undefined });

  const [hasClip, setHasClip] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    try { setHasClip(!!sessionStorage.getItem(CLIP_KEY)); } catch { setHasClip(false); }
  }, []);

  function copyRules() {
    try {
      sessionStorage.setItem(CLIP_KEY, JSON.stringify(colorRules ?? {}));
      setHasClip(true);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {}
  }
  function pasteRules() {
    try {
      const raw = sessionStorage.getItem(CLIP_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') onChange(parsed);
    } catch {}
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-end gap-1.5">
        <button type="button" onClick={copyRules} title="Copy colour rules"
          className={'flex items-center gap-1 px-2 py-1 text-2xs font-medium rounded-lg border transition-colors '+(copied?'bg-success-bg text-green-600 border-green-300':'bg-surface text-fg-faint border-line hover:border-accent/60 hover:text-accent')}>
          {copied ? <Check size={12}/> : <Copy size={12}/>}{copied ? 'Copied' : 'Copy'}
        </button>
        <button type="button" onClick={pasteRules} disabled={!hasClip} title={hasClip?'Paste colour rules':'Nothing to paste'}
          className={'flex items-center gap-1 px-2 py-1 text-2xs font-medium rounded-lg border transition-colors '+(hasClip?'bg-surface text-fg-faint border-line hover:border-accent/60 hover:text-accent':'bg-surface-2 text-fg-faint border-line opacity-50 cursor-not-allowed')}>
          <ClipboardPaste size={12}/>Paste
        </button>
      </div>
      <ChannelSection
        label="Left border"
        icon={<BorderIcon color={categoricalTone(border[0]?.color ?? BORDER_DEFAULT)} />}
        rules={border}
        defaultColor={BORDER_DEFAULT}
        onChange={list => onChange({ ...colorRules, leftBorder: list })}
        tableId={tableId}
        fieldId={colorRules.leftBorderField}
        fieldLabel={colorRules.leftBorderFieldLabel}
        onField={setField('leftBorderField', 'leftBorderFieldLabel')}
        selectFields={selectFields}
        fieldsLoaded={fieldsLoaded}
      />
      <ChannelSection
        label="Background colour"
        icon={<BgIcon color={categoricalTone(bg[0]?.color ?? BG_DEFAULT)} />}
        rules={bg}
        defaultColor={BG_DEFAULT}
        onChange={list => onChange({ ...colorRules, background: list })}
        tableId={tableId}
        previewMix
        fieldId={colorRules.backgroundField}
        fieldLabel={colorRules.backgroundFieldLabel}
        onField={setField('backgroundField', 'backgroundFieldLabel')}
        selectFields={selectFields}
        fieldsLoaded={fieldsLoaded}
      />
    </div>
  );
}
