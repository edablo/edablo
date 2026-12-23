// SPDX-License-Identifier: AGPL-3.0-or-later
import { addBrRow, duplicateBrRow, bulkDuplicateBrRows, deleteBrRow, bulkDeleteBrRows, restoreBrRows, getBrRowsByIds } from '../api/baserow';
import { useTranslation } from 'react-i18next';
import { showToast, showLoadingToast, dismissToast } from '../utils/toast';
import { watchJob, reportJob, cancelAndSettle } from '../state/jobWatcher';
import { undoStore } from '../state/undoStore';
import { rowTitle, rowsStep } from '../utils/undoLabels';
import { incPendingInsert, decPendingInsert } from '../state/pendingInserts';
import useOpenRecord from './useOpenRecord';   // T1484: the one sender

// T1907: a copy of a row with a unique field always collides with its source --
// say WHICH field and what to do, not "Failed to duplicate row". Other 422s
// (required, range, stage gate) carry their own sentence; anything else stays generic.
function duplicateFailMessage(e, t) {
  const uniq = Object.keys(e?.fieldCodes ?? {}).find(k => e.fieldCodes[k] === 'not_unique');
  if (uniq) return t('toast.duplicateNotUnique', { field: uniq });
  if (e?.status === 422 && e.message) return t('toast.rowDuplicateFailedWhy', { reason: e.message });
  return t('toast.rowDuplicateFailed');
}

