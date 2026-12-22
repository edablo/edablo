#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_link_batch_buffer.cjs
 * Regression guard for hooks/useLinkBatch.js — T654.
 * Run: node frontend/scripts/test_link_batch_buffer.cjs   (plain node, no framework)
 *
 * Extracts the REAL hook from source (imports stripped, React + the api layer
 * injected) and drives it through a minimal hook runtime, so the assertions
 * track the shipped code rather than a paraphrase of it.
 *
 * What this exists to catch: a buffered link delta belongs to the row it was
 * QUEUED on. RecordLayoutEngine switches rows WITHOUT remounting its widgets
 * (its "Perf (no-remount switch)"), so the hook survives the switch and just
 * sees a new rowId prop. The first cut read the row id at SEND time, which made
 * "Unlink, then immediately Next record" write the delta to the NEXT record --
 * silently, and with the undo step pointing at the wrong row too. The sibling
 * guard (test_link_writes_batched.cjs) only proves nobody calls the single-shot
 * endpoints; it cannot see a batch aimed at the wrong row.
 *
 * Asserts:
 *   - a burst on one row collapses into ONE request with the merged delta;
 *   - a re-add cancels a pending remove of the same id (no contradictory delta);
 *   - after a no-remount row switch the pending delta still targets the OLD row;
 *   - queueing on the new row ships the old row's batch first, unmerged;
 *   - unmounting mid-burst still ships the pending delta, to the queued row;
 *   - sendLinks drains the buffer before its own one-shot write (ordering).
 * Exit 0 = all pass, 1 = any fail.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const NL = String.fromCharCode(10);

// ---- load the real hook, with its two imports injected -----------------------
const raw = fs.readFileSync(path.join(SRC, 'hooks/useLinkBatch.js'), 'utf8');
const code = raw
  .replace(/^import[^;]*;$/gm, '')
  .replace(/^export const /gm, 'const ')
  .replace(/^export default function /gm, 'function ');
const makeModule = new Function(
  'useCallback', 'useEffect', 'useRef', 'batchBrLinks',
  code + NL + 'return { useLinkBatch, LINK_BATCH_MS };',
);

// ---- a fake clock: the hook debounces with the ambient setTimeout ------------
const realSetTimeout = global.setTimeout, realClearTimeout = global.clearTimeout;
let now = 0, seq = 1, timers = new Map();
const installClock = () => {
  now = 0; seq = 1; timers = new Map();
  global.setTimeout = (fn, ms) => { const id = seq++; timers.set(id, { at: now + (ms || 0), fn }); return id; };
  global.clearTimeout = (id) => { timers.delete(id); };
};
const restoreClock = () => { global.setTimeout = realSetTimeout; global.clearTimeout = realClearTimeout; };
const advance = (ms) => {
  now += ms;
  for (const [id, t] of [...timers.entries()].sort((a, b) => a[1].at - b[1].at)) {
    if (t.at <= now) { timers.delete(id); t.fn(); }
  }
};
// setImmediate is untouched by the fake clock, so it lands after the microtask
// queue drains -- i.e. after every awaited batch has settled.
const settle = () => new Promise((r) => setImmediate(r));

// ---- a minimal hook runtime: useRef slots, useEffect deps + cleanups ---------
const depsEqual = (a, b) =>
  !!a && !!b && a.length === b.length && a.every((x, i) => Object.is(x, b[i]));

function mountHook(props) {
  const refSlots = [], effSlots = [];
  let idx = 0, effIdx = 0, commits = [];
  const useRef = (init) => {
    const i = idx++;
    if (!refSlots[i]) refSlots[i] = { current: init };
    return refSlots[i];
  };
  const useCallback = (fn) => fn;               // identity: the hook keeps state in refs
  const useEffect = (fn, deps) => {
    const i = effIdx++;
    const prev = effSlots[i];
    if (prev && depsEqual(prev.deps, deps)) return;
    commits.push(() => {
      if (prev && prev.cleanup) prev.cleanup();
      effSlots[i] = { deps, cleanup: fn() };
    });
  };

  const calls = [];
  const batchBrLinks = (tableId, fieldId, rowId, delta, pageId, widgetId) => {
    calls.push({ tableId, fieldId, rowId, add: [...delta.add], remove: [...delta.remove], pageId, widgetId });
    return Promise.resolve({ ok: true });
  };
  const { useLinkBatch } = makeModule(useCallback, useEffect, useRef, batchBrLinks);

  let api = null;
  const render = (p) => {
    idx = 0; effIdx = 0; commits = [];
    api = useLinkBatch(p);
    commits.forEach((c) => c());               // commit phase
    return api;
  };
  render(props);
  return {
    calls,
    render,
    get api() { return api; },
    unmount() { for (const e of effSlots) if (e && e.cleanup) e.cleanup(); },
  };
}

