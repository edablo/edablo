// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/uploadTarget.js
// T1556: where an upload is GOING, expressed as query parameters on the two
// upload proxies.
//
// POST /api/upload-file used to be context-free, and that is exactly why it had
// no permission gate: "may this user write?" has no answer until something says
// WHAT is being written. Since T1556 the backend answers it with the same
// predicate a row PATCH runs -- field_meta.editRoles on the target field -- so
// every caller that uploads INTO a field value names that field here.
//
// A caller with no field target (the widget-config image, the designer's
// default-value editor) passes nothing and is gated on the designer capability
// instead. The gate is fail-closed: a caller that names no target and is not a
// designer is refused, so a surface nobody wired up breaks visibly for a
// low-privileged user rather than quietly staying open.
//
// `ctx` is {tableId, field, pageId, widgetId}; `field` is the field TITLE, the
// same key a write body is keyed by (Baserow user_field_names).
function qs(ctx) {
  const p = new URLSearchParams();
  if (ctx?.tableId != null && ctx.tableId !== '') p.set('tableId', String(ctx.tableId));
  if (ctx?.field) p.set('field', String(ctx.field));
  if (ctx?.pageId) p.set('pageId', String(ctx.pageId));
  if (ctx?.widgetId) p.set('widgetId', String(ctx.widgetId));
  const s = p.toString();
  return s ? `?${s}` : '';
}

// The route literal is kept OUT of the template on purpose. Interpolating it
// (`/api/upload-file${qs(ctx)}`) renders as the literal "/api/upload-file{}" to
// check_route_parity, which then reports a route that plainly exists as missing
// -- and the honest fix is not a baseline entry: a path glued together at the
// call site is the shape that let T1348 keep a genuinely dead route. Constants
// leave the gate sharp.
const UPLOAD_FILE     = '/api/upload-file';
const UPLOAD_FROM_URL = '/api/upload-from-url';

export const uploadFileUrl    = ctx => UPLOAD_FILE + qs(ctx);
export const uploadFromUrlUrl = ctx => UPLOAD_FROM_URL + qs(ctx);

// The refusals these two routes hand back are meant to be READ -- T1556's gate
// says which field a role may not add files to, and T1223's cap says the size
// limit. `new Error(await res.text())` puts the JSON envelope in front of that
// sentence, and every caller then slices the first 60-80 characters for a
// toast, so the part that got cut was the part worth showing. Unwrap `detail`
// first; anything unparseable falls back to the raw body, which is what the
// callers used to show anyway.
export async function uploadError(res) {
  let raw = '';
  try { raw = await res.text(); } catch { /* body already consumed or gone */ }
  try {
    const d = JSON.parse(raw)?.detail;
    if (typeof d === 'string' && d) return new Error(d);
  } catch { /* not JSON -- fall through to the raw body */ }
  return new Error(raw || `Upload failed (${res.status})`);
}

// T1959: the "Add attachment" dialog stays open only when something did NOT go
// in, so its message has to say WHICH file -- the ones that worked are already
// in the field behind it. One line per failed file (rendered with pre-line).
export function failedUploadNote(failed) {
  return failed
    .map(f => `Not uploaded: ${f.name} -- ${String(f.message || '').slice(0, 80)}`)
    .join('\n');
}

// T2322: what the attachment dialogs show while a file is on its way (apiFetch's
// onUploadProgress). Files reach 600 MB, so a spinner alone reads as a hang.
// At 100% the bytes are sent but the server is still handing them to storage.
export function uploadProgressText(loaded, total) {
  if (!total) return null;
  const mb = n => (n / (1024 * 1024)).toFixed(n < 10 * 1024 * 1024 ? 1 : 0);
  if (loaded >= total) return `Saving ${mb(total)} MB...`;
  return `${Math.floor((loaded / total) * 100)}% · ${mb(loaded)} of ${mb(total)} MB`;
}

// How long a just-uploaded attachment stays lit; keep in sync with
// @keyframes edabloFresh in index.css.
export const FRESH_MS = 2000;
