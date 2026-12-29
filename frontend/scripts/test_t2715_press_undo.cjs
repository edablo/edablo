#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2715 -- the open views are loaded again after the Undo of a press, also when it failed:
// some of the records may have been put back. Runs the real utils/buttonPress.js.
// Run: node frontend/scripts/test_t2715_press_undo.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
let pass = 0, fail = 0, answer, step;
const ok = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const stale = [], dropped = [];
const { pressWritten } = loadModule(path.join(__dirname, '..', 'src/utils/buttonPress.js'), { inject: {
  apiPost: async () => { if (answer instanceof Error) throw answer; return answer; },
  invalidateRecord: (t, r) => dropped.push(`${t}/${r}`), notifyRowsStale: (rows) => stale.push(rows.length),
  undoStore: { recordAction: (s) => { step = s; } },
} });
const touched = [{ tableId: '1', rowId: 5 }, { tableId: '2', rowId: 7 }];
const run = async (a) => { answer = a; stale.length = dropped.length = 0; try { await step.undo(); return null; } catch (e) { return e; } };

(async () => {
  pressWritten({ pressId: 'p', touched }, 'Picked');
  ok('a press loads its records again', stale.join() === '2' && dropped.join() === '1/5,2/7', [stale, dropped]);
  let e = await run({ ok: true, touched: touched.slice(0, 1) });
  ok('an Undo loads what it changed', !e && dropped.join() === '1/5', dropped);
  e = await run(Object.assign(new Error('Only some of the records could be put back.'), { status: 409 }));
  ok('a half Undo loads all records of the press and says why', stale.join() === '2' && dropped.join() === '1/5,2/7' && /Only some/.test(e.undoMessage) && !e.undoRetry, [stale, dropped]);
  e = await run(Object.assign(new Error('no answer'), { isTimeout: true }));
  ok('no answer: loaded again too, and it may be tried again', dropped.join() === '1/5,2/7' && e.undoRetry === true, dropped);
  console.log(fail ? `\nFAILED ${fail}` : `\n${pass} passed`);
  process.exit(fail ? 1 : 0);
})();
