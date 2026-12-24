// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * state/sessionHint.js (T1783)
 *
 * "Is it worth asking who the user is on THIS page?"
 *
 * THE PROBLEM. AuthProvider fires /api/auth/me the moment it mounts. On the
 * LOGIN page nobody is signed in yet, so the server answers 401 -- correctly --
 * and the browser writes a red line into the console. Chrome logs that line for
 * the RESPONSE, not for anything JavaScript did, so no try/catch and no
 * `noOfflineReport` can take it back: the only way not to have the line is not
 * to make the request. Measured 2026-09-19 on beta: every login leaves exactly
 * one `401 GET /api/auth/me` in the console of every user, before any click.
 *
 * WHY THAT IS NOT COSMETIC. INSTRUKCJA says "runtime bug -> ask for F12 first",
 * and the smoke gate S1 checks for a clean console. A permanent, harmless 401 in
 * every session teaches everybody to read the console with indulgence -- and the
 * bill arrives at the NEXT error, not this one. Same reasoning as T1651, which
 * removed this line for the public form link; this is the other half of it.
 *
 * WHY NOT THE OBVIOUS FIXES.
 *   Make /me answer 200 with "nobody". It is an auth contract used outside this
 *   repo -- four smoke harnesses assert the 401 by name -- and "who am I" with
 *   no session genuinely IS 401. Changing a status code to quiet a log line
 *   makes the endpoint lie to every other reader.
 *   Add /login to ANONYMOUS_ROUTES (T1651). No: that list means "the answer
 *   changes nothing here", and on /login the answer changes everything -- a
 *   signed-in visitor is redirected away by it. Its harness asserts /login is
 *   NOT on that list, deliberately, and that assertion is right.
 *
 * WHAT THIS DOES INSTEAD. Remember, per browser, whether this browser has ever
 * HAD a session. On /login with no such memory there is nothing to ask about, so
 * the shell settles `user` as null without a request. With the memory -- the
 * signed-in visitor who typed /login -- it asks exactly as before and is
 * redirected exactly as before.
 *
 * THE FAILURE MODE, NAMED. The memory can be wrong in one direction: a browser
 * that cleared its storage while a valid session cookie survived. That visitor
 * sees the login form instead of being redirected off it -- which is what they
 * asked for by typing /login. It is self-healing: the next successful /me writes
 * the memory back. The opposite error (skipping the call where the answer
 * matters) cannot happen, because the check is ONLY made on /login.
 *
 * The memory is a boolean and nothing else: not a name, not a token, not a
 * tenant. It is per-browser, never read by the server, and says only that this
 * browser once saw a logged-in answer.
 */
import { readRaw, writeRaw, removeKey } from '../utils/storage';

const KEY = 'edablo.had_session';

// BrowserRouter basename -- a pathname from the browser still carries it.
const BASENAME = '/panel';

/** The one route where an absent memory means "do not ask". */
export function isLoginRoute(pathname) {
  if (typeof pathname !== 'string' || !pathname) return false;
  let rest = pathname;
  if (rest.startsWith(BASENAME)) rest = rest.slice(BASENAME.length) || '/';
  if (!rest.startsWith('/')) rest = '/' + rest;
  return rest === '/login' || rest === '/login/';
}

/** T2569: tell live streams that stopped for want of a session, in this tab and
 *  the others, that somebody is signed in again. Carries no data. */
function announceSignedIn() {
  try {
    const channel = new BroadcastChannel('edablo-session');
    channel.postMessage('signed-in');
    channel.close();
  } catch { /* no BroadcastChannel: focus still resumes */ }
}

/** Record what /api/auth/me just answered. A null user ERASES the memory, so a
 *  session that ended on the server stops being asked about. */
export function rememberSession(user) {
  if (user) { writeRaw(KEY, '1'); announceSignedIn(); }
  else removeKey(KEY);
}

/** An explicit logout: the memory goes with the session. */
export function forgetSession() {
  removeKey(KEY);
}

/** Has this browser ever seen a logged-in answer? */
export function hadSession() {
  return readRaw(KEY, '') === '1';
}
