#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_scheduler_workload.cjs -- T1539
 *
 * The workload bar answers "who is overbooked in the window on screen". Two
 * decisions by the maintainer (2026-09-11) fix what that number is made of, and both are
 * the kind that produce a PLAUSIBLE wrong answer rather than a red one:
 *
 *   1. A block's hours come from a FIELD ON THE ROW, never from its length on
 *      the calendar. Length is the seductive answer -- it is the thing the viewer
 *      can see -- and on the bench one multi-day block (2026-09-02..09-29) reads
 *      as 168 h against a 40 h week. Nobody reads that as a unit error; they read
 *      it as "420% overloaded".
 *   2. A block landing partly in the window counts PROPORTIONALLY. A 40 h block
 *      lying half in this week is 20 h here and 20 h next week -- so the project
 *      still sums to itself instead of being counted whole by every week it
 *      crosses.
 *
 * The assertions below are aimed at the failures those two produce QUIETLY:
 * an empty hours field read as zero, a Duration column read as hours instead of
 * seconds (3600x too small, and it looks like an empty week), and a block with no
 * end date vanishing because a proportion needs a denominator it does not have.
 *
 * Loaded through src_module.cjs (T1655) rather than by stripping `import` lines:
 * workload.js imports durationSeconds from the Timer, and cutting that import out
 * would leave the harness testing a module the app never runs.
 */
'use strict';
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
const { blockHours, windowShare, laneLoad, laneCapacity } = loadModule(path.join(SRC, 'widgets/Scheduler/workload.js'));

let pass = 0, fail = 0;
function ok(label, cond, detail) {
  if (cond) { pass++; console.log('ok    ' + label); }
  else { fail++; console.log('FAIL  ' + label + (detail !== undefined ? '  -- ' + JSON.stringify(detail) : '')); }
}

const at = (y, m, d, hh = 0, mm = 0) => new Date(y, m - 1, d, hh, mm, 0, 0).getTime();
const DUR = { field: 'Godziny', uidt: 'Duration', unit: '' };
const NUM_MIN = { field: 'H', uidt: 'Number', unit: 'minutes' };
const NUM_HRS = { field: 'H', uidt: 'Number', unit: 'hours' };

ok('the loader produced the module', typeof laneLoad === 'function' && typeof blockHours === 'function');

// ── where the hours come from ───────────────────────────────────────────────
// A Duration column arrives as a plain number of SECONDS -- measured by another
// session on a probe table: PATCH "8:00" echoes 28800.0. Reading it as hours
// makes every sum 3600x too small, and a bar reading "0 / 40 h" looks like a
// quiet week rather than like a bug.
ok('a Duration column is seconds, so 8:00 is 8 hours',
   blockHours({ raw: { 'Godziny': 28800 } }, DUR) === 8, blockHours({ raw: { 'Godziny': 28800 } }, DUR));
ok('a number column in minutes converts', blockHours({ raw: { H: 90 } }, NUM_MIN) === 1.5);
ok('a number column in hours is taken as written', blockHours({ raw: { H: 7.5 } }, NUM_HRS) === 7.5);

// The distinction the whole decision turns on: an EMPTY field is not a zero.
ok('an empty field is null, NOT zero', blockHours({ raw: { 'Godziny': null } }, DUR) === null);
ok('an absent field is null', blockHours({ raw: {} }, DUR) === null);
ok('no hours field configured at all is null', blockHours({ raw: { H: 5 } }, { field: '' }) === null);
ok('a negative value is null, not a negative booking', blockHours({ raw: { H: -3 } }, NUM_HRS) === null);

// ── how much of it lands in this window ─────────────────────────────────────
const win = { start: at(2026, 9, 14), end: at(2026, 9, 21) };          // Mon..Mon
const blk = (s, e) => ({ start: s, end: e, hasEnd: e !== undefined, raw: { H: 40 } });

ok('a block wholly inside the window counts in full',
   windowShare(blk(at(2026, 9, 15), at(2026, 9, 17)), win) === 1);
ok('a block wholly outside counts for nothing',
   windowShare(blk(at(2026, 9, 1), at(2026, 9, 3)), win) === 0);
ok('a block half inside contributes half',
   windowShare(blk(at(2026, 9, 12), at(2026, 9, 16)), win) === 0.5,
   windowShare(blk(at(2026, 9, 12), at(2026, 9, 16)), win));
// The bench's four-window block: the case that produced 168 h under the old rule.
ok('a block crossing the whole window contributes exactly the window share',
   Math.abs(windowShare(blk(at(2026, 9, 2), at(2026, 9, 30)), win) - 7 / 28) < 1e-9,
   windowShare(blk(at(2026, 9, 2), at(2026, 9, 30)), win));

