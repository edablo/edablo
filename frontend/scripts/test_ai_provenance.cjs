#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_ai_provenance.cjs
 * Regression guard for the "AI computed" marker store — T1175 (feature T24 S2).
 * Run: node frontend/scripts/test_ai_provenance.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from src/state/aiProvenance.js, with the api
 * module stubbed, so it tracks the actual code rather than a copy.
 *
 * The assertion that carries this file is the ID SPELLING. Three layers meet
 * inside this feature and each says the column differently: the grid passes
 * `field_9165`, the AI modal's checkbox set can hold a bare number, and the
 * backend answers in `field_N` while accepting both. T1091 is what that costs
 * when it goes wrong -- not a crash, not a red gate, just a marker written one
 * way, read the other, and therefore never shown. Exactly the failure this
 * ticket exists to end.
 *
 * Also asserted:
 *   - one fetch per table, ever (the endpoint answers for the WHOLE table, so
 *     asking per cell would be 4351 requests on BOM);
 *   - a failed fetch leaves an EMPTY table rather than retrying forever -- the
 *     marker is cosmetic and must never become a request storm;
 *   - markHuman removes the marker and notifies (the user typed over it, so it
 *     has to go in the same beat, not at the next reload);
 *   - markAi adds it for a table nothing has loaded yet (an AI fill can land
 *     before anyone opened that grid);
 *   - subscribers that throw do not stop the others.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const raw = fs.readFileSync(path.join(SRC, 'state/aiProvenance.js'), 'utf8');
// Strip the import and hand in a stub of the same name; drop `export` keywords.
const code = raw
  .replace(/^import[^;]+;$/m, '')
  .replace(/export function/g, 'function');

let calls = [];
let nextResponse = () => Promise.resolve({ cells: {} });
const getAiProvenance = (tid) => { calls.push(String(tid)); return nextResponse(tid); };

const api = new Function('getAiProvenance', code + NL +
  'return { ensureLoaded, isAiComputed, markHuman, markAi, subscribe, _reset, reload, ensureFresh };')(getAiProvenance);

let pass = 0, fail = 0;
function ok(label, cond, detail) {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label +
    (cond || detail === undefined ? '' : '   got ' + JSON.stringify(detail)));
}
const tick = () => new Promise(r => setTimeout(r, 0));

