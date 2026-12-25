// SPDX-License-Identifier: AGPL-3.0-or-later
// Single source of truth for "did an optimistic write DEFINITELY fail?".
//
// Optimistic cell writes (checkbox toggle, inline edit, multiSelect/collaborators/
// attachment patch) apply the new value locally, then PATCH. When the PATCH promise
// rejects we must NOT blindly revert + toast: most rejections are UNCERTAIN — the
// write very often committed server-side and only the *response* was lost.
//
// Uncertain (keep optimistic value, stay quiet — the Db-offline overlay already owns
// the "Reconnecting… your work is safe" UX):
//   - AbortError            navigation/unmount aborted the in-flight fetch (no .status)
//   - timeout               apiFetch timeout          (err.isTimeout / err.isDbError)
//   - network               fetch refused/DNS/offline (err.isNetworkError, no .status)
//   - 502 / 503 / 504       backend restart/proxy blip (err.isDbError, status >= 500)
//   - "Connection interrupted"  empty/unparseable body on SIGKILL mid-stream (isDbError)
//
// Definite (the server actively rejected the write → revert + surface the error):
//   - 400 / 403 / 404 / 422 real 4xx from our backend (validation, permission, missing)
//   (401 never reaches here — apiGet/apiPatch redirect to login and return null.)
//
// See client.js apiFetch/_throwApiError for where these error shapes are set.
export function isDefiniteWriteFailure(err) {
  return !!err
    && typeof err.status === 'number'
    && err.status >= 400 && err.status < 500
    && !err.isDbError;
}

// T1000 S3: a write that ended in a timeout, a dropped connection or a gateway
// error was NOT necessarily rejected. A >=200-row Baserow batch routinely
// outlives the client's patience and commits anyway -- so "the request failed"
// and "the data did not change" are different statements, and only the second
// one justifies rolling optimistic values back. Anything with an explicit
// status from our own API (422 validation, 403 permission) IS a real refusal.
export const isWriteOutcomeUncertain = (err) =>
  !!(err?.isTimeout || err?.isNetworkError || [502, 503, 504].includes(err?.status));
