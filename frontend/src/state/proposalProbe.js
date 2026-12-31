// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalProbe.js -- the half of applying a Proposal that only READS and SAYS.
//
// Carved out of state/proposalApply.js (T2146) when that file crossed its size
// cap. The seam is a real one, measured the way check_file_size asks: nothing in
// this file writes, and nothing in it reads a name defined in proposalApply --
// the dependency runs one way (apply -> probe), so there is no cycle to hide.
//
//   outcome   outcomeUnknown / reading / rowHolds / writeShape -- did a write that
//             got no answer land? (T2146)
//   probes    rowCount / fieldIds / fieldHoldsData / fieldsAddedSince -- what a
//             conditional inverse asks before it deletes (T2071, T2101, T2102)
//   restore   restoreDefinition / restoreValue -- a backed-up field and cell in
//             the shape a write accepts (T2113; pure)
//   check     checkInverse + INVERSE_KINDS -- may this stored inverse run? (T2073)
//   words     describeResult -- the one sentence a failed apply is reported with
//
// Every WRITE -- the executors, runInverse, unwind, the undoStore step -- stays in
// proposalApply.js, which is why that file, and not this one, is on the eslint
// no-restricted-imports allowlist (T136).
import { getBrRecord } from '../api/baserow';
import { apiGet } from '../api/client';
import { listComments } from '../api/comments';
import { getProposalUndoPlan } from '../api/aiBuilder';
import { fieldMetaChangedSince } from './proposalFieldMeta';
import { tableAccessChangedSince } from './proposalAccess';

// ---- T2146: an outcome the client does NOT know ------------------------------
// A timeout, a 502-504 and a dropped connection all mean the same thing here:
// WE stopped waiting. No route checks whether the caller is still there, so a
// PATCH that started before the abort finishes on the server (KL-229). Reading
// that as "the step failed" is how a proposal came to say "Nothing was changed"
// over four writes that had landed (prp_9affa06a1271, T2138).
//
// `beforeWrite` narrows it honestly: an executor's opening READ that times out
// has written nothing, and that IS known -- the step failed, roll back as ever.
export function outcomeUnknown(e) {
  return !!e && !e.beforeWrite && !!(e.isTimeout || e.isDbError || e.isNetworkError);
}
// T2576: may the same Undo succeed later? No answer or a 5xx can pass; a refusal (409,
// 403, 404) or a rule of ours cannot. `cause` = the read that failed behind our own words.
export function couldPass(e) {
  const c = e?.cause || e;
  return !!c && !!(c.isTimeout || c.isDbError || c.isNetworkError || c.notSent || Number(c.status) >= 500);
}
export async function reading(fn) {
  try { return await fn(); } catch (e) { if (e && typeof e === 'object') e.beforeWrite = true; throw e; }
}

const isObj = (x) => !!x && typeof x === 'object' && !Array.isArray(x);
// T2575: a file has no id; it is written back as {name, visible_name}.
const isFile = (x) => isObj(x) && !!x.name && ('visible_name' in x || 'mime_type' in x);
// A value as the record route READS it -> the shape a write SENDS, following the
// shape of `sent` (backend/ai_data_write.write_shape): an option as its id, a
// list of {id, value} as ids -- unless the sent list held objects (people: [{id}]).
export function writeShape(sent, cur) {
  if (Array.isArray(cur)) {
    if (cur.some(isFile)) return cur.filter(isFile).map(x => ({ name: x.name, visible_name: x.visible_name || x.name }));
    const objs = Array.isArray(sent) && sent.some(isObj);
    return cur.map(x => (isObj(x) ? (objs ? { id: x.id } : x.id) : x));
  }
  if (isObj(cur) && 'id' in cur) return cur.id;
  return cur;
}
// Does the record hold what was sent? `cur` = a cell of an exact read (row_exact.py), so an
// option is found by its id AND by its name, whichever was sent (T2579). The rules of
// backend/proposal_row_many.holds.
const blank = (v) => v == null || v === '' || (Array.isArray(v) && !v.length);
const moment = (v) => (typeof v === 'string' && /^\d{4}-\d\d-\d\d/.test(v)
  ? Date.parse(v.length > 10 && !/(Z|[+-]\d\d:?\d\d)$/i.test(v) ? `${v}Z` : v) : NaN);
