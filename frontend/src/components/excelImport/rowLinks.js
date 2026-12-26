// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/rowLinks.js -- T2626
// The second half of an import whose rows link to EACH OTHER (a parts list: a part
// names the assembly it belongs to). A row cannot be linked before it exists, so
// the rows are written first and the links coerce.js set aside follow here.
import { bulkPatchBrRows } from '../../api/baserow';

const PATCH_MAX = 200;   // Baserow's batch cap; each request is atomic

/** A server's row failures, told by the row of the sheet. */
export const failedRows = (list, rows) => (list || []).map(f => ({
  sheetRow: rows[f.index]?.sheetRow ?? '?', msg: f.msg || 'rejected by server', unknown: f.unknown, notSent: f.not_sent,
}));

/** Sheet row -> record id after the run. `answer` is the server's: created_index
 *  names the sent row of each created id. Without it the ids can only be told
 *  apart when every sent row was created. `matched` = lookupRows().ids. */
export function idsBySheetRow(rows, createdIds, createdIndex, matched = null) {
  const out = new Map();
  rows.forEach((r, i) => { if (matched?.[i] != null) out.set(r.sheetRow, matched[i]); });
  const at = Array.isArray(createdIndex) ? createdIndex : (createdIds.length === rows.length ? rows.map((_r, i) => i) : []);
  createdIds.forEach((id, k) => { const r = rows[at[k]]; if (r && id != null) out.set(r.sheetRow, id); });
  return out;
}

/** The writes for the links set aside, and what cannot be written. Pure.
 *  Only rows this run wrote (`written` = their ids) are touched. */
export function planRowLinks(rows, idOf, written) {
  const items = []; const problems = [];
  for (const r of rows) {
    const id = idOf.get(r.sheetRow);
    if (!r.later || id == null || !written.has(id)) continue;
    const item = { id }; const at = [];
    for (const l of r.later) {
      const found = l.rows.map(s => idOf.get(s)).filter(x => x != null);
      if (found.length < l.rows.length) problems.push({ sheetRow: r.sheetRow, field: l.field, msg: 'the row it links to was not imported' });
      if (found.length) { item[l.field] = [...new Set([...l.ids, ...found])]; at.push(l.field); }
    }
    if (at.length) items.push({ item, sheetRow: r.sheetRow, fields: at });
  }
  return { items, problems };
}

/** Write them. Never throws: a link that failed is reported by row and field,
 *  the rows themselves are already in the table. `jobId` = the run: the server lets
 *  its own rows be linked without the Bulk edit right. Returns { problems, linked },
 *  linked = Map(record id -> { field: ids }) of every link SENT -- also one that was
 *  not confirmed, so undo puts the old value back in any case. */
export async function linkImportedRows({ tableId, pageId, widgetId, rows, createdIds, createdIndex, updatedIds, matched, jobId }) {
  const linked = new Map();
  if (!rows.some(r => r.later)) return { problems: [], linked };
  const { items, problems } = planRowLinks(rows, idsBySheetRow(rows, createdIds, createdIndex, matched), new Set([...createdIds, ...updatedIds]));
  for (let i = 0; i < items.length; i += PATCH_MAX) {
    const part = items.slice(i, i + PATCH_MAX);
    for (const { item: { id, ...links } } of part) linked.set(id, links);
    let why = null;
    try {
      const res = await bulkPatchBrRows(tableId, part.map(p => p.item), pageId, widgetId, { importJob: jobId });
      if (res?.errors?.length) why = res.errors[0]?.error || 'the link was not saved';
    } catch (e) { why = e?.message || 'the link was not saved'; }
    if (why) for (const p of part) for (const field of p.fields) problems.push({ sheetRow: p.sheetRow, field, msg: why });
  }
  return { problems, linked };
}
