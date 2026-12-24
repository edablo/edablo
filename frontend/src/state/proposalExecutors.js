// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalExecutors.js -- T2153: the exec* functions of proposalApply.js, carved
// out (the file sat at 900/900 lines). Contract: async (op, ctx) => { result, undo, redo? };
// every `undo` is runInverse on the inverse the executor just described.
// WHY THIS FILE IS ON THE eslint no-restricted-imports ALLOWLIST: it imports the write
// helpers (patchBrRecord/addBrRow/deleteBrRow) -- see proposalApply.js, same reason.

import { patchBrRecord, addBrRow, duplicateBrRow, moveBrRow, deleteBrRow } from '../api/baserow';
import { apiGet, apiPost, apiPatch, apiPut, apiDelete } from '../api/client';
import { buildUrl } from './proposalOps';
import { execFieldMetaSave } from './proposalFieldMeta';   // T2116
import { execTableAccessSave } from './proposalAccess';   // T2562
import { execCommentCreate, execCommentResolve } from './proposalComments';   // T2578
import { execRowUpdateMany } from './proposalRowMany';   // T2579
import { reading, rowHolds, rowCount, fieldIds, outcomeUnknown, moveBackPlan, rowIsThere, createdRowSnapshot } from './proposalProbe';
import { schemaOpts, rowOpts, runInverse } from './proposalInverse';

// ---- executors -------------------------------------------------------------
// Contract: async (op, ctx) => { result, undo, redo? }
// `undo` MUST restore exactly what this op changed and nothing else -- or
// THROW with a sentence saying why it will not (that sentence reaches the user).
// `ctx.headers` are the provenance headers of the proposal being applied.

async function execRowUpdate(op, ctx = {}) {
  const { tableId, rowId, pageId = null, widgetId = null } = op.target;
  const h = rowOpts(ctx.headers);   // T2146
  // The caller supplies the before-values it already read for the review --
  // AiExtractModal shows old-vs-new side by side, so it HAS them. Reading the
  // row again here would race a concurrent edit and undo to a value the user
  // never saw.
  const before = op.target.before || {};
  // pageId/widgetId travel with BOTH the write and its inverse, deliberately.
  // T1578 (class KL-650): an undo entry that cannot say which widget it came
  // from replays as a context-less patch, and the day the first per-widget rule
  // for PATCH lands it is refused -- a 403 on Ctrl+Z, with nobody connecting it
  // to the change that caused it. Dropping them here would have been invisible
  // today and expensive later.
  try {
    await patchBrRecord(tableId, rowId, op.payload, pageId, widgetId, null, h);
  } catch (e) {
    // T2146: we stopped waiting -- the server may not have. Read the record: when
    // it already holds every value this op sent, the write LANDED and only its
    // answer was lost, so the op is done and its inverse is owed like any other.
    // Anything less stays unknown and stops the run (applyProposal).
    if (!outcomeUnknown(e) || !(await rowHolds(op))) throw e;
  }
  // T2141: `applied` = what THIS write put there. Undo's precheck compares it with
  // the record now, so a value somebody changed by hand after Apply is not
  // overwritten with the pre-proposal one (same 409 rule as page/menu `rev`).
  const inverse = { kind: 'row.patch', tableId, rowId, restore: before, applied: op.payload, pageId, widgetId };
  return {
    result: { tableId, rowId },
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => patchBrRecord(tableId, rowId, op.payload, pageId, widgetId, null, h),
  };
}

async function execRowCreate(op, ctx = {}) {
  // T2135: the widget that lets this role add (POST /rows and DELETE judge by it).
  const { tableId, pageId = null, widgetId = null, beforeId = null } = op.target;   // beforeId: T2580
  const h = { headers: ctx.headers };
  // addBrRow, not a raw POST: it carries the timeout and offline-report posture
  // the row-create path was given deliberately (a slow INSERT with formulas must
  // not raise the Reconnecting overlay), and reusing it means this executor
  // inherits that instead of re-deciding it.
  const row = await addBrRow(tableId, op.payload || {}, beforeId, pageId, widgetId, h);
  const newId = row?.Id ?? row?.id ?? null;
  // T2135: addBrRow used to parse an HTTP error instead of throwing, so a 422 came
  // back as a "row" with no id and was reported APPLIED. Since T2140 it throws on
  // !ok (a refusal -- or, flagged, a timeout: outcome unknown, T2146); this stays
  // as the net under it: an answer with no id is not a created row.
  if (newId == null) {
    const d = row?.detail;
    const why = d && typeof d === 'object' ? Object.entries(d).map(([k, v]) => `${k}: ${[v].flat().join(' ')}`).join('; ') : d;
    throw new Error(`The record was not created (${why || 'no record id came back'})`);
  }
  // A created row is undone by deleting it. If the create came back without an
  // id there is nothing safe to delete, so the inverse SAYS so (runInverse
  // throws on rowId null) -- deleting a guessed id would remove somebody else's row.
  // T2452: `applied` = the record as it stood right after the create. Undo deletes the row
  // only while it still looks like this (no edit, link, file) and has no comment.
  const inverse = { kind: 'row.delete', tableId, rowId: newId, pageId, widgetId,
                    applied: await createdRowSnapshot(tableId, newId, pageId, widgetId) };
  return {
    result: row,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => addBrRow(tableId, op.payload || {}, beforeId, pageId, widgetId, h),
  };
}

