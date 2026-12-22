#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_sse_coalesce.cjs
 * T1450: a burst of same-table events becomes ONE delivery per window, and a lone
 * event stays instant. Run: node frontend/scripts/test_sse_coalesce.cjs
 *
 * This exercises the REAL src/hooks/coalesceByTable.js -- the logic was extracted
 * there precisely so this test could run it instead of describing it. Three parts
 * are easy to get subtly wrong and a source assertion cannot tell a correct
 * implementation from a plausible one: the LEADING edge (first event immediate),
 * RE-ARMING while the burst continues, and clearing timers on teardown.
 *
 * Time is injected, so the test is deterministic and takes no wall-clock time.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'hooks', 'coalesceByTable.js');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// Load the ES module without a bundler: strip the export keywords and eval it.
const src = fs.readFileSync(SRC, 'utf8').replace(/^export /gm, '');
const factory = new Function(src + '\nreturn { createCoalescer, COALESCE_MS };')();
const { createCoalescer, COALESCE_MS } = factory;
ok('the real module loaded and exposes its window', COALESCE_MS === 250, COALESCE_MS);

// A hand-driven clock: nothing fires until we say so.
function clock() {
  let now = 0, id = 0; const jobs = new Map();
  return {
    timers: { set: (fn, ms) => { const k = ++id; jobs.set(k, { fn, at: now + ms }); return k; },
              clear: (k) => jobs.delete(k),
              now: () => now },   // T1981: the coalescer measures burst gaps in time
    tick(ms) { now += ms;
      [...jobs.entries()].filter(([, j]) => j.at <= now).forEach(([k, j]) => { jobs.delete(k); j.fn(); }); },
    pending: () => jobs.size,
  };
}

// 1. a lone event is delivered immediately -- the common case must not get slower
let c = clock(); let got = [];
let co = createCoalescer(d => got.push(d.n), 250, c.timers);
co.push({ table: 860, n: 1 });
ok('a single event is delivered with NO delay', got.join() === '1', got);

// 2. a burst collapses: first out at once, then only the NEWEST when the window closes
c = clock(); got = []; co = createCoalescer(d => got.push(d.n), 250, c.timers);
for (let i = 1; i <= 10; i++) co.push({ table: 860, n: i });
ok('...and the other nine wait', got.join() === '1', got);
c.tick(250);
ok('the window delivers the NEWEST of the burst, not the oldest', got.join() === '1,10', got);
ok('ten events became two deliveries', got.length === 2, got);

// 3. the window re-arms while the burst continues, then closes on silence
c.tick(0); co.push({ table: 860, n: 11 });
ok('an event during the re-armed window is held, not delivered', got.join() === '1,10', got);
c.tick(250);
ok('T1981: the re-armed window is WIDER (500 ms) -- not delivered at 250', got.join() === '1,10', got);
c.tick(250);
ok('...and lands when that window closes', got.join() === '1,10,11', got);
c.tick(1000);
ok('silence closes the window instead of re-arming forever', c.pending() === 0, c.pending());
c.tick(3000);   // T1981: BUSY_GAP_MS of silence
co.push({ table: 860, n: 12 });
ok('after silence the next event is instant again', got.join() === '1,10,11,12', got);

// T1981: an n8n backfill -- one write per second for two minutes. A fixed 250 ms
// window delivered every one of them (120 full refetches per widget); the
// growing window must hold a sustained burst to one delivery per 5 s.
{
  const { COALESCE_MAX_MS } = new Function(src + '\nreturn { COALESCE_MAX_MS };')();
  ok('T1981: the window cap is 5 s', COALESCE_MAX_MS === 5000, COALESCE_MAX_MS);
  const k = clock(); const g = [];
  const cb = createCoalescer(d => g.push(d.n), 250, k.timers, 5000);
  for (let s = 0; s < 120; s++) { cb.push({ table: 860, n: s }); k.tick(1000); }
  ok('T1981: 120 writes in 120 s -> at most 30 deliveries (was 120)', g.length <= 30, g.length);
  ok('T1981: ...and at least one per 5 s, so the table never goes stale', g.length >= 23, g.length);
  for (let s = 0; s < 15; s++) k.tick(1000);   // step: re-armed windows fire within the walk
  ok('T1981: the newest write is delivered after the burst ends', g[g.length - 1] === 119, g.slice(-3));
  ok('T1981: ...and the window is closed again', k.pending() === 0, k.pending());
  cb.push({ table: 860, n: 999 });
  ok('T1981: after the burst a lone edit is instant again', g[g.length - 1] === 999, g.slice(-2));
}

