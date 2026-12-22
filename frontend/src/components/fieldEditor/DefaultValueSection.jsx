// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/DefaultValueSection.jsx — T81-S0: the "Default value"
// block (T11 native defaults + T52 panel-side field_meta defaults) with its
// colour-aware pickers (rating glyphs, single/multi select chip dropdowns,
// linked-record default). Markup verbatim from the FieldEditorModal.jsx
// monolith; state stays in the orchestrator.
import { useState, useEffect, useRef } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';
import SmartPortal from '../SmartPortal';
import LinkedRecordPicker from '../LinkedRecordPicker';
import { chipStyle } from '../../utils/chipColors';
import { resolveRatingStyle, CB_FILLED_IDS } from '../table/checkboxStyles';
import { ACCENT } from '../../constants';
import { ChevronDown } from 'lucide-react';
import { Check, Radio } from './bits';
import { inputCls, DEFAULT_VALUE_TYPES, TEXT_DEFAULT_TYPES,
  defaultScope } from './catalog';
import { HelpTip, HelpNote } from '../../help/HelpText';   // T1112: shared help registry

// T52: clickable rating glyphs for the panel-side default value (0..max). Uses
// the field's chosen glyph style (field_meta ratingStyle, falls back to star);
// clicking the current value clears it back to "no default".
function RatingDefaultPicker({ value, max, style, onChange }) {
  const { Component, icoId, active, inactive } = resolveRatingStyle(style);
  const fill = CB_FILLED_IDS.has(icoId);
  const v = Number.isFinite(value) ? value : 0;
  const n = Math.max(1, Math.min(20, Number(max) || 5));
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ display: 'flex', gap: 2 }}>
        {Array.from({ length: n }, (_, i) => {
          const idx = i + 1;
          const on  = idx <= v;
          return (
            <button key={idx} type="button" title={String(idx)}
              onClick={() => onChange(idx === v ? null : idx)}
              style={{ background: 'none', border: 'none', padding: 2, cursor: 'pointer', lineHeight: 0 }}>
              <Component size={20} color={on ? active : inactive} fill={fill ? (on ? active : inactive) : 'none'} strokeWidth={on ? 2.5 : 2} />
            </button>
          );
        })}
      </div>
      {v > 0
        ? <button type="button" onClick={() => onChange(null)} className="text-xs text-fg-faint hover:text-fg-2"
            style={{ background: 'none', border: 'none', cursor: 'pointer' }}>Clear</button>
        : <span className="text-xs text-fg-faint">No default</span>}
    </div>
  );
}

// ── T11 helpers: color-aware default pickers ────────────────────
// Canonical select chip — same shape as FieldDisplay / table cells (rounded-lg
// rectangle, not a pill). Color comes from chipStyle (single source of truth).
function _Chip({ option, children }) {
  const cs = chipStyle(option.color);
  return (
    <span className="px-2 py-0.5 rounded-lg text-xs font-semibold"
      style={{ background: cs.bg, color: cs.fg, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
      {option.value}{children}
    </span>
  );
}

// Single-select default: dropdown of colored chips. No checkbox — single choice,
// the active row is highlighted (mirrors the single-select radio pattern).
function SelectDefaultPicker({ options, value, onChange }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const btnRef  = useRef(null);
  const inpRef  = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  useEffect(() => { if (open) { setQuery(''); setTimeout(() => inpRef.current?.focus(), 40); } }, [open]);

  const filtered = options.filter(o => !query || o.value.toLowerCase().includes(query.toLowerCase()));
  const sel      = options.find(o => o.id === value);

  return (
    <div style={{ position: 'relative' }}>
      <button ref={btnRef} type="button"
        onClick={() => setOpen(v => !v)}
        className="w-full text-sm border border-line rounded-lg px-3 py-2 bg-surface outline-none focus:border-accent flex items-center gap-2 text-left"
        style={{ minHeight: 38 }}>
        {sel
          ? <_Chip option={sel} />
          : <span style={{ color: 'var(--fg-faint)' }}>— No default —</span>}
        <ChevronDown size={14} style={{ marginLeft: 'auto', color: 'var(--fg-faint)', flexShrink: 0 }} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div style={{ background: 'var(--popover)', border: '1px solid var(--line)', borderRadius: 'calc(12px * var(--radius-factor, 1))',
            boxShadow: 'var(--shadow-menu)', minWidth: 180, maxWidth: 300 }}>
            <div style={{ padding: '6px 8px', borderBottom: '1px solid var(--line)' }}>
              <input ref={inpRef} value={query} onChange={e => setQuery(e.target.value)} placeholder="Search…"
                className="w-full text-xs px-2 py-1 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
            </div>
            <div style={{ maxHeight: 210, overflowY: 'auto' }}>
              <button type="button" onClick={() => { onChange(null); setOpen(false); }}
                className={'w-full text-left px-3 py-1.5 text-xs transition-colors '
                  + (value == null ? 'bg-accent-bg text-accent-strong font-medium' : 'text-fg-faint hover:bg-canvas')}>
                — No default —
              </button>
              {filtered.map(o => (
                <button type="button" key={o.id} onClick={() => { onChange(o.id); setOpen(false); }}
                  className={'w-full text-left px-3 py-1.5 transition-colors '
                    + (o.id === value ? 'bg-accent-bg' : 'hover:bg-canvas')}>
                  <_Chip option={o} />
                </button>
              ))}
            </div>
          </div>
        </SmartPortal>
      )}
    </div>
  );
}

