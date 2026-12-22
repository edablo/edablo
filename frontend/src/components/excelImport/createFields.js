// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/createFields.js -- T2440 S2/S3
//
// The importer's only schema writes: a new table from a file and the fields its
// columns need. Every call goes through the SAME Raw Data routes the field
// editor and "New table" use, so the server's schema-edit check
// (_require_schema_edit: owner or designer) decides -- the UI hiding the option
// for everyone else is a courtesy, not the gate.
//
// Field creates are sent WITHOUT the tab's X-Edablo-Session on purpose: the import
// undoes them itself (delete -> Baserow trash, 72 h, restorable), like a field
// delete does (state/schemaUndo.js). A tagged create would sit on the native
// undo stack untracked and make the schema undo proxy undo the wrong step.
import { apiGet, apiPost, apiPatch, apiDelete } from '../../api/client';
import { NEW_FIELD_TYPES, fieldBody } from './inferTypes';

const _MODEL = new Map(NEW_FIELD_TYPES.map(t => [t.type, t.model]));

/** A Baserow field object (as the create/patch routes answer) -> the schema
 *  shape the importer and coerce.js read ({field_key, name, type: model, ...}). */
export function schemaField(br) {
  return {
    field_key: `field_${br.id}`,
    id: br.id,
    name: br.name,
    type: _MODEL.get(br.type) || br.type,
    primary: !!br.primary,
    select_options: Array.isArray(br.select_options) ? br.select_options : undefined,
    date_format: br.date_format,
    date_include_time: br.date_include_time,
  };
}

const _msg = (e) => e?.message || 'request failed';

// Baserow indexes a NEW table for search in the background and answers 409 to a
// schema change that lands in that moment (T2381: 3 of 22 template applies). A
// 409 wrote nothing and nobody else edits a table that is seconds old, so here
// -- and only here -- waiting and asking again is safe.
const LOCK_WAITS = [1000, 2000, 3000, 5000];
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function patientOnLock(call) {
  for (const wait of LOCK_WAITS) {
    try { return await call(); } catch (e) { if (e?.status !== 409) throw e; }
    await sleep(wait);
  }
  return call();
}

/**
 * Create the fields, one at a time, in column order. Stops at the first refusal
 * and reports what WAS created, so the caller can offer to remove it -- a
 * half-made structure is never silent.
 * @returns {{ created: object[], error: string|null, failedName?: string }}
 */
export async function createFields(tableId, specs) {
  const created = [];
  for (const spec of specs) {
    try {
      const br = await apiPost(`/api/raw/tables/${tableId}/fields`, fieldBody(spec),
                               { noOfflineReport: true, timeoutMs: 130_000 });
      created.push({ ...schemaField(br), column: spec.column });
    } catch (e) {
      return { created, error: `Could not create the field "${spec.name}": ${_msg(e)}`, failedName: spec.name };
    }
  }
  return { created, error: null };
}

/**
 * New table from a file (S3). The server makes the table with exactly these
 * field names as text (primary = the first) and no rows; each field whose
 * proposed type is not text is then converted -- on an empty table that is a
 * schema change only, no data to cast.
 * @param specs  [{name, type, ..., column}] in table order, primary FIRST
 * @returns {{ table, fields, error }}  table/fields as far as they got
 */
