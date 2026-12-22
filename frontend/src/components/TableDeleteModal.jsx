// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TableDeleteModal.jsx — E12 S3: destructive table delete.
// Owner-only (server enforces); DESTRUCTIVE but NOT permanent. Two guards:
//   1) snapshot gate — backend refuses (409) unless the tenant has a 'ready'
//      data snapshot from the last 48h; the modal surfaces that with a shortcut
//      to the Snapshots screen.
//      ⚠ T1775: that shortcut used to dispatch `edablo:open-settings` with
//      {tab:'snapshots'}, and SettingsModal has THREE tabs -- account, language,
//      about. No branch matched, so the person who had just been refused a delete
//      clicked the only thing offered and got an EMPTY settings modal: no tab
//      selected, no content, no error, nothing in the console. It reads as a
//      hung UI and is a dead address. Snapshots live at /workspace/snapshots
//      (config/systemSections.js, and the route in App.jsx) and always did --
//      the shortcut was written against a Settings tab that never existed.
//   2) type-the-name confirm — the Delete button stays disabled until the user
//      retypes the exact table name (mirrors FieldEditorModal's danger zone).
// Escape + click-outside both close (useEscapeKey + backdrop), per project rule.

import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import portal from '../utils/portal';
import { AlertTriangle, Archive, Trash2 } from 'lucide-react';
import { apiDelete, apiGet } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';
import DeleteImpactSummary from './DeleteImpactSummary';

import { Z } from '../constants';   // T1598: the layer scale
const inputCls =
  'w-full px-2.5 py-1.5 text-sm border border-line rounded-lg bg-surface text-fg outline-none';

export default function TableDeleteModal({ table, onClose, onDeleted }) {
  const [confirmText, setConfirmText] = useState('');
  const [deleting,    setDeleting]    = useState(false);
  const [error,       setError]       = useState(null);
  const [snapGate,    setSnapGate]    = useState(null);  // 409 message string
  // T1748: how long the trash keeps it. NOT hardcoded here -- the window is
  // configuration (BASEROW_TRASH_HOURS, which must track Baserow's own
  // HOURS_UNTIL_TRASH_PERMANENTLY_DELETED), and a second copy of a configured
  // number living in a warning text is the very shape of bug this line is
  // being fixed for. /api/raw/trashed-tables already returns window_hours;
  // null just means "we could not ask", and the sentence below still tells the
  // truth without it.
  const [trashDays, setTrashDays] = useState(null);
  const navigate = useNavigate();

  useEscapeKey(onClose, true);

  useEffect(() => {
    let alive = true;
    apiGet('/api/raw/trashed-tables')
      .then((d) => {
        const h = Number(d?.window_hours);
        if (alive && Number.isFinite(h) && h > 0) setTrashDays(Math.round(h / 24));
      })
      .catch(() => {});   // silent-ok: the sentence reads correctly with no number
    return () => { alive = false; };
  }, []);

  const name      = table?.name || '';
  const canDelete = confirmText === name && !deleting;

  const openSnapshots = () => {
    navigate('/workspace/snapshots');
    onClose();
  };

  const doDelete = async (force = false) => {
    setError(null); setDeleting(true);
    try {
      const url = force ? `/api/raw/tables/${table.id}?force=true` : `/api/raw/tables/${table.id}`;
      await apiDelete(url);
      onDeleted?.(table.id);
      onClose();
    } catch (e) {
      if (e?.status === 409) setSnapGate(e?.message || 'A recent snapshot is required.');
      else setError(e?.message || 'Delete failed');
      setDeleting(false);
    }
  };

  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)' }} onMouseDown={onClose} />
      <div style={{ position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.modal + 1,
                    background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)',
                    width: 440, maxWidth: 'var(--overlay-max-w)', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 16px', borderBottom: '1px solid var(--surface-2)' }}>
          <Trash2 size={14} style={{ color: '#dc2626', flexShrink: 0 }} />
          <span className="text-sm truncate" style={{ fontWeight: 600, color: 'var(--fg)', flex: 1 }}>
            Delete table — {name}
          </span>
        </div>

        {/* Body */}
        <div style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          {snapGate && (
            <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--canvas)',
                          border: '1px solid #fcd34d', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '8px 10px' }}>
              <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, flex: 1 }}>
                <span className="text-sm" style={{ color: 'var(--fg-2)' }}>{snapGate}</span>
                <button type="button" onClick={openSnapshots} className="text-xs"
                  style={{ alignSelf: 'flex-start', display: 'flex', alignItems: 'center', gap: 5,
                           padding: '4px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none',
                           fontWeight: 600, color: 'white', background: '#d97706', cursor: 'pointer' }}>
                  <Archive size={12} /> Open Snapshots
                </button>
              </div>
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
            <AlertTriangle size={14} style={{ color: '#dc2626', flexShrink: 0, marginTop: 1 }} />
            <span className="text-sm" style={{ color: 'var(--fg-2)' }}>
              Deleting this table removes <b>all of its records and fields</b> from the panel.
              It goes to the trash{trashDays ? ` for ${trashDays} days` : ''} and can be brought back
              from <b>Recently deleted tables</b> until then; after that it is gone for good.{!snapGate && ' A data snapshot from the last 48 hours is required.'} Type the table name to confirm.
            </span>
          </div>
          {/* EDEP: what breaks / where it's used (fail-open) */}
          <DeleteImpactSummary tableId={table.id} />
          <input value={confirmText} onChange={e => setConfirmText(e.target.value)}
            placeholder={name} autoFocus className={inputCls}
            onKeyDown={e => { if (e.key === 'Enter' && canDelete) doDelete(!!snapGate); }} />
          {error && <span className="text-xs" style={{ color: '#dc2626' }}>{error}</span>}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 2 }}>
            <button type="button" onClick={onClose} className="text-sm"
              style={{ padding: '7px 14px', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)', border: '1px solid var(--line)', cursor: 'pointer', color: 'var(--fg-2)' }}>
              Cancel
            </button>
            <button type="button" onClick={() => doDelete(!!snapGate)} disabled={!canDelete} className="text-sm"
              style={{ padding: '7px 14px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', fontWeight: 600, color: 'white',
                       background: '#dc2626', cursor: canDelete ? 'pointer' : 'not-allowed', opacity: canDelete ? 1 : 0.5 }}>
              {deleting ? 'Deleting…' : snapGate ? 'Delete anyway' : 'Delete table'}
            </button>
          </div>
        </div>
      </div>
    </>,
    document.body
  );
}
