// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aiProposalPending.js -- T2150 (Ś-5): how many AI proposals wait for review.
//
// A proposal the connector filed while the panel was closed had no door: the toast is
// ephemeral and /ai-proposals was in no menu. AiProposalNotifier already asks the
// server about `proposed` rows (SSE-driven, with a poll fallback), so it also writes
// the count here, and the Workspace entry and the assistant icon read it. One writer,
// two readers, no second request.
import { useSyncExternalStore } from 'react';

let _count = 0;
const _subs = new Set();

export function setPendingProposals(n) {
  const v = Math.max(0, Number(n) || 0);
  if (v === _count) return;
  _count = v;
  _subs.forEach(fn => fn());
}

export function usePendingProposals() {
  return useSyncExternalStore(
    (fn) => { _subs.add(fn); return () => _subs.delete(fn); },
    () => _count,
  );
}

/** "9+" past nine: the badge says "something waits", not how much. */
export const badgeText = (n) => (n > 9 ? '9+' : String(n));
