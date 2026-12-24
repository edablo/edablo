// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_exact_values.cjs -- T2579: the change of ONE record, every type of
// field: is the write recognised, does Undo see a later edit, is a value that moved before
// Apply noticed. The cells are those of the real record route with exact=1 (row_exact.py).
// Run: node frontend/scripts/test_exact_values.cjs
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let fail = 0;
const check = (name, cond, d) => { if (!cond) fail++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (cond ? '' : ' -- ' + JSON.stringify(d))); };

let rec, asked = [];
const getBrRecord = async (...a) => { asked.push(a); return rec; };
const P = loadModule(path.join(SRC, 'state/proposalProbe.js'), { inject: { getBrRecord, apiGet: async () => ({}), listComments: async () => ({ items: [] }),
  getProposalUndoPlan: async () => ({}), fieldMetaChangedSince: async () => null, tableAccessChangedSince: async () => null } });
const F = loadModule(path.join(SRC, 'components/assistant/freshBefore.js'), { inject: { writeShape: P.writeShape, sameWritten: P.sameWritten } });

// type: [sent, the cell after the write, a cell somebody else wrote, the server's before, the cell before]
const T = {
  'single select by name': ['Done', { id: 8, value: 'Done' }, { id: 9, value: 'Hold' }, 7, { id: 7, value: 'Open' }],
  'single select by id': [8, { id: 8, value: 'Done' }, { id: 9, value: 'Hold' }, 7, { id: 7, value: 'Open' }],
  'multi-select by names': [['B', 'A'], [{ id: 1, value: 'A' }, { id: 2, value: 'B' }], [{ id: 1, value: 'A' }, { id: 4, value: 'D' }], [1, 3], [{ id: 1, value: 'A' }, { id: 3, value: 'C' }]],
  'multi-select by ids': [[2], [{ id: 2, value: 'B' }], [{ id: 3, value: 'C' }], [1], [{ id: 1, value: 'A' }]],
  link: [[3], [{ id: 3, value: 'x' }], [{ id: 4, value: 'x' }], [1, 2], [{ id: 1, value: 'x' }, { id: 2, value: 'x' }]],
  people: [[{ id: 7 }], [{ id: 7, name: 'Cy' }], [{ id: 8, name: 'Bo' }], [{ id: 33 }], [{ id: 33, name: 'Ann' }]],
  decimal: [3, '3.00', '3.01', '12.50', '12.50'],
  'decimal as text': ['3', 3, 4, 12.5, '12.50'],
  'date with time': ['2027-01-01T08:00', '2027-01-01T08:00:00+00:00', '2027-01-01T09:00:00+00:00', '2026-12-24T10:30:00+00:00', '2026-12-24T10:30:00+00:00'],
  date: ['2027-01-01', '2027-01-01', '2027-01-02', '2026-12-24', '2026-12-24'],
  duration: ['1:30', 5400, 5460, 60, 60],
  checkbox: [true, true, false, false, false],
  text: ['007', '007', '7', 'a', 'a'],
  files: [[{ name: 'h1.pdf', visible_name: 'a.pdf' }], [{ name: 'h1.pdf', visible_name: 'a.pdf', size: 3 }], [{ name: 'h1.pdf', visible_name: 'b.pdf' }], [], []],
};
(async () => {
  for (const [name, [sent, after, other, before, cellBefore]] of Object.entries(T)) {
    const op = { kind: 'row.update', target: { tableId: 9, rowId: 1, before: { X: before } }, payload: { X: sent } };
    const inv = { kind: 'row.patch', tableId: 9, rowId: 1, restore: { X: before }, applied: { X: sent } };
    rec = { X: after };
    check(`${name}: a write whose answer was lost is recognised`, await P.rowHolds(op) === true);
    check(`${name}: Undo may run`, await P.checkInverse(inv) === null, String(await P.checkInverse(inv)));
    rec = { X: other };
    // A checkbox has two values: the third one is the earlier one, which Undo may write again.
    check(`${name}: a later edit stops Undo`, name === 'checkbox' || (await P.checkInverse(inv))?.status === 409);
    let f = await F.withFreshBefore({ proposal: { ops: [op] } }, getBrRecord);
    check(`${name}: a value that moved before Apply is named`, f.moved.join() === 'X' || JSON.stringify(other) === JSON.stringify(cellBefore), f.moved);
    rec = { X: cellBefore };
    f = await F.withFreshBefore({ proposal: { ops: [op] } }, getBrRecord);
    check(`${name}: an untouched one is not`, f.moved.length === 0, f.moved);
    check(`${name}: Undo that landed already may be repeated`, await P.checkInverse(inv) === null);
  }
  check('every one of these reads asks for the exact values', asked.length > 0 && asked.every(a => a[4]?.exact === true), asked[0]);
  // The Undo of a created record: a changed option is an edit.
  rec = { id: 5, Tags: [{ id: 1, value: 'A' }], S: { id: 7, value: 'Open' } };
  const applied = await P.createdRowSnapshot(9, 5);
  check('a created record, untouched', await P.createdRowTouched({ tableId: 9, rowId: 5, applied }) === null, applied);
  rec = { ...rec, Tags: [{ id: 3, value: 'C' }] };
  check('its tags changed: it is kept', /edited/.test(await P.createdRowTouched({ tableId: 9, rowId: 5, applied }) || ''));
  process.exit(fail ? 1 : 0);
})();
