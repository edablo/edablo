// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aggregateGate.js
// T218 S1: browser-wide concurrency gate for widget aggregate traffic.
//
// Every StatTile polls /api/widget-aggregate(-/multi) every 20s. All tiles on
// a page mount in the same render tick, so their setInterval timers fire in
// the SAME few-ms window -- a dashboard of many tiles produced 15 concurrent
// requests in a 357ms window (GlitchTip EDABLO-BACKEND-Q, 503 "pool
// exhausted", culprit router_stat.get_stat). visibilitychange and SSE-driven
// refetches burst the same way. The backend row cache (15s TTL) and per-table
// in-flight dedup make repeat queries cheap, but only AFTER the first request
// for a table has landed -- concurrency is the problem, not volume.
//
// This gate caps in-flight gated requests browser-wide; excess callers queue
// FIFO. Serialising the burst also lets the first request warm the backend
// cache for the rest. 4 concurrent leaves headroom in the backend pool
// (PG_POOL_MAX: 12 on DEV since T229, 32 on LIVE) for non-aggregate traffic
// even with a couple of tabs open.
//
// withAggregateGate(fn): fn must return a Promise; it is invoked when a slot
// frees up. The returned promise settles with fn's outcome (errors propagate
// to the caller and free the slot).

const MAX_CONCURRENT = 4;

let _active = 0;
const _queue = [];

function _pump() {
  while (_active < MAX_CONCURRENT && _queue.length) {
    const { fn, resolve, reject } = _queue.shift();
    _active += 1;
    let p;
    try { p = Promise.resolve(fn()); }
    catch (e) { _active -= 1; reject(e); continue; }
    // .then(resolve, reject) handles both outcomes, so the derived promise
    // always fulfils -- .finally never sees (or re-throws) a rejection.
    p.then(resolve, reject).finally(() => { _active -= 1; _pump(); });
  }
}

export function withAggregateGate(fn) {
  return new Promise((resolve, reject) => {
    _queue.push({ fn, resolve, reject });
    _pump();
  });
}
