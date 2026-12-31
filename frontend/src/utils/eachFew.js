// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/eachFew.js -- T2728: reads of many records, a few at a time. 200 at once would wait
// for each other past their own time limit.
export async function eachFew(list, fn, few = 8) {
  const out = [];
  for (let i = 0; i < list.length; i += few) out.push(...await Promise.all(list.slice(i, i + few).map(fn)));
  return out;
}
