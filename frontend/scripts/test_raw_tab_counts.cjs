#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_raw_tab_counts.cjs (T2633) -- the "Records N" tab of Databases is read again
 * on every data event of the open table (delete, restore, add, duplicate), an older
 * answer never wins and another table's number is never shown.
 * Runs the REAL pages/rawData/useRawTabCounts.js with React stubbed.  Exit 0 = all pass.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const J = JSON.stringify;
const src = fs.readFileSync(path.join(SRC, 'pages/rawData/useRawTabCounts.js'), 'utf8')
  .replace(/^import .*$/gm, '').replace(/export function/g, 'function');

// One mounted hook: state and refs survive renders, an effect runs when its deps change.
function mount(env) {
  const slots = [], effects = []; let s = 0, e = 0, queue = [];
  const useState = (v) => { const i = s++; if (!(i in slots)) slots[i] = v; return [slots[i], (n) => { slots[i] = n; }]; };
  const useRef = (v) => { const i = s++; if (!(i in slots)) slots[i] = { current: v }; return slots[i]; };
  const useEffect = (fn, deps) => { const i = e++; const old = effects[i];
    if (!old || deps.some((d, k) => d !== old.deps[k])) queue.push([i, fn, deps]); };
  const names = ['useState', 'useRef', 'useEffect', 'apiPost', 'getRecordLayouts', 'getRecordForms', 'usePageSSE', 'window'];
  const hook = new Function(...names, src + '\nreturn useRawTabCounts;')(useState, useRef, useEffect,
    env.apiPost, env.layouts, env.forms, env.sse, { addEventListener() {}, removeEventListener() {} });
  return (tableId) => {
    s = 0; e = 0; queue = [];
    const out = hook(tableId);
    queue.forEach(([i, fn, deps]) => { effects[i]?.clean?.(); effects[i] = { deps, clean: fn() }; });
    return out;
  };
}
const tick = () => new Promise(r => setTimeout(r, 0));

(async () => {
  let event = null, subscribed = null, layoutReads = 0;
  const asked = [];
  const render = mount({
    apiPost: (url, body, opts) => new Promise(resolve => asked.push({ url, body, opts, answer: (n) => resolve({ rowCount: n }) })),
    layouts: async () => { layoutReads++; return { layouts: [1] }; },
    forms: async () => ({ forms: [] }),
    sse: (page, tables) => { subscribed = [page, tables]; return { lastEvent: event }; },
  });
  const shown = async (id) => { await tick(); return render(id); };

  render(5);
  ok('subscribes to the open table on the raw page', J(subscribed) === J(['__raw', [5]]), J(subscribed));
  asked[0].answer(5);
  let out = await shown(5);
  ok('first read: records, layouts, forms', J(out) === J({ records: 5, layouts: 1, forms: 0 }), J(out));

  event = { table: 5, ts: 1 };
  out = render(5);
  ok('a data event reads the count again, the old number stays meanwhile', asked.length === 2 && out.records === 5, J([asked.length, out]));
  asked[1].answer(2);
  ok('the new number is shown', (await shown(5)).records === 2);
  ok('a data event does not re-read layouts and forms', layoutReads === 1, layoutReads);
  ok('the count never raises the reconnecting overlay', asked[1].opts?.noOfflineReport === true);
  ok('the whole table is counted, no filter', asked[1].body.filters === '' && asked[1].body.includeRowCount === true, J(asked[1].body));

  event = { table: 5, ts: 2 }; render(5);
  event = { table: 5, ts: 3 }; render(5);
  asked[3].answer(5); asked[2].answer(3);
  ok('an older answer arriving late does not win', (await shown(5)).records === 5);

  event = null;
  out = render(6);
  ok('another table: the previous number is not shown', J(out) === J({ records: null, layouts: null, forms: null }), J(out));
  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
