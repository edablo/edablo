// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UserDropdownBar.jsx
// Runtime dropdown filter bar -- type-aware: picker (select/link_row) vs input (text/number/date).
//
// T1015: in Designer the bar is also its own reorder control -- pass `onReorder`
// and the pills become a horizontal dnd-kit sortable. Twin of UserTabsBar; the
// reasoning about ids-not-arrays, the 5px arming distance and the zero-cost
// read-only branch is written up there and holds here verbatim.
//
// T1016: the chip's leading slot now belongs to the DESIGNER's optional icon,
// the same opt-in a filter tab has had all along (UserTabsBar). It used to hold
// a funnel that was not decoration at all -- clicking it disabled the filter --
// so that switch moved into the popover as a footer row. Consequences worth
// knowing before editing the pill below:
//   - a DISABLED chip must still open its popover, or the disable is one-way.
//     The old `!disabled &&` gate on setOpenId (plus cursor-default) is gone.
//   - the whole button opens the popover now, not two inner spans. The icon has
//     to be clickable like everything else, and hanging a handler off the icon
//     alone would have made the strike-through span the only other hit target.
//   - "disabled" is signalled by strike-through + the greyed chip ONLY. No glyph
//     swap: the icon on the chip belongs to the designer, not to this state.

import { useState, useRef, useEffect } from 'react';
import { getBrFields } from '../api/baserow';   // T1943: the live field type (cached schema read)
import { isBoolDrop, boolStateOf, boolFieldIds } from '../utils/boolFilter';   // T1943: shared with the designer
import { ChevronDown, RotateCcw, ChevronLeft, ChevronRight as ChevronRightIcon, Funnel, FunnelX, CheckSquare, Square } from 'lucide-react';
import { chipStyle } from '../utils/chipColors';   // T1939: the table's option-chip colours
import IconDisplay from './IconDisplay';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, horizontalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import useDndSensors from '../hooks/useDndSensors';
import { getOperators, getFieldKind, parseSubValue, DATE_SUB_OPTIONS } from './FilterControl/utils';
import SingleConditionRow from './SingleConditionRow';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import PickerFilterBody, { PICKER_UIDT } from './PickerFilterBody';
import { EMPTY_LIST } from '../utils/stableEmpty';
// T2275: named-option dropdown
import { isChoiceDrop, choiceLabel, CHOICE_CONDITION } from '../utils/choiceDropdown';
import { hasUserToken } from '../utils/userTokens';   // T2271: a link dropdown set to "Me"   // T1557 / KL-698: a literal default mints a new value per render

// The pill keeps its markup in the map below; only its SHELL differs between the
// two modes, so the read-only branch stays the exact div it has always been --
// no listeners, no transform, no wrapper of its own.
function PlainShell({ className, children }) {
  return <div className={className}>{children}</div>;
}

function SortableShell({ id, className, children }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div ref={setNodeRef} className={className} {...attributes}
      style={{
        // Translate, NOT Transform -- see UserTabsBar: sortable's transform also
        // scales the chip to its neighbour's width, which stretches the label.
        transform: CSS.Translate.toString(transform), transition,
        opacity: isDragging ? 0.4 : 1, zIndex: isDragging ? 10 : undefined,
      }}
      // Keeps the press off the canvas' RGL drag-handle underneath, then hands
      // the same event to dnd-kit -- composed, never spread over.
      onMouseDown={e => e.stopPropagation()}
      onPointerDown={e => { e.stopPropagation(); listeners?.onPointerDown?.(e); }}
      // Native drag off -- see UserTabsBar for why (selection ghost + pointercancel).
      draggable={false}
      onDragStart={e => e.preventDefault()}>
      {children}
    </div>
  );
}

