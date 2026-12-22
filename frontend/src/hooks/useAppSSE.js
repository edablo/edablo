// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useAppSSE.js
// Listens to global SSE stream for app-level events.
// Handles:
//   - app_update      → "new version available" banner (a new build is served)
//   - proposal        → a new AI proposal exists in this tenant (T2149); re-sent as
//                       AI_PROPOSAL_EVENT for AiProposalNotifier.
//
// Usage:
//   const { updateAvailable, dismiss } = useAppSSE();

import { useEffect, useState, useRef } from 'react';
import { versionStatus } from '../state/versionStatus';

// T1116 S6: the event that says "this tab can hear the server again".
// A background write that dies while the tab is offline is reported by
// jobWatcher.resumeActiveJobs -- but that ran ONCE, on mount, so a tab that
// stayed open through the outage never learned what happened: watchJob gives up
// after 5 minutes of failed polls and reports `unknown`, and the real ending
// (error / interrupted) sat unacknowledged in the job row until someone
// reloaded. This stream is the only thing in the app that already knows the
// connection came back, so it is the one that says so.
export const CONNECTION_RESTORED = 'edablo:connection-restored';
export const AI_PROPOSAL_EVENT = 'edablo:ai-proposal';

export function useAppSSE() {
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const [version, setVersion] = useState(null);
  const esRef = useRef(null);

  useEffect(() => {
    // First connect is not a RECONNECT: on mount the app has already collected
    // its jobs, and firing here would double every start-up.
    let hadDrop = false;
    // T1431: the reconnect is a five-second TIMER, and until now nothing cancelled
    // it. Unmount closed the socket that had already dropped and left the timer
    // armed, so a logout inside that window opened a fresh stream for a session
    // that no longer exists -- one nobody would ever close, because the hook that
    // owns `esRef` is gone. `stopped` also keeps a late timer from building an
    // EventSource after the component is unmounted.
    let retry = null;
    let stopped = false;
    function connect() {
      if (stopped) return;
      const es = new EventSource('/api/sse/global');

      es.onopen = () => {
        try { console.info('[edablo-publish] global SSE connected'); } catch { /* noop */ }
        if (hadDrop) {
          hadDrop = false;
          window.dispatchEvent(new CustomEvent(CONNECTION_RESTORED));
        }
      };

      es.addEventListener('app_update', (e) => {
        try { const data = JSON.parse(e.data); setVersion(data.version ?? null); } catch (_) {}
        setUpdateAvailable(true);
        versionStatus.markAvailable();   // surface via the Topbar VersionPill (banner retired)
      });

      es.addEventListener('proposal', () => {
        window.dispatchEvent(new CustomEvent(AI_PROPOSAL_EVENT));
      });

      es.onerror = () => {
        try { console.info('[edablo-publish] global SSE dropped'); } catch { /* noop */ }
        hadDrop = true;
        es.close();
        if (stopped) return;
        retry = setTimeout(connect, 5000);
      };

      esRef.current = es;
    }

    connect();
    return () => {
      stopped = true;
      if (retry) { clearTimeout(retry); retry = null; }
      esRef.current?.close();
    };
  }, []);

  const dismiss = () => setUpdateAvailable(false);
  const reload  = () => window.location.reload();

  return { updateAvailable, version, dismiss, reload };
}
