#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_scheduler_math.cjs -- T1307 regression guard for widgets/Scheduler/schedulerMath.js. */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/Scheduler/schedulerMath.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const M = new Function(code + NL + 'return { HOUR_MS, DAY_MS, startOfDay, startOfWeek, windowFor, stepAnchor, ticks, pctOf, blockGeometry, packLanes, snapMs, dragDeltaMs, isoAt, resourceKeys, MIN_BLOCK_PX, LABEL_MIN_PX, blockWidthPct, labelFitsInside, nextLeftPcts, byHour, labelRoomPx };')();
let pass = 0, fail = 0; const J = x => JSON.stringify(x);
function eq(label, got, exp) { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp))); }
const wed = new Date(2026, 8, 2, 13, 37).getTime();   // Wed 2026-09-02 13:37 local
const day = M.windowFor('day', wed, 6, 22);
eq('day window spans 16 h', (day.end - day.start) / M.HOUR_MS, 16);
eq('day window starts at 06:00 local', new Date(day.start).getHours(), 6);
const week = M.windowFor('week', wed);
eq('week starts on Monday', new Date(week.start).getDay(), 1);
eq('week spans 7 days', (week.end - week.start) / M.DAY_MS, 7);
eq('month window covers September', [new Date(M.windowFor('month', wed).start).getDate(), new Date(M.windowFor('month', wed).end).getMonth()], [1, 9]);
eq('step day forward', new Date(M.stepAnchor('day', wed, 1)).getDate(), 3);
eq('step week back', new Date(M.stepAnchor('week', wed, -1)).getDate(), 26);
eq('day ticks: 16 hourly labels', M.ticks('day', day).length, 16);
eq('week ticks: 7 days', M.ticks('week', week).map(t => t.label), ['31', '1', '2', '3', '4', '5', '6']);
const g = M.blockGeometry(day.start + 2 * M.HOUR_MS, day.start + 4 * M.HOUR_MS, day, 'day');
eq('block at 08-10 sits at 12.5% .. +12.5%', [Math.round(g.leftPct * 100) / 100, Math.round(g.widthPct * 100) / 100], [12.5, 12.5]);
eq('block outside the window -> null', M.blockGeometry(day.end + M.HOUR_MS, day.end + 2 * M.HOUR_MS, day, 'day'), null);
eq('block overlapping the left edge clamps', M.blockGeometry(day.start - M.HOUR_MS, day.start + M.HOUR_MS, day, 'day').clampLeft, true);
eq('open-ended block gets one snap unit', Math.round(M.blockGeometry(day.start, NaN, day, 'day').widthPct * 1000) / 1000, Math.round((15 / (16 * 60)) * 100 * 1000) / 1000);
const packed = M.packLanes([{ id: 1, start: 0, end: 10 }, { id: 2, start: 5, end: 8 }, { id: 3, start: 10, end: 12 }, { id: 4, start: 6, end: 9 }]);
eq('overlaps take separate lanes, a later block reuses lane 0', packed.blocks.map(b => [b.id, b.lane]), [[1, 0], [2, 1], [4, 2], [3, 0]]);
eq('lane count', packed.lanes, 3);
eq('empty resource still one lane', M.packLanes([]).lanes, 1);
eq('snap 15 min on the day scale', M.snapMs(7 * 60 * 1000 + 1, 'day') / 60000, 0);
eq('snap 15 min rounds up past 7.5', M.snapMs(8 * 60 * 1000, 'day') / 60000, 15);
eq('drag: half the day window = 8 h', M.dragDeltaMs(500, 1000, day, 'day') / M.HOUR_MS, 8);
eq('drag: zero width is a no-op', M.dragDeltaMs(50, 0, day, 'day'), 0);
eq('isoAt is UTC ISO', M.isoAt(Date.UTC(2026, 8, 2, 8, 0)), '2026-09-02T08:00:00.000Z');
eq('resource keys: select text', M.resourceKeys('Anna'), ['Anna']);
eq('resource keys: link array -> one key per target', M.resourceKeys([{ id: 7, value: 'Van' }, { id: 9, value: 'Truck' }]), ['7', '9']);
eq('resource keys: empty -> unassigned', M.resourceKeys(null), []);

// ── T1471: a percentage floor buys no pixels ────────────────────────────────
// blockGeometry floors the width at 0.6% of the WINDOW. At week scale that is
// 6px on a 1000px plot and at month scale 1.4px: a pastille with one letter in
// it that a finger cannot catch, and whose tooltip needs a hover a touch screen
// does not have. The floor has to be stated in pixels, which means the caller
// has to say how wide the plot is.
const PW = 1000;
eq('a lone hairline block is widened to MIN_BLOCK_PX',
   Math.round(M.blockWidthPct(0.6, 10, PW) / 100 * PW), M.MIN_BLOCK_PX);
