#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_spans.cjs -- T1804 S2
 *
 * S1 changed what the calendar ASKS THE SERVER FOR; S2 changes where the rows
 * that come back are DRAWN. A row that runs from the 3rd to the 7th was already
 * being fetched after S1 -- it was landing in `byDay` under its start key alone,
 * so it appeared on the 3rd and nowhere else.
 *
 * Three properties, and the first is the one that lets this ship:
 *
 *   1. THE POINT CASE IS BYTE-IDENTICAL. No calendar in any tenant has an end
 *      field configured today, so `spanKeys(start, null)` must return exactly
 *      the one-element bucket the old `dayKey(...)` line produced. If this ever
 *      goes red, every existing calendar has changed grouping.
 *   2. A RUN COVERS EVERY DAY IT CROSSES, month and week boundaries included --
 *      the arithmetic that actually implements the feature.
 *   3. BAD DATA DEGRADES TO THE POINT CASE, never to a vanished row. An end
 *      before the start is a data-entry slip; dropping the event would make it
 *      look like a deleted record, which is a worse failure than drawing it on
 *      one day.
 *
 * `spanSeg` is asserted against the event's TRUE edges rather than the clamped
 * list, because a run continuing past the visible page must draw as a
 * continuation there -- rounding it off at the month boundary would tell the
 * user an event ends where the page happens to stop.
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const SPANS = path.join(SRC, 'widgets', 'Calendar', 'spans.js');
const spanKeys = requireExport(SPANS, 'spanKeys');
const spanSeg = requireExport(SPANS, 'spanSeg');
const MAX_SPAN_DAYS = requireExport(SPANS, 'MAX_SPAN_DAYS');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };
const eq = (a, b, w) => ok(JSON.stringify(a) === JSON.stringify(b), w, { got: a, want: b });

// KL-1085: prove the module loaded before believing anything it returns. A stub
// returning [] would make several "does not explode" checks pass while proving
// nothing at all.
ok(typeof spanKeys === 'function', 'spanKeys loaded', typeof spanKeys);
ok(typeof spanSeg === 'function', 'spanSeg loaded', typeof spanSeg);
ok(typeof MAX_SPAN_DAYS === 'number' && MAX_SPAN_DAYS > 31, 'MAX_SPAN_DAYS is a real cap', MAX_SPAN_DAYS);

// ── 1-4. THE SHARED CASE TABLE. These eighteen cases used to be written out
// here; since T1811 they live in backend/scripts/calendar_span_cases.json and are
// read by BOTH sides -- this file for the screen (spans.js::spanKeys) and
// backend/scripts/test_calendar_span_parity.py for paper (pdf_views.py::_span_keys).
// The rule now has two implementations in two languages, and two copies of date
// arithmetic drift silently: on a calendar that means the screen and the printout
// disagree by a day while neither looks broken. One table makes the drift RED.
// Each case carries its own `why`, so a failure still says what it was protecting
// rather than printing a pair of arrays.
const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'backend', 'scripts', 'calendar_span_cases.json'), 'utf8'));
ok(Array.isArray(FIX.cases) && FIX.cases.length >= 18,
   'the shared case table loaded with its cases -- an empty table would make every check below vacuous',
   FIX.cases && FIX.cases.length);
for (const c of FIX.cases) {
  eq(spanKeys(c.start, c.end, c.clampFrom, c.clampTo), c.want, c.why);
}
// The cap is a NUMBER in two codebases, so it is pinned in the table too: raising
// it on one side only is exactly the kind of change that looks local and is not.
ok(MAX_SPAN_DAYS === FIX.maxSpanDays,
   'MAX_SPAN_DAYS matches the shared table -- raising it on one side only would split the two implementations',
   { js: MAX_SPAN_DAYS, fixture: FIX.maxSpanDays });
ok(spanKeys(FIX._capCase.start, FIX._capCase.end).length === FIX.maxSpanDays,
   FIX._capCase.why || 'an unbounded end is capped rather than walked',
   spanKeys(FIX._capCase.start, FIX._capCase.end).length);

