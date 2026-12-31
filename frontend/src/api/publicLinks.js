// SPDX-License-Identifier: AGPL-3.0-or-later
// api/publicLinks.js — T831 public form links.
// Authed surface (mint/list/revoke) rides the normal client; the public
// surface (/api/public-form) is token-only — the server ignores cookies there.
import { apiGet, apiPost, resolveErrPayload } from './client';
import { readSessionRaw, writeSessionRaw } from '../utils/storage';

export const createPublicLink = (payload) => apiPost('/api/public-links', payload);

export const listPublicLinks = (tableId, rowId = null, mode = 'update') =>
  apiGet(`/api/public-links?tableId=${encodeURIComponent(tableId)}` +
         (rowId != null ? `&rowId=${encodeURIComponent(rowId)}` : '') +
         `&mode=${encodeURIComponent(mode)}`);

export const revokePublicLink = (id) => apiPost(`/api/public-links/${id}/revoke`);

// T2638: submissions per day of a link that exists; '' = back to the default.
export const setLinkMaxPerDay = (id, maxPerDay) =>
  apiPost(`/api/public-links/${id}/max-per-day`, { maxPerDay });

// T2733: set, change or ('') remove the password of a link that exists.
export const setLinkPassword = (id, password) =>
  apiPost(`/api/public-links/${id}/password`, { password });

// Field candidates for the mint UI -- computed server-side by the same rules
// the mint endpoint enforces, so the modal never mirrors backend type sets.
export const listPublicLinkFields = (tableId) =>
  apiGet(`/api/public-links/fields?tableId=${encodeURIComponent(tableId)}`);

// Public endpoints ride a RAW fetch (credentials included, so a require-login
// link can see the panel session cookie): the shared client redirects EVERY
// 401 to /panel/login with no return path, which must never hijack the public
// page -- it renders its own sign-in screen with a ?next= back-link instead.
// T2733: the note the server gave for the right password, per link, for this browser tab.
const noteKey = (token) => `edablo_form_unlock_${token}`;
const notes = {};   // the same, where the browser keeps no storage
function noteOf(token) {
  const note = notes[token] || readSessionRaw(noteKey(token), '');
  return note ? { 'X-Form-Unlock': note } : {};
}

async function pubFetch(path, opts = {}) {
  const { headers, ...rest } = opts;
  const res = await fetch(path, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...headers },
    ...rest,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const d = data?.detail;
    // T1596: a 422 body is language-agnostic {code, params} (T34 S3) -- either
    // ONE for the whole submission or a per-field map of them. Resolve to
    // sentences HERE, through the resolver the authed channel uses, so the
    // visitor never meets a raw code and PublicFormBody sees one shape from
    // both channels. Anything else (a bare string, a non-422) is passed through
    // exactly as before.
    // Not gated on 422: the submit path answers 502 with the same envelope
    // when the write itself fails, and that sentence has a stranger reading it too.
    const single = d && typeof d === 'object' && typeof d.code === 'string';
    const msg = single ? (resolveErrPayload(d) || `HTTP ${res.status}`)
                       : (typeof d === 'string' ? d : `HTTP ${res.status}`);
    const err = new Error(msg);
    err.status = res.status;
    if (single) err.code = d.code;   // T2638: a refused challenge is renewed, not shown
    if (res.status === 401 && d && typeof d === 'object' && d.loginRequired) err.loginRequired = true;
    if (res.status === 401 && d?.passwordRequired) err.passwordRequired = true;   // T2733
    if (single) err.fieldErrors = { _general: msg };
    else if (res.status === 422 && d && typeof d === 'object') {
      const resolved = {};
      for (const [k, v] of Object.entries(d)) resolved[k] = resolveErrPayload(v) ?? String(v);
      err.fieldErrors = resolved;
    }
    throw err;
  }
  return data;
}

export const getPublicForm = (token) => pubFetch(`/api/public-form/${encodeURIComponent(token)}`, { headers: noteOf(token) });
export const getFormChallenge = (token) => pubFetch(`/api/public-form/${encodeURIComponent(token)}/challenge`, { headers: noteOf(token) });

export async function unlockPublicForm(token, password) {
  const { unlock } = await pubFetch(`/api/public-form/${encodeURIComponent(token)}/unlock`, {
    method: 'POST', body: JSON.stringify({ password }),
  });
  notes[token] = unlock || '';
  writeSessionRaw(noteKey(token), unlock || '');
}

// T1533: the public channel's OWN upload door -- token-authorised, never the
// role-gated /api/upload-file (see backend/router_public_upload.py for why).
// Raw fetch, not pubFetch: this body is multipart, so it must not carry the JSON
// content-type pubFetch sets for every other call on this surface.
export async function uploadPublicFormFile(token, file, field, proof) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('field', field);
  const res = await fetch(`/api/public-form/${encodeURIComponent(token)}/upload`,
                          { method: 'POST', credentials: 'include', body: fd,
                            headers: { 'X-Form-Proof': proof, ...noteOf(token) } });   // T2638
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const d = data?.detail;
    const err = new Error(typeof d === 'string' ? d : (resolveErrPayload(d) || `HTTP ${res.status}`));
    err.status = res.status;
    err.code = d?.code;
    if (d?.passwordRequired) err.passwordRequired = true;
    throw err;
  }
  return data;
}

// `info` is the trap of T2638: empty unless something filled a box nobody can see.
export const submitPublicForm = (token, values, info, proof) =>
  pubFetch(`/api/public-form/${encodeURIComponent(token)}`, {
    method: 'POST', body: JSON.stringify({ values, info, proof }), headers: noteOf(token),
  });

// T941 (child of epic T940): authed designer preview of the PUBLIC render.
// Same payload shape as getPublicForm, built by the same server-side
// projection, namespace = the designer's draft; submit is a REAL create
// through the same write path a link submit takes. Rides the normal authed
// client, so 422 arrives as err.fieldErrors exactly like pubFetch delivers.
export const getPublicFormPreview = (tableId, formId, draft = true) =>
  apiGet(`/api/public-form-preview?tableId=${encodeURIComponent(tableId)}` +
         `&formId=${encodeURIComponent(formId)}&draft=${draft ? 1 : 0}`);

export const submitPublicFormPreview = (tableId, formId, values, draft = true) =>
  apiPost('/api/public-form-preview', { tableId, formId, values, draft });
