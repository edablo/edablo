// SPDX-License-Identifier: AGPL-3.0-or-later
// observability/longtaskAudience.js -- T2194
// WHO a `ui-longtask` is reported for. `isAutomatedBrowser()` only catches browsers
// that admit to being driven; a datacenter scanner does not. Measured on GlitchTip #115
// (2026-10-23..11-13): 7 of the 37 newest events were a cold boot of /panel/ from AWS
// ranges, timezone UTC, an emulated SM-A037U / iPhone -- and the newest of them is what
// kept the issue "renewing" after the real cause (Faktury / BOM drzewo, 9057fd72e) was
// fixed. Such a client never signs in, so the honest gate is identity: a report is SENT
// only once AuthContext knows a user (or on a public form route, where a stranger IS
// the user). Until then it is HELD, not dropped -- a person who boots onto the login
// page and signs in still gets their boot stall reported, in the same tab, seconds
// later. A client that never signs in never sends anything. The hold is bounded by the
// caller's own per-session cap (5 reports).
//
// Dependency-free on purpose: the caller hands in `send` and `isPublic`, so a node
// harness can drive the real gate with a fake transport.

/**
 * @param {(msg: string, opts: object) => void} send   delivers one report
 * @param {() => boolean} isPublic   true on a route whose visitor has no identity by design
 */
export function createAudienceGate(send, isPublic) {
  let hasUser = false;
  const held = [];
  return {
    setUser(next) {
      hasUser = !!next;
      if (!hasUser) return;
      while (held.length) {
        const [msg, opts] = held.shift();
        send(msg, opts);
      }
    },
    capture(msg, opts) {
      if (hasUser || isPublic()) send(msg, opts);
      else held.push([msg, opts]);
    },
  };
}
