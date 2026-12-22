// SPDX-License-Identifier: AGPL-3.0-or-later
// state/releaseChannel.js — T84: client-side release-channel switch (LIVE/BETA).
//
// HOW IT WORKS
//   The two serving trees are identical code on different ports: LIVE = :8082
//   (stable build), BETA = :8083 (dev build).
//   Caddy's *.example.com block reads the `edablo_channel` cookie: value `beta`
//   routes the request to :8083, anything else (or absent) to :8082 (S0, already
//   live). So flipping channel = setting/clearing one cookie + a full reload so the
//   next request is routed by Caddy onto the other build.
//
//   Because LIVE and BETA are SEPARATE processes with separate in-memory sessions
//   (auth.SESSIONS per process), crossing the channel means a re-login on the other
//   build — that's expected and matches "beta = a deliberate, temporary entry"
//   (T84-S4 lean: accept re-login).
//
// COOKIE
//   name   `edablo_channel`  (must match the Caddy matcher in S0 — do not rename)
//   value  `beta` to enter; deleted to exit (S0 verified any non-beta value → LIVE)
//   domain `.example.com` on the real host (applies across all tenant subdomains);
//          omitted on other hosts (localhost / previews) so dev still works
//   life   SESSION cookie (no Max-Age) → the browser drops it when the session ends,
//          which already gives part of S2's auto-exit; S2 adds explicit clearing on
//          logout / inactivity. Beta is never a persistent or default state.
//
// The authoritative "which build actually answered" signal is NOT this cookie (it
// only says what was REQUESTED) but `channel` from /api/health (PANEL_ENV of the
// serving process), surfaced via DbHealthContext. The indicator reads that.

import { rootDomain } from '../utils/rootDomain';

export const CHANNEL_COOKIE = 'edablo_channel';

/** Does the current host live under the root domain? If so we can scope the
 *  cookie to `.<root domain>` (all tenant subdomains). On any other host (localhost,
 *  IP, preview) we set a host-only cookie so local dev keeps working. */
function edabloDomain() {
  try {
    const h = window.location.hostname || '';
    const root = rootDomain();
    if (root.includes('.') && (h === root || h.endsWith('.' + root))) return '.' + root;
  } catch { /* SSR / no window */ }
  return null;
}

function isHttps() {
  try { return window.location.protocol === 'https:'; } catch { return false; }
}

/** Read the channel the cookie currently REQUESTS ('beta' | 'live'). This reflects
 *  intent for THIS tab's next navigation; the build that actually served the current
 *  page comes from /api/health (see DbHealthContext.channel). */

/** Set `edablo_channel=beta` (session cookie). Does NOT reload — caller decides when. */
export function enterBeta() {
  const dom = edabloDomain();
  let c = `${CHANNEL_COOKIE}=beta; path=/; SameSite=Lax`;
  if (dom) c += `; domain=${dom}`;
  if (isHttps()) c += '; Secure';
  try { document.cookie = c; } catch { /* cookies disabled */ }
}

/** Clear the channel cookie → next navigation routes back to LIVE (:8082).
 *  Deletes with the same domain scope it was set with (and a host-only fallback,
 *  in case it was ever set without a domain). */
export function exitBeta() {
  const dom = edabloDomain();
  const expire = 'Thu, 01 Jan 1970 00:00:00 GMT';
  const variants = [];
  if (dom) variants.push(`${CHANNEL_COOKIE}=; path=/; domain=${dom}; expires=${expire}; SameSite=Lax`);
  variants.push(`${CHANNEL_COOKIE}=; path=/; expires=${expire}; SameSite=Lax`);
  try { variants.forEach(v => { document.cookie = v; }); } catch { /* cookies disabled */ }
}