// ── the block with no end date ──────────────────────────────────────────────
// Decisions 1 and 2 together leave this undetermined: a proportion needs a span,
// and this block has none. Zero is what falls out if nobody thinks about it --
// and zero is SILENT, which is the one answer that must not win by default.
// Resolved the way decision 2's own reasoning points: the hours belong to the
// window the work STARTS in, so the project still sums to itself.
const openBlock = { start: at(2026, 9, 16), hasEnd: false, end: at(2026, 9, 16, 1), raw: { H: 8 } };
ok('a block with no end lands WHOLE in the window holding its start',
   windowShare(openBlock, win) === 1);
ok('...and in no other window',
   windowShare(openBlock, { start: at(2026, 9, 21), end: at(2026, 9, 28) }) === 0);

// ── the bar itself ──────────────────────────────────────────────────────────
const lane = (key, blocks) => ({ key, blocks });
const loadOf = (board, cfg) => laneLoad(board, win, { hours: cfg || NUM_HRS, capacityHours: 40 });

{
  const r = loadOf([lane('a', [blk(at(2026, 9, 15), at(2026, 9, 17))])]).get('a');
  ok('a whole block contributes its field hours', r.hours === 40 && r.pct === 100, r);
}
{
  const r = loadOf([lane('a', [blk(at(2026, 9, 12), at(2026, 9, 16))])]).get('a');
  ok('a half-in block contributes half its hours', r.hours === 20 && r.pct === 50, r);
}
{
  // The measurement that started this: length-based counting turned one long
  // block into 168 h. The field says 40, so the week gets its share of 40.
  const r = loadOf([lane('a', [blk(at(2026, 9, 2), at(2026, 9, 30))])]).get('a');
  ok('the four-window block no longer reads as a 168 h week',
     r.hours > 9 && r.hours < 11 && r.pct < 30, r);
}
{
  const board = [lane('a', [
    { start: at(2026, 9, 15), end: at(2026, 9, 16), hasEnd: true, raw: { H: 8 } },
    { start: at(2026, 9, 16), end: at(2026, 9, 17), hasEnd: true, raw: { H: null } },
  ])];
  const r = loadOf(board).get('a');
  ok('a block with no hours is excluded from the sum', r.hours === 8, r);
  ok('...and is REPORTED, not swallowed', r.uncounted === 1, r);
}
{
  const board = [lane('a', [
    { start: at(2026, 9, 1), end: at(2026, 9, 2), hasEnd: true, raw: { H: null } },
  ])];
  ok('a block outside the window is absent, not "uncounted"', loadOf(board).get('a').uncounted === 0);
}
{
  const board = [lane('a', [{ start: at(2026, 9, 15), end: at(2026, 9, 16), hasEnd: true, preview: true, raw: { H: 8 } }])];
  ok('a drag in flight is not a booking yet', loadOf(board).get('a').hours === 0);
}
{
  const r = laneLoad([lane('a', [blk(at(2026, 9, 15), at(2026, 9, 17))])], win, { hours: NUM_HRS }).get('a');
  ok('no capacity configured = hours without a percentage', r.hours === 40 && r.pct === null, r);
}
{
  const r = loadOf([lane('a', [])]).get('a');
  ok('an empty lane is 0 h, not absent from the map', r && r.hours === 0 && r.uncounted === 0, r);
}

