// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/importUndo.js -- T136 S1, moved here and widened in T2433
// One undo for one import run: remove the rows it added AND put back the values
// it overwrote. The summary's button and the global Ctrl+Z share the returned
// guard, so whichever runs first makes the other a no-op.
import { bulkDeleteBrRows, bulkPatchBrRows, restoreBrRows } from '../../api/baserow';
import { invalidateRecord } from '../../api/recordCache';
import { undoStore } from '../../state/undoStore';
import { notifyRowsStale } from '../../state/rowRefresh';
import { showToast } from '../../utils/toast';
import { deleteFields, restoreFields, deleteImportedTable, tableChanges, changesSinceImport } from './createFields';

// Raw Data names itself with a page id only, and the API client drops a context
// without a widget id -- the server then refuses both halves of the undo (403,
// "does not say which widget"). The sentinel is re-checked against the owner.
const originWidget = (pageId, widgetId) => widgetId ?? (pageId === '__raw' ? '__raw' : null);

const PATCH_MAX = 200;   // Baserow's batch cap; each request is atomic

async function patchUpdates({ tableId, pageId, widgetId, updates }, side) {
  for (let i = 0; i < updates.length; i += PATCH_MAX) {
    const items = updates.slice(i, i + PATCH_MAX).map(u => ({ id: u.id, ...u[side] }));
    const res = await bulkPatchBrRows(tableId, items, pageId, widgetId);
    if (res?.errors?.length) throw new Error(res.errors[0]?.error || 'Some records were not restored');
  }
  if (!updates.length) return;
  const touched = updates.map(u => ({ tableId, rowId: u.id }));
  touched.forEach(t => invalidateRecord(t.tableId, t.rowId));
  notifyRowsStale(touched);
}

const importLabel = (added, updated, fields = 0) => [
  added   ? `${added} added`     : '',
  updated ? `${updated} updated` : '',
  fields  ? `${fields} new field${fields === 1 ? '' : 's'}` : '',
].filter(Boolean).join(', ');

/** @param request { tableId, pageId, widgetId, createdIds, updates, onImported,
 *                    createdFields?, createdTable? }   (T2440)
 *  @returns { undone, revert } or null when there is nothing to undo.
 *
 *  T2440: an import that CREATED structure undoes it too, because the person
 *  never asked for those fields apart from this file:
 *  - createdTable: the whole table goes (its rows with it). Not on the global
 *    Ctrl+Z stack -- a deleted table has no redo -- only the summary's button.
 *  - createdFields: removed AFTER the rows, through the field delete (Baserow
 *    trash, 72 h), and brought back first on redo. */
/** T2440: an undo that would delete what somebody added after the import
 *  stops and says so; the caller asks the person, then retries with force. */
export class UndoNeedsConfirm extends Error {
  constructor(found, what) {
    super(`${found.message} Undo now ${what} as well.`);
    this.needsConfirm = true; this.counts = found.counts; this.action = what;
  }
}

// The baseline is taken the moment the run is recorded -- after its last write.
const takeBaseline = (tableId) => tableChanges(tableId).catch(() => null);

export function recordImportUndo(request) {
  const run = { ...request, widgetId: originWidget(request.pageId, request.widgetId) };
  const { tableId, pageId, widgetId, createdIds, updates, onImported } = run;
  const createdFields = run.createdFields || [];
  if (run.createdTable) {
    const guard = { undone: false, revert: null };
    const baseline = takeBaseline(run.createdTable.id);
    guard.revert = async ({ force = false } = {}) => {
      if (guard.undone) return;
      if (!force) {
        const found = await changesSinceImport(run.createdTable.id, await baseline, { createdTable: true });
        if (found) throw new UndoNeedsConfirm(found, 'deletes the whole table with everything in it');
      }
      await deleteImportedTable(run.createdTable.id);
      guard.undone = true;
      run.onTableDeleted?.(run.createdTable);
    };
    return guard;
  }
  if (!createdIds.length && !updates.length && !createdFields.length) return null;
  const guard = { undone: false, revert: null };
  const baseline = createdFields.length ? takeBaseline(tableId) : null;
  // Old values go back FIRST: that half can be refused (a field rule, a role),
  // and a refusal must leave the import whole rather than half removed.
  // T1269: both halves present the identity the import did. A widget whose
  // designer restricted deleting or bulk editing to other roles refuses here --
  // an explicit configuration statement, not an accident.
  guard.revert = async ({ force = false } = {}) => {
    if (guard.undone) return;
    // T2440: a value typed into a field this import created would go with the field.
    if (createdFields.length && !force) {
      const found = await changesSinceImport(tableId, await baseline, { fieldIds: createdFields.map(f => f.id) });
      if (found) throw new UndoNeedsConfirm(found, `removes the ${createdFields.length} new field${createdFields.length === 1 ? '' : 's'} with those values`);
    }
    await patchUpdates(run, 'before');
    if (createdIds.length) await bulkDeleteBrRows(tableId, createdIds, pageId, widgetId);
    if (createdFields.length) await deleteFields(tableId, createdFields);
    guard.undone = true;
    onImported?.();
  };
  undoStore.recordAction({
    label: `Import (${importLabel(createdIds.length, updates.length, createdFields.length)})`,
    // T2440: Ctrl+Z cannot ask; it says why it stopped and changes nothing.
    undo: () => guard.revert().catch((e) => {
      if (!e?.needsConfirm) throw e;
      showToast(`${e.message.split(' Undo now')[0]} Nothing was undone - use Undo import in the import summary to confirm.`);
    }),
    redo: async () => {
      if (!guard.undone) return;   // the undo was refused: nothing to bring back
      // restoreBrRows, not Promise.all: an import can be thousands of rows and
      // one POST per row fired at once dies behind the browser's connection
      // cap (T1092).
      if (createdFields.length) await restoreFields(tableId, createdFields);
      if (createdIds.length) await restoreBrRows(tableId, createdIds);
      await patchUpdates(run, 'after');
      guard.undone = false;
      // T1092 verify: a RESTORE broadcasts only `row_history_updated`, which
      // baserow_ws.py does not relay, so the host has to be told or the grid
      // shows none of the rows until a reload.
      onImported?.();
    },
  });
  return guard;
}