(async () => {
  // ── the id spelling: written one way, read another, must still match ──────
  api._reset(); calls = [];
  nextResponse = () => Promise.resolve({ cells: { '7': ['field_9165'] } });
  api.ensureLoaded(861);
  await tick();
  ok('server spelling field_9165 is found as field_9165',
     api.isAiComputed(861, 7, 'field_9165') === true);
  ok('...and as the bare number 9165 (the AI modal spelling)',
     api.isAiComputed(861, 7, 9165) === true);
  ok('...and as the string "9165"', api.isAiComputed(861, 7, '9165') === true);
  ok('a different column is NOT marked', api.isAiComputed(861, 7, 'field_1') === false);
  ok('a different row is NOT marked', api.isAiComputed(861, 8, 'field_9165') === false);
  ok('a different table is NOT marked', api.isAiComputed(999, 7, 'field_9165') === false);
  ok('the row id compares across string/number',
     api.isAiComputed(861, '7', 'field_9165') === true);

  // ── one fetch per table, ever ────────────────────────────────────────────
  calls = [];
  api.ensureLoaded(861); api.ensureLoaded(861); api.ensureLoaded('861');
  await tick();
  ok('a loaded table is never re-fetched', calls.length === 0, calls);

  api._reset(); calls = [];
  nextResponse = () => new Promise(r => setTimeout(() => r({ cells: {} }), 5));
  api.ensureLoaded(861); api.ensureLoaded(861); api.ensureLoaded(861);
  ok('three calls while one is in flight still fetch ONCE', calls.length === 1, calls);
  await new Promise(r => setTimeout(r, 20));

  // ── a failing fetch must not become a request storm ──────────────────────
  api._reset(); calls = [];
  nextResponse = () => Promise.reject(new Error('boom'));
  api.ensureLoaded(861);
  await tick(); await tick();
  ok('a failed fetch marks the table empty, not absent',
     api.isAiComputed(861, 7, 'field_9165') === false);
  calls = [];
  api.ensureLoaded(861);
  await tick();
  ok('...and is not retried on every render', calls.length === 0, calls);

  // ── human overwrite drops the marker, and says so ────────────────────────
  api._reset();
  nextResponse = () => Promise.resolve({ cells: { '7': ['field_1', 'field_2'] } });
  api.ensureLoaded(861);
  await tick();
  let notified = 0;
  const off = api.subscribe(() => { notified++; });
  api.markHuman(861, 7, ['field_1']);
  ok('markHuman clears the cell', api.isAiComputed(861, 7, 'field_1') === false);
  ok('...and leaves its neighbour alone', api.isAiComputed(861, 7, 'field_2') === true);
  ok('...and notifies subscribers once', notified === 1, notified);
  api.markHuman(861, 7, ['field_1']);
  ok('clearing an already-clear cell notifies nobody', notified === 1, notified);
  api.markHuman(861, 7, [9165]);
  ok('markHuman accepts the bare-number spelling too', notified === 1, notified);
  off();

  // ── an AI fill can land before anyone opened that grid ───────────────────
  api._reset();
  api.markAi(555, 3, ['field_7', 8]);
  ok('markAi works on a table nothing has loaded',
     api.isAiComputed(555, 3, 'field_7') === true);
  ok('...normalising the bare number as it goes',
     api.isAiComputed(555, 3, 'field_8') === true);

  // ── a bad subscriber must not silence the good ones ──────────────────────
  api._reset();
  let good = 0;
  const off1 = api.subscribe(() => { throw new Error('bad subscriber'); });
  const off2 = api.subscribe(() => { good++; });
  api.markAi(1, 1, ['field_1']);
  ok('a throwing subscriber does not stop the next one', good === 1, good);
  off1(); off2();
  api.markAi(1, 2, ['field_1']);
  ok('unsubscribe actually unsubscribes', good === 1, good);

  // ── T1963: a refresh of the table re-asks, without blinking ─────────────
  api._reset(); calls = [];
  nextResponse = () => Promise.resolve({ cells: { '7': ['field_1'] } });
  api.ensureLoaded(861); await tick();
  api.reload(999);
  ok('reload of a table nobody shows markers for does not fetch', calls.filter(c => c === '999').length === 0, calls);
  nextResponse = () => new Promise(r => setTimeout(() => r({ cells: { '7': ['field_1'], '8': ['field_2'] } }), 30));
  calls = [];
  api.reload(861); api.reload(861); api.reload('861');
  await new Promise(r => setTimeout(r, 820));
  ok('three refreshes in a burst = one re-fetch', calls.length === 1, calls);
  ok('while the re-fetch is in flight the old marker stays', api.isAiComputed(861, 7, 'field_1') === true);
  await new Promise(r => setTimeout(r, 60));
  ok('a marker set elsewhere appears after the refresh', api.isAiComputed(861, 8, 'field_2') === true);

  // ── T1963: a view mounting again re-asks (leaving the page and coming back) ──
  api._reset(); calls = [];
  nextResponse = () => Promise.resolve({ cells: { '7': ['field_1'] } });
  api.ensureFresh(861); await tick();
  ok('ensureFresh on a new table loads it', calls.length === 1 && api.isAiComputed(861, 7, 'field_1'), calls);
  nextResponse = () => new Promise(r => setTimeout(() => r({ cells: { '7': ['field_1'], '9': ['field_3'] } }), 20));
  api.ensureFresh(861);
  ok('ensureFresh on a loaded table re-fetches', calls.length === 2, calls);
  ok('...keeping the old markers while it asks', api.isAiComputed(861, 7, 'field_1') === true);
  await new Promise(r => setTimeout(r, 40));
  ok('...and shows a mark set since the first visit', api.isAiComputed(861, 9, 'field_3') === true);

  console.log(NL + pass + ' passed, ' + fail + ' failed');
  process.exit(fail ? 1 : 0);
})();
