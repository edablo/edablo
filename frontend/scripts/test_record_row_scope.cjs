#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_record_row_scope.cjs (T701) -- a save that outlives its record never paints
 * the next one. The checklist saves its pending change while it unmounts, and in a
 * list + record view that is AFTER the next record is on screen: the PATCH went to
 * the right row, but the list appeared on the next record and its next tick stored it.
 * Runs the REAL commitField and noteKioskFieldFailure cut from RecordLayoutEngine.jsx
 * and the REAL utils/recordRowScope.js.  Exit 0 = all pass.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const J = JSON.stringify;
const { isRowOf, rowSetter } = loadModule(path.join(SRC, 'utils/recordRowScope.js'));

const eng = fs.readFileSync(path.join(SRC, 'widgets/recordWidgets/RecordLayoutEngine.jsx'), 'utf8');
const cut = (from, to) => { const a = eng.indexOf(from), b = eng.indexOf(to, a); if (a < 0 || b < 0) throw new Error('anchor gone: ' + from); return eng.slice(a, b); };
const code = cut('function noteKioskFieldFailure', '// Link fields: the picker emits') + cut('const patchShape', 'const RecordLayoutEngine')
  + cut('const commitField = useCallback(', '  useImperativeHandle(ref');

// `state` is the record on screen, `recordRef` its mirror (one effect behind, as in React).
function surface({ rowId, state, mirror, refuse }) {
  const s = { state, patches: [], undo: [], marks: [], fieldErrors: [], toasts: [], recordRef: { current: mirror } };
  const env = {
    useCallback: f => f, isRowOf, rowSetter, recordRef: s.recordRef, dispRowId: rowId, tableId: 5, pageId: 'p', widgetId: 'w',
    setRecord: f => { s.state = f(s.state); }, clearFieldError: () => {}, setFieldError: (t, m) => s.fieldErrors.push([t, m]),
    markOwnPatch: t => s.marks.push(...t), schemaMapRef: { current: { f1: { title: 'Steps', uidt: 'LongText' }, f2: { title: 'Items', uidt: 'Links' } } },
    holdWhile: p => p, patchBrRecord: async (t, id, body) => { s.patches.push([id, body]); if (refuse) { refuse(s); throw new Error('no right'); } },
    invalidateRecord: () => {}, refreshVerdicts: () => {}, getBrRecord: () => {}, rowIsShown: () => () => true, setSecRules: () => {},
    undoStore: { record: items => s.undo.push(items[0]) }, isDefiniteWriteFailure: () => true, recordWriteFailure: () => {},
    showToast: m => s.toasts.push(m), t: (k, o) => k + (o ? ' ' + o.reason : ''),
  };
  s.commit = new Function(...Object.keys(env), code + '\nreturn commitField;')(...Object.values(env));
  return s;
}
const A = { id: 1, Steps: 'list A' }, B = { id: 2, Steps: 'list B' };

(async () => {
  ok('a row is recognised by id, number or text', isRowOf({ id: 7 }, '7') && isRowOf({ Id: 7 }, 7) && !isRowOf({ id: 7 }, 8) && !isRowOf(null, 7));
  {
    const s = surface({ rowId: 1, state: A, mirror: A });
    await s.commit('Steps', 'list A2');
    ok('an ordinary edit: painted, marked, saved, one undo step', s.state.Steps === 'list A2' && s.marks.length === 1 && J(s.patches) === '[[1,{"Steps":"list A2"}]]' && s.undo[0].oldVal === 'list A', J(s));
  }
  {
    // The unmount save: React already holds record B, the mirror still says A.
    const s = surface({ rowId: 1, state: B, mirror: A });
    await s.commit('Steps', 'list A2');
    ok('a save on leaving goes to its own row', J(s.patches) === '[[1,{"Steps":"list A2"}]]', J(s.patches));
    ok('...and the record now on screen keeps its own list', s.state === B, J(s.state));
    ok('...and undo returns to the old list of ITS row', s.undo.length === 1 && s.undo[0].rowId === 1 && s.undo[0].oldVal === 'list A', J(s.undo));
  }
  {
    // Later still: the mirror has moved on too (an upload that ends after the switch).
    const s = surface({ rowId: 1, state: B, mirror: B });
    await s.commit('Steps', 'list A2');
    ok('a late save paints and marks nothing on the next record', s.state === B && s.marks.length === 0 && s.patches[0][0] === 1, J(s));
    ok("...and records no undo step that would write the next record's value here", s.undo.length === 0, J(s.undo));
  }
  {
    const s = surface({ rowId: 1, state: A, mirror: A, refuse: (x) => { x.state = B; x.recordRef.current = B; } });
    await s.commit('Steps', 'list A2');
    ok('a refusal that answers after the switch does not roll back the next record', s.state === B && s.fieldErrors.length === 0, J(s));
    ok('...and is still said out loud', s.toasts.length === 1 && s.toasts[0].includes('Steps'), J(s.toasts));
  }
  {
    const s = surface({ rowId: 1, state: A, mirror: A, refuse: () => {} });
    const said = await s.commit('Steps', 'list A2');
    ok('commitField hands the reason of a refusal to its caller (Stages shows it, T2543)', said === 'no right', said);
    ok('a refusal on the same record: value back, mark on the field, no toast', s.state.Steps === 'list A' && s.fieldErrors.length === 1 && s.toasts.length === 0, J(s));
  }
  {
    const s = surface({ rowId: 1, state: { id: 1, Items: [{ id: 3, label: 'x' }] }, mirror: { id: 1, Items: [{ id: 3, label: 'x' }] } });
    await s.commit('Items', [{ id: 4, label: 'y' }]);
    ok('links: plain ids to the server and to undo, labels on screen', J(s.patches[0][1]) === '{"Items":[4]}' && J(s.undo[0].oldVal) === '[3]' && s.state.Items[0].label === 'y', J(s));
  }
  const sync = fs.readFileSync(path.join(SRC, 'hooks/useRecordLiveSync.js'), 'utf8');
  ok('live sync drops an answer for a record that is no longer shown (both reads)', (sync.match(/shownRef\.current [!=]== rowId/g) || []).length === 2);
  console.log(`\n${R.pass} passed, ${R.fail} failed`);
  process.exit(R.fail ? 1 : 0);
})();
