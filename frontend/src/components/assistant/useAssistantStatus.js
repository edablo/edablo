// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/useAssistantStatus.js -- T2108: one shared read of
// GET /api/ai-builder/assistant/status for the Topbar button and the panel.
//
// Shared rather than per-component so the counter in the panel and the
// button's visibility can never disagree, and so the button (on every page)
// costs one request per page load rather than one per remount. The panel calls
// refreshAssistantStatus() after each message; a `usage` event in the stream
// patches the counter immediately without a request.
import { useEffect, useSyncExternalStore } from 'react';
import { getAssistantStatus } from '../../api/assistant';
import { getAssistantMode } from './assistantState';

let _state = { status: null, error: null, loaded: false };
let _inflight = null;
const _subs = new Set();
const _emit = () => _subs.forEach(fn => fn());

function _set(patch) { _state = { ..._state, ...patch }; _emit(); }

/** Re-read /status for the person's chosen mode (T2134: the counter is per mode). */
// A read already in flight for the SAME mode is shared; a read for another mode
// (the person just switched) supersedes it, and the older answer is dropped.
let _inflightMode;
let _seq = 0;
export function refreshAssistantStatus() {
  const mode = getAssistantMode();
  if (_inflight && _inflightMode === mode) return _inflight;
  const my = ++_seq;
  _inflightMode = mode;
  _inflight = getAssistantStatus(mode)
    .then(status => { if (my === _seq) _set({ status, error: null, loaded: true }); })
    .catch(error => { if (my === _seq) _set({ error, loaded: true }); })
    .finally(() => { if (my === _seq) _inflight = null; });
  return _inflight;
}

/** Counter update from the stream's `usage` event. */
export function patchAssistantUsage(u) {
  if (!_state.status || !u) return;
  const keep = Object.fromEntries(['used', 'limit', 'scope', 'counts', 'budget'].filter(k => u[k] !== undefined).map(k => [k, u[k]]));
  _set({ status: { ..._state.status, ...keep } });
}

/** The status read says why the assistant cannot be used, or null. */
export function blockedReason(st) {
  const { status, error } = st;
  if (error) return error.code || 'internal';
  if (!status) return null;
  if (status.enabled === false) return status.reason || 'disabled';
  if (status.limit != null && status.used >= status.limit) return 'limit';
  // T2134: the ONE monthly budget both modes share (T2109) -- 100% stops both.
  if (status.budget?.limit != null && status.budget.pct >= 100) return 'budget';
  return null;
}

/** `delayMs`: the Topbar button waits (T2525) -- it is an extra on every page, and its
 *  read competed with the page's own data. The panel and the start screen ask at once. */
export default function useAssistantStatus(active, delayMs = 0) {
  const st = useSyncExternalStore(
    (fn) => { _subs.add(fn); return () => _subs.delete(fn); },
    () => _state,
  );
  useEffect(() => {
    if (!active || _state.loaded) return undefined;
    if (!delayMs) { refreshAssistantStatus(); return undefined; }
    const h = setTimeout(() => { if (!_state.loaded) refreshAssistantStatus(); }, delayMs);
    return () => clearTimeout(h);
  }, [active, delayMs]);
  return st;
}
