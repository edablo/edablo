// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/DefaultValuesSection.jsx — T72 S5
// Bulk default values for the Excel importer: pick a target field NOT fed by an
// Excel column and give it a constant value applied to EVERY imported row (like
// form-field defaults, but for a bulk insert). Supports a static value per type,
// a date "dynamic" token (import date / import time), single-select by option,
// and links via the compact FilterControl link picker. The raw editor value is
// stored verbatim per field; coerce.resolveDefault turns it into the write value
// at build time. A field can be EITHER column-mapped OR a default (this section's
// add-list excludes already-mapped fields; a mapped column always wins).
import { useMemo } from 'react';
import { X } from 'lucide-react';
import { ACCENT } from '../../constants';
import { fieldUidt, isMappable } from './coerce';
import FieldPicker from './FieldPicker';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import LinkedRecordPicker from '../FilterControl/LinkedRecordPicker';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import { inputCls as mkInputCls } from '../fieldDensity';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

// initial raw value when a field is first added as a default
function initialValue(uidt) {
  if (uidt === 'Boolean') return false;
  if (uidt === 'Date') return { __dyn: 'today' };   // sensible bulk default: import date
  if (uidt === 'LinkToAnotherRecord') return '[]';
  return '';
}

export default function DefaultValuesSection({ tableId, fields = EMPTY_LIST, mapping = EMPTY_OBJECT, defaults = EMPTY_OBJECT, onChange }) {
  const fieldByKey = useMemo(() => new Map((fields || []).map(f => [f.field_key, f])), [fields]);
  const mappedKeys = useMemo(() => {
    const s = new Set();
    for (const k of Object.values(mapping)) if (k) s.add(k);
    return s;
  }, [mapping]);

  const entries = Object.keys(defaults).map(fk => fieldByKey.get(fk)).filter(Boolean);
  const addable = useMemo(
    () => (fields || []).filter(f => isMappable(f) && !mappedKeys.has(f.field_key) && defaults[f.field_key] === undefined),
    [fields, mappedKeys, defaults],
  );

  const set    = (fk, v) => onChange?.({ ...defaults, [fk]: v });
  const add    = (fk) => { const f = fieldByKey.get(fk); if (f) set(fk, initialValue(fieldUidt(f))); };
  const remove = (fk) => { const next = { ...defaults }; delete next[fk]; onChange?.(next); };

  return (
    <div>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-xs font-medium text-fg-2">
          Default values <span className="font-normal text-fg-faint">— applied to every imported row</span>
        </span>
        {addable.length > 0 ? (
          <FieldPicker
            fields={addable}
            value=""
            onPick={fk => { if (fk) add(fk); }}
            placeholder="+ Add default…"
            triggerClassName="text-xs"
          />
        ) : (
          <span className="text-xs text-fg-faint">All fields used</span>
        )}
      </div>

      {entries.length === 0 ? (
        <p className="text-xs text-fg-faint">
          None. Add a field to set a constant on every row — e.g. a status, an import date, or a fixed linked record.
        </p>
      ) : (
        <div className="rounded-lg border border-line divide-y divide-line">
          {entries.map(f => (
            <div key={f.field_key} className="flex items-center gap-2 px-3 py-1.5">
              <div className="w-[38%] min-w-0 flex items-center gap-1.5 text-sm text-fg-2">
                <FieldTypeIcon uidt={fieldUidt(f)} size={12} className="flex-shrink-0" style={{ color: 'var(--fg-faint)' }} />
                <span className="truncate" title={f.name}>{f.name}</span>
              </div>
              <span className="text-fg-faint text-sm flex-shrink-0">=</span>
              <div className="flex-1 min-w-0">
                <DefaultValueEditor field={f} tableId={tableId}
                                    value={defaults[f.field_key]} onChange={v => set(f.field_key, v)} />
              </div>
              <button onClick={() => remove(f.field_key)} title="Remove default"
                      className="flex-shrink-0 text-fg-faint hover:text-red-500"><X size={14} /></button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const inputCls = mkInputCls('form', 'w-full');

function DefaultValueEditor({ field, tableId, value, onChange }) {
  const uidt = fieldUidt(field);

  if (uidt === 'LinkToAnotherRecord') {
    const fid = parseInt(String(field.field_key).replace('field_', ''), 10);
    return <LinkedRecordPicker tableId={tableId} fieldId={fid} value={value || '[]'} onChange={onChange} multi />;
  }

  if (uidt === 'Boolean') {
    return (
      <label className="inline-flex items-center gap-1.5 text-sm text-fg-2 cursor-pointer">
        <input type="checkbox" checked={!!value} onChange={e => onChange(e.target.checked)} />
        {value ? 'Yes' : 'No'}
      </label>
    );
  }

  if (uidt === 'Date') {
    const mode = value && typeof value === 'object' && value.__dyn ? value.__dyn : 'static';
    return (
      <div className="flex items-center gap-1.5">
        <select value={mode} className={inputCls} style={{ maxWidth: 130 }}
                onChange={e => onChange(e.target.value === 'static' ? '' : { __dyn: e.target.value })}>
          <option value="static">Fixed date</option>
          <option value="today">Import date</option>
          <option value="now">Import time</option>
        </select>
        {mode === 'static' && (
          <input type="date" className={inputCls} value={typeof value === 'string' ? value : ''}
                 onChange={e => onChange(e.target.value)} />
        )}
      </div>
    );
  }

  if (uidt === 'MultipleSelect') {
    const opts = field.select_options || [];
    if (!opts.length) return <span className="text-xs text-fg-faint">no options</span>;
    const selected = new Set(String(value || '').split(/[;,]/).map(s => s.trim()).filter(Boolean));
    const toggle = (name) => {
      const next = new Set(selected);
      if (next.has(name)) next.delete(name); else next.add(name);
      onChange(Array.from(next).join(', '));
    };
    return (
      <div className="flex flex-wrap gap-1">
        {opts.map(o => {
          const on = selected.has(String(o.value));
          return (
            <button key={o.id} type="button" onClick={() => toggle(String(o.value))}
              className="px-1.5 py-0.5 text-xs rounded-full border transition-colors"
              style={on ? { background: ACCENT, color: 'var(--accent-fg)', borderColor: ACCENT }
                        : { color: 'var(--fg-faint)', borderColor: 'var(--line)' }}>
              {o.value}
            </button>
          );
        })}
      </div>
    );
  }

  if (uidt === 'SingleSelect') {
    const opts = field.select_options || [];
    return (
      <Select density="inline" className="w-full"
        value={typeof value === 'string' ? value : ''} onChange={onChange}
        options={[{ value: '', label: '— none —' },
          ...opts.map(o => ({ value: o.value, label: o.value }))]} />
    );
  }

  if (uidt === 'Number' || uidt === 'Rating') {
    return <input type="number" className={inputCls} placeholder="value"
                  value={typeof value === 'string' ? value : ''} onChange={e => onChange(e.target.value)} />;
  }

  // Text / LongText / URL / Email / PhoneNumber
  return <input type="text" className={inputCls} placeholder="value"
                value={typeof value === 'string' ? value : ''} onChange={e => onChange(e.target.value)} />;
}
