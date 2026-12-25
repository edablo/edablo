// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFileLinks.js -- T2615: keep the file links of an open page alive.
import { useEffect, useSyncExternalStore } from 'react';
import { apiFetch } from '../api/client';
import { dueSources, sourceFailed, noteFileLinks, subscribeFileLinks, fileLinksVersion } from '../state/fileLinks';

const TICK_MS = 60_000;
const AT_ONCE = 2;   // a page with many tables must not ask for all of them in one second

/** Draw again when the links were renewed (a picture that loads later needs the new one). */
export const useFileLinks = () => useSyncExternalStore(subscribeFileLinks, fileLinksVersion);

async function repeat({ key, path, body }) {
  try {
    // apiFetch, not apiGet: a background request must not send anybody to the sign-in page.
    const res = await apiFetch(path, { noOfflineReport: true,
      ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}) });
    if (!res.ok) sourceFailed(key, [401, 403, 404, 410].includes(res.status));
    else {
      sourceFailed(key, true);   // noted again below, unless the answer holds no files any more
      noteFileLinks(await res.json(), { path, body });
    }
  } catch { sourceFailed(key, false); }   // offline or slow: asked again in 2 minutes
}

/** Mounted once, in Layout. A hidden tab waits; it renews the moment it is looked at. */
export function useFileLinkRenewal() {
  useEffect(() => {
    let alive = true;
    let running = false;
    const run = async () => {
      if (running || document.visibilityState === 'hidden') return;
      running = true;
      try {
        const queue = dueSources();
        const worker = async () => { while (alive && queue.length) await repeat(queue.shift()); };
        await Promise.all(Array.from({ length: AT_ONCE }, worker));
      } finally { running = false; }
    };
    const timer = setInterval(run, TICK_MS);
    document.addEventListener('visibilitychange', run);
    window.addEventListener('focus', run);
    return () => {
      alive = false;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', run);
      window.removeEventListener('focus', run);
    };
  }, []);
}
