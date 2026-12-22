#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_multi_select_group_order.cjs
 * Regression guard for grouping by a multiple-select field (T2036 follow-up).
 * Run: node frontend/scripts/test_multi_select_group_order.cjs
 *
 * The same SET of options clicked in a different order must land in ONE group,
 * labelled in the order the options are defined. Exit 0 = all pass, 1 = any fail.
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const sortByOptionOrder = requireExport(
  path.join(__dirname, '..', 'src', 'utils', 'multiSelectOrder.js'), 'sortByOptionOrder');

let pass = 0, fail = 0;
const chk = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};
const OPTS = [{ title: 'Bez ryb' }, { title: 'Bez kolendry' }, { title: 'Bez grzybów' }, { title: 'Bez laktozy' }];
const v = (...names) => names.map((n, i) => ({ id: i, value: n }));
const labels = (arr) => arr.map((x) => x.value ?? x);

chk('click order does not matter',
  labels(sortByOptionOrder(v('Bez laktozy', 'Bez kolendry'), OPTS)),
  labels(sortByOptionOrder(v('Bez kolendry', 'Bez laktozy'), OPTS)));
chk('option definition order wins over alphabet',
  labels(sortByOptionOrder(v('Bez laktozy', 'Bez ryb', 'Bez kolendry'), OPTS)), ['Bez ryb', 'Bez kolendry', 'Bez laktozy']);
chk('plain strings work too', sortByOptionOrder(['Bez grzybów', 'Bez ryb'], OPTS), ['Bez ryb', 'Bez grzybów']);
chk('unknown values go last, alphabetically',
  labels(sortByOptionOrder(v('Zzz', 'Aaa', 'Bez ryb'), OPTS)), ['Bez ryb', 'Aaa', 'Zzz']);
chk('no options -> alphabetical', sortByOptionOrder(['b', 'a'], undefined), ['a', 'b']);
const src = v('Bez laktozy', 'Bez ryb');
sortByOptionOrder(src, OPTS);
chk('input is not mutated', labels(src), ['Bez laktozy', 'Bez ryb']);
chk('non-array untouched', sortByOptionOrder(null, OPTS), null);
chk('single value untouched', labels(sortByOptionOrder(v('Bez ryb'), OPTS)), ['Bez ryb']);

console.log(`test_multi_select_group_order: ${pass} pass, ${fail} fail`);
process.exit(fail ? 1 : 0);
