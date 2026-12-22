#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_timeline_layout.cjs
 * Regression guard for the Timeline (Gantt) pure date-math (T37 S1/S2).
 * Run: node frontend/scripts/test_timeline_layout.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL exported helpers from source so it tracks the actual code:
 *   widgets/Timeline/timelineMath.js -> atMidnight, dayDiff, startOfBucket,
 *     addBuckets, bucketStarts, windowDays, dayFraction, barGeometry (+ constants)
 * Asserts: axis bucketing (start-of-bucket / addBuckets across week/month/quarter +
 * year boundaries), window day-spans, bar position + width percentages, window clamp
 * flags, single-day + bad-data bars, and the minPct floor + right-edge leftPct clamp.
 * All helpers are local-time + midnight-normalized, so results are TZ-independent.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const tlSrc = fs.readFileSync(path.join(SRC, 'widgets/Timeline/timelineMath.js'), 'utf8').replace(/export /g, '');
const M = new Function(tlSrc + NL +
  '; return { DAY_MS, ZOOM_LEVELS, WINDOW_BUCKETS, NAV_STEP, ROW_PX, atMidnight, dayDiff, startOfBucket, addBuckets, bucketStarts, windowDays, dayFraction, barGeometry, shiftDateString, openingAnchor, fitWindow, labelFits, labelOutside, MIN_HANDLE_PX };')();
const { ZOOM_LEVELS, WINDOW_BUCKETS, NAV_STEP, ROW_PX, atMidnight, dayDiff, startOfBucket, addBuckets, bucketStarts, windowDays, dayFraction, barGeometry, shiftDateString, openingAnchor, fitWindow, labelFits, labelOutside, MIN_HANDLE_PX } = M;

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
const D = (y, m, d) => new Date(y, m, d);                       // local midnight
const pad = n => String(n).padStart(2, '0');
const ymd = dt => `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}`;
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}
function near(label, got, exp, eps = 1e-4) {
  const ok = typeof got === 'number' && Math.abs(got - exp) <= eps;
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + got + (ok ? '' : '   expected ~' + exp));
}

console.log('=== constants ===');
eq('ZOOM_LEVELS', ZOOM_LEVELS, ['day', 'week', 'month', 'quarter']);
eq('WINDOW_BUCKETS', WINDOW_BUCKETS, { day: 14, week: 8, month: 6, quarter: 8 });
eq('NAV_STEP', NAV_STEP, { day: 7, week: 4, month: 3, quarter: 4 });
eq('ROW_PX', ROW_PX, { S: 28, M: 36, L: 48 });

console.log('=== atMidnight / dayDiff ===');
eq('atMidnight strips time', ymd(atMidnight(new Date(2026, 0, 7, 15, 30, 0))), '2026-01-07');
eq('dayDiff +7', dayDiff(D(2026, 0, 1), D(2026, 0, 8)), 7);
eq('dayDiff -7', dayDiff(D(2026, 0, 8), D(2026, 0, 1)), -7);
eq('dayDiff same', dayDiff(D(2026, 0, 5), D(2026, 0, 5)), 0);
eq('dayDiff across month', dayDiff(D(2026, 0, 1), D(2026, 1, 1)), 31);

console.log('=== startOfBucket (axis bucketing) ===');
eq('day', ymd(startOfBucket('day', new Date(2026, 0, 7, 12))), '2026-01-07');
eq('week (Wed -> Mon)', ymd(startOfBucket('week', D(2026, 0, 7))), '2026-01-05');
eq('week (Mon -> Mon)', ymd(startOfBucket('week', D(2026, 0, 5))), '2026-01-05');
eq('week (Sun -> prev Mon, year cross)', ymd(startOfBucket('week', D(2026, 0, 4))), '2025-12-29');
eq('month', ymd(startOfBucket('month', D(2026, 2, 15))), '2026-03-01');
eq('quarter (May -> Apr)', ymd(startOfBucket('quarter', D(2026, 4, 20))), '2026-04-01');
eq('quarter (Jan -> Jan)', ymd(startOfBucket('quarter', D(2026, 0, 15))), '2026-01-01');
eq('quarter (Dec -> Oct)', ymd(startOfBucket('quarter', D(2026, 11, 1))), '2026-10-01');

