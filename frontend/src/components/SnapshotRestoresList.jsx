// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SnapshotRestoresList.jsx
// T2417: "Recent restores" on the Snapshots screen -- the Undo of a snapshot
// restore, where the restore was made. Recovery has its own list, but Recovery
// does not exist in a self-hosted installation, so a restore promised as
// undoable had no Undo there. Owner only (the server says the same).
//
// Each Undo says what it removes BEFORE it runs: a structure Undo puts back
// only the cells the restore changed and nobody edited since, a data Undo puts
// every table back to the moment before the restore -- rows created after the
// restore go too (T2432 measured it). The numbers come from UndoPreviewNote.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Undo2 } from 'lucide-react';
import { apiGet, apiPost } from '../api/client';
import UndoPreviewNote from './UndoPreviewNote';

const UNDO_TIMEOUT_MS = 600_000;

export default function SnapshotRestoresList({ reloadKey = 0 }) {
  const { t, i18n } = useTranslation('restore');
  const [list, setList] = useState([]);
  const [confirmId, setConfirmId] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [msg, setMsg] = useState('');

  async function load() {
    try { const r = await apiGet('/api/recovery/snapshot-restores'); setList(r?.list || []); }
    catch { setList([]); }
  }
  useEffect(() => { load(); }, [reloadKey]);

  async function undo(id) {
    setBusyId(id); setMsg('');
    try {
      await apiPost('/api/recovery/snapshot-undo', { restore_id: id },
        { timeoutMs: UNDO_TIMEOUT_MS, noOfflineReport: true });
      setMsg(t('undo.done'));
      await load();
    } catch (e) { setMsg(`${t('undo.failed')}: ${e?.message || ''}`); }
    finally { setBusyId(null); setConfirmId(null); }
  }

  if (!list.length) return null;
  return (
    <div className="mt-4">
      <div className="text-2xs uppercase tracking-wide font-semibold mb-1 text-fg-muted">{t('undo.title')}</div>
      {msg && <div className="text-2xs mb-1 text-fg-muted">{msg}</div>}
      <div className="space-y-1">
        {list.map(r => {
          const data = r.mode === 'schema+rows';
          return (
            <div key={r.id} className="px-2.5 py-1.5 rounded-lg border border-line">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-fg">{data ? t('undo.data') : t('undo.structure')}</span>
                <span className="text-2xs text-fg-faint">
                  {r.created_at ? new Date(r.created_at).toLocaleString(i18n.language) : ''}
                </span>
                {r.undone ? (
                  <span className="ml-auto text-2xs text-fg-faint">{t('undo.undone')}</span>
                ) : (
                  <button onClick={() => (confirmId === r.id ? undo(r.id) : setConfirmId(r.id))}
                    disabled={busyId !== null}
                    className={`ml-auto flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg border disabled:opacity-60 ${
                      confirmId === r.id ? 'border-danger text-danger' : 'border-line text-fg-muted'}`}>
                    {busyId === r.id ? <Loader2 size={12} className="animate-spin" /> : <Undo2 size={12} />}
                    {confirmId === r.id ? t('undo.confirm') : t('undo.button')}
                  </button>
                )}
              </div>
              {confirmId === r.id && (
                <div className={`mt-1 text-2xs leading-snug ${data ? 'text-danger' : 'text-warn'}`}>
                  {data ? t('undo.warnData') : t('undo.warnStructure')}
                  <UndoPreviewNote restoreId={r.id} className="mt-1 text-fg" />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
