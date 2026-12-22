// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MultiSelectControl.jsx
// T2031: split out of FieldDisplay.jsx (file-size cap) when the multi-select
// gained its Display modes. FieldDisplay re-exports it, so every existing
// `import { MultiSelectControl } from './FieldDisplay'` keeps working.
import { useState, useRef, useEffect } from 'react';
import { Check, ChevronDown } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { ManageOptionsButton, SelectOptionsModal } from './SelectOptionsManager';
import { chipStyle } from '../utils/chipColors';

const badgeColors = chipStyle;

// Same markup as FieldDisplay's Badge; kept local because importing Badge back
// from FieldDisplay (which re-exports this module) would be an import cycle.
function OptionChip({ label, color }) {
  const { bg, fg } = badgeColors(color);
  return <span className="edablo-chip text-xs font-semibold" style={{ background: bg, color: fg }}>{label}</span>;
}

// MultiSelectControl — editable multi-select: chips trigger + portaled checklist.
// Title-keyed (the panel select layer keys by option title; the form schema has
// no option ids). value = array of option titles. Picking toggles membership and
// commits immediately. Read-only (editable=false) renders chips only.
// T2031: `selectMode` mirrors SingleSelectControl's axis, set per placement in the
// field-widget setup:
//   'dropdown' (default) -- chips trigger + portaled checklist (unchanged)
//   'list'               -- checkbox rows, always visible
//   'chips'              -- every option as a toggle chip in one wrap row;
//                           selected = option colour, unselected = muted outline
// In 'list' / 'chips' a read-only placement still shows ALL options with the
// selected ones marked -- that is the point of choosing those modes.
// `valueLayout` (dropdown mode only): how the SELECTED chips sit in the collapsed
// trigger / read-only display -- 'inline' (default, wrap side by side) |
// 'stacked' (one under another; for long values like diet or project names).
export function MultiSelectControl({ field, value, onChange, editable = false, allowAddOptions = false, textCls = 'text-sm', selectMode = 'dropdown', valueLayout = 'inline' }) {
  const { t } = useTranslation('table');
  const [mgrOpen, setMgrOpen] = useState(false);
  const [optOverride, setOptOverride] = useState(null);
  useEffect(() => { setOptOverride(null); }, [field?.options]);
  const options = optOverride ?? (field?.options ?? []);
  const asStr = v => (v && typeof v === 'object' ? (v.value ?? v.title ?? v.name ?? '') : String(v ?? ''));
  const cur = (Array.isArray(value) ? value : (value == null || value === '' ? [] : [value])).map(asStr).filter(Boolean);
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  const chipSize = ({ 'text-sm': 'text-xs', 'text-lg': 'text-sm', 'text-xl': 'text-base', 'text-2xs': 'text-2xs' })[textCls.split(' ')[0]] ?? 'text-xs';
  const toggle = t => onChange(cur.includes(t) ? cur.filter(x => x !== t) : [...cur, t]);

  const chips = cur.length
    ? <span className={(valueLayout === 'stacked' ? 'flex flex-col items-start gap-1' : 'flex flex-wrap gap-1') + ' min-w-0'}>{cur.map(t => <OptionChip key={t} label={t} color={(options.find(o => o.title === t) || {}).color} />)}</span>
    : <span className="text-fg-faint">&nbsp;</span>;

  const mgrBtn = editable && allowAddOptions && field?.id != null;
  const mgrModal = mgrBtn && (
    <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={field.id}
      fieldLabel={field?.displayLabel || field?.name || field?.title || 'options'} onSaved={setOptOverride} />
  );

  // ---- LIST MODE (T2031) ----
  if (selectMode === 'list') {
    return (
      <>
        <div className="flex flex-col gap-0.5">
          {mgrBtn && (
            <div className="flex items-center justify-end pb-0.5">
              <ManageOptionsButton onClick={() => setMgrOpen(true)} />
            </div>
          )}
          {options.length === 0 && <div className="px-1.5 py-1 text-xs text-fg-faint">{t('controls.noOptions')}</div>}
          {options.map(o => {
            const sel = cur.includes(o.title);
            const { bg, fg } = badgeColors(o.color);
            return (
              <button type="button" key={o.title} disabled={!editable} onMouseDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); if (editable) toggle(o.title); }}
                className={'w-full flex items-center gap-2 text-left rounded-lg px-1.5 py-1 transition-colors '
                  + (editable ? 'cursor-pointer hover:bg-accent-bg/30' : 'cursor-default')}>
                <span className={'inline-flex w-3.5 h-3.5 rounded-lg border-2 items-center justify-center flex-shrink-0 ' + (sel ? 'border-accent bg-accent' : 'border-line-2')}>
                  {sel && <Check size={12} className="text-accent-fg" strokeWidth={3} />}
                </span>
                <span className={`edablo-chip ${chipSize} font-semibold`} style={{ background: bg, color: fg }}>{o.title}</span>
              </button>
            );
          })}
          {editable && cur.length > 0 && (
            <button type="button" onMouseDown={e => e.stopPropagation()}
              onClick={e => { e.stopPropagation(); onChange([]); }}
              className="text-left text-2xs text-fg-faint hover:text-accent px-1.5 pt-0.5">
              Clear all
            </button>
          )}
        </div>
        {mgrModal}
      </>
    );
  }

  // ---- CHIPS MODE (T2031) ----
  if (selectMode === 'chips') {
    return (
      <>
        <div className="flex flex-wrap items-center gap-1">
          {options.length === 0 && <span className="text-xs text-fg-faint">{t('controls.noOptions')}</span>}
          {options.map(o => {
            const sel = cur.includes(o.title);
            const { bg, fg } = badgeColors(o.color);
            return (
              <button type="button" key={o.title} disabled={!editable} aria-pressed={sel}
                onMouseDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); if (editable) toggle(o.title); }}
                className={`edablo-chip ${chipSize} font-semibold border transition-colors `
                  + (editable ? 'cursor-pointer ' : 'cursor-default ')
                  + (sel ? 'border-transparent' : 'bg-transparent border-line text-fg-faint' + (editable ? ' hover:border-accent/60 hover:text-fg-2' : ''))}
                style={sel ? { background: bg, color: fg } : undefined}>
                {o.title}
              </button>
            );
          })}
          {mgrBtn && <ManageOptionsButton onClick={() => setMgrOpen(true)} />}
        </div>
        {mgrModal}
      </>
    );
  }

  if (!editable) return chips;

  return (
    <>
      <button ref={btnRef} type="button" onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); setOpen(o => !o); }}
        className={'w-full flex items-center justify-between gap-2 rounded-lg px-3 py-1.5 border bg-surface transition-colors ' + (open ? 'border-accent' : 'border-line hover:border-accent/60')}>
        <span className="min-w-0 flex items-center">{chips}</span>
        <ChevronDown size={16} className="flex-shrink-0" style={{ color: 'var(--fg-faint)' }} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div className="bg-surface border border-line rounded-xl shadow-menu" style={{ width: btnRef.current?.offsetWidth, minWidth: 200 }}>
            {allowAddOptions && field?.id != null && (
              <div className="flex items-center justify-end px-1.5 pt-1">
                <ManageOptionsButton onClick={() => setMgrOpen(true)} />
              </div>
            )}
            <div className="py-1 max-h-72 overflow-auto">
              {options.length === 0
                ? <div className="px-3 py-1.5 text-xs text-fg-faint">{t('controls.noOptions')}</div>
                : options.map(o => {
                    const sel = cur.includes(o.title);
                    const { bg, fg } = badgeColors(o.color);
                    return (
                      <button type="button" key={o.title} onMouseDown={e => e.stopPropagation()}
                        onClick={e => { e.stopPropagation(); toggle(o.title); }}
                        className="w-full flex items-center gap-2 text-left rounded-lg px-2 py-1 cursor-pointer hover:bg-accent-bg/30">
                        <span className={'inline-flex w-3.5 h-3.5 rounded-lg border-2 items-center justify-center flex-shrink-0 ' + (sel ? 'border-accent bg-accent' : 'border-line-2')}>
                          {sel && <Check size={12} className="text-accent-fg" strokeWidth={3} />}
                        </span>
                        <span className={`edablo-chip ${chipSize} font-semibold`} style={{ background: bg, color: fg }}>{o.title}</span>
                      </button>
                    );
                  })}
              {cur.length > 0 && (
                <button type="button" onMouseDown={e => e.stopPropagation()}
                  onClick={e => { e.stopPropagation(); onChange([]); setOpen(false); }}
                  className="w-full text-left text-2xs text-fg-faint hover:text-accent px-3 py-1 mt-0.5 border-t border-line">
                  Clear all
                </button>
              )}
            </div>
          </div>
        </SmartPortal>
      )}
      {allowAddOptions && field?.id != null && (
        <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={field.id}
          fieldLabel={field?.displayLabel || field?.name || field?.title || 'options'} onSaved={setOptOverride} />
      )}
    </>
  );
}
