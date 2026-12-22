#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_drag.cjs (T1479 action 4, second Calendar seam)
 *
 * Dragging an event chip to another day left `CalendarWidget` as
 * `useCalendarDrag`. It is a small hook guarding a write, and every fact below
 * was invisible while it sat between the toolbar popovers and 350 lines of JSX
 * -- which is the point: none of them is enforced by anything else.
 *
 *  1. `canDrag` IS FIVE CONDITIONS AND TWO OF THEM ARE ABOUT FINGERS. T711 took
 *     chip drag off phones (`touch-action:none` blocked the page scroll, and
 *     drag jitter PATCHed dates by accident). T1346 then found the viewport was
 *     the wrong instrument -- an iPad is above `md` and is still a finger -- so
 *     `isTouchUI()` stands BESIDE `useNarrowViewport()`. Either one alone leaves
 *     the bug live on one device class, and neither failure shows on a desktop.
 *  2. THE MOVE IS OPTIMISTIC, THE UNDO ENTRY IS NOT. The row flips locally
 *     first; the inverse is registered on `undoStore` inside `.then`, i.e. only
 *     after the server took the write; `.catch` puts the old value back. Record
 *     the undo beside the optimistic flip and the user is offered an undo for a
 *     move that never happened.
 *  3. A DROP ON THE ORIGIN DAY RETURNS BEFORE THE REQUEST. Pick a chip up, put
 *     it back: no PATCH, no undo entry. If that guard slid below the request the
 *     server would no-op, but the undo stack would fill with empty moves.
 *  4. ONLY THE DATE PREFIX MOVES -- a datetime keeps its time-of-day.
 *  5. THE OVERLAY IS CLEARED BEFORE THE GUARDS, so a drop on nothing does not
 *     leave a chip stuck to the cursor.
 *  6. CANCEL IS ITS OWN CALLBACK. `handleDragEnd` reads `ev.over`, which a
 *     cancel has not got; folding the two together would run the drop path.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const { freeNames, objectReturnKeys, destructuredKeys, stripComments } = require('./lib/freeVars.cjs');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const HOOK = 'widgets/Calendar/useCalendarDrag.js';
const hook = read(HOOK);
const code = stripComments(hook);
const widgetRaw = read('widgets/Calendar/index.jsx');
const widget = stripComments(widgetRaw);

// ── 0. the seam itself ──────────────────────────────────────────────────────
ok('useCalendarDrag reads nothing it is not given', freeNames(hook).length === 0, freeNames(hook));

{
  const promised = objectReturnKeys(hook, 'useCalendarDrag');
  const taken = destructuredKeys(widget, 'useCalendarDrag');
  ok('the hook returns a plain object literal', Array.isArray(promised), 'a spread hides the promise');
  ok('the widget takes only what is promised',
     taken.length > 3 && taken.every(k => (promised || []).includes(k)),
     taken.filter(k => !(promised || []).includes(k)));
  ok('and nothing is promised that the widget does not take',
     (promised || []).every(k => taken.includes(k)),
     (promised || []).filter(k => !taken.includes(k)));
}

// The write surface moved WHOLESALE: the widget must no longer be able to make
// this PATCH, register an undo entry, or raise the failure toast on its own.
for (const gone of ['patchBrRecord', 'undoStore', 'showToast', 'useDndSensors', 'isTouchUI', 'useNarrowViewport']) {
  ok(`the widget no longer imports ${gone}`,
     !new RegExp(`^import[^\\n]*\\b${gone}\\b`, 'm').test(widgetRaw),
     `${gone} is still imported by index.jsx -- half the seam stayed behind`);
}

// ── 1. canDrag, and the two independent finger tests ────────────────────────
{
  const i = code.indexOf('canDrag =');
  const expr = i < 0 ? '' : code.slice(i, code.indexOf(';', i));
  ok('canDrag exists in the hook', i >= 0, 'canDrag not found');
  ok('canDrag defaults ON unless the designer turned it off', /allowDragEdit !== false/.test(expr), expr);
  ok('...and needs a table and a date field', /!!tableId/.test(expr) && /dateFieldId != null/.test(expr), expr);
  ok('...refuses on a NARROW viewport (T711)', /!narrowCal/.test(expr),
     'chip drag is back on phones: touch-action:none blocks the page scroll');
  ok('...and refuses on a TOUCH ui at ANY width (T1346)', /!isTouchUI\(\)/.test(expr),
     'an iPad is above md and is still a finger -- the viewport test does not cover it');
  ok('the two are separate tests, not one', /narrowCal/.test(expr) && /isTouchUI/.test(expr) &&
     expr.indexOf('narrowCal') !== expr.indexOf('isTouchUI'), expr);
}

