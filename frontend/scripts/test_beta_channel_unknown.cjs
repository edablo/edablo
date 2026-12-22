#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_beta_channel_unknown.cjs
 * T1434: "I do not know the channel yet" must not be read as "not beta".
 * Run: node frontend/scripts/test_beta_channel_unknown.cjs   (plain node)
 *
 * `channel` in DbHealthContext starts as null and only becomes 'beta'/'live'
 * when the first /api/health answers. Both render gates compared it with
 * === 'beta', so before that answer a beta widget mounted on LIVE and was
 * pulled a moment later -- a wasted mount of a heavy widget (Scanner's
 * startOnLoad opens the camera on mount, so it opened twice), and on beta the
 * unavailable notice flashed before the real thing.
 *
 * Same third state as T1081: while the answer is unknown, render NOTHING and
 * claim nothing. These are CONTRACT assertions over the sources, in the style
 * of test_beta_widgets.cjs (T1411/T1509) -- what rots here is one gate being
 * taught the third state while the other keeps guessing.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 160))); };

const canvas = read('components/InterfaceCanvas.jsx');
const router = read('widgets/ViewRouter.jsx');
const health = read('context/DbHealthContext.jsx');

// The premise: if channel ever stops starting as null, this whole ticket is moot
// and these assertions should be revisited rather than kept passing by habit.
ok('the premise holds: channel starts as null, before any health answer',
   /useState\(null\);\s*\/\/ exposed in context for the beta-channel indicator/.test(health)
   || /const \[channel, setChannel\] = useState\(null\)/.test(health), 'channel init changed');

for (const [name, src] of [['InterfaceCanvas', canvas], ['ViewRouter', router]]) {
  ok(name + ' distinguishes "unknown" from "not beta"',
     /_chan == null/.test(src), 'no third state in ' + name);
  ok(name + ' tests for null, not for falsiness',
     !/!_chan\b/.test(src) && !/_chan \?/.test(src),
     'a falsy test would also swallow the empty string');
  ok(name + ' still reads the channel the same way the other gates do',
     /\(useDbHealth\(\) \?\? \{\}\)\.channel/.test(src), 'channel source drifted');
}

// The hold must come BEFORE the decision it is protecting, or it protects nothing.
ok('InterfaceCanvas holds the beta widget INSTEAD of claiming it is unavailable',
   /entry\.beta && !onBetaChannel\) return _chan == null \?/.test(canvas),
   'the hold must come before the notice on the same decision');
ok('ViewRouter holds a beta current view before computing visibleViews',
   router.indexOf('_chan == null && isBetaViewType(currentView.type)') > -1
   && router.indexOf('_chan == null && isBetaViewType(currentView.type)') < router.indexOf('const visibleViews'),
   'the hold must precede the fallback');

// The cost boundary this fix deliberately did NOT cross.
ok('the canvas does NOT block every widget on health (only beta ones wait)',
   !/if \(_chan == null\) return/.test(canvas),
   'a blanket hold would trade a rare flash for a blank screen on every load');

// Surfaces left alone on purpose: they open on a user action, long after health.
for (const rel of ['components/WidgetPickerPanel.jsx', 'components/widgetConfig/ViewTabsBar.jsx']) {
  ok(rel.split('/').pop() + " still uses the plain check (opened by a click, not at boot)",
     /channel === 'beta'/.test(read(rel)), 'unexpected third state here');
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
