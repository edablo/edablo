#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_grid_reload.cjs (T2028) -- a write that reorders rows re-reads the grid with
 * a REAL table id and column config. `loadBrData()` without them blanked brSourceId:
 * the grid kept the old order and dropped every later cell edit until F5.
 * Runs the REAL hooks/useGridReload.js with React stubbed.  Exit 0 = all pass.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const J = JSON.stringify;
const src = fs.readFileSync(path.join(SRC, 'hooks/useGridReload.js'), 'utf8').replace(/^import .*$/gm, '').replace(/export function/g, 'function');

// One mounted hook: refs survive re-renders, effects run after each render.
function mount(moveBrRow) {
  const refs = []; let i = 0, cleanups = [];
  const useRef = (v) => (refs[i] ? refs[i++] : (refs[i++] = { current: v }));
  let first = true, queue = [];
  const useEffect = (fn, deps) => { if (!deps || first) queue.push(fn); };
  const { useGridReload } = new Function('useRef', 'useEffect', 'useCallback', 'moveBrRow', src + '\nreturn { useGridReload };')(useRef, useEffect, f => f, moveBrRow);
  return {
    render(props) { i = 0; queue = []; const out = useGridReload(props); queue.forEach(f => { const c = f(); if (c) cleanups.push(c); }); first = false; return out; },
    unmount() { cleanups.forEach(c => c()); },
  };
}

(async () => {
  const calls = []; let refuse = false;
  const h = mount(async (...a) => { calls.push(['move', ...a]); if (refuse) throw new Error('403'); });
  const load = (tag) => async (id, cfg) => { calls.push(['load', tag, id, cfg]); };
  const cfgRef = { current: { columns: { field_1: {} } } }, pending = { current: 0 };
  const props = (tableId, tag) => ({ tableId, widgetColConfigRef: cfgRef, loadBrData: load(tag), pendingPatchRef: pending, pageId: 'p', widgetId: 'w' });
  const a = h.render(props(5, 'r1'));
  await a.reloadBrData();
  ok('a reload names the table and passes the column config', J(calls) === J([['load', 'r1', 5, cfgRef.current]]), J(calls));

  calls.length = 0; await a.moveRowNative(5, 11, 12);
  ok('a dragged row: the move, then the reload', calls.length === 2 && J(calls[0]) === '["move",5,11,12,"p","w"]' && calls[1][2] === 5, J(calls));
  calls.length = 0; refuse = true; await a.moveRowNative(5, 11, 12); refuse = false;
  ok('a refused move re-reads the real order too, and the in-flight counter is back to 0', calls[1]?.[0] === 'load' && pending.current === 0, J(calls));

  h.render(props(6, 'r2')); calls.length = 0; await a.reloadBrData();
  ok('an undo kept from an older render reloads the table shown NOW, with the current loader', calls[0][1] === 'r2' && calls[0][2] === 6, J(calls));
  cfgRef.current = { sourceTableId: 9 }; calls.length = 0; await a.reloadBrData();
  ok('a config with its own source table wins, as in the main load', calls[0][2] === 9, J(calls));
  cfgRef.current = null; calls.length = 0; await a.reloadBrData();
  ok('no column config -> an empty one, never undefined', J(calls[0][3]) === '{}', J(calls));
  h.unmount(); calls.length = 0; await a.reloadBrData();
  ok('a grid that is gone starts no load', calls.length === 0, J(calls));

  // Nobody may go back to the bare call.
  const bare = [];
  const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => {
    const f = path.join(d, e.name);
    if (e.isDirectory()) return walk(f);
    if (/\.jsx?$/.test(e.name)) fs.readFileSync(f, 'utf8').split('\n').forEach((l, n) => { if (/\bloadBrData\(\)/.test(l.replace(/(^|\s)(\/\/|\*).*$/, ''))) bare.push(f + ':' + (n + 1)); });
  });
  walk(SRC);
  ok('no loadBrData() without a table anywhere in src', bare.length === 0, bare);
  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