// T1016: the disable switch, one row at the foot of whichever popover the field
// type opened. The copy names the EFFECT rather than the mechanism, because the
// Reset sitting next to it on the chip does something quite different: Reset
// restores the DESIGNER's default, which is itself often a narrowing filter, so
// "reset" and "show me everything" are not the same request.
//
// The funnel glyphs survive here even though they left the chip -- inside a
// filter's own menu a funnel is unambiguous, and it no longer competes with the
// designer's icon for the same slot.
function DisableRow({ disabled, onToggle }) {
  return (
    <div className="border-t border-line px-3 py-2">
      <button onClick={onToggle}
        className="flex items-center gap-1.5 text-xs text-fg-muted hover:text-accent transition-colors">
        {disabled ? <Funnel size={12}/> : <FunnelX size={12}/>}
        {disabled ? 'Enable filter' : 'Disable filter \u2014 show all rows'}
      </button>
    </div>
  );
}

// Picker fields (select/multiselect/link) share their entire filter UI -- pills +
// multi-select -- with the setup editor via PickerFilterBody, so an owner-set default
// and what the user sees use ONE operator vocabulary.
function PickerPopover({ btnRef, drop, current, onApply, onClose, tableId, optionsCtx = null }) {
  useEscapeKey(onClose);
  return (
    <SmartPortal anchor={btnRef} placement="bottom-start" onClose={onClose}>
      <div className="bg-popover border border-line rounded-xl shadow-menu" style={{ width: 280 }}>
        {/* T868: an entry's OWN table wins over the bar-level prop. T1142 removed
            the only producer of per-entry tableId -- a section's dropdowns are
            pinned to ONE table now (header.filterTableId, passed in as the
            bar-level `tableId`, exactly like a widget's single source), so today
            every caller takes the fallback. The `drop.tableId ??` arm stays as
            the cheap half of a guard whose expensive half is a real bug: reaching
            PickerFilterBody with tableId=undefined trips its
            `if (!tableId || !fieldId) return` and never fetches candidates --
            "No options" with ZERO network calls, which reads exactly like an
            empty linked table. Selects hid that the first time, because their
            options come from the header's prefetched fieldOptions. */}
        <PickerFilterBody
          fieldUidt={drop.fieldUidt}
          fieldId={drop.fieldId}
          options={drop._opts ?? []}
          linkRowTableId={drop.linkRowTableId}
          tableId={drop.tableId ?? tableId}
          optionsCtx={optionsCtx}
          condition={current?.condition}
          value={current?.value}
          onChange={onApply}
        />
        <DisableRow disabled={current?.disabled ?? false}
          onToggle={() => { onApply({ ...current, disabled: !(current?.disabled ?? false) }); onClose(); }}/>
      </div>
    </SmartPortal>
  );
}

// Fields saved as an ambiguous "Lookup" are re-read from the live schema; one
// cached request (getBrFields), and none at all when no dropdown needs it.
function useLiveBoolFields(tableId, dropdowns) {
  const [ids, setIds] = useState(null);
  const need = !!tableId && dropdowns.some(d => d.fieldUidt === 'Lookup');
  useEffect(() => {
    if (!need) return undefined;
    let alive = true;
    getBrFields(tableId).then(r => {
      if (alive) setIds(boolFieldIds(r?.fields));
    }).catch(() => {});
    return () => { alive = false; };
  }, [need, tableId]);
  return ids;
}

