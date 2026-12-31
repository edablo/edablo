// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/CardQuickActionsCfg.jsx -- T1836: the designer's half
// of card quick actions. Two slots (swipe LEFT, swipe RIGHT), each: what it does
// (set a value / postpone a date), which field, which value, an optional label;
// plus where the same actions stand as buttons (never / on hover / always).
//
// Stored as ONE key, `cardActions`, in the view's typeConfig -- the shape is
// documented in utils/cardActions.js, which is also what reads it back, so the
// two cannot drift. The field pickers offer only fields a PATCH can land
// (actionFieldOk): a formula, a lookup or a link is not offered, rather than
// offered and silently refused at the first swipe.
//
// Who may USE an action is not configured here: it follows the field's own
// write permission (field_meta editRoles), the same rule a table cell obeys.
import { useEffect, useState } from 'react';
import { MiniSelect, PickerRow, FI } from './PanelPrimitives';
import { getBrFields } from '../../api/baserow';
import useRecordLayouts from '../../hooks/useRecordLayouts';
import { FormActionFields } from './ButtonsTab';
import { normalizeCardActions, setKindOf, isPostponeField, isOpenAction, actionLabel } from '../../utils/cardActions';
import { HelpTip } from '../../help/HelpText';
import IconPickerButton from '../IconPicker';
import { X } from 'lucide-react';

const TYPE_OPTS = [
  { value: '', label: '(none)' },
  { value: 'set', label: 'Set a value' },
  { value: 'postpone', label: 'Postpone (date)' },
  { value: 'form', label: 'Open a form' },
  { value: 'open', label: 'Open this record' },
];

// Which layout of the card's own table the action opens.
function LayoutRow({ tableId, value, onChange }) {
  const { layouts } = useRecordLayouts(tableId);
  return (
    <PickerRow label="Record layout">
      <MiniSelect value={value || ''} onChange={onChange}
        options={[{ value: '', label: '(choose layout)' }, ...(layouts || []).map((l) => ({ value: l.layoutId, label: l.name || 'Layout' }))]} />
    </PickerRow>
  );
}

