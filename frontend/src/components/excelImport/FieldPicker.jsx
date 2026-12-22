// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/FieldPicker.jsx — T72 (shared searchable field picker)
// Extracted from ColumnMapper's per-row picker so the Excel importer uses ONE
// proven control everywhere it needs to choose a field: column→field mapping AND
// bulk-default field selection. A native <select> can't render a per-option type
// icon; this can. Trigger button + SmartPortal popover (search box + icon+label
// rows, Escape + click-outside via SmartPortal/useEscapeKey). Icon/type
// resolution reused as-is (fieldUidt from coerce.js → FieldTypeIcon).
//
// Open state is controlled OR uncontrolled: pass `open` + `onOpenChange` to let a
// parent enforce one-open-at-a-time (ColumnMapper), or omit both for self-managed
// open (DefaultValuesSection's "add" trigger).
import { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { fieldUidt } from './coerce';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import SmartPortal from '../SmartPortal';
import useEscapeKey from '../../hooks/useEscapeKey';
import { ACCENT, ACCENT_LIGHT } from '../../constants';

export default function FieldPicker({
  fields = [],              // fields to offer (already filtered by the caller)
  value = '',               // current field_key ('' = none)
  onPick,                   // (field_key) => void  ('' when the skip row is picked)
  disabledKeys = null,      // Set of field_keys to disable (never disables `value`)
  allowSkip = false,        // show a leading "skip" row (column mapping)
  skipLabel = '— skip —',
  placeholder = 'Select field…',
  triggerClassName = '',    // extra classes on the trigger button
  open: openProp,           // controlled open (optional)
  onOpenChange,             // controlled open setter (optional)
}) {
  const btnRef = useRef(null);
  const [openState, setOpenState] = useState(false);
  const isControlled = openProp !== undefined;
  const open = isControlled ? openProp : openState;
  const setOpen = (v) => { if (isControlled) onOpenChange?.(v); else setOpenState(v); };

  const [search, setSearch] = useState('');
  useEffect(() => { if (open) setSearch(''); }, [open]);
  useEscapeKey(() => setOpen(false), open);

  const cur = value ? fields.find(f => f.field_key === value) : null;
  const q = search.trim().toLowerCase();
  const items = q ? fields.filter(f => f.name.toLowerCase().includes(q)) : fields;
  const pick = (k) => { onPick?.(k); setOpen(false); };

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        onClick={() => setOpen(!open)}
        className={'flex items-center gap-1.5 px-2 py-1 text-sm rounded-lg border outline-none bg-popover text-left ' + triggerClassName /* edablo-lint-allow-radius: this is the picker's TRIGGER BUTTON, not its panel -- a control (lg) that happens to be painted with the popover token. */}
        style={{ borderColor: (open || value) ? ACCENT : 'var(--line)' }}
      >
        {cur
          ? <FieldTypeIcon uidt={fieldUidt(cur)} size={12} className="flex-shrink-0" style={{ color: 'var(--fg-faint)' }} />
          : <span className="w-3 flex-shrink-0" />}
        <span className="flex-1 min-w-0 truncate" style={{ color: value ? 'var(--fg-2)' : 'var(--fg-faint)' }}>
          {cur ? cur.name + (cur.primary ? ' (primary)' : '') : placeholder}
        </span>
        <ChevronDown size={12} className="flex-shrink-0 text-fg-faint"
          style={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
      </button>

      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div className="bg-popover border border-line rounded-xl flex flex-col"
               style={{ minWidth: btnRef.current?.offsetWidth || 220, maxHeight: 280, boxShadow: 'var(--shadow-menu)' }}>
            <div className="p-1.5 pb-1 border-b border-line flex-shrink-0">
              <input autoFocus value={search} onChange={e => setSearch(e.target.value)}
                placeholder="Search fields…"
                className="w-full px-2 py-1 text-xs border border-line rounded-lg outline-none" />
            </div>
            <div className="overflow-y-auto py-1">
              {allowSkip && <PickRow label={skipLabel} italic isCur={!value} onClick={() => pick('')} />}
              {items.map(f => (
                <PickRow key={f.field_key}
                  icon={<FieldTypeIcon uidt={fieldUidt(f)} size={12} className="flex-shrink-0" />}
                  label={f.name + (f.primary ? ' (primary)' : '')}
                  isCur={f.field_key === value}
                  disabled={disabledKeys?.has(f.field_key) && f.field_key !== value}
                  onClick={() => pick(f.field_key)} />
              ))}
              {!items.length && <div className="px-3 py-2 text-xs text-fg-faint text-center">No matches</div>}
            </div>
          </div>
        </SmartPortal>
      )}
    </>
  );
}

// One selectable row inside the popover: type icon + name, orange tint when
// current, dimmed+disabled when the field is unavailable (already used).
export function PickRow({ icon, label, italic, isCur, disabled, onClick }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick}
      onMouseEnter={e => { if (!disabled && !isCur) e.currentTarget.style.background = 'var(--surface-2)'; }}
      onMouseLeave={e => { if (!isCur) e.currentTarget.style.background = 'transparent'; }}
      className={'flex items-center gap-2 w-full px-2.5 py-1.5 text-left text-sm border-none ' +
        (disabled ? 'opacity-40 cursor-not-allowed' : 'cursor-pointer')}
      style={{ background: isCur ? ACCENT_LIGHT : 'transparent', color: isCur ? ACCENT : 'var(--fg-2)' }}>
      {icon || <span className="w-3 flex-shrink-0" />}
      <span className={'truncate' + (italic ? ' italic text-fg-faint' : '')}>{label}</span>
    </button>
  );
}