// -- capacity from the resource row (the 2026-09-08 decision's second half) ---
// The per-resource number wins where it exists and the board-wide constant is
// what everyone else falls back to. Every assertion below is about the FALLING
// BACK, because that is where the plausible wrong answer lives: read an empty
// cell as a capacity of zero and the bar blanks for every resource the designer
// has not filled in yet -- which looks precisely like the feature not working,
// and not at all like a misread cell.
const capLane = (v) => (v === undefined ? { key: 'a', blocks: [] } : { key: 'a', blocks: [], values: { 'field_9': v } });
{
  ok('a resource with its own number uses it, not the constant',
     laneCapacity(capLane(10), 'field_9', 40) === 10);
  ok('a resource whose cell is EMPTY falls back to the constant',
     laneCapacity(capLane(''), 'field_9', 40) === 40);
  ok('...and so does a NULL cell', laneCapacity(capLane(null), 'field_9', 40) === 40);
  // Number('') and Number(null) are both 0, so a test that only asked "is it a
  // number" would turn every unfilled cell into "this resource can take no work".
  ok('...and a zero cell, which is emptiness wearing a number',
     laneCapacity(capLane(0), 'field_9', 40) === 40);
  ok('...and a negative one, which no capacity can be',
     laneCapacity(capLane(-5), 'field_9', 40) === 40);
  ok('...and text that is not a number at all',
     laneCapacity(capLane('n/a'), 'field_9', 40) === 40);
  ok('a numeric STRING is a number -- Decimal columns arrive that way',
     laneCapacity(capLane('12.5'), 'field_9', 40) === 12.5);
  ok('a lane with no row behind it falls back, and does not throw',
     laneCapacity(capLane(undefined), 'field_9', 40) === 40);
  ok('no capacity field configured = the constant, untouched',
     laneCapacity(capLane(10), '', 40) === 40);
  ok('a resource number with NO constant still gives a denominator',
     laneCapacity(capLane(10), 'field_9', 0) === 10);
  ok('neither one = 0, which laneLoad reads as "no percentage"',
     laneCapacity(capLane(''), 'field_9', 0) === 0);
}
{
  // End to end: two lanes, one constant, one resource of its own. The second
  // lane is the one that could not be measured on bench 1226 at all -- its
  // resource is TEXT, so no lane there has a row to carry `values`.
  const board = [
    { key: 'a', blocks: [blk(at(2026, 9, 15), at(2026, 9, 17))] },
    { key: 'b', blocks: [blk(at(2026, 9, 15), at(2026, 9, 17))], values: { 'field_9': 80 } },
  ];
  const r = laneLoad(board, win, { hours: NUM_HRS, capacityHours: 40, capacityField: 'field_9' });
  ok('the lane without its own number is measured against the constant',
     r.get('a').capacity === 40 && r.get('a').pct === 100, r.get('a'));
  ok('the lane with its own number is measured against THAT',
     r.get('b').capacity === 80 && r.get('b').pct === 50, r.get('b'));
  ok('...and the hours are the same 40 in both -- only the denominator moved',
     r.get('a').hours === 40 && r.get('b').hours === 40);
}
{
  // Not passing the field at all must behave exactly as before this change, or
  // every board that never configures capacity has quietly changed its answer.
  const board = [{ key: 'b', blocks: [blk(at(2026, 9, 15), at(2026, 9, 17))], values: { 'field_9': 80 } }];
  const r = laneLoad(board, win, { hours: NUM_HRS, capacityHours: 40 }).get('b');
  ok('a lane carrying values is IGNORED when no capacity field is configured',
     r.capacity === 40 && r.pct === 100, r);
}

// -- the seam, which is the half a module test normally cannot reach ---------
// Twice on this ticket a green 23/23 sat on top of wiring that did not work:
// three edits to index.jsx that never landed, and an hours column that was never
// requested from the server. Neither was visible here, because this file hands
// workload.js its rows directly and so can never ask whether anything upstream
// produced them. The ONE upstream step that is expressible is this one -- does a
// lane keep the resource row's values on its way to laneLoad -- so it is asserted
// rather than assumed. The rest (the hook requesting the column, index.jsx
// passing the id) is not expressible here and is verified in a browser instead.
const { buildLanes } = loadModule(path.join(SRC, 'widgets/Scheduler/lanes.js'));
{
  const lanes = buildLanes({
    resF: { uidt: 'LinkToAnotherRecord' }, isLink: true,
    targets: [{ key: '7', label: 'Ala', values: { 'field_9': 80 } }],
    laneValues: null, showUnassigned: true,
    unassignedKey: '__none__', unassignedLabel: 'Unassigned',
  });
  ok('buildLanes carries the resource row values through to the lane',
     lanes[0].values && lanes[0].values['field_9'] === 80, lanes[0]);
  // The Unassigned lane is not a record and never will be, so it has no number
  // of its own and must land on the constant like any unfilled resource.
  ok('...and the Unassigned lane has none, so it falls back to the constant',
     lanes[1].values === undefined && laneCapacity(lanes[1], 'field_9', 40) === 40, lanes[1]);
}
{
  // A select resource builds lanes from a field's OPTIONS -- there is no record
  // anywhere in that path, which is the measured reason the picker is greyed.
  const lanes = buildLanes({
    resF: { uidt: 'SingleSelect', options: [{ value: 'Ekipa A' }] }, isLink: false,
    targets: null, laneValues: null, showUnassigned: false,
  });
  ok('a select resource yields lanes with no row behind them',
     lanes.length === 1 && lanes[0].values === undefined, lanes[0]);
}

console.log('');
console.log(pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
