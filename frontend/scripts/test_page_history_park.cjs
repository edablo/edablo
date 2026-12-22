// SPDX-License-Identifier: AGPL-3.0-or-later
// test_page_history_park.cjs -- T2155
//
// The page editor's undo history must survive a page switch. T862 made the
// stacks per page by RESETTING them whenever pageId changed, so a tester who
// edited page A, looked at page B and came back to A found Undo disabled and
// the history panel empty -- the only way back was a published version.
//
// Drives the REAL hooks/usePageHistory.js (loaded through src_module) with a
// minimal hook runtime: useRef / useCallback / useEffect with dependency
// comparison and cleanups, exactly the three hooks the module uses. undoStore
// and stepMeta are injected, so the assertions read the override the Topbar
// button and Ctrl+Z actually consult.
//
// Run: node frontend/scripts/test_page_history_park.cjs
'use strict';
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');

// --- minimal hook runtime -------------------------------------------------
let current = null;            // the instance being rendered
const same = (a, b) => a && b && a.length === b.length && a.every((x, i) => Object.is(x, b[i]));
function useRef(init) {
  const h = current.hooks; const i = current.i++;
  if (!(i in h)) h[i] = { current: init };
  return h[i];
}
function useCallback(fn, deps) {
  const h = current.hooks; const i = current.i++;
  if (!(i in h) || !same(h[i].deps, deps)) h[i] = { fn, deps };
  return h[i].fn;
}
function useEffect(fn, deps) {
  const h = current.hooks; const i = current.i++;
  const prev = h[i];
  if (!prev || !deps || !same(prev.deps, deps)) {
    current.pending.push(() => {
      if (prev && typeof prev.cleanup === 'function') prev.cleanup();
      const c = fn();
      h[i] = { deps, cleanup: c };
    });
  }
}
function makeInstance(hook) {
  const inst = { hooks: {}, i: 0, pending: [], ret: null };
  inst.render = (props) => {
    current = inst; inst.i = 0; inst.pending = [];
    inst.ret = hook(props);
    current = null;
    inst.pending.forEach((f) => f());
    return inst.ret;
  };
  inst.unmount = () => {
    Object.values(inst.hooks).forEach((h) => { if (h && typeof h.cleanup === 'function') h.cleanup(); });
  };
  return inst;
}

// --- injected collaborators -------------------------------------------------
let overrides = [];
const undoStore = {
  ping() {},
  pushOverride(o) { overrides.push(o); },
  popOverride(o) { overrides = overrides.filter((x) => x !== o); },
};
const ov = () => overrides[overrides.length - 1];
// The Ctrl+Z handler registers on document; node has none, and the key path is
// not what this harness measures.
const fakeDocument = { addEventListener() {}, removeEventListener() {}, activeElement: null };
const stepMeta = (l) => ({ label: typeof l === 'string' ? l : (l && l.label) || 'Edit', op: null });

const usePageHistory = requireExport(path.join(SRC, 'hooks', 'usePageHistory.js'), 'usePageHistory',
  { inject: { useRef, useCallback, useEffect, undoStore, stepMeta, document: fakeDocument } });

const configRef = { current: null };
const restored = [];
const stable = {
  configRef,
  save: (c) => restored.push(c),
  setConfig: (c) => { configRef.current = c; },
  setSaveError: () => {},
  saveErrorRef: { current: null },
  lastSaveToastRef: { current: null },
  reportSaveFailure: () => restored.push('REFUSED'),
};
const props = (pageId) => ({ ...stable, pageId, editMode: true });

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// 1. edit page A twice
let inst = makeInstance(usePageHistory);
configRef.current = { pageId: 'A', v: 0 };
let r = inst.render(props('A'));
r.pushHistory({ pageId: 'A', v: 0 }, 'discrete', 'add widget');
configRef.current = { pageId: 'A', v: 1 };
r.pushHistory({ pageId: 'A', v: 1 }, 'discrete', 'move widget');
configRef.current = { pageId: 'A', v: 2 };
ok(ov() && ov().canUndo && ov().history().length === 2, 'page A records two steps');

// 2. switch to B: B must NOT see A's steps (the T862 property)
configRef.current = { pageId: 'B', v: 0 };
inst.render(props('B'));
ok(ov() && !ov().canUndo && ov().history().length === 0, 'page B starts with its own empty history (no foreign steps)');
inst.ret.pushHistory({ pageId: 'B', v: 0 }, 'discrete', 'B edit');
configRef.current = { pageId: 'B', v: 1 };

// 3. back to A: A's history is back (the T2155 property)
configRef.current = { pageId: 'A', v: 2 };
inst.render(props('A'));
ok(ov() && ov().canUndo, 'returning to page A: Undo is enabled again');
ok(ov() && ov().history().length === 2 && ov().history()[1].label === 'move widget',
   'returning to page A: the history panel lists both earlier steps');
ov().undo();
const last = restored[restored.length - 1];
ok(last && last.pageId === 'A' && last.v === 1, 'undo on A restores A\'s previous snapshot (v1), got ' + JSON.stringify(last));

// 4. leave the interface entirely (unmount), come back to B in a fresh mount
inst.unmount();
ok(overrides.length === 0, 'unmount pops the override');
inst = makeInstance(usePageHistory);
configRef.current = { pageId: 'B', v: 1 };
inst.render(props('B'));
ok(ov() && ov().canUndo && ov().history().length === 1 && ov().history()[0].label === 'B edit',
   'after unmount + remount, page B keeps its one step');
inst.render(props('A'));
ok(ov() && ov().history().length === 2, 'and page A keeps its undo+redo pair (1 applied, 1 undone)');
ok(ov() && ov().canRedo, 'A\'s undone step is still redoable');

console.log(`${pass}/${pass + fails.length} passed`);
if (fails.length) { fails.forEach((f) => console.log('FAIL: ' + f)); process.exit(1); }
