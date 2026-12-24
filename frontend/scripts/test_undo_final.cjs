#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_undo_final.cjs -- T2574: a step with no Redo (an AI proposal taken
// back) whose Undo FAILED stays on the undo stack, in its place, to be tried again. Runs
// the real undoStore. Run: node frontend/scripts/test_undo_final.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const said = [], buttons = [];
let pass = 0, fail = 0;
const ok = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const { undoStore } = loadModule(path.join(__dirname, '..', 'src/state/undoStore.js'), { inject: {
  useEffect: () => {}, useState: () => [0, () => {}], showToast: (m, _type, action) => { said.push(m); buttons.push(action); },
  patchBrRecord: async () => {}, bulkPatchBrRows: async () => {}, invalidateRecord: () => {}, notifyRowsStale: () => {},
  getPagePath: () => '',
} });
const labels = () => undoStore.history().map(h => h.dir + ':' + h.label).join();

(async () => {
  let block = 'No network'; const ran = [];
  undoStore.recordAction({ label: 'first', undo: async () => { ran.push('first'); }, redo: async () => {} });
  undoStore.recordAction({ label: 'AI', final: true, undo: async () => {
    ran.push('AI'); if (block) throw Object.assign(new Error('x'), { undoMessage: block, undoRetry: true }); } });

  await undoStore.undo();
  ok('a failed Undo is still there, no Redo is offered', labels() === 'undo:first,undo:AI' && !undoStore.canRedo(), labels());
  ok('...and says why', said.join() === 'No network', said);
  await undoStore.jumpTo(0);
  ok('a jump over it stops there: tried once, nothing older is undone', ran.join() === 'AI,AI' && labels() === 'undo:first,undo:AI', [ran, labels()]);

  const p = undoStore.undo();
  undoStore.recordAction({ label: 'newer', undo: async () => {}, redo: async () => {} });
  await p;
  ok('an edit made while it ran stays above it', labels() === 'undo:first,undo:AI,undo:newer', labels());
  await undoStore.undo();
  block = null;
  await undoStore.undo();
  ok('tried again when the way is free: gone, and it has no Redo', labels() === 'undo:first,redo:newer', labels());

  // T2576: refused for good (edited since, a later proposal builds on it)
  const link = { label: 'Open proposal', to: '/ai-proposals/p1', design: true };
  undoStore.recordAction({ label: 'refused', final: true, undo: async () => { throw Object.assign(new Error('r'), { undoMessage: 'edited since', undoAction: link }); } });
  await undoStore.undo();
  ok('refused for good: the step moves away, the older one is next, no Redo', labels() === 'undo:first', labels());
  ok('...the reason is said, with the button to the proposal', said.at(-1) === 'edited since' && buttons.at(-1) === link, [said.at(-1), buttons.at(-1)]);
  undoStore.recordAction({ label: 'refused', final: true, undo: async () => { throw new Error('r'); } });
  const before = ran.length;
  await undoStore.jumpTo(0);
  ok('a jump stops at a refused step, nothing older is undone', labels() === 'undo:first' && ran.length === before, [labels(), ran]);

  undoStore.recordAction({ label: 'note', final: true, undo: async () => { throw Object.assign(new Error('n'), { undoMessage: 'n', undoDone: true }); } });
  await undoStore.undo();
  ok('taken back with a note: does not stay', labels() === 'undo:first', labels());

  undoStore.recordAction({ label: 'plain', undo: async () => { throw new Error('y'); }, redo: async () => {} });
  await undoStore.undo();
  ok('CONTROL an ordinary step goes to Redo as before', labels() === 'undo:first,redo:plain', labels());
  console.log(fail ? `\nFAILED ${fail}` : '\nall passed');
  process.exit(fail ? 1 : 0);
})();
