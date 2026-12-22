#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_sparkline.cjs -- T1527 "sparkline": the window, the
 * axis, and what happens to a period with no rows.
 *
 * The case worth guarding is the empty bucket. A month the endpoint never
 * mentions is not an error and not a zero; drawn as either, it changes the SHAPE
 * of the line -- a gap read as a slope, or a dip the data never had. Nothing on
 * screen distinguishes that from a real trend.
 */
const path = require('path');
const src = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'sparkline.js');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x))); };

const { requireExport } = require('./src_module.cjs');
const bucketFor    = requireExport(src, 'bucketFor');
const sparkWindow  = requireExport(src, 'sparkWindow');
const sparkAxis    = requireExport(src, 'sparkAxis');
const bucketKey    = requireExport(src, 'bucketKey');
const alignSeries  = requireExport(src, 'alignSeries');
const sparkAggFor  = requireExport(src, 'sparkAggFor');
const blk = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'SparkBlock.jsx');
const sparkPoints = requireExport(blk, 'sparkPoints');

const D = (s) => new Date(s + 'T12:00:00Z');

console.log('== the bucket follows the comparison period ==');
ok('month -> month',     bucketFor('month') === 'month');
ok('quarter -> quarter', bucketFor('quarter') === 'quarter');
ok('year -> year',       bucketFor('year') === 'year');
ok('an unknown period falls back to month, not to nothing', bucketFor('') === 'month');

console.log('\n== 12 periods back, INCLUDING the current one ==');
ok('12 months ending with September 2026', JSON.stringify(sparkWindow('month', 12, D('2026-09-12'))) === '{"start":"2025-10-01","end":"2026-10-01"}', sparkWindow('month', 12, D('2026-09-12')));
ok('12 quarters = three years', JSON.stringify(sparkWindow('quarter', 12, D('2026-09-12'))) === '{"start":"2023-10-01","end":"2026-10-01"}', sparkWindow('quarter', 12, D('2026-09-12')));
ok('12 years', JSON.stringify(sparkWindow('year', 12, D('2026-09-12'))) === '{"start":"2015-01-01","end":"2027-01-01"}', sparkWindow('year', 12, D('2026-09-12')));
// Stepping back period by period, not subtracting months: the 31st is where
// naive month arithmetic lands in the wrong month entirely.
ok('a 31st does not skip a month', sparkWindow('month', 2, D('2026-03-31')).start === '2026-02-01', sparkWindow('month', 2, D('2026-03-31')));
ok('one period is just the current window', JSON.stringify(sparkWindow('month', 1, D('2026-09-12'))) === '{"start":"2026-09-01","end":"2026-10-01"}');

console.log('\n== the axis labels match what the BACKEND produces ==');
// These mirror _DATE_FMT in backend/dim_sql.py. If they drift, the series is
// re-keyed onto labels the endpoint never sends and every bucket reads as empty.
ok('month key is zero-padded', bucketKey('month', '2026-07-01') === '2026-07');
ok('quarter key matches YYYY"-Q"Q', bucketKey('quarter', '2026-07-01') === '2026-Q3');
ok('January is Q1 not Q0', bucketKey('quarter', '2026-01-01') === '2026-Q1');
ok('October is Q4', bucketKey('quarter', '2026-10-01') === '2026-Q4');
ok('year key is the year', bucketKey('year', '2026-01-01') === '2026');
const ax = sparkAxis('month', 12, D('2026-09-12'));
ok('the axis is 12 long, oldest first, newest last', ax.length === 12 && ax[0] === '2025-10' && ax[11] === '2026-09', ax);
ok('the axis crosses the year boundary in order', ax[2] === '2025-12' && ax[3] === '2026-01', ax);
const axq = sparkAxis('quarter', 4, D('2026-09-12'));
ok('a quarter axis counts back through years', JSON.stringify(axq) === '["2025-Q4","2026-Q1","2026-Q2","2026-Q3"]', axq);

