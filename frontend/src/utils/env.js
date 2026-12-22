// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/env.js
// Single source of truth for "is this a DEV/staging environment?" (T54-S1).
// This check used to be duplicated inline across ~10 components in three slightly
// different forms (hostname 'panel-dev' substring, port 8083, and an SSR-guarded
// variant). Unified here so adding a new dev host is a one-line change.
//
// DEV hosts:
//   - *panel-dev*   -> panel-dev.example.com (legacy dev host)
//   - dev.*         -> dev.example.com (edablo dev environment, T54-S1)
//   - localhost     -> local dev server
//   - :8083         -> hitting the dev serving tree directly
// Used by Sentry (environment tag), StatTile, and the root error boundary
// (raw stack on DEV, friendly message on LIVE). It does NOT drive editMode --
// since T63 that is capability-based (canDesign), never host-based.
export function isDevHost() {
  if (typeof window === 'undefined') return false;
  const host = window.location.hostname || '';
  return (
    host.includes('panel-dev') ||
    host.startsWith('dev.') ||
    host === 'localhost' ||
    window.location.port === '8083'
  );
}
