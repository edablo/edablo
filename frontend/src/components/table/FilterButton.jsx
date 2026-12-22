// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/FilterButton.jsx
// Shared per-view user-filter control (T82): a funnel button with an active-count
// badge that opens FilterControl in a SmartPortal popover, plus a "reset to
// default" affordance. SINGLE SOURCE for the table toolbar AND the kanban viewer
// toolbar -- the heavy lifting (FilterControl + the WHERE derivation) was already
// shared; this unifies the thin button+popover wrapper too.
//
// Fully CONTROLLED: the parent owns `open`/`setOpen` and the anchor `btnRef`, and
// the filter `value` ({logicalOperator, conditions}) / `onChange`. `allowedTitles`
// restricts the field picker (table: visible columns; kanban: omitted == all
// fields). The popover internals match the table's original markup verbatim.
import { Funnel, RotateCcw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import FilterControl from '../FilterControl';
import SmartPortal from '../SmartPortal';

export default function FilterButton({ open, setOpen, btnRef, tableId, value, onChange, allowedTitles, title }) {
  const { t } = useTranslation(['table', 'common']);
  const n = value?.conditions?.length ?? 0;
  return (
    <div className="relative" ref={btnRef}>
      <button type="button" onClick={() => setOpen(!open)}
        className={'relative p-1.5 rounded-lg transition-colors ' + (
          open ? 'bg-accent-bg text-accent'
            : n > 0 ? 'text-accent hover:bg-surface-2'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title={title || t('toolbar.filter')}>
        <Funnel size={14} strokeWidth={2} />
        {n > 0 && (
          <span className="absolute -top-1 -right-1 text-2xs font-bold text-accent leading-none" style={{ lineHeight: 1 }}>{n}</span>
        )}
      </button>
      {open && (
        <SmartPortal anchor={btnRef} onClose={() => setOpen(false)} overlapAnchor>
          {/* T711: 720 px was a hard floor -- on a phone the right half (value,
              delete, reset) sat off-screen. Width now yields to the viewport that
              SmartPortal publishes; height caps and scrolls the same way. */}
          <div className="bg-popover rounded-xl shadow-menu border border-line p-3 overflow-y-auto" style={{ width: 'min(720px, var(--sp-max-w, calc(100vw - 16px)))', maxWidth: 900, maxHeight: 'var(--sp-max-h, 85vh)' }}>
            <FilterControl
              tableId={tableId}
              value={value}
              onChange={onChange}
              allowedTitles={allowedTitles}
              showToolbar={false}
            />
            <div className="pt-2 mt-1 border-t border-line flex justify-end">
              <button type="button"
                onClick={() => { if (n > 0) onChange({ logicalOperator: 'and', conditions: [] }); }}
                className={'flex items-center gap-1 text-xs transition-colors px-2 py-1 ' + (n > 0 ? 'text-fg-faint hover:text-fg-2 cursor-pointer' : 'text-fg-faint cursor-default')}>
                <RotateCcw size={12} /> {t('common:resetToDefault')}
              </button>
            </div>
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
