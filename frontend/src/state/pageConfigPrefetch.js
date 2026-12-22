// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pageConfigPrefetch.js -- T1580: start the page config BEFORE the auth
// round trip finishes.
//
// The boot chain is sequential by construction: <Protected> renders a spinner
// until /api/auth/me resolves, so InterfacePage -- and therefore the page config
// -- cannot even be requested until that returns. The audit measured 1.3-2.2 s to
// first data with every API call itself under 200 ms: the cost is the CHAIN, not
// the server.
//
// This starts the config request from the entry module, in parallel with /me,
// and hands the promise to usePageEditor when it mounts.
//
// THE TRAP, and why the URL is compared rather than assumed: `withDraft()` reads
// a sessionStorage flag that AuthContext.syncInterfaceMode may FLIP once /me
// resolves -- a designer returning to a tab in Designer mode reads the DRAFT
// namespace, everyone else reads live. A prefetch necessarily guesses that flag
// before /me has spoken. So the consumer takes the prefetched promise only when
// the URL it would have requested is byte-identical to the one that was
// prefetched; when the flag flipped, the guess is dropped and the normal fetch
// runs. Wrong guess costs one request, never a wrong config -- which is the only
// acceptable trade here, because the wrong config is the designer's own page
// showing them live content and looking like lost work.
//
// A prefetch is consumed ONCE (delete on take): a later navigation to the same
// page must ask again, or a save in between would be invisible.
import { withDraft } from './interfaceView';

const inflight = new Map();

/** Fire the request. Errors resolve to null -- the caller falls back to apiGet,
 *  which owns the 401 redirect and the offline reporting. A background prefetch
 *  must never be the thing that navigates the user to /login. */
export function prefetchPageConfig(url) {
  if (!url || inflight.has(url)) return;
  inflight.set(url, fetch(url, { credentials: 'include', cache: 'no-cache' })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null));
}

/** Take the promise if it was for exactly this URL. */
export function takePrefetchedPageConfig(url) {
  const p = inflight.get(url);
  if (p) inflight.delete(url);
  return p || null;
}

// The app is served under /panel and every path that is not a known system route
// is a page id (App.jsx: "Everything else loads InterfacePage"). Only the shapes
// that can BE a page id are prefetched; anything else is left alone.
const NOT_A_PAGE = new Set(['login', 'invite', 'f', 'workspace', 'home', '']);

export function pageIdFromPath(pathname) {
  const seg = String(pathname || '').replace(/^\/panel/, '').split('/').filter(Boolean);
  if (seg.length !== 1) return null;                 // '/', '/workspace/databases', '/f/<token>'
  const id = seg[0];
  if (NOT_A_PAGE.has(id) || !/^[A-Za-z0-9_-]+$/.test(id)) return null;
  return id;
}

/** The page config, from the prefetch when it was for exactly this URL, else
 *  freshly. The URL is built HERE so there is one spelling of it: the prefetch in
 *  main.jsx and the hook must agree byte for byte or the comparison above is
 *  theatre. `fetcher` is passed in rather than imported to keep this module out of
 *  the api client's graph -- it runs from the entry, before anything else. */
export function loadPageConfig(pageId, fetcher) {
  const url = withDraft(`/api/page-config/${encodeURIComponent(pageId)}`);
  const pre = takePrefetchedPageConfig(url);
  return pre ? pre.then((d) => d ?? fetcher(url)) : fetcher(url);
}