// ── 2..5. the drop path, read as an ORDER, not as a set of lines ────────────
{
  const i = code.indexOf('const handleDragEnd');
  const body = i < 0 ? '' : code.slice(i, code.indexOf('}, [rows,', i));
  ok('handleDragEnd exists', i >= 0 && body.length > 100, 'handleDragEnd not found');

  // T1804 S4 SPLIT THE BODY, and this is a correctness fix rather than tidying.
  // handleDragEnd now carries TWO gestures: a resize branch that returns, then
  // the move path. Every `at(...)` below compares POSITIONS, so once the resize
  // branch appeared -- with its own setRows / patchBrRecord / undoStore.record --
  // `at('patchBrRecord(')` started finding the RESIZE call and these assertions
  // silently began measuring the wrong gesture. Three of them still passed, which
  // is the dangerous part: they were green about code they were no longer
  // reading. `moveBody` is the move path alone, `rzBody` the resize branch alone,
  // and each gesture is now asserted against its own code.
  const at = (needle) => body.indexOf(needle);
  const mvStart = body.indexOf('const { id, key: grabbedKey } = drag;');
  const moveBody = mvStart < 0 ? '' : body.slice(mvStart);
  const rzStart = body.indexOf('if (rz) {');
  const rzBody = (rzStart < 0 || mvStart < 0) ? '' : body.slice(rzStart, mvStart);
  ok('the two gestures are separable in handleDragEnd',
     moveBody.length > 200 && rzBody.length > 200,
     'the resize branch and the move path could not be told apart -- every position check below would measure whichever came first');
  const atMove = (needle) => moveBody.indexOf(needle);

  ok('the overlay is cleared BEFORE any guard',
     at('setDragRow(null)') >= 0 && at('setDragRow(null)') < at('const overId'),
     'a drop on nothing leaves a chip stuck to the cursor');
  ok('a drop outside a day cell returns',
     /startsWith\('day:'\)\) return;/.test(body), 'a drop on the toolbar would PATCH a date');

  // ── the RESIZE gesture, asserted against its own branch
  // T2052: both gestures write through `queueWrite` (the widget's one-at-a-time
  // queue) instead of calling patchBrRecord inline; the properties are unchanged.
  ok('a resize writes ONE field, the edge that was held',
     /queueWrite\(rRowId, \{ \[ft\]: nextVal \}, \{ \[ft\]: cur \}\)/.test(rzBody),
     'a resize that wrote both dates would move the edge the user is not holding');
  ok('...optimistically, and reverted on failure',
     rzBody.indexOf('setRows(') >= 0 && rzBody.indexOf('setRows(') < rzBody.indexOf('queueWrite(') &&
     /\.catch\(\([\s\S]{0,300}?\[ft\]: cur/.test(rzBody) && /\.catch\(\([\s\S]{0,400}?\.\.\.back/.test(rzBody),
     'a refused resize would stay on screen at a length the server never accepted');
  ok('...and its undo entry is registered inside .then, named Resize',
     /\.then\(\(done\) => \{[\s\S]{0,400}?undoStore\.record\(/.test(rzBody) && /'Resize event'/.test(rzBody),
     'an undo offered for a resize the server refused, or one indistinguishable from a move');
  ok('...and an edge dropped where it already sits writes nothing',
     /if \(dayKey\(cur\) === wantK\) return;/.test(rzBody),
     'grabbing a handle and letting go would fill the undo stack with empty resizes');
  // T1804 S3 re-anchored this, and the intent is UNCHANGED: the guard must stand
  // above the request. What moved is which day counts as the origin. It used to
  // be the row's own date, which is right for a point chip and wrong for a run --
  // a spanning event is drawn in several cells, so "where it came from" is the
  // SEGMENT the pointer grabbed, and `fromKey` is that (falling back to
  // dayKey(oldVal) when there is no segment, i.e. for every calendar today).
  // Anchoring on the old spelling would have made this gate pass only while the
  // guard could not handle runs at all.
  ok('a drop on the ORIGIN day returns BEFORE the request',
     atMove('fromKey === targetKey') >= 0 &&
     atMove('fromKey === targetKey') < atMove('queueWrite('),
     'picking a chip up and putting it back would fill the undo stack with empty moves');
  ok('...and the origin day is the GRABBED segment, not the run\'s start',
     /const fromKey = grabbedKey \|\| dayKey\(oldVal\);/.test(moveBody),
     'measuring from the run start turns a one-cell drag of a 5-day event into a jump that resizes it');
  ok('the row flips optimistically BEFORE the request',
     atMove('setRows(') >= 0 && atMove('setRows(') < atMove('queueWrite('),
     'the chip would not move until the server answered');
  ok('the undo entry is registered only AFTER the write lands',
     atMove('queueWrite(') >= 0 && atMove('undoStore.record(') >= 0 &&
     atMove('queueWrite(') < atMove('undoStore.record('),
     'an undo would be offered for a move the server refused');
  // T1804 S3 widened this window from 200 to 600 characters and NOTHING ELSE.
  // The `.then` now builds an entry list first (a run writes two fields and both
  // have to be undoable in one step), which pushed `undoStore.record(` past the
  // old bound. The property asserted is unchanged: record lives INSIDE the
  // promise chain, not merely later in the file.
  ok('...inside .then, not merely later in the file',
     /\.then\(\(done\) => \{[\s\S]{0,900}?undoStore\.record\(/.test(moveBody),
     'undoStore.record is outside the promise chain');
  ok('...and a move of a RUN is undone in ONE entry list, never half',
     /entries\.push\(\{ tableId, rowId, ft: et/.test(moveBody) && /undoStore\.record\(entries/.test(moveBody),
     'two record() calls would let a user undo a move of one end and leave the other');
  // T1804 S3: the revert now restores BOTH dates, so `[dt]: oldVal` is followed
  // by a comma rather than a brace. Re-anchored on the assignment itself, and a
  // second check added for the end -- reverting half a move would leave a run
  // that the server never accepted, at a length nobody chose.
  // T2052: the revert target is `before` (or, for a coalesced burst, the value
  // from before its FIRST drop, which the queue hands back as writeInfo.before).
  ok('failure reverts the row to its OLD value',
     /const before = hasSpan \? \{ \[dt\]: oldVal, \[et\]: oldEnd \} : \{ \[dt\]: oldVal \};/.test(moveBody) &&
     /\.catch\(\([\s\S]{0,400}?const back = errr\?\.writeInfo\?\.before \|\| before;[\s\S]{0,200}?\.\.\.back/.test(moveBody),
     'a refused move stays on screen as if it had worked');
  ok('...including the END of a run', /\[et\]: oldEnd \}/.test(moveBody.slice(0, moveBody.indexOf('queueWrite('))),
     'a refused move of a run would leave it on screen at a length the server never accepted');
  ok('...and says so', /\.catch\(\([\s\S]{0,700}?showToast\(/.test(moveBody), 'a refused move fails silently');

  // ── T2052: quick drags must not jump back ─────────────────────────────
  ok('every drag write goes through the widget queue when there is one',
     /writeQueue\s*\n?\s*\? writeQueue\.enqueue\(rowId, patch, before, sendDate\)/.test(code),
     'parallel PATCHes of days sharing a parent row collide in Baserow (8-33 s on wingtip)');
  ok('...with the long drag timeout, not the 15 s default',
     /patchBrRecord\(tableId, rowId, patch, pageId, actionWidgetId \|\| widgetId, null,\s*\{ timeoutMs: DRAG_WRITE_TIMEOUT_MS \}\)/.test(code),
     'the tail of a queued burst would time out and jump back');
  ok('a TIMEOUT keeps the chip where it was dropped and re-reads later',
     /errr\?\.isTimeout\) \{ setTimeout\(\(\) => refetchSoft\?\.\(\), 20_000\); return true; \}/.test(code),
     'a timeout is not a refusal -- reverting it is the jump-back of 2026-10-25');
  ok('...and a failure overtaken by a newer drop of the same chip does not revert',
     /return !!errr\?\.writeInfo\?\.stillPending;/.test(code));
  ok('both gestures ask before reverting',
     (moveBody.match(/if \(keepAfterFailure\(errr\)\) return;/g) || []).length === 1 &&
     (rzBody.match(/if \(keepAfterFailure\(errr\)\) return;/g) || []).length === 1);
  ok('a superseded drop registers no undo (the newer write carries it)',
     /if \(done\.superseded\) return;/.test(moveBody) && /if \(done\.superseded\) return;/.test(rzBody));
  ok('the undo of a burst goes back to before its FIRST drop',
     /oldVal: asStr\(done\.before\[dt\]\) \|\| null/.test(moveBody) && /oldVal: asStr\(done\.before\[ft\]\) \|\| null/.test(rzBody));
  ok('the widget owns one queue per table and hands it to the hook',
     /const writeQueue = useMemo\(\(\) => createWriteQueue\(\), \[tableId\]\);/.test(widget) &&
     /writeQueue, refetchSoft,/.test(widget),
     'without the queue the hook falls back to parallel writes');
  ok('...and every refetch re-applies the moves still waiting',
     /setRows\(writeQueue\.overlay\(dataRes\?\.list \?\? \[\]\)\)/.test(widget),
     'an SSE echo of an earlier write would flick a queued chip back to its old day');
  // T1804 S3 moved this line into `movedValue`, just above handleDragEnd, because
  // a run has TWO dates to move and the rule is the same for both. So these two
  // read the whole file rather than the handler body. The rule itself did not
  // change: capture the date prefix, keep everything after it verbatim.
  ok('only the YYYY-MM-DD prefix is replaced',
     /\^\(\\d\{4\}-\\d\{2\}-\\d\{2\}\)\(\.\*\)\$/.test(code) && /shiftKey\(m\[1\], days\)/.test(code),
     'a datetime loses its time-of-day when it moves days');
  ok('a plain date (no tail) still moves', /k \+ m\[2\]/.test(code),
     'the tail is re-attached unconditionally -- for a plain date it is the empty string');
  ok('...and an unmovable value ABANDONS the move rather than guessing',
     /if \(!m\) return null;/.test(code) && /if \(newVal === null\) return;/.test(code),
     'writing a guessed date is worse than not moving');
}

// ── 6. cancel is its own callback, and the JSX wires all three ──────────────
ok('clearDrag is separate from handleDragEnd',
   /const clearDrag = useCallback\(\(\) => setDragRow\(null\), \[\]\)/.test(code),
   'a cancel folded into handleDragEnd would run the drop path with no ev.over');
{
  // T1479 action (4): the grid -- <DndContext> included -- moved to MonthGrid.jsx.
  // This block follows it. The anchor is asserted SEPARATELY and first: an
  // indexOf that stops matching would otherwise leave `tag` empty and these three
  // checks would be testing a regex against '' rather than against the code.
  // They would go red here, but red for the wrong reason reads as a behaviour
  // regression; a named anchor failure says "the file moved" in one line.
  const grid = stripComments(read('widgets/Calendar/MonthGrid.jsx'));
  const i = grid.indexOf('<DndContext');
  ok('MonthGrid still hosts the DndContext', i >= 0,
     'the grid moved again -- point this block at its new home, do not delete it');
  const tag = i < 0 ? '' : grid.slice(i, grid.indexOf('>', i));
  ok('DndContext takes the hook sensors', /sensors=\{sensors\}/.test(tag), tag);
  ok('...start and end from the hook', /onDragStart=\{handleDragStart\}/.test(tag) && /onDragEnd=\{handleDragEnd\}/.test(tag), tag);
  ok('...and cancel from clearDrag, not an inline setter',
     /onDragCancel=\{clearDrag\}/.test(tag), tag);
}
// The sensors are the SHARED ones -- a local useSensors copy would drift from
// every other draggable surface in the app (Kanban, the designer, the grid).
ok('sensors come from the shared hook', /useDndSensors\(/.test(code) && !/useSensors\(/.test(code),
   'a local sensor set drifts from every other draggable surface');

// ── 7. T1812: a finger moves a RUN by a HOLD, beside canDrag, not instead of it ──
{
  const i = code.indexOf('const touchDrag =');
  const expr = i < 0 ? '' : code.slice(i, code.indexOf(';', i));
  ok('touchDrag exists in the hook', i >= 0, 'touchDrag not found');
  ok('...with the same designer/table/date conditions as canDrag',
     /allowDragEdit !== false/.test(expr) && /!!tableId/.test(expr) && /dateFieldId != null/.test(expr), expr);
  ok('...and ONLY on a finger UI -- either finger test alone qualifies',
     /\(narrowCal \|\| isTouchUI\(\)\)/.test(expr), expr);
  ok('the hold sensors are asked for exactly when touchDrag is on',
     /useDndSensors\(\{ touchHold: touchDrag \}\)/.test(code), 'sensors do not follow touchDrag');
  ok('a day accepts a drop under either gesture', /const canDrop = canDrag \|\| touchDrag/.test(code));
  const grid = stripComments(read('widgets/Calendar/MonthGrid.jsx'));
  ok('MonthGrid gates drops on canDrop, not on canDrag', /canDrop=\{canDrop\}/.test(grid));
  const chip = stripComments(read('widgets/Calendar/CalendarChip.jsx'));
  ok('only a RUN is touch-draggable', /const touchRun = !overlay && touchDrag && !!seg\?\.multi/.test(chip));
  ok('...and that is what enables its draggable', /canDrag=\{overlay \? false : \(canDrag \|\| touchRun\)\}/.test(chip));
  const sens = stripComments(read('hooks/useDndSensors.js'));
  ok('the distance sensor ignores fingers in hold mode',
     /pointerType !== 'touch'/.test(sens), 'a finger would still arm a drag after 5 px of jitter (T711)');
  ok('the hold uses the long-press numbers, not new ones',
     /delay: HOLD_MS, tolerance: MOVE_PX/.test(sens));
  ok('the DEFAULT set is still the single distance sensor',
     /touchHold \? null : plain/.test(sens), 'every other draggable surface changed behaviour');
  const chips = stripComments(read('widgets/Calendar/chips.jsx'));
  ok('a hold chip does not block the page scroll',
     /touchHold \? 'manipulation' : 'none'/.test(chips), 'touch-action:none on a finger chip is the T711 bug');
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
