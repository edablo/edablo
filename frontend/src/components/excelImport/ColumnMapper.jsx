// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/ColumnMapper.jsx — T72 S1 (+ shared field picker)
// Header→field mapping table: one row per detected Excel column (its label, a
// "→", and a searchable target-field picker, plus a "skip" option). A field
// already chosen for another column — or reserved as a bulk default (S5) — is
// disabled (one source per field). Field types that can't be import targets are
// listed below the table with the reason.
//
// The picker is the shared FieldPicker (search box + icon+label rows via
// SmartPortal) — the SAME control the bulk-default section uses (one source, not
// a native <select>, so per-option type icons work).
//
// T2440: a column with no field can get one. "+ Create field" turns the row into
// a name box + type picker seeded with the proposal from inferTypes (the reason
// is in the tooltip, so the person can see why and disagree); "Create all
// missing fields" does that for every unmapped column at once. Nothing is
// created here -- the mapping just holds `new:<column>` until Import. With
// `newTable` every row is a new field (or skipped) and one is the primary.
import { useMemo, useState } from 'react';
import { ChevronRight, Plus, X, Star } from 'lucide-react';
import { isMappable, unsupportedReason } from './coerce';
import { NEW_FIELD_TYPES, isNewKey, newKey } from './inferTypes';
import FieldPicker from './FieldPicker';
import { ACCENT } from '../../constants';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

const typeLabel = (t) => NEW_FIELD_TYPES.find(x => x.type === t)?.label || t;

export default function ColumnMapper({ headers = [], fields = EMPTY_LIST, mapping = EMPTY_OBJECT, onChange, reservedKeys = null,
                                       canCreate = false, specs = EMPTY_OBJECT, onSpec = null, nameErrors = EMPTY_OBJECT,
                                       newTable = false, primaryIndex = null, onPrimary = null }) {
  const writable = useMemo(() => (fields || []).filter(f => isMappable(f) && !f.pending), [fields]);
  const used = useMemo(() => {
    const s = new Set();
    for (const k of Object.values(mapping)) if (k) s.add(k);
    return s;
  }, [mapping]);
  // Disabled targets = already-mapped ∪ reserved-as-default (FieldPicker never
  // disables a row's own current value).
  const disabledKeys = useMemo(
    () => new Set([...used, ...(reservedKeys ? Array.from(reservedKeys) : [])]),
    [used, reservedKeys],
  );
  const mappedCount = used.size;
  const missing = headers.filter(h => !mapping[h.index]);

  const set = (index, key) => onChange?.({ ...mapping, [index]: key });
  const createAll = () => {
    const next = { ...mapping };
    for (const h of missing) next[h.index] = newKey(h.index);
    onChange?.(next);
  };

  // Only one row's popover open at a time (controlled open on FieldPicker).
  const [openIndex, setOpenIndex] = useState(null);

  return (
    <div>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-xs font-medium text-fg-2">{newTable ? 'Fields of the new table' : 'Map columns to fields'}</span>
        <span className="flex items-center gap-3">
          {canCreate && !newTable && missing.length > 0 && (
            <button type="button" onClick={createAll} data-import-create-all
                    className="inline-flex items-center gap-1 text-xs font-medium hover:underline" style={{ color: ACCENT }}>
              <Plus size={12} /> Create all missing fields ({missing.length})
            </button>
          )}
          <span className="text-xs text-fg-faint">{mappedCount} of {headers.length} {newTable ? 'included' : 'mapped'}</span>
        </span>
      </div>

      <div className="rounded-lg border border-line divide-y divide-line overflow-y-auto"
           style={{ maxHeight: 'calc(16rem + var(--import-grow, 0px))' }}>{/* T2079: grows with the resized modal */}
        {headers.map(h => (
          <div key={h.index} className="flex items-center gap-2 px-3 py-1.5">
            <div className="w-[44%] min-w-0 text-sm text-fg-2 truncate"
                 title={h.label || `column ${h.index + 1}`}>
              {h.label || <span className="italic text-fg-faint">column {h.index + 1}</span>}
            </div>
            <span className="text-fg-faint text-sm flex-shrink-0">→</span>
            {isNewKey(mapping[h.index]) ? (
              <NewFieldRow spec={specs[h.index]} error={nameErrors[h.index]}
                           onSpec={patch => onSpec?.(h.index, patch)}
                           onCancel={() => set(h.index, '')}
                           isPrimary={newTable && primaryIndex === h.index}
                           onPrimary={newTable ? () => onPrimary?.(h.index) : null} />
            ) : newTable ? (
              <button type="button" onClick={() => set(h.index, newKey(h.index))}
                      className="flex-1 min-w-0 text-left text-sm italic text-fg-faint hover:text-fg-2">— skipped · include —</button>
            ) : (
              <>
                <FieldPicker
                  fields={writable}
                  value={mapping[h.index] || ''}
                  onPick={key => { set(h.index, key); setOpenIndex(null); }}
                  disabledKeys={disabledKeys}
                  allowSkip
                  placeholder="— skip —"
                  triggerClassName="flex-1 min-w-0"
                  open={openIndex === h.index}
                  onOpenChange={o => setOpenIndex(o ? h.index : null)}
                />
                {canCreate && !mapping[h.index] && (
                  <button type="button" onClick={() => set(h.index, newKey(h.index))} data-import-create-field
                          title={specs[h.index] ? `Proposed: ${typeLabel(specs[h.index].type)} (${specs[h.index].reason})` : undefined}
                          className="flex-shrink-0 inline-flex items-center gap-0.5 text-xs font-medium hover:underline" style={{ color: ACCENT }}>
                    <Plus size={12} /> Create field
                  </button>
                )}
              </>
            )}
          </div>
        ))}
      </div>

      <UnsupportedHint fields={fields} />
    </div>
  );
}

