// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/parentLinks.js -- T2602: "Parent record" on a link to ANOTHER table.
//
// A hand-over is opened from a booking. Its Booking field takes the booking; its
// Machine field links to the machines, and the booking already knows its machine.
// With the default "Parent record" such a field takes what the parent record itself
// links to in that table. Only when the parent has exactly ONE link there: with two,
// for example Customer and Invoice to, a guess would be wrong half of the time.
import { getBrFields, getBrRecord } from '../api/baserow';

/** The parent's one link field to `targetTableId`, or null. */
export function linkToTable(fields, targetTableId) {
  const hits = (fields || []).filter(f => f?.link_row_table_id != null && Number(f.link_row_table_id) === Number(targetTableId));
  return hits.length === 1 ? hits[0] : null;
}

/** {title: [{id, label}]} for `targets` ([{title, target}]), read with the person's own
 *  rights. What cannot be read is left out: the field stays empty and is picked by hand. */
export async function linksOfParent(parentCtx, targets) {
  const [fields, row] = await Promise.all([
    getBrFields(Number(parentCtx.tableId)), getBrRecord(Number(parentCtx.tableId), Number(parentCtx.rowId), null, null, { silent: true })]);
  const list = Array.isArray(fields) ? fields : (fields?.fields || fields?.list || []);
  const out = {};
  for (const { title, target } of targets) {
    const cell = row?.[linkToTable(list, target)?.title];
    const links = (Array.isArray(cell) ? cell : []).filter(x => Number(x?.id) > 0).map(x => ({ id: Number(x.id), label: x.value ?? x.label ?? '' }));
    if (links.length) out[title] = links;
  }
  return out;
}