// T2577: the panel's own copy of one record (files are copied too, T2512 rules). Undone
// like a created record: only while it is still as the copy left it.
async function execRowDuplicate(op, ctx = {}) {
  const { tableId, rowId, pageId = null, widgetId = null } = op.target;
  const h = { headers: ctx.headers };
  const make = () => duplicateBrRow(tableId, rowId, pageId, widgetId, h);
  const row = await make();
  const newId = row?.Id ?? row?.id ?? null;
  if (newId == null) throw new Error('The record was not copied (no record id came back)');
  const inverse = { kind: 'row.delete', tableId, rowId: newId, pageId, widgetId,
                    applied: await createdRowSnapshot(tableId, newId, pageId, widgetId) };
  return { result: row, inverse, undo: () => runInverse(inverse, ctx.headers), redo: make };
}

// T2580: one record to another place in the table's own order, through the route of the drag.
async function execRowMove(op, ctx = {}) {
  const { tableId, rowId, to, pageId = null, widgetId = null } = op.target;
  const go = () => moveBrRow(tableId, rowId, to.next ?? null, pageId, widgetId, { headers: ctx.headers });
  const inverse = { kind: 'row.move_back', tableId, rowId, pageId, widgetId, proposalId: ctx.proposalId ?? null };
  try {
    await go();
  } catch (e) {
    // No answer came, but the record stands there: the move landed.
    if (!outcomeUnknown(e) || !(await moveBackPlan(inverse).catch(() => null))?.held) throw e;
  }
  return { result: { tableId, rowId }, inverse, undo: () => runInverse(inverse, ctx.headers), redo: go };
}

// T2577: one record to the trash, through the route of the panel's own Delete.
async function execRowTrash(op, ctx = {}) {
  const { tableId, rowId, record = null, pageId = null, widgetId = null } = op.target;
  const go = () => deleteBrRow(tableId, rowId, pageId, widgetId, null, { headers: ctx.headers });
  try {
    await go();
  } catch (e) {
    // No answer came, but the record is gone: the delete landed (as in execRowUpdate).
    if (!outcomeUnknown(e) || (await rowIsThere(tableId, rowId).catch(() => true))) throw e;
  }
  const inverse = { kind: 'row.restore', tableId, rowId, record };
  return { result: { tableId, rowId }, inverse, undo: () => runInverse(inverse, ctx.headers), redo: go };
}

// Generic executor for the kinds whose route takes the payload as-is and whose
// inverse is "write back what was there" -- the caller passes `before` in the
// target, same rule as row.update.
function execViaPost(op, ctx = {}) {
  const url = buildUrl(op);
  const h = { headers: ctx.headers };
  const before = op.target.before;
  return apiPost(url, op.payload, h).then(result => ({
    result,
    // No data form: these routes have no inverse format the connector shares,
    // so a proposal holding one can be undone in this tab only (undoStore).
    inverse: null,
    undo: before === undefined
      ? () => { throw new Error(`${op.kind}: no before-state was captured, cannot undo`); }
      : () => apiPost(url, before, h),
    redo: () => apiPost(url, op.payload, h),
  }));
}

// ---- T2071: build executors -------------------------------------------------

async function execTableCreate(op, ctx = {}) {
  const h = schemaOpts(ctx.headers);   // T2146: a table with its fields is the slowest create there is
  const created = await apiPost('/api/raw/tables', op.payload, h);
  const id = created?.id;
  if (id == null) throw new Error('table.create: the server returned no table id');
  // Baserow seeds a new table with a few default rows ("Name"/"Notes"/"Active",
  // two blank rows on 2.2.x). Measure what it seeded NOW, so the inverse can
  // tell "still only the seed" from "the user already typed data in" -- the
  // ticket's row_count==0 rule, applied to a table that is never born at 0.
  let seeded = 0;
  try { seeded = await rowCount(id); } catch { seeded = 0; }
  // T2102: the FIELDS it was born with, for the same reason -- a field added
  // later (by a later proposal, by a hand in Raw Data) is structure this
  // proposal did not make, and the undo must not delete it with the table.
  // The server re-reads this list when the proposal is reported applied.
  let fields = [];
  try { fields = await fieldIds(id); } catch { fields = []; }
  const inverse = { kind: 'table.delete_if_seed', tableId: id, seeded, name: created.name || null, fields };
  return {
    result: created,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiPost('/api/raw/tables', op.payload, h),
  };
}

