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

import { useEffect, useState } from 'react';
import { versionStatus } from '../state/versionStatus';
import { openStream } from '../state/streamReconnect';   // T2569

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

  useEffect(() => {
    // First connect is not a RECONNECT: on mount the app has already collected
    // its jobs, and firing here would double every start-up.
    let hadDrop = false;
    // T2569: reconnecting (and cancelling a pending retry on unmount, T1431) is
    // state/streamReconnect.js, shared by all streams.
    const stream = openStream({
      url: '/api/sse/global',
      baseMs: 5000,
      onOpen: () => {
        try { console.info('[edablo-publish] global SSE connected'); } catch { /* noop */ }
        if (hadDrop) {
          hadDrop = false;
          window.dispatchEvent(new CustomEvent(CONNECTION_RESTORED));
        }
      },
      onDrop: () => {
        try { console.info('[edablo-publish] global SSE dropped'); } catch { /* noop */ }
        hadDrop = true;
      },
      listen: (es) => {
        es.addEventListener('app_update', (e) => {
          try { const data = JSON.parse(e.data); setVersion(data.version ?? null); } catch (_) {}
          setUpdateAvailable(true);
          versionStatus.markAvailable();   // surface via the Topbar VersionPill (banner retired)
        });

        es.addEventListener('proposal', () => {
          window.dispatchEvent(new CustomEvent(AI_PROPOSAL_EVENT));
        });
      },
    });
    return () => stream.close();
  }, []);

  const dismiss = () => setUpdateAvailable(false);
  const reload  = () => window.location.reload();

  return { updateAvailable, version, dismiss, reload };
}
