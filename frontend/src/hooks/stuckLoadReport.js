// SPDX-License-Identifier: AGPL-3.0-or-later
// Stuck-load telemetry for the grid's table load (switch-hang triage, 2026-07-03).
// GlitchTip sees thrown exceptions and (since c4297937) main-thread stalls — but a
// load that silently never completes (columns never ready) throws nothing and blocks
// nothing, so it needs a marker of its own.
//
// T1028: the delay sits ABOVE the request timeout (STUCK_AFTER_MS = DEFAULT_TIMEOUT_MS
// + 6s). The old 12s literal fired UNDER it, i.e. on loads the app was still going to
// resolve — which is every slow link; both events from that era (2026-08-12/14, issue
// 95) were a blipping client link on an idle server. The payload says what the load was
// DOING, so a hang (fetch/aborted with the tab visible) is separable from a throttled
// background tab or a stalled connection.
//
// T1351: lives in its own module because useTableData.jsx sits at its size cap, and
// this block has a clean seam — it reads nothing from the hook except what it is
// handed. `legs` was added here after the 2026-09-02 event: `phase:'fetch'` said the
// load's Promise.all never returned but not WHICH of its three parallel legs was
// missing, and establishing that from the server journal cost one log window per leg.
import { Sentry } from '../observability/sentry';

/** Report a load that never made its columns ready. `snapshot()` is called at
 *  fire time (not at schedule time) so the payload describes the state that is
 *  actually stuck. Telemetry must never break the app -> everything is swallowed. */
export function reportStuckLoad(snapshot) {
  try {
    const s = snapshot();
    Sentry.captureMessage('raw-load-stuck', {
      level: 'warning',
      // One issue for good, same reason as ui-longtask (T1133): the grouping stack is
      // minified and release-dependent, so an unpinned marker splits into a fresh
      // issue every deploy.
      fingerprint: ['raw-load-stuck'],
      extra: {
        ...s,
        path: (typeof window !== 'undefined' && window.location?.pathname) || null,
        visibility: (typeof document !== 'undefined' && document.visibilityState) || null,
      },
    });
  } catch { /* telemetry must never break the app */ }
}
