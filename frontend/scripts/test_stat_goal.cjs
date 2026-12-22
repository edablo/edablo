#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_goal.cjs -- T1527: the goal bar draws only when the
 * target means something. Plain node, no framework: the decision is a pure
 * function of (config, value), so it is testable without React.
 *
 * WHY THESE CASES. A bar drawn against a meaningless maximum is a PICTURE OF A
 * FACT NOBODY ESTABLISHED -- it reads as "no progress" when the truth is "not
 * configured", and the designer has no way to tell the two apart on screen. So
 * every unusable target must produce NOTHING, not an empty bar.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'GoalBlock.jsx');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const src = fs.readFileSync(SRC, 'utf8');

// The guard clauses, read from the source that implements them.
const body = src.slice(src.indexOf('export function GoalBar'));
console.log('== every unusable target returns nothing, and each for its own reason ==');
ok('chapter off -> null', /goal\.enabled !== true\) return null/.test(body), body.slice(0, 300));
ok('absent / non-numeric target -> null', /Number\.isFinite\(target\)/.test(body));
ok('zero or negative target -> null', /target <= 0/.test(body), 'a zero max divides to nothing');
ok('value not yet loaded -> null', /Number\.isFinite\(v\)/.test(body));

console.log('\n== the bar is the SHARED component, not a private copy ==');
ok('imports components/ProgressBar', /from '\.\.\/\.\.\/components\/ProgressBar'/.test(src));
ok('no private bar markup (no hand-rolled fill div)',
   !/rounded-full[^]*width:\s*`/.test(body), 'a second bar would drift from the shared one');

console.log('\n== the chapter and its renderer ship in ONE file ==');
// DoD 14 / T1437: a chapter whose renderer ignores it is a defect. Keeping both
// halves here is what makes that hard to get wrong -- you cannot add the setting
// without seeing the code that honours it.
ok('exports the config chapter', /export function GoalConfig/.test(src));
ok('exports the renderer', /export function GoalBar/.test(src));

console.log('\n== percent is computed from the configured target, not assumed 100 ==');
ok('divides by target', /\(v \/ target\)/.test(body), 'a hard 100 would lie for any other goal');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
