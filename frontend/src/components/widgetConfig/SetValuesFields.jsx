// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/SetValuesFields.jsx — T1528: configuring the
// "Set field values" button action (the maintainer, 2026-09-12: "dorobić ekran konfiguracji").
//
// WHY THIS SCREEN EXISTS AT ALL. The action shipped working but unconfigurable:
// a button could only be created by hand-editing a record layout on disk. That is
// the shape T1568 had just finished removing from Raw Data — "configuration that
// cannot be configured" — and it was named as a known debt rather than discovered
// later. This closes it.
//
// VALUES ARE KEYED BY FIELD ID, not by title. The row PATCH speaks titles, and the
// server resolves ids to titles at press time (router_actions). Storing titles
// here would break on the first rename, and break SILENTLY: the button would go
// on reporting success while writing nothing.
//
// A FIELD TYPE THIS SCREEN CANNOT SET IS OFFERED AND DISABLED, WITH THE REASON —
// never hidden (style rule, T1123). A designer looking for "Attachment" must find
// out why it is unavailable, not conclude the panel forgot it.
import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { F, FS, FI, Toggle } from './PanelPrimitives';
import { getBrFields } from '../../api/baserow';
import { getFieldKind } from '../FilterControl/utils';

// What a button can write today. Deliberately a SHORT list: every kind here has
// a value editor below that produces exactly what the row PATCH expects. The
// rest are refused by name rather than half-supported — a picker that accepts a
// value the endpoint then rejects moves the failure to press time, which is the
// one place this ticket exists to keep clean.
const SETTABLE = {
  text: 'text', number: 'number', date: 'date', boolean: 'boolean', singleSelect: 'singleSelect',
};
// T1528: the dynamic sources a value may use instead of a literal. MIRRORS
// _DYNAMIC_SOURCES in backend/router_actions.py -- the same vocabulary the record
// form already speaks (mode 'dynamic' + src), not a second spelling of it. The
// ticket asked for "tokeny {dzis}/{ja}"; that named the capability, and the panel
// already had an encoding for exactly this.
//
// ⚠ If these drift apart the failure is SILENT in the worst direction: the screen
// offers a source, the server does not know it, and the press writes nothing while
// the button reports success. check_setvalues_sources.cjs reads both sides.
export const DYNAMIC_SOURCES = {
  today:       { label: 'Today (when pressed)',          kinds: ['date'] },
  // T2009: postpone buttons. Plain calendar dates (no working days, no holidays);
  // nextMonday pressed on a Monday means the Monday a week later.
  tomorrow:    { label: 'Tomorrow (when pressed)',       kinds: ['date'] },
  nextMonday:  { label: 'Next Monday (when pressed)',    kinds: ['date'] },
  inOneWeek:   { label: 'In one week (when pressed)',    kinds: ['date'] },
  firstOfNextMonth: { label: '1st of next month (when pressed)', kinds: ['date'] },
  // Same day next month; 31 Jan -> last day of February.
  inOneMonth:  { label: 'In one month (when pressed)',   kinds: ['date'] },
  // T2035: from max(today, this field's current value) -- "extend", never shorten.
  nextFridayAfterValue: { label: 'Next Friday after the current date (extend)', kinds: ['date'] },
  // T2607: whole weeks from the same base, so a weekday stays that weekday.
  oneWeekAfterValue:   { label: 'One week after the current date (extend)', kinds: ['date'] },
  twoWeeksAfterValue:  { label: 'Two weeks after the current date (extend)', kinds: ['date'] },
  fourWeeksAfterValue: { label: 'Four weeks after the current date (extend)', kinds: ['date'] },
  // T2624: "paid" takes "amount". The field to copy is picked beside it.
  otherField:  { label: 'The value of another field', kinds: ['number', 'text', 'date'] },
  // ⚠ OPEN: 'now' resolves to a date-TIME ('2026-09-13T10:30') and is offered on
  // every date field, because nothing here can tell a date-with-time from a
  // date-only one -- getFieldKind maps Date and DateTime alike to 'date', and
  // router_baserow_schema's _TYPE_MAP maps the datefield model to "Date"
  // unconditionally, so the uidt does not carry it either. Whether Baserow
  // truncates or refuses a datetime written into a date-only field is UNVERIFIED
  // (Baserow was down during the T1628 cutover when this was found). If it
  // refuses, the failure lands at press time -- the one place this screen exists
  // to keep clean -- and the fix is to stop OFFERING it rather than to stop
  // resolving it, since a hand-written config may legitimately use it.
  now:         { label: 'Now (when pressed)',            kinds: ['date'] },
  currentUser: { label: 'The person who pressed it',     kinds: ['text'] },
};

