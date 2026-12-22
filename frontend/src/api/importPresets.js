// SPDX-License-Identifier: AGPL-3.0-or-later
// api/importPresets.js — T72-S2 (Excel-import mapping presets)
//
// Thin client for /api/import-presets/*. A preset is a named, reusable mapping
// (header row + column->field by field_XXXX + decimal mode) the import modal can
// apply so the user only supplies the row range. Tenant is resolved server-side
// from the session — callers pass only the table id.
import { apiGet, apiPost, apiDelete, schemaMutationHeaders } from './client';
import { recordOpCtxOf } from '../state/recordOpCtx';
/** List mapping presets for a table -> { presets: [...] }. */
export const listImportPresets = (tableId) =>
  apiGet(`/api/import-presets/tables/${tableId}`);

/** Writable-field schema for the importer, in the modal's coerce shape
 *  ({id, field_key, name, type, select_options:[{id,value}]}). T72-S3: lets the
 *  interface table widget feed the modal `fields` without the owner-only
 *  /api/raw schema — role-blocked fields are already stripped server-side. */
export const getImportSchema = (tableId) =>
  apiGet(`/api/import-presets/tables/${tableId}/schema`);

/** T2433: which rows of a file already exist -> { rows: [id|null], before? }.
 *  Read-only; refuses with the import's own reasons (repeated key, ...). */
export const matchImportRows = (tableId, body, pageId = null, widgetId = null) => {
  const q = new URLSearchParams();
  if (pageId)   q.set('pageId', pageId);
  if (widgetId) q.set('widgetId', widgetId);
  const host = recordOpCtxOf(widgetId);   // T2444: a list on a record card names its card's table, as every write does
  if (host) q.set('recordTableId', host);
  const qs = q.toString();
  return apiPost(`/api/import-presets/tables/${tableId}/match${qs ? `?${qs}` : ''}`, body,
    { noOfflineReport: true, timeoutMs: 60_000 });
};

/** Save a new preset (designer-gated server-side) -> the created preset.
 *  body: { name, header_row, decimal_mode, columns:[{header,field_key,index}] }. */
export const createImportPreset = (tableId, body) =>
  apiPost(`/api/import-presets/tables/${tableId}`, body);

/** Delete a preset by id -> { ok, presets } (remaining list). */
export const deleteImportPreset = (tableId, presetId) =>
  apiDelete(`/api/import-presets/tables/${tableId}/${encodeURIComponent(presetId)}`);

/** Append options to a single/multiple-select field (T72-S7 — create missing
 *  options during import). Sends the new VALUES; the server keeps existing
 *  options (by id) + creates the new ones (colours auto-assigned) and returns the
 *  updated list [{id,value}]. Designer-gated + tenant/field-guarded server-side. */
export const addSelectOptions = (tableId, fieldId, values) =>
  // T136 S5 tail: tag the option append with this tab's schema-undo session so
  // the resulting update_field action is reachable by the undo proxy.
  apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/options`, { values },
    { noOfflineReport: true, headers: schemaMutationHeaders() });