// Multiple-select default: removable chips above + dropdown with checkbox left
// (checkbox communicates "pick several").
function MultiSelectDefaultPicker({ options, value, onChange }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const btnRef = useRef(null);
  const inpRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  useEffect(() => { if (open) { setQuery(''); setTimeout(() => inpRef.current?.focus(), 40); } }, [open]);

  const filtered = options.filter(o => !query || o.value.toLowerCase().includes(query.toLowerCase()));
  const selOpts  = options.filter(o => (value || []).includes(o.id));
  const toggle   = (id) => onChange((value || []).includes(id) ? (value || []).filter(x => x !== id) : [...(value || []), id]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {/* Selected chips — canonical shape + full color */}
      {selOpts.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
          {selOpts.map(o => {
            const cs = chipStyle(o.color);
            return (
              <_Chip key={o.id} option={o}>
                <button type="button" onClick={() => toggle(o.id)}
                  style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '0 0 0 1px',
                    color: cs.fg, opacity: 0.7, lineHeight: 1, display: 'flex' }} className="text-xs">×</button>
              </_Chip>
            );
          })}
        </div>
      )}
      {/* Dropdown trigger */}
      <div style={{ position: 'relative' }}>
        <button ref={btnRef} type="button" onClick={() => setOpen(v => !v)}
          className="w-full text-sm border border-line rounded-lg px-3 py-2 bg-surface outline-none focus:border-accent flex items-center justify-between gap-2 text-left"
          style={{ minHeight: 38 }}>
          <span className="text-xs text-fg-faint">
            {selOpts.length ? `${selOpts.length} selected — add more…` : '— No default —'}
          </span>
          <ChevronDown size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
        </button>
        {open && (
          <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
            <div style={{ background: 'var(--popover)', border: '1px solid var(--line)', borderRadius: 'calc(12px * var(--radius-factor, 1))',
              boxShadow: 'var(--shadow-menu)', minWidth: 180, maxWidth: 300 }}>
              <div style={{ padding: '6px 8px', borderBottom: '1px solid var(--line)' }}>
                <input ref={inpRef} value={query} onChange={e => setQuery(e.target.value)} placeholder="Search…"
                  className="w-full text-xs px-2 py-1 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
              </div>
              <div style={{ maxHeight: 210, overflowY: 'auto' }}>
                {filtered.length === 0
                  ? <div className="text-xs text-fg-faint text-center py-2">No results</div>
                  : filtered.map(o => {
                    const sel = (value || []).includes(o.id);
                    return (
                      <button type="button" key={o.id} onClick={() => toggle(o.id)}
                        className={'w-full text-left px-3 py-1.5 flex items-center gap-2 transition-colors '
                          + (sel ? 'bg-accent-bg' : 'hover:bg-canvas')}>
                        <input type="checkbox" readOnly checked={sel}
                          style={{ margin: 0, accentColor: ACCENT, flexShrink: 0 }} />
                        <_Chip option={o} />
                      </button>
                    );
                  })
                }
              </div>
            </div>
          </SmartPortal>
        )}
      </div>
    </div>
  );
}