// ── 5. segments: where a day sits inside the event's OWN run. Also from the
// shared table (`segCases`), for the same reason as the span cases: paper draws
// the flat edges and the once-per-week-row label from this same verdict, so the
// two sides must agree on what an EDGE is, not only on which days are occupied.
// ⚠ edablo-dev-8b added these to the table and said this side would "pick them up
// on the next run". It would NOT have: the loop above reads `cases`, and nothing
// read `segCases` until this block did. A fixture only one side reads is just a
// file, and the failure mode is the quiet one -- both suites stay green while the
// new cases are enforced on exactly one implementation.
ok(Array.isArray(FIX.segCases) && FIX.segCases.length >= 6,
   'the shared table carries segment cases too', FIX.segCases && FIX.segCases.length);
for (const c of FIX.segCases) {
  eq(spanSeg(c.start, c.end, c.key), c.want, c.why);
}
// Kept here rather than moved into the table: this one is about how a run that
// continues PAST THE VISIBLE PAGE must draw, which is a rendering concern the
// print painter expresses differently (it paints a month at a time).
eq(spanSeg('2026-08-20', '2026-10-05', '2026-09-01'), { multi: true, first: false, last: false },
   'a day the run merely passes through is NOT an edge, even when the grid starts there');

// ── 6. buildByDay -- the bucketing itself, through the REAL function
const buildByDay = requireExport(path.join(SRC, 'widgets', 'Calendar', 'byDay.js'), 'buildByDay');
ok(typeof buildByDay === 'function', 'buildByDay loaded', typeof buildByDay);

const R = (id, start, end) => ({ Id: id, When: start, Until: end });
const keysOf = (m) => Object.keys(m).sort();

// The assertion that lets this ship: with no end column the map is what the old
// single-key loop produced, row identity included.
const point = buildByDay({
  rows: [R(1, '2026-09-14'), R(2, '2026-09-14'), R(3, '2026-09-16')],
  dateTitle: 'When', endTitle: null, setupSort: [], titleOf: null,
});
eq(keysOf(point), ['2026-09-14', '2026-09-16'], 'no end column -> one bucket per START day, exactly as before');
eq(point['2026-09-14'].map((r) => r.Id), [1, 2], 'two events on one day share that day\'s bucket');

const span = buildByDay({
  rows: [R(1, '2026-09-14', '2026-09-16')],
  dateTitle: 'When', endTitle: 'Until', setupSort: [], titleOf: null,
});
eq(keysOf(span), ['2026-09-14', '2026-09-15', '2026-09-16'],
   'ONE row with an end column fills every day of its run');
ok(span['2026-09-15'][0] === span['2026-09-14'][0],
   'the buckets hold the SAME row object -- a span is one event drawn N times, never N copies');

// An end column that is configured but EMPTY on the row is the mixed table: some
// rows span, some do not, and the ones that do not must not change behaviour.
const mixed = buildByDay({
  rows: [R(1, '2026-09-14', '2026-09-16'), R(2, '2026-09-15', null)],
  dateTitle: 'When', endTitle: 'Until', setupSort: [], titleOf: null,
});
eq(mixed['2026-09-15'].map((r) => r.Id).sort(), [1, 2],
   'a spanning row and a point row coexist in the same day bucket');
eq(keysOf(mixed).length, 3, 'the point row adds no days of its own beyond the one it sits on');

const clamped = buildByDay({
  rows: [R(1, '2026-08-01', '2026-12-31')],
  dateTitle: 'When', endTitle: 'Until', setupSort: [], titleOf: null,
  gridFrom: '2026-09-01', gridTo: '2026-09-03',
});
eq(keysOf(clamped), ['2026-09-01', '2026-09-02', '2026-09-03'],
   'the grid clamp reaches buildByDay -- a quarter-long run does not fill buckets nobody reads');

// T273's within-day sort must still run, and now it runs over buckets a row can
// be in more than one of.
const sorted = buildByDay({
  rows: [R(1, '2026-09-14T15:00'), R(2, '2026-09-14T09:00')],
  dateTitle: 'When', endTitle: null, setupSort: [], titleOf: null,
});
eq(sorted['2026-09-14'].map((r) => r.Id), [2, 1],
   'T273 still holds: with no Sort tab, a day orders by the raw date string');

