// SPDX-License-Identifier: AGPL-3.0-or-later
// state/meRefresh.js — T1969: an open tab picks up role changes without F5.
//
// The server already refreshes the session's role snapshot the moment an owner
// edits someone's roles (T1865, refresh_session_roles), so the next /me answers
// with the new set. What stayed stale was the TAB: AuthProvider asked /me once at
// mount and kept that answer in React state until a reload, so a user granted
// "Zadania" kept the old, narrow sidebar and had no way to know F5 would fix it.
//
// So /me is asked again when the tab comes back into view and on a slow interval
// while it is visible. The answer is applied ONLY when something that gates the
// UI changed (accessSignature) -- re-setting an equal user on every poll would
// re-render the whole shell every few minutes for nothing.
//
// Applying the user is not enough on its own: the SERVER narrows the menu by the
// session's roles (/api/config/menu), and the Sidebar fetched it once at mount --
// measured on beta, /me came back with role2 and the role2 section still did not
// appear. So a changed answer also fires `edablo:menu-changed`, the event the
// sidebar editor already uses: it clears the menu cache and every listener
// (Sidebar, tenantLook) reloads, now under the new roles.
//
// A failed or empty answer is IGNORED, never applied: getMe() returns null for a
// network blip as well as for 401, and "I could not ask" must not sign a working
// user out. A session that really ended is caught by the next real request.

import { useEffect, useRef } from "react";
import { getMe } from "../api/auth";

const ME_POLL_MS = 5 * 60 * 1000;   // visible tab, nobody focusing it
const ME_MIN_GAP_MS = 30 * 1000;    // focus + visibility fire together; ask once

/** The parts of /me that decide what the user may see. Name, avatar and the
 *  like are deliberately left out: they do not move the sidebar. */
function accessSignature(u) {
  if (!u) return "";
  const sorted = (a) => (Array.isArray(a) ? [...a].map(String).sort() : []);
  return JSON.stringify([
    u.role ?? null,
    sorted(u.roles),
    sorted(u.real_roles),
    sorted(u.view_as),
    !!u.designer,
    !!u.developer,
    !!u.twofa_setup_required,   // T2365: the company switched the 2FA rule on
    u.roles_config ?? null,
  ]);
}

/**
 * Re-ask /me while a user is signed in; call `apply(freshUser)` when access changed.
 * `user` is the current state (undefined/null = nobody, nothing to refresh).
 */
export function useMeRefresh(user, apply) {
  const userRef = useRef(user);
  const applyRef = useRef(apply);
  userRef.current = user;
  applyRef.current = apply;
  const signedIn = !!user;

  useEffect(() => {
    if (!signedIn) return undefined;
    let lastAsk = Date.now();   // mount (or sign-in) has just asked
    let inFlight = false;

    const ask = async (force) => {
      if (inFlight || document.visibilityState === "hidden") return;
      if (!force && Date.now() - lastAsk < ME_MIN_GAP_MS) return;
      inFlight = true;
      lastAsk = Date.now();
      try {
        const fresh = await getMe();
        const cur = userRef.current;
        if (fresh && cur && fresh.email === cur.email
            && accessSignature(fresh) !== accessSignature(cur)) {
          applyRef.current(fresh);
          window.dispatchEvent(new CustomEvent("edablo:menu-changed"));
        }
      } finally {
        inFlight = false;
      }
    };

    const onVisible = () => { if (document.visibilityState === "visible") ask(false); };
    const onFocus = () => ask(false);
    const timer = setInterval(() => ask(true), ME_POLL_MS);
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onFocus);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", onFocus);
    };
  }, [signedIn]);
}