console.log('=== addBuckets ===');
eq('day +5', ymd(addBuckets('day', D(2026, 0, 7), 5)), '2026-01-12');
eq('week +2', ymd(addBuckets('week', D(2026, 0, 5), 2)), '2026-01-19');
eq('week -1 (year cross)', ymd(addBuckets('week', D(2026, 0, 5), -1)), '2025-12-29');
eq('month +1', ymd(addBuckets('month', D(2026, 2, 1), 1)), '2026-04-01');
eq('month +2 (year cross)', ymd(addBuckets('month', D(2025, 11, 1), 2)), '2026-02-01');
eq('quarter +1', ymd(addBuckets('quarter', D(2026, 3, 1), 1)), '2026-07-01');

console.log('=== bucketStarts / windowDays ===');
eq('bucketStarts week x3', bucketStarts('week', D(2026, 0, 5), 3).map(ymd), ['2026-01-05', '2026-01-12', '2026-01-19']);
eq('bucketStarts month x3', bucketStarts('month', D(2026, 0, 1), 3).map(ymd), ['2026-01-01', '2026-02-01', '2026-03-01']);
eq('windowDays week x8', windowDays('week', D(2026, 0, 5), 8), 56);
eq('windowDays month x3', windowDays('month', D(2026, 0, 1), 3), 90);
eq('windowDays day x14', windowDays('day', D(2026, 0, 1), 14), 14);
eq('windowDays quarter x8', windowDays('quarter', D(2026, 0, 1), 8), 730);

console.log('=== dayFraction ===');
near('dayFraction 7/56', dayFraction(D(2026, 0, 12), D(2026, 0, 5), 56), 0.125);
near('dayFraction 0', dayFraction(D(2026, 0, 5), D(2026, 0, 5), 56), 0);
near('dayFraction negative', dayFraction(D(2025, 11, 29), D(2026, 0, 5), 56), -0.125);

console.log('=== barGeometry (position / width / clamp) ===');
// window: Mon 2026-01-05 .. +56 days
const ws = D(2026, 0, 5), wd = 56;
const A = barGeometry(D(2026, 0, 10), D(2026, 0, 12), ws, wd);   // fully inside
eq('A visible', A.visible, true);
eq('A clampLeft', A.clampLeft, false);
eq('A clampRight', A.clampRight, false);
near('A leftPct', A.leftPct, 8.928571);
near('A widthPct', A.widthPct, 5.357143);

const B = barGeometry(D(2026, 0, 10), null, ws, wd);             // single-day bar (no end)
eq('B visible', B.visible, true);
near('B leftPct', B.leftPct, 8.928571);
near('B widthPct (1 day)', B.widthPct, 1.785714);

const C = barGeometry(D(2025, 11, 20), D(2026, 0, 10), ws, wd);  // starts before window
eq('C visible', C.visible, true);
eq('C clampLeft', C.clampLeft, true);
eq('C clampRight', C.clampRight, false);
near('C leftPct', C.leftPct, 0);
near('C widthPct', C.widthPct, 10.714286);

const E = barGeometry(D(2026, 1, 20), D(2026, 2, 31), ws, wd);   // ends after window
eq('E visible', E.visible, true);
eq('E clampLeft', E.clampLeft, false);
eq('E clampRight', E.clampRight, true);
near('E leftPct', E.leftPct, 82.142857);
near('E widthPct', E.widthPct, 17.857143);

eq('after-window invisible', barGeometry(D(2026, 3, 1), D(2026, 3, 6), ws, wd).visible, false);
eq('before-window invisible', barGeometry(D(2025, 11, 1), D(2025, 11, 5), ws, wd).visible, false);

// bad data: end before start collapses to a single-day bar
const G = barGeometry(D(2026, 0, 15), D(2026, 0, 10), ws, wd);
eq('bad-data visible', G.visible, true);
near('bad-data widthPct (collapsed to 1 day)', G.widthPct, 1.785714);

// minPct floor + right-edge leftPct clamp: 1-day bar at day 199 of a 200-day window
const H = barGeometry(D(2026, 6, 19), null, D(2026, 0, 1), 200);
eq('H visible', H.visible, true);
eq('H clampRight', H.clampRight, false);
near('H widthPct floored to minPct', H.widthPct, 0.6);
near('H leftPct clamped so left+width<=100', H.leftPct, 99.4);