function BooleanPopover({ btnRef, drop, current, onApply, onClose }) {
  const SEGS = [
    { id: 'any',       label: 'Any',       val: '' },
    { id: 'checked',   label: 'Checked',   val: 'true' },
    { id: 'unchecked', label: 'Unchecked', val: 'false' },
  ];
  const st = boolStateOf(current);
  const active = st === 'true' ? 'checked' : st === 'false' ? 'unchecked' : 'any';

  useEscapeKey(onClose);

  const pick = seg => {
    // T1943: `boolean` always -- the backend reads it element-wise on a lookup
    // (filters_sql._lk_bool), whereas a lookup-era has_value_equal 'false'
    // would mean "SOME linked value is false", not "unchecked".
    onApply({ condition: 'boolean', value: seg.val });
    onClose();
  };

  return (
    <SmartPortal anchor={btnRef} placement="bottom-start" onClose={onClose}>
      {/* T1016: the padding moved off the shell and onto the segment row, so the
          footer can span the full width with its own divider above it. */}
      <div className="bg-popover border border-line rounded-xl shadow-menu">
        <div className="px-3 py-2 flex items-center gap-3">
          {SEGS.map(seg => (
            <span key={seg.id} onClick={() => pick(seg)}
              className={active === seg.id
                ? 'text-2xs cursor-pointer select-none flex items-center gap-1 text-accent font-semibold'
                : 'text-2xs cursor-pointer select-none text-fg-faint hover:text-fg-2'}>
              {active === seg.id && <span className="w-1.5 h-1.5 rounded-full bg-accent inline-block shrink-0"/>}
              {seg.label}
            </span>
          ))}
        </div>
        <DisableRow disabled={current?.disabled ?? false}
          onToggle={() => { onApply({ ...current, disabled: !(current?.disabled ?? false) }); onClose(); }}/>
      </div>
    </SmartPortal>
  );
}

// T2275: a CHOICE dropdown -- the designer's named options, one click picks one.
// No disable row: "show everything" is an option the designer writes (an
// option with no conditions), so the strip never has two ways to say it.
function ChoicePopover({ btnRef, drop, current, onApply, onClose }) {
  useEscapeKey(onClose);
  const picked = current?.value ?? '';
  return (
    <SmartPortal anchor={btnRef} placement="bottom-start" onClose={onClose}>
      <div className="bg-popover border border-line rounded-xl shadow-menu py-1" style={{ minWidth: 180 }} role="listbox">
        {drop.choices.map(ch => {
          const on = String(ch.id) === String(picked);
          return (
            <button key={ch.id} type="button" role="option" aria-selected={on}
              onClick={() => { onApply({ condition: CHOICE_CONDITION, value: ch.id }); onClose(); }}
              className={'w-full flex items-center gap-1.5 text-left px-3 py-1.5 text-xs '
                + (on ? 'text-accent font-semibold' : 'text-fg-2 hover:bg-accent-bg hover:text-accent-strong')}>
              <span className={'w-1.5 h-1.5 rounded-full shrink-0 ' + (on ? 'bg-accent' : '')} />
              {ch.icon && <IconDisplay iconName={ch.icon} size={12} className="shrink-0"/>}
              <span className="truncate">{ch.label || '\u2014'}</span>
            </button>
          );
        })}
      </div>
    </SmartPortal>
  );
}

// T1019: ONE place turns a dropdown into the field shape getOperators() reads.
// The vocabulary of a select-ish field (a real select, a selectStyle formula,
// a lookup OF a select) is decided by its `options`, so a call site that omits
// them gets a different list -- and therefore a different ops[0] -- than the
// popover's row does. ops[0] is the default condition, the baseline the dirty
// check compares against and what both resets restore, so two vocabularies for
// one pill means a filter that reads as modified while untouched and a Reset
// that puts back an operator the row cannot display. `opts` comes from the
// bar's fieldOptions map; inside the popover the dropdown already carries it
// as _opts.
const metaFor = (drop, opts = null) => ({
  title:   drop.label,
  uidt:    drop.fieldUidt ?? '',
  options: (opts ?? drop._opts ?? []).map(v => (typeof v === 'object' ? v : { title: v, color: null })),
});
const opsFor = (drop, opts = null) => getOperators(drop.fieldUidt ?? '', metaFor(drop, opts));

