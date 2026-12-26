// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/rowLinks.js -- T2626
// The second half of an import whose rows link to EACH OTHER (a parts list: a part
// names the assembly it belongs to). A row cannot be linked before it exists, so
// the rows are written first and the links coerce.js set aside follow here.
import { bulkPatchBrRows } from '../../api/baserow';

// Raw Data names itself with a page id only, and the API client drops a context
// without a widget id -- the server then refuses a write to rows that exist (403,
// "does not say which widget"). The sentinel is re-checked against the owner. The
// links of an import and both halves of its undo (importUndo.js) need it.
export const originWidget = (pageId, widgetId) => widgetId ?? (pageId === '__raw' ? '__raw' : null);

const TOO_LONG = 'the link was not set: the import is too long, the panel knows only its first 5000 new and first 5000 updated records. Import the file in smaller parts';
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
 *  Only rows this run wrote (`written` = their ids) are touched. `cut` = the lists of
 *  ids the server shortened: a link beyond them is named, never dropped in silence. */
export function planRowLinks(rows, idOf, written, cut = {}) {
  const items = []; const problems = [];
  for (const r of rows) {
    const id = idOf.get(r.sheetRow);
    if (!r.later) continue;
    if (id == null || !written.has(id)) {
      if (id == null ? cut.created : cut.updated) for (const l of r.later) problems.push({ sheetRow: r.sheetRow, field: l.field, msg: TOO_LONG });
      continue;
    }
    const item = { id }; const at = [];
    for (const l of r.later) {
      const found = l.rows.map(s => idOf.get(s)).filter(x => x != null);
      if (found.length < l.rows.length) problems.push({ sheetRow: r.sheetRow, field: l.field, msg: cut.created ? TOO_LONG : 'the row it links to was not imported' });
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
export async function linkImportedRows({ tableId, pageId, widgetId, rows, createdIds, createdIndex, updatedIds, matched, jobId, cut }) {
  const linked = new Map();
  if (!rows.some(r => r.later)) return { problems: [], linked };
  const { items, problems } = planRowLinks(rows, idsBySheetRow(rows, createdIds, createdIndex, matched), new Set([...createdIds, ...updatedIds]), cut);
  for (let i = 0; i < items.length; i += PATCH_MAX) {
    const part = items.slice(i, i + PATCH_MAX);
    for (const { item: { id, ...links } } of part) linked.set(id, links);
    let why = null;
    try {
      const res = await bulkPatchBrRows(tableId, part.map(p => p.item), pageId, originWidget(pageId, widgetId), { importJob: jobId });
      if (res?.errors?.length) why = res.errors[0]?.error || 'the link was not saved';
    } catch (e) { why = e?.message || 'the link was not saved'; }
    if (why) for (const p of part) for (const field of p.fields) problems.push({ sheetRow: p.sheetRow, field, msg: why });
  }
  return { problems, linked };
}
