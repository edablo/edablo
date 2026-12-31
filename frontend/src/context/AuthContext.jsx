// SPDX-License-Identifier: AGPL-3.0-or-later
// context/AuthContext.jsx — globalny stan użytkownika
// user: undefined=ładowanie | null=niezalogowany | {...}=zalogowany

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getMe, logoutUser } from "../api/auth";
import { syncInterfaceMode, clearInterfaceMode } from "../state/interfaceView";
import { clearClipboardWidgets, claimSearchTexts } from "../utils/storage";
import { clearAllDrafts } from "../utils/formDraftStore";   // T2150
import { _reset as resetAiFillJobs } from "../state/aiFillJobs";   // T2150: _loaded must not outlive the session
import { exitBeta } from "../state/releaseChannel";   // T84-S2: logout returns to LIVE
import { setRolesConfig } from "../utils/roles";   // T65: tenant role config chokepoint
import { isAnonymousRoute } from "../state/anonymousRoutes";   // T1651
import { isLoginRoute, hadSession, forgetSession } from "../state/sessionHint";   // T1783
import { useMeRefresh } from "../state/meRefresh";   // T1969
import { setPreviewsOff } from "../utils/attachmentThumb";   // T2531
import { setTelemetryUser } from "../observability/report";   // T2194: longtasks are reported for signed-in people only

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  // undefined → trwa sprawdzanie sesji
  const [user, putUser] = useState(undefined);
  // T2719: the one way a person enters this tab -- start, sign-in screen, invitation, refresh --
  // so somebody else's remembered search texts never stay for them.
  const setUser = useCallback((u) => { claimSearchTexts(u?.email); putUser(u); }, []);

  useEffect(() => {
    // T1651: on a route that has no identity to ask about, do not ask. The public
    // form link is opened by a stranger, so /api/auth/me answers 401 and leaves a
    // red line in their console. Measured: the shell never waits for the answer,
    // so this costs the visitor nothing but that line -- and a line that has to be
    // excused in every console measurement is where a real error later hides.
    // `null` (not undefined) because the state means "checked, nobody" -- leaving
    // it undefined would park the shell in "still checking" forever.
    if (isAnonymousRoute(window.location.pathname)) { setUser(null); return; }
    // T1783: on the LOGIN page, ask only if this browser has ever had a session.
    // A stranger signing in has nothing to ask about, and asking leaves a 401 in
    // the console of every user at every login -- a permanent harmless error is
    // what teaches people to stop reading the console. See state/sessionHint.js
    // for why neither a 200-with-nobody nor the T1651 route list is the fix.
    if (isLoginRoute(window.location.pathname) && !hadSession()) { setUser(null); return; }
    getMe()
      .then(u  => { setRolesConfig(u?.roles_config); setPreviewsOff(u?.previews_off); syncInterfaceMode(u); setUser(u); })   // T58/T67: reconcile interface mode + read namespace before pages mount
      .catch(() => setUser(null));
  }, [setUser]);

  const logout = async () => {
    await logoutUser();                                // hits the current process (beta or live) where the session lives
    forgetSession();                                   // T1783: the next visit to /login has nothing to ask about
    clearInterfaceMode();                              // T58/T67: don't leak draft view / mode to the next user
    clearClipboardWidgets();                           // T2514
    clearAllDrafts(); resetAiFillJobs();               // T2150: unsaved form input and AI-fill bookkeeping of the signed-out person
    // T84-S2: an explicit logout is the user saying "I'm done" — drop the beta
    // channel cookie so the login screen (and the next session) loads on LIVE.
    // Order matters: after logoutUser (so logout reaches the beta process), before
    // the navigation below (so /panel/login is routed by Caddy back to :8082).
    exitBeta();
    setUser(null);
    window.location.href = "/panel/login";
  };

  const applyUser = (u) => { setRolesConfig(u?.roles_config); setPreviewsOff(u?.previews_off); syncInterfaceMode(u); setUser(u); };

  /** Po zalogowaniu: odśwież dane użytkownika z API. */
  const refreshUser = () =>
    getMe().then(applyUser).catch(() => setUser(null));

  // T1969: an owner's role edit reaches this tab on focus / every few minutes,
  // without F5 -- only when access actually changed (see state/meRefresh.js).
  useMeRefresh(user, applyUser);

  // T2194: release held ui-longtask reports once a person is known (see sentry.js).
  useEffect(() => { setTelemetryUser(!!user); }, [user]);

  return (
    <AuthCtx.Provider value={{ user, setUser, logout, refreshUser }}>
      {children}
    </AuthCtx.Provider>
  );
}

/** Hook dostępu do kontekstu auth. */
export const useAuth = () => useContext(AuthCtx);

// T2601: a page with NO session to ask about (the public demo page) hands the
// widgets a fixed, made-up person. Nothing is fetched and nothing is remembered:
// this provider has no way to sign anybody in or out.
const _noop = () => {};
export function StaticAuthProvider({ user, children }) {
  return <AuthCtx.Provider value={{ user, logout: _noop, refreshUser: _noop, applyUser: _noop, setUser: _noop }}>{children}</AuthCtx.Provider>;
}
