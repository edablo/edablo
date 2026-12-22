#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_record_verdicts.cjs -- T2242.
 *
 * The server's condition verdicts (`_sectionRules`: sections T1081, buttons
 * T2001) win over the client's evaluation, so they must follow the record after
 * a change -- before T2242 they were set only on the initial load and a
 * conditional button/section kept its old answer until a page refresh.
 * Guarded here:
 *   - the REAL utils/recordVerdicts functions: lift splits the row, clears on a
 *     row without verdicts; refresh takes ONLY the verdicts, drops an answer for
 *     a row no longer on screen, swallows a failed read;
 *   - the wiring in RecordLayoutEngine: the SSE onRecord lifts, and BOTH own
 *     write paths (commitField, Save) refresh after invalidateRecord.
 * Run: node frontend/scripts/test_record_verdicts.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const { liftVerdicts, refreshVerdicts, rowIsShown, VERDICTS_KEY } = loadModule(path.join(SRC, 'utils/recordVerdicts.js'));
if (typeof liftVerdicts !== 'function' || typeof refreshVerdicts !== 'function' || typeof rowIsShown !== 'function') {
  throw new Error('utils/recordVerdicts.js no longer exports liftVerdicts/refreshVerdicts/rowIsShown');
}

(async () => {
  console.log('== liftVerdicts ==');
  let got = 'unset';
  const set = (v) => { got = v; };
  const row = { id: 261, 'Status serwis': 'Serwis zrealizowany', [VERDICTS_KEY]: { 'btn:add': false, s1: true } };
  const r = liftVerdicts(row, set);
  ok('verdicts pushed', got && got['btn:add'] === false && got.s1 === true, JSON.stringify(got));
  ok('verdicts removed from the record', !(VERDICTS_KEY in r), JSON.stringify(r));
  ok('fields kept', r['Status serwis'] === 'Serwis zrealizowany' && r.id === 261, JSON.stringify(r));
  ok('input not mutated (may be the shared SWR cache object)', VERDICTS_KEY in row);
  got = 'unset'; liftVerdicts({ id: 1 }, set);
  ok('row without verdicts clears them (no stale answer kept)', got === null, got);
  got = 'unset'; const n = liftVerdicts(null, set);
  ok('null row passes through, verdicts untouched', n === null && got === 'unset', got);

  console.log('== refreshVerdicts ==');
  const recordRef = { current: { id: 261 } };
  let calls = [];
  const fetchOk = (...a) => { calls.push(a); return Promise.resolve({ id: 261, [VERDICTS_KEY]: { 'btn:add': true } }); };
  got = 'unset';
  await refreshVerdicts(fetchOk, { tableId: 868, rowId: 261, pageId: 'p', widgetId: 'w' }, rowIsShown(recordRef), set);
  ok('fresh verdict applied after own write', got && got['btn:add'] === true, JSON.stringify(got));
  ok('fetch is silent and carries the page/widget context',
    calls.length === 1 && calls[0][0] === 868 && calls[0][1] === 261 && calls[0][2] === 'p' && calls[0][3] === 'w' && calls[0][4] && calls[0][4].silent === true,
    JSON.stringify(calls));

  got = 'unset';
  const switched = { current: { id: 262 } };
  await refreshVerdicts(fetchOk, { tableId: 868, rowId: 261 }, rowIsShown(switched), set);
  ok('answer for a row no longer on screen is dropped', got === 'unset', got);

  got = 'unset';
  await refreshVerdicts(() => Promise.reject(new Error('net')), { tableId: 868, rowId: 261 }, rowIsShown(recordRef), set);
  ok('failed read is swallowed, verdicts untouched', got === 'unset', got);

  got = 'unset';
  await refreshVerdicts(() => Promise.resolve({ id: 261 }), { tableId: 868, rowId: 261 }, rowIsShown(recordRef), set);
  ok('server row without verdicts clears them', got === null, got);

  ok('rowIsShown: no id on screen -> not current', rowIsShown({ current: {} })(261) === false);

  console.log('== wiring (RecordLayoutEngine) ==');
  const eng = fs.readFileSync(path.join(SRC, 'widgets/recordWidgets/RecordLayoutEngine.jsx'), 'utf8');
  ok('SSE onRecord lifts the verdicts', /onRecord:\s*\(rec0\)[\s\S]{0,200}liftVerdicts\(rec0,\s*setSecRules\)/.test(eng));
  const refreshes = eng.match(/invalidateRecord\(tableId, dispRowId\); refreshVerdicts\(getBrRecord,/g) || [];
  ok('both own write paths (commitField + Save) refresh the verdicts', refreshes.length === 2, refreshes.length);

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
