// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useOpenRecord.js
// Single dispatcher for the `edablo:open-record` window event.
//
// It stamps the current record-modal nesting depth (useRecordModalDepth, which
// is 1-based: 0 = page / not inside any record surface, k >= 1 = rendered inside
// the record surface at stack index k-1) onto the event as `sourceDepth`.
//
// RecordHostStack uses `sourceDepth` for LEVEL-BASED stacking (T250): an open
// from depth k truncates the stack to k entries and appends, so each level
// holds at most one child overlay (row-switching in any widget of a surface
// swaps the child) and only clicks from inside the child nest deeper. Routing
// every dispatcher through this hook means the depth stamp can't be forgotten
// on a per-call basis (an unstamped open reads as page-level depth 0 and would
// truncate the very surface it came from).

// T1484: this is now the ONLY sender of the event. utils/openRecord used to be a
// second one, and its `sourceDepth = 0` default was never overridden by any of
// its ten call sites -- so six widgets truncated the record stack they were
// rendered inside. That file is now a pure builder (openRecordDetail) and every
// open, from a widget or from global chrome, goes through here.
import { useCallback } from 'react';
import { useRecordModalDepth } from '../context/RecordModalStack';
import { openRecordDetail } from '../utils/openRecord';

export default function useOpenRecord() {
  const sourceDepth = useRecordModalDepth();
  return useCallback((detail) => {
    // Normalizing here rather than at the call sites is the point: the guard
    // ("no table or row -> send nothing") and the T1410 widgetId rule used to
    // live in the other dispatcher, so callers that reached this one were the
    // ones without them.
    const d = openRecordDetail(detail);
    if (!d) return;
    window.dispatchEvent(new CustomEvent('edablo:open-record', {
      detail: { ...d, sourceDepth },
    }));
  }, [sourceDepth]);
}
