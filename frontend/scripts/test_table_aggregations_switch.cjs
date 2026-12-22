#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_table_aggregations_switch.cjs (T1856) -- the footer must never ask one
 * table about another table's fields.
 *
 * Measured on beta 2026-10-12: POST /api/baserow/tables/861/aggregate carried a
 * WHERE on field_8661 (BOM 860) and the server answered 500 UndefinedColumn. A
 * table switch is several renders: in the first, tableId is already 861 while
 * effectiveFilters and the hook's own column choices still belong to 860.
 *
 * This runs the REAL hook source on a minimal hooks runtime (state, effects,
 * refs, callbacks, fake timers) -- not a grep of the file -- and replays exactly
 * that sequence of renders.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const R = { pass: 0, fail: 0 };
const ok = (name, cond, detail) => {
  if (cond) { R.pass++; console.log('PASS  ' + name); }
  else { R.fail++; console.log('FAIL  ' + name + (detail === undefined ? '' : '  => ' + JSON.stringify(detail))); }
};

// ── a minimal hooks runtime ────────────────────────────────────────────────
function makeRuntime() {
  const slots = []; let idx = 0; let dirty = false; const pendingEffects = [];
  const same = (a, b) => a && b && a.length === b.length && a.every((v, i) => Object.is(v, b[i]));
  const rt = {
    useState(init) {
      const i = idx++;
      if (!(i in slots)) slots[i] = { v: typeof init === 'function' ? init() : init };
      const s = slots[i];
      return [s.v, (nv) => { const v = typeof nv === 'function' ? nv(s.v) : nv; if (!Object.is(v, s.v)) { s.v = v; dirty = true; } }];
    },
    useRef(init) { const i = idx++; if (!(i in slots)) slots[i] = { current: init }; return slots[i]; },
    useCallback(fn, deps) {
      const i = idx++; const s = slots[i];
      if (s && same(s.deps, deps)) return s.fn;
      slots[i] = { fn, deps }; return fn;
    },
    useEffect(fn, deps) {
      const i = idx++; const s = slots[i];
      if (s && deps && same(s.deps, deps)) return;
      pendingEffects.push(() => { if (s && s.cleanup) s.cleanup(); const c = fn(); slots[i] = { deps, cleanup: typeof c === 'function' ? c : null }; });
      if (!s) slots[i] = { deps: undefined, cleanup: null };
    },
  };
  // Render once, run effects, re-render while state changed -- like a commit.
  rt.render = (hook, props) => {
    let out, guard = 0;
    do {
      dirty = false; idx = 0; out = hook(props);
      while (pendingEffects.length) pendingEffects.shift()();
      if (++guard > 20) throw new Error('render loop');
    } while (dirty);
    return out;
  };
  // Render WITHOUT flushing effects: the first, stale render of a switch.
  rt.renderNoCommit = (hook, props) => { idx = 0; const out = hook(props); pendingEffects.length = 0; return out; };
  return rt;
}

// fake timers
function makeClock() {
  let now = 0, seq = 0; const q = new Map();
  return {
    setTimeout(fn, ms) { const id = ++seq; q.set(id, { at: now + ms, fn }); return id; },
    clearTimeout(id) { q.delete(id); },
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        let next = null;
        for (const [id, t] of q) if (t.at <= end && (!next || t.at < next[1].at)) next = [id, t];
        if (!next) break;
        q.delete(next[0]); now = next[1].at; next[1].fn();
        await new Promise((r) => setImmediate(r));
      }
      now = end;
    },
  };
}

// ── load the REAL hook with its imports injected ───────────────────────────
const SRC = fs.readFileSync(path.join(__dirname, '..', 'src', 'hooks', 'useTableAggregations.js'), 'utf8');
const body = SRC.replace(/^import[^\n]*\n/gm, '').replace(/export function/g, 'function');
function loadHook(env) {
  return new Function('useState', 'useEffect', 'useRef', 'useCallback', 'readJSON', 'writeJSON', 'apiPost',
    'setTimeout', 'clearTimeout', 'console',
    body + '\nreturn useTableAggregations;')(
    env.rt.useState, env.rt.useEffect, env.rt.useRef, env.rt.useCallback,
    env.readJSON, env.writeJSON, env.apiPost, env.clock.setTimeout, env.clock.clearTimeout,
    { error() {}, log() {} });
}

