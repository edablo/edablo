// SPDX-License-Identifier: AGPL-3.0-or-later
// components/NotifRulesPanel.jsx — T1745: the due-date reminders for ONE table.
//
// A rule says "watch this date field; N days before (or after) it, notify these
// people". backend/scripts/notification_scan.py has read these rows hourly
// since T49 S4 and its docstring said the quiet part out loud — "there is no
// UI; rows are inserted by hand" — so the bell advertised Due-date alerts that
// only a psql session could produce. This is that UI.
//
// PER TABLE, because a rule needs a table AND one of ITS date fields, and this
// is where both are already on screen. The endpoint answers for the whole
// tenant when asked without a table, so the overview screen that T1744's
// router_row_scope note argues for ("a rule hidden in the settings of the table
// it applies to can only be audited by opening every table in turn") can be
// built later without a new route.
//
// Escape + click-outside, per project rule.

import { useCallback, useEffect, useState } from 'react';
import { X, Plus, Trash2, BellRing } from 'lucide-react';
import { ACCENT, Z } from '../constants';   // T1598: the layer scale is named, not guessed
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { selectCls, inputCls } from './fieldDensity';   // T968: one density map, not a literal per control
import { activeBusinessRoles, roleLabel } from '../utils/roles';   // T1107: roles have no colour
import { modelTypeToUidt } from '../utils/fieldTypeIcon';   // the schema endpoint speaks Django model names
import { listNotifRules, createNotifRule, updateNotifRule, deleteNotifRule } from '../api/notifRules';

// The milestones worth one click. Any whole number is legal server-side
// (-366..366) and the "other" box below reaches those, so this list is a
// shortcut, not the model — a single "days before" number WOULD have been a
// smaller model, because it cannot express the day itself or the day after.
const QUICK = [
  { n: 7,  label: '7 days before' },
  { n: 3,  label: '3 days before' },
  { n: 1,  label: '1 day before' },
  { n: 0,  label: 'on the day' },
  { n: -1, label: '1 day after' },
];

const offsetLabel = (n) =>
  n > 1 ? `${n} days before` : n === 1 ? '1 day before'
    : n === 0 ? 'on the day' : n === -1 ? '1 day after' : `${-n} days after`;

const btn = {
  display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer',
  border: '1px solid var(--line)', background: 'var(--surface)',
  borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '4px 9px',
};

function OffsetChips({ value, onChange }) {
  const [extra, setExtra] = useState('');
  const toggle = (n) => onChange(value.includes(n) ? value.filter(v => v !== n)
                                                   : [...value, n].sort((a, b) => b - a));
  const addExtra = () => {
    const n = parseInt(extra, 10);
    if (Number.isFinite(n) && !value.includes(n)) onChange([...value, n].sort((a, b) => b - a));
    setExtra('');
  };
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
      {QUICK.map(q => (
        <button key={q.n} type="button" onClick={() => toggle(q.n)} className="text-2xs"
                style={{ ...btn, ...(value.includes(q.n)
                  ? { background: ACCENT, color: 'var(--accent-fg)', borderColor: ACCENT } : {}) }}>
          {q.label}
        </button>
      ))}
      {value.filter(n => !QUICK.some(q => q.n === n)).map(n => (
        <button key={n} type="button" onClick={() => toggle(n)} className="text-2xs"
                style={{ ...btn, background: ACCENT, color: 'var(--accent-fg)', borderColor: ACCENT }}>
          {offsetLabel(n)}
        </button>
      ))}
      <input value={extra} onChange={e => setExtra(e.target.value)}
             onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addExtra(); } }}
             onBlur={addExtra} placeholder="other" inputMode="numeric"
             className={inputCls('inline')} style={{ width: 62 }} />
    </div>
  );
}

