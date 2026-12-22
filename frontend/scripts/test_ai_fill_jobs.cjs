#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1963 -- the store behind the AI fill "running / failed" cue: SSE events,
 * the reload snapshot, column spelling, and that nothing sticks after a job.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');

let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};

const marked = [];
let snapshot = { rows: {} };
const box = loadModule(path.join(__dirname, '..', 'src', 'state', 'aiFillJobs.js'), {
  inject: {
    getAiFillJobs: () => Promise.resolve(snapshot),
    markAi: (t, r, cols) => marked.push([String(t), String(r), cols]),
  },
});
ok('the module loaded at all', !box.__error, box.__error || '');
const { applyAiFillEvent, aiFillCellState, ensureLoaded, markRunning, markFailed, clearRunning, subscribe, _reset } = box;

let emits = 0;
subscribe(() => { emits += 1; });

// ── SSE lifecycle ───────────────────────────────────────────────────────────
applyAiFillEvent({ table: '861', row: 7, state: 'running', fields: ['field_1', 'field_2'] });
ok('running event -> cell is running', aiFillCellState(861, 7, 'field_1')?.running === true, '');
ok('numeric column spelling reads the same cell', aiFillCellState('861', '7', 1)?.running === true, '');
ok('another row is untouched', aiFillCellState(861, 8, 'field_1') === null, '');
ok('a subscriber was told', emits > 0, emits);

applyAiFillEvent({ table: '861', row: 7, state: 'done', fields: ['field_1', 'field_2'], written: ['field_1'] });
ok('done event -> cell no longer running', aiFillCellState(861, 7, 'field_1') === null, '');
ok('done event -> written fields get the AI mark', marked.length === 1 && marked[0][2][0] === 'field_1', JSON.stringify(marked));

applyAiFillEvent({ table: '861', row: 7, state: 'running', fields: ['field_2'] });
applyAiFillEvent({ table: '861', row: 7, state: 'failed', fields: ['field_2'], error: 'attachment field is empty' });
ok('failed event -> reason is kept', aiFillCellState(861, 7, 'field_2')?.error === 'attachment field is empty',
   JSON.stringify(aiFillCellState(861, 7, 'field_2')));
applyAiFillEvent({ table: '861', row: 7, state: 'running', fields: ['field_2'] });
ok('a new start clears the old failure', aiFillCellState(861, 7, 'field_2')?.running === true, '');
applyAiFillEvent({ table: '861', row: 7, state: 'done', fields: ['field_2'] });

// ── optimistic helpers (the Recompute button) ───────────────────────────────
markRunning(861, 9, ['field_3']);
ok('markRunning shows at once', aiFillCellState(861, 9, 'field_3')?.running === true, '');
clearRunning(861, 9, ['field_3']);
ok('clearRunning (user declined the overwrite) leaves nothing', aiFillCellState(861, 9, 'field_3') === null, '');
markFailed(861, 9, ['field_3'], 'AI not configured');
ok('markFailed carries the server message', aiFillCellState(861, 9, 'field_3')?.error === 'AI not configured', '');

// ── junk in, nothing out ────────────────────────────────────────────────────
for (const junk of [null, {}, { table: '861' }, { row: 1 }]) applyAiFillEvent(junk);
ok('junk events do not throw or invent state', aiFillCellState(0, 0, 'x') === null, '');

// ── reload snapshot ─────────────────────────────────────────────────────────
_reset();
snapshot = { rows: { 12: { running: ['field_5'] }, 13: { failed: { fields: ['field_6'], error: 'boom' } } } };
ensureLoaded(900);
setTimeout(() => {
  ok('snapshot: a job running before the reload shows as running', aiFillCellState(900, 12, 'field_5')?.running === true, '');
  ok('snapshot: a recent failure shows with its reason', aiFillCellState(900, 13, 'field_6')?.error === 'boom', '');
  _reset();   // also clears the poll timer so node can exit
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
}, 20);