export async function createTableFromSpecs({ name, appId, specs }) {
  let table;
  try {
    table = await apiPost('/api/raw/tables', {
      name, ...(appId != null ? { app_id: appId } : {}), fields: specs.map(s => s.name),
    }, { noOfflineReport: true, timeoutMs: 130_000 });
  } catch (e) {
    return { table: null, fields: [], error: `Could not create the table: ${_msg(e)}` };
  }
  const byName = new Map((table.fields || []).map(f => [String(f.name), f]));
  const fields = [];
  for (const spec of specs) {
    const br = byName.get(spec.name);
    if (!br) return { table, fields, error: `The new table has no field "${spec.name}"` };
    if (spec.type === 'text') { fields.push({ ...schemaField(br), column: spec.column }); continue; }
    try {
      const { name: _n, ...body } = fieldBody(spec);
      const after = await patientOnLock(() => apiPatch(`/api/raw/tables/${table.id}/fields/${br.id}`, body,
                                                       { noOfflineReport: true, timeoutMs: 130_000 }));
      fields.push({ ...schemaField({ ...after, primary: br.primary }), column: spec.column });
    } catch (e) {
      return { table, fields, error: `Could not set the type of "${spec.name}": ${_msg(e)}` };
    }
  }
  return { table, fields, error: null };
}

/** Remove fields this import created (Baserow trash: restorable for 72 h). */
export async function deleteFields(tableId, fields) {
  for (const f of [...fields].reverse()) {
    await apiDelete(`/api/raw/tables/${tableId}/fields/${f.id}`);
  }
}

/** Bring them back (redo of the undo). */
export async function restoreFields(tableId, fields) {
  for (const f of fields) {
    await apiPost(`/api/raw/tables/${tableId}/fields/${f.id}/restore`, {}, { noOfflineReport: true });
  }
}

/** Remove a table this import created. `force` skips the 48 h-snapshot gate:
 *  the table holds nothing but the file it was just made from. */
export async function deleteImportedTable(tableId) {
  await apiDelete(`/api/raw/tables/${tableId}?force=true`);
}

/** T2440: what the server holds now -- the baseline an undo compares against.
 *  Without `since`: { now, rows, field_ids }. With it, also rows_added,
 *  rows_changed and rows_with_new_values (rows edited since that fill any of
 *  `fieldIds`, each row counted once). */
export function tableChanges(tableId, { since = null, fieldIds = [] } = {}) {
  const q = new URLSearchParams();
  if (since) q.set('since', since);
  if (fieldIds.length) q.set('fields', fieldIds.join(','));
  const qs = q.toString();
  return apiGet(`/api/raw/tables/${tableId}/changes-since${qs ? `?${qs}` : ''}`);
}

/** Compare a baseline with the table now. Returns null when nothing moved, else
 *  { message, counts } -- the undo must then ask before it deletes anything. */
export async function changesSinceImport(tableId, baseline, { createdTable = false, fieldIds = [] } = {}) {
  if (!baseline?.now) {
    return { message: 'The panel could not record the table right after the import, so it cannot tell whether anyone changed it since.', counts: {} };
  }
  const now = await tableChanges(tableId, { since: baseline.now, fieldIds });
  const counts = {
    added: now.rows_added || 0,
    changed: now.rows_changed || 0,
    fields: createdTable ? (now.field_ids || []).filter(id => !(baseline.field_ids || []).includes(id)).length : 0,
    values: fieldIds.length ? (now.rows_with_new_values || 0) : 0,
    // T2512: a field hidden from this role is not in field_ids -- "cannot check", never "nothing added".
    unknown: (fieldIds.length > 0 && now.rows_with_new_values == null)
      || (createdTable && !!now.hidden_fields && !baseline.hidden_fields),
  };
  const parts = [];
  if (createdTable && counts.added) parts.push(`${counts.added} row${counts.added === 1 ? ' was' : 's were'} added`);
  if (createdTable && counts.changed) parts.push(`${counts.changed} row${counts.changed === 1 ? ' was' : 's were'} changed or deleted`);
  if (counts.fields) parts.push(`${counts.fields} field${counts.fields === 1 ? ' was' : 's were'} added`);
  if (counts.values) parts.push(`${counts.values} row${counts.values === 1 ? '' : 's'} with values in the new fields ${counts.values === 1 ? 'was' : 'were'} edited`);
  if (counts.unknown) parts.push('the panel cannot check one of the new fields');
  if (!parts.length) return null;
  return { message: `Since the import, ${parts.join(', ')}.`, counts };
}