function makeEnv(store) {
  const calls = []; const pending = [];
  const env = {
    rt: makeRuntime(), clock: makeClock(), calls, pending,
    readJSON: (k, d) => (k in store ? store[k] : d),
    writeJSON: (k, v) => { store[k] = v; },
    apiPost: (url, payload) => new Promise((resolve) => { calls.push({ url, payload }); pending.push(resolve); }),
  };
  env.hook = loadHook(env);
  return env;
}

(async () => {
  const STORE = { edablo_aggr_860: { field_8661: 'sum' }, edablo_aggr_861: { field_9000: 'count' } };

  // ── the switch, as it happens in TableGrid ────────────────────────────────
  {
    const env = makeEnv({ ...STORE });
    const base = { enabled: true, pageId: 'p', widgetId: 'w' };
    env.rt.render(env.hook, { ...base, tableId: 860, effectiveFilters: 'F860' });
    await env.clock.advance(100);
    ok('table 860 settles into ONE /aggregate call', env.calls.length === 1, env.calls.map((c) => c.url));
    ok('...for 860, with 860\'s filter and 860\'s field', env.calls[0]
      && env.calls[0].url.includes('/tables/860/') && env.calls[0].payload.filters === 'F860'
      && env.calls[0].payload.aggregations.every((a) => a.fieldId === 'field_8661'));
    env.pending[0]({ rowCount: 5, results: { field_8661: { value: 1 } } });
    await env.clock.advance(1);

    // The first render after a switch: tableId is new, filters are not yet.
    env.rt.render(env.hook, { ...base, tableId: 861, effectiveFilters: 'F860' });
    // The next render: filters caught up.
    const out = env.rt.render(env.hook, { ...base, tableId: 861, effectiveFilters: 'F861' });
    await env.clock.advance(100);
    const to861 = env.calls.filter((c) => c.url.includes('/tables/861/'));
    ok('NO call to 861 ever carries 860\'s filter (the 500)', to861.every((c) => c.payload.filters !== 'F860'),
      to861.map((c) => c.payload.filters));
    ok('NO call to 861 ever carries 860\'s field ids', to861.every((c) => c.payload.aggregations.every((a) => a.fieldId !== 'field_8661')),
      to861.map((c) => c.payload.aggregations));
    ok('861 is asked exactly once, with its own filter and field', to861.length === 1
      && to861[0].payload.filters === 'F861' && to861[0].payload.aggregations[0].fieldId === 'field_9000', to861);
    ok('the hook reports 861\'s own choices after the switch', out.aggSelections.field_9000 === 'count' && !out.aggSelections.field_8661, out.aggSelections);
  }

  // ── a late answer for the table we left must not paint the new footer ────
  {
    const env = makeEnv({ ...STORE });
    const base = { enabled: true, pageId: 'p', widgetId: 'w' };
    env.rt.render(env.hook, { ...base, tableId: 860, effectiveFilters: 'F860' });
    await env.clock.advance(100);
    env.rt.render(env.hook, { ...base, tableId: 861, effectiveFilters: 'F861' });
    await env.clock.advance(100);
    env.pending[1]({ rowCount: 9, results: { field_9000: { value: 9 } } });   // 861 answers first
    await env.clock.advance(1);
    env.pending[0]({ rowCount: 5, results: { field_8661: { value: 1 } } });   // 860 answers late
    await env.clock.advance(1);
    const out = env.rt.render(env.hook, { ...base, tableId: 861, effectiveFilters: 'F861' });
    ok('a LATE response for the previous table is dropped', out.rowCount === 9 && !out.aggResults.field_8661, { rowCount: out.rowCount, results: out.aggResults });
  }

  // ── choosing an aggregation still persists per table ──────────────────────
  {
    const store = { ...STORE };
    const env = makeEnv(store);
    const base = { enabled: true, pageId: 'p', widgetId: 'w', tableId: 861, effectiveFilters: '' };
    let out = env.rt.render(env.hook, base);
    out.setAggSelection('field_9001', 'sum');
    out = env.rt.render(env.hook, base);
    ok('setAggSelection writes to THIS table\'s key and keeps the existing choice',
      store.edablo_aggr_861.field_9001 === 'sum' && store.edablo_aggr_861.field_9000 === 'count' && store.edablo_aggr_860.field_8661 === 'sum', store);
    ok('...and the hook reflects it', out.aggSelections.field_9001 === 'sum');
  }

  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