async function execFieldCreate(op, ctx = {}) {
  const { tableId } = op.target;
  const h = schemaOpts(ctx.headers);   // T2138
  const created = await apiPost(`/api/raw/tables/${tableId}/fields`, op.payload, h);
  const fid = created?.id;
  if (fid == null) throw new Error('field.create: the server returned no field id');
  const inverse = { kind: 'field.delete_if_empty', tableId, fieldId: fid, name: created.name || null,
                    type: created.type || null };
  // T2519: a link also puts a field into the OTHER table; named here so the undo of
  // that table (same proposal) knows the field as this proposal's own.
  if (created.link_row_related_field_id != null) inverse.relatedFieldId = created.link_row_related_field_id;
  return {
    result: created,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiPost(`/api/raw/tables/${tableId}/fields`, op.payload, h),
  };
}

async function execFieldUpdate(op, ctx = {}) {
  const { tableId, fieldId } = op.target;
  const h = schemaOpts(ctx.headers);   // T2138
  const fid = String(fieldId).startsWith('field_') ? String(fieldId).slice(6) : fieldId;   // grid says field_N, /api/raw says int (T1091)
  const url = `/api/raw/tables/${tableId}/fields/${fid}`;
  // The before-state is read HERE, at execution time -- the issuer's idea of
  // the field may be minutes old. Only the keys the op changes are restored:
  // writing the whole before-object back would also re-send keys Baserow treats
  // as a conversion.
  const before = await reading(() => apiGet(url));
  const keys = Object.keys(op.payload || {});
  const restore = {};
  for (const k of keys) if (k in before) restore[k] = before[k];
  const after = await apiPatch(url, op.payload, h);
  const inverse = { kind: 'field.patch', tableId, fieldId: fid, restore };
  return {
    result: after,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiPatch(url, op.payload, h),
  };
}

async function execPageCreate(op, ctx = {}) {
  const { pageId } = op.target;
  const h = { headers: ctx.headers };
  const url = buildUrl(op);
  // A create must find no page. The GET says so (`_missing`, T1809) -- a page
  // that exists is a page.save with the wrong kind, and running it as a create
  // would give it a "delete the page" inverse over somebody's work.
  const current = await reading(() => apiGet(`/api/page-config/${encodeURIComponent(pageId)}?draft=1`));
  if (current && current._missing !== true) {
    throw new Error(`page.create: page "${pageId}" already exists -- this is a page.save, not a create`);
  }
  const result = await apiPost(url, op.payload, h);
  // The only page delete this file ever calls: the draft of a page THIS proposal
  // created. The route refuses a page the menu still links, so when the same
  // proposal also added it to the menu, unwind's newest-first order restores
  // the menu first and this runs on an orphan -- exactly what the route wants.
  // `rev` (T2073): a page edited by hand after the proposal is no longer the
  // proposal's page, and runInverse refuses to delete it.
  const inverse = { kind: 'page.delete_orphan', pageId, rev: result?._rev ?? null };
  return {
    result,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiPost(url, op.payload, h),
  };
}

async function execPageSave(op, ctx = {}) {
  const { pageId } = op.target;
  const h = { headers: ctx.headers };
  const url = buildUrl(op);
  // AI never sends `_rev` (the strict contract refuses it, T2069); the write
  // layer adds the revision it just read so the T1767 guard still engages: a
  // 409 here means someone saved in between, and the user is told, not
  // overwritten. target.baseRev, when the issuer captured one, wins -- that is
  // the revision the user REVIEWED.
  const before = await reading(() => apiGet(`/api/page-config/${encodeURIComponent(pageId)}?draft=1`));
  const baseRev = op.target.baseRev ?? before?._rev;
  const payload = baseRev != null ? { ...op.payload, _rev: baseRev } : op.payload;
  const saved = await apiPost(url, payload, h);
  // `rev` is the revision THIS write produced; the restore is sent on it, so a
  // hand edit made after the proposal moves the revision and the T1767 guard
  // answers 409 instead of the undo overwriting that edit.
  const inverse = { kind: 'page.restore', pageId, before, rev: saved?._rev ?? baseRev ?? null };
  return {
    result: saved,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: async () => {
      const cur = await apiGet(`/api/page-config/${encodeURIComponent(pageId)}?draft=1`);
      return apiPost(url, { ...op.payload, _rev: cur?._rev }, h);
    },
  };
}