// ── 7. the call sites -- arithmetic nothing uses is not a feature
const byDaySrc = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'byDay.js'), 'utf8');
ok(/for \(const k of spanKeys\(/.test(byDaySrc), 'buildByDay buckets a row over spanKeys, not over a single dayKey');

const idx = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'index.jsx'), 'utf8');
ok(/buildByDay\(/.test(idx), 'index.jsx builds its day map through buildByDay');
ok(!/const k = dayKey\(r\[dt\]\)/.test(idx), 'the old single-key bucketing line is gone, not merely bypassed');
ok(/gridFrom:/.test(idx) && /gridTo:/.test(idx), 'index.jsx passes the drawn grid as the clamp');
ok(/segOf/.test(idx) && /spanSeg\(/.test(idx), 'index.jsx exposes a segment resolver built on spanSeg');

const grid = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'MonthGrid.jsx'), 'utf8');
ok(/dayKey=\{k\}/.test(grid), 'MonthGrid tells each chip WHICH day it is being drawn in');
ok(/weekStart=\{/.test(grid), 'MonthGrid tells each chip whether it opens a row');

const chip = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'CalendarChip.jsx'), 'utf8');
// S2 refused the drag outright for two reasons; S3 answers both (a per-segment
// dnd id, and a two-date write) rather than waiving either. This asserts the
// ANSWER is present, which is the only honest way to retire the refusal.
ok(!/canDrag && !seg\?\.multi/.test(chip),
   'the S2 blanket drag refusal is GONE -- S3 answered both of its reasons');
ok(/segmentId\(/.test(chip),
   'a spanning chip registers a per-segment dnd id, which is what made the refusal necessary');

const chips = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'chips.jsx'), 'utf8');
ok(/rounded-l-none/.test(chips) && /rounded-r-none/.test(chips),
   'a continuing edge is SQUARE -- a fully rounded chip mid-run reads as an event that ends there');
ok(/showLabel/.test(chips), 'the label is written once per row, not repeated in every cell of a run');
ok(/title=\{label\}/.test(chips),
   'the hover title carries the label on EVERY segment -- the middle of a run is never unidentifiable');

// ── 8. T1804 S3: moving a RUN. The arithmetic that shifts two dates by the same
// number of days, and the id format that makes a drop a SHIFT rather than a jump.
const shiftKey = requireExport(SPANS, 'shiftKey');
const daysBetween = requireExport(SPANS, 'daysBetween');
const segmentId = requireExport(path.join(SRC, 'widgets', 'Calendar', 'useCalendarDrag.js'), 'segmentId');
ok(typeof shiftKey === 'function', 'shiftKey loaded', typeof shiftKey);
ok(typeof daysBetween === 'function', 'daysBetween loaded', typeof daysBetween);
ok(typeof segmentId === 'function', 'segmentId loaded', typeof segmentId);

eq(shiftKey('2026-09-14', 3), '2026-09-17', 'shiftKey moves forward');
eq(shiftKey('2026-09-14', -3), '2026-09-11', 'shiftKey moves back');
eq(shiftKey('2026-09-30', 1), '2026-10-01', 'shiftKey rolls the month');
eq(shiftKey('2026-12-31', 1), '2027-01-01', 'shiftKey rolls the year');
eq(shiftKey('2024-02-28', 1), '2024-02-29', 'shiftKey knows a leap day');
eq(shiftKey('nonsense', 1), null, 'shiftKey refuses an unreadable key rather than inventing today');

