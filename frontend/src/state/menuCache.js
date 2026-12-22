// SPDX-License-Identifier: AGPL-3.0-or-later
// state/menuCache.js
// T105: dedup redundant GET /api/config/menu fetches.
//
// The menu config is fetched independently by App (first-page redirect),
// Sidebar (nav), Topbar (breadcrumb), and InterfacePage (valid-pages) -- all
// mounting together on load -- plus SidebarSetupModal on demand. That produced
// ~5 identical GET /api/config/menu per navigation. This module collapses
// concurrent identical calls into ONE in-flight request and briefly caches the
// result, keyed by the FULL (variant-specific) URL so ?all=1 and ?draft=1 stay
// separate. Single-flight + a short freshness window.
//
// Correctness (pure optimization, no UI behaviour change):
//   * View-As / preview-role changes do a full window.location.reload()
//     (ViewAsMenu), which wipes this module state -- so a role switch never
//     serves a stale role-filtered menu even though the role is server-side
//     (same URL, different content).
//   * The only in-session menu mutation is a sidebar save/reorder, which
//     dispatches 'edablo:menu-changed' (SidebarSetupModal). We clear the cache on
//     that event, so the next fetch is fresh. Sidebar / InterfacePage /
//     InterfacePublishControls already listen to the same event to reload.
//   * A generation counter prevents a fetch that started BEFORE an invalidation
//     from writing stale data into the cache after it.
import { apiGet } from '../api/client';

const FRESH_MS = 8000;          // brief: covers the mount storm + fast re-navigation
const _cache = new Map();       // url -> { at, data }
const _inflight = new Map();    // url -> Promise
let _gen = 0;                   // bumped on invalidation; guards late writes

// Single-flight, variant-keyed fetch. Rejections propagate to every caller
// sharing the in-flight promise (callers keep their own .catch: App -> /home,
// InterfacePage -> fail-open null) and are never cached.
export function fetchMenuCached(url) {
  const hit = _cache.get(url);
  if (hit && (Date.now() - hit.at) < FRESH_MS) return Promise.resolve(hit.data);
  const flying = _inflight.get(url);
  if (flying) return flying;
  const gen = _gen;
  const p = apiGet(url)
    .then(data => { if (gen === _gen) _cache.set(url, { at: Date.now(), data }); return data; })
    .finally(() => { _inflight.delete(url); });
  _inflight.set(url, p);
  return p;
}

// Last-known menu for a URL, IGNORING freshness — used to seed a component's
// initial state on (re)mount so a remount never flashes an empty menu while the
// background getMenu() refreshes. Still session-scoped (View-As does a full page
// reload; edablo:menu-changed clears the cache), so no cross-role staleness beyond
// the existing FRESH_MS window. Returns null if nothing was fetched yet.
export function peekMenuCached(url) {
  return _cache.get(url)?.data ?? null;
}

export function invalidateMenuCache() {
  _gen++;
  _cache.clear();
  _inflight.clear();
}

// Self-registering: a sidebar save/reorder invalidates so the next menu fetch is
// fresh. Mirrors the existing edablo:menu-changed listeners in the callers.
if (typeof window !== 'undefined') {
  window.addEventListener('edablo:menu-changed', invalidateMenuCache);
}
