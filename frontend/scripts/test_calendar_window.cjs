#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_window.cjs -- T1804 S1
 *
 * The calendar's fetch window moved from `windowWhere` (a POINT on one date) to
 * `overlapWhere` (an INTERVAL that belongs to the window when the two overlap).
 * Two things have to stay true, and they pull in opposite directions:
 *
 *   1. NOTHING CHANGES FOR THE CALENDARS THAT EXIST. None of them has an end
 *      field, and overlapWhere is written to return windowWhere verbatim in
 *      that case. This is the assertion that lets the swap ship before the rest
 *      of multi-day support exists.
 *   2. WITH an end field the predicate must be the overlap one, including the
 *      open-ended arm -- a row that STARTED and has no finish recorded is
 *      exactly what an interval view must keep showing.
 *
 * ⚠ The reverse substitution is the one that costs data, and T1572 wrote it
 * down after an audit proposed it: windowWhere on an interval DROPS a row that
 * started before the window and reaches into it (it fails `start >= win.start`).
 * Nothing goes red -- the grid just shows fewer rows. That is why this gate
 * asserts the SHAPE of the predicate and not merely that some string comes back.
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const CONST = path.join(SRC, 'widgets', 'Calendar', 'constants.js');
const overlapWhere = requireExport(CONST, 'overlapWhere');
const windowWhere = requireExport(CONST, 'windowWhere');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

// KL-1085: prove the module loaded before believing anything it returns. Both
// helpers returning '' is a plausible-looking answer that would make every
// comparison below pass while proving nothing.
ok(typeof overlapWhere === 'function', 'overlapWhere loaded', typeof overlapWhere);
ok(typeof windowWhere === 'function', 'windowWhere loaded', typeof windowWhere);

const FROM = '2026-09-01', TO = '2026-09-30';
const point = windowWhere('8873', 'Date', FROM, TO);
ok(point.length > 40, 'the point window is non-empty (otherwise the checks below are vacuous)', point);

// ── 1. no end field -> byte-identical to what the calendar sent before
// null / undefined / '' are the shapes an unset config key actually takes.
// `0` is deliberately NOT tested: field ids are positive, so it cannot arrive --
// and it would take the interval branch (asFieldId(0) === 0, which is != null),
// exactly as windowWhere would build `field_0` for the same input. Hardening a
// SHARED helper (the scheduler runs it too) against a value that cannot occur
// is scope this ticket has no business taking.
for (const noEnd of [null, undefined, '']) {
  ok(overlapWhere('8873', 'Date', noEnd, 'Date', FROM, TO) === point,
     `no end field (${JSON.stringify(noEnd)}) -> exactly the old point window`);
}
// an end field of a type the calendar cannot read is the same case
ok(overlapWhere('8873', 'Date', '8874', 'SingleLineText', FROM, TO) === point,
   'an end field of a non-date type -> the old point window, not a broken predicate');

// ── 2. with an end field -> the overlap predicate, both arms
const span = overlapWhere('8873', 'Date', '8874', 'Date', FROM, TO);
ok(span !== point, 'with an end field the predicate CHANGES');
ok(span.includes('field_8874'), 'the end field appears in the predicate');
ok(/"type":"lte"/.test(span) && /"type":"gte"/.test(span),
   'both bounds are present (start <= win.end, end >= win.start)');
ok(/empty/.test(span),
   'the OPEN-ENDED arm is there -- a started row with no finish must stay visible');
// The whole point of the change: a row starting BEFORE the window is no longer
// excluded by a bound on its start.
const startBound = (span.match(/"field":"field_8873","type":"gte"/g) || []).length;
ok(startBound === 0,
   'the start field carries NO gte bound any more -- that bound is what dropped rows reaching into the window');

// ── 3. the call site actually uses it
const idx = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'index.jsx'), 'utf8');
ok(/const win = overlapWhere\(/.test(idx), 'Calendar/index.jsx builds its fetch window with overlapWhere');
ok(!/windowWhere\(/.test(idx), 'Calendar/index.jsx no longer calls windowWhere directly');
ok(/endFieldId \?\? ''/.test(idx), 'endFieldId is part of dataKey -- changing it must reload the window');

if (fails.length) {
  console.error(`FAIL test_calendar_window: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_calendar_window (${pass} checks)`);