const WHY_NOT = {
  multiSelect: 'several values at once — not yet',
  links: 'links to other records — not yet',
  file: 'files cannot be set from a button',
  rating: 'ratings are not yet settable here',
  formula_text: 'computed by a formula', formula_number: 'computed by a formula',
  lookup: 'looked up from a linked record',
  autonumber: 'assigned by the database', uuid: 'assigned by the database',
  password: 'write-only credential', collaborators: 'people fields — not yet',
  userSingle: 'filled in by the system',
};

export default function SetValuesFields({ a, setAction, tableId }) {
  const [fields, setFields] = useState(null);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return undefined; }
    getBrFields(tableId)
      // T2009: the endpoint answers {fields:[...]} (as every other caller reads
      // it). `r?.list || r` handed that OBJECT to .map below and the record
      // designer's section setup crashed on opening any set-values button
      // (GlitchTip 2026-10-23: "(r || []).map is not a function").
      .then(r => { if (alive) setFields(Array.isArray(r) ? r : (r?.fields ?? r?.list ?? [])); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);

  const values = a.values && typeof a.values === 'object' ? a.values : {};
  const rows = Object.keys(values);
  const byId = Object.fromEntries((fields || []).map(f => [String(f.id), f]));

  const setValue = (fid, v) => setAction({ values: { ...values, [fid]: v } });
  const removeRow = (fid) => {
    const next = { ...values }; delete next[fid];
    setAction({ values: next });
  };
  const addRow = () => {
    const free = (fields || []).find(f => SETTABLE[getFieldKind(f.uidt)] && values[String(f.id)] === undefined);
    if (free) setValue(String(free.id), defaultFor(getFieldKind(free.uidt)));
  };

  if (!tableId) {
    return <p className="text-xs text-fg-faint px-0.5">This action writes to the record the button sits in — open it on a record surface.</p>;
  }

  return (
    <>
      {rows.length === 0 && (
        <p className="text-xs text-fg-faint px-0.5">No fields yet — add the first one below.</p>
      )}
      {rows.map((fid) => {
        const f = byId[fid];
        const kind = f ? getFieldKind(f.uidt) : null;
        return (
          <div key={fid} className="flex items-end gap-2">
            <div className="flex-1 min-w-0">
              <F label="Field">
                <FS value={fid} onChange={(v) => { if (v === fid) return; const next = { ...values }; delete next[fid];
                       const nf = byId[v]; next[v] = defaultFor(nf ? getFieldKind(nf.uidt) : 'text'); setAction({ values: next }); }}
                  options={(fields || []).map(ff => {
                    const k = getFieldKind(ff.uidt);
                    const settable = !!SETTABLE[k];
                    return {
                      value: String(ff.id),
                      // Disabled options keep their REASON in the label, because a
                      // greyed row with no explanation reads as a bug.
                      label: settable ? ff.title : `${ff.title} — ${WHY_NOT[k] || 'not settable'}`,
                      disabled: !settable,
                    };
                  })} />
              </F>
            </div>
            <div className="flex-1 min-w-0">
              <ValueEditor field={f} kind={kind} fields={fields || []} value={values[fid]} onChange={(v) => setValue(fid, v)} />
            </div>
            <button type="button" onClick={() => removeRow(fid)} title="Remove this field"
              className="mb-1.5 text-fg-faint hover:text-danger"><Trash2 size={14} /></button>
          </div>
        );
      })}
      <button type="button" onClick={addRow} disabled={!fields || fields.length === 0}
        className="flex items-center gap-1.5 text-xs font-medium text-accent hover:text-accent-strong disabled:opacity-50">
        <Plus size={14} /> Add field
      </button>
    </>
  );
}

