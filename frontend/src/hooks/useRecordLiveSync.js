// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRecordLiveSync.js
// Shared SSE-live-sync for any component that renders a single Baserow record:
//   subscribe -> fetch -> diff fields -> author-guard -> flash changed fields.
//
// Extracted from RecordLayoutEngine + RecordLayoutDesigner (T90) so the pattern
// isn't copied a fourth time. The author guard (_lmb.id, T53) and the own-edit
// flash suppression now live in ONE place; a new record-bound component gets this
// hook instead of re-deriving the wiring.
//
// useTableData keeps its OWN row-level variant (whole-row model + virtualisation),
// deliberately NOT folded in here.
//
// Ownership split (so behaviour matches the two original call sites exactly):
//  - The CALLER still owns the record state and its mirror `recordRef` (the diff
//    baseline -- mirrors the currently displayed record incl. optimistic commits)
//    and `schemaMapRef`. The hook reads them and calls `onRecord(rec)` after each
//    refresh so the caller does setRecord / setSampleRecord (and any header
//    propagation) itself -- unconditionally, even when rec is falsy (row deleted).
//  - `markOwnPatch` is RETURNED so the caller's commit path can suppress the echo
//    of its own write (the next SSE diff skips those fields for ~5s).
//  - `busyRef` is OPTIONAL: when truthy the refresh is skipped (RecordLayoutEngine
//    passes its in-flight-global-Save guard; the designer passes nothing).
import { useRef, useEffect, useCallback } from 'react';
import { getBrRecord } from '../api/baserow';
import { invalidateRecord } from '../api/recordCache';
import { ROWS_STALE_EVENT } from '../state/rowRefresh';
import { usePageSSE } from './usePageSSE';
import { useFlashCells } from './useFlashCells';
import { useOwnEdits } from './useOwnEdits';   // T2596
import { sameValue } from '../utils/rowSync';
import { useAuth } from '../context/AuthContext';

export function useRecordLiveSync({
  tableId, rowId, pageId, widgetId,
  recordRef,        // { current: record } -- caller-owned diff baseline
  schemaMapRef,     // { current: { [field_id]: fieldDef } } -- caller-owned live schema
  onRecord,         // (rec) => void -- called with the fresh record after each SSE refresh
  busyRef = null,   // optional { current: bool } -- skip refresh while truthy
}) {
  const { user } = useAuth();
  // T53: my own Baserow account id -- suppress change-flash for my OWN edits,
  // including server-side side effects (last_modified, formulas) the diff would
  // otherwise catch. Foreign edits still flash.
  const myBrIdRef = useRef(null);
  myBrIdRef.current = user?.baserow_user_id ?? null;

  // own-edit fieldIds -> suppress the next SSE flash (cleared ~5s after the write).
  // T2596: a value held back in that time is read again at its end.
  const refreshRef = useRef(() => false);
  const own = useOwnEdits(() => refreshRef.current());
  const markOwnPatch = useCallback((titles) => {
    const sm = schemaMapRef.current || {};
    for (const _t of titles) {
      const _fid = Object.keys(sm).find(f => sm[f]?.title === _t);
      if (_fid) own.mark(_fid);
    }
  }, [schemaMapRef, own]);

  // T701: the row on screen, for answers that arrive after a no-remount row switch.
  // The own-edit marks belong to the row they were made on, so they go with it.
  const shownRef = useRef(rowId);
  useEffect(() => { shownRef.current = rowId; own.clear(); }, [tableId, rowId, own]);

  const { flashed, flash } = useFlashCells();

  // hold the latest onRecord without retriggering the SSE effect (keyed on lastEvent)
  const onRecordRef = useRef(onRecord);
  useEffect(() => { onRecordRef.current = onRecord; });

  const { lastEvent } = usePageSSE(pageId, tableId ? [String(tableId)] : []);
  const refresh = () => {
    if (!tableId || !rowId) return true;
    if (busyRef?.current) return false;
    getBrRecord(tableId, rowId, pageId, widgetId).then(rec => {
      if (shownRef.current !== rowId) return;   // the previous record's answer: showing it would put its values under this one
      const prev = recordRef.current, sm = schemaMapRef.current || {};
      // T53: if the row's last change was me (native last_modified_by === my
      // Baserow id), never flash -- covers side-effect fields like last_modified
      // I didn't edit directly. Foreign edits still flash.
      const _mine = myBrIdRef.current != null && rec?._lmb?.id === myBrIdRef.current;
      if (prev && rec && !_mine) {
        const keys = [];
        for (const fid in sm) {
          const t = sm[fid]?.title; if (!t) continue;
          if (!own.has(fid) && !sameValue(prev[t], rec[t])) keys.push(fid);
        }
        if (keys.length) flash(keys);
      }
      // A full-record refetch fires on EVERY SSE event -- including the echo of a
      // DIFFERENT field. While several of my own edits are still in flight, that
      // snapshot can be stale for the fields whose PATCH has not landed yet, so
      // replacing the record wholesale briefly reverts them (the visible flicker
      // when toggling several checkboxes fast). Keep my optimistic value for any
      // field still marked own-patched; the fetched value takes over once that
      // field's own echo lands and the mark expires (~5s after the last edit).
      let next = rec;
      if (rec && prev && own.size) {
        next = { ...rec };
        for (const fid of own) {
          const t = sm[fid]?.title;
          if (!t || !(t in prev)) continue;
          if (!sameValue(prev[t], rec[t])) own.hold(fid);
          next[t] = prev[t];
        }
      }
      onRecordRef.current?.(next);
    }).catch(() => {});
    return true;
  };
  useEffect(() => { refreshRef.current = refresh; });
  useEffect(() => {
    if (Number(lastEvent?.table) === Number(tableId) && !refresh()) own.holdAll();
  }, [lastEvent]); // eslint-disable-line

  // T136 fix: a data-undo replay is authoritative -- it must punch through the
  // own-patch optimistic keep above. Without this, the undo echo (the LAST SSE
  // event) landed while the edited field was still marked own-patched, the diff
  // kept the optimistic value, and no later event ever re-synced -- the view
  // froze on the pre-undo value until a manual page refresh.
  //
  // T983: link writes announce through the same channel, so a formula/lookup
  // over a link_row field now refreshes here too -- previously an open record
  // showing a row whose links were edited in the grid stayed stale until F5.
  useEffect(() => {
    if (!tableId || !rowId) return;
    const onStale = (e) => {
      const rows = e?.detail?.rows || [];
      if (!rows.some(r => Number(r.tableId) === Number(tableId) && String(r.rowId) === String(rowId))) return;
      own.clear();
      invalidateRecord(tableId, rowId);
      getBrRecord(tableId, rowId, pageId, widgetId).then(rec => { if (shownRef.current === rowId) onRecordRef.current?.(rec); }).catch(() => {});
    };
    window.addEventListener(ROWS_STALE_EVENT, onStale);
    return () => window.removeEventListener(ROWS_STALE_EVENT, onStale);
  }, [tableId, rowId, pageId, widgetId, own]);

  return { flashed, markOwnPatch };
}
