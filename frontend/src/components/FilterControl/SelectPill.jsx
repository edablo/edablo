// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/SelectPill.jsx — colored pill selector for SingleSelect / MultiSelect
import { useState, useRef } from 'react';
import { ChevronDown, Check } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import { MenuSurface, MenuItem, MenuNote } from '../MenuPrimitives';
// T1492: the Baserow option palette lives in ONE place. This file carried its own
// copy of all 41 name->hex pairs; compared key by key against the canon before the
// merge, they were identical, so this is a pure de-duplication with nothing to see
// on screen. Note it imports the RAW map, not brToHex(): that helper mixes the
// colour with white for pastel chips, and a pill here is meant to be the full
// colour. Swapping in brToHex would have been the obvious merge and would have
// quietly dimmed every pill.
import { BR_HEX } from '../../utils/chipColors';

function brHex(color) {
  if (!color) return null;
  if (color.startsWith('#')) return color;
  return BR_HEX[color] || null;
}

function Pill({ title, color, onRemove }) {
  return (
    <span
      style={{ backgroundColor: brHex(color) || 'var(--line)' }}
      className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-lg text-xs font-medium text-fg-2 whitespace-nowrap"
    >
      <span className="truncate max-w-[120px]">{title}</span>
      {onRemove && (
        <button
          type="button"
          onClick={e => { e.stopPropagation(); onRemove(); }}
          className="shrink-0 text-fg-muted hover:text-fg leading-none ml-0.5 text-sm"
        >
          &times;
        </button>
      )}
    </span>
  );
}

const ChevronIcon = () => <ChevronDown size={12} className="text-fg-faint shrink-0" />;

const CheckIcon   = () => <Check size={12} className="text-accent" strokeWidth={2.5} />;

export default function SelectPill({ value, options, onChange, multi }) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef(null);

  const selected = multi
    ? (value ? value.split(',').map(v => v.trim()).filter(Boolean) : [])
    : (value ? [value] : []);



  function getColor(title) {
    const opt = options.find(o => o.title === title);
    return brHex(opt?.color) || 'var(--line)';
  }

  function toggleOption(title) {
    if (multi) {
      const next = selected.includes(title)
        ? selected.filter(v => v !== title)
        : [...selected, title];
      onChange(next.join(','));
    } else {
      onChange(title === value ? '' : title);
      setOpen(false);
    }
  }

  function handleTriggerClick() { setOpen(o => !o); }

  return (
    <div ref={triggerRef} className="relative flex-1 min-w-0">
      <div
        onClick={handleTriggerClick}
        className="flex items-center gap-1 h-7 px-2 border border-line rounded-lg cursor-pointer bg-surface hover:border-accent/60 transition-colors overflow-hidden"
      >
        {selected.length === 0 ? (
          <span className="text-xs text-fg-faint flex-1">— value —</span>
        ) : (
          <div className="flex items-center gap-1 flex-1 min-w-0 overflow-hidden">
            {selected.map(v => (
              <Pill key={v} title={v} color={getColor(v)}
                    onRemove={multi ? () => toggleOption(v) : undefined} />
            ))}
          </div>
        )}
        <ChevronIcon />
      </div>

      {open && (
        <SmartPortal anchor={triggerRef} placement="bottom-start" onClose={() => setOpen(false)}>
          {/* T963 S2: MenuSurface keeps its overflow-hidden; the scroll lives on
              an inner div (same pattern as SearchableSelect), because stacking
              overflow utilities on one element leaves the winner to stylesheet
              order. Rows are MenuItem WITHOUT `active`: in a checklist the
              checkbox/check IS the state signal, and a T239 rule on top would
              double-mark the row. */}
          <MenuSurface
            data-portal="true"
            data-dropdown-keep="true"
            style={{ minWidth: triggerRef.current?.offsetWidth }}
          >
          <div className="max-h-48 overflow-y-auto">
          {options.length === 0 && (
            <MenuNote>No options</MenuNote>
          )}
          {options.map(opt => (
            <MenuItem key={opt.title} onClick={() => toggleOption(opt.title)}
              iconNode={
                <span className="w-4 flex items-center justify-center shrink-0">
                  {multi
                    ? <input type="checkbox" checked={selected.includes(opt.title)} readOnly
                             className="w-3 h-3 accent-accent pointer-events-none" />
                    : (selected.includes(opt.title) && <CheckIcon />)
                  }
                </span>
              }>
              <Pill title={opt.title} color={brHex(opt.color) || 'var(--line)'} />
            </MenuItem>
          ))}
          </div>
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
