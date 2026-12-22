// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/SearchControl.jsx
// Shared per-view quick-search control (T82): a magnifier toggle that reveals an
// inline text input. SINGLE SOURCE for the table toolbar AND the kanban viewer
// toolbar -- behaviour is identical; only WHERE the value lives differs (table:
// local state in TableGrid; kanban: per-session sessionStorage via patchView).
//
// Fully CONTROLLED: the parent owns `open`/`setOpen`, the `inputRef`, and the
// `value`/`onChange`. Closing the input always clears the value (parity with the
// original table behaviour: there is never a "has value but hidden" state).
import { useRef } from 'react';
import { Search, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import useFindShortcut from '../../hooks/useFindShortcut';

export default function SearchControl({ open, setOpen, inputRef, value, onChange, title, placeholder }) {
  const { t } = useTranslation(['table', 'common']);
  const v = value || '';
  const boxRef = useRef(null);
  useFindShortcut(boxRef, inputRef, open, setOpen);   // T2517: Ctrl+F
  return (
    <div ref={boxRef} className="flex items-center gap-1">
      {open && (
        <input ref={inputRef} value={v}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Escape') { onChange(''); setOpen(false); } }}
          onBlur={() => { if (!v) setOpen(false); }}
          placeholder={placeholder || t('toolbar.searchPlaceholder')}
          className={'text-base md:text-sm px-2 py-1 border rounded-lg focus:outline-none focus:border-accent transition-colors w-[min(180px,45vw)] md:w-[180px] ' + (v ? 'border-accent/60' : 'border-line')} />
      )}
      {open && v && (
        <button type="button" onClick={() => onChange('')} className="p-1.5 text-fg-faint hover:text-red-400" title={t('toolbar.clearSearch')} aria-label={t('toolbar.clearSearch')} style={{ lineHeight: 0 }}>
          <Trash2 size={12} />
        </button>
      )}
      <button type="button"
        onClick={() => { setOpen(!open); if (open) onChange(''); }}
        className={'p-1.5 rounded-lg transition-colors ' + (open ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title={title || t('toolbar.search')}>
        <Search size={14} />
      </button>
    </div>
  );
}