function InputPopover({ btnRef, drop, current, onApply, onClose }) {
  const ops     = opsFor(drop);
  const defCond = drop.defaultCondition ?? ops[0]?.value ?? 'equal';
  const defVal  = drop.defaultValue ?? '';

  const [localCond,  setLocalCond]  = useState(current?.condition ?? defCond);
  const [localValue, setLocalValue] = useState(current?.value ?? defVal);

  const handleClose = () => { onApply({ condition: localCond, value: localValue }); onClose(); };

  useEscapeKey(handleClose);

  const fieldMeta = metaFor(drop);

  return (
    <SmartPortal anchor={btnRef} placement="bottom-start" onClose={handleClose}>
      <div className="bg-popover border border-line rounded-xl shadow-menu" style={{ width: 300 }}>
        <div className="p-3">
          <SingleConditionRow
            fieldMeta={fieldMeta}
            operator={localCond}
            value={localValue}
            onChange={({ operator, value }) => {
              setLocalCond(operator);
              setLocalValue(value);
              onApply({ condition: operator, value });
            }}
          />
        </div>
        {/* T1016: ONE write, carrying the local draft with it -- and the RAW
            onClose, not handleClose. Splitting this into "toggle, then close"
            would fire handleClose's own onApply straight after, from a closure
            that never saw `disabled`, and the flag would be gone the moment it
            was set. Same reason the value goes along: it may only exist here. */}
        <DisableRow disabled={current?.disabled ?? false}
          onToggle={() => {
            onApply({ condition: localCond, value: localValue, disabled: !(current?.disabled ?? false) });
            onClose();
          }}/>
      </div>
    </SmartPortal>
  );
}

// T1938/T1939: negating operators are marked on the chip. `none` counts too --
// single_select_is_none_of carries no `not` token, so a single-select "is none
// of" chip read as a positive filter.
const NEG_PREFIX = '≠ ';
const isNegOp = (op) => /(^|_)(not|none)(_|$)/.test(op || '');
const PLAIN_OPS = /^(equal|contains|single_select_equal|single_select_is_any_of|multiple_select_has|link_row_has|has_any_select_option_equal|has_value_equal|has_value_contains|boolean)$/;
const optColorOf = (opts, title) => {
  const o = (opts ?? []).find(x => (x && typeof x === 'object' ? x.title : x) === title);
  return o && typeof o === 'object' ? (o.color ?? null) : null;
};

