// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/pinCluster.js
// T1532: grouping pins above a threshold, and the one behaviour it would
// otherwise break.
//
// WHY A THRESHOLD AND NOT ALWAYS-ON. Below a couple of dozen stops the map is
// already readable and a cluster HIDES information the reader had for free.
// the maintainer's decision says grouping switches on ABOVE a configurable N, so the
// default has to be a number that a service run actually crosses: measured usage
// is 50-100 stops per driver per day (the maintainer, 2026-09-08, recorded on T1559), so
// 40 turns grouping on for a real day's work and leaves a short run alone.
//
// ⚠ THE TRAP THIS MODULE EXISTS TO CLOSE. T1371 made clicking a stop row reveal
// its pin by flying to it and zooming in "far enough for them to separate". A
// marker inside a COLLAPSED cluster is not on the map at all -- flying to its
// coordinates lands on the cluster bubble and the pin stays invisible however
// far you zoom. So the reveal has to ask the cluster to open first
// (`zoomToShowLayer`), and that only works while the marker is still in the
// group. Clustering without this reads as "clicking a row does nothing".
import L from 'leaflet';
import 'leaflet.markercluster';
import 'leaflet.markercluster/dist/MarkerCluster.css';
import 'leaflet.markercluster/dist/MarkerCluster.Default.css';
import { shouldCluster } from './pinClusterRules';   // the default is re-exported below, not used here

// The threshold itself lives in pinClusterRules.js -- dependency-free, so the
// .cjs gate can evaluate it. Re-exported here so callers have one import.
export { CLUSTER_FROM_DEFAULT, shouldCluster } from './pinClusterRules';

/**
 * The layer stop markers go into: a cluster group when the run is big enough,
 * otherwise the plain pins layer, so the small-run path is byte-for-byte what it
 * was before this ticket.
 * Endpoints (Start/End) are deliberately NOT passed through here -- they must
 * stay visible at every zoom, and a Start swallowed by a cluster of nearby stops
 * is the one pin a driver looks for first.
 */
export function makeStopLayer(count, clusterFrom, pinsLayer) {
  if (!shouldCluster(count, clusterFrom)) return { layer: pinsLayer, cluster: null };
  const cluster = L.markerClusterGroup({
    // The stops carry numbers and colours that only mean anything individually;
    // spidering a coincident pair says "there are two here" better than a badge.
    spiderfyOnMaxZoom: true,
    showCoverageOnHover: false,   // the hull polygon fights the route line
    zoomToBoundsOnClick: true,
    // Urban work puts stops within metres of each other, so a wide radius would
    // keep one bubble for a whole district. Tight enough to come apart street by
    // street; measured usage is city-dense (T1559).
    maxClusterRadius: 45,
  });
  pinsLayer.addLayer(cluster);
  return { layer: cluster, cluster };
}

/**
 * Reveal one stop. With a cluster this must OPEN the group rather than merely
 * fly at the coordinates -- see the trap note above. Falls back to the plain
 * flight when there is no cluster, when the marker never made it into one, or
 * when the group cannot show it; a reveal that silently does nothing is worse
 * than one that lands slightly wrong.
 */
export function revealStop(map, cluster, marker, latlng, flyTo) {
  if (cluster && marker && typeof cluster.zoomToShowLayer === 'function' && cluster.hasLayer(marker)) {
    try {
      cluster.zoomToShowLayer(marker, () => {});
      return;
    } catch {
      // fall through to the plain flight -- see swallow note in the module head
    }
  }
  flyTo();
}
