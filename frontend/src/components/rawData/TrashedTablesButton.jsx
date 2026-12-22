// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TrashedTablesButton.jsx
// T1049 S2: "Recently deleted tables" — the sidebar counterpart to
// TrashedFieldsButton. Deleting a table is a soft delete: core_trashentry
// holds a 'table' entry and database_table_XXXX survives with its rows until
// the purge job runs.
//
// This is not just the field list one level up. A field trashed as a CASCADE
// of its table gets NO trash entry of its own, so it can never appear in the
// per-field list and the per-field restore cannot bring it back — restoring
// the TABLE is the only path. Which is why field_count is shown: it answers
// "what exactly am I getting back", the question the field list cannot.
//
// Fetched ON OPEN, like the field list: a badge would cost a request on every
// Raw Data visit just to tell most owners that nothing was deleted.
import { useEffect, useRef, useState } from 'react';
import { ArchiveRestore, RotateCcw } from 'lucide-react';
import { apiGet, apiPost } from '../../api/client';
import useEscapeKey from '../../hooks/useEscapeKey';
import { useAuth } from '../../context/AuthContext';
import { isSelfHosted } from '../../config/systemSections';

export default function TrashedTablesButton({ onRestored }) {
  const [open,   setOpen]   = useState(false);
  const [list,   setList]   = useState(null);   // null = loading
  const [err,    setErr]    = useState(null);
  const [busyId, setBusyId] = useState(null);
  const single = isSelfHosted(useAuth().user);   // T2356: no Recovery there
  const wrapRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setList(null);
    setErr(null);
    apiGet('/api/raw/trashed-tables')
      .then(r => { if (alive) setList(Array.isArray(r?.list) ? r.list : []); })
      .catch(e => { if (alive) { setList([]); setErr(e?.message || 'Could not read the trash'); } });
    return () => { alive = false; };   // a superseded fetch must not paint
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e) => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  // T1345: Escape on the shared stack (click-away keeps its own containment test).
  useEscapeKey(() => setOpen(false), open);

  const restore = async (t) => {
    setBusyId(t.id);
    setErr(null);
    try {
      await apiPost(`/api/raw/tables/${t.id}/restore`, {}, { timeoutMs: 60000 });
      setList(l => (l || []).filter(x => x.id !== t.id));
      // The page owns the table list, so ask it to refetch — the restored
      // table has to reappear in the sidebar without a reload.
      onRestored?.(t.id);
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId: t.id } }));
    } catch (e) {
      // Past the window the server's message is the only text that correctly
      // points at Recovery, so surface it verbatim.
      setErr(e?.message || 'Restore failed');
    } finally {
      setBusyId(null);
    }
  };

  const left = (h) => (h >= 48 ? `${Math.floor(h / 24)} days left`
                     : h >= 1  ? `${h}h left`
                               : 'less than an hour left');

  return (
    <div className="relative px-2 py-0.5 border-t border-line" ref={wrapRef}>
      <button
        onClick={() => setOpen(o => !o)}
        className={'w-full flex items-center gap-1.5 px-2 py-1.5 text-xs rounded-lg transition-colors ' +
          (open ? 'bg-surface-2 text-fg-2' : 'text-fg-faint hover:text-fg-2 hover:bg-surface-2')}>
        <ArchiveRestore size={14} />
        <span className="flex-1 text-left">Recently deleted</span>
      </button>
      {open && (
        <div className="absolute left-2 right-2 bottom-full mb-1 z-30 bg-surface border border-line rounded-lg shadow-menu p-2 max-h-64 overflow-y-auto">
          <div className="text-2xs uppercase tracking-wide text-fg-faint px-1 pb-1.5">
            Recently deleted tables
          </div>
          {list === null && <div className="text-xs text-fg-faint px-1 py-2">Loading…</div>}
          {list !== null && list.length === 0 && !err && (
            <div className="text-xs text-fg-faint px-1 py-2">
              Nothing deleted recently.{single ? '' : ' Older data can still be reached through Recovery.'}
            </div>
          )}
          {list?.map(t => (
            <div key={t.id} className="flex items-center gap-2 px-1 py-1.5 rounded-lg hover:bg-surface-2">
              <div className="flex-1 min-w-0">
                <div className="text-xs text-fg truncate">{t.name}</div>
                <div className="text-2xs text-fg-faint" title={t.purge_at || ''}>
                  {left(t.hours_left)}
                  {t.field_count ? ` · ${t.field_count} field${t.field_count !== 1 ? 's' : ''}` : ''}
                </div>
              </div>
              <button
                onClick={() => restore(t)}
                disabled={busyId === t.id}
                className="flex items-center gap-1 text-2xs px-1.5 py-1 rounded-lg text-accent hover:bg-accent-bg disabled:opacity-50">
                <RotateCcw size={11} />{/* edablo-lint-allow-icon-size (sized to the text-2xs label, 11px) */}
                {busyId === t.id ? 'Restoring…' : 'Restore'}
              </button>
            </div>
          ))}
          {err && <div className="text-2xs text-red-500 px-1 pt-1.5">{err}</div>}
        </div>
      )}
    </div>
  );
}
