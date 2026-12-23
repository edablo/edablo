// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * routePrintState.js (T1478)
 *
 * What the Route map publishes for the printed sheet, lifted out of the widget.
 *
 * It is a pure function on purpose. Building the print state was sixty lines in
 * the middle of a component that also plans routes, drives Leaflet and renders a
 * list -- and of everything in that file this is the part with no React in it at
 * all: it reads the plan the screen is showing and returns a plain object.
 *
 * Two things in here are load-bearing and easy to break from the outside:
 *
 *   legs count ARCS, not stops -- start->1, 1->2, ..., plus a closing arc home
 *   when the run has an end. Naming BOTH endpoints ('start' / 'end') is what
 *   keeps the off-by-one impossible downstream; a 41-stop round trip is 42 legs.
 *
 *   fieldIds must carry every column anything on the sheet READS, which since
 *   T1437 includes the colour rules' own columns. A rule reading a column the
 *   sheet never asked for prints every stop neutral: the page looks right, the
 *   paper is wrong, and nothing complains.
 */
import { printableColorRules } from '../../utils/printState';
import { stopPinColors, inkOn } from './pinColors';

// T2151: the colours the pin wears on screen, for the map tiles on paper. Only a real hex
// travels: the server draws with PIL, and a var(--x) means nothing there.
const pinOf = (row, paintOf) => {
  const { fill, ring } = stopPinColors(paintOf?.(row));
  const hex = (c) => (typeof c === 'string' && /^#[0-9a-f]{6}$/i.test(c) ? c : null);
  return { ...(hex(fill) ? { fill, ink: inkOn(fill) } : {}), ...(hex(ring) ? { ring } : {}) };
};

export function buildRoutePrintState({
  result, ordered, listed, tableId, labelField, locationFieldId,
  colorFieldIds, colorRules, startPt, endPt, startLoc, endLoc, endMode,
  savedPlan, sameAsSaved, title, titleMode, pointsOnly = false, paintOf = null, legend = null,
  base = 'map',
}) {
  // T2282: the base layer on screen, for the map on paper. Only the Google layers
  // travel (absent = the OSM map, exactly the state before T2282); the server
  // re-checks it has a key and falls back to the map when it does not.
  const baseKey = (base === 'satellite' || base === 'hybrid') ? { base } : {};
  // T2126: pins only -- there is no plan, so the sheet is the stop list alone. `route.points`
  // tells the painter not to print a Start row, numbers, legs or totals that do not exist.
  if (pointsOnly) {
    if (!ordered.length && !listed?.length) return null;
    const stops = listed.map(s => ({ rowid: s.id, lat: s.lat, lng: s.lng, ...pinOf(s.row, paintOf) }));
    const ids = stops.map(s => s.rowid);
    return {
      kind: 'view', viewType: 'route', tableId,
      scopeRowIds: ids, rowOrder: ids,
      fieldIds: [labelField?.id, locationFieldId, ...colorFieldIds].filter(Boolean).map(String),
      colorRules: printableColorRules(colorRules),
      route: { points: true, stops, legs: [], legend, ...baseKey },
      title: (titleMode !== 'off' && title) ? title : null,
    };
  }
  if (!result || ordered.length === 0) return null;
  const ids = ordered.map(x => x.stop.id);
  // Legs count ARCS, not stops: start->1, 1->2, ..., and a closing arc home when the
  // run has an end. Naming both endpoints keeps the off-by-one impossible downstream.
  const legs = (result.legs || []).map((l, k) => ({
    from: k === 0 ? 'start' : ids[k - 1],
    to: k < ids.length ? ids[k] : 'end',
    km: l.distance_m == null ? null : l.distance_m / 1000,
    min: l.duration_s == null ? null : l.duration_s / 60,
  }));
  return {
    kind: 'view', viewType: 'route', tableId,
    scopeRowIds: ids, rowOrder: ids,
    // T1437: the rules' own columns travel with the state. A colour rule reading a
    // column the sheet never asked for prints every stop neutral -- the page looks
    // right, the paper is wrong, and nothing anywhere complains (T1413, T1420).
    fieldIds: [labelField?.id, locationFieldId, ...colorFieldIds].filter(Boolean).map(String),
    colorRules: printableColorRules(colorRules),
    route: {
      // T1406: coordinates the SERVER cannot re-derive, so it can composite a map
      // image itself instead of a rendered picture crossing from the browser.
      // The polyline especially: it came from the routing server for THIS order,
      // and re-deriving it would mean a second solve that could answer differently
      // -- the sheet would then show a line the screen never drew.
      geometry: result.geometry ?? null,
      stops: ordered.map((x, k) => ({ rowid: x.stop.id, n: k + 1, lat: x.stop.lat, lng: x.stop.lng, ...pinOf(x.stop.row, paintOf) })),
      legs, legend, ...baseKey,
      start: { label: startLoc?.address || 'Start', lat: startPt?.lat ?? null, lng: startPt?.lng ?? null },
      // 'same' ends where it started and 'open' ends nowhere, so neither carries
      // its own point -- only a custom end is a place of its own.
      end: endMode === 'same' ? { label: startLoc?.address || 'Start', mode: 'same' }
         : endMode === 'custom' ? { label: endLoc?.address || null, mode: 'custom',
                                    lat: endPt?.lat ?? null, lng: endPt?.lng ?? null }
         : { label: null, mode: 'open' },
      // 'local' means the routing server was unreachable: straight-line distances and
      // NO durations. Paper has to say so, or crow-flies kilometres read as road ones.
      engine: result.engine,
      ...(result.reason ? { reason: result.reason } : {}),   // T2542: why the lines are straight
      // T1372: WHEN this run was planned, epoch ms -- present only while the run
      // is the saved one. It cannot appear beside a stale plan even in principle:
      // when rows have come or gone the widget does not restore, so there is no
      // result and nothing is published at all. The key is ABSENT rather than
      // null when it does not apply, so the painter prints nothing without
      // having to know our falsy conventions.
      ...(sameAsSaved && savedPlan?.at ? { computedAt: savedPlan.at } : {}),
      totals: {
        km: result.total_distance_m == null ? null : result.total_distance_m / 1000,
        min: result.total_duration_s == null ? null : result.total_duration_s / 60,
      },
    },
    title: (titleMode !== 'off' && title) ? title : null,
  };
}

export default buildRoutePrintState;
