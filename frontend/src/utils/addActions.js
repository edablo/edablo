// SPDX-License-Identifier: AGPL-3.0-or-later
// T302: "adding" is TWO INDEPENDENT actions on every data widget, each with its
// own toggle and its own per-role perms:
//   Add row       (allowAddRow)       -- appends a blank row instantly, no form
//   Create record (allowCreateRecord) -- opens a form; the row is created on save
// `addFormId` only picks WHICH form Create record opens: '' = the table's
// default form, synthesized from the table's fields when none is designed
// (RecordFormModal, T286); otherwise a pinned formId.
//
// Legacy configs carried ONE `allowAdd` toggle plus a mode selector, where
// addFormId === 'none' (calendar) or addViaForm === false (list) meant "blank
// row". Those are mapped on read rather than migrated on disk, so existing
// panels keep working untouched; the first edit in the config UI writes the new
// keys and drops the legacy ones (see writeAddActions).

export function resolveAddActions(c = {}) {
  const formId = c.addFormId && c.addFormId !== 'none' ? c.addFormId : '';
  if (c.allowAddRow !== undefined || c.allowCreateRecord !== undefined) {
    return { addRow: c.allowAddRow === true, createRecord: c.allowCreateRecord === true, formId };
  }
  const on = c.allowAdd === true;
  const blank = c.addFormId === 'none' || c.addViaForm === false;
  return { addRow: on && blank, createRecord: on && !blank, formId };
}

// Config-side counterpart: build the patch for a toggle flip. Writes both new
// keys, clears the legacy ones (including the 'none' sentinel, which the new
// model expresses as allowCreateRecord=false), and seeds each new per-op perms
// slot from the old shared allowAddPerms so a migrated widget keeps the role
// restriction its single toggle used to carry.
export function writeAddActions(c = {}, patch = {}) {
  const cur = resolveAddActions(c);
  const next = { addRow: cur.addRow, createRecord: cur.createRecord, ...patch };
  const out = {
    allowAddRow: next.addRow,
    allowCreateRecord: next.createRecord,
    allowAdd: undefined,
    addViaForm: undefined,
  };
  if (c.addFormId === 'none') out.addFormId = '';
  if (c.allowAddPerms && !c.allowAddRowPerms) out.allowAddRowPerms = c.allowAddPerms;
  if (c.allowAddPerms && !c.allowCreateRecordPerms) out.allowCreateRecordPerms = c.allowAddPerms;
  return out;
}
