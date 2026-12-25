// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/alsoSet.js -- T2602: the second half of a set-values press that also changes
// LINKED records (backend/also_set.py). The server named the records and values and
// checked the rights for every one of them; each write here is the ordinary row
// edit, so it is judged again, logged and undone like a cell edit.
import { getBrRecord, patchBrRecord } from '../api/baserow';

/** Writes [{tableId, rowId, values}]. Returns {ok, items}: the undo items of what was
 *  written, and ok=false when a record could not be changed (the rest still counts). */
export async function writeLinked(targets) {
  const items = [];
  let ok = true;
  for (const { tableId, rowId, values } of targets || []) {
    let before = null;
    try { before = await getBrRecord(tableId, rowId, null, null, { silent: true }); } catch { before = null; }
    try {
      await patchBrRecord(tableId, rowId, values);
      if (before) Object.keys(values).forEach((ft) => items.push({ tableId, rowId, ft, oldVal: before[ft] ?? null, newVal: values[ft] }));
    } catch { ok = false; }
  }
  return { ok, items };
}

/** How many linked fields a setting names; 0 = the setting does nothing. */
export const alsoSetCount = (also) => Object.values(also || {}).reduce((n, v) => n + Object.keys(v || {}).length, 0);
