#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_route_links.cjs
 * Regression guard for the Route map widget's pure helpers -- T1233.
 * Run: node frontend/scripts/test_route_links.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from src/widgets/RouteMap/routeLinks.js.
 * Asserts:
 *   - navigationLinks cuts a run into links of at most MAX_WAYPOINTS
 *     intermediate stops, each link starting where the previous one ended,
 *     the last link ending at the run's end, no stop skipped or doubled;
 *   - a two-point run is one link with no waypoints; one point = no link;
 *   - the URL carries origin/destination/waypoints in lat,lng order;
 *   - orderedStops pairs ids back to rows and tolerates string/number ids;
 *   - distance/duration formatting (m vs km, min vs h).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'widgets/RouteMap/routeLinks.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const { navigationLinks, fmtDistance, fmtDuration, orderedStops, MAX_WAYPOINTS } = new Function(code + NL +
  'return { navigationLinks, fmtDistance, fmtDuration, orderedStops, MAX_WAYPOINTS };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

const pt = (i) => ({ lat: 52 + i / 100, lng: 21 + i / 100 });
const run = (n) => Array.from({ length: n }, (_, i) => pt(i));

// 25 points = start + 23 stops + end -> links of 9 waypoints: 11 pts, 11 pts, then the rest.
const links = navigationLinks(run(25));
eq('25 points -> 3 links', links.length, 3);
eq('every link carries <= MAX_WAYPOINTS stops', links.every(l => l.stops <= MAX_WAYPOINTS), true);
eq('links are consecutive (from == previous to)', links.every((l, k) => k === 0 ? l.from === 0 : l.from === links[k - 1].to), true);
eq('last link ends at the run end', links[links.length - 1].to, 24);
eq('first two links are full', [links[0].stops, links[1].stops], [9, 9]);
eq('third link carries the remainder', links[2].stops, 24 - 20 - 1);
eq('two points -> one link, no waypoints', navigationLinks(run(2)).map(l => [l.from, l.to, l.stops]), [[0, 1, 0]]);
eq('one point -> no link', navigationLinks(run(1)), []);
eq('garbage -> no link', navigationLinks(null), []);
const u = new URL(navigationLinks([{ lat: 52.5, lng: 21.25 }, { lat: 50.1, lng: 19.9 }, { lat: 51, lng: 20 }])[0].href);
eq('origin is lat,lng', u.searchParams.get('origin'), '52.500000,21.250000');
eq('destination is the last point', u.searchParams.get('destination'), '51.000000,20.000000');
eq('waypoints are | separated', u.searchParams.get('waypoints'), '50.100000,19.900000');
eq('driving mode, api=1', [u.searchParams.get('travelmode'), u.searchParams.get('api')], ['driving', '1']);
// Exactly 10 stops between start and end: link 1 = start, 9 waypoints, stop 10
// as its DESTINATION; link 2 = stop 10 -> end with nothing in between. The
// driver still visits every stop once -- a destination is a visit too.
const l10 = navigationLinks(run(12));
eq('10 stops -> 9 waypoints then a bare hop', l10.map(l => [l.from, l.to, l.stops]), [[0, 10, 9], [10, 11, 0]]);

const byId = new Map([[7, { id: 7, label: 'A' }], [9, { id: 9, label: 'B' }]]);
eq('orderedStops follows result.order and attaches the arriving leg',
  orderedStops({ order: [9, 7], legs: [{ distance_m: 10 }, { distance_m: 20 }] }, byId).map(x => [x.stop.label, x.leg.distance_m]),
  [['B', 10], ['A', 20]]);
eq('orderedStops tolerates string ids', orderedStops({ order: ['7'], legs: [] }, byId).map(x => x.stop.label), ['A']);
eq('orderedStops drops unknown ids', orderedStops({ order: [1, 7], legs: [] }, byId).length, 1);
eq('orderedStops on no result', orderedStops(null, byId), []);

eq('fmtDistance metres', fmtDistance(420), '420 m');
eq('fmtDistance km with one decimal under 10', fmtDistance(4210), '4.2 km');
eq('fmtDistance whole km at 10+', fmtDistance(12345), '12 km');
eq('fmtDistance null', fmtDistance(null), '');
eq('fmtDuration minutes', fmtDuration(1500), '25 min');
eq('fmtDuration hours + minutes', fmtDuration(3900), '1 h 05 min');
eq('fmtDuration whole hours', fmtDuration(7200), '2 h');
eq('fmtDuration null', fmtDuration(null), '');

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
