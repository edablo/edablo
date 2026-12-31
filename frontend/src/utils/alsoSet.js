// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/alsoSet.js -- T2602: the second half of a set-values press that also changes
// LINKED records (backend/also_set.py). The server named the records and values and
// checked the rights for every one of them; each write here is the ordinary row
// edit, so it is judged again, logged and undone like a cell edit.
import { getBrRecord } from '../api/baserow';
import { patchRowsEach } from '../api/rowEdits';
import { eachFew } from './eachFew';

/** Several records of ONE table, each with its own values: [{rowId, values}] (T2728: one
 *  request). Returns {items, errors, noUndo}: the undo items of what was written,
 *  [{rowId, error}] of the records that were not, and the ids of the written records whose
 *  old values could not be read, so Undo does not cover them: say it (undoGap). */
export async function writeRecords(tableId, rows, { pageId = null, widgetId = null } = {}) {
  const before = await eachFew(rows, r => getBrRecord(tableId, r.rowId, pageId, widgetId, { silent: true }).catch(() => null));
  let said;
  try { said = await patchRowsEach(tableId, rows.map(r => ({ id: r.rowId, values: r.values })), pageId, widgetId); }
  catch (e) { said = rows.map(() => e); }
  const items = [], errors = [], noUndo = [];
  rows.forEach(({ rowId, values }, i) => {
    if (said[i]) errors.push({ rowId, error: said[i] });
    else if (before[i]) Object.keys(values).forEach((ft) => items.push({ tableId, rowId, ft, oldVal: before[i][ft] ?? null, newVal: values[ft] }));
    else noUndo.push(rowId);
  });
  return { items, errors, noUndo };
}

/** Writes [{tableId, rowId, values}]. Returns {ok, items, noUndo}: the undo items of
 *  what was written, the written records without one, and ok=false when a record could
 *  not be changed (the rest still counts). */
export async function writeLinked(targets) {
  const tables = new Map();
  for (const t of targets || []) tables.set(String(t.tableId), [...(tables.get(String(t.tableId)) || []), t]);
  const items = [], noUndo = [];
  let ok = true;
  for (const rows of tables.values()) {
    const res = await writeRecords(rows[0].tableId, rows);
    items.push(...res.items);
    noUndo.push(...res.noUndo);
    if (res.errors.length) ok = false;
  }
  return { ok, items, noUndo };
}

/** The sentence for the records Undo does not cover; '' when it covers all. */
export const undoGap = (t, ids) => (ids?.length
  ? t('actions.noUndo', { rows: ids.slice(0, 10).map(id => `#${id}`).join(', ') + (ids.length > 10 ? ', …' : '') }) : '');

/** How many linked fields a setting names; 0 = the setting does nothing. */
export const alsoSetCount = (also) => Object.values(also || {}).reduce((n, v) => n + Object.keys(v || {}).length, 0);
