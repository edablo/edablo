// SPDX-License-Identifier: AGPL-3.0-or-later
// api/aiFillJobs.js -- T1963: the two AI fill job endpoints. Own module because
// api/baserow.js sits on the file-size cap.
import { apiGet, apiPost } from './client';

/** AI fill jobs running / failed on a table -> {rows:{rowId:{running?:[field_X], failed?:{fields,error}}}}. */
export const getAiFillJobs = (tableId) =>
  apiGet(`/api/ai/fill-jobs?tableId=${encodeURIComponent(tableId)}`);

/** The Recompute button. -> {status:'scheduled'|'running'|'confirm', fields}.
 *  'confirm' = a target holds a value a person typed; call again with force=true. */
export const aiFillRow = (tableId, rowId, fieldIds = null, force = false) =>
  apiPost('/api/ai/fill-row', { tableId, rowId, fieldIds, force });
