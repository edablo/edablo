// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRowsMinusDeleted.js
// T798: hide a row the moment a "Delete record" action button removes it, on
// EVERY surface that shows it -- not just the ones fed by useTableData.
//
// T775b made the delete optimistic: RecordDeleteHost fires `edablo:record-deleted`
// before the write, because the DELETE round-trip takes seconds when links and
// formulas cascade. But only useTableData listened, and Calendar, Kanban,
// Gallery, Timeline and Miniatures each fetch their own rows into their own
// `useState(null)` -- so on those the deleted record sat there until the SSE
// echo landed, which is exactly the wait we were removing. Hence one hook, used
// by all of them AND by useTableData, instead of six copies of a filter.
//
// The raw rows are left alone: this filters at READ time, so the owner's state,
// its SSE merge and its refetch logic never see a doctored list. When the write
// fails, `edablo:record-delete-failed` unmarks the id and the row is simply there
// again on the next render -- no snapshot to keep, nothing to restore.
// T1103: a mark can now be PENDING. The self-cleaning rule below ("absent from
// a loaded list => the server agrees it is gone") is sound for a single record
// delete, which resolves in one round trip, but false for a bulk delete that
// runs for tens of seconds: during that window the row is absent from any list
// the user filters it out of, and dropping the mark there means it comes back
// the moment the filter is lifted -- the exact bug the maintainer hit. Marks therefore
// only self-clean once CONFIRMED. Callers that do not opt in are confirmed
// immediately, so every pre-T1103 caller behaves exactly as before.
import { useEffect, useMemo, useRef, useState } from 'react';

const idOf = (r) => String(r?.Id ?? r?.id);
// Backstop: a confirmation that never arrives (tab asleep mid-delete, socket
// dropped) must not hide a live row forever. Long enough to outlast the slowest
// bulk delete measured on a wide table, short enough to self-heal in one sitting.
const PENDING_TTL_MS = 5 * 60 * 1000;

export default function useRowsMinusDeleted(tableId, rows) {
  const [gone, setGone] = useState(() => new Map());  // id -> { confirmed, at }
  const sweepRef = useRef(null);

  useEffect(() => {
    if (tableId == null) return undefined;
    const mine = (d) => d && d.rowId != null && String(d.tableId) === String(tableId);
    const add = (e) => {
      const d = e.detail || {};
      if (!mine(d)) return;
      const rid = String(d.rowId);
      // `pending: true` opts into the two-phase form; anything else is a
      // one-shot delete that is as good as confirmed the moment it is marked.
      const confirmed = !d.pending;
      setGone(prev => {
        const cur = prev.get(rid);
        if (cur && cur.confirmed === confirmed) return prev;
        return new Map(prev).set(rid, { confirmed, at: Date.now() });
      });
    };
    const confirm = (e) => {
      const d = e.detail || {};
      if (!mine(d)) return;
      const rid = String(d.rowId);
      setGone(prev => {
        const cur = prev.get(rid);
        if (!cur || cur.confirmed) return prev;
        return new Map(prev).set(rid, { confirmed: true, at: cur.at });
      });
    };
    const drop = (e) => {
      const d = e.detail || {};
      if (!mine(d)) return;
      const rid = String(d.rowId);
      setGone(prev => { if (!prev.has(rid)) return prev; const n = new Map(prev); n.delete(rid); return n; });
    };
    window.addEventListener('edablo:record-deleted', add);
    window.addEventListener('edablo:record-delete-confirmed', confirm);
    window.addEventListener('edablo:record-delete-failed', drop);
    return () => {
      window.removeEventListener('edablo:record-deleted', add);
      window.removeEventListener('edablo:record-delete-confirmed', confirm);
      window.removeEventListener('edablo:record-delete-failed', drop);
    };
  }, [tableId]);

  // Self-cleaning: once a refetch comes back WITHOUT the row, a CONFIRMED mark
  // has done its job and can go. Safe by ordering -- at delete time the row is
  // still in `rows` (that is the whole point), so an id missing from a loaded
  // list means the server already agrees it is gone. A pending mark is exempt:
  // absence proves nothing while the write is still in flight, because the list
  // may simply be filtered.
  useEffect(() => {
    if (!Array.isArray(rows) || gone.size === 0) return;
    const present = new Set(rows.map(idOf));
    const stale = [...gone].filter(([id, m]) => m.confirmed && !present.has(id)).map(([id]) => id);
    if (stale.length) setGone(prev => { const n = new Map(prev); stale.forEach(id => n.delete(id)); return n; });
  }, [rows, gone]);

  // TTL sweep for pending marks whose confirmation never came.
  useEffect(() => {
    const hasPending = [...gone.values()].some(m => !m.confirmed);
    if (!hasPending) return undefined;
    sweepRef.current = setTimeout(() => {
      const cutoff = Date.now() - PENDING_TTL_MS;
      setGone(prev => {
        const n = new Map(prev);
        let changed = false;
        for (const [id, m] of prev) if (!m.confirmed && m.at < cutoff) { n.delete(id); changed = true; }
        return changed ? n : prev;
      });
    }, PENDING_TTL_MS);
    return () => clearTimeout(sweepRef.current);
  }, [gone]);

  return useMemo(
    () => (gone.size && Array.isArray(rows) ? rows.filter(r => !gone.has(idOf(r))) : rows),
    [rows, gone],
  );
}
