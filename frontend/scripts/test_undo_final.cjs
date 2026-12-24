#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_undo_final.cjs -- T2574: a step with no Redo (an AI proposal taken
// back) whose Undo FAILED stays on the undo stack, in its place, to be tried again. Runs
// the real undoStore. Run: node frontend/scripts/test_undo_final.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const said = [];
let pass = 0, fail = 0;
const ok = (name, cond, d) => { cond ? pass++ : fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };
const { undoStore } = loadModule(path.join(__dirname, '..', 'src/state/undoStore.js'), { inject: {
  useEffect: () => {}, useState: () => [0, () => {}], showToast: (m) => said.push(m),
  patchBrRecord: async () => {}, bulkPatchBrRows: async () => {}, invalidateRecord: () => {}, notifyRowsStale: () => {},
  getPagePath: () => '',
} });
const labels = () => undoStore.history().map(h => h.dir + ':' + h.label).join();

(async () => {
  let block = 'No network'; const ran = [];
  undoStore.recordAction({ label: 'first', undo: async () => { ran.push('first'); }, redo: async () => {} });
  undoStore.recordAction({ label: 'AI', final: true, undo: async () => {
    ran.push('AI'); if (block) throw Object.assign(new Error('x'), { undoMessage: block }); } });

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

  undoStore.recordAction({ label: 'note', final: true, undo: async () => { throw Object.assign(new Error('n'), { undoMessage: 'n', undoDone: true }); } });
  await undoStore.undo();
  ok('taken back with a note: does not stay', labels() === 'undo:first', labels());

  undoStore.recordAction({ label: 'plain', undo: async () => { throw new Error('y'); }, redo: async () => {} });
  await undoStore.undo();
  ok('CONTROL an ordinary step goes to Redo as before', labels() === 'undo:first,redo:plain', labels());
  console.log(fail ? `\nFAILED ${fail}` : '\nall passed');
  process.exit(fail ? 1 : 0);
})();
