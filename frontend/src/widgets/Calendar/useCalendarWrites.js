// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useCalendarWrites.js
// T1479: every write the calendar makes, and the undo step each one registers,
// out of the 1352-line widget.
//
// ONE SUBJECT: a day cell becoming a row. Create a record through the form,
// append a blank row on a date, duplicate an event, delete one -- plus the
// create-undo mirror all four register through. They sat interleaved with the
// widget's fetching, its popovers, its scale menus and 355 lines of JSX, and
// they are the only part of the file that WRITES.
//
// Same cut as Timer's useCalendarWrites sibling useTimerEntries (T1478), for the
// same reason: the block is contiguous, nothing above it reads it, and the four
// functions differ from each other only in which endpoint they call and which
// sentence they show on failure.
//
// WHAT IT DELIBERATELY DOES NOT OWN. `dragRow` and the two drag handlers: moving
// a chip does PATCH a date, so by meaning it belongs to this subject -- but its
// state is read by the RENDER (the chip under the cursor is styled), so owning it
// here would mean handing a setter up and reading the value back down. That is
// the choice useSchemaThenRows made and useTimerEntries did not, and the
// deciding question is the same every time: does anything ABOVE the cluster read
// the state. And `addActions`, which resolves three config flags into two
// booleans -- the day cell's icons are drawn from it, so it stays where the
// render can see it and arrives here as a parameter.
//
// `rid` and `titleOf` arrive as parameters rather than being redefined here:
// both are read by the render as well, and a second copy of "which column is the
// title" is how two answers to one question begin.

import { useCallback, useEffect, useRef } from 'react';
import { patchBrRecord, addBrRow, duplicateBrRow, deleteBrRow } from '../../api/baserow';
import { getRecordForms } from '../../api/builder';
import { apiPost } from '../../api/client';
import { undoStore } from '../../state/undoStore';
import { showToast, showLoadingToast, dismissToast } from '../../utils/toast';
import { deriveFilterPrefill } from '../../utils/filterPrefill';   // T863: create-form seed from active filters
import { ymd, dayKey } from './constants';