eq(daysBetween('2026-09-14', '2026-09-17'), 3, 'daysBetween counts forward');
eq(daysBetween('2026-09-17', '2026-09-14'), -3, 'daysBetween counts back');
eq(daysBetween('2026-09-14', '2026-09-14'), 0, 'the same day is zero days');
eq(daysBetween('2026-09-29', '2026-10-02'), 3, 'daysBetween crosses a month');
eq(daysBetween('2026-12-30', '2027-01-02'), 3, 'daysBetween crosses a year');
// DST. MEASURED in this repo's timezone (Europe/Warsaw) rather than assumed:
// 2026-03-29 is 23 hours long and 2026-10-25 is 25. The 23-hour one is the
// discriminating case -- `Math.floor((b - a) / 86_400_000)` returns ZERO for it,
// so a drag across that one night a year would write no move at all.
// ⚠ This pair is only SHARP in a DST timezone; on a UTC machine every day is 24
// hours and it passes whatever the implementation does. It is kept because the
// invariant it states -- consecutive calendar days are one day apart, always --
// is true everywhere, and because CI and this server both run in a DST zone.
eq(daysBetween('2026-03-29', '2026-03-30'), 1,
   'the 23-hour SPRING-FORWARD day is still ONE day apart (a ms subtraction floors this to 0)');
eq(daysBetween('2026-10-25', '2026-10-26'), 1, 'the 25-hour autumn day is one day apart too');
eq(daysBetween('2026-03-29', '2026-04-02'), 4, 'a span crossing the spring change counts every day');
eq(daysBetween('nonsense', '2026-09-14'), null, 'daysBetween refuses an unreadable key');

// The whole point of carrying the grabbed day in the id: a drop is a SHIFT.
// Grab Wednesday of a Mon-Fri run, drop on Thursday -> everything moves by 1.
const runStart = '2026-09-14', runEnd = '2026-09-18';
const grabbed = '2026-09-16', dropped = '2026-09-17';
const delta = daysBetween(grabbed, dropped);
eq(delta, 1, 'grabbing Wednesday and dropping on Thursday is a one-day shift');
eq([shiftKey(runStart, delta), shiftKey(runEnd, delta)], ['2026-09-15', '2026-09-19'],
   'BOTH ends move by the same delta -- the run keeps its LENGTH, which is the whole failure S2 refused to risk');
eq(daysBetween(shiftKey(runStart, delta), shiftKey(runEnd, delta)), daysBetween(runStart, runEnd),
   'the moved run is exactly as long as the original');

eq(segmentId(42, '2026-09-16'), '42@2026-09-16', 'a segment id pairs the row with the day it is drawn in');
const drag = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'useCalendarDrag.js'), 'utf8');
ok(/lastIndexOf\('@'\)/.test(drag),
   'the id is split on the LAST @ -- a row id can never contain one, but reading from the right cannot be wrong');
// NC: deleting `grabbedKey ||` here turns a SHIFT back into a JUMP -- grabbing
// the middle of a run and dropping it one cell over would restart the run at the
// drop day and change its length. Nothing else in this file would notice.
ok(/const fromKey = grabbedKey \|\| dayKey\(oldVal\);/.test(drag),
   'the move is measured from the GRABBED segment, not from the run\'s start -- that is what makes a drop a shift');
ok(/if \(hasSpan && newEnd === null\) return;/.test(drag),
   'an unreadable end ABANDONS the move -- half a move is worse than none, because it silently resizes the run');