// ---- assertions -------------------------------------------------------------
let pass = 0, fail = 0;
const J = (x) => JSON.stringify(x);
const ok = (label, cond, detail) => {
  if (cond) { pass++; return; }
  fail++;
  console.error(`FAIL ${label}${detail ? ` -- ${detail}` : ''}`);
};
const eq = (label, actual, expected) =>
  ok(label, J(actual) === J(expected), `expected ${J(expected)}, got ${J(actual)}`);

const CTX_A = { tableId: 868, fieldId: 'field_9165', rowId: 11, pageId: 'pg_x', widgetId: 'w1' };
const CTX_B = { ...CTX_A, rowId: 22 };

async function run() {
  installClock();

  // 1 -- a picker burst is ONE request carrying the merged delta.
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ add: [5] });
    h.api.queueLinks({ add: [6] });
    h.api.queueLinks({ add: [7] });
    eq('burst: nothing sent before the window closes', h.calls.length, 0);
    advance(400); await settle();
    eq('burst: exactly one request', h.calls.length, 1);
    eq('burst: merged add list', h.calls[0] && h.calls[0].add, [5, 6, 7]);
    eq('burst: request targets the queued row', h.calls[0] && h.calls[0].rowId, 11);
    h.unmount();
  }

  // 2 -- a re-add cancels a pending remove of the same id.
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ remove: [5] });
    h.api.queueLinks({ add: [5] });
    advance(400); await settle();
    eq('re-add: one request', h.calls.length, 1);
    eq('re-add: add wins', h.calls[0] && h.calls[0].add, [5]);
    eq('re-add: remove cancelled', h.calls[0] && h.calls[0].remove, []);
    h.unmount();
  }

  // 3 -- THE REGRESSION: a no-remount row switch must not redirect the delta.
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ remove: [5] });          // "Unlink" on record A
    h.render(CTX_B);                            // "Next record" inside the window
    advance(400); await settle();
    eq('row switch: one request', h.calls.length, 1);
    eq('row switch: delta lands on the row it was queued on', h.calls[0] && h.calls[0].rowId, 11);
    eq('row switch: delta is the one that was queued', h.calls[0] && h.calls[0].remove, [5]);
    h.unmount();
  }

  // 4 -- a delta for the new row ships the old row's batch first, unmerged.
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ add: [5] });
    h.render(CTX_B);
    h.api.queueLinks({ add: [9] });             // click on record B, still inside A's window
    await settle();
    eq('cross-row: A shipped as soon as B was queued', h.calls.length, 1);
    eq('cross-row: A got its own delta', h.calls[0] && [h.calls[0].rowId, h.calls[0].add], [11, [5]]);
    advance(400); await settle();
    eq('cross-row: B follows separately', h.calls.length, 2);
    eq('cross-row: B got its own delta', h.calls[1] && [h.calls[1].rowId, h.calls[1].add], [22, [9]]);
    h.unmount();
  }

  // 5 -- unmounting mid-burst still ships the delta, to the queued row.
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ add: [5] });
    h.render(CTX_B);                            // switched away, then the surface closes
    h.unmount();
    await settle();
    eq('unmount: pending delta still shipped', h.calls.length, 1);
    eq('unmount: to the queued row', h.calls[0] && [h.calls[0].rowId, h.calls[0].add], [11, [5]]);
  }

  // 6 -- sendLinks drains the buffer before its own write (ordering).
  {
    const h = mountHook(CTX_A);
    h.api.queueLinks({ add: [5] });
    const p = h.api.sendLinks({ remove: [7] });
    await settle(); await p;
    eq('sendLinks: buffered batch went first', h.calls.length, 2);
    eq('sendLinks: buffered delta', h.calls[0] && h.calls[0].add, [5]);
    eq('sendLinks: one-shot delta second', h.calls[1] && h.calls[1].remove, [7]);
    h.unmount();
  }

  restoreClock();
  if (fail) {
    console.error(`test_link_batch_buffer: ${fail} failed, ${pass} passed.`);
    process.exit(1);
  }
  console.log(`test_link_batch_buffer: OK (${pass} assertions)`);
}

run().catch((e) => { restoreClock(); console.error('test_link_batch_buffer: threw', e); process.exit(1); });
