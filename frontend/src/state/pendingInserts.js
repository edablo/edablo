// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pendingInserts.js
// Module-level counter for in-flight row INSERT operations.
// useRowOps increments on optimistic add, decrements on resolve (success or error).
// useTableData's SSE effect reads hasPendingInsert() to skip re-fetch while the
// tmp row is live — prevents the SSE pipeline from wiping the optimistic row before
// the POST response comes back and swaps it to a real ID.
let _count = 0;
export const incPendingInsert = () => { _count++; };
export const decPendingInsert = () => { _count = Math.max(0, _count - 1); };
export const hasPendingInsert = () => _count > 0;
