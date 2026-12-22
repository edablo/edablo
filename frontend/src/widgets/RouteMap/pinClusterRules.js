// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/pinClusterRules.js
// T1532: WHEN pins group, with no imports at all.
//
// Split out of pinCluster.js so a .cjs gate can evaluate it. The rest of that
// module reaches for leaflet, leaflet.markercluster and two stylesheets, none of
// which load in plain node -- so the one piece worth pinning down (the threshold,
// which decides whether the map behaves like it did before this ticket) was the
// one piece no test could reach. Dependency-free on purpose, like levelsChain.js.
//
// The DEFAULT is measured, not taste: 50-100 stops per driver per day, Berlin +
// Brandenburg and three voivodeships (the maintainer, 2026-09-08, recorded on T1559). 40
// turns grouping on for a real day's work and leaves a short run alone.
export const CLUSTER_FROM_DEFAULT = 40;

/**
 * Does this many stops earn grouping?
 * `0` or less turns it off entirely -- a designer who wants every pin separate
 * must be able to say so, and "off" has to be reachable from the setup field.
 * A non-number (empty field, corrupt config) means "unset", which is the DEFAULT
 * rather than off: a config that lost its value should behave like a fresh one,
 * not silently change how the map draws.
 */
export function shouldCluster(count, clusterFrom = CLUSTER_FROM_DEFAULT) {
  const raw = clusterFrom == null || clusterFrom === '' ? CLUSTER_FROM_DEFAULT : clusterFrom;
  const n = Number(raw);
  if (!Number.isFinite(n)) return Number(count) > CLUSTER_FROM_DEFAULT;
  if (n <= 0) return false;
  return Number(count) > n;
}