async function execSidebarSave(op, ctx = {}) {
  const h = { headers: ctx.headers };
  const url = buildUrl(op);
  const cfg = await reading(() => apiGet('/api/sidebar/config?draft=1'));
  const before = cfg?.full ?? null;
  const baseRev = op.target.baseRev ?? before?._rev;
  const payload = baseRev != null ? { ...op.payload, _rev: baseRev } : op.payload;
  const saved = await apiPost(url, payload, h);
  const inverse = { kind: 'sidebar.restore', before, rev: saved?._rev ?? baseRev ?? null };
  return {
    result: saved,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: async () => {
      const cur = await apiGet('/api/sidebar/config?draft=1');
      return apiPost(url, { ...op.payload, _rev: cur?.full?._rev }, h);
    },
  };
}

// T2228: a WHOLE page, the way the nav editor deletes one: its entry leaves the DRAFT
// menu and the page is queued for the next Publish (deletePagesOnPublish, T1859),
// which deletes the files with a copy into .history. Nothing is deleted here. The
// inverse puts the menu back; the server drops the page from the queue on that save.
async function execPageDelete(op, ctx = {}) {
  const h = { headers: ctx.headers };
  const pageId = String(op.target.pageId);
  const cfg = await reading(() => apiGet('/api/sidebar/config?draft=1'));
  const before = cfg?.full ?? null;
  if (!before || !Array.isArray(before.sections)) throw new Error(`page.delete: the draft menu could not be read`);
  const sections = before.sections.map(s => (Array.isArray(s?.subs)
    ? { ...s, subs: s.subs.filter(sub => String(sub?.id) !== pageId) } : s));
  const body = { ...before, sections, deletePagesOnPublish: [pageId] };
  const saved = await apiPost('/api/sidebar/config/full', body, h);
  const inverse = { kind: 'page.restore_menu', pageId, before, rev: saved?._rev ?? null };
  return { result: saved, inverse, undo: () => runInverse(inverse, ctx.headers) };
}

// record-layouts and record-forms share one shape: GET ?draft=1 for the
// before, PUT ?baseRev=<rev>, inverse = PUT the before back on the new rev.
// allowEmpty=1 on the inverse: restoring a state that had no layouts is a
// deliberate restore, not the "client computed [] from a failed read" the T897
// guard exists for.
// The two callers below spell the path out as a LITERAL each: test_route_parity
// reads frontend literals against the app's routing table, and a path assembled
// from a variable (`/api/${resource}/...`) reads to it as /api/{}/{} -- a route
// that exists nowhere.
async function execCollectionPut(op, ctx, base, resource) {
  const h = { headers: ctx.headers };
  const before = await reading(() => apiGet(`${base}?draft=1`));
  const baseRev = op.target.baseRev ?? before?._rev;
  const q = baseRev != null ? `?baseRev=${encodeURIComponent(baseRev)}` : '';
  const saved = await apiPut(`${base}${q}`, op.payload, h);
  const inverse = { kind: 'collection.restore', resource, tableId: op.target.tableId, before,
                    rev: saved?.rev ?? baseRev ?? null };
  return {
    result: saved,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: async () => {
      const cur = await apiGet(`${base}?draft=1`);
      const rq = cur?._rev != null ? `?baseRev=${encodeURIComponent(cur._rev)}` : '';
      return apiPut(`${base}${rq}`, op.payload, h);
    },
  };
}
const execRecordLayoutSave = (op, ctx = {}) => execCollectionPut(op, ctx, `/api/record-layouts/${op.target.tableId}`, 'record-layouts');
const execRecordFormSave = (op, ctx = {}) => execCollectionPut(op, ctx, `/api/record-forms/${op.target.tableId}`, 'record-forms');


// ---- T2113: HIGH-RISK executors --------------------------------------------
// Three ops that destroy or rewrite data a person typed. What makes them safe is
// NOT in this file: the server refused them from a token, checked the typed
// name, made the backup (ai_backup.py) and only then handed the `applying` lock
// back -- by the time an executor below runs, the backup row exists. What IS here
// is the inverse of each, and the inverse is conditional like every build undo:
//   field.restore_type     only while the field still has the type we gave it
//                          (a later hand change means "edited after the proposal");
//                          PATCHes the definition back, then writes the backed-up
//                          values row by row through bulk-patch -- Baserow's own
//                          conversion is lossy both ways, so without the backup
//                          an undo would restore an EMPTY column.
//   field.restore_trashed  Baserow trash restore (column comes back WITH values)
//                          while the entry is still there (72 h); past it the
//                          inverse says so and points at the backup download.
//   table.restore_trashed  the same, one level up.