function seconds(v) {   // '1:30' = h:mm or m:ss, by the format of the field
  if (typeof v !== 'string' || !/^\d+(:\d+(\.\d+)?){1,2}$/.test(v.trim())) return [];
  const [a, b, c] = v.trim().split(':').map(Number);
  return c == null ? [a * 3600 + b * 60, a * 60 + b] : [a * 3600 + b * 60 + c];
}
function sameItem(sent, cur) {
  if (isFile(sent) || isFile(cur)) return isFile(sent) && isFile(cur) && sent.name === cur.name && (sent.visible_name || sent.name) === (cur.visible_name || cur.name);
  const [id, name] = isObj(cur) ? [cur.id, cur.value ?? cur.name] : [cur, cur];
  const s = isObj(sent) ? (sent.id ?? sent.value) : sent;
  if (s == null) return false;
  return typeof s === 'string' ? s === name || s.trim() === String(name ?? '') || s.trim() === String(id) : s === id;
}
export function sameWritten(sent, cur) {
  if (blank(sent) || blank(cur)) return (blank(sent) && blank(cur)) || (sent === false && cur == null);
  if (Array.isArray(sent) || Array.isArray(cur)) {
    const s = [].concat(sent), left = [].concat(cur);
    if (s.some(isFile) || left.some(isFile)) return s.length === left.length && s.every((x, i) => sameItem(x, left[i]));   // files keep their order
    return s.length === left.length && s.every(x => {
      const i = left.findIndex(y => sameItem(x, y));
      if (i >= 0) left.splice(i, 1);
      return i >= 0;
    });
  }
  if (isObj(sent) || isObj(cur)) return sameItem(sent, cur);
  if (sent === cur) return true;
  // A decimal reads back as "12.50" for a 12.5 that was sent, or as 12.5 for "12.50".
  if ((typeof sent === 'number' && typeof cur === 'string') || (typeof sent === 'string' && typeof cur === 'number')) {
    return (String(sent).trim() !== '' && String(cur).trim() !== '' && Number(sent) === Number(cur)) || seconds(sent).includes(Number(cur));
  }
  const a = moment(sent);
  return !Number.isNaN(a) && a === moment(cur);
}
// T2452: the Undo of a row the AI created. A snapshot of the record right after the create
// (same shape the record route reads later), and the question "did anybody touch it since?".
const META_KEY = /^(id|order|_.*|created.*|updated.*|last_modified.*)$/i;
export async function createdRowSnapshot(tableId, rowId, pageId = null, widgetId = null) {
  try {
    const cur = await getBrRecord(tableId, rowId, pageId, widgetId, { silent: true, exact: true });
    if (!cur || typeof cur !== 'object') return {};
    const out = {};
    for (const [k, v] of Object.entries(cur)) if (!META_KEY.test(k)) out[k] = writeShape(v, v);
    return out;
  } catch { return {}; }   // no snapshot -> Undo falls back to the old rule (comments are still checked)
}
/** Why a created row must stay, or null. Edited / linked / file attached / commented on. */
export async function createdRowTouched(inv) {
  const at = `record ${inv.rowId} of table ${inv.tableId}`;
  const keys = Object.keys(inv.applied && typeof inv.applied === 'object' ? inv.applied : {});
  if (!keys.length) return null;   // stored before T2452: as it was
  let cur;
  try {
    cur = await getBrRecord(inv.tableId, inv.rowId, inv.pageId ?? null, inv.widgetId ?? null, { silent: true, exact: true });
  } catch (e) {
    if (e?.status === 404) return null;   // already gone
    return `${at} could not be read, so it was kept`;
  }
  if (cur && typeof cur === 'object' && !keys.every(k => sameWritten(inv.applied[k], cur[k]))) {
    return `${at} was edited, linked or had a file attached since the AI created it, so it was kept`;
  }
  try {
    const c = await apiGet(`/api/comments?table_id=${inv.tableId}&row_id=${inv.rowId}`, { noOfflineReport: true });
    if ((c?.items || []).length) return `${at} has comments since the AI created it, so it was kept`;
  } catch {
    return `${at}: its comments could not be read, so it was kept`;
  }
  return null;
}