console.log('\n== a period with no rows stays EMPTY, and is not a zero ==');
const axis = ['2026-06', '2026-07', '2026-08', '2026-09'];
ok('present buckets keep their values', JSON.stringify(alignSeries(axis, ['2026-06', '2026-09'], [5, 9])) === '[5,null,null,9]', alignSeries(axis, ['2026-06', '2026-09'], [5, 9]));
// The whole point: absent must not become 0, or the line dives to the floor in
// a month where nothing was recorded and reads as a collapse in the business.
ok('an absent bucket is null, NOT zero', alignSeries(axis, ['2026-06'], [5])[1] === null);
ok('a REAL zero survives as zero', alignSeries(axis, ['2026-07'], [0])[1] === 0, alignSeries(axis, ['2026-07'], [0]));
ok('order comes from the AXIS, not from the answer', JSON.stringify(alignSeries(axis, ['2026-09', '2026-06'], [9, 5])) === '[5,null,null,9]');
ok('a bucket the axis does not have is dropped', JSON.stringify(alignSeries(axis, ['2020-01'], [99])) === '[null,null,null,null]');
ok('numeric categories still match', alignSeries(['2026', '2027'], [2026, 2027], [1, 2])[0] === 1);
ok('no answer at all -> an axis of nulls, not a crash', JSON.stringify(alignSeries(axis, null, null)) === '[null,null,null,null]');

console.log('\n== a summary the chart cannot express draws NOTHING ==');
ok('sum passes through',    sparkAggFor('sum') === 'sum');
ok('median passes through', sparkAggFor('median') === 'median');
ok('count_records -> count',   sparkAggFor('count_records') === 'count');
ok('count_unique -> distinct', sparkAggFor('count_unique') === 'distinct');
// The trap this exists for: falling back to a count would put a line of ROW
// COUNTS under a tile reading "Percent filled" -- right shape, right place,
// measuring something else, and nothing on screen saying so.
ok('percent_filled has NO chart equivalent -> ""', sparkAggFor('percent_filled') === '');
ok('std_dev -> ""',          sparkAggFor('std_dev') === '');
ok('range -> ""',            sparkAggFor('range') === '');
ok('date_range_days -> ""',  sparkAggFor('date_range_days') === '');
ok('count_filled -> "" (not a row count)', sparkAggFor('count_filled') === '');
ok('nothing at all -> ""',   sparkAggFor('') === '' && sparkAggFor(null) === '');

console.log('\n== the shape of the line ==');
const P = (s) => sparkPoints(s, 100, 28);
ok('a rising series rises (y grows DOWNWARD in svg)', (() => { const p = P([1,2,3]); return p[0][1] > p[2][1]; })(), P([1,2,3]));
ok('the first point is at x=0 and the last at x=w', (() => { const p = P([1,2,3]); return p[0][0] === 0 && p[2][0] === 100; })(), P([1,2,3]));
ok('the minimum sits on the floor and the maximum on the ceiling', (() => { const p = P([5,9]); return p[0][1] === 28 && p[1][1] === 0; })(), P([5,9]));
// A flat line must not collapse onto the floor: span 0 divides by zero, and the
// floor reads as "zero everywhere" rather than "unchanged".
ok('a FLAT series sits in the middle, not on the floor', (() => { const p = P([7,7,7]); return p.every(q => q[1] === 14); })(), P([7,7,7]));
ok('a flat series of ZEROES is also mid-height, not a crash', (() => { const p = P([0,0]); return p[0][1] === 14; })(), P([0,0]));
// One point is not a trend, and a dot would imply a history that is not there.
ok('fewer than two known points -> no line', P([5]) === null && P([null,5,null]) === null);
ok('an all-empty series -> no line', P([null,null,null]) === null);
ok('no series at all -> no line, not a crash', sparkPoints(null) === null && sparkPoints(undefined) === null);
// A gap is skipped, never bridged: interpolating draws a slope through periods
// nobody measured.
ok('a gap stays a gap (null in the middle)', (() => { const p = P([1,null,3]); return p[1] === null && p[0] && p[2]; })(), P([1,null,3]));
ok('negative values scale like any other', (() => { const p = P([-10,10]); return p[0][1] === 28 && p[1][1] === 0; })(), P([-10,10]));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
