// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pendingLinkWrites.js
// Module-level counter for in-flight link_row WRITE operations. Mirrors
// state/pendingInserts.js.
//
// Why (T292): grid link edits do NOT go through patchCell -- LinkedRecordCell
// (and LinkedViewWidget) write the link relation on their own, so they never
// bumped useTableData's pendingPatchRef. That left the SSE replace-refetch
// (useTableData, "SSE: re-fetch data when Baserow fires a change event") free
// to fire mid-round-trip, blow away the optimistic chip with pre-write server
// truth, and only restore it on the NEXT event. On screen: chip appears ->
// disappears -> appears again (the maintainer, Raw Data, 2026-07-30).
//
// WHICH write: since T307/T654 every surface above the api layer batches its
// deltas through api/baserow.js `batchBrLinks` (directly or via
// hooks/useLinkBatch.js) -- one request per burst of picker clicks, never one
// per click. The single-shot helpers next to it in api/baserow.js have no
// caller left; `scripts/test_link_writes_batched.cjs` is what keeps it that way.
//
// The counter is incremented in the api layer rather than at the call sites, so
// every present and future caller of the link-write endpoints is covered for
// free -- the batch path included.
//
// SETTLE_MS: after the LAST write resolves the window stays open a few frames,
// so a SEQUENCE of writes reads as one busy period. LinkedRecordCell's `replace`
// runs remove -> await -> add; without the tail the counter would touch 0
// between them and an SSE effect scheduled in that gap could still slip a
// refetch through -- landing exactly on the server's genuine "link removed, not
// yet re-added" state. Timestamp, not a timer: nothing to leak, and N concurrent
// writes can never strand the counter above zero.
const SETTLE_MS = 120;
let _count = 0;
let _settleUntil = 0;

export const incPendingLinkWrite = () => { _count++; };
export const decPendingLinkWrite = () => {
  _count = Math.max(0, _count - 1);
  if (_count === 0) _settleUntil = Date.now() + SETTLE_MS;
};
export const hasPendingLinkWrite = () => _count > 0 || Date.now() < _settleUntil;
