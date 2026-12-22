// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1957: take the user back to the panel URL they asked for after signing in.
 *
 * A record link from a mail/Trello/Telegram notification opened while logged out
 * used to land on /login and then on the first menu page, because nothing carried
 * the requested URL across the sign-in. It now travels as /login?next=<path>.
 *
 * `next` is ALWAYS an in-router path (no /panel basename) and Login navigates
 * to it only after safeNext() accepted it -- a single leading '/', no '//' or
 * backslash (protocol-relative), no scheme, no whitespace/control characters.
 * Anything else falls back to the first page, so a crafted link cannot turn the
 * sign-in into an open redirect. Visibility is not decided here: the target page
 * applies its usual no-access behaviour once the user is signed in.
 */

// BrowserRouter basename -- a pathname from window.location still carries it.
const BASENAME = '/panel';

// Routes that make no sense to come back to: the sign-in itself (a loop) and the
// invite flow (a one-time token for someone who is not signed in yet).
const NO_RETURN = [/^\/login(\/|\?|$)/, /^\/invite\//];

const MAX_LEN = 2000;

/** In-router path the user may be sent to after sign-in, or null. */
export function safeNext(raw) {
  if (typeof raw !== 'string' || !raw || raw.length > MAX_LEN) return null;
  let p = raw;
  if (p === BASENAME || p.startsWith(BASENAME + '/') || p.startsWith(BASENAME + '?')) {
    p = p.slice(BASENAME.length) || '/';
    if (!p.startsWith('/')) p = '/' + p;
  }
  if (!p.startsWith('/') || p.startsWith('//')) return null;
  // Backslash: browsers read "/\evil.com" as protocol-relative. Whitespace and
  // control characters: "/\t/evil.com" collapses to "//evil.com" in URL parsing.
  if (/[\\\s\u0000-\u001f\u007f]/.test(p)) return null;
  if (p.includes('#')) p = p.slice(0, p.indexOf('#'));
  if (p === '/' || NO_RETURN.some((re) => re.test(p))) return null;
  return p;
}

/** In-router /login path that returns to `path` (router-relative) afterwards. */
export function loginPathFor(path) {
  const next = safeNext(path);
  return next ? `/login?next=${encodeURIComponent(next)}` : '/login';
}

/** Full-document /panel/login URL that returns to the page currently open --
 *  for the 401 redirects that leave the SPA with window.location. */
export function loginHref() {
  let here = '';
  try { here = window.location.pathname + window.location.search; } catch { /* no window (harness) */ }
  return BASENAME + loginPathFor(here);
}