export function useRowOps({
  brSourceId, brRows, setBrRows,
  selectedRows, setSelectedRows,
  setFreshDups, computeRowStatus,
  table, widgetColConfigRef, dataKeyRef,
  colHidden, getLabel,
  pageId = null, actionWidgetId = null,
  recordLayoutId = null,
  recordSectionId = null,   // T248: open-at-section deep-link (Interactions)
  getNavRowsRef = null,
  onRowsCreated = null,
  patchCell = null,
  setEditingCell = null,
}) {
  // T92 S2 (link-aware write-ops): when this grid is an embedded LINKED table
  // (LinkedViewWidget passes scopeRowIds + an onRowsCreated adapter), every row
  // we CREATE here (blank add, duplicate, insert above/below) must be linked
  // back to the host record's link field -- otherwise the new child is an orphan
  // not attached to this parent. onRowsCreated([ids]) -> handleLinkSave addMany,
  // which is idempotent (add_link only appends ids not already present), so it is
  // safe even when Baserow's duplicate already copied the reverse link. null on a
  // normal page table / Raw Data -> a no-op (the calls below are guarded by ?.).
  const { t } = useTranslation('table');
  // 1-based stack depth of the surface this hook renders in (0 = page).
  // Stamped on `edablo:open-record` for RecordHostStack's level-based stacking
  // (T250): an open from depth k truncates the overlay stack to k entries and
  // appends, so row clicks in any widget of this surface swap the child overlay
  // instead of piling up modals, while clicks from inside the child (deeper
  // depth) still nest a further level.
  const openRec = useOpenRecord();   // T1484: reads the same useRecordModalDepth()

  // T136 S1: fold row CREATION into the session-global undo -- exact mirror of
  // execDelete, inverted: undo = delete the created row(s), redo = restore them
  // from Baserow trash (same ids + data). Grid updates ride the SSE pipeline,
  // like every other global-undo action.
  // T1279: name the rows a step is about the way the grid does -- by the value
  // of the FIRST column, which is the primary field in every default view. Takes
  // row OBJECTS, not ids: by the time a delete records its step the rows are
  // already out of brRows, and only the caller's snapshots still hold them.
  const _titles = (rows) => {
    const keys = Object.values(dataKeyRef.current ?? {});
    return (rows ?? []).map(r => rowTitle(r, keys)).filter(Boolean);
  };
  const recordCreateUndo = (ids, label) => {
    if (!brSourceId || !ids?.length) return;
    const doDelete = () => ids.length === 1
      ? deleteBrRow(brSourceId, ids[0], pageId, actionWidgetId)
      : bulkDeleteBrRows(brSourceId, ids, pageId, actionWidgetId);
    undoStore.recordAction({
      label: label || rowsStep('Added', [], ids.length, 'row-add').label,
      op: 'row-add',
      undo: () => doDelete(),
      redo: () => restoreBrRows(brSourceId, ids),
    });
  };
  const handleAddRow = async () => {
    if (!brSourceId) return;

    // --- Optimistic insert ---
    // 1. Build a blank placeholder row with the same data keys as live rows.
    //    The _optimistic flag tells TableBody to render it at reduced opacity.
    const tmpId = `tmp_${Date.now()}`;
    const tmpRow = { Id: tmpId, _optimistic: true };
    const dk = dataKeyRef.current ?? {};
    for (const key of Object.values(dk)) tmpRow[key] = null;

    // 2. Append immediately so the user sees the row without waiting for the server.
    setBrRows(prev => [...(prev ?? []), tmpRow]);
    setFreshDups(prev => ({ ...prev, [tmpId]: { srcId: null, pos: 'end', ...computeRowStatus(tmpRow) } }));

    // 3. incPendingInsert() tells useTableData's SSE effect to skip re-fetching
    //    while this round-trip is in flight, preventing the tmp row from being
    //    wiped by an SSE-triggered setBrRows() before the POST responds.
    incPendingInsert();
    try {
      const newRow = await addBrRow(brSourceId, {}, null, pageId, actionWidgetId);
      if (newRow?.Id) {
        const nid = newRow.Id;
        // 4. Swap tmp placeholder → real server row (same position in array).
        setBrRows(prev => prev ? prev.map(r => r.Id === tmpId ? newRow : r) : [newRow]);
        setFreshDups(prev => {
          const { [tmpId]: _removed, ...rest } = prev;
          return { ...rest, [nid]: { srcId: null, pos: 'end', ...computeRowStatus(newRow) } };
        });
        showToast(t('toast.rowAdded'), 'info');
        onRowsCreated?.([nid]);
        recordCreateUndo([nid], 'Add row');
      }
    } catch {
      // 5. Rollback: remove the placeholder and inform the user.
      setBrRows(prev => prev?.filter(r => r.Id !== tmpId) ?? null);
      setFreshDups(prev => { const { [tmpId]: _r, ...rest } = prev; return rest; });
      showToast(t('toast.rowAddFailed'));
    } finally {
      decPendingInsert();
    }
  };

  const handleDuplicateRow = async (rowId) => {
    if (!brSourceId) return;

    // --- Optimistic insert (mirrors handleAddRow) ---
    // 1. Clone the source row's current data into a placeholder with a temp id
    //    so the duplicate is visible instantly instead of only after the
    //    round-trip. _optimistic -> TableBody renders it at reduced opacity +
    //    pointer-events:none until it is swapped for the real row.
    const srcRow = brRows?.find(r => (r.Id ?? r.id) === rowId);
    const tmpId = `tmp_${Date.now()}`;
    const tmpRow = { ...(srcRow ?? {}), Id: tmpId, _optimistic: true };

    // 2. Append immediately so the user sees the copy without waiting for the server.
    setBrRows(prev => prev ? [...prev, tmpRow] : [tmpRow]);
    setFreshDups(prev => ({ ...prev, [tmpId]: { srcId: rowId, pos: 'after', ...computeRowStatus(tmpRow) } }));

    // incPendingInsert: suppress the SSE refetch fired by the duplicate's own DB
    // change so it cannot wipe the optimistic row mid-round-trip (or, on a scoped
    // linked table, refetch with a scope that does not yet include the new id).
    incPendingInsert();
    try {
      const newRow = await duplicateBrRow(brSourceId, rowId, pageId, actionWidgetId);
      if (newRow?.Id) {
        const nid = newRow.Id;
        // 3. Swap tmp placeholder -> real server row. If the user edited the
        //    optimistic placeholder while we waited, its _pendingEdits carry the
        //    changes ({dk} for cell display, {ft} for the PATCH). Merge the edited
        //    values onto the authoritative server row so the UI keeps what they
        //    typed instead of snapping back to the duplicated values, then flush
        //    them to the server now that a real row id exists.
        let pending = null;
        setBrRows(prev => {
          if (!prev) return [newRow];
          const ph = prev.find(r => r.Id === tmpId);
          pending = ph?._pendingEdits ?? null;
          // Carry the placeholder's DISPLAY values for edited fields onto the real
          // row (ph[e.dk] already holds the right shape: text for cells, chip
          // objects for links). NOT e.value -- that's the PATCH shape (e.g. link_row
          // [ids]) which would break chip rendering; e.value is only for the flush.
          const overrides = (pending && pending.length)
            ? Object.fromEntries(pending.map(e => [e.dk, ph[e.dk]])) : null;
          const merged = overrides ? { ...newRow, ...overrides } : newRow;
          return prev.map(r => r.Id === tmpId ? merged : r);
        });
        // If the user was mid-edit on the placeholder when the real row arrived,
        // keep the open editor alive and pointed at the real id. The row keeps its
        // array position (rows are keyed by index, not Id), so React does NOT
        // remount the input, and the typed-but-not-yet-committed value lives in
        // editingCell.value -> it carries over untouched. Without this the
        // isEditing check (editingCell.rowId === row.Id) stops matching after the
        // swap and the editor -- with the pending value -- would just vanish.
        setEditingCell?.(p => (p && p.rowId === tmpId) ? { ...p, rowId: nid } : p);
        setFreshDups(prev => {
          const { [tmpId]: _removed, ...rest } = prev;
          return { ...rest, [nid]: { srcId: rowId, pos: 'after', ...computeRowStatus(newRow) } };
        });
        showToast(t('toast.rowDuplicated'), 'info');
        onRowsCreated?.([nid]);
        recordCreateUndo([nid], 'Duplicate row');
        // Flush buffered edits (keyed by field title) to the real row.
        if (pending && pending.length && patchCell) {
          const payload = Object.fromEntries(pending.map(e => [e.ft, e.value]));
          patchCell(brSourceId, nid, payload).catch(() => showToast(t('toast.saveFailed')));
        }
      } else {
        // No Id back -> treat as failure, roll back the placeholder.
        setBrRows(prev => prev?.filter(r => r.Id !== tmpId) ?? null);
        setFreshDups(prev => { const { [tmpId]: _r, ...rest } = prev; return rest; });
        showToast(t('toast.rowDuplicateFailed'));
      }
    } catch (e) {
      // 4. Rollback: remove the placeholder and inform the user.
      setBrRows(prev => prev?.filter(r => r.Id !== tmpId) ?? null);
      setFreshDups(prev => { const { [tmpId]: _r, ...rest } = prev; return rest; });
      showToast(duplicateFailMessage(e, t));
    }
    finally { decPendingInsert(); }
  };

  const handleBulkDuplicate = async () => {
    if (!brSourceId || selectedRows.size === 0) return;
    const ids = [...selectedRows];
    // ONE bulk-duplicate request (was: Promise.all of N parallel duplicateBrRow
    // -- the browser's ~6-conn/host cap queued the tail while apiFetch's 15s
    // timer ran from call-time, so rows 7+ aborted unsent -> 'Duplicate failed').
    // The context menu closes the instant this fires, so without feedback the
    // user just stares at an unchanged grid for a few seconds -- same
    // showLoadingToast/dismissToast pattern as table duplication / export.
    // incPendingInsert: suppress the SSE refetch fired by the new rows so it
    // cannot wipe the optimistic append mid-round-trip.
    const toastId = showLoadingToast(t('toast.duplicatingRows', { count: ids.length }));
    incPendingInsert();
    try {
      // T1116 S4: accepted, not awaited. Duplicating reads every source row
      // before it writes anything, so it is the batch operation where a
      // synchronous client stares longest at an unchanged grid. Progress now
      // comes from the job row, which means it survives a refresh and shows in
      // a second tab -- and a failure is still reportable if this tab is gone.
      const accepted = await bulkDuplicateBrRows(brSourceId, ids, pageId, actionWidgetId, { mode: 'async' });
      if (accepted?.job_id) {
        dismissToast(toastId);
        const job = await watchJob(accepted.job_id, {
          label: t('toast.duplicatingRows', { count: ids.length }),
        });
        reportJob(job, t);
        const newIds = (job?.result?.created_ids ?? []).filter(id => id != null);
        if (newIds.length) {
          // The worker has no response to put the rows in, so read them back
          // instead of waiting for the SSE refetch: the copies then arrive WITH
          // the fresh-row treatment, which is what makes a duplicate look like
          // something that happened rather than rows that merely appeared.
          const failedSrc = new Set();
          (job?.result?.errors ?? []).forEach(e => {
            if (e?.id != null) failedSrc.add(e.id);
            (e?.ids ?? []).forEach(i => failedSrc.add(i));
          });
          // Copies come back in submission order, so the i-th new row belongs to
          // the i-th source that did NOT fail -- indexing into the full request
          // would misattribute every row after the first failure.
          const okSrc = ids.filter(i => !failedSrc.has(i));
          const srcById = {};
          newIds.forEach((nid, idx) => { srcById[nid] = okSrc[idx] ?? null; });
          const res = await getBrRowsByIds(brSourceId, newIds).catch(() => null);
          const newRows = (res?.list ?? []).filter(r => (r?.Id ?? r?.id) != null);
          if (newRows.length) {
            setBrRows(prev => prev ? [...prev, ...newRows] : newRows);
            const dupMap = {};
            newRows.forEach(r => {
              const rid = r.Id ?? r.id;
              dupMap[rid] = { srcId: srcById[rid] ?? null, pos: 'after', ...computeRowStatus(r) };
            });
            setFreshDups(prev => ({ ...prev, ...dupMap }));
          }
          onRowsCreated?.(newIds);
          // Undo is registered HERE rather than at accept time, the opposite of
          // a bulk delete: a delete needs undo DURING the run because the rows
          // are already gone from the grid, while a duplicate has nothing to
          // take back until the copies exist -- and their ids only exist once
          // the job reports them.
          recordCreateUndo(newIds, `Duplicate ${newIds.length} rows`);
          if (job?.status === 'done') showToast(t('toast.rowsDuplicated', { count: newIds.length }), 'info');
        }
        setSelectedRows(new Set());
        return;
      }
      // Server without the async path (older build): the synchronous shape.
      const newRows = (accepted?.items ?? []).filter(r => r?.Id);
      if (newRows.length) {
        setBrRows(prev => prev ? [...prev, ...newRows] : newRows);
        const dupMap = {}; newRows.forEach((r, idx) => { dupMap[r.Id] = { srcId: ids[idx] ?? null, pos: 'after', ...computeRowStatus(r) }; });
        setFreshDups(prev => ({ ...prev, ...dupMap }));
        dismissToast(toastId);
        showToast(t('toast.rowsDuplicated', { count: newRows.length }), 'info');
        onRowsCreated?.(newRows.map(r => r.Id ?? r.id));
        recordCreateUndo(newRows.map(r => r.Id ?? r.id), `Duplicate ${newRows.length} rows`);
      } else {
        dismissToast(toastId);
      }
      setSelectedRows(new Set());
    } catch { dismissToast(toastId); showToast(t('toast.duplicateFailed')); }
    finally { decPendingInsert(); }
  };

  // T1103: tell useRowsMinusDeleted the row is on its way out. The local
  // setBrRows below only edits THIS hook's state, so any refetch -- a filter
  // change, a view switch, an SSE echo -- redraws rows the server has not
  // finished deleting yet. `pending: true` keeps the mark alive across those
  // refetches until confirmDeleted/unmarkDeleted resolves it, and reaches the
  // other surfaces (Calendar, Gallery, Miniatures) that never saw this delete.
  const markDeleted = (ids) => ids.forEach(rowId => window.dispatchEvent(
    new CustomEvent('edablo:record-deleted',
      { detail: { tableId: brSourceId, rowId, pending: true } })));
  const confirmDeleted = (ids) => ids.forEach(rowId => window.dispatchEvent(
    new CustomEvent('edablo:record-delete-confirmed', { detail: { tableId: brSourceId, rowId } })));
  const unmarkDeleted = (ids) => ids.forEach(rowId => window.dispatchEvent(
    new CustomEvent('edablo:record-delete-failed', { detail: { tableId: brSourceId, rowId } })));

  const execDelete = async (ids) => {
    if (!brSourceId || !ids?.length) return;
    const snapshots = ids.map(id => brRows?.find(r => (r.Id ?? r.id) === id)).filter(Boolean);
    // Optimistic local removal so the grid updates instantly
    setBrRows(prev => prev?.filter(r => !ids.includes(r.Id ?? r.id)) ?? null);
    markDeleted(ids);
    setSelectedRows(new Set());

    // T1092 verify: every undo below used to leave the repaint to the SSE echo,
    // the way the rest of the global undo stack does. That echo never comes for
    // a RESTORE: Baserow broadcasts only `row_history_updated` when a row leaves
    // the trash, and baserow_ws.py relays `rows_created/updated/deleted` and
    // nothing else -- deliberately, since history is noise. Measured on
    // sandbox/1139: Ctrl+Z after a 431-row delete put all 431 back (431 x HTTP
    // 200) and the grid still showed an empty table 90 s later; only a reload
    // brought them back. So undo repaints itself, from the snapshots the
    // failure-rollback path already keeps. Appending is what that rollback does
    // too: for a whole-table undo the original order is preserved, and a partial
    // one is reordered until the next refetch -- visible beats correct-and gone.
    const putBack = (rowIds) => {
      const want = new Set(rowIds);
      const back = snapshots.filter(r => want.has(r.Id ?? r.id));
      if (!back.length) return;
      setBrRows(prev => (prev ? [...prev.filter(r => !want.has(r.Id ?? r.id)), ...back] : back));
    };
    // Redo re-deletes, and `rows_deleted` DOES reach the SSE pipeline -- but the
    // echo is a round trip away, and the row is on screen because putBack just
    // drew it. Take it away locally for the same reason the delete itself does.
    const takeAway = (rowIds) => {
      const want = new Set(rowIds);
      setBrRows(prev => prev?.filter(r => !want.has(r.Id ?? r.id)) ?? null);
    };

    // Single row: fast enough that a progress pill would only flicker.
    if (ids.length === 1) {
      const doDelete = () => deleteBrRow(brSourceId, ids[0], pageId, actionWidgetId);
      try {
        await doDelete();
        confirmDeleted(ids);
        // Fold into the session-global undo: undo = restore from trash, redo = delete again.
        // The grid re-appears / disappears via the SSE pipeline, like other global-undo actions.
        // Undo must lift the tombstone too, or the restored row stays invisible.
        undoStore.recordAction({
          ...rowsStep('Deleted', _titles(snapshots), 1, 'row-delete'),
          undo: async () => { await restoreBrRows(brSourceId, ids); unmarkDeleted(ids); putBack(ids); },
          redo: async () => { markDeleted(ids); takeAway(ids); await doDelete(); confirmDeleted(ids); },
        });
      } catch {
        unmarkDeleted(ids);
        if (snapshots.length) setBrRows(prev => prev ? [...prev, ...snapshots] : snapshots);
        showToast(t('toast.rowDeleteFailed'));
      }
      return;
    }

    // T1092: a mass delete is SLOW (the server may queue for a heavy-write slot
    // and then spend the better part of a minute per 200-row batch), and until
    // now it was slow in total silence -- the grid emptied optimistically and
    // the only possible feedback was a failure toast. bulkDeleteBrRows chunks
    // the request list at 200 and calls back on every settled chunk, so the pill
    // can count real deletions instead of animating a guess. Same
    // showLoadingToast/dismissToast shape as bulk duplicate, which got this
    // treatment first.
    // T1116 S3: a multi-row delete is ACCEPTED, not awaited. The server returns
    // 202 in milliseconds and finishes on a worker; progress comes from the job
    // row, so it survives a refresh and shows in a second tab, and a failure is
    // still reportable if this tab is gone by then.
    //
    // Single-row deletes stay synchronous on purpose: T1104 measured one cell at
    // ~1s even on the worst table, so a job row per keystroke-scale edit would
    // add bookkeeping and a pill flicker without removing any wait the user can
    // feel. The rule is "more than one row", not a tuned row count -- a count
    // would need tuning per table, which nobody will ever do.
    const total = ids.length;
    const toastId = showLoadingToast(t('toast.deletingRows', { count: total }));
    let res;
    try {
      const accepted = await bulkDeleteBrRows(brSourceId, ids, pageId, actionWidgetId, { mode: 'async' });
      if (accepted?.job_id) {
        dismissToast(toastId);
        const jobId = accepted.job_id;
        // T1116 S5: undo is recorded NOW, not when the job finishes, so Ctrl+Z
        // during a 15-second delete has something to act on. Undoing asks the
        // job to stop and then WAITS for it to be genuinely finished before
        // restoring -- putting rows back while the worker is still deleting is
        // the race the user sees as "they came back, then vanished again".
        let settledIds = null;
        undoStore.recordAction({
          ...rowsStep('Deleted', _titles(snapshots), ids.length, 'row-delete'),
          undo: async () => {
            const { deletedIds } = await cancelAndSettle(jobId);
            const toRestore = settledIds || deletedIds || ids;
            await restoreBrRows(brSourceId, toRestore);
            unmarkDeleted(ids);   // lift every mark: nothing is pending any more
            putBack(toRestore);
          },
          redo: async () => {
            markDeleted(ids);
            takeAway(ids);
            const r = await bulkDeleteBrRows(brSourceId, ids, pageId, actionWidgetId);
            settledIds = r?.deletedIds || ids;
            confirmDeleted(settledIds);
          },
        });
        const job = await watchJob(jobId, {
          label: t('toast.deletingRowsShort'),
          onSettled: (j) => {
            // A delete that did NOT happen must put the rows back, whatever the
            // pill did. Leaving the tombstones up would fix the message and keep
            // the lie on screen.
            if (!j || j.status !== 'done') {
              unmarkDeleted(ids);
              setBrRows(prev => (prev && snapshots.length ? [...prev, ...snapshots] : prev));
            } else {
              confirmDeleted(ids);
            }
          },
        });
        reportJob(job, t);
        if (job?.status === 'done' || job?.status === 'cancelled') {
          // The undo entry already exists (registered at accept time). All that
          // is left is to tell it what actually went, so a partial delete or a
          // cancellation restores exactly those rows and not the whole request.
          settledIds = job.result?.deleted_ids?.length ? job.result.deleted_ids : ids;
          if (job.status === 'done') {
            showToast(t('toast.rowsDeleted', { count: job.result?.deleted ?? total }), 'info');
          }
        }
        return;
      }
      // Server did not accept it as a job (older build): fall through to the
      // synchronous result it returned instead.
      res = accepted;
    } catch {
      // Nothing went through at all -> full rollback, exactly as before.
      dismissToast(toastId);
      unmarkDeleted(ids);
      if (snapshots.length) setBrRows(prev => prev ? [...prev, ...snapshots] : snapshots);
      showToast(t('toast.rowDeleteFailed'));
      return;
    }
    dismissToast(toastId);

    // Partial failure: put back ONLY the rows that survived. Restoring all of
    // them (the old all-or-nothing rollback) would show rows that are already
    // gone from the database until the next refetch.
    const failed = new Set(res.failedIds ?? []);
    if (failed.size) {
      unmarkDeleted([...failed]);
      const back = snapshots.filter(r => failed.has(r.Id ?? r.id));
      if (back.length) setBrRows(prev => prev ? [...prev, ...back] : back);
    }

    // Undo covers the ids that were actually deleted, not the ones that were
    // asked for -- undoing a partial delete must not try to restore rows that
    // never left.
    const doneIds = res.deletedIds ?? [];
    if (doneIds.length) {
      confirmDeleted(doneIds);
      undoStore.recordAction({
        ...rowsStep('Deleted', _titles(snapshots.filter(r => doneIds.includes(r.Id ?? r.id))), doneIds.length, 'row-delete'),
        undo: async () => { await restoreBrRows(brSourceId, doneIds); unmarkDeleted(doneIds); putBack(doneIds); },
        redo: async () => {
          markDeleted(doneIds);
          takeAway(doneIds);
          await bulkDeleteBrRows(brSourceId, doneIds, pageId, actionWidgetId);
          confirmDeleted(doneIds);
        },
      });
    }
    if (failed.size) showToast(t('toast.rowsDeletedPartial', { done: doneIds.length, total }));
    else showToast(t('toast.rowsDeleted', { count: doneIds.length }), 'info');
  };

  const handleInsertAbove = async (rowId) => {
    if (!brSourceId) return;
    incPendingInsert();
    try {
      // T1269: pageId/actionWidgetId are NOT optional decoration -- they are how
      // the request identifies which widget it speaks for, and the server's
      // per-widget `allowAddRow` gate only fires for a request that says so.
      // Omitted here (and below) since T1102, so inserting a row above/below
      // walked past a restriction the designer had set, while `handleAddRow`
      // 380 lines up passed them correctly.
      const newRow = await addBrRow(brSourceId, {}, rowId, pageId, actionWidgetId);
      if (newRow?.Id) {
        const nid = newRow.Id;
        setBrRows(prev => { if (!prev) return [newRow]; const idx = prev.findIndex(r => (r.Id??r.id) === rowId); if (idx === -1) return [...prev, newRow]; const n=[...prev]; n.splice(idx,0,newRow); return n; });
        setFreshDups(prev => ({...prev, [nid]: {srcId: rowId, pos: 'before', ...computeRowStatus(newRow)}}));
        onRowsCreated?.([nid]);
        recordCreateUndo([nid], 'Insert row');
      }
    } catch { showToast(t('toast.rowInsertFailed')); }
    finally { decPendingInsert(); }
  };

  const handleInsertBelow = async (rowId) => {
    if (!brSourceId) return;
    incPendingInsert();
    try {
      const rendered = table.getRowModel().rows.map(r => r.original.Id ?? r.original.id);
      const idx = rendered.indexOf(rowId);
      const nextId = (idx !== -1 && idx < rendered.length - 1) ? rendered[idx + 1] : null;
      const newRow = await addBrRow(brSourceId, {}, nextId, pageId, actionWidgetId);
      if (newRow?.Id) {
        const nid = newRow.Id;
        setBrRows(prev => { if (!prev) return [newRow]; if (!nextId) return [...prev, newRow]; const i2 = prev.findIndex(r => (r.Id??r.id) === nextId); if (i2 === -1) return [...prev, newRow]; const n=[...prev]; n.splice(i2,0,newRow); return n; });
        setFreshDups(prev => ({...prev, [nid]: {srcId: rowId, pos: 'after', ...computeRowStatus(newRow)}}));
        onRowsCreated?.([nid]);
        recordCreateUndo([nid], 'Insert row');
      }
    } catch { showToast(t('toast.rowInsertFailed')); }
    finally { decPendingInsert(); }
  };

  const handleCopyCells = (rowId, withHeaders) => {
    const isMulti = selectedRows.size > 0 && selectedRows.has(rowId);
    const rows = isMulti
      ? table.getRowModel().rows.filter(r => selectedRows.has(r.original.Id ?? r.original.id)).map(r => r.original)
      : [brRows?.find(r => (r.Id??r.id) === rowId)].filter(Boolean);
    const targetIds = rows.map(r => r.Id ?? r.id);
    const visCols2 = (widgetColConfigRef.current?.colOrder?.length > 0
      ? widgetColConfigRef.current.colOrder
      : Object.keys(dataKeyRef.current)).filter(id => !colHidden[id]);
    const lines = [];
    if (withHeaders) lines.push(visCols2.map(id => getLabel(id)).join('\t'));
    for (const row of rows) {
      const cells = visCols2.map(id => { const dk=dataKeyRef.current[id]??id; const v=row[dk]; if (v==null) return ''; if (Array.isArray(v)) return v.map(x=>typeof x==='object'?(x.value??x.title??x.name??''):String(x)).filter(Boolean).join(', '); if (typeof v==='object') return String(v.value??v.title??v.name??''); return String(v); });
      lines.push(cells.join('\t'));
    }
    navigator.clipboard.writeText(lines.join('\n')).then(() => showToast(t('toast.rowsCopied', { count: targetIds.length }), 'info')).catch(() => showToast(t('toast.copyFailed')));
  };

  const handleEnlargeRow = (rowId) => {
    const _navRows = getNavRowsRef?.current?.() ?? [];
    const _navIdx = _navRows.indexOf(rowId);
    // T1484: was a second dispatcher. It stamped the depth CORRECTLY (same hook,
    // same value), so this is not a bug fix -- it is what makes the gate below
    // absolute: one sender, no named exceptions to remember.
    openRec({ tableId: brSourceId, rowId, pageId, widgetId: actionWidgetId, layoutId: recordLayoutId || undefined, sectionId: recordSectionId || undefined, columnStyles: widgetColConfigRef.current?.columns ?? {}, ...(_navRows.length ? { rowIds: _navRows, rowIndex: _navIdx >= 0 ? _navIdx : 0 } : {}) });
  };

  return {
    handleAddRow, handleDuplicateRow, handleBulkDuplicate,
    execDelete, handleInsertAbove, handleInsertBelow,
    handleCopyCells, handleEnlargeRow,
  };
}
