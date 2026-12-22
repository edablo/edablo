// SPDX-License-Identifier: AGPL-3.0-or-later
// T2448 p3: saved views are written with the rev the last read/write answered (baseRev). A stale write
// answers 409 and is NOT retried blindly: the person is told and the stored views are re-read.
// T2417 follow-up (release review): the rev is kept PER TABLE. One {tid, rev} for the page let the
// late answer of the previous table's save (sent on a table switch) overwrite the new table's rev,
// so the next save on the new table went out without baseRev and skipped the stale check.
import { apiGet, apiPut } from '../api/client';

const revOf = (d) => (Number.isInteger(d?.rev) ? d.rev : null);

// ref: { current: { byTid: { [tid]: rev } } } -- created on first use, whatever the ref held before.
function revs(ref) {
  if (!ref.current || typeof ref.current.byTid !== 'object' || ref.current.byTid === null) ref.current = { byTid: {} };
  return ref.current.byTid;
}

// Returns the PUT promise; onStale(views) gets the re-read list after a 409.
export function putSavedViews(ref, tid, envelope, { onOk, onFail, onStale }) {
  const known = revs(ref)[tid];
  const baseRev = Number.isInteger(known) ? known : undefined;
  return apiPut(`/api/raw/tables/${tid}/saved-views`, baseRev === undefined ? envelope : { ...envelope, baseRev })
    .then((d) => { const m = revs(ref); m[tid] = revOf(d) ?? m[tid] ?? null; onOk(); })
    .catch((e) => {
      onFail(e);
      if (e?.status !== 409) return;
      apiGet(`/api/raw/tables/${tid}/saved-views`).then((d) => {
        revs(ref)[tid] = revOf(d);
        if (d && Array.isArray(d.views)) onStale(d);
      }).catch(() => {});
    });
}
export const noteViewsRev = (ref, tid, d) => { revs(ref)[tid] = revOf(d); };
