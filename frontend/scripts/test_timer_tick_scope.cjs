// SPDX-License-Identifier: AGPL-3.0-or-later
// test_timer_tick_scope.cjs — T1454
//
// A clock ticks once a second. The question this test asks is WHAT ELSE ticks
// with it.
//
// Until T1454 the answer was "the whole widget": `now` was state of the timer's
// root (it lived in useTimerEntries, which the root calls), so every second
// React re-rendered TimerWidget, its toolbar, the user-filter bar and the day
// list — up to 200 entries, each one resolving the colour rules through
// rowPaint — in order to move one digit. Nothing on screen looked different,
// which is exactly why this needs a test rather than an eye: the correct
// version and the wasteful one are pixel-identical.
//
// So the contract is structural, and it has two halves that are useless apart:
//   * the TICK lives in the leaf that draws the digits (RunningClock), and the
//     hook hands out `running.startedAt` — a fact, not a ticking value;
//   * the LIST is memoized AND the callbacks crossing into it are stable. Memo
//     with a fresh onResume every render is a line of code that does nothing —
//     the same "present but inert" class as a saved setting nobody reads
//     (T1439) or a key nothing writes (T1381).
//
// The red control: run this against the sources as of 650b82ac and it fails on
// both halves. That is the point of EDABLO_SRC below — a gate written after the
// violation disappeared has never been shown to catch anything.
//   EDABLO_SRC=/tmp/head/src node frontend/scripts/test_timer_tick_scope.cjs
//
// Run: node frontend/scripts/test_timer_tick_scope.cjs
const fs = require('fs');
const path = require('path');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

const T = 'widgets/Timer/';
const hook = rd(T + 'useTimerEntries.js');
const clock = fs.existsSync(path.join(SRC, T + 'RunningClock.jsx')) ? rd(T + 'RunningClock.jsx') : '';
const index = rd(T + 'index.jsx');
const list = rd(T + 'EntryList.jsx');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the tick is not state of the widget root any more
ok(!/setInterval/.test(hook),
   'useTimerEntries holds no interval — a tick declared there is a tick of the whole widget');
// `.pop()`, not `[1]`: closeAt returns an object of its own a hundred lines
// earlier, so the segment after the FIRST `return {` is the middle of the file
// and says nothing about what the hook hands out.
const handedOut = hook.split('return {').pop();
ok(!/\belapsed\b/.test(handedOut), 'the hook does not hand out a ticking `elapsed`');
ok(!/\bnow,/.test(handedOut), 'the hook does not hand out a ticking `now`');

// ── 2. it lives in the leaf that draws the digits
ok(clock.length > 0, 'widgets/Timer/RunningClock.jsx exists');
ok(/setInterval\(\(\) => setNow\(Date\.now\(\)\), 1000\)/.test(clock), 'RunningClock owns the 1 Hz tick');
ok(/clearInterval/.test(clock), 'and clears it — an unmounted clock must not keep a timer alive');
ok(/if \(!startedAt\) return undefined;/.test(clock),
   'an idle widget starts no interval at all (nothing running, nothing to count)');
// it renders TEXT, not an element: the wrappers carrying data-timer-clock and
// data-timer-total keep their classes and their place in the DOM, so the smoke
// selectors and the touch census read exactly what they read before.
ok(/return fmt\(base \+ live\);/.test(clock), 'RunningClock renders text, adding nothing to the DOM');

// ── 3. the widget root reads a FACT (startedAt), never a ticking number
ok(!/\belapsed\b/.test(index), 'index.jsx no longer carries a per-second `elapsed`');
ok(/data-timer-clock="1"><RunningClock startedAt=/.test(index), 'the big clock is drawn by RunningClock');
ok(/<RunningClock startedAt=\{running\?\.startedAt \?\? null\} base=\{closedTotal\}/.test(index),
   'the day total ticks from the banked seconds, not from a root-level total');
ok(/const closedTotal = useMemo\(/.test(index), 'the banked total is memoized and does not tick');
// the paper wants the total at the moment the PDF is made; a value that stopped
// ticking in the root must be re-read at publish time, or the print quietly
// loses whatever the running stretch accumulated since the last render.
ok(/totalSeconds: totalSeconds\(list\.filter\([^\n]*Date\.now\(\)\)/.test(index),
   'the print publisher computes the day total at publish time');
ok(/<EntryList [^>]*runningStartedAt=/.test(index) && !/<EntryList [^>]*elapsed=/.test(index),
   'the list is handed the start instant, not a ticking elapsed');

// ── 4. the list is memoized, and the memo is not inert
ok(/export default memo\(EntryList\);/.test(list), 'EntryList is memoized');
ok(!/\belapsed\b/.test(list), 'and takes no ticking prop that would defeat the memo every second');
ok(/<RunningClock startedAt=\{runningStartedAt\}/.test(list), 'the running row draws its own clock');
for (const fn of ['resume', 'removeEntry', 'editTimes']) {
  ok(new RegExp(`const ${fn} = useCallback\\(`).test(hook),
     `${fn} is stable across renders — it crosses into the memoized list`);
}
// persist and startStretch are the dependency chain of those three: leaving
// either one fresh per render makes all three fresh per render.
ok(/const persist = useCallback\(/.test(hook), 'persist is stable (resume/removeEntry depend on it)');
ok(/const startStretch = useCallback\(/.test(hook), 'startStretch is stable (resume depends on it)');

if (fails.length) {
  console.error(`FAIL test_timer_tick_scope: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_timer_tick_scope (${pass} checks)`);
