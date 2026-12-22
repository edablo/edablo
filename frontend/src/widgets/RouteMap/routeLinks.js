// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/routeLinks.js -- T1233: pure helpers for the Route map widget.
//
// DEPENDENCY-FREE on purpose (no React, no imports), so
// frontend/scripts/test_route_links.cjs can extract the source text and run
// it headless -- the same trick test_levels_chain.cjs uses on levelsChain.
//
// Two jobs:
//   * navigationLinks(): cut an ordered run into consecutive Google Maps
//     directions links. The URL scheme carries at most MAX_WAYPOINTS
//     intermediate stops per link (the ~9-waypoint cap that made "just build
//     one maps URL" a non-starter for a 100-stop run), so a long run becomes
//     leg 1, leg 2, ... that the driver opens one after another; each link
//     starts where the previous one ended.
//   * fmtDistance() / fmtDuration(): human units for the stop list.
//
// Coordinates from Nominatim/OSRM may be LINKED anywhere -- Google's
// map-exclusivity terms bind only content geocoded via Google's own APIs
// (same reasoning as utils/locationValue.mapsHref).

export const MAX_WAYPOINTS = 9;

const ll = p => p.lat.toFixed(6) + ',' + p.lng.toFixed(6);

// points: [{lat,lng,label?}] in driving order, START first, END last (when
// there is one). Returns [{href, from, to, stops}] -- `from`/`to` are indices
// into `points`, `stops` = how many intermediate stops the link carries.
export function navigationLinks(points, maxWaypoints = MAX_WAYPOINTS) {
  const out = [];
  if (!Array.isArray(points) || points.length < 2) return out;
  const span = Math.max(1, maxWaypoints) + 1;   // origin + waypoints, then the destination
  let i = 0;
  while (i < points.length - 1) {
    const j = Math.min(i + span, points.length - 1);
    const mid = points.slice(i + 1, j);
    const href = 'https://www.google.com/maps/dir/?api=1&travelmode=driving'
      + '&origin=' + encodeURIComponent(ll(points[i]))
      + '&destination=' + encodeURIComponent(ll(points[j]))
      + (mid.length ? '&waypoints=' + encodeURIComponent(mid.map(ll).join('|')) : '');
    out.push({ href, from: i, to: j, stops: mid.length });
    i = j;
  }
  return out;
}

export function fmtDistance(m) {
  if (typeof m !== 'number' || !isFinite(m)) return '';
  if (m < 950) return Math.round(m) + ' m';
  const km = m / 1000;
  return (km < 10 ? km.toFixed(1) : Math.round(km).toString()) + ' km';
}

export function fmtDuration(s) {
  if (typeof s !== 'number' || !isFinite(s)) return '';
  const min = Math.round(s / 60);
  if (min < 60) return min + ' min';
  const h = Math.floor(min / 60);
  const rest = min % 60;
  return h + ' h' + (rest ? ' ' + String(rest).padStart(2, '0') + ' min' : '');
}

// Arrange the answer of POST /api/geo/route next to the rows it ordered.
// stopsById: Map(rowId -> {id, lat, lng, label}); result.order = ids in
// visiting order. Returns [{stop, leg}] where leg = the arc that ARRIVES at
// this stop (legs[k] is start->stop0, stop0->stop1, ...).
export function orderedStops(result, stopsById) {
  if (!result || !Array.isArray(result.order)) return [];
  return result.order.map((id, k) => {
    const stop = stopsById.get(id) ?? stopsById.get(Number(id)) ?? stopsById.get(String(id)) ?? null;
    return stop ? { stop, leg: (result.legs || [])[k] ?? null } : null;
  }).filter(Boolean);
}
