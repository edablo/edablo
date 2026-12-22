// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/lazyWithReload.js
// T1138: React.lazy for chunks that can VANISH under an open tab.
//
// A deploy replaces frontend/dist wholesale (edablo-deploy-dev: mv dist -> dist.old,
// mv dist.new -> dist, rm -rf dist.old), so every hashed asset the previous build
// emitted stops existing the moment the swap lands. A tab that loaded the OLD index
// still holds the OLD chunk names, and the next lazy boundary the user touches asks
// for a filename the server no longer has. The same ticket carries the previous
// builds' assets forward so this stops being the normal case; this file is the
// backstop for the window retention cannot cover -- a tab older than the retention
// days, an intermediary serving a stale index, a fetch that simply got lost.
//
// THREE shapes arrive here, and only one of them is a rejection:
//   * the import REJECTS   -> 404, wrong MIME, or the chunk throws while evaluating,
//     with nobody having claimed the error.
//   * the import RESOLVES to `undefined` -> the chunk failed to load and main.jsx
//     already owns it: Vite's preload helper fires `vite:preloadError`, the listener
//     calls preventDefault() and location.reload(), and the helper then swallows the
//     error instead of rethrowing. This is the expected stale tab (T2293: a 404 on a
//     build older than retention), so it is reported as a WARNING under its own
//     message and fingerprint.
//   * the import RESOLVES to a module with no `default` -> a bug in our code, and an
//     error. Unguarded, either resolved shape ends in React's lazy initializer throwing
//     "Cannot read properties of undefined (reading 'default')" during render, with
//     ZERO application frames in the stack (GlitchTip issue 102), and a plain .catch()
//     never sees it -- which is why the check is on the RESOLVED value too.
//
// Recovery is ONE reload, never a retry loop. The one-shot has to survive the reload
// it triggers, so it lives in sessionStorage. A loop cycles in seconds, so a second
// failure inside RETRY_WINDOW_MS is real and gets rethrown to the error boundary,
// while a second deploy ten minutes later is a fresh event and legitimately earns its
// own reload. The error is reported to GlitchTip BEFORE either branch: a recovery that
// also silenced the signal would make "no new 'reading default' events" mean nothing.

import { lazy } from 'react';
import { versionStatus } from '../state/versionStatus';
import { Sentry } from '../observability/sentry';

const RETRY_KEY = 'edablo_chunk_reload_at';
const RETRY_WINDOW_MS = 60000;

// Storage can throw (private mode, blocked cookies). Failing to read the stamp means
// "not reloaded yet", which costs at most one extra reload; failing CLOSED here would
// disable the recovery entirely for exactly the users least able to work around it.
function recentlyReloaded() {
  try {
    const at = Number(sessionStorage.getItem(RETRY_KEY)) || 0;
    return at > 0 && Date.now() - at < RETRY_WINDOW_MS;
  } catch {
    return false;
  }
}

function stampReload() {
  try {
    sessionStorage.setItem(RETRY_KEY, String(Date.now()));
  } catch {
    // No stamp means the loop guard is gone, but the reload itself still helps and
    // the browser's own reload throttling is the floor. Nothing to do here.
  }
}

/**
 * Drop-in replacement for React.lazy at every dynamic-import boundary in the app.
 * @param {() => Promise<any>} factory the same `() => import('./X')` React.lazy takes
 * @param {string} label short name for the chunk, used as the GlitchTip tag
 */
export default function lazyWithReload(factory, label = 'chunk') {
  return lazy(() => {
    let stale = false;
    return Promise.resolve()
      .then(factory)
      .then((mod) => {
        if (mod === undefined) {
          stale = true;
          throw new Error(`stale chunk "${label}": reload`);
        }
        if (!mod || typeof mod.default === 'undefined') {
          throw new Error(`lazy chunk "${label}" resolved without a default export`);
        }
        return mod;
      })
      .catch((err) => {
        const spent = recentlyReloaded();
        try {
          Sentry.captureException(err, {
            tags: { chunk: label, chunk_recovery: spent ? 'rethrown' : 'reload' },
            // Pinned: the stack is minified and changes every build (T1133).
            ...(stale ? { level: 'warning', fingerprint: ['stale-chunk', label] } : {}),
          });
        } catch {
          // Reporting must never be the reason the user is left on a broken screen.
        }
        if (spent) throw err;
        stampReload();
        versionStatus.markForced();
        // Never settles ON PURPOSE: markForced() raises the blocking overlay and reloads
        // the tab a beat later, so the last thing on screen is the Suspense fallback
        // under that overlay -- not an error card the user is given no way to act on.
        return new Promise(() => {});
      });
  });
}