// T1939 (the maintainer's approved mockup "Chipy filtrów"): the chip says WHAT is
// filtered in the table's own visual language instead of "Status ×2".
//   - select values -> pills in the option colours (chipStyle, the table's
//     source), first two shown, the rest as "+N"; a link/plain value has no
//     colour and keeps the text caption (`textLabel`, the bar's getLabel).
//   - operator cue: negating -> red ≠; a non-default positive operator
//     ("has all of", "higher than", …) -> its label in small grey text; the
//     plain default operator says nothing, as before.
//   - boolean -> a checkbox glyph instead of "checked"/"unchecked".
// The full sentence stays in the chip's title (T1938). Lives outside the bar so
// the bar's own body stays under the function-size cap -- it reads nothing from
// the bar but these four props.
function ChipContent({ drop, cur, opts, textLabel, isBool = false }) {
  const op = cur.condition, val = cur.value;
  if (isChoiceDrop(drop)) return textLabel;   // T2275: the option's name, no operator cue
  if (isBool) {
    const bs = boolStateOf(cur);
    if (!bs) return drop.label;
    const on = bs === 'true';
    return (
      <span className="inline-flex items-center gap-1.5">
        {drop.label}
        {/* The table's own checkbox glyphs (columnHelpers CheckboxOn/Off), so a
            ticked filter looks exactly like a ticked cell. */}
        <span aria-label={on ? 'checked' : 'unchecked'} className="inline-flex shrink-0" style={{ lineHeight: 0 }}>
          {on
            ? <CheckSquare size={14} fill="var(--accent)" stroke="white" strokeWidth={2.5}/>
            : <Square size={14} fill="none" stroke="var(--line-2)" strokeWidth={2}/>}
        </span>
      </span>
    );
  }
  if (op === 'empty' || op === 'not_empty') return textLabel;
  const ops = opsFor(drop, opts);
  const curOp = ops.find(x => x.value === op);
  const neg = isNegOp(op);
  const cue = neg
    ? <span className="text-danger font-bold shrink-0">≠</span>
    : (op && op !== ops[0]?.value && !PLAIN_OPS.test(op) && curOp?.label
        ? <span className="text-fg-faint shrink-0">{curOp.label}</span> : null);
  const vt = curOp?.valueType ?? null;
  const selectish = drop.fieldUidt === 'SingleSelect' || drop.fieldUidt === 'MultiSelect'
    || vt === 'select_multi' || vt === 'select_single';
  if (selectish && val) {
    const picks = String(val).split(',').map(x => x.trim()).filter(Boolean);
    if (picks.length && picks.some(t => optColorOf(opts, t))) {
      return (
        <span className="inline-flex items-center gap-1 min-w-0">
          <span className="shrink-0">{drop.label}:</span>
          {cue}
          {picks.slice(0, 2).map(t => {
            const st = chipStyle(optColorOf(opts, t));
            return (
              <span key={t} className="px-1.5 rounded-lg text-2xs font-semibold leading-4 truncate max-w-[90px]"
                style={{ background: st.bg, color: st.fg }}>{t}</span>
            );
          })}
          {picks.length > 2 && <span className="text-2xs font-semibold text-fg-muted shrink-0">+{picks.length - 2}</span>}
        </span>
      );
    }
  }
  // No colours to show: the T1938 text caption, with the grey operator cue in
  // front when the operator is neither plain nor negating (≠ is already in it).
  if (cue && !neg) {
    return <span className="inline-flex items-center gap-1 min-w-0">{cue}<span className="truncate">{textLabel}</span></span>;
  }
  return textLabel;
}