// --- shiftDateString (S4 drag-edit): shifts the date part, keeps any suffix ---
eq('shift plain date +5', shiftDateString('2026-03-30', 5), '2026-04-04');
eq('shift plain date -1 across year', shiftDateString('2026-01-01', -1), '2025-12-31');
eq('shift keeps datetime suffix', shiftDateString('2026-01-01T10:30:00Z', -1), '2025-12-31T10:30:00Z');
eq('shift keeps space-time suffix', shiftDateString('2026-06-15 08:00', 10), '2026-06-25 08:00');
eq('shift leap day', shiftDateString('2024-02-28', 1), '2024-02-29');
eq('shift by 0 is identity', shiftDateString('2026-07-13', 0), '2026-07-13');
eq('shift non-date -> null', shiftDateString('abc', 3), null);
eq('shift empty -> null', shiftDateString('', 3), null);
eq('shift null -> null', shiftDateString(null, 3), null);


// --- T1318: opening window + Fit ---------------------------------------------
{
  const today = D(2026, 8, 2);                     // Wed 2 Sep 2026; week window = Mon 31 Aug .. Sun 25 Oct
  const B = (s, e) => ({ start: s, end: e });
  eq('open: no bars -> today window', ymd(openingAnchor([], 'week', today, 8)), '2026-08-31');
  eq('open: bar inside today window -> today window', ymd(openingAnchor([B(D(2026, 8, 4), D(2026, 8, 8))], 'week', today, 8)), '2026-08-31');
  eq('open: old long bar spanning today still -> today window (the T1316 case)',
     ymd(openingAnchor([B(D(2026, 4, 5), D(2027, 3, 30)), B(D(2026, 8, 4), D(2026, 8, 8))], 'week', today, 8)), '2026-08-31');
  eq('open: all future -> bucket of the nearest bar', ymd(openingAnchor([B(D(2027, 0, 10), null), B(D(2026, 11, 1), D(2026, 11, 5))], 'week', today, 8)), '2026-11-30');
  eq('open: all past -> bucket of the bar ending nearest', ymd(openingAnchor([B(D(2026, 2, 1), D(2026, 2, 5)), B(D(2026, 5, 1), D(2026, 5, 3))], 'week', today, 8)), '2026-06-01');
  eq('open: month zoom, bar inside the 6-month today window -> today window', ymd(openingAnchor([B(D(2027, 1, 14), null)], 'month', today, 6)), '2026-09-01');
  eq('open: month zoom, all future beyond the window -> month of nearest', ymd(openingAnchor([B(D(2027, 5, 14), null)], 'month', today, 6)), '2027-06-01');
  eq('open: milestone (no end) on today -> today window', ymd(openingAnchor([B(D(2026, 8, 2), null)], 'day', today, 14)), '2026-09-02');
  eq('fit: none -> null', fitWindow([]), null);
  const f1 = fitWindow([B(D(2026, 8, 4), D(2026, 8, 8)), B(D(2026, 8, 18), D(2026, 8, 22))]);
  eq('fit: 19-day span -> week from the Monday of the first bar', [f1.zoom, ymd(f1.anchor)], ['week', '2026-08-31']);
  const f2 = fitWindow([B(D(2026, 8, 30), null)]);
  eq('fit: one milestone -> day zoom on that day', [f2.zoom, ymd(f2.anchor)], ['day', '2026-09-30']);
  const f3 = fitWindow([B(D(2026, 4, 5), D(2027, 3, 30))]);
  eq('fit: a year -> quarter from Q2 2026', [f3.zoom, ymd(f3.anchor)], ['quarter', '2026-04-01']);
  const f4 = fitWindow([B(D(2024, 0, 1), D(2027, 11, 31))]);
  eq('fit: wider than any window -> coarsest zoom, data start', [f4.zoom, ymd(f4.anchor)], ['quarter', '2024-01-01']);
}


// --- T1320: label placement + handle threshold -------------------------------
eq('MIN_HANDLE_PX', MIN_HANDLE_PX, 24);
eq('label fits a wide bar', labelFits(120, 'API backend'), true);
eq('label does not fit a 30px bar', labelFits(30, 'Architecture spike'), false);
eq('empty label always fits', labelFits(3, ''), true);
eq('exact boundary: 11 chars need 80.2px', [labelFits(80, 'API backend'), labelFits(81, 'API backend')], [false, true]);

// --- T2479: a long label stays in its bar (cut with "...") unless the bar is a sliver
const LONG = 'Riverside Construction and Assembly Company, Limited Partnership';
eq('long label, roomy bar -> inside', labelOutside(120, LONG), false);
eq('long label, sliver -> beside', labelOutside(30, LONG), true);
eq('short label that fits a small bar -> inside', labelOutside(40, 'AB'), false);
eq('plot not measured yet -> inside', labelOutside(0, LONG), false);

console.log(`${NL}=== ${pass} passed, ${fail} failed ===`);
process.exit(fail ? 1 : 0);
