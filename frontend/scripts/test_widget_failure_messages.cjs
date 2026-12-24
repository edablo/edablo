#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_widget_failure_messages.cjs (T1431)
 *
 * A widget has to say what actually went wrong, and has to let go of the device
 * it borrowed. Three failures of that promise, one guard, because they are one
 * class: the code does something reasonable and the user is told something false.
 *
 *  1. Timer -- a failed schema fetch emptied the field list, so every lookup
 *     missed, so `setupIssue` said "Choose the start time field in the widget
 *     setup." The setup was correct; the network was not. The reader is sent to
 *     a panel where there is nothing to fix.
 *  2. Timer -- a failed entries fetch set an EMPTY list and said nothing, so
 *     "I logged nothing today" and "today could not be read" looked identical in
 *     a widget whose whole job is counting someone's hours.
 *  3. Scanner -- startCamera has three awaits; an unmount between any two of
 *     them ran the cleanup while streamRef was still null, and the code after the
 *     await then armed a stream and a decode loop with nobody left to stop them.
 *     The camera light stays on after leaving the page.
 *  4. useAppSSE -- the 5 s reconnect timer was never cancelled, so a logout in
 *     that window opened a stream for a session that no longer exists.
 *
 * Source assertions. What rots here is a PAIRING between a failure path and the
 * thing it must touch (an error channel, a generation counter, a clearTimeout),
 * and every one of these bugs shipped green because nothing failed anywhere --
 * that is exactly the shape a behavioural test cannot see either. Each assertion
 * below was checked by MUTATION: revert the fix it guards and it goes red.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// ── 1 + 2: the Timer's one error channel ──────────────────────────────────────
const timer = read('widgets/Timer/index.jsx');
const entriesHook = read('widgets/Timer/useTimerEntries.js');

// The widget owns `err`; the write side is handed the setter. Two error states
// would mean a fetch failure and a write failure could not both be shown, and
// whichever rendered would be the wrong one.
ok('Timer declares the error state itself', /const \[err, setErr\] = useState\(/.test(timer), 'no useState for err in index.jsx');
ok('useTimerEntries does NOT declare a second one',
   !/const \[err, setErr\] = useState\(/.test(entriesHook), 'the write side owns a rival err');
ok('...and receives the setter instead', /\bsetErr,?\s*[,}]/.test(entriesHook.split('}) {')[0] || ''), 'setErr is not a parameter');

// The schema fetch: says what happened, and keeps the fields it already had.
const schemaCatch = (timer.match(/getBrFields\([\s\S]{0,600}?\n\s*\}, \[tableId, pageId, wid\]\);/) || [''])[0];
ok('the schema fetch has a catch at all', /\.catch\(/.test(schemaCatch), schemaCatch.slice(0, 120));
// The catch is read as a LINE, not with a balanced-paren pattern: the message
// inside setErr('...') carries its own parenthesis-free text but the call does
// not, and `[^)]*` stopped at the first one -- the guard's own first version
// failed on correct code for that reason.
const schemaCatchLine = (schemaCatch.match(/\.catch\([^\n]*/) || [''])[0];
ok('a failed schema fetch reports a FAILURE', /setErr/.test(schemaCatchLine),
   'catch does not reach setErr: ' + schemaCatchLine);
ok('...and does not empty the field list (that is what faked a setup error)',
   !/setSchema/.test(schemaCatchLine), 'catch still calls setSchema: ' + schemaCatchLine);

// The entries fetch: an empty list is a claim, so it may not be made on failure alone.
const entriesCatch = (timer.match(/\}\)\.catch\(\(\) => \{ if \(g === gen\.current\)[^\n]*/) || [''])[0];
ok('a failed entries fetch reports a FAILURE', /setErr/.test(entriesCatch), entriesCatch || 'catch not found');

// ── 3: the Scanner lets go of the camera ──────────────────────────────────────
const scan = read('widgets/Scanner/index.jsx');
ok('Scanner has a camera generation counter', /const camGen = useRef\(/.test(scan), 'no camGen');
const stopBody = (scan.match(/const stopCamera = useCallback\(\(\) => \{[\s\S]*?\n  \}, \[\]\);/) || [''])[0];
ok('stopCamera invalidates it', /camGen\.current \+= 1/.test(stopBody), stopBody.slice(0, 160));

// T1447: the closing anchor no longer names the WHOLE dependency list. It used to
// end at `}, [startZxing, stopCamera]);`, which meant that adding ANY dependency --
// here `t`, when the camera messages became translatable -- reported this gate's
// own anchor as "the stale stream is not stopped". A dependency array is the one
// part of a callback most likely to grow, so anchoring on it exactly is brittle by
// construction; what this section actually checks is the BODY.
const startBody = (scan.match(/const startCamera = useCallback\(async \(\) => \{[\s\S]*?\n  \}, \[startZxing, stopCamera[^\]]*\]\);/) || [''])[0];
ok('startCamera was found', startBody.length > 0, 'anchor changed');
const awaits = (startBody.match(/await /g) || []).length;
const checks = (startBody.match(/stale\(\)/g) || []).length;
// One check per await is the floor: each await is a place the widget can vanish.
ok('every await in startCamera is followed by a staleness check',
   checks >= awaits, awaits + ' await(s), ' + checks + ' check(s)');
ok('a stale stream is STOPPED, not just abandoned',
   /if \(stale\(\)\) \{ stream\.getTracks\(\)/.test(startBody), 'no track stop on the stale path');
// The camera error message must survive: stopCamera bumps the generation itself,
// so asking "am I stale?" after calling it would silence every real failure.
ok('staleness is read BEFORE stopCamera in the error path',
   /const gone = stale\(\);\s*\n\s*stopCamera\(\);/.test(startBody), 'stale() is asked after stopCamera');
ok('the decoder start is generation-aware too',
   /const startZxing = useCallback\(async \(video, gen\)/.test(scan), 'startZxing takes no generation');

// ── 4: no orphan reconnect ────────────────────────────────────────────────────
// T2569 moved the timer into the shared rule; the behaviour is run for real in
// test_stream_reconnect.cjs ("nothing is opened after unmount").
const sse = read('hooks/useAppSSE.js');
const rule = read('state/streamReconnect.js');
ok('the app stream is closed when the hook goes away', /return \(\) => stream\.close\(\);/.test(sse), 'no close on cleanup');
ok('...which cancels the pending retry', /closed = true;\s*\n\s*halt\(\);/.test(rule), 'close() keeps the timer');
ok('...and a late timer cannot open a stream after unmount',
   /if \(closed \|\| _gone\) return;/.test(rule), 'connect() does not check `closed`');

console.log('\n=== ' + pass + ' passed, ' + fail + ' failed ===');
process.exit(fail ? 1 : 0);
