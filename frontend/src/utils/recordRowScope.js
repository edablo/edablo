// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordRowScope.js -- T701.
//
// A record surface that switches rows WITHOUT remounting keeps one `record` state
// for all of them. A save can outlive the row it belongs to: the checklist saves
// its pending change while it unmounts, i.e. after the next record is already on
// screen, and a refused save answers later still. Painting such a value with a
// plain setRecord(r => ({ ...r, ... })) puts one record's value on another, and
// the next edit there writes it to the server.
//
// So every optimistic paint names its row, and lands only while that row is shown.

/** Is `rec` the row `rowId`? A record that carries no id cannot be told apart. */
export function isRowOf(rec, rowId) {
  if (!rec) return false;
  const id = rec.Id ?? rec.id;
  return id == null || String(id) === String(rowId);
}

/** setRecord for ONE row: `fn` is skipped when another record is in the state by
 *  the time React applies the update. */
export const rowSetter = (setRecord, rowId) => (fn) => setRecord((r) => (isRowOf(r, rowId) ? fn(r) : r));