ok(/entries\.push\(\{ tableId, rowId, ft: et/.test(drag),
   'undo records BOTH fields in one entry list, so a move cannot be half-undone');
ok(/const patch = hasSpan \? \{ \[dt\]: newVal, \[et\]: newEnd \}/.test(drag),
   'both dates travel in ONE patch, so the server never sees a half-moved run');

const chipSrc = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'CalendarChip.jsx'), 'utf8');
ok(/seg\?\.multi && dayKey \? segmentId\(/.test(chipSrc),
   'only a SPANNING chip takes a segment id -- a point chip keeps its bare id, so today\'s path is unchanged');
ok(/draggingId/.test(chipSrc), 'every segment of a travelling run dims, not only the one under the pointer');

// ── 9. T1804 S4: RESIZING a run by its edges.
const clampEdge = requireExport(SPANS, 'clampEdge');
const resizeId = requireExport(path.join(SRC, 'widgets', 'Calendar', 'useCalendarDrag.js'), 'resizeId');
ok(typeof clampEdge === 'function', 'clampEdge loaded', typeof clampEdge);
ok(typeof resizeId === 'function', 'resizeId loaded', typeof resizeId);

const S = '2026-09-14', E = '2026-09-18';
eq(clampEdge('end', '2026-09-20', S, E), '2026-09-20', 'pulling the END later just lands there');
eq(clampEdge('end', '2026-09-16', S, E), '2026-09-16', 'pulling the END earlier (still after the start) lands there');
eq(clampEdge('start', '2026-09-12', S, E), '2026-09-12', 'pulling the START earlier just lands there');
eq(clampEdge('start', '2026-09-17', S, E), '2026-09-17', 'pulling the START later (still before the end) lands there');
// The clamp. Not a refusal, and emphatically not a swap.
eq(clampEdge('start', '2026-09-25', S, E), E,
   'dragging the START past the end gives a ONE-DAY event -- it does NOT drag the end along');
eq(clampEdge('end', '2026-09-01', S, E), S,
   'dragging the END before the start gives a ONE-DAY event -- it does NOT move the start');
eq(clampEdge('start', S, S, E), S, 'dropping an edge where it already is returns that day, not null');
// A point row: no end yet. Both edges are the same day, and stretching the end is
// the ONLY way a run can be created from the grid at all.
eq(clampEdge('end', '2026-09-20', S, null), '2026-09-20',
   'a row with NO end can be stretched into a run -- otherwise a run could never be made from the grid');
eq(clampEdge('start', '2026-09-20', S, null), S,
   'a row with no end is a one-day run, so its start cannot be pushed past itself');
eq(clampEdge('end', 'nonsense', S, E), null, 'an unreadable drop day writes nothing rather than guessing');
eq(clampEdge('sideways', '2026-09-20', S, E), null, 'an unknown edge name writes nothing');

eq(resizeId(42, 'end'), 'resize:end:42', 'a resize id names the edge and the row');
ok(resizeId(42, 'end') !== segmentId(42, '2026-09-18'),
   'a resize id and a move id can never collide -- two gestures, two grammars');

// THE DISPATCH, called for real rather than read. A resize id contains no '@',
// so the move grammar would happily read `resize:end:42` as a row id -- the two
// must never be confused, and this is the only place that decides.
// ⚠ This replaced a source-position assertion that could NOT do the job:
// wrapping the resize call in `null && ...` keeps the text in place and left
// every check green (measured 2026-09-22). A gate that reads source can tell you
// a call appears; only calling it tells you it decides.
const parseDragId = requireExport(path.join(SRC, 'widgets', 'Calendar', 'useCalendarDrag.js'), 'parseDragId');
ok(typeof parseDragId === 'function', 'parseDragId loaded', typeof parseDragId);
eq(parseDragId('resize:end:42'), { kind: 'resize', edge: 'end', id: '42' },
   'a resize handle is read as a RESIZE, not as a row whose id starts with "resize"');
eq(parseDragId('resize:start:42'), { kind: 'resize', edge: 'start', id: '42' }, 'and the start edge too');
eq(parseDragId('42@2026-09-18'), { kind: 'move', id: '42', key: '2026-09-18' },
   'a segment id is a MOVE carrying the grabbed day');
eq(parseDragId('42'), { kind: 'move', id: '42', key: null },
   'a bare row id is a MOVE with no grabbed day -- the path every calendar is on today');
eq(parseDragId('resize:sideways:42'), { kind: 'move', id: 'resize:sideways:42', key: null },
   'an unknown edge name is NOT a resize -- it falls through rather than resizing by a name nobody defined');
const dragSrc = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'useCalendarDrag.js'), 'utf8');
ok(/if \(d\.kind === 'resize'\) \{ setDragRow\(null\); return; \}/.test(dragSrc),
   'a resize sets NO dragRow -- a ghost chip under the cursor would say the event is being moved');
// T2052: the write goes through the drag queue (queueWrite) now; still ONE field.
ok(/queueWrite\(rRowId, \{ \[ft\]: nextVal \}/.test(dragSrc),
   'a resize writes ONE field -- the edge that was held, and nothing else');
ok(/'Resize event'/.test(dragSrc), 'the undo entry says Resize, not Move -- two gestures read differently in the undo list');
ok(/const canResize = canDrag && endFieldId != null/.test(dragSrc),
   'resizing needs an end field to write into -- a handle without one is a control the renderer cannot honour');

const chipSrc2 = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'CalendarChip.jsx'), 'utf8');
ok(/grips && seg\?\.first/.test(chipSrc2) && /grips && seg\?\.last/.test(chipSrc2),
   'a grip appears only at the run\'s TRUE edges, so a run continuing past the page grows no handle at the page break');
