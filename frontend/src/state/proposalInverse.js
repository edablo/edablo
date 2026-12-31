// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalInverse.js -- T2153: the INVERSE half of proposalApply.js, carved out
// (the file sat at 900/900 lines). Inverses as DATA: restore*/runInverse*, the
// rollback `unwind`, and the two timeout ceilings every write uses.
//
// Layering (one direction only, check_import_cycles): proposalProbe (reads) <-
// proposalInverse (this file) <- proposalExecutors <- proposalApply. `unwind`
// lives HERE, not in proposalApply, because runInverseOps needs it and an
// executor needs runInverse: the other placement is a cycle.

import { patchBrRecord, deleteBrRow, moveBrRow } from '../api/baserow';
import { apiGet, apiPost, apiPatch, apiPut, apiDelete } from '../api/client';
import { getProposalBackup, getProposalUndoPlan } from '../api/aiBuilder';
import { writeMetaPatch, fieldMetaChangedSince } from './proposalFieldMeta';
import { writeTableRoles, tableAccessChangedSince } from './proposalAccess';
import { runCommentInverse } from './proposalComments';
import { runPatchMany } from './proposalRowMany';   // T2579
import { patchBackRun, runLength } from './proposalRowRun';   // T2728
import { outcomeUnknown, couldPass, restoreDefinition, restoreValue, trashGone, fieldsAddedSince, fieldHoldsData,
         rowCount, checkInverse, optionsInUseDropped, createdRowTouched, rowIsThere, moveBackPlan } from './proposalProbe';

// T2138: a field write is a SCHEMA write -- Baserow rewrites dependants, and on a
// link to a big table (Zamowienia wychodzace -> BOM) even a description-only PATCH
// ran past the 15 s fetch default. The client aborted, called it "timed out" and
// rolled the proposal back while the server went on and finished. The field
// editor learned this long ago (useFieldSave.js, 150 s, no offline overlay; the
// backend allows 120 s); the executor now uses the same ceiling.
export const schemaOpts = (headers) => ({ headers, timeoutMs: 150_000, noOfflineReport: true });
// T2146: a row PATCH rode the 15 s default too (patchBrRecord passes timeoutMs
// through, and nobody passed one). Same ceiling as addBrRow / deleteBrRow: a
// write on a table with formulas and lookups is slow, not dead.
export const rowOpts = (headers) => ({ headers, timeoutMs: 60_000 });

async function restoreFieldType(inv, h) {
  const url = `/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}`;
  const cur = await apiGet(url);
  if (inv.afterType && cur?.type && String(cur.type) !== String(inv.afterType)) {
    const e = new Error(`field "${inv.before?.name || inv.fieldId}" was changed again after the proposal (now ${cur.type}); it was left in place`);
    e.status = 409;
    throw e;
  }
  if (!inv.proposalId) throw new Error(`field.type_change: no backup is recorded for this proposal; the type cannot be restored with its values`);
  const backup = await getProposalBackup(inv.proposalId);
  // T2450: decided BEFORE the type goes back (after that the comparison with what
  // the change left is impossible): a backup value goes only into a cell that
  // still holds what the change left; an edited cell is kept and counted.
  const plan = await getProposalUndoPlan(inv.proposalId);
  const fp = (plan?.fields || []).find(f => String(f.fieldId) === String(inv.fieldId)) || null;
  const putBack = new Set((fp?.putBack || []).map(String));
  const def = restoreDefinition(inv.before);
  const restored = await apiPatch(url, def, schemaOpts(h?.headers));   // T2146: a type change back is a type change
  const type = restored?.type || inv.before?.type;
  const values = backup?.values || {};
  const title = restored?.name || inv.before?.name;
  const items = [];
  for (const [rowId, cell] of Object.entries(values)) {
    if (!putBack.has(String(rowId))) continue;
    const v = restoreValue(type, cell, restored);
    if (v === undefined) continue;
    items.push({ id: Number(rowId), [title]: v });
  }
  // pageId=__raw: the Raw Data context -- a row write outside any widget is judged
  // as the owner's own (baserow_rows_common; owner re-checked on the server), the
  // same footing a person has when they fix cells in Raw Data. A designer who is
  // not the owner gets 403 here: the TYPE is back, the values are not, and the
  // sentence says so and points at the backup -- never a silent half-undo.
  for (let i = 0; i < items.length; i += 200) {
    try {
      // T2146: 200 rows of a column being refilled -- 150 s, not the 15 s default.
      await apiPost(`/api/baserow/tables/${inv.tableId}/rows/bulk-patch?pageId=__raw`, { items: items.slice(i, i + 200) }, schemaOpts(h?.headers));
    } catch (e) {
      throw new Error(`field "${title}": type restored, but ${items.length - i} value(s) could not be written back `
                    + `(${e?.status === 403 ? 'writing rows outside a widget is the owner\'s; ask the owner to undo, or' : (e?.message || 'error') + ';'} `
                    + 'use Download backup on the review page)');
    }
  }
  return { restored: items.length, truncated: !!backup?.truncated, total: backup?.rowCount ?? null,
           keptEdited: fp?.keptEdited ?? 0, keptReason: fp?.keptReason || null,
           note: undoValuesNote(title, fp, items.length) };
}