// T2577: is this record in its table, for this person? Read without a widget: a widget's
// filter would call a record missing that is there. A failed read is thrown, not guessed.
export async function rowIsThere(tableId, rowId) {
  try {
    const cur = await getBrRecord(tableId, rowId, null, null, { silent: true });
    return !!cur && typeof cur === 'object';
  } catch (e) {
    if (e?.status === 404) return false;
    throw e;
  }
}

// After an unknown outcome on a row.update: does the record already hold every
// value the op sent? A read that fails, or a value that differs, answers NO --
// "not confirmed" must never be rounded up to "done".
export async function rowHolds(op) {
  const { tableId, rowId, pageId = null, widgetId = null } = op.target;
  let cur;
  try { cur = await getBrRecord(tableId, rowId, pageId, widgetId, { silent: true, exact: true }); } catch { return false; }
  if (!cur || typeof cur !== 'object') return false;
  const keys = Object.keys(op.payload || {});
  return keys.length > 0 && keys.every(k => sameWritten(op.payload[k], cur[k]));
}

// How many rows a table holds right now. Owner/designer only, which is also who
// may create a table -- /data's reachability gate (T1953) does not apply to an
// unrestricted caller, so a table no page leads to still answers.
export async function rowCount(tableId) {
  const r = await apiGet(`/api/baserow/tables/${tableId}/data?limit=1&count=1`);
  const n = r?.total ?? r?.count ?? (Array.isArray(r?.rows) ? r.rows.length : null);
  if (n == null) throw new Error(`table.create: cannot read the row count of table ${tableId}`);
  return Number(n);
}

// The live field ids of a table (schema is browse-gated: owner/designer).
export async function fieldIds(tableId) {
  const r = await apiGet(`/api/raw/tables/${tableId}/schema`);
  return (Array.isArray(r?.fields) ? r.fields : []).map(f => Number(f.id)).filter(Number.isFinite);
}