eq('a block that is already wide enough is not touched',
   M.blockWidthPct(30, 10, PW), 30);
// The widening must never invent an overlap: two bookings an hour apart at week
// scale would read as a booking conflict, which is worse than a thin block.
eq('widening stops at the next block in the SAME lane',
   Math.round(M.blockWidthPct(0.6, 10, PW, 11) / 100 * PW), 10);
eq('a neighbour that starts immediately leaves the width alone',
   M.blockWidthPct(0.6, 10, PW, 10), 0.6);
eq('a neighbour further away than the minimum does not shrink anything',
   Math.round(M.blockWidthPct(0.6, 10, PW, 90) / 100 * PW), M.MIN_BLOCK_PX);
// Before the plot has been measured (first paint) the geometry must pass through
// untouched rather than being divided by zero.
eq('unmeasured plot: width passes through', M.blockWidthPct(0.6, 10, 0), 0.6);
eq('narrower plot needs a bigger percentage for the same 24px',
   Math.round(M.blockWidthPct(0.6, 10, 500) / 100 * 500), M.MIN_BLOCK_PX);

eq('a label does not fit inside a hairline block', M.labelFitsInside(0.6, PW), false);
eq('a label fits once the block is wide enough', M.labelFitsInside(6, PW), true);
eq('exactly at the threshold counts as fitting',
   M.labelFitsInside(M.LABEL_MIN_PX / PW * 100, PW), true);
eq('unmeasured plot: keep the label inside (no flash of outside labels)',
   M.labelFitsInside(0.6, 0), true);

// nextLeftPcts answers "what is the next block in MY lane", which is the only
// neighbour that can collide -- a block in another lane sits on its own row band.
const win2 = { start: 0, end: 1000 };
// JSON.stringify turns Infinity, NaN and null ALL into "null", so comparing the
// raw arrays would pass whether the function returns "no neighbour", "not a
// number" or nothing at all -- three different answers, one string. Name them.
const named = (a) => a.map(v => (v === Infinity ? 'Inf' : Number.isNaN(v) ? 'NaN' : v === null ? 'null' : v));
const nl = M.nextLeftPcts([
  { lane: 0, start: 0 }, { lane: 0, start: 500 }, { lane: 1, start: 100 }, { lane: 0, start: 900 },
], win2);
eq('each block points at the next start in its own lane', named(nl), [50, 90, 'Inf', 'Inf']);
eq('a lone block in its lane has no neighbour ahead',
   named(M.nextLeftPcts([{ lane: 3, start: 10 }], win2)), ['Inf']);
eq('blocks handed over out of order are still chained by time',
   named(M.nextLeftPcts([{ lane: 0, start: 800 }, { lane: 0, start: 200 }], win2)), ['Inf', 80]);

// ── T2593: the day as a list by hour, and labels that do not run over each other ──
const at = h => day.start + (h - 6) * M.HOUR_MS;
const rowsOf = l => l.map(h => [new Date(h.at).getHours(), h.blocks.map(b => b.id + b.who)]);
const two = [{ key: 7, label: 'Ann', blocks: [{ id: 2, start: at(9.5), end: at(10) }, { id: 1, start: at(5), end: at(7) }] },
             { key: 8, label: 'Bo', blocks: [{ id: 3, start: at(9), end: at(11) }, { id: 4, start: at(23), end: at(24) }] }, { key: 9, label: 'Cy' }];
eq('by hour: sorted, an early block under the first hour, one after the window left out', rowsOf(M.byHour(two, day)), [[6, ['1Ann']], [9, ['3Bo', '2Ann']]]);
eq('by hour: one resource, the key may come as text', rowsOf(M.byHour(two, day, '8')), [[9, ['3Bo']]]);
eq('by hour: a resource without blocks gives no hour', M.byHour(two, day, '9'), []);
eq('label room: full width when nothing follows', M.labelRoomPx(10, 5, 1000), 140);
eq('label room: ends before the next block', M.labelRoomPx(10, 5, 1000, 23), 74);
eq('label room: none when the next block touches', M.labelRoomPx(10, 5, 1000, 15), 0);
eq('label room: none past the end of the plot', M.labelRoomPx(96, 3, 1000), 0);

console.log(NL + pass + ' passed, ' + fail + ' failed'); process.exit(fail ? 1 : 0);