/** T2450: the sentence that says what the type Undo did with the values. */
export function undoValuesNote(name, fp, written) {
  const f = `"${name}"`;
  if (!fp || fp.keptReason === 'not_recorded') {
    return `${f}: type restored; no values were written back -- this proposal was applied before the values it left were recorded, so an edited cell could not be told apart (Download backup has them).`;
  }
  if (fp.keptReason === 'changed_again') return `${f}: the field was changed again since; no values were written back.`;
  if (fp.keptReason === 'not_cells') return `${f}: its values are not plain cells (link or formula); no values were written back.`;
  const kept = Number(fp.keptEdited) || 0;
  return `${f}: ${written} cell(s) got their earlier value back`
       + (kept ? `; ${kept} cell(s) edited since the change were kept as they are.` : '.');
}

// ---- T2073: inverses as DATA ---------------------------------------------
// Every build executor above describes its inverse as a plain object and its
// `undo` closure only calls runInverse on it. That is deliberate: the SAME
// description is stored in panel.ai_proposals.inverse_ops when the proposal is
// applied, and the review page's Undo (a day later, from another tab) and the
// connector's edablo_undo (T2072, in Python) execute it again. One description
// of "what undo does" -- if the closure and the stored form were written apart,
// Ctrl+Z and the history button would disagree on exactly the cases that
// matter: a field that has since filled up, a page somebody edited by hand.
//
// The format is shared with the connector (agreed 2026-10-30 with T2072):
//   row.delete {tableId,rowId,pageId?,widgetId?} · row.patch {tableId,rowId,restore,pageId?,widgetId?}
//   row.restore {tableId,rowId,record} (T2577)
//   row.move_back {tableId,rowId,pageId?,widgetId?,record,proposalId} (T2580)
//   row.patch_many {tableId,pageId?,widgetId?,rows,applied,proposalId} (T2579)
//   comment.delete {tableId,rowId,commentId} · comment.set_resolved {+resolved} (T2578)
//   table.delete_if_seed {tableId,seeded,name,fields} · field.delete_if_empty {tableId,fieldId,name,type}
//   field.patch {tableId,fieldId,restore} · page.delete_orphan {pageId,rev}
//   page.restore {pageId,before,rev} · sidebar.restore {before,rev}
//   collection.restore {resource:'record-layouts'|'record-forms',tableId,before,rev}
// `rev` is the revision the proposal's own write produced. Sending the restore on
// it is what turns "somebody edited this after the AI did" into a 409 the user
// reads, instead of an undo that silently throws that edit away.

function revQuery(rev) {
  return rev != null && rev !== '' ? `&baseRev=${encodeURIComponent(rev)}` : '';
}

