// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/actionKinds.js
// The action kinds a button may carry -- ONE list, shared by the config editor
// (ButtonsTab offers exactly these) and by the runtime strip (RecordButtonStrip
// renders only these). The list used to live only in ButtonsTab, so a stored
// button carrying a kind the app no longer supports still rendered and failed
// only when pressed, as a toast.
//
// T755 S0: 'pdf' was removed here. Exporting is not an action any more -- it is
// the FileDown icon on a page, on a section header (T741) and on the record
// toolbar (T751), configured where the export lives instead of on a button that
// had to guess its own scope. Buttons saved with kind 'pdf' are gone from every
// live and draft config (T741 S7, re-verified 2026-07-31), but they survive
// inside version snapshots and undo history, so restoring an old page version
// can bring one back: isRunnableAction keeps it silent -- the button simply does
// not render -- instead of showing a control that errors on click.
// T775: `recordOnly` marks a kind that acts on THE record the button sits in.
// Such a kind is offered (ButtonsTab) and rendered (RecordButtonStrip) ONLY on a
// record surface, where a rowId exists at press time. On a page canvas there is
// no single row, so the same button would render and fail on every click.
export const ACTION_KINDS = [
  { value: 'url',    label: 'Open URL' },
  { value: 'n8n',    label: 'Run webhook (n8n)' },
  // T775: the stored kind stays 'form' -- only the label changed. "Open form"
  // read like a viewer for an existing record; the action creates a NEW one.
  { value: 'form',   label: 'Create record (form)' },
  { value: 'delete', label: 'Delete record', recordOnly: true },
  // T1528: writes named fields of THE record the button sits in, so it is
  // recordOnly for the same reason delete is -- a page canvas has no single row.
  { value: 'setValues', label: 'Set field values', recordOnly: true, selectedOk: true },   // T2035: also on a table, for the SELECTED rows
];

const KNOWN = new Set(ACTION_KINDS.map(k => k.value));
// T2035: a table-widget button that acts on the selected rows (scope 'selected').
// It never renders in the header strip (recordOnly keeps it out of isRunnableAction
// on a page) -- the selection bar renders it, where the rows exist at press time.
export const isSelectionAction = (action) => action?.kind === 'setValues' && action?.scope === 'selected';
const RECORD_ONLY = new Set(ACTION_KINDS.filter(k => k.recordOnly).map(k => k.value));

// A button is runnable when its action names a kind we still support AND the
// surface can supply what that kind needs. An ABSENT kind stays runnable:
// newButton() seeds kind 'url' and the server falls back to the same reading for
// older buttons that never carried the key.
//
// `opts.isRecord` says whether the caller renders on a record surface. It
// defaults to false, so a recordOnly button that ends up on a page (config
// copy/paste, restored version snapshot) simply does not render -- same silent
// treatment as a retired kind, and for the same reason: a control that exists
// only to fail on click is worse than no control.
export function isRunnableAction(action, opts = {}) {
  const kind = action?.kind;
  if (kind === undefined || kind === null || kind === '') return true;
  if (!KNOWN.has(kind)) return false;
  if (RECORD_ONLY.has(kind) && opts.isRecord !== true) return false;
  return true;
}
