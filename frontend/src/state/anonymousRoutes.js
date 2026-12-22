// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1651: which routes belong to someone who is NOT logged in and never will be.
 *
 * The shell fires /api/auth/me the moment AuthProvider mounts, before the router
 * exists -- so on a public form link an anonymous visitor gets a 401 and a red
 * line in the console. Measured 2026-09-11: this is NOISE, not delay. The shell
 * does not wait for the answer, so the visitor pays nothing but that red line.
 * A red line is not free though: it is one more thing a console measurement has
 * to be told to ignore, and an exception in a measurement is exactly where a
 * real error later hides.
 *
 * Kept as a module rather than a condition inside AuthContext because it is a
 * FACT ABOUT ROUTES, and the routes live in App.jsx. When a second anonymous
 * route appears, this list is where it goes -- and the harness below it will
 * say so if the two ever disagree.
 *
 * Deliberately NOT "every route that renders without a user". /login renders
 * without one too, but it needs the answer: it redirects away when a session
 * already exists. These are routes where the answer changes NOTHING.
 */

// BrowserRouter basename. A pathname reaching here is the browser's, so it still
// carries the prefix that the route table below does not.
const BASENAME = '/panel';

// Route patterns from App.jsx, written as they appear there.
export const ANONYMOUS_ROUTES = ['/f/:token'];

const toRegExp = (pattern) => new RegExp(
  '^' + pattern.replace(/:[^/]+/g, '[^/]+').replace(/\//g, '\\/') + '\\/?$',
);

/**
 * @param {string} pathname e.g. "/panel/f/abc123"
 * @returns {boolean} true when no identity is worth asking for on this route.
 */
export function isAnonymousRoute(pathname) {
  if (typeof pathname !== 'string' || !pathname) return false;
  let rest = pathname;
  if (rest.startsWith(BASENAME)) rest = rest.slice(BASENAME.length) || '/';
  if (!rest.startsWith('/')) rest = '/' + rest;
  return ANONYMOUS_ROUTES.some((p) => toRegExp(p).test(rest));
}