export async function runInverse(inv, headers, { lenient = false } = {}) {
  const h = { headers };
  const hs = schemaOpts(headers);   // T2146: every inverse that writes STRUCTURE
  switch (inv?.kind) {
    case 'row.delete':
      if (inv.rowId == null) throw new Error('row.create: no id came back, cannot undo the create');
      {   // T2452: a row somebody touched since stays. Ctrl+Z refuses; a whole-proposal Undo keeps it and says so.
        const why = await createdRowTouched(inv);
        if (why && lenient) return { keptRow: true, note: why };
        if (why) throw Object.assign(new Error(`${why}; nothing was undone`), { status: 409 });
      }
      return deleteBrRow(inv.tableId, inv.rowId, inv.pageId ?? null, inv.widgetId ?? null, null, h);
    case 'row.patch': {
      // T2450: Ctrl+Z runs without the review page's precheck -- a record edited
      // since the proposal is refused here too (T2141 `applied` comparison).
      const why = await checkInverse(inv);
      if (why) throw why;
      return patchBrRecord(inv.tableId, inv.rowId, inv.restore || {}, inv.pageId ?? null, inv.widgetId ?? null, null, rowOpts(headers));
    }
    case 'row.move_back': {   // T2580
      const plan = await moveBackPlan(inv);
      if (plan.why) throw plan.why;
      if (plan.already) return { restored: false };   // an earlier try of this Undo landed
      try {
        return await moveBrRow(inv.tableId, inv.rowId, plan.beforeId, inv.pageId ?? null, inv.widgetId ?? null, h);
      } catch (e) {
        if (!outcomeUnknown(e) || !(await moveBackPlan(inv).catch(() => null))?.already) throw e;
        return { restored: true };
      }
    }
    case 'row.restore': {   // T2577
      const name = `"${inv.record || inv.rowId}"`;
      // Somebody restored it already (or an earlier try of this Undo did): asking the trash
      // again could make a second record out of the audit log.
      if (await rowIsThere(inv.tableId, inv.rowId)) return { restored: false };
      try {
        const r = await apiPost('/api/trash/restore', { table_id: inv.tableId, row_id: inv.rowId }, rowOpts(headers));
        return r?.method === 'audit_log_reinsert'
          ? { note: `${name} was no longer in the trash. It came back as a new record, without its links.` } : { restored: true };
      } catch (e) {
        if (outcomeUnknown(e) || couldPass(e)) throw e;
        throw Object.assign(new Error(`record ${name} was not restored: ${e?.message || 'it is no longer in the trash'}`), { status: e?.status });
      }
    }
    case 'row.patch_many':   // T2579
      return runPatchMany(inv, headers);
    case 'comment.delete':   // T2578
    case 'comment.set_resolved':
      return runCommentInverse(inv, headers);
    case 'table.delete_if_seed': {
      const now = await rowCount(inv.tableId);
      const seeded = Number(inv.seeded) || 0;
      if (now > seeded) {
        throw new Error(`table.create: "${inv.name || inv.tableId}" has ${now - seeded} row(s) added since it was created; `
                      + 'it was left in place (delete it from Raw Data if that is intended)');
      }
      const added = await fieldsAddedSince(inv);
      if (added.length) {
        throw new Error(`table.create: "${inv.name || inv.tableId}" has ${added.length} field(s) added since it was created `
                      + `(${added.map(f => f.name || f.id).join(', ')}); it was left in place`);
      }
      // force=true skips the "snapshot within 48 h" gate on DELETE: that gate
      // protects DATA, and a table holding only Baserow's seed has none. The
      // row-count check above is what earns the skip.
      return apiDelete(`/api/raw/tables/${inv.tableId}?force=true`, undefined, hs);
    }
    case 'field.delete_if_empty': {
      // "No row has a value in it" is read, not assumed -- from /usage (T2101).
      // Until T2101 this read distinct-values, a CONVERSION probe that answers
      // strategy=null for a select/boolean/link/file field by design, so a
      // freshly created select field could never be undone.
      const why = await fieldHoldsData(inv);
      if (why) throw why;
      return apiDelete(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}`, undefined, hs);
    }
    case 'field_meta.restore': {
      const why = await fieldMetaChangedSince(inv);   // T2452
      if (why) throw why;
      return writeMetaPatch(inv.tableId, inv.fieldId, inv.restore || {}, h);
    }
    case 'table_access.restore': {   // T2562
      const why = await tableAccessChangedSince(inv);
      if (why) throw why;
      if (!Array.isArray(inv.restore?.roles)) throw new Error('table_access.save: the access before this change is not recorded');
      return writeTableRoles(inv.tableId, inv.restore.roles, h);
    }
    case 'field.patch': {
      // T2450: also on Ctrl+Z (no precheck): never drop an option cells use now.
      const why = await optionsInUseDropped(inv);
      if (why) throw why;
      return apiPatch(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}`, inv.restore || {}, hs);
    }
    case 'page.delete_orphan': {
      if (inv.rev != null) {
        const cur = await apiGet(`/api/page-config/${encodeURIComponent(inv.pageId)}?draft=1`);
        if (cur && cur._missing !== true && cur._rev != null && String(cur._rev) !== String(inv.rev)) {
          throw new Error(`page.create: page "${inv.pageId}" was edited after the proposal; it was left in place`);
        }
      }
      return apiDelete(`/api/sidebar/unlinked-pages/${encodeURIComponent(inv.pageId)}`, undefined, h);
    }
    case 'page.restore':
      if (!inv.before || inv.before._missing === true) {
        throw new Error(`page.save: page "${inv.pageId}" had no saved draft before this change; left as written`);
      }
      return apiPost(`/api/page-config/${encodeURIComponent(inv.pageId)}`, { ...inv.before, _rev: inv.rev ?? undefined }, h);
    case 'sidebar.restore':
      // No saved menu before this write: writing "nothing" back would wipe the
      // sections the proposal added AND whatever the tenant had implicitly.
      // Say so; the designer can rebuild the menu, and nothing is lost that
      // existed before.
      if (!inv.before) throw new Error('sidebar.save: the menu had no saved config before this change; left as written');
      return apiPost('/api/sidebar/config/full', { ...inv.before, _rev: inv.rev ?? undefined }, h);
    case 'collection.restore':
      // Literal paths, one per resource -- test_route_parity reads frontend
      // literals against the routing table (see execCollectionPut).
      if (inv.resource === 'record-layouts') {
        return apiPut(`/api/record-layouts/${inv.tableId}?allowEmpty=1${revQuery(inv.rev)}`, inv.before, h);
      }
      if (inv.resource === 'record-forms') {
        return apiPut(`/api/record-forms/${inv.tableId}?allowEmpty=1${revQuery(inv.rev)}`, inv.before, h);
      }
      throw new Error(`collection.restore: unknown resource ${inv.resource}`);
    case 'page.restore_menu': {   // T2228: only while the Publish has not deleted the page yet
      const cur = await apiGet(`/api/page-config/${encodeURIComponent(inv.pageId)}?draft=1`);
      if (!cur || cur._missing === true) {
        throw new Error(`page.delete: page "${inv.pageId}" was already deleted by a Publish; restore it from .history (Recovery), the menu was left as is`);
      }
      return apiPost('/api/sidebar/config/full', { ...inv.before, _rev: inv.rev ?? undefined }, h);
    }
    // T2113
    case 'field.restore_type':
      return restoreFieldType(inv, h);
    case 'field.restore_trashed':
      try {
        return await apiPost(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}/restore`, {}, hs);
      } catch (e) {
        if (e?.status === 410) throw trashGone('field', inv);
        throw e;
      }
    case 'table.restore_trashed':
      try {
        return await apiPost(`/api/raw/tables/${inv.tableId}/restore`, {}, hs);
      } catch (e) {
        if (e?.status === 404) throw trashGone('table', inv);
        throw e;
      }
    default:
      throw new Error(`no inverse executor for ${inv?.kind}`);
  }
}

// T2519: per table, how many records THIS proposal created that are still as it left
// them (`rows`) and whether any was touched since (`touched`). Only for tables or
// fields the same proposal created -- elsewhere a created record is judged on its own.
async function ownRows(list) {
  const all = Array.isArray(list) ? list : [];
  const made = new Set(all.filter(i => i?.kind === 'table.delete_if_seed' || i?.kind === 'field.delete_if_empty')
    .map(i => String(i.tableId)));
  const rows = {}, touched = {};
  const fields = new Set();
  for (const inv of all) {
    if (inv?.kind !== 'field.delete_if_empty') continue;
    if (inv.fieldId != null) fields.add(Number(inv.fieldId));
    if (inv.relatedFieldId != null) fields.add(Number(inv.relatedFieldId));
  }
  for (const inv of all) {
    if (inv?.kind !== 'row.delete' || inv.rowId == null || !made.has(String(inv.tableId))) continue;
    const k = String(inv.tableId);
    let why;
    try { why = await createdRowTouched(inv); } catch { why = 'could not be read'; }
    if (why) touched[k] = true; else rows[k] = (rows[k] || 0) + 1;
  }
  return { rows, touched, fields };
}

/**
 * Run stored inverse_ops (execution order, as applyProposal returns them)
 * newest-first. Same report shape as a failed apply's rollback, so the review
 * page words both with describeResult: { rolledBack, stranded }.
 * A 409 is reported as such -- the caller tells the user the page was edited.
 */
export async function runInverseOps(list, headers, { precheck = false } = {}) {
  if (precheck) {
    const refused = [];
    const own = await ownRows(list);
    for (const inv of (Array.isArray(list) ? list : [])) {
      const why = await checkInverse(inv, own);
      if (why) refused.push({ op: { kind: inv?.kind }, error: why });
    }
    // Same report shape, rolledBack 0: the caller words "nothing was changed".
    if (refused.length) return { rolledBack: 0, stranded: refused, refused: true };
  }
  const done = (Array.isArray(list) ? list : []).map(inv => ({
    op: { kind: inv?.kind }, undo: () => runInverse(inv, headers, { lenient: true }),
    back: inv?.kind === 'row.patch' ? { inv, many: invs => patchBackRun(invs, headers) } : null,   // T2728
  }));
  return unwind(done);
}

/**
 * Unwind `done` newest-first (named unwind, not rollback: `rollback` is the
 * caller's OPTION, and one word for both the switch and the action is how a
 * future edit turns one off by touching the other). Never throws: a rollback that dies half-way must
 * still report what it managed and what it did not, because the caller has to
 * tell the user which changes are still in the data.
 */
export async function unwind(done) {
  let rolledBack = 0;
  const stranded = [];
  const keptRows = [];   // T2452: created rows an Undo left alone
  const notes = [];   // T2450: what an inverse says it did with values (type Undo)
  const last = done.slice().reverse();
  for (let k = 0; k < last.length; k++) {
    const i = done.length - 1 - k;
    const n = runLength(last, k, d => d.back?.inv ?? null);
    if (n > 1) {   // T2728: neighbouring record changes go back in one request
      const run = last.slice(k, k + n);
      const said = await run[0].back.many(run.map(d => d.back.inv));
      run.forEach((d, j) => {
        if (said[j]) stranded.push({ op: d.op, error: said[j], inverse: d.inverse ?? null, unknown: outcomeUnknown(said[j]) });
        else rolledBack++;
      });
      k += n - 1;
      continue;
    }
    try {
      const r = await done[i].undo();
      if (r && r.keptRow) keptRows.push(r.note);
      else if (r && typeof r === 'object' && typeof r.note === 'string' && r.note) notes.push(r.note);
      rolledBack++;
    } catch (e) {
      // unknown (T2146): the UNDO timed out -- it may have gone through.
      stranded.push({ op: done[i].op, error: e, inverse: done[i].inverse ?? null, unknown: outcomeUnknown(e) });
    }
  }
  if (keptRows.length === 1) notes.push(keptRows[0] + '.');
  else if (keptRows.length) notes.push(`${keptRows.length} records the AI created were touched since (edited, linked, file attached or commented), so they were kept: ${keptRows.slice(0, 5).map(t => t.replace(/ (was|has|could) .*$/, '')).join('; ')}${keptRows.length > 5 ? '; …' : ''}.`);
  return { rolledBack, stranded, notes };
}