function SlotCfg({ title, slot, fields, tableId, onChange }) {
  const a = slot || null;
  const type = a?.type || '';
  const usable = fields.filter((f) => (type === 'postpone' ? isPostponeField(f) : type === 'set' ? setKindOf(f) != null : false));
  const field = a ? fields.find((f) => String(f.id) === String(a.fieldId)) : null;   // ids are already 'field_X'
  const kind = field ? setKindOf(field) : null;
  const set = (patch) => onChange({ ...(a || {}), ...patch });
  const fieldOpts = [{ value: '', label: '(choose field)' }, ...usable.map((f) => ({ value: String(f.id), label: f.title }))];

  let valueCtl = null;
  if (type === 'set' && field) {
    if (kind === 'select') {
      valueCtl = (
        <MiniSelect value={a.value ?? ''} onChange={(v) => set({ value: v === '' ? null : v })}
          options={[{ value: '', label: '(clear)' }, ...(field.options || []).map((o) => ({ value: o.title, label: o.title }))]} />
      );
    } else if (kind === 'bool') {
      valueCtl = (
        <MiniSelect value={a.value === true ? 'true' : 'false'} onChange={(v) => set({ value: v === 'true' })}
          options={[{ value: 'true', label: 'Checked' }, { value: 'false', label: 'Unchecked' }]} />
      );
    } else {
      valueCtl = <div className="w-[150px]"><FI value={a.value ?? ''} onChange={(v) => set({ value: v })} type={kind === 'number' ? 'number' : 'text'} placeholder="Value" /></div>;
    }
  }

  return (
    <div className="pb-2 border-b border-line last:border-0">
      <PickerRow label={title}>
        <MiniSelect value={type} options={TYPE_OPTS}
          onChange={(v) => onChange(v ? { type: v, ...(isOpenAction({ type: v }) ? {} : { fieldId: '', value: null }), label: a?.label || '', icon: a?.icon || '' } : null)} />
      </PickerRow>
      {type === 'form' && <div className="space-y-2 pb-1.5"><FormActionFields a={a} setAction={(p) => set({ ...p, roles: undefined })} />{/* T2699: the roles belonged to the form before */}</div>}
      {type === 'open' && <LayoutRow tableId={tableId} value={a?.recordLayoutId} onChange={(v) => set({ recordLayoutId: v })} />}
      {type && !isOpenAction(a) && (
        <PickerRow label="Field">
          <MiniSelect value={a?.fieldId ? String(a.fieldId) : ''} options={fieldOpts}
            onChange={(v) => set({ fieldId: v, value: null, offWhen: undefined })} />
        </PickerRow>
      )}
      {valueCtl && <PickerRow label="Value">{valueCtl}</PickerRow>}
      {type === 'set' && kind === 'select' && (field.options || []).some((o) => o.title !== a.value) && (
        <div className="pb-1.5">
          <span className="text-xs text-fg-muted px-0.5">Off when it is already</span>
          <div className="flex flex-wrap gap-1 pt-1">
            {(field.options || []).filter((o) => o.title !== a.value).map((o) => {
              const off = (a.offWhen || []).includes(o.title);
              return (
                <button key={o.title} type="button" aria-pressed={off}
                  onClick={() => { const next = off ? a.offWhen.filter((x) => x !== o.title) : [...(a.offWhen || []), o.title]; set({ offWhen: next.length ? next : undefined }); }}
                  className={'text-xs px-2 py-1 rounded-lg border ' + (off ? 'border-accent text-accent bg-accent-tint/10' : 'border-line text-fg-muted')}>{o.title}</button>
              );
            })}
          </div>
        </div>
      )}
      {type === 'set' && field && (
        <PickerRow label="Also write today into">
          <MiniSelect value={a.todayFieldId ? String(a.todayFieldId) : ''} onChange={(v) => set({ todayFieldId: v || undefined })}
            options={[{ value: '', label: '(nothing)' }, ...fields.filter(isPostponeField).map((f) => ({ value: String(f.id), label: f.title }))]} />
        </PickerRow>
      )}
      {type && (
        // The badges row (BadgesTab "Appearance"): icon picker + label in one line.
        // No default icon; a label left empty with an icon set = icon only.
        <div className="flex items-center gap-2 pb-1.5">
          <IconPickerButton currentIcon={a?.icon || null} onSelect={(icon) => set({ icon })} />
          {a?.icon && (
            <button type="button" title="Remove icon" aria-label="Remove icon" onClick={() => set({ icon: '' })}
              className="text-fg-faint hover:text-fg-2 shrink-0"><X size={14} /></button>
          )}
          <input type="text" value={a?.label ?? ''} onChange={(e) => set({ label: e.target.value })}
            placeholder={a?.icon ? 'Label (leave empty for icon only)' : 'Label (or pick an icon)'}
            className="flex-1 min-w-0 text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
        </div>
      )}
      {type && (field || isOpenAction(a)) && !a?.icon && !(a?.label || '').trim() && (
        <p className="text-2xs text-fg-faint px-0.5 pb-1">No icon and no label: the button shows "{actionLabel(a, field)}".</p>
      )}
    </div>
  );
}

export default function CardQuickActionsCfg({ c, ch }) {
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!c.tableId) { setFields([]); return undefined; }
    getBrFields(c.tableId)
      .then((res) => { if (alive) setFields(res?.fields ?? []); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [c.tableId]);

  // Written from the RAW stored value, not the normalized one: normalizing drops
  // a slot whose field is not chosen yet, so editing one slot would wipe the
  // other one mid-edit.
  const raw = c.cardActions && typeof c.cardActions === 'object' ? c.cardActions : {};
  const cur = normalizeCardActions(raw);
  const write = (patch) => ch({ cardActions: { ...raw, ...patch } });

  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-2 mb-1">Quick actions<HelpTip id="cards.quickActions" /></p>
      <SlotCfg title="Swipe left" slot={raw.left} fields={fields} tableId={c.tableId} onChange={(v) => write({ left: v })} />
      <SlotCfg title="Swipe right" slot={raw.right} fields={fields} tableId={c.tableId} onChange={(v) => write({ right: v })} />
      <PickerRow label="Show as buttons">
        <MiniSelect value={String(cur.buttons)} onChange={(v) => write({ buttons: v === 'always' ? v : v === 'true' })}
          options={[{ value: 'true', label: 'On hover (computer)' }, { value: 'always', label: 'Always, on a phone too' }, { value: 'false', label: 'Never' }]} />
      </PickerRow>
      <p className="text-xs text-fg-faint px-0.5">On a phone, swipe a card to run the action, or show the buttons always; an Undo appears for a few seconds. Only viewers who may edit the field get the action.</p>
    </div>
  );
}