export default function UserDropdownBar({ dropdowns = EMPTY_LIST, values = {}, defaults = {}, onChange, fieldOptions = {}, inline = false, tableId, optionsCtx = null, onReorder = null, extra = null }) {
  // T2271 round 2: `extra` = a widget's own filter chip drawn in the same strip, after the
  // designer's dropdowns (the production tree's person filter). Not a dropdown entry: it is
  // not saved in the config and filters nothing on the server.
  const [openId,   setOpenId]   = useState(null);
  const btnRefs   = useRef({});
  const scrollRef = useRef(null);
  const [canLeft,  setCanLeft]  = useState(false);
  const [canRight, setCanRight] = useState(false);
  const sensors = useDndSensors();
  const liveBool = useLiveBoolFields(tableId, dropdowns);   // T1943

  const checkScroll = () => {
    const el = scrollRef.current; if (!el) return;
    setCanLeft(el.scrollLeft > 2);
    setCanRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  };
  useEffect(() => { checkScroll(); }, [dropdowns]);

  if (!dropdowns.length && !extra) return null;

  const getNorm = (dropId, drop) => {
    const v = values[dropId];
    if (v && typeof v === 'object' && !Array.isArray(v)) return v;
    const ops = opsFor(drop, fieldOptions[drop.fieldId]);
    return {
      condition: drop.defaultCondition ?? ops[0]?.value ?? 'equal',
      value:     drop.defaultValue ?? '',
    };
  };

  const isDirty = (drop) => {
    const cur = getNorm(drop.id, drop);
    if (cur.disabled) return true;
    if (isChoiceDrop(drop)) return String(cur.value ?? '') !== String(drop.defaultValue ?? '');   // T2275: the option is the whole state
    const ops  = opsFor(drop, fieldOptions[drop.fieldId]);
    const defC = drop.defaultCondition ?? ops[0]?.value ?? 'equal';
    const defV = drop.defaultValue ?? '';
    if (isBoolDrop(drop, liveBool)) return boolStateOf(cur) !== boolStateOf({ condition: defC, value: defV });   // T1943: same meaning, either spelling
    return cur.condition !== defC || cur.value !== defV;
  };

  const anyDirty = dropdowns.some(isDirty);

  const resetAll = () => {
    const next = {};
    dropdowns.forEach(d => {
      const ops = opsFor(d, fieldOptions[d.fieldId]);
      next[d.id] = { condition: d.defaultCondition ?? ops[0]?.value ?? 'equal', value: d.defaultValue ?? '', disabled: false };
    });
    onChange(next);
  };

  const setDropValue = (dropId, val) => {
    onChange({ ...Object.fromEntries(dropdowns.map(d => [d.id, getNorm(d.id, d)])), [dropId]: val });
  };

  // Per-filter reset: restore ONE dropdown to the designer's default (which may
  // be empty = unset). Mirrors resetAll, scoped to a single pill.
  const resetOne = (dropId) => {
    const d = dropdowns.find(x => x.id === dropId);
    if (!d) return;
    const ops = opsFor(d, fieldOptions[d.fieldId]);
    setDropValue(dropId, { condition: d.defaultCondition ?? ops[0]?.value ?? 'equal', value: d.defaultValue ?? '', disabled: false });
  };

  // T1938: a NEGATING operator must be visible on the chip. "Status projektu:
  // Anulowany" over a `doesn't have value contains Anulowany` filter read as the
  // exact opposite of what the section shows. Every negating operator in
  // FilterControl/utils carries a `not` token in its value (has_not_…, …_is_not,
  // not_equal, link_row_has_not, …), so the test is on the value, not on the
  // English label.
  const getTitle = (drop) => {
    const cur = getNorm(drop.id, drop);
    if (isChoiceDrop(drop)) { const cl = choiceLabel(drop, cur.value); return cl ? `${drop.label}: ${cl}` : drop.label; }   // T2275
    const opLbl = opsFor(drop, fieldOptions[drop.fieldId]).find(x => x.value === cur.condition)?.label || cur.condition;
    return `${drop.label} ${opLbl} ${cur.value ?? ''}`.trim();
  };

  const getLabel = (drop) => {
    const cur = getNorm(drop.id, drop);
    const op  = cur.condition;
    const val = cur.value;
    const neg = isNegOp(op) ? NEG_PREFIX : '';
    if (isChoiceDrop(drop)) { const cl = choiceLabel(drop, val); return cl ? `${drop.label}: ${cl}` : drop.label; }   // T2275
    if (drop.fieldUidt === 'Checkbox') {
      if (val === 'true')  return `${drop.label}: checked`;
      if (val === 'false') return `${drop.label}: unchecked`;
      return drop.label;
    }
    if (op === 'empty')     return `${drop.label}: empty`;
    if (op === 'not_empty') return `${drop.label}: not empty`;
    // T1021: what the caption must say follows the VALUE the current operator
    // stores, not the field's type. PICKER_UIDT answers a different question --
    // which popover opens -- and a select lookup deliberately stays out of it
    // (its control is the full condition row, not the quick picker), yet its
    // value is the same comma-joined list of option labels. Reading the
    // operator's valueType captions it correctly without widening PICKER_UIDT,
    // which would have swapped the control instead of the text.
    const curVt = opsFor(drop, fieldOptions[drop.fieldId]).find(x => x.value === op)?.valueType ?? null;
    if (PICKER_UIDT.has(drop.fieldUidt) || curVt === 'select_multi' || curVt === 'select_single') {
      // Link fields store JSON [{id,label}] (bug fix 2026-07-03 — see
      // PickerFilterBody); selects still store comma-joined label text.
      let picks;
      if (drop.fieldUidt === 'LinkToAnotherRecord' && hasUserToken(val)) {
        picks = ['Me'];
      } else if (drop.fieldUidt === 'LinkToAnotherRecord') {
        try {
          const arr = val ? JSON.parse(val) : [];
          picks = Array.isArray(arr) ? arr.map(x => x?.label).filter(Boolean) : [];
        } catch { picks = []; }
      } else {
        picks = val ? val.split(',').map(s => s.trim()).filter(Boolean) : [];
      }
      if (!picks.length) return drop.label;
      if (picks.length === 1) return `${drop.label}: ${neg}${picks[0].slice(0,18)}`;
      return neg ? `${drop.label}: ${neg}×${picks.length}` : `${drop.label} ×${picks.length}`;
    }
    if (getFieldKind(drop.fieldUidt ?? '') === 'date') {
      if (!val) return drop.label;
      const [subTok, extra] = parseSubValue(val);
      const o = DATE_SUB_OPTIONS.find(x => x.value === subTok);
      let human = o ? o.label : subTok;
      if (o?.needsN && extra)  human = `${extra} ${o.label}`;
      if (o?.isExact && extra) human = extra;
      const opLbl = opsFor(drop, fieldOptions[drop.fieldId]).find(x => x.value === op)?.label || '';
      return `${drop.label}: ${(opLbl + ' ' + human).trim()}`;
    }
    if (!val) return drop.label;
    const short = String(val).slice(0, 18) + (String(val).length > 18 ? '…' : '');
    return `${drop.label}: ${neg}${short}`;
  };

  const wrapCls = inline
    ? 'flex items-center overflow-hidden min-w-0'
    : 'px-3 pt-1.5 pb-1 border-b border-line bg-surface shrink-0 flex items-center overflow-hidden';

  const reorderable = typeof onReorder === 'function';
  const Shell = reorderable ? SortableShell : PlainShell;
  const shellCls = 'relative shrink-0' + (reorderable ? ' cursor-grab active:cursor-grabbing edablo-sortable-chip' : '');

  return (
    <div className={wrapCls}>
      {canLeft && (
        <button onClick={() => { scrollRef.current?.scrollBy({ left: -120, behavior: 'smooth' }); setTimeout(checkScroll, 200); }}
          className="shrink-0 px-1 text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronLeft size={14}/>
        </button>
      )}
      <div ref={scrollRef} onScroll={checkScroll}
        // T1015: opt-in to InterfaceCanvas' edit-mode mousedown guard (T850) --
        // see UserTabsBar for the full note. Without it the strip reorders on a
        // full-bleed widget and not inside a section.
        {...(reorderable ? { 'data-canvas-interactive': '' } : {})}
        data-toolbar className="flex items-center gap-1.5 overflow-x-auto"
        style={{ scrollbarWidth: 'none', msOverflowStyle: 'none' }}>
        {(() => { const pills = dropdowns.map(drop => {
          const disabled = getNorm(drop.id, drop).disabled ?? false;
          const dirty    = !disabled && isDirty(drop);
          const isOpen   = openId === drop.id;
          const isChoice = isChoiceDrop(drop);   // T2275
          const isPicker = !isChoice && PICKER_UIDT.has(drop.fieldUidt);
          const isBool   = !isChoice && isBoolDrop(drop, liveBool);   // T1943: incl. boolean lookups
          const dropFull = { ...drop, _opts: fieldOptions[drop.fieldId] ?? [] };
          return (
            <Shell key={drop.id} id={drop.id} className={shellCls}>
              <button
                ref={el => { btnRefs.current[drop.id] = el; }}
                draggable={false}
                onDragStart={reorderable ? (e => e.preventDefault()) : undefined}
                onClick={() => setOpenId(isOpen ? null : drop.id)}
                title={disabled ? 'Filter disabled \u2014 open to re-enable' : getTitle(drop)}
                className={[
                  'flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg border transition-colors',
                  disabled
                    ? 'border-line bg-canvas text-fg-faint'
                    : dirty
                      ? 'border-accent/60 bg-accent-bg text-accent-strong'
                      : 'border-line text-fg-2 hover:border-line-2 hover:bg-canvas',
                ].join(' ')}>
                {/* T1016: the designer's icon, opt-in and purely presentational.
                    It sits OUTSIDE the strike-through span on purpose -- the line
                    belongs on the label, drawing it across a glyph just muddies
                    both. */}
                {drop.icon && <IconDisplay iconName={drop.icon} size={12} className="shrink-0"/>}
                <span className={'max-w-[260px] truncate ' + (disabled ? 'line-through' : '')}><ChipContent drop={drop} cur={getNorm(drop.id, drop)} opts={fieldOptions[drop.fieldId]} textLabel={getLabel(drop)} isBool={isBoolDrop(drop, liveBool)}/></span>
                <ChevronDown size={12} className={isOpen ? 'rotate-180 transition-transform' : 'transition-transform'}/>
                {dirty && !disabled && (
                  <span onClick={(e) => { e.stopPropagation(); resetOne(drop.id); }}
                    title="Reset this filter to default"
                    className="shrink-0 flex items-center text-fg-faint hover:text-accent"
                    style={{ lineHeight: 0 }}>
                    <RotateCcw size={12}/>
                  </span>
                )}
              </button>
              {isOpen && isPicker && (
                <PickerPopover
                  btnRef={{ current: btnRefs.current[drop.id] }}
                  drop={dropFull}
                  current={getNorm(drop.id, drop)}
                  onApply={val => setDropValue(drop.id, val)}
                  onClose={() => setOpenId(null)}
                  tableId={tableId}
                  optionsCtx={optionsCtx ? { ...optionsCtx, dropId: drop.id } : null}
                />
              )}
              {isOpen && isBool && (
                <BooleanPopover
                  btnRef={{ current: btnRefs.current[drop.id] }}
                  drop={dropFull}
                  current={getNorm(drop.id, drop)}
                  onApply={val => setDropValue(drop.id, val)}
                  onClose={() => setOpenId(null)}
                />
              )}
              {isOpen && isChoice && (
                <ChoicePopover
                  btnRef={{ current: btnRefs.current[drop.id] }}
                  drop={drop}
                  current={getNorm(drop.id, drop)}
                  onApply={val => setDropValue(drop.id, val)}
                  onClose={() => setOpenId(null)}
                />
              )}
              {isOpen && !isChoice && !isPicker && !isBool && (
                <InputPopover
                  btnRef={{ current: btnRefs.current[drop.id] }}
                  drop={dropFull}
                  current={getNorm(drop.id, drop)}
                  onApply={val => setDropValue(drop.id, val)}
                  onClose={() => setOpenId(null)}
                />
              )}
            </Shell>
          );
        });
        if (!reorderable) return pills;
        return (
          <DndContext sensors={sensors} collisionDetection={closestCenter}
            onDragEnd={({ active, over }) => { if (over && active.id !== over.id) onReorder(active.id, over.id); }}>
            <SortableContext items={dropdowns.map(d => d.id)} strategy={horizontalListSortingStrategy}>
              {pills}
            </SortableContext>
          </DndContext>
        );
        })()}
        {extra}
        {anyDirty && (
          <button onClick={resetAll}
            className="flex items-center gap-1 px-2 py-1 text-xs text-fg-faint hover:text-accent transition-colors shrink-0">
            <RotateCcw size={12}/> Reset
          </button>
        )}
      </div>
      {canRight && (
        <button onClick={() => { scrollRef.current?.scrollBy({ left: 120, behavior: 'smooth' }); setTimeout(checkScroll, 200); }}
          className="shrink-0 px-1 text-fg-faint hover:text-fg-muted" style={{ lineHeight: 0 }}>
          <ChevronRightIcon size={14}/>
        </button>
      )}
    </div>
  );
}
