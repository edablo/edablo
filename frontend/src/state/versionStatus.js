// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect } from 'react';

// "A newer build is being served than the one this tab loaded" — detected from the
// build version in /api/health (DbHealthContext) once a publish/deploy lands, or from
// an app_update SSE event (useAppSSE). Two outcomes, chosen by the publisher:
//   * GENTLE (default)  -> markAvailable(): a bottom toast (UpdateToast) offers
//     "refresh now" and returns after a short snooze; the new build also lands on the
//     next natural reload / app open.
//   * FORCED            -> markForced(): a blocking blurred overlay (ForceReloadOverlay)
//     covers the screen and the tab auto-reloads after a short beat — no user choice.
//     Used when stale content must not linger (e.g. a permissions fix). Forced wins over
//     gentle. First detection of each wins; the flags clear once the tab reloads onto the
//     new version. Per browser tab.

const FORCE_RELOAD_MS = 1800;   // show the blocking overlay briefly, then reload

let _state = { available: false, forced: false };
let _forceTimer = null;
const listeners = new Set();
const emit = () => listeners.forEach(l => { try { l(); } catch { /* noop */ } });

export const versionStatus = {
  get: () => _state,
  isAvailable: () => _state.available,
  isForced: () => _state.forced,
  markAvailable() {
    if (_state.available || _state.forced) return;   // forced supersedes; first wins
    _state = { ..._state, available: true };
    emit();
  },
  markForced() {
    if (_state.forced) return;                        // first forced wins
    _state = { available: false, forced: true };      // overlay replaces the pill
    emit();
    if (_forceTimer) return;
    _forceTimer = setTimeout(() => { window.location.reload(); }, FORCE_RELOAD_MS);
  },
  refreshNow() { window.location.reload(); },
};

export function useVersionStatus() {
  const [, force] = useState(0);
  useEffect(() => {
    const fn = () => force(n => n + 1);
    listeners.add(fn);
    return () => { listeners.delete(fn); };
  }, []);
  return { available: _state.available, forced: _state.forced };
}
