#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_chart_stack.cjs
 * Regression guard for 100% stacking vs the second axis — T1190.
 * Run: node frontend/scripts/test_chart_stack.cjs   (plain node, no framework)
 *
 * Extracts the REAL function from source so it tracks the actual code:
 *   src/widgets/Chart/stackRows.js -> buildChartRows, isSecondAxis
 *
 * The bug this guards: 100% stacking used to divide EVERY series by the sum of
 * every series, the second-axis one included. That series is not part of the
 * stack (drawn without a stackId, on its own scale), so counting it in
 *   - inflated the denominator, and the true stack no longer summed to 100%,
 *   - redrew the second-axis series as its share of that sum, which is a
 *     meaningless number on an independently scaled axis.
 * Both halves are asserted below, because fixing only the denominator would
 * still leave the second series normalised.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'widgets/Chart/stackRows.js'), 'utf8');
const code = src.replace(/export function/g, 'function');
const { buildChartRows, isSecondAxis } = new Function(
  code + NL + 'return { buildChartRows, isSecondAxis };')();

let pass = 0, fail = 0;
const near = (a, b) => Math.abs(a - b) < 0.05;
function check(name, cond) {
  if (cond) { pass += 1; console.log('  ok  ' + name); }
  else { fail += 1; console.log('FAIL  ' + name); }
}

// One category. Stack = 30 + 70 = 100. Second axis carries 900, a value on a
// completely different scale — exactly the shape that made the bug visible.
const data = { categories: ['Jan'], categoryKeys: ['k1'] };
const series = [
  { name: 'A', axis: 'left', data: [30] },
  { name: 'B', axis: 'left', data: [70] },
  { name: '__y2__', axis: 'right', data: [900] },
];

console.log('=== 100% stacking ===');
let rows = buildChartRows(data, series, true);
check('the stack sums to a true 100%', near(rows[0].A + rows[0].B, 100));
check('A is 30% of the stack, not of stack+second axis', near(rows[0].A, 30));
check('B is 70% of the stack', near(rows[0].B, 70));
check('the second-axis series keeps its raw value', rows[0].__y2__ === 900);
check('category label and drill key survive', rows[0].x === 'Jan' && rows[0]._key === 'k1');

console.log('=== the old arithmetic is what we would have got ===');
// Control: with the second series in the denominator the totals below are what
// the widget used to draw. If the assertions above ever pass while these also
// hold, the guard has stopped measuring anything.
const oldTotal = 30 + 70 + 900;
check('old share of A (3%) is NOT what we produce now', !near(rows[0].A, (30 / oldTotal) * 100));
check('old stack sum (10%) is NOT what we produce now', !near(rows[0].A + rows[0].B, ((30 + 70) / oldTotal) * 100));

console.log('=== stacking off ===');
rows = buildChartRows(data, series, false);
check('every series keeps its raw value', rows[0].A === 30 && rows[0].B === 70 && rows[0].__y2__ === 900);

console.log('=== edge cases ===');
rows = buildChartRows({ categories: ['x'], categoryKeys: [null] },
  [{ name: 'A', axis: 'left', data: [0] }, { name: 'B', axis: 'left', data: [0] }], true);
check('an empty stack divides to 0, never NaN', rows[0].A === 0 && rows[0].B === 0);

rows = buildChartRows({ categories: ['x'] },
  [{ name: '__y2__', axis: 'right', data: [5] }], true);
check('a second-axis-only chart does not divide by zero', rows[0].__y2__ === 5);

rows = buildChartRows({ categories: ['x'] },
  [{ name: 'A', axis: 'left', data: [null] }, { name: 'B', axis: 'left', data: [50] }], true);
check('a null segment reads as 0, not NaN', rows[0].A === 0 && near(rows[0].B, 100));

check('no data -> no rows', buildChartRows(null, series, true).length === 0);
check('missing categories -> no rows', buildChartRows({}, series, true).length === 0);
check('missing series list is tolerated', buildChartRows(data, null, true).length === 1);

console.log('=== isSecondAxis ===');
check('right is the second axis', isSecondAxis({ axis: 'right' }) === true);
check('left is not', isSecondAxis({ axis: 'left' }) === false);
check('an absent axis is not', isSecondAxis({}) === false);
check('null is not', isSecondAxis(null) === false);

console.log('');
console.log('passed ' + pass + ', failed ' + fail);
process.exit(fail ? 1 : 0);
