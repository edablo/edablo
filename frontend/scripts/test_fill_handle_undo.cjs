#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_fill_handle_undo.cjs -- T2587.
 * A click opens a cell editor; grabbing the fill handle must close it, or the
 * editor keeps the focus and Ctrl+Z after the fill never reaches the undo store.
 * The handle stops its mousedown, so only a capture listener can hear it: the
 * fake document below delivers events the same way.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const R = require('./gate_report.cjs').makeReport();

const { listenOutsideCellEditor } = loadModule(path.join(SRC, 'components/table/cellEditorClose.js'));

const live = [];
const doc = {
  addEventListener: (type, fn, capture = false) => live.push({ type, fn, capture }),
  removeEventListener: (type, fn, capture = false) => {
    const i = live.findIndex(l => l.type === type && l.fn === fn && l.capture === capture);
    if (i >= 0) live.splice(i, 1);
  },
};
let finished = 0;
// `inside` = the attributes of the target and its ancestors; `stops` = the target stops propagation
const press = (inside, stops = false) => {
  finished = 0;
  const e = { target: { closest: sel => (inside.includes(sel.slice(1, -1)) ? {} : null) } };
  live.filter(l => l.capture).forEach(l => l.fn(e));
  if (!stops) live.filter(l => !l.capture).forEach(l => l.fn(e));
  return finished;
};
const off = listenOutsideCellEditor(doc, () => { finished++; });

R.ok('a press elsewhere closes the editor, once', press([]) === 1);
R.ok('a press inside the editor keeps it', press(['data-cell-editor']) === 0);
R.ok('a press inside a portal keeps it', press(['data-portal']) === 0);
R.ok('grabbing the fill handle closes it, once', press(['data-fill-handle'], true) === 1);
R.ok('...also for a table that stands inside a portal', press(['data-fill-handle', 'data-portal'], true) === 1);
off();
R.ok('nothing is left listening', live.length === 0);

const helpers = fs.readFileSync(path.join(SRC, 'components/table/tableHelpers.jsx'), 'utf8');
R.ok('the handle still carries the mark the listener looks for', /data-fill-handle="true"/.test(helpers));
const hook = fs.readFileSync(path.join(SRC, 'hooks/useTableEditing.js'), 'utf8');
R.ok('the table editing hook uses it', /return listenOutsideCellEditor\(document,/.test(hook));

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