// Which routes `op` runs: the server re-pointed a relational type change at the
// converter (router_ai_builder._route_type_change); this side only follows.
async function execFieldTypeChange(op, ctx = {}) {
  const { tableId, fieldId } = op.target;
  const h = schemaOpts(ctx.headers);   // T2138
  const fid = String(fieldId).startsWith('field_') ? String(fieldId).slice(6) : fieldId;
  const fieldUrl = `/api/raw/tables/${tableId}/fields/${fid}`;
  const before = await reading(() => apiGet(fieldUrl));
  const payload = op.payload || {};
  const afterType = payload.type || payload.target_type;
  const converter = String(op.endpoint || '').endsWith('/convert-relational-to-select');
  const after = converter
    ? await apiPost(`/api/raw/tables/${tableId}/fields/${fid}/convert-relational-to-select`, payload, h)
    : await apiPatch(fieldUrl, payload, h);
  const inverse = { kind: 'field.restore_type', tableId, fieldId: fid, before, afterType,
                    proposalId: ctx.proposalId || null };
  return {
    result: after,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => (converter
      ? apiPost(`/api/raw/tables/${tableId}/fields/${fid}/convert-relational-to-select`, payload, h)
      : apiPatch(fieldUrl, payload, h)),
  };
}

async function execFieldDelete(op, ctx = {}) {
  const { tableId, fieldId } = op.target;
  // T2146: deleting a link field rewrites its dependants -- the same class as the
  // description PATCH that timed out on field 9006 (T2138).
  const h = schemaOpts(ctx.headers);
  const fid = String(fieldId).startsWith('field_') ? String(fieldId).slice(6) : fieldId;
  const before = await reading(() => apiGet(`/api/raw/tables/${tableId}/fields/${fid}`));
  const result = await apiDelete(`/api/raw/tables/${tableId}/fields/${fid}`, undefined, h);
  const inverse = { kind: 'field.restore_trashed', tableId, fieldId: fid, name: before?.name || null,
                    type: before?.type || null };
  return {
    result,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiDelete(`/api/raw/tables/${tableId}/fields/${fid}`, undefined, h),
  };
}

async function execTableDelete(op, ctx = {}) {
  const { tableId } = op.target;
  const h = schemaOpts(ctx.headers);   // T2146
  let name = null;
  try {
    const list = await apiGet('/api/raw/tables');
    name = (Array.isArray(list) ? list : []).find(t => String(t.id) === String(tableId))?.name ?? null;
  } catch { name = null; }
  // NO force=true: the snapshot gate of the DELETE route stays on. The server
  // made (or found) a snapshot from the last 48 h when it took the lock, so the
  // gate passes for the right reason -- a backup exists -- not because we asked
  // it to look away.
  const result = await apiDelete(`/api/raw/tables/${tableId}`, undefined, h);
  const inverse = { kind: 'table.restore_trashed', tableId, name };
  return {
    result,
    inverse,
    undo: () => runInverse(inverse, ctx.headers),
    redo: () => apiDelete(`/api/raw/tables/${tableId}`, undefined, h),
  };
}

export const EXECUTORS = {
  'row.update': execRowUpdate,
  'row.update_many': execRowUpdateMany,
  'row.shift': execRowUpdateMany,   // T2580
  'row.move': execRowMove,   // T2580
  'row.create': execRowCreate,
  'row.duplicate': execRowDuplicate,
  'row.trash': execRowTrash,
  'comment.create': execCommentCreate,
  'comment.resolve': execCommentResolve,
  'page.save': execPageSave,
  'template.apply': execViaPost,
  'automation.node': execViaPost,
  'automation.create': execViaPost,
  // T2071
  'table.create': execTableCreate,
  'field.create': execFieldCreate,
  'field.update': execFieldUpdate,
  'page.create': execPageCreate,
  'sidebar.save': execSidebarSave,
  'record_layout.save': execRecordLayoutSave,
  'record_form.save': execRecordFormSave,
  // T2113 (high risk; the server gated and backed up before this runs)
  'field.type_change': execFieldTypeChange,
  'field.delete': execFieldDelete,
  'table.delete': execTableDelete,
  // T2116
  'field_meta.save': execFieldMetaSave,
  // T2562
  'table_access.save': execTableAccessSave,
  // T2228
  'page.delete': execPageDelete,
};
