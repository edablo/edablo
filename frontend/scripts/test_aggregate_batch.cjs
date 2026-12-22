#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_aggregate_batch.cjs
 * T1451: the Alert board rides the aggregate batcher, and the batcher does not
 * silently downgrade anyone's offline posture on the way.
 * Run: node frontend/scripts/test_aggregate_batch.cjs
 *
 * Two halves, and they check different KINDS of thing:
 *  - the RUNTIME half loads the real src/state/aggregateBatch.js (imports
 *    stubbed, timers injected) and drives it. The folding rule -- a batch is
 *    one request, so it reports offline iff at least one member would have
 *    reported alone -- cannot be read off the source: a plausible-looking
 *    `some`/`every` mix-up passes every source assertion and turns a
 *    background poll into a full-screen overlay, or worse, silences a
 *    foreground tile's genuine failure.
 *  - the SOURCE half pins the Alert board to the batcher, so the N-GETs-per-
 *    poll shape cannot come back unnoticed (audit 2026-09-06, section 12).
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'state', 'aggregateBatch.js');
const BOARD = path.join(__dirname, '..', 'src', 'widgets', 'AlertBoard', 'index.jsx');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// ── harness: the real module, with apiPost and setTimeout handed in ──
// Shadowing them as Function parameters keeps the module's own source
// untouched -- what runs below IS what ships.
function load() {
  const src = fs.readFileSync(SRC, 'utf8')
    .replace(/^import [^\n]*$/gm, '')
    .replace(/^export /gm, '');
  const calls = [];
  const jobs = [];
  const apiPost = (p, body, opts) => {
    let resolve, reject;
    const pr = new Promise((res, rej) => { resolve = res; reject = rej; });
    calls.push({ path: p, body, opts, resolve, reject });
    return pr;
  };
  const setTimeout_ = (fn) => { jobs.push(fn); return jobs.length; };
  const factory = new Function('apiPost', 'setTimeout',
    src + '\nreturn { batchedAggregateGet, MAX_BATCH, FLUSH_MS };');
  const mod = factory(apiPost, setTimeout_);
  // fire every armed timer; a re-arm inside one lands in the NEXT tick
  const tick = () => { jobs.splice(0).forEach(fn => fn()); };
  return { mod, calls, tick };
}
const settle = () => new Promise(r => setImmediate(r));
const q = (n, extra) => ({ tableId: String(n), aggregation: 'count_records', field: '', filters: '', ...extra });

(async () => {
  const first = load();
  ok('the real module loaded and exposes its window', first.mod.FLUSH_MS === 40, first.mod.FLUSH_MS);
  ok('the batch ceiling mirrors the server cap', first.mod.MAX_BATCH === 40, first.mod.MAX_BATCH);

  // 1. many callers in one window -> ONE request
  {
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(1)); mod.batchedAggregateGet(q(2)); mod.batchedAggregateGet(q(3));
    tick();
    ok('three queries in one window ride one POST', calls.length === 1, calls.length);
    ok('the POST goes to the batch endpoint',
      calls[0] && calls[0].path === '/api/widget-aggregate/batch', calls[0] && calls[0].path);
    ok('all three queries are in it', calls[0] && calls[0].body.queries.length === 3,
      calls[0] && calls[0].body.queries.length);
  }

  // 2. identical queries share ONE slot and both get the answer
  {
    const { mod, calls, tick } = load();
    const a = mod.batchedAggregateGet(q(7));
    const b = mod.batchedAggregateGet(q(7));
    tick();
    ok('an identical query does not take a second slot', calls[0].body.queries.length === 1,
      calls[0].body.queries.length);
    calls[0].resolve({ results: [{ value: 42 }] });
    const [ra, rb] = await Promise.all([a, b]);
    ok('both callers get the shared answer', ra.value === 42 && rb.value === 42, [ra, rb]);
  }

  // 3. THE FOLDING RULE -- offline posture across disagreeing members
  {
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(1), { noOfflineReport: true });
    mod.batchedAggregateGet(q(2), { noOfflineReport: true });
    tick();
    ok('every member asked for silence -> the batch is silent',
      calls[0].opts && calls[0].opts.noOfflineReport === true, calls[0].opts);
  }
  {
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(1), { noOfflineReport: true });   // alert board poll
    mod.batchedAggregateGet(q(2));                              // stat tile, foreground
    tick();
    ok('one member wants the report -> the batch reports (the tile is not silenced)',
      calls[0].opts && calls[0].opts.noOfflineReport === false, calls[0].opts);
  }
  {
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(1));
    tick();
    ok('a caller passing no options reports, exactly as its own GET did',
      calls[0].opts && calls[0].opts.noOfflineReport === false, calls[0].opts);
  }
  {
    // the same rule inside ONE shared slot: two callers, one query, one flag
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(5), { noOfflineReport: true });
    mod.batchedAggregateGet(q(5));
    tick();
    ok('a loud caller joining a silent SLOT makes that slot loud',
      calls[0].body.queries.length === 1 && calls[0].opts.noOfflineReport === false,
      JSON.stringify(calls[0].opts));
  }

  // 4. at most one batch in flight; latecomers ride the next one
  {
    const { mod, calls, tick } = load();
    mod.batchedAggregateGet(q(1));
    tick();
    ok('first batch is away', calls.length === 1, calls.length);
    mod.batchedAggregateGet(q(2));
    tick();
    ok('a query arriving mid-flight does NOT open a second request', calls.length === 1, calls.length);
    calls[0].resolve({ results: [{ value: 1 }] });
    await settle();
    tick();
    ok('it goes out once the first batch lands', calls.length === 2, calls.length);
    ok('and it carries the waiting query',
      calls[1] && calls[1].body.queries[0].tableId === '2', calls[1] && calls[1].body.queries[0]);
  }

  // 5. a per-item error rejects THAT caller only
  {
    const { mod, calls, tick } = load();
    const a = mod.batchedAggregateGet(q(1));
    const b = mod.batchedAggregateGet(q(2));
    tick();
    calls[0].resolve({ results: [{ error: 'field required', status: 400 }, { value: 9 }] });
    const ra = await a.then(() => null, e => e);
    const rb = await b;
    ok('the failing item rejects with its own message', ra instanceof Error && ra.message === 'field required', ra);
    ok('the failing item carries its status', ra && ra.status === 400, ra && ra.status);
    ok('its neighbour is unaffected', rb.value === 9, rb);
  }

  // 6. a transport failure rejects everyone (the Alert board's catch branch)
  {
    const { mod, calls, tick } = load();
    const a = mod.batchedAggregateGet(q(1), { noOfflineReport: true });
    tick();
    const boom = new Error('Connection interrupted'); boom.isDbError = true;
    calls[0].reject(boom);
    const ra = await a.then(() => null, e => e);
    ok('a dead batch rejects its callers with the transport error',
      ra === boom && ra.isDbError === true, ra);
  }

  // ── source half: the Alert board must not go back to N GETs ──
  const board = fs.readFileSync(BOARD, 'utf8');
  ok('Alert board no longer issues its own /api/stat GET per rule',
    !/apiGet\s*\(\s*['"`]\/api\/stat/.test(board), 'apiGet(/api/stat…) is back');
  ok('Alert board evaluates through the batcher',
    /batchedAggregateGet\s*\(/.test(board), 'no batchedAggregateGet call');
  ok('Alert board still asks not to raise the offline overlay on a poll',
    /batchedAggregateGet\([\s\S]{0,120}noOfflineReport:\s*true/.test(board), 'noOfflineReport dropped');

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