const chipsSrc2 = fs.readFileSync(path.join(SRC, 'widgets', 'Calendar', 'chips.jsx'), 'utf8');
ok(/e\.stopPropagation\(\); lz\.onPointerDown/.test(chipsSrc2),
   'the grip stops the press reaching the chip -- otherwise one pointerdown starts BOTH a move and a resize');
ok(/aria-label=\{label\}/.test(chipsSrc2),
   'a 6px grip with no text needs an accessible name, or it is a control only a mouse can find');

// ── 10. T1804 S5: the control, and the two places a new config key can vanish.
const cfg = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'CalendarDisplayCfg.jsx'), 'utf8');
ok(/End date field/.test(cfg), 'the calendar config offers an End date field');
ok(/endFieldId:v\|\|undefined/.test(cfg), 'it writes `endFieldId` -- the key widgets/Calendar/index.jsx actually reads');
ok(!/endDateField/.test(cfg),
   'it does NOT resurrect `endDateField` from the dead panel -- that key never had a reader and carries no user state (T1804 says so outright)');
ok(/dateOpts\.filter\(o=>String\(o\.value\)!==String\(c\.dateFieldId\)\)/.test(cfg),
   'the end picker excludes the field already chosen as the start -- a field cannot be both ends of itself');
ok(/endDead&&<StaleFieldNote/.test(cfg),
   'a deleted or retyped end field says so, like every other picker on this panel (T68)');

// A key that reaches no bucket is saved into the void; a key missing from the
// table-scoped reset survives a data-source change pointing at the OLD table's
// field. Both are silent, and DoD #19 is the same class one layer down.
const env = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'envelopeMachinery.js'), 'utf8');
const tsk = env.slice(env.indexOf('TABLE_SCOPED_KEYS'), env.indexOf('];', env.indexOf('TABLE_SCOPED_KEYS')));
ok(/'endFieldId'/.test(tsk),
   'endFieldId is TABLE-SCOPED -- without it, changing the data source leaves the calendar pointing at a field of the old table');
ok(/'dateFieldId'/.test(tsk), 'and so is dateFieldId, the start it is paired with');
// No allowlist to update: unknown keys fall through to the typeConfig bucket.
// Asserted so that if one is ever ADDED, this says which key it has to admit.
ok(/else \{ tcPatch\[k\] = v; \}/.test(env),
   'an unrecognised key still routes to typeConfig -- if that default ever becomes an allowlist, endFieldId must join it');

// T1811: print is a SECOND consumer of the end field, and the widget is the only
// place that can declare it. Missing from `fieldIds` the server never fetches the
// value; missing from `calendar` it does not know which column it is. Either way
// a correct backend painter still prints every run on its start day.
const printState = idx.slice(idx.indexOf('usePrintState('), idx.indexOf('// T790: schema THEN rows'));
ok(/fieldIds: \[dateFieldId, endFieldId,/.test(printState),
   'print FETCHES the end field -- without it a fixed painter reads undefined and cannot work');
ok(/calendar: \{ dateFieldId, endFieldId:/.test(printState),
   'print is TOLD which column the end is -- the value alone is not enough');

// T2050: the help registry is split across help/registry*.js (the calendar
// block lives in registry.calendar.js) -- read them all, not one by name.
const HELP_DIR = path.join(SRC, 'help');
const reg = fs.readdirSync(HELP_DIR).filter((f) => /^registry.*\.js$/.test(f))
  .map((f) => fs.readFileSync(path.join(HELP_DIR, f), 'utf8')).join('\n');
ok(/'calendar\.endField'/.test(reg), 'the control has a help entry (DoD 15)');

if (fails.length) {
  console.error(`FAIL test_calendar_spans: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_calendar_spans (${pass} checks)`);
