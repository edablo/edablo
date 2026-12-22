#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_writes.cjs (T1479)
 *
 * The calendar's four writes -- create a record through the form, append a blank
 * row on a day, duplicate an event, delete one -- left the 1352-line widget for
 * useCalendarWrites.js. What this guards is not the split itself but the two
 * pairings the split can silently break, neither of which fails a test:
 *
 *  1. A WRITE AND ITS UNDO STEP. T136 says every data write registers its inverse
 *     on the global stack, and eslint enforces it only through an ALLOWLIST of
 *     files permitted to import the write endpoints. An allowlisted file that
 *     stops registering undo is therefore invisible: the lint passes because the
 *     file is on the list, and the user loses Ctrl+Z on that action with no
 *     error anywhere. So: the module that holds the writes must also hold the
 *     undo registrations, and it must be on the list.
 *
 *  2. THE DRAG WRITE STAYING BEHIND. Moving a chip to another day PATCHes a date,
 *     so by meaning it belongs with the other writes -- but its state is read by
 *     the render, so it stayed in index.jsx. That is a deliberate asymmetry and
 *     it reads like an oversight; if someone "finishes the job" and moves it, its
 *     setter has to travel too, and this file says so out loud.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const idx = read('widgets/Calendar/index.jsx');
const writes = read('widgets/Calendar/useCalendarWrites.js');
const drag = read('widgets/Calendar/useCalendarDrag.js');   // T1479 seam 2
const eslintCfg = fs.readFileSync(path.join(SRC, '..', 'eslint.config.js'), 'utf8');

// ── 1. the writes are where they say they are ─────────────────────────────────
for (const fn of ['createRecordOnDay', 'addRowOnDay', 'duplicateEvent', 'deleteEvent', 'recordCreateUndo']) {
  ok('useCalendarWrites owns ' + fn, new RegExp('const ' + fn + '\\s*=').test(writes), 'not found in the hook');
}
ok('...and index.jsx no longer declares them',
   !/const (createRecordOnDay|addRowOnDay|duplicateEvent|deleteEvent|recordCreateUndo)\s*=/.test(idx),
   'a write is declared in the widget again');

// ── 2. write and undo travel together ─────────────────────────────────────────
ok('the write module registers on the undo stack', /undoStore\.recordAction\(/.test(writes),
   'no undoStore.recordAction -- the writes moved and their undo did not');
const undoCalls = (writes.match(/undoStore\.recordAction\(/g) || []).length;
ok('...for more than one action', undoCalls >= 2, undoCalls + ' registration(s)');
ok('...and it is on the T136 allowlist', /widgets\/Calendar\/useCalendarWrites\.js/.test(eslintCfg),
   'the module imports write endpoints but is not allowlisted -- eslint will refuse it');

// ── 3. the drag write LEFT TOO, and took its state and its allowlist with it
// This section used to read "the drag write stayed behind, on purpose", and it
// was right for one seam: when the create/duplicate/delete half moved out
// (useCalendarWrites), the drag stayed. Its failure message named the condition
// under which leaving would be legitimate -- "if that is intended, setDragRow
// has to travel with it" -- and the second seam (useCalendarDrag) met it. So
// the rule is not deleted, it is RE-AIMED: the three still have to travel
// together, only the destination changed. What must never happen is the write
// in one file and its state, or its allowlist entry, in another.
ok('the chip drag writes from useCalendarDrag', /patchBrRecord\(/.test(drag),
   'the drag PATCH is not in the hook that owns the drag');
ok('...and the hook is on the T136 allowlist', /widgets\/Calendar\/useCalendarDrag\.js/.test(eslintCfg),
   'the hook imports patchBrRecord but is not allowlisted -- eslint will refuse it');
ok('...and index.jsx came OFF the list with it', !/widgets\/Calendar\/index\.jsx/.test(eslintCfg),
   'index.jsx imports no write helper now: a stale entry would silently re-permit one');
ok('...and its state travelled with the write',
   /const \[dragRow, setDragRow\] = useState\(/.test(drag) &&
   !/const \[dragRow, setDragRow\] = useState\(/.test(idx),
   'dragRow and the PATCH that sets it live in different files');
ok('...while the render still reads the row through the hook',
   /dragRow/.test(idx) && /useCalendarDrag\(/.test(idx),
   'the DragOverlay lost the row it draws');

// ── 4. no import left behind on either side ───────────────────────────────────
for (const [file, src, gone] of [['index.jsx', idx, ['addBrRow', 'duplicateBrRow', 'deleteBrRow', 'getRecordForms']]]) {
  const stale = gone.filter(n => new RegExp('\\b' + n + '\\b').test(src));
  ok(file + ' kept no import whose only reader moved out', stale.length === 0, 'still imports: ' + stale.join(', '));
}

console.log('\n=== ' + R.pass + ' passed, ' + R.fail + ' failed ===');
process.exit(R.fail ? 1 : 0);