// T2101: is this column empty? Reads /usage, which answers for EVERY field
// kind (the filter compiler's own not_empty). Resolves to null when the
// field may go, or to an Error saying which of the two different things
// stopped it: the column holds data, or it could not be inspected at all.
export async function fieldHoldsData(inv) {
  const name = inv.name || inv.fieldId;
  const u = await apiGet(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}/usage`);
  if (!u || u.checkable !== true) {
    return new Error(`field.create: cannot check whether "${name}" is empty (${inv.type || u?.model || 'this type'} `
                   + 'is not inspectable); it was left in place');
  }
  const n = Number(u.rows_with_value) || 0;
  if (n > 0) {
    return new Error(`field.create: "${name}" holds a value in ${n} row(s); `
                   + 'it was left in place (delete it from the field editor if that is intended)');
  }
  return null;
}

// T2450: an option-list Undo (field.patch with select_options) must not drop an
// option cells use NOW -- Baserow empties every cell of a removed option, so a
// value somebody chose after the proposal would be lost. Resolves to null, or to
// a 409 naming the options. Same rule as the connector's select_plan(undo=True).
export async function optionsInUseDropped(inv) {
  const want = inv?.restore?.select_options;
  if (!Array.isArray(want)) return null;
  const cur = await apiGet(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}`);
  if (!['single_select', 'multiple_select'].includes(cur?.type)) return null;
  const keep = new Set(want.map(o => (o && o.id != null ? String(o.id) : null)).filter(Boolean));
  const drop = (cur.select_options || []).filter(o => !keep.has(String(o.id)));
  if (!drop.length) return null;
  const u = await apiGet(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}/usage?options=1`);
  const used = new Set((u?.used_option_ids || []).map(String));
  const busy = drop.filter(o => used.has(String(o.id)));
  if (!busy.length) return null;
  const e = new Error(`field "${cur.name || inv.fieldId}": option(s) ${busy.map(o => `"${o.value}"`).join(', ')} `
                    + 'are used by records edited after the proposal; the options were left as they are');
  e.status = 409;
  return e;
}

// T2102: fields the table gained since the proposal created it (ids not in
// the recorded seed). An inverse stored before T2102 has no `fields` and
// cannot tell -- then [] (the dependents check still guards AI-added ones).
export async function fieldsAddedSince(inv) {
  if (!Array.isArray(inv.fields)) return [];
  const seed = new Set(inv.fields.map(Number));
  const r = await apiGet(`/api/raw/tables/${inv.tableId}/schema`);
  return (Array.isArray(r?.fields) ? r.fields : []).filter(f => !seed.has(Number(f.id)));
}

// The keys of a Baserow field definition that are the FIELD, not the row:
// everything the GET returns minus ids, ordering and read-only derivations.
const FIELD_DEF_SKIP = new Set(['id', 'table_id', 'order', 'primary', 'read_only', 'immutable_type',
  'immutable_properties', 'database_id', 'workspace_id', 'link_row_related_field_id', 'link_row_related_field',
  'formula_type', 'array_formula_type', 'error', 'nullable', 'date_show_tzinfo', 'available_collaborators']);

export function restoreDefinition(before) {
  const out = {};
  for (const [k, v] of Object.entries(before || {})) {
    if (FIELD_DEF_SKIP.has(k) || v === undefined) continue;
    // Options are re-created by value: the ids died with the conversion, and an
    // id that no longer exists makes Baserow refuse the whole PATCH.
    if (k === 'select_options' && Array.isArray(v)) {
      out[k] = v.map(o => ({ value: o?.value, color: o?.color })).filter(o => o.value != null);
      continue;
    }
    out[k] = v;
  }
  return out;
}

// A backed-up cell (as the REST pager serves it) -> what the row PATCH accepts
// for a field of `type` whose definition is `def` (read AFTER the restore, so
// select option ids are the new ones). null = write null; undefined = skip.
export function restoreValue(type, cell, def) {
  if (cell == null) return null;
  const byName = (name) => (def?.select_options || []).find(o => o.value === name)?.id ?? null;
  switch (type) {
    case 'single_select': {
      const name = typeof cell === 'object' ? cell.value : cell;
      return byName(name);
    }
    case 'multiple_select':
      return (Array.isArray(cell) ? cell : [cell]).map(c => byName(typeof c === 'object' ? c?.value : c)).filter(x => x != null);
    case 'link_row':
      return (Array.isArray(cell) ? cell : [cell]).map(c => (typeof c === 'object' ? c?.id : c)).filter(x => x != null);
    case 'file':
      return (Array.isArray(cell) ? cell : []).map(f => ({ name: f?.name, visible_name: f?.visible_name })).filter(f => f.name);
    case 'multiple_collaborators':
      return (Array.isArray(cell) ? cell : []).map(c => ({ id: c?.id })).filter(c => c.id != null);
    case 'formula': case 'lookup': case 'rollup': case 'count': case 'created_on': case 'last_modified':
    case 'created_by': case 'last_modified_by': case 'autonumber': case 'uuid':
      return undefined;
    default:
      return cell;
  }
}

export function trashGone(what, inv) {
  return new Error(`${what} "${inv.name || inv.fieldId || inv.tableId}" is past the trash window and cannot be restored here; `
                 + "its values are in the proposal's backup (Download backup on the review page) and in the snapshot");
}


// T2578: the comments of a record, and why the Undo of one must not run (an Error, 409) or null.
// `commentId` = that comment and its answers, however old: the list holds the newest 500 only.
export const thread = async (tableId, rowId, commentId = null) => {
  const r = await listComments(tableId, rowId, commentId);
  if (!Array.isArray(r?.items)) throw new Error('the comments of the record could not be read');
  return r.items;
};
export async function commentUndoBlocked(inv) {
  if (inv.kind !== 'comment.delete') return null;
  const all = await thread(inv.tableId, inv.rowId, inv.commentId);
  const now = all.find(c => c.id === inv.commentId);
  const why = now?.edited_at ? 'the comment was edited after the proposal'
    : now && all.some(c => c.parent_comment_id === inv.commentId) ? 'somebody already answered the comment' : null;
  return why ? Object.assign(new Error(why), { status: 409 }) : null;
}

// T2579: what an Undo of "the same values in many records" can put back now, as the server
// answers it: { total, held, already, back, left, why }. `why` = an Error when it is nothing.
export function leftSentence(left, top = 10) {
  const by = new Map();
  for (const r of left) by.set(r.why, [...(by.get(r.why) || []), `"${r.record}"`]);
  return `Left as they are: ${[...by].map(([why, who]) =>
    `${who.slice(0, top).join(', ')}${who.length > top ? ` and ${who.length - top} more` : ''} (${why})`).join('; ')}.`;
}
export async function patchManyPlan(inv) {
  if (!inv.proposalId) throw new Error('the records of this change are not stored, so it cannot be undone here');
  const plan = (await getProposalUndoPlan(inv.proposalId))?.rows;
  if (!Array.isArray(plan?.back) || !Array.isArray(plan?.left)) throw new Error('the records of this change could not be read');
  const nothing = !plan.back.length && !plan.already;
  return { ...plan, why: nothing ? Object.assign(new Error(leftSentence(plan.left).replace(/\.$/, '')), { status: 409, named: true }) : null };
}

// T2580: where a moved record goes back to, as the server answers it: { beforeId, held, already, why }.
export async function moveBackPlan(inv) {
  if (!inv.proposalId) throw new Error('the place of this record is not stored, so the move cannot be undone here');
  const plan = (await getProposalUndoPlan(inv.proposalId))?.move;
  if (!plan || !('beforeId' in plan)) throw new Error('the place of this record could not be read');
  return { ...plan, why: plan.why ? Object.assign(new Error(plan.why), { status: 409, named: true }) : null };
}

export const INVERSE_KINDS = ['row.delete', 'row.patch', 'row.patch_many', 'row.move_back', 'row.restore', 'table.delete_if_seed', 'field.delete_if_empty',
  'field.patch', 'page.delete_orphan', 'page.restore', 'sidebar.restore', 'collection.restore',
  // T2113
  'field.restore_type', 'field.restore_trashed', 'table.restore_trashed',
  // T2116
  'field_meta.restore',
  // T2562
  'table_access.restore',
  // T2228
  'page.restore_menu',
  // T2578
  'comment.delete', 'comment.set_resolved'];


/**
 * Would this inverse run WITHOUT destroying somebody's later work? Read-only:
 * the same conditions runInverse enforces, asked up front. Resolves to null when
 * it may run, or to an Error saying why not (status 409 when the cause is "it
 * was edited after the proposal").
 *
 * WHY A SEPARATE PASS (T2073, found while building the 409 check on sandbox):
 * undo runs newest-first, so for a proposal "field + page + menu" whose PAGE was
 * since edited by hand, the menu restore and the field delete would both succeed
 * BEFORE the page refused -- a half-undone proposal still marked `applied`, whose
 * next Undo then fails on the menu too. Asking every inverse first turns that
 * into "nothing was changed, here is why".
 */
export async function checkInverse(inv, own = null) {
  const moved = (what) => { const e = new Error(`${what} was edited after the proposal; nothing was undone`); e.status = 409; return e; };
  const same = (a, b) => a == null || b == null || String(a) === String(b);
  try {
    switch (inv?.kind) {
      case 'row.delete':   // T2452: a touched row is KEPT at run time, it does not block the others
        return inv.rowId == null ? new Error('row.create: no id came back, cannot undo the create') : null;
      case 'row.patch': {
        // T2141: only an inverse that recorded what it wrote can be checked; an
        // older stored one (no `applied`) keeps its old behaviour.
        const keys = Object.keys(inv.applied && typeof inv.applied === 'object' ? inv.applied : {});
        if (!keys.length) return null;
        let cur;
        try {
          cur = await getBrRecord(inv.tableId, inv.rowId, inv.pageId ?? null, inv.widgetId ?? null, { silent: true, exact: true });
        } catch (e) {
          return Object.assign(new Error(`record ${inv.rowId} of table ${inv.tableId} could not be read; nothing was undone`), { cause: e });
        }
        const holds = (v) => !!cur && typeof cur === 'object' && keys.every(k => sameWritten(v?.[k], cur[k]));
        // T2576: the old values are back already -- an earlier try of this Undo landed, only its answer was lost.
        const kept = holds(inv.applied) || (keys.every(k => k in (inv.restore || {})) && holds(inv.restore));
        return kept ? null : moved(`record ${inv.rowId} of table ${inv.tableId}`);
      }
      case 'row.patch_many':   // T2579
        return (await patchManyPlan(inv)).why;
      case 'row.move_back':   // T2580
        return (await moveBackPlan(inv)).why;
      case 'comment.delete':   // T2578
        return await commentUndoBlocked(inv);
      case 'table.delete_if_seed': {
        // T2519: `own` = the records this same proposal created in the table and nobody
        // touched since -- the undo deletes them first, so they do not count as "added".
        const now = await rowCount(inv.tableId);
        const mine = own?.rows?.[String(inv.tableId)] || 0;
        if (now - mine > (Number(inv.seeded) || 0)) {
          return new Error(`table "${inv.name || inv.tableId}" has rows added${own?.touched?.[String(inv.tableId)] ? ' or edited' : ''} since it was created; nothing was undone`);
        }
        // T2519: fields the same proposal added (and the way back of its links) are its own.
        const added = (await fieldsAddedSince(inv)).filter(f => !own?.fields?.has(Number(f.id)));
        return added.length
          ? new Error(`table "${inv.name || inv.tableId}" has ${added.length} field(s) added since it was created `
                    + `(${added.map(f => f.name || f.id).join(', ')}); nothing was undone`) : null;
      }
      case 'field.delete_if_empty': {
        // T2519: a table holding ONLY this proposal's own untouched records -- its fields
        // are empty once those records are deleted, which the undo does first.
        const mine = own?.rows?.[String(inv.tableId)] || 0;
        if (mine > 0 && !own?.touched?.[String(inv.tableId)] && (await rowCount(inv.tableId)) === mine) return null;
        const why = await fieldHoldsData(inv);
        return why ? new Error(`${why.message.replace(/^field\.create: /, '')}; nothing was undone`) : null;
      }
      case 'page.delete_orphan':
      case 'page.restore': {
        const cur = await apiGet(`/api/page-config/${encodeURIComponent(inv.pageId)}?draft=1`);
        return same(cur?._rev, inv.rev) ? null : moved(`page "${inv.pageId}"`);
      }
      case 'sidebar.restore': {
        const cur = await apiGet('/api/sidebar/config?draft=1');
        return same(cur?.full?._rev, inv.rev) ? null : moved('the menu');
      }
      case 'page.restore_menu': {   // T2228
        const page = await apiGet(`/api/page-config/${encodeURIComponent(inv.pageId)}?draft=1`);
        if (!page || page._missing === true) {
          return new Error(`page "${inv.pageId}" was already deleted by a Publish; restore it from .history (Recovery); nothing was undone`);
        }
        const cur = await apiGet('/api/sidebar/config?draft=1');
        return same(cur?.full?._rev, inv.rev) ? null : moved('the menu');
      }
      case 'collection.restore': {
        const cur = inv.resource === 'record-forms'
          ? await apiGet(`/api/record-forms/${inv.tableId}?draft=1`)
          : await apiGet(`/api/record-layouts/${inv.tableId}?draft=1`);
        return same(cur?._rev, inv.rev) ? null : moved(`the ${inv.resource} of table ${inv.tableId}`);
      }
      case 'field_meta.restore': {   // T2452
        const why = await fieldMetaChangedSince(inv);
        return why || null;
      }
      case 'table_access.restore':   // T2562
        return await tableAccessChangedSince(inv);
      case 'field.patch': {   // T2450
        const why = await optionsInUseDropped(inv);
        return why ? Object.assign(new Error(`${why.message}; nothing was undone`), { status: 409 }) : null;
      }
      // T2113
      case 'field.restore_type': {
        const cur = await apiGet(`/api/raw/tables/${inv.tableId}/fields/${inv.fieldId}`);
        if (inv.afterType && cur?.type && String(cur.type) !== String(inv.afterType)) return moved(`field "${inv.before?.name || inv.fieldId}"`);
        return inv.proposalId ? null : new Error('field.type_change: no backup is recorded for this proposal');
      }
      case 'field.restore_trashed': {
        const t = await apiGet(`/api/raw/tables/${inv.tableId}/trashed-fields`);
        const hit = (t?.list || []).some(f => String(f.id) === String(inv.fieldId));
        return hit ? null : trashGone('field', inv);
      }
      case 'table.restore_trashed': {
        const t = await apiGet('/api/raw/trashed-tables');
        const hit = (t?.list || []).some(x => String(x.id) === String(inv.tableId));
        return hit ? null : trashGone('table', inv);
      }
      default:
        return INVERSE_KINDS.includes(inv?.kind) ? null : new Error(`no inverse executor for ${inv?.kind}`);
    }
  } catch (e) {
    return e;
  }
}

/**
 * One sentence for the user, from an applyProposal result. Lives here so all
 * four features word a partial failure the same way -- this is exactly the text
 * that was missing (or invented per-feature) before.
 */
export function describeResult(res) {
  if (res.ok) return null;
  const at = res.failedAt != null ? ` at step ${res.failedAt + 1}` : '';
  const why = res.error?.message ? `: ${res.error.message}` : '';
  // T2146: the one thing this sentence may never say after a timeout is
  // "nothing was changed" -- that is exactly what nobody knows.
  if (res.unknown) {
    const n = res.failedAt != null ? res.failedAt + 1 : '?';
    if (res.unknownSteps?.length > 1) {   // T2728: several record changes travel in one request
      const list = res.unknownSteps.slice(0, 20).join(', ') + (res.unknownSteps.length > 20 ? ', …' : '');
      return `No answer from the server at steps ${list} of ${res.total}${why}. `
           + `They may have completed on the server — check before applying again.`
           + (res.applied ? ` ${res.applied} other step(s) were applied and are kept${res.undoable === false ? '' : ' — Undo takes them back'}.` : '');
    }
    const before = res.applied
      ? ` ${res.applied} earlier step(s) were applied and are kept${res.undoable === false ? '' : ' — Undo takes them back'}.`
      : '';
    return `No answer from the server at step ${n} of ${res.total}${why}. `
         + `Step ${n} may have completed on the server — check before applying again.${before}`;
  }
  // T2728: every step is accounted for: saved, or never sent.
  if (res.notSent) {
    if (!res.applied) return `Nothing was saved: the server was busy and none of the ${res.total} steps was sent. Try again in a moment.`;
    return `Saved ${res.applied} of ${res.total} steps. The other ${res.notSent} were not sent, because the server was busy. `
         + `What was saved is kept${res.undoable === false ? '.' : ': apply the rest, or undo the saved steps.'}`;
  }
  // Kept-on-failure: say what SURVIVED first, because that is the thing the
  // user has to act on. "Failed" alone, in front of work that is still there,
  // reads as "you lost it".
  if (res.kept) {
    return `Created ${res.applied} of ${res.total} step(s)${why}. `
         + `What was created is kept and can be fixed — nothing was published.`;
  }
  if (res.stranded?.length) {
    // T2071: a conditional inverse that refused says WHY in its message
    // ("the field already holds values; left in place") -- surface it.
    const whyNot = res.stranded.map(s => s.error?.message).filter(Boolean).join('; ');
    // T2146: an undo that timed out may have gone through -- "still applied" is
    // then a guess, and it is said as one.
    const maybe = res.stranded.some(s => s.unknown) ? ' Where the undo got no answer it may have gone through — check.' : '';
    return `Failed${at}${why}. ${res.stranded.length} change(s) could NOT be undone and are still applied`
         + (whyNot ? ` (${whyNot}).` : '.') + maybe;
  }
  if (res.before) return `Failed${at}${why}. The first ${res.before} step(s), saved earlier, are kept; nothing else was changed.`;
  return `Failed${at}${why}. Nothing was changed${res.rolledBack ? ' (earlier steps were rolled back)' : ''}.`;
}