// One column that becomes a NEW field: editable name, type (the proposal is
// marked and its reason is the tooltip), a star for the primary field when a
// whole table is being made, and X to go back to "skip".
function NewFieldRow({ spec, error, onSpec, onCancel, isPrimary, onPrimary }) {
  if (!spec) return null;
  return (
    <div className="flex-1 min-w-0" data-import-new-field>
      <div className="flex items-center gap-1.5">
        <input value={spec.name} onChange={e => onSpec({ name: e.target.value })} aria-label="New field name"
               className="flex-1 min-w-0 px-2 py-1 text-sm rounded-lg border outline-none bg-surface"
               style={{ borderColor: error ? 'var(--danger)' : ACCENT }} />
        <select value={spec.type} onChange={e => onSpec({ type: e.target.value })} aria-label="New field type"
                title={`Proposed: ${typeLabel(spec.proposed)} - ${spec.reason}`}
                className="w-[128px] flex-shrink-0 px-1.5 py-1 text-xs rounded-lg border border-line outline-none bg-surface">
          {NEW_FIELD_TYPES.map(t => (
            <option key={t.type} value={t.type}>{t.label}{t.type === spec.proposed ? ' *' : ''}</option>
          ))}
        </select>
        {onPrimary && (
          <button type="button" onClick={onPrimary} title={isPrimary ? 'Primary field (names each record)' : 'Make this the primary field'}
                  className="flex-shrink-0" style={{ color: isPrimary ? ACCENT : 'var(--fg-faint)' }}>
            <Star size={14} fill={isPrimary ? 'currentColor' : 'none'} />
          </button>
        )}
        <button type="button" onClick={onCancel} title={onPrimary ? 'Leave this column out' : 'Do not create - skip this column'}
                className="flex-shrink-0 text-fg-faint hover:text-fg-2"><X size={14} /></button>
      </div>
      <div className={'text-2xs mt-0.5 ' + (error ? 'text-danger' : 'text-fg-faint')}>
        {error || (spec.type === spec.proposed ? `New field · ${spec.reason}` : `New field · proposed ${typeLabel(spec.proposed)}`)}
      </div>
    </div>
  );
}

function UnsupportedHint({ fields }) {
  const [open, setOpen] = useState(false);
  const skipped = (fields || [])
    .map(f => ({ name: f.name, reason: unsupportedReason(f) }))
    .filter(x => x.reason);
  if (!skipped.length) return null;
  return (
    <div className="mt-2 text-xs text-fg-faint">
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="inline-flex items-center gap-1 hover:text-fg-2"
      >
        <ChevronRight size={12} className="flex-shrink-0"
          style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        {skipped.length} field{skipped.length === 1 ? '' : 's'} can’t be import targets
      </button>
      {open && (
        <p className="mt-1 pl-4 leading-relaxed">
          {skipped.map(x => x.name).join(', ')}.
        </p>
      )}
    </div>
  );
}