// T1984: events carry row ids now, and a burst must not lose any of them --
// newest-wins would have kept only the last row of an n8n backfill.
{
  const m = new Function(src + '\nreturn { mergeRowEvents, hasRowIds, MERGE_MAX_IDS };')();
  const k = clock(); const g = [];
  const cb = createCoalescer(d => g.push(d), 250, k.timers);
  cb.push({ table: 860, changed: [1] });          // leading edge
  cb.push({ table: 860, changed: [2] });
  cb.push({ table: 860, changed: [3], deleted: [1] });
  k.tick(250);
  const last = g[g.length - 1];
  ok('T1984: a burst delivers the UNION of its row ids', last && [...last.changed].sort().join() === '2,3', last);
  ok('T1984: ...and an id deleted later in the burst is deleted', last && last.deleted.join() === '1', last);
  let e = m.mergeRowEvents({ table: 1, changed: [5] }, { table: 1 });
  ok('T1984: merging with a table-only event -> table-only (full reload)', !m.hasRowIds(e), e);
  e = m.mergeRowEvents({ table: 1 }, { table: 1, changed: [5] });
  ok('T1984: ...in either order', !m.hasRowIds(e), e);
  e = m.mergeRowEvents({ table: 1, deleted: [5] }, { table: 1, changed: [5] });
  ok('T1984: changed after deleted = changed (re-created)', e.changed.join() === '5' && e.deleted.length === 0, e);
  const big = Array.from({ length: m.MERGE_MAX_IDS }, (_, i) => i);
  e = m.mergeRowEvents({ table: 1, changed: big }, { table: 1, changed: [99999] });
  ok('T1984: past MERGE_MAX_IDS the merge degrades to table-only', !m.hasRowIds(e), e && e.changed && e.changed.length);
  e = m.mergeRowEvents({ table: 1, n: 1 }, { table: 1, n: 2 });
  ok('T1984: table-only events still keep the newest payload', e.n === 2, e);
}

// 4. tables do not collapse into each other
c = clock(); got = []; co = createCoalescer(d => got.push(d.table + ':' + d.n), 250, c.timers);
co.push({ table: 860, n: 1 }); co.push({ table: 861, n: 1 });
ok('a different table is not swallowed by another table window',
   got.join() === '860:1,861:1', got);

// 5. teardown clears the timers -- otherwise a closed page keeps firing
c = clock(); got = []; co = createCoalescer(d => got.push(d.n), 250, c.timers);
co.push({ table: 860, n: 1 }); co.push({ table: 860, n: 2 });
co.clear();
c.tick(1000);
ok('clear() cancels the pending window', got.join() === '1', got);
ok('...and leaves no timer behind', c.pending() === 0, c.pending());

// T1963: the DEFAULT timers, under a browser's rule. A browser refuses
// setTimeout called with `this` = some other object ("Illegal invocation");
// node does not, which is how `{ set: setTimeout }` passed here and threw in
// every browser for every server refresh. Shadow the globals with strict
// stand-ins that apply the browser's rule.
{
  const illegal = (self) => self !== undefined && self !== globalThis;
  const timers = [];
  function bSet(fn, ms) { 'use strict'; if (illegal(this)) throw new TypeError('Illegal invocation'); timers.push(fn); return timers.length; }
  function bClear() { 'use strict'; if (illegal(this)) throw new TypeError('Illegal invocation'); }
  const mod = new Function('setTimeout', 'clearTimeout', src + '\nreturn { createCoalescer };')(bSet, bClear);
  const got = [];
  const c = mod.createCoalescer((d) => got.push(d.ts));
  let threw = null;
  try { c.push({ table: '1', ts: 1 }); c.push({ table: '1', ts: 2 }); } catch (e) { threw = e.message; }
  ok('default timers survive a browser-strict setTimeout', threw === null, threw);
  ok('...so a burst really is collapsed (leading edge only, so far)', got.join() === '1', got);
  if (timers.length) timers.shift()();
  ok('...and the window delivers the newest one', got.join() === '1,2', got);
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
