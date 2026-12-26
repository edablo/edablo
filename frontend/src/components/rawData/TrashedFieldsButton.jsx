// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TrashedFieldsButton.jsx
// T1045 S3: "Recently deleted fields" — the UI half of the restore-from-trash
// path. Deleting a field through Baserow is a SOFT delete: the row stays as
// database_field.trashed=true and the physical field_XXXX column keeps its
// values until Baserow's cleanup job purges the trash entry. Until this
// existed the panel offered no way to reach that window, so a mis-click read
// as permanent even though the data was sitting right there.
//
// Deliberately session independent: native schema undo (Ctrl+Z) dies with the
// browser tab and with MINUTES_UNTIL_ACTION_CLEANED_UP, while this works for
// as long as the server says the entry is still pending.
//
// The count IS fetched on mount (the maintainer, 2026-08-17: "if something is in there,
// badge it"). An owner who has to open a popover to discover the trash is not
// served by it — the whole point is the day you forgot you deleted something.
// The cost objection stands, so it is paid once per table and never polled:
// the same edablo:schema-changed event that repaints the grid also refreshes the
// count, so a delete or a restore updates the badge immediately.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArchiveRestore, RotateCcw } from 'lucide-react';
import { apiGet, apiPost } from '../../api/client';
import TrashPopover from './TrashPopover';
import { useAuth } from '../../context/AuthContext';
import { isSelfHosted } from '../../config/systemSections';

export default function TrashedFieldsButton({ tableId }) {
  const [open,   setOpen]   = useState(false);
  const [list,   setList]   = useState(null);   // null = never loaded
  const [err,    setErr]    = useState(null);
  const [busyId, setBusyId] = useState(null);
  const single = isSelfHosted(useAuth().user);   // T2356: no Recovery there
  const aliveRef = useRef(true);
  useEffect(() => () => { aliveRef.current = false; }, []);

  const count = list?.length || 0;

  const load = useCallback(() => {
    if (!tableId) return;
    // noOfflineReport: a background count must never raise the reconnecting
    // overlay — a missing badge is a far smaller problem than a false outage.
    apiGet(`/api/raw/tables/${tableId}/trashed-fields`, { noOfflineReport: true })
      .then(r => { if (aliveRef.current) { setList(Array.isArray(r?.list) ? r.list : []); setErr(null); } })
      .catch(e => { if (aliveRef.current) { setList([]); setErr(e?.message || 'Could not read the trash'); } });
  }, [tableId]);

  useEffect(() => {
    setList(null);
    load();
    const onSchema = (e) => {
      const t = e?.detail?.tableId;
      if (!t || String(t) === String(tableId)) load();
    };
    window.addEventListener('edablo:schema-changed', onSchema);
    return () => window.removeEventListener('edablo:schema-changed', onSchema);
  }, [tableId, load]);

  // Opening re-reads: the window may have closed while the tab sat idle.
  useEffect(() => { if (open) load(); }, [open, load]);

  const restore = async (f) => {
    setBusyId(f.id);
    setErr(null);
    try {
      await apiPost(`/api/raw/tables/${tableId}/fields/${f.id}/restore`, {}, { timeoutMs: 60000 });
      setList(l => (l || []).filter(x => x.id !== f.id));
      // Same event the field editor fires — the grid picks the column back up
      // without a manual refresh.
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } }));
    } catch (e) {
      // A 404 here means the purge won the race; the server's message already
      // says so and points at Recovery, so surface it verbatim.
      setErr(e?.message || 'Restore failed');
    } finally {
      setBusyId(null);
    }
  };

  const left = (h) => (h >= 48 ? `${Math.floor(h / 24)} days left`
                     : h >= 1  ? `${h}h left`
                               : 'less than an hour left');

  return (
    <TrashPopover
      icon={ArchiveRestore} heading="Recently deleted fields"
      title={count ? `Recently deleted fields (${count})` : 'Recently deleted fields'}
      count={count} open={open} setOpen={setOpen}
      footer={err && <div className="shrink-0 text-2xs text-red-500 px-1 pt-1.5">{err}</div>}>
      {list === null && (
        <div className="text-xs text-fg-faint px-1 py-2">Loading…</div>
      )}
      {list !== null && list.length === 0 && !err && (
        <div className="text-xs text-fg-faint px-1 py-2">
          Nothing deleted recently.{single ? '' : ' Older data can still be reached through Recovery.'}
        </div>
      )}
      {list?.map(f => (
        <div key={f.id} className="flex items-center gap-2 px-1 py-1.5 rounded-lg hover:bg-surface-2">
          <div className="flex-1 min-w-0">
            <div className="text-xs text-fg truncate">{f.name}</div>
            <div className="text-2xs text-fg-faint" title={f.purge_at || ''}>{left(f.hours_left)}</div>
          </div>
          <button
            onClick={() => restore(f)}
            disabled={busyId === f.id}
            className="shrink-0 flex items-center gap-1 text-2xs px-1.5 py-1 rounded-lg text-accent hover:bg-accent-bg disabled:opacity-50">
            <RotateCcw size={12} />
            {busyId === f.id ? 'Restoring…' : 'Restore'}
          </button>
        </div>
      ))}
    </TrashPopover>
  );
}
