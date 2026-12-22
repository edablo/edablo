// SPDX-License-Identifier: AGPL-3.0-or-later
// state/schemaUndo.js -- T136 S5 tail: ONE implementation of "register a native
// schema-undo step on the global stack" (proxy /api/raw/schema/undo|redo scoped
// to this tab's X-Edablo-Session + one table). Extracted from FieldEditorModal so
// every schema mutator (field editor save, field duplicate, select-option
// add/manage, import option create) registers identically.
//
// Invariant: a mutation TAGGED with the tab's X-Edablo-Session MUST also push a
// stack entry. The proxy undoes the LATEST tagged action on the table, so a
// tagged-but-untracked action sitting above a tracked one would make Ctrl+Z
// undo the wrong thing. (The reverse -- untagged and untracked -- is fine.)
import { apiPost, apiDelete, schemaMutationHeaders } from '../api/client';
import { undoStore } from './undoStore';

// Fire the same event the schema save paths fire: it drops the frontend
// fields/fmeta cache (api/baserow.js), bumps schemaVer in Raw Data (grid
// remount) and re-runs loadBrData in mounted TableGrids. Without it an undone
// schema change only shows after a page refresh (the maintainer, 2026-07-10) -- the SSE
// row-refetch never reloads the schema.
const fireSchemaChanged = (tableId) => {
  try { window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } })); } catch (_e) { /* best-effort */ }
};

export function registerSchemaUndo(tableId, label) {
  if (!tableId) return;
  const opts = { noOfflineReport: true, headers: schemaMutationHeaders() };
  undoStore.recordAction({
    label, kind: 'schema', op: 'field',
    undo: async () => { await apiPost('/api/raw/schema/undo', { tableId }, opts); fireSchemaChanged(tableId); },
    redo: async () => { await apiPost('/api/raw/schema/redo', { tableId }, opts); fireSchemaChanged(tableId); },
  });
}

// T1045: field DELETE is the one schema mutation that does NOT ride the native
// proxy above. Baserow's action log is cleaned after MINUTES_UNTIL_ACTION_
// CLEANED_UP (120) and is scoped to one tab, whereas the trash entry — and with
// it the physical field_XXXX column and its values — survives HOURS_UNTIL_TRASH_
// PERMANENTLY_DELETED (72h). So undo calls our own restore endpoint: same
// Ctrl+Z for the user, a window measured in days, and no risk of the proxy
// undoing a neighbouring action. The delete is left untagged on purpose so the
// invariant above still holds.
export function registerFieldDeleteUndo(tableId, fieldId, fieldName) {
  if (!tableId || !fieldId) return;
  const opts = { noOfflineReport: true };
  undoStore.recordAction({
    label: `Deleted field "${fieldName || 'field'}"`, kind: 'schema', op: 'field',
    undo: async () => {
      await apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/restore`, {}, opts);
      fireSchemaChanged(tableId);
    },
    redo: async () => {
      await apiDelete(`/api/raw/tables/${tableId}/fields/${fieldId}`);
      fireSchemaChanged(tableId);
    },
  });
}
