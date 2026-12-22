#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_special_days.cjs -- T2050
 *
 * Special days are marker days read from ANOTHER table (holidays) and painted as
 * the day cell's background. The rules live in widgets/Calendar/specialDays.js
 * as pure functions, so this harness CALLS them instead of grepping the source.
 *
 * What must hold:
 *   1. CONFIG: nothing usable without a table AND a date field; mode is 'show'
 *      unless it says 'block' -- an unknown mode must never become a refusal.
 *   2. MAP: a row marks its day (or every day of its range), clamped to the
 *      visible span; two holidays on one date keep both labels; a reversed range
 *      marks only its start (same rule as the events -- a typo never vanishes).
 *   3. LANDING: a point move lands on the target; a run move lands on its new
 *      START and END (shifted by the drag, measured from the grabbed day); a
 *      resize lands on the new edge. Days a run merely crosses do not count.
 *   4. FETCH COLUMNS: only the fields the marks read.
 */
'use strict';
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const MOD = path.join(SRC, 'widgets', 'Calendar', 'specialDays.js');
const normSpecialDays = requireExport(MOD, 'normSpecialDays');
const buildSpecialDayMap = requireExport(MOD, 'buildSpecialDayMap');
const landingKeys = requireExport(MOD, 'landingKeys');
const specialDayFields = requireExport(MOD, 'specialDayFields');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };
const eq = (a, b, w) => ok(JSON.stringify(a) === JSON.stringify(b), w, { got: a, want: b });

// KL-1085: prove the module loaded before believing what it returns.
for (const [n, f] of Object.entries({ normSpecialDays, buildSpecialDayMap, landingKeys, specialDayFields })) {
  ok(typeof f === 'function', n + ' loaded', typeof f);
}

// 1. CONFIG
eq(normSpecialDays(null), null, 'no config -> null');
eq(normSpecialDays({ tableId: 1327 }), null, 'table without date field -> null');
eq(normSpecialDays({ dateFieldId: 16502 }), null, 'date field without table -> null');
const full = normSpecialDays({ tableId: '1327', dateFieldId: 'field_16502', labelFieldId: 16499, mode: 'block', color: '#c00' });
eq(full, { tableId: 1327, dateFieldId: 16502, endFieldId: null, labelFieldId: 16499, color: '#c00', mode: 'block' },
  'ids normalised (string / field_ prefix), mode and colour kept');
eq(normSpecialDays({ tableId: 1, dateFieldId: 2, mode: 'nonsense' }).mode, 'show', 'unknown mode falls back to show, never to block');
eq(normSpecialDays({ tableId: 1, dateFieldId: 2 }).mode, 'show', 'absent mode is show');

// 2. MAP
const titles = { dateTitle: 'Data', endTitle: 'Do', labelTitle: 'Swieto' };
const rows = [
  { Data: '2026-11-11', Swieto: 'Narodowe Swieto Niepodleglosci' },
  { Data: '2026-11-11', Swieto: 'Second marker' },
  { Data: '2026-12-24', Do: '2026-12-26', Swieto: 'Swieta' },
  { Data: '2026-11-20', Do: '2026-11-18', Swieto: 'Reversed' },
  { Data: null, Swieto: 'No date' },
  { Data: '2026-11-30T00:00:00Z', Swieto: { value: 'Select-shaped' } },
];
const m = buildSpecialDayMap(rows, titles, '2026-10-26', '2026-12-25');
eq(m['2026-11-11'], ['Narodowe Swieto Niepodleglosci', 'Second marker'], 'two holidays on one date keep both labels in order');
eq(m['2026-12-24'], ['Swieta'], 'range marks its first day');
eq(m['2026-12-25'], ['Swieta'], 'range marks a middle day');
ok(!('2026-12-26' in m), 'range clamped to the visible span', Object.keys(m));
eq(m['2026-11-20'], ['Reversed'], 'reversed range marks its start day');
ok(!('2026-11-19' in m), 'reversed range marks nothing else');
eq(m['2026-11-30'], ['Select-shaped'], 'datetime value and object-shaped label');
eq(Object.keys(m).length, 5, 'nothing else marked (row without a date skipped)', Object.keys(m));
eq(buildSpecialDayMap(rows, { dateTitle: 'Data' }, null, null)['2026-11-11'], ['', ''], 'no label field -> marked with empty labels');
eq(buildSpecialDayMap(null, titles), {}, 'no rows -> empty map');
eq(buildSpecialDayMap(rows, { dateTitle: null }), {}, 'unresolved date field -> empty map, not every day');

// 3. LANDING
eq(landingKeys({ kind: 'move', targetKey: '2026-11-11', fromKey: '2026-11-10', startKey: '2026-11-10' }),
  ['2026-11-11'], 'point move lands on the target');
eq(landingKeys({ kind: 'move', targetKey: '2026-11-12', fromKey: '2026-11-04', startKey: '2026-11-03', endKey: '2026-11-05' }),
  ['2026-11-11', '2026-11-13'], 'run grabbed on its middle day: new start and end, shifted by the drag');
const crossing = landingKeys({ kind: 'move', targetKey: '2026-11-11', fromKey: '2026-11-09', startKey: '2026-11-09', endKey: '2026-11-13' });
eq(crossing, ['2026-11-11', '2026-11-15'], 'run moved over a holiday: only its ends are tested');
ok(!crossing.includes('2026-11-12'), 'a day a run merely crosses is not a landing');
eq(landingKeys({ kind: 'resize', targetKey: '2026-11-11', fromKey: null, startKey: '2026-11-09', endKey: '2026-11-10' }),
  ['2026-11-11'], 'resize lands on the new edge');
eq(landingKeys({ kind: 'move', targetKey: null }), [], 'no target -> nothing lands');
eq(landingKeys({ kind: 'move', targetKey: '2026-11-11', fromKey: '2026-12-31', startKey: '2026-12-31', endKey: '2027-01-02' }),
  ['2026-11-11', '2026-11-13'], 'run moved back across a year boundary');

// 4. FETCH COLUMNS
eq(specialDayFields(full), 'field_16502,field_16499', 'date + label only');
eq(specialDayFields(normSpecialDays({ tableId: 1, dateFieldId: 5, endFieldId: 6, labelFieldId: 5 })), 'field_5,field_6', 'deduplicated');
eq(specialDayFields(null), '', 'no config -> no columns');

if (fails.length) {
  console.error(`FAIL test_calendar_special_days: ${fails.length} failed, ${pass} passed`);
  fails.forEach((f) => console.error('  - ' + f));
  process.exit(1);
}
console.log(`OK test_calendar_special_days: ${pass} assertions`);
