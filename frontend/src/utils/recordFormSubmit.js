// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordFormSubmit.js
// T2065: the record-form submit REQUEST -- what is sent and how long we wait for
// it -- carved out of RecordFormModal. T2064 grew that component to 727 lines
// against its 720 function cap (CI run 40488430262, red); this is the seam with
// the fewest ties to the component: it reads nothing but its arguments, owns no
// state, and the modal keeps everything that answers the person (toasts, errors).
// Behaviour is unchanged; the comments moved with the code they explain.
import { apiPost } from '../api/client';
import { recordFormSubmitUrl } from './recordFormTarget.js';   // T1639

// T152: drop the values of conditionally hidden fields -- a value typed before
// the field got hidden must not land in the record. The server strips them
// again regardless (a tampered draft cannot bypass this).
export function submittableData(draft, hiddenFields, schemaMap) {
  const data = { ...draft };
  hiddenFields.forEach(fid => {
    const t = schemaMap[fid]?.title;
    if (t != null) delete data[t];
  });
  return data;
}

// T51 S4: submit through the form-aware endpoint so the server re-applies locked
// field values + form-level required (a tampered draft cannot bypass them).
// Server falls back to a plain create when the table has no form.
// T2064: a Baserow INSERT into a table with many links (northwind counterparties: 31
// link fields, 15-25 s measured on prod) out-ran the 15 s default. The browser
// gave up, the row was still written, and the user submitted again ->
// duplicates. Same posture as addBrRow: long ceiling, no offline overlay. A
// timeout therefore arrives as `isTimeout`, and the caller must not call it a
// failed write.
export const RECORD_FORM_SUBMIT_TIMEOUT_MS = 90_000;

export function postRecordForm({ tableId, ctx, formId, data, parentCtx, viaLink, button = null }) {
  return apiPost(recordFormSubmitUrl(tableId, ctx), {   // T1639: widget context in the query
    formId: formId ?? null,
    data,
    parentCtx: parentCtx ?? null, viaLink: viaLink ?? null,   // T1936: the link field a "+ new" came from
    ...(button ? { button } : {}),   // T2700: only NAMES the button; what it allows is read on the server
  }, { timeoutMs: RECORD_FORM_SUBMIT_TIMEOUT_MS, noOfflineReport: true });
}