export default function useCalendarWrites({
  tableId, pageId, widgetId, actionWidgetId, dateFieldId, schemaMap,
  rows, setRows, onRowsCreated, openRecord, allowOpenRecord, addActions,
  filters, activeTabFilters, dropdownConditions, parentCtx,
  rid, titleOf, tt,
}) {
  // Create-undo mirror of useRowOps.recordCreateUndo: undo = delete the created
  // row, redo = restore it from Baserow trash (same id + data).
  const recordCreateUndo = useCallback((ids, label) => {
    if (!tableId || !ids?.length) return;
    undoStore.recordAction({
      label,
      undo: () => Promise.all(ids.map((id) => deleteBrRow(tableId, id, pageId, actionWidgetId || widgetId))),
      redo: () => Promise.all(ids.map((id) => apiPost('/api/trash/restore', { table_id: tableId, row_id: id }))),
    });
  }, [tableId, pageId, actionWidgetId, widgetId]);

  // T273b: "+" opens the table's create FORM (ListView onAddRecord parity) with
  // the clicked day pre-seeded; addFormId pins a specific form, 'none' forces the
  // blank quick-create. onCreated registers the create-undo and -- only when the
  // created row came back with NO date (form without the date field / server
  // strip) -- patches the clicked day in, so the event always lands on the day
  // the user clicked while a date consciously changed IN the form still wins.
  // T285: forms are prefetched at mount (promise cached in formsRef) so the
  // first "+" click doesn't hang on a network fetch with zero visual feedback
  // (a click during a backend restart looked like a dead button until the
  // Reconnecting overlay took over). A failed fetch CLEARS the cache instead of
  // pinning [] forever -- previously one transient network error downgraded
  // every later "+" to the blank quick-create for the widget's lifetime. The
  // cache is invalidated on table change and on edablo:record-forms-changed
  // (forms edited in RecordLayoutsPanel / RecordFormModal designer).
  const formsRef = useRef(null);        // null = not started; Promise<forms[]> otherwise
  const fetchForms = useCallback(() => {
    if (!tableId) return Promise.resolve([]);
    if (!formsRef.current) {
      formsRef.current = getRecordForms(tableId)
        .then((r) => (Array.isArray(r?.forms) ? r.forms : []))
        .catch(() => { formsRef.current = null; return null; });   // null = fetch failed (vs [] = table has no forms)
    }
    return formsRef.current;
  }, [tableId]);
  useEffect(() => {
    formsRef.current = null;
    if (tableId && addActions.createRecord) fetchForms();
    const invalidate = () => { formsRef.current = null; };
    window.addEventListener('edablo:record-forms-changed', invalidate);
    return () => window.removeEventListener('edablo:record-forms-changed', invalidate);
  }, [tableId, addActions.createRecord, fetchForms]);

  // T302: "Create record" on a day -- ALWAYS opens the form (T286 contract: no
  // silent write; a stale pin or failed fetch toasts and creates nothing).
  // T2608: `values` = what the hour grid drew ({start: ..., end or length: ...}); without it
  // the day alone is seeded, as before.
  const createRecordOnDay = useCallback(async (d, values = null) => {
    const dt = titleOf(dateFieldId);
    if (!tableId || !dt) return;
    const seed = values || { [dt]: ymd(d) };
    const onCreatedViaForm = (row) => {
      const nid = row?.rowId ?? row?.Id ?? row?.id;
      if (nid == null) return;
      // T1167: with a key field on the form the submit may have UPDATED an
      // existing event. A create-undo on that row offers to DELETE a record this
      // click never created, so it is registered only for a real insert.
      if (row?.created !== false) recordCreateUndo([nid], 'Add event');
      // T945: linked-view embed -- attach the fresh row to the host record's
      // link field, the parity ListView and TableGrid already had. The form's
      // own parentCtx seed usually links it first, in which case the host side
      // skips this as a no-op; this covers the form that has no link field, or
      // one the person cleared. Without it a record created from a calendar
      // inside a master-detail was an orphan: it existed, and the panel it was
      // created in could not see it.
      onRowsCreated?.([nid]);
      // Only when the created row came back with NO date (form without the date
      // field / server strip) -- a date consciously set IN the form wins.
      if (!dayKey(row[dt])) {
        patchBrRecord(tableId, nid, seed, pageId, actionWidgetId || widgetId).catch(() => {});
      }
    };
    // T863: seed the REST of the form from the ACTIVE filter layers (developer
    // tree + curated tab + dropdowns). T915 splits the two seeds by strength:
    // the filter is INFERRED (initialValues -- an explicit per-field default
    // beats it), the clicked day is a DIRECT gesture (forcedValues -- it beats
    // the stored default, and still wins over the filter on the date field).
    // The form-side gate keeps both to fields the form actually shows.
    let filterSeed = null;
    try {
      const prefill = await deriveFilterPrefill([
        filters,
        activeTabFilters,
        { conditions: dropdownConditions },
      ], schemaMap, { tableId });   // T934: resolve link titles -> ids
      if (Object.keys(prefill).length) filterSeed = prefill;
    } catch { filterSeed = null; }
    // T945: parentCtx = the record this calendar is embedded under (linked-view
    // widget in a record layout / master-detail). RecordFormModal seeds a link
    // field pointing back at that table, so "Imie i nazwisko" opens filled in
    // with the person whose panel the calendar sits in instead of blank.
    const detail = { tableId, parentCtx, initialValues: filterSeed, forcedValues: seed, onCreated: onCreatedViaForm,
                     pageId, widgetId: actionWidgetId || widgetId };   // T1639
    const pin = addActions.formId;
    if (pin) {
      const forms = await fetchForms();
      if (forms === null) { showToast(tt('toast.formLoadFailed')); return; }
      const picked = forms.find((f) => String(f.formId) === String(pin)) || null;
      if (!picked) { showToast(tt('toast.formLoadFailed')); return; }  // stale pin: do not fall through
      detail.formId = picked.formId;
    }
    window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail }));
  }, [tableId, dateFieldId, titleOf, pageId, actionWidgetId, widgetId, recordCreateUndo, tt, addActions.formId, fetchForms, filters, activeTabFilters, dropdownConditions, schemaMap, parentCtx, onRowsCreated]);

  // T302: "Add row" on a day -- blank row on that date, no form, instant.
  const addRowOnDay = useCallback(async (d, values = null) => {
    const dt = titleOf(dateFieldId);
    if (!tableId || !dt) return;
    try {
      const newRow = await addBrRow(tableId, values || { [dt]: ymd(d) }, null, pageId, actionWidgetId || widgetId);
      if (newRow?.Id) {
        recordCreateUndo([newRow.Id], 'Add event');
        onRowsCreated?.([newRow.Id]);   // T945: same host link as the form path above
        showToast(tt('toast.rowAdded'), 'info');
        if (allowOpenRecord !== false) openRecord(newRow);
      }
    } catch { showToast(tt('toast.rowAddFailed')); }
  }, [tableId, dateFieldId, titleOf, pageId, actionWidgetId, widgetId, recordCreateUndo, allowOpenRecord, openRecord, tt, onRowsCreated]);

  const duplicateEvent = useCallback(async (row) => {
    const rowId = rid(row);
    if (!tableId || rowId == null) return;
    // T273e: duplicating a row on a formula/rollup-heavy table can take many
    // seconds server-side (Baserow recalculates the dependency graph), and the
    // menu closes instantly -- so the whole flight gets the same feedback
    // contract as useRowOps: persistent spinner toast, then success/failure.
    const toastId = showLoadingToast(tt('toast.duplicatingRows', { count: 1 }));
    try {
      const newRow = await duplicateBrRow(tableId, rowId, pageId, actionWidgetId || widgetId);
      if (newRow?.Id) recordCreateUndo([newRow.Id], 'Duplicate event');
      showToast(tt('toast.rowDuplicated', { count: 1 }), 'success');
    } catch { showToast(tt('toast.rowDuplicateFailed')); }
    finally { dismissToast(toastId); }
  }, [tableId, pageId, actionWidgetId, widgetId, recordCreateUndo, tt]);

  // T273b: delete from the context menu -- execDelete mirror (useRowOps):
  // optimistic local removal, restore-snapshot + toast on failure, and the
  // trash-restore inverse folded into the session-global undo on success.
  const deleteEvent = useCallback(async (row) => {
    const rowId = rid(row);
    if (!tableId || rowId == null) return;
    const snapshot = (rows || []).find((r) => rid(r) === rowId) || null;
    setRows((prev) => prev ? prev.filter((r) => rid(r) !== rowId) : prev);
    const doDelete = () => deleteBrRow(tableId, rowId, pageId, actionWidgetId || widgetId);
    try {
      await doDelete();
      undoStore.recordAction({
        label: 'Delete event',
        undo: () => apiPost('/api/trash/restore', { table_id: tableId, row_id: rowId }),
        redo: () => doDelete(),
      });
    } catch {
      if (snapshot) setRows((prev) => prev ? [...prev, snapshot] : [snapshot]);
      showToast(tt('toast.rowDeleteFailed'));
    }
  }, [tableId, rows, pageId, actionWidgetId, widgetId, tt]);
  return { recordCreateUndo, fetchForms, createRecordOnDay, addRowOnDay, duplicateEvent, deleteEvent };
}
