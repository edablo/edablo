#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2608: the calendar's hour grid -- widgets/Calendar/timeGrid.js and the shared utils/timeMath.js.
 * Pure rules, no look: where an entry stands, what a drag writes, and the two days a year the
 * clock changes. Runs itself once per time zone (TZ is read at start), as test_scheduler_day_dates does. */
const path = require('path');
const { spawnSync } = require('child_process');
const ZONES = ['Europe/Warsaw', 'America/New_York', 'Asia/Tokyo', 'Australia/Lord_Howe'];
if (!process.env.T2608_ZONE) {
  const bad = ZONES.filter((TZ) => spawnSync(process.execPath, [__filename], { env: { ...process.env, TZ, T2608_ZONE: TZ }, stdio: 'inherit' }).status !== 0);
  console.log(bad.length ? 'failed in ' + bad.join(', ') : 'all zones passed, 0 failed');
  process.exit(bad.length ? 1 : 0);
}
const { loadModule } = require('./src_module.cjs');
const fs = require('fs');
const src = (...p) => path.join(__dirname, '..', 'src', ...p);
const G = loadModule(src('widgets', 'Calendar', 'timeGrid.js'));
const T = loadModule(src('utils', 'timeMath.js'));
const S = loadModule(src('widgets', 'Scheduler', 'schedulerMath.js'));
for (const m of [G, T, S]) if (m.__error) { console.error(m.__error); process.exit(2); }
const Z = process.env.T2608_ZONE;
let failed = 0, bad = [];
const ok = (n, c, d) => { if (!c) failed++; console.log((c ? 'PASS  ' : 'FAIL  ') + Z + ' ' + n + (c ? '' : '  -- ' + JSON.stringify(d))); };
const eq = (n, got, exp) => ok(n, JSON.stringify(got) === JSON.stringify(exp), { got, exp });
const MIN = 60000, HOUR = 60 * MIN, DAY = 24 * HOUR;
const at = (y, m, d, h = 0, mi = 0) => new Date(y, m - 1, d, h, mi).getTime();
const hm = (ms) => { const d = new Date(ms); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
const ymd = (ms) => { const d = new Date(ms); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };

// --- one copy: the scheduler reads the very functions of the shared module -------------
// (the loader evaluates each file on its own, so identity cannot be asked; the source can)
const defines = (file, name) => new RegExp('(function|const)\\s+' + name + '\\b').test(fs.readFileSync(file, 'utf8'));
const SHARED = ['startOfDay', 'startOfWeek', 'startOfMonth', 'packLanes', 'isoAt', 'atMinute', 'addDays'];
eq('the scheduler and the calendar define none of the shared time functions themselves',
  [src('widgets', 'Scheduler', 'schedulerMath.js'), src('widgets', 'Scheduler', 'dayDates.js'), src('widgets', 'Calendar', 'timeGrid.js')].flatMap((f) => SHARED.filter((n) => defines(f, n)).map((n) => path.basename(f) + ':' + n)), []);
ok('and the scheduler still hands them out', typeof S.packLanes === 'function' && typeof S.startOfDay === 'function' && S.HOUR_MS === T.HOUR_MS && S.packLanes([]).lanes === 1);

// --- settings -------------------------------------------------------------------------
eq('defaults: 8 to 18, 15 minutes, M', (({ first, last, step, hourPx, defaultLength }) => [first, last, step, hourPx, defaultLength])(G.gridSettings({})), [8, 18, 15, 56, 30]);
eq('nonsense is repaired, not obeyed', (({ first, last, step }) => [first, last, step])(G.gridSettings({ dayStart: 30, dayEnd: 2, snapMinutes: 7 })), [23, 24, 15]);
eq('a chosen step and hours are kept', (({ first, last, step }) => [first, last, step])(G.gridSettings({ dayStart: '6', dayEnd: '22', snapMinutes: 30 })), [6, 22, 30]);

// --- reading rows ----------------------------------------------------------------------
const startF = { title: 'Start', uidt: 'Date', date_include_time: true }, endF = { title: 'End', uidt: 'Date', date_include_time: true };
const dayF = { title: 'Day', uidt: 'Date' }, lenF = { title: 'Minutes', uidt: 'Number' }, durF = { title: 'Length', uidt: 'Duration' };
const iso = (ms) => new Date(ms).toISOString();
const row = (id, s, e) => ({ Id: id, Start: iso(s), End: e == null ? null : iso(e) });
const tue = at(2026, 12, 22);
let e = G.readEntry(row(1, at(2026, 12, 22, 9), at(2026, 12, 22, 9, 45)), { startF, endF });
eq('start and end as two fields', [hm(e.start), hm(e.end), e.hasEnd, e.allDay], ['09:00', '09:45', true, false]);
e = G.readEntry({ Id: 2, Start: iso(at(2026, 12, 22, 9)), Minutes: 90 }, { startF, lengthF: lenF, lengthUnit: 'minutes' });
eq('start and a length in minutes', [hm(e.end), e.hasEnd], ['10:30', true]);
e = G.readEntry({ Id: 2, Start: iso(at(2026, 12, 22, 9)), Minutes: 1.5 }, { startF, lengthF: lenF, lengthUnit: 'hours' });
eq('start and a length in hours', hm(e.end), '10:30');
e = G.readEntry({ Id: 2, Start: iso(at(2026, 12, 22, 9)), Length: 2700 }, { startF, lengthF: durF, lengthUnit: 'hours' });
eq('a duration field is seconds whatever the unit setting says', hm(e.end), '09:45');
e = G.readEntry({ Id: 3, Start: iso(at(2026, 12, 22, 9)) }, { startF, defaultLength: 30 });
eq('no end and no length: the default length, marked as not real', [hm(e.end), e.hasEnd], ['09:30', false]);
e = G.readEntry({ Id: 3, Start: iso(at(2026, 12, 22, 9)), End: iso(at(2026, 12, 22, 8)) }, { startF, endF, defaultLength: 30 });
eq('an end before the start is no end', [hm(e.end), e.hasEnd], ['09:30', false]);
e = G.readEntry({ Id: 4, Day: '2026-12-22' }, { startF: dayF });
eq('a date without a time is an all-day entry of that day', [e.allDay, ymd(e.start), hm(e.start), ymd(e.end - 1)], [true, '2026-12-22', '00:00', '2026-12-22']);
e = G.readEntry(row(5, at(2026, 12, 22, 9), at(2026, 12, 24, 9)), { startF, endF });
eq('an entry of a day or longer goes to the all-day strip', e.allDay, true);
eq('a row without a start is no entry', [G.readEntry({ Id: 6, Start: null }, { startF }), G.readEntry(null, { startF })], [null, null]);

// --- hours shown -----------------------------------------------------------------------
const mk = (id, s, en, allDay = false) => ({ id, start: s, end: en, hasEnd: true, allDay });
eq('entries inside the hours leave them alone', G.hourRange([mk(1, at(2026, 12, 22, 9), at(2026, 12, 22, 17))], [tue], 8, 18), { first: 8, last: 18 });
eq('an early and a late entry widen the grid to whole hours', G.hourRange([mk(1, at(2026, 12, 22, 6, 30), at(2026, 12, 22, 7)), mk(2, at(2026, 12, 22, 19), at(2026, 12, 22, 20, 15))], [tue], 8, 18), { first: 6, last: 21 });
eq('an entry of another day does not', G.hourRange([mk(1, at(2026, 12, 23, 5), at(2026, 12, 23, 6))], [tue], 8, 18), { first: 8, last: 18 });
eq('an entry over midnight opens the day to its end', G.hourRange([mk(1, at(2026, 12, 22, 22), at(2026, 12, 23, 1))], [tue], 8, 18), { first: 8, last: 24 });
eq('an entry ending exactly at midnight too', G.hourRange([mk(1, at(2026, 12, 22, 22), at(2026, 12, 23, 0))], [tue], 8, 18).last, 24);
eq('all-day entries do not widen the hours', G.hourRange([mk(1, tue, tue + DAY, true)], [tue], 8, 18), { first: 8, last: 18 });

// --- side by side ----------------------------------------------------------------------
const v = (id, h1, m1, h2, m2) => mk(id, at(2026, 12, 22, h1, m1), at(2026, 12, 22, h2, m2));
let L = G.layoutDay([v(1, 9, 0, 9, 45), v(2, 9, 0, 9, 30), v(3, 9, 30, 10, 15), v(4, 9, 0, 9, 45), v(5, 13, 0, 13, 30), v(6, 13, 30, 14, 0)], tue);
const by = Object.fromEntries(L.map((x) => [x.id, [x.lane, x.lanes]]));
eq('three at 09:00 share the column in three lanes; the fourth takes the lane that got free', [by[2], by[1], by[4], by[3]], [[0, 3], [1, 3], [2, 3], [0, 3]]);
eq('a quiet afternoon is not squeezed by the morning; entries that only meet stay full width', [by[5], by[6]], [[0, 1], [0, 1]]);
eq('minutes of the day', L.filter((x) => x.id === 3).map((x) => [x.from, x.to]), [[570, 615]]);
L = G.layoutDay([mk(1, at(2026, 12, 22, 23), at(2026, 12, 23, 1))], tue);
eq('an entry over midnight is cut at the end of the first day', [L[0].from, L[0].to, L[0].cutTop, L[0].cutBottom], [1380, 1440, false, true]);
L = G.layoutDay([mk(1, at(2026, 12, 22, 23), at(2026, 12, 23, 1))], at(2026, 12, 23));
eq('and stands at the top of the second', [L[0].from, L[0].to, L[0].cutTop, L[0].cutBottom], [0, 60, true, false]);
eq('all-day and other days are not in the column', G.layoutDay([mk(1, tue, tue + DAY, true), v(2, 9, 0, 10, 0)], at(2026, 12, 21)).length, 0);
// 28 visits a day for four practitioners (the clinic demo): never more lanes than people at once
const clinic = []; for (let p = 0; p < 4; p++) for (let i = 0; i < 7; i++) clinic.push(mk(p * 10 + i, at(2026, 12, 22, 9 + i, p * 15 % 30), at(2026, 12, 22, 9 + i, 45 + (p * 15 % 30) % 15)));
ok('28 visits of four people: at most four lanes, every lane inside its count', G.layoutDay(clinic, tue).every((x) => x.lanes <= 4 && x.lane < x.lanes), null);

// --- all-day strip ---------------------------------------------------------------------
const week = [0, 1, 2, 3, 4, 5, 6].map((i) => at(2026, 12, 21 + i));
let A = G.layoutAllDay([mk(1, at(2026, 12, 24), at(2026, 12, 26), true), mk(2, at(2026, 12, 25), at(2026, 12, 26), true), mk(3, at(2026, 12, 19), at(2026, 12, 22), true), mk(4, at(2026, 12, 27), at(2026, 12, 30), true), v(5, 9, 0, 10, 0)], week);
const ab = Object.fromEntries(A.items.map((x) => [x.id, [x.col, x.span, x.lane, x.cutLeft, x.cutRight]]));
eq('Thu-Fri spans two columns; Fri alone goes to a second lane', [ab[1], ab[2]], [[3, 2, 0, false, false], [4, 1, 1, false, false]]);
eq('an entry from before the week is cut at the left, one running past it at the right', [ab[3], ab[4]], [[0, 1, 0, true, false], [6, 1, 0, false, true]]);
eq('timed entries are not in the strip, lanes counted', [A.items.length, A.lanes], [4, 2]);
eq('no all-day entry: no strip', G.layoutAllDay([v(5, 9, 0, 10, 0)], week).lanes, 0);
const noWeekend = week.slice(0, 5);
eq('weekend hidden: an entry Fri-Mon ends at Friday', (G.layoutAllDay([mk(1, at(2026, 12, 25), at(2026, 12, 29), true)], noWeekend).items[0] || {}).span, 1);

// --- pixels ----------------------------------------------------------------------------
eq('09:30 on a grid from 8, 56 px an hour', G.minuteToPx(570, 8, 56), 84);
eq('a pointer at 84 px is 09:30', G.pxToMinute(84, 8, 18, 56, 15), 570);
eq('snaps to the step', [G.pxToMinute(90, 8, 18, 56, 15), G.pxToMinute(90, 8, 18, 56, 5), G.pxToMinute(100, 8, 18, 56, 30)], [570, 575, 600]);
eq('never outside the shown hours', [G.pxToMinute(-50, 8, 18, 56, 15), G.pxToMinute(5000, 8, 18, 56, 15)], [480, 1080]);

// --- move, resize, create --------------------------------------------------------------
const visit = mk(1, at(2026, 12, 22, 9), at(2026, 12, 22, 9, 45));
let m = G.movedEntry(visit, at(2026, 12, 26), 12 * 60 + 15);
eq('move to Saturday 12:15 keeps 45 minutes', [ymd(m.start), hm(m.start), hm(m.end), (m.end - m.start) / MIN], ['2026-12-26', '12:15', '13:00', 45]);
m = G.movedEntry(visit, at(2026, 12, 22, 15), 9 * 60);
eq('a drop on its own place changes nothing', [m.start, m.end], [visit.start, visit.end]);
m = G.movedEntry(mk(2, at(2026, 12, 24), at(2026, 12, 26), true), at(2026, 12, 28), 0);
eq('an all-day entry moves by whole days and keeps its days', [ymd(m.start), ymd(m.end - 1), hm(m.start)], ['2026-12-28', '2026-12-29', '00:00']);
let r = G.resizedEntry(visit, tue, 10 * 60 + 30, 15);
eq('resize: the end follows, the start stays', [hm(r.start), hm(r.end)], ['09:00', '10:30']);
r = G.resizedEntry(visit, tue, 8 * 60, 15);
eq('resize above the start: one step is the shortest', [hm(r.start), hm(r.end)], ['09:00', '09:15']);
let c = G.createdRange(tue, 14 * 60, 14 * 60 + 45, 15, 30);
eq('create by dragging down', [ymd(c.start), hm(c.start), hm(c.end)], ['2026-12-22', '14:00', '14:45']);
c = G.createdRange(tue, 14 * 60 + 45, 14 * 60, 15, 30);
eq('create by dragging up is the same range', [hm(c.start), hm(c.end)], ['14:00', '14:45']);
c = G.createdRange(tue, 14 * 60, 14 * 60, 15, 30);
eq('a click without a drag is one default length', [hm(c.start), hm(c.end)], ['14:00', '14:30']);
c = G.createdRange(tue, 23 * 60 + 45, 23 * 60 + 45, 15, 60);
eq('never past midnight', [hm(c.start), ymd(c.end), hm(c.end)], ['23:45', '2026-12-23', '00:00']);

// --- what is written -------------------------------------------------------------------
const range = { start: at(2026, 12, 26, 12, 15), end: at(2026, 12, 26, 13) };
eq('two fields: both as UTC ISO', G.writePatch(range, { startF, endF }), { Start: iso(range.start), End: iso(range.end) });
eq('a resize writes the end only', G.writePatch(range, { startF, endF }, 'end'), { End: iso(range.end) });
eq('start and length in minutes', G.writePatch(range, { startF, lengthF: lenF, lengthUnit: 'minutes' }), { Start: iso(range.start), Minutes: 45 });
eq('start and length in hours', G.writePatch(range, { startF, lengthF: lenF, lengthUnit: 'hours' }), { Start: iso(range.start), Minutes: 0.75 });
eq('a duration field in seconds', G.writePatch(range, { startF, lengthF: durF }), { Start: iso(range.start), Length: 2700 });
eq('a resize with a length field writes the length only', G.writePatch(range, { startF, lengthF: lenF }, 'end'), { Minutes: 45 });
eq('neither end nor length: the start alone', G.writePatch(range, { startF }), { Start: iso(range.start) });
eq('a day field is written as a date', G.writePatch({ start: at(2026, 12, 28), end: at(2026, 12, 30) }, { startF: dayF, endF: { title: 'Last', uidt: 'Date' } }), { Day: '2026-12-28', Last: '2026-12-29' });
// stored = shown: what is written reads back as the same entry
const back = G.readEntry({ Id: 1, ...G.writePatch(range, { startF, endF }) }, { startF, endF });
eq('written values read back as what was shown', [back.start, back.end], [range.start, range.end]);

// --- T2624: over midnight ---------------------------------------------------------------
const wed = at(2026, 12, 23), dt = (ms) => ymd(ms) + ' ' + hm(ms);
const night = mk(7, at(2026, 12, 22, 22), at(2026, 12, 23, 6));
r = G.resizedEntry(night, wed, 7 * 60, 15);
eq('22:00-06:00, the edge on day two pulled to 07:00', [dt(r.start), dt(r.end)], ['2026-12-22 22:00', '2026-12-23 07:00']);
r = G.resizedEntry(mk(8, at(2026, 12, 22, 23), at(2026, 12, 23, 1)), wed, 2 * 60, 15);
eq('23:00-01:00 pulled to 02:00', dt(r.end), '2026-12-23 02:00');
r = G.resizedEntry(night, wed, 0, 15);
eq('pulled up to the top of day two: it ends at midnight', dt(r.end), '2026-12-23 00:00');
eq('where it starts, seen from each of its days', [G.startMinute(night, tue), G.startMinute(night, wed)], [1320, -120]);
// grabbed on day two at 03:00 (grid from 0, 56 px an hour), as TimeGrid.jsx does it
const grabbed = 3 * 56 - G.minuteToPx(G.startMinute(night, wed), 0, 56);
const drop = (day, y) => G.movedEntry(night, day, G.pxToMinute(y - grabbed, 0, 24, 56, 15, -24 * 60));
m = drop(wed, 3 * 56 + 3);
eq('a few pixels on the second-day part change nothing', [m.start, m.end], [night.start, night.end]);
m = drop(wed, 4 * 56);
eq('one hour down is one hour later', [dt(m.start), dt(m.end)], ['2026-12-22 23:00', '2026-12-23 07:00']);
m = drop(at(2026, 12, 24), 3 * 56);
eq('one column to the right is one day later', [dt(m.start), dt(m.end)], ['2026-12-23 22:00', '2026-12-24 06:00']);
eq('an entry of one day still stays inside the shown hours', G.pxToMinute(-50, 8, 18, 56, 15), 480);

// --- T2624: date fields without a time ----------------------------------------------------
const lastF = { title: 'Last', uidt: 'Date' };
bad = [];
for (let i = 0; i < 730; i++) {
  const d = at(2026, 1, 1 + i);
  for (const [a, b] of [[0, 30], [540, 570], [900, 945], [1425, 1440]]) {
    const w = G.writePatch(G.createdRange(d, a, b, 15, 30), { startF: dayF, endF: lastF });
    if (w.Day !== ymd(d) || w.Last !== ymd(d)) bad.push([ymd(d), a, w]);
  }
}
eq('a drag at any hour writes the day it was made on, every day of two years', bad.slice(0, 3), []);
eq('a start with a time and an end without: the same day', G.writePatch(G.createdRange(tue, 540, 570, 15, 30), { startF, endF: lastF }), { Start: iso(at(2026, 12, 22, 9)), Last: '2026-12-22' });
e = G.readEntry({ Id: 9, Start: iso(at(2026, 12, 22, 9)), Last: '2026-12-22' }, { startF, endF: lastF });
m = G.movedEntry(e, tue, 15 * 60);
eq('moved to a later hour it keeps its last day', G.writePatch(m, { startF, endF: lastF }), { Start: iso(at(2026, 12, 22, 15)), Last: '2026-12-22' });
m = G.movedEntry(e, at(2026, 12, 25), 8 * 60);
eq('moved three days on, the last day follows', G.writePatch(m, { startF, endF: lastF }), { Start: iso(at(2026, 12, 25, 8)), Last: '2026-12-25' });
eq('an end without a time has no edge to drag', G.dragRights({ startF, endF: lastF }), { move: true, resize: false, create: true });

// --- who may drag ----------------------------------------------------------------------
eq('all writable: everything', G.dragRights({ startF, endF }), { move: true, resize: true, create: true });
eq('drag switched off: nothing', G.dragRights({ allowDragEdit: false, startF, endF }), { move: false, resize: false, create: false });
eq('a role that may not edit the start: nothing moves, nothing is added', G.dragRights({ startF, endF, canEdit: (f) => f !== startF }), { move: false, resize: true, create: false });
eq('a role that may not edit the end: no move either (the end has to follow)', G.dragRights({ startF, endF, canEdit: (f) => f !== endF }), { move: false, resize: false, create: false });
eq('a formula start is read-only', G.dragRights({ startF: { title: 'S', uidt: 'FormulaDate' }, endF }), { move: false, resize: true, create: false });
eq('a read-only length: move yes (the length stays), resize no', G.dragRights({ startF, lengthF: { ...lenF, read_only: true } }), { move: true, resize: false, create: false });
eq('no end and no length: move and add, no resize', G.dragRights({ startF }), { move: true, resize: false, create: true });

// --- the days the clock changes ---------------------------------------------------------
// every day of two years: 09:00 moved one day on is 09:00, and 45 minutes stay 45 minutes
bad = [];
for (let i = 0; i < 730; i++) {
  const s = at(2026, 1, 1 + i, 9), en = s + 45 * MIN, x = G.movedEntry(mk(1, s, en), T.addDays(s, 1), T.minuteOfDay(s));
  if (hm(x.start) !== '09:00' || x.end - x.start !== 45 * MIN || T.dayDiff(s, x.start) !== 1) bad.push(ymd(s));
}
eq('a move by one day keeps the clock time and the length on every day of two years', bad, []);
bad = [];
for (let i = 0; i < 730; i++) {
  const d = at(2026, 1, 1 + i);
  for (const min of [0, 8 * 60, 12 * 60 + 15, 23 * 60 + 45]) {
    const ms = T.atMinute(d, min);
    // a time the clock skips that day does not exist; every other one reads back as itself
    if (T.minuteOfDay(ms) !== min && T.minuteOfDay(T.atMinute(d, min + 60)) - T.minuteOfDay(ms) === 60) bad.push(ymd(d) + ' ' + min);
    if (T.startOfDay(ms) !== d && min !== 0) bad.push('day ' + ymd(d) + ' ' + min);
  }
}
eq('a minute of the day is that wall time on every day of two years', bad, []);
bad = [];
for (let i = 0; i < 730; i++) {
  const d = at(2026, 1, 1 + i), w = S.windowFor('day', d + 12 * HOUR, 6, 22);
  if (hm(w.start) !== '06:00' || hm(w.end) !== '22:00') bad.push(ymd(d) + ' ' + hm(w.start) + '-' + hm(w.end));
}
eq('the scheduler day opens at 06:00 and closes at 22:00 on every day of two years (was one hour off on the change)', bad, []);
bad = [];
for (let i = 0; i < 730; i++) { const d = at(2026, 1, 1 + i, 13, 30); if (T.dayDiff(d, T.addDays(d, 7)) !== 7 || hm(T.addDays(d, 7)) !== '13:30') bad.push(ymd(d)); }
eq('a week later is seven days and the same hour', bad, []);
if (Z === 'Europe/Warsaw') {
  // 2026-03-29: 02:00 -> 03:00 (23 h). 2026-10-25: 03:00 -> 02:00 (25 h).
  eq('Warsaw, spring: the day is 23 hours long', (T.addDays(at(2026, 3, 29), 1) - at(2026, 3, 29)) / HOUR, 23);
  eq('Warsaw, spring: 09:00 is 8 elapsed hours after midnight, and still drawn at 09:00', [(T.atMinute(at(2026, 3, 29), 540) - at(2026, 3, 29)) / HOUR, T.minuteOfDay(T.atMinute(at(2026, 3, 29), 540))], [8, 540]);
  eq('Warsaw, autumn: the day is 25 hours long', (T.addDays(at(2026, 10, 25), 1) - at(2026, 10, 25)) / HOUR, 25);
  const sat = mk(1, at(2026, 3, 28, 9), at(2026, 3, 28, 9, 45)), sun = G.movedEntry(sat, at(2026, 3, 29), 540);
  eq('Warsaw: Saturday 09:00 dragged to the Sunday of the change is stored one UTC hour earlier', [new Date(sat.start).getUTCHours(), new Date(sun.start).getUTCHours(), hm(sun.start), hm(sun.end)], [8, 7, '09:00', '09:45']);
  const night = G.layoutDay([mk(1, at(2026, 3, 29, 1), at(2026, 3, 29, 4))], at(2026, 3, 29))[0];
  eq('Warsaw: 01:00-04:00 over the missing hour is drawn from 01:00 to 04:00 and lasts two hours', [night.from, night.to, (night.end - night.start) / HOUR], [60, 240, 2]);
}
console.log(failed ? failed + ' failed' : 'zone ' + Z + ' passed');
process.exit(failed ? 1 : 0);