function RecipientPicker({ mode, recipient, onMode, onRecipient }) {
  const roles = activeBusinessRoles();
  return (
    <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
      <select value={mode} onChange={e => { onMode(e.target.value); onRecipient(''); }}
              className={selectCls('inline')}>
        <option value="role">a role</option>
        <option value="login">one person</option>
      </select>
      {mode === 'role' ? (
        <select value={recipient} onChange={e => onRecipient(e.target.value)}
                className={selectCls('inline')} style={{ minWidth: 130 }}>
          <option value="">— pick a role —</option>
          {roles.map(r => <option key={r} value={r}>{roleLabel(r)}</option>)}
        </select>
      ) : (
        <input value={recipient} onChange={e => onRecipient(e.target.value)}
               placeholder="login (e-mail)" className={inputCls('inline')}
               style={{ minWidth: 180 }} />
      )}
    </div>
  );
}

export default function NotifRulesPanel({ tableId, fields = [], onClose }) {
  const [rules,  setRules]  = useState(null);
  const [err,    setErr]    = useState('');
  const [busy,   setBusy]   = useState(false);
  const [adding, setAdding] = useState(false);
  const [draft,  setDraft]  = useState(
    { date_field_id: '', offsets: [3, 0], recipient_mode: 'role', recipient: '' });

  useEscapeKey(onClose, true);

  // Only DATE fields can carry a deadline; the server refuses anything else, so
  // offering it here would be an invitation to a 422. ⚠ This `fields` prop comes
  // from /api/raw/tables/{id}/schema, which speaks {id, field_key, name, type}
  // with `type` a DJANGO MODEL NAME ('datefield'), not a uidt and not `title` --
  // the same shape DefaultValuesPanel beside it reads. Translating through the
  // shared helper rather than comparing to 'datefield' here keeps one vocabulary
  // map in the codebase.
  const dateFields = fields.filter(f => modelTypeToUidt(f.type) === 'Date');

  const load = useCallback(async () => {
    try { setRules((await listNotifRules(tableId))?.list || []); setErr(''); }
    catch (e) { setErr(e?.message || 'Could not load the reminders'); }
  }, [tableId]);

  useEffect(() => { load(); }, [load]);

  const fieldName = (fid) =>
    fields.find(f => Number(f.id) === Number(fid))?.name || `field ${fid}`;

  async function add() {
    setBusy(true); setErr('');
    try {
      await createNotifRule({
        table_id: tableId,
        date_field_id: parseInt(draft.date_field_id, 10),
        offsets: draft.offsets,
        recipient_mode: draft.recipient_mode,
        recipient: draft.recipient,
      });
      setAdding(false);
      setDraft({ date_field_id: '', offsets: [3, 0], recipient_mode: 'role', recipient: '' });
      await load();
    } catch (e) { setErr(e?.message || 'Could not save the reminder'); }
    finally { setBusy(false); }
  }

  async function patch(id, body) {
    setErr('');
    try { await updateNotifRule(id, body); await load(); }
    catch (e) { setErr(e?.message || 'Could not change the reminder'); }
  }

  async function remove(id) {
    setErr('');
    try { await deleteNotifRule(id); await load(); }
    catch (e) { setErr(e?.message || 'Could not delete the reminder'); }
  }

  return portal(
    <div style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center' }}
         onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div style={{ background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))',
                    boxShadow: 'var(--shadow-menu)', width: 620, maxWidth: 'var(--overlay-max-w)',
                    maxHeight: '80vh', display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                      padding: '14px 18px 10px', borderBottom: '1px solid var(--line)', flexShrink: 0 }}>
          <span className="text-sm font-semibold text-fg" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
            <BellRing size={16} style={{ color: ACCENT }} /> Due-date reminders
          </span>
          <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer',
                    color: 'var(--fg-faint)', padding: 4, display: 'flex' }}><X size={16} /></button>
        </div>

        <div style={{ overflowY: 'auto', flex: 1, padding: '10px 18px 18px' }}>
          <div style={{ marginBottom: 12, padding: '8px 10px', border: '1px solid var(--line)',
                        background: 'var(--surface-2)',
                        borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <p className="text-2xs text-fg-muted" style={{ margin: 0, lineHeight: 1.5 }}>
              A reminder watches one date field and notifies on the days you pick — before the
              date, on it, or after. The check runs hourly and each reminder is delivered once;
              moving a record&rsquo;s date arms it again for the new one.
            </p>
            <p className="text-2xs text-fg-faint" style={{ margin: '6px 0 0', lineHeight: 1.5 }}>
              Everyone chosen sees it in their bell. The e-mail copy follows each person&rsquo;s own
              setting, so someone who muted Due-date alerts still gets the in-app notification.
            </p>
          </div>

          {err && <div className="text-xs text-danger" style={{ marginBottom: 10 }}>{err}</div>}

          {rules == null && <div className="text-xs text-fg-faint">Loading…</div>}

          {rules?.length === 0 && !adding && (
            <div className="text-xs text-fg-faint" style={{ padding: '10px 0' }}>
              No reminders on this table yet.
            </div>
          )}

          {(rules || []).map(r => (
            <div key={r.id} style={{ display: 'flex', alignItems: 'flex-start', gap: 10,
                                     padding: '10px 0', borderBottom: '1px solid var(--line)' }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="text-xs font-semibold text-fg">{fieldName(r.date_field_id)}</div>
                <div className="text-2xs text-fg-muted" style={{ marginTop: 3 }}>
                  {r.offsets.map(offsetLabel).join(' · ')}
                </div>
                <div className="text-2xs text-fg-faint" style={{ marginTop: 2 }}>
                  {r.recipient_mode === 'role' ? roleLabel(r.recipient) : r.recipient}
                </div>
              </div>
              <label className="text-2xs text-fg-muted"
                     style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
                <input type="checkbox" checked={r.active}
                       onChange={() => patch(r.id, { active: !r.active })} />
                Active
              </label>
              <button onClick={() => remove(r.id)} title="Delete this reminder"
                      style={{ ...btn, borderColor: 'transparent', padding: 4 }}>
                <Trash2 size={14} style={{ color: 'var(--fg-faint)' }} />
              </button>
            </div>
          ))}

          {adding ? (
            <div style={{ marginTop: 12, padding: '10px 12px', border: '1px solid var(--line)',
                          borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
              <div className="text-2xs text-fg-muted" style={{ marginBottom: 4 }}>Date field</div>
              <select value={draft.date_field_id} className={selectCls('inline')}
                      onChange={e => setDraft(d => ({ ...d, date_field_id: e.target.value }))}
                      style={{ minWidth: 180 }}>
                <option value="">— pick a date field —</option>
                {dateFields.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select>
              {dateFields.length === 0 && (
                <div className="text-2xs text-fg-faint" style={{ marginTop: 4 }}>
                  This table has no date field to watch.
                </div>
              )}

              <div className="text-2xs text-fg-muted" style={{ margin: '10px 0 4px' }}>Remind</div>
              <OffsetChips value={draft.offsets}
                           onChange={v => setDraft(d => ({ ...d, offsets: v }))} />

              <div className="text-2xs text-fg-muted" style={{ margin: '10px 0 4px' }}>Notify</div>
              <RecipientPicker mode={draft.recipient_mode} recipient={draft.recipient}
                               onMode={v => setDraft(d => ({ ...d, recipient_mode: v }))}
                               onRecipient={v => setDraft(d => ({ ...d, recipient: v }))} />

              <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                <button onClick={add} className="text-2xs font-semibold"
                        disabled={busy || !draft.date_field_id || !draft.recipient || !draft.offsets.length}
                        style={{ ...btn, background: ACCENT, color: 'var(--accent-fg)',
                                 borderColor: ACCENT, opacity: busy ? 0.6 : 1 }}>
                  Add reminder
                </button>
                <button onClick={() => setAdding(false)} className="text-2xs" style={btn}>Cancel</button>
              </div>
            </div>
          ) : (
            <button onClick={() => setAdding(true)} className="text-2xs font-semibold"
                    style={{ ...btn, marginTop: 12 }}>
              <Plus size={14} /> Add a reminder
            </button>
          )}
        </div>
      </div>
    </div>,
  );
}