// The value a freshly added row starts with. Never `undefined`: an absent key
// would drop the field from the write, so a half-filled row would silently set
// fewer fields than the designer sees on screen.
function defaultFor(kind) {
  if (kind === 'boolean') return false;
  if (kind === 'number') return 0;
  return '';
}

// A value is either a literal or {mode:'dynamic', src}. Read through one helper so
// the three call sites cannot disagree about what "is it dynamic" means.
// The fields a value may be copied from: the same kind of value, computed ones too.
const COPY_FROM = { number: ['number', 'formula_number'], text: ['text', 'formula_text'], date: ['date'] };
const bareId = (id) => String(id ?? '').replace(/^field_/, '');

const dynSrcOf = (v) => (v && typeof v === 'object' && v.mode === 'dynamic') ? String(v.src || '') : '';

function ValueEditor({ field, kind, fields, value, onChange }) {
  if (!field) return <F label="Value"><FI value="" onChange={() => {}} placeholder="pick a field first" /></F>;
  const dynOpts = Object.entries(DYNAMIC_SOURCES).filter(([, d]) => d.kinds.includes(kind));
  const src = dynSrcOf(value);
  const copyFrom = (fields || []).filter(ff => bareId(ff.id) !== bareId(field.id) && (COPY_FROM[kind] || []).includes(getFieldKind(ff.uidt)));
  const start = (v) => (v === 'otherField' ? { mode: 'dynamic', src: v, field: copyFrom[0] ? 'field_' + bareId(copyFrom[0].id) : '' } : { mode: 'dynamic', src: v });
  if (dynOpts.length) {
    return (
      <div className="flex gap-2">
        <div className="flex-1 min-w-0">
          <F label="Value">
            <FS value={src || '__literal__'}
              onChange={(v) => onChange(v === '__literal__' ? defaultFor(kind) : start(v))}
              options={[{ value: '__literal__', label: 'A fixed value' },
                        ...dynOpts.map(([k, d]) => ({ value: k, label: d.label }))]} />
          </F>
        </div>
        {/* The literal editor stays beside the choice rather than replacing it:
            switching to "Today" and back must not lose what was typed, and a
            designer needs to see WHICH fixed value is armed. */}
        {src === 'otherField' && (
          <div className="flex-1 min-w-0">
            <F label="Copy from">
              <FS value={bareId(value.field)} onChange={(v) => onChange({ ...value, field: 'field_' + v })}
                options={copyFrom.length ? copyFrom.map(ff => ({ value: bareId(ff.id), label: ff.title })) : [{ value: '', label: 'no field of this kind' }]} />
            </F>
          </div>
        )}
        {!src && <div className="flex-1 min-w-0"><LiteralEditor field={field} kind={kind} value={value} onChange={onChange} /></div>}
      </div>
    );
  }
  return <LiteralEditor field={field} kind={kind} value={value} onChange={onChange} />;
}

function LiteralEditor({ field, kind, value, onChange }) {
  if (kind === 'boolean') {
    return (
      <F label="Value">
        <label className="flex items-center gap-2 text-xs text-fg-2 h-7">
          <Toggle checked={value === true} onChange={onChange} />
          {value === true ? 'Checked' : 'Unchecked'}
        </label>
      </F>
    );
  }
  if (kind === 'singleSelect') {
    // T1474's shape: options ride on the field itself when it has any.
    const opts = Array.isArray(field.options) ? field.options : [];
    return (
      <F label="Value">
        <FS value={value ?? ''} onChange={onChange}
          options={[{ value: '', label: '— clear the field —' }, ...opts.map(o => ({ value: o.title, label: o.title }))]} />
      </F>
    );
  }
  if (kind === 'number') {
    return <F label="Value"><FI type="number" value={value ?? ''} onChange={(v) => onChange(v === '' ? '' : Number(v))} /></F>;
  }
  if (kind === 'date') {
    return <F label="Value"><FI type="date" value={value ?? ''} onChange={onChange} /></F>;
  }
  return <F label="Value"><FI value={value ?? ''} onChange={onChange} /></F>;
}