// T722: the list of default-capable types moved to catalog.js (DEFAULT_VALUE_TYPES)
// so the editor and the DefaultValuesPanel overview read the SAME set.

// Default value — T11 native (7 types) + T52 panel-side (rating / specific date
// / duration / long text / link).
export default function DefaultValueSection({
  type, isEdit, tableId, fieldId,
  textDefault, setTextDefault, numDefault, setNumDefault, boolDefault, setBoolDefault,
  dateDefaultMode, setDateDefaultMode, dvDate, setDvDate,
  dvRating, setDvRating, ratingMax, ratStyle,
  dvDuration, setDvDuration, durationFormat,
  dvLongText, setDvLongText,
  dvLink, onLinkDefaultSave,
  ssDefault, setSsDefault, msDefault, setMsDefault, options,
}) {
  if (!DEFAULT_VALUE_TYPES.has(type)) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
      <span className="text-2xs font-semibold uppercase text-fg-muted">
        Default value
        {defaultScope(type) === 'native' && <HelpTip id="field.defaultValueAllSources" />}
      </span>
      {/* T722 / T1112: state the reach of THIS type's default right where it is
          set. 'edablo only' means a row created by n8n or the raw Baserow API
          will not get it -- a warn-tone fact, so one line stays visible and the
          rest sits behind the trigger. */}
      {defaultScope(type) === 'panel' && <HelpNote id="field.defaultValue" />}
      {TEXT_DEFAULT_TYPES.has(type) && (
        <input type="text" value={textDefault} onChange={e => setTextDefault(e.target.value)}
          placeholder="Empty by default"
          className={inputCls} />
      )}
      {type === 'number' && (
        <input type="number" value={numDefault} onChange={e => setNumDefault(e.target.value)}
          placeholder="Empty by default"
          className={inputCls} style={{ maxWidth: 180 }} />
      )}
      {type === 'boolean' && (
        <Check checked={boolDefault} onChange={setBoolDefault} label="Check by default" />
      )}
      {type === 'date' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <Radio checked={dateDefaultMode === 'none'}     onChange={() => setDateDefaultMode('none')}     label="No default" />
          <Radio checked={dateDefaultMode === 'today'}    onChange={() => setDateDefaultMode('today')}    label="Today (current date, dynamic)" />
          <Radio checked={dateDefaultMode === 'specific'} onChange={() => setDateDefaultMode('specific')} label="Specific date" />
          {dateDefaultMode === 'specific' && (
            <input type="date" value={dvDate} onChange={e => setDvDate(e.target.value)}
              className={inputCls} style={{ maxWidth: 200, marginLeft: 22 }} />
          )}
        </div>
      )}
      {type === 'rating' && (
        <RatingDefaultPicker value={dvRating} max={ratingMax} style={ratStyle} onChange={setDvRating} />
      )}
      {type === 'duration' && (
        <input type="text" value={dvDuration} onChange={e => setDvDuration(e.target.value)}
          placeholder={durationFormat}
          className={inputCls} style={{ maxWidth: 200 }} />
      )}
      {type === 'long_text' && (
        <textarea value={dvLongText} onChange={e => setDvLongText(e.target.value)} rows={2}
          placeholder="Empty by default"
          className={inputCls} style={{ resize: 'vertical', minHeight: 52 }} />
      )}
      {type === 'link_row' && (isEdit ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <div style={{ border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <LinkedRecordPicker
              currentLinks={dvLink}
              field={`field_${fieldId}`}
              brTableId={tableId}
              brFieldId={fieldId}
              multi
              rowPx={38}
              onSave={onLinkDefaultSave}
            />
          </div>
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>New records start linked to the chosen record(s).</span>
        </div>
      ) : (
        <span className="text-xs" style={{ color: 'var(--fg-faint)' }}>Save the field first, then reopen to set a default link.</span>
      ))}
      {type === 'single_select' && (
        <SelectDefaultPicker
          options={options}
          value={ssDefault}
          onChange={setSsDefault}
        />
      )}
      {type === 'multiple_select' && options.length > 0 && (
        <MultiSelectDefaultPicker
          options={options}
          value={msDefault}
          onChange={setMsDefault}
        />
      )}
    </div>
  );
}
