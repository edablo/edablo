// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useManualOrder.js — T195 manual order plumbing (T216, S7
// finish — extracted verbatim from TableGrid). Owns the client-side kind=list
// row permutation, the synthetic->TanStack sort translation and the drop->persist
// handler. The sorting STATE (init + setupSort fallback) and manualSortSelected
// stay in TableGrid — they are needed before layout math — so this hook receives
// them and exports MANUAL_SORT_ID for those call sites.
import { useMemo, useCallback } from 'react';
import { undoStore } from '../../state/undoStore';   // T1176: a reorder is a data write, so it belongs on the undo stack

import { moveBrRow } from '../../api/baserow';
import { renumberOrder, mergeIntoList, planNativeMoves, applyMoves } from '../../utils/manualOrderPlan';   // T2028
import { showToast } from '../../utils/toast';

// T2028: Baserow moves rows one request at a time, so a native order is bounded.
export const NATIVE_MOVES_MAX = 200;

// T195: synthetic sort id -- 'sort by the bound manual order'. Translated to
// the decimal field (kind=field), a client-side list permutation (kind=list),
// or nothing at all (kind=native -- Baserow's own row order IS the fetch order).
export const MANUAL_SORT_ID = '__manual__';

export function useManualOrder({
  manualOrderEnabled, manualOrderFieldId, manualOrderKind,
  manualListValue, onManualListSave,
  manualSortSelected, sorting,
  effectiveData, activeGrouping,
  dataKeyRef, tableId,
  patchCell, bulkPatchCells, reloadBrData, moveRowNative,
  // T1432: origin of the write, so its UNDO replays with the same credentials. The
  // renumbering branch below goes back as ONE bulk-patch, which the per-widget op gate
  // refuses without it (KL-650); the single-row branch is ungated only for now.
  pageId = null, widgetId = null,
  tableInstRef,
}) {
  // ---- T195 manual order plumbing --------------------------------------
  // manualBound: the view HAS a bound order (option appears in the sort panel).
  // manualSelected: the ACTIVE sort is exactly that option -- only then does the
  // grid follow the manual order and show the drag handle (dragging under any
  // other sort would visually snap back on drop).
  const manualBound = !!(manualOrderEnabled && (manualOrderKind === 'native' || manualOrderFieldId));
  const manualSelected = manualSortSelected; // computed early, next to the sorting state (lead-col layout needs it)
  // patchCell / bulk-patch and row objects are keyed by field TITLE, not field_XXXX.
  const manualOrderFieldTitle = (manualBound && manualOrderFieldId) ? (dataKeyRef.current?.[manualOrderFieldId] ?? null) : null;

  // Dropdown filters are server-side (useUserFilters dropFilterStr -> useTableFilters -> effectiveFilters -> backend).
  // effectiveData already excludes rows that don't match. filteredData = pass-through,
  // EXCEPT under an active kind=list manual order (T195): rows are permuted
  // client-side per the read rule -- listed ids in list order; linked-but-
  // missing rows KEEP their fallback position by riding after the nearest
  // preceding listed row (never dumped at the end); listed-but-unlinked ids are
  // skipped. n8n implements the SAME rule server-side.
  const filteredData = useMemo(() => {
    if (!(manualSelected && manualOrderKind === 'list')) return effectiveData;
    const rows = effectiveData || [];
    const listIds = String(manualListValue ?? '').split(',').map(x => x.trim()).filter(Boolean);
    if (!listIds.length) return rows;
    const idOf = r => String(r?.Id ?? r?.id ?? '');
    const presentIds = new Set(rows.map(idOf));
    const known = listIds.filter(id => presentIds.has(id));
    const knownPos = new Map(known.map((id, ix) => [id, ix]));
    const buckets = new Map(); // knownIdx (-1 = before all) -> fallback-ordered missing rows
    let lastKnown = -1;
    for (const r of rows) {
      const id = idOf(r);
      if (knownPos.has(id)) { lastKnown = knownPos.get(id); continue; }
      const b = buckets.get(lastKnown) || []; b.push(r); buckets.set(lastKnown, b);
    }
    const byId = new Map(rows.map(r => [idOf(r), r]));
    const out = [...(buckets.get(-1) || [])];
    known.forEach((id, ix) => { out.push(byId.get(id)); const b = buckets.get(ix); if (b) out.push(...b); });
    return out;
  }, [effectiveData, manualSelected, manualOrderKind, manualListValue]);

  // T195: TanStack cannot sort by the synthetic id; translate it. kind=field ->
  // sort by the decimal column asc; kind=list -> no TanStack sort at all (the
  // permutation above IS the order); kind=native -> no sort either, the backend
  // already hands us the rows in Baserow's own order (ORDER BY t."order").
  const tanstackSorting = useMemo(() => (sorting || []).flatMap(s => s.id === MANUAL_SORT_ID
    ? ((manualBound && manualOrderKind !== 'list' && manualOrderKind !== 'native') ? [{ id: manualOrderFieldId, desc: false }] : [])
    : [s]), [sorting, manualBound, manualOrderKind, manualOrderFieldId]);

  // ---- T195: drop -> persist ------------------------------------------
  // kind=list: rewrite the WHOLE id list from the new visual order -> one PATCH
  // on the parent row (via onManualListSave). kind=field: fractional value
  // between the new neighbours -> one PATCH on the dragged row; if a neighbour
  // has no numeric position (row born outside EDABLO) or the gap collapsed
  // below float precision, renormalize the entire list to 1..n via bulk-patch.
  // Reads the table instance through tableInstRef (assigned right after
  // useReactTable in TableGrid) -- the ref is stable, so the callback always
  // sees the CURRENT table without listing it as a dep.
  const handleManualDrop = useCallback((srcId, targetId, before) => {
    const table = tableInstRef.current;
    if (!table) return;
    const arr = (table.getRowModel().rows || []).map(r => r.original);
    const idOf = r => String(r?.Id ?? r?.id ?? '');
    const ids = arr.map(idOf);
    const from = ids.indexOf(String(srcId));
    let to = ids.indexOf(String(targetId));
    if (from === -1 || to === -1 || from === to) return;
    // T1176: capture what "back" means BEFORE the array is mutated. Every branch
    // below needs a different answer -- the previous CSV, the row that used to
    // follow, or the old cell value -- and none of them can be reconstructed
    // afterwards. Dragging was the ONE data write in the grid that never reached
    // the undo stack, so Ctrl+Z after a drop undid the previous, unrelated edit.
    const _prevListCsv = manualListValue ?? '';
    const _origNext = arr[from + 1] ?? null;
    const _origNextId = _origNext ? (_origNext.Id ?? _origNext.id) : null;

    const moved = arr.splice(from, 1)[0];
    if (from < to) to -= 1;
    const insertAt = before ? to : to + 1;
    arr.splice(insertAt, 0, moved);
    const _movedId = moved.Id ?? moved.id;
    if (manualOrderKind === 'list') {
      if (onManualListSave) {
        const nextCsv = arr.map(idOf).join(',');
        onManualListSave(nextCsv);
        // Not a cell patch, so not undoStore.record: the order lives in ONE csv
        // on the parent row, and both directions are just "save the other string".
        undoStore.recordAction({
          label: 'Reorder row',
          undo: () => onManualListSave(_prevListCsv),
          redo: () => onManualListSave(nextCsv),
        });
      }
      return;
    }
    if (manualOrderKind === 'native') {
      // Baserow's own global row order: hand it the row that should FOLLOW the
      // moved one (before_id) and let Baserow recompute + rebalance `order`;
      // nothing follows -> move to the end. Under a filter/search that
      // neighbour is the next VISIBLE row, so rows hidden by the filter keep
      // their positions -- same semantics as dragging in Baserow's own grid.
      // Nothing is written to a field, so no renormalization pass here.
      const nextN = arr[insertAt + 1] ?? null;
      const _newNextId = nextN ? (nextN.Id ?? nextN.id) : null;
      if (moveRowNative) {
        moveRowNative(tableId, _movedId, _newNextId);
        // Undo is the same primitive pointed the other way: put the row back in
        // front of whatever used to follow it (null = it was last).
        undoStore.recordAction({
          label: 'Reorder row',
          undo: () => moveRowNative(tableId, _movedId, _origNextId),
          redo: () => moveRowNative(tableId, _movedId, _newNextId),
        });
      }
      return;
    }
    const title = manualOrderFieldTitle;
    if (!title) return;
    const prevR = insertAt > 0 ? arr[insertAt - 1] : null;
    const nextR = insertAt < arr.length - 1 ? arr[insertAt + 1] : null;
    // An order made a moment ago has no positions yet, and Number(null) is 0: every
    // empty neighbour read as "position 0" (T2494).
    const num = v => { if (v == null || v === '') return null; const n = Number(v); return Number.isFinite(n) ? n : null; };
    const pv = prevR ? num(prevR[title]) : null;
    const nv = nextR ? num(nextR[title]) : null;
    let val = null;
    if (!prevR && !nextR) val = 1;
    // Half of the first number, not one less: the field takes no negative numbers, so
    // the second row dragged to the top was refused (T2494). No room left -> renumber.
    else if (!prevR) val = nv != null && nv > 1e-9 ? nv / 2 : null;
    else if (!nextR) val = pv != null ? pv + 1 : null;
    else if (pv != null && nv != null && Math.abs(nv - pv) > 1e-9) val = (pv + nv) / 2;
    if (val != null) {
      const oldVal = moved[title];
      patchCell(tableId, _movedId, { [title]: val });
      // One ordinal changed, so this is an ordinary cell edit and rides the same
      // convenience the inline editor uses (audit keeps its old-vs-new diff).
      undoStore.record([{ tableId, rowId: _movedId, ft: title, oldVal, newVal: val }],
                       'Reorder row', { ctx: { pageId, widgetId } });
      return;
    }
    // No gap to bisect: the whole visible list is renumbered 1..N. Record every
    // ordinal that actually MOVED -- N positions, exactly the bulk-edit shape --
    // so undo restores the order rather than just the dragged row's number.
    const items = arr.map((r, ix) => ({ id: r.Id ?? r.id, [title]: ix + 1 }));
    const undoItems = arr
      .map((r, ix) => ({ tableId, rowId: r.Id ?? r.id, ft: title, oldVal: r[title], newVal: ix + 1 }))
      .filter(it => Number(it.oldVal) !== Number(it.newVal));
    bulkPatchCells(tableId, items).then(reloadBrData, reloadBrData);
    if (undoItems.length) {
      undoStore.record(undoItems,
        undoItems.length > 1 ? `Reorder ${undoItems.length} rows` : 'Reorder row',
        { ctx: { pageId, widgetId } });
    }
  }, [tableInstRef, manualOrderKind, onManualListSave, manualListValue, manualOrderFieldTitle, tableId, patchCell, bulkPatchCells, reloadBrData, moveRowNative, pageId, widgetId]);
  // ---- T2028: current sort -> manual order ------------------------------
  // Writes the order ON SCREEN (sort + filter + search) into the bound order as
  // ONE undo step. Same right as dragging: `manualOrderEnabled` arrives already
  // role-gated, and a linked list without its save channel has no way to write.
  // Resolves true when the order is stored -- the caller then switches the sort
  // to Manual order; on a failure the sort stays, so nothing looks saved.
  const saveSortAsManual = useCallback(async () => {
    const rows = (tableInstRef.current?.getRowModel().rows || []).map(r => r.original);
    const idOf = r => r.Id ?? r.id;
    const next = rows.map(idOf);
    const label = 'Save sort as manual order';
    try {
      if (manualOrderKind === 'list') {
        const prevCsv = manualListValue ?? '';
        const nextCsv = mergeIntoList(prevCsv, next);
        if (nextCsv === prevCsv) return true;
        if ((await onManualListSave(nextCsv)) === false) return false;   // the save channel already said why
        undoStore.recordAction({ label, undo: () => onManualListSave(prevCsv), redo: () => onManualListSave(nextCsv) });
        return true;
      }
      if (manualOrderKind === 'native') {
        // The grid loads rows in Baserow's own order, so effectiveData IS the current one.
        const shown = new Set(next.map(String));
        const cur = (effectiveData || []).map(idOf).filter(id => shown.has(String(id)));
        const run = async (moves, done = []) => {
          try { for (const m of moves) { await moveBrRow(tableId, m.id, m.beforeId, pageId, widgetId); done.push(m); } }
          finally { await reloadBrData(); }
        };
        const moves = planNativeMoves(cur, next);
        if (moves.length > NATIVE_MOVES_MAX) {
          showToast(`Too many rows to move at once (${moves.length}, limit ${NATIVE_MOVES_MAX}). Filter the table first.`);
          return false;
        }
        if (!moves.length) return true;
        // The moves are separate requests, so a refusal halfway leaves the earlier
        // ones on the server: they get their undo step too, or there is no way back.
        const done = [];
        const record = () => {
          const reached = applyMoves(cur, done);
          undoStore.recordAction({ label, undo: () => run(planNativeMoves(reached, cur)), redo: () => run(done) });
        };
        try { await run(moves, done); } catch (e) {
          if (!done.length) throw e;
          record();
          showToast(`Manual order saved only in part (${done.length} of ${moves.length} rows moved). Undo brings the previous order back.`);
          return false;
        }
        record();
        return true;
      }
      const title = manualOrderFieldTitle;
      if (!title) return false;
      const byId = new Map(rows.map(r => [idOf(r), r]));
      const changes = renumberOrder(next, id => byId.get(id)?.[title]);
      if (!changes.length) return true;
      await bulkPatchCells(tableId, changes.map(c => ({ id: c.id, [title]: c.newVal })));
      undoStore.record(changes.map(c => ({ tableId, rowId: c.id, ft: title, oldVal: c.oldVal, newVal: c.newVal })),
        label, { ctx: { pageId, widgetId } });
      return true;
    } catch (e) {
      if (!e?.reported) showToast('Manual order not saved: ' + (e?.message || 'the server refused it'));
      return false;
    }
  }, [tableInstRef, manualOrderKind, manualListValue, onManualListSave, effectiveData, manualOrderFieldTitle, tableId, pageId, widgetId, bulkPatchCells, reloadBrData]);
  // Offered under an active FIELD sort only; a grouped table shows another order than its sort.
  const canSaveSort = manualBound && !manualSelected && !(activeGrouping?.length)
    && (sorting || []).some(s => s.id !== MANUAL_SORT_ID)
    && (manualOrderKind !== 'list' || !!onManualListSave);
  const manualDragActive = manualSelected && !(activeGrouping?.length);

  return {
    manualBound, manualSelected, manualOrderFieldTitle,
    filteredData, tanstackSorting, handleManualDrop, manualDragActive,
    onSortToManual: canSaveSort ? saveSortAsManual : null,
  };
}
