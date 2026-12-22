#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_prod_tree_model.cjs -- T2243 guard for widgets/ProdTree/prodTreeModel.js.
 * Loads the REAL source (import-free module) and runs it on a BOM-shaped fixture:
 * a machine with a welded frame (parts cut, frame welded / milled / drilled / painted),
 * a purchased drive and a loose part. */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/ProdTree/prodTreeModel.js'), 'utf8');
const M = new Function(src.replace(/export (function|const)/g, '$1') + NL
  + 'return { PT_DEFAULT_ORDER_STATES, orderStateMap, orderStateOf, orderWords, orderParts, PT_PERSON_WORD_KEYS, ' + NL
  + '  PT_DEFAULT_OPERATIONS, detectOperations, operationStages, cellPresent, cellName, cellDone, ptNodeId, isOrderOperation, orderFieldsByName, buildProdTree, openToDepth, operationRows, waitsFor, rowBlockers, nodeBlockers, assemblyLabel, firstAttachment, ' + NL
  + '  elementStep, doneTooEarly, workList, orderNoFieldByName, PT_COUNTERS, counterList, operationCounts, groupsWithOp, operationIcon, markerOf, PT_FALLBACK_ICON, orderGate, groupRowText, simpleRowsOf, PT_GROUP_TEXT, ' + NL
  + '  PT_PERSON_PREFIX, personFieldByName, linkIds, personMatches, PT_STATUS_TABS, statusTabOf, itemState, statusMatches, statusCounts, nodePasses, groupsWhere };')();
let pass = 0, fail = 0; const J = x => JSON.stringify(x);
function eq(label, got, exp) { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp))); }

// --- schema detection + the agreed order -----------------------------------
const NAMES = ['Part order', 'Material order', 'Laser cutting', 'Bending', 'Cut to size', 'Welding',
  'Drilling and tapping', 'Turning', 'Milling', 'Galvanizing', '3D printing', 'Painting', 'Assembly'];   // BOM COLUMN order
const fields = [{ id: 'field_1', title: 'ID' }];
NAMES.forEach((n, i) => { fields.push({ id: 'field_' + (10 + i * 2), title: n }); fields.push({ id: 'field_' + (11 + i * 2), title: n + ' status' }); });
fields.push({ id: 'field_90', title: 'Lakier' }, { id: 'field_91', title: 'Lakier Status' }, { id: 'field_92', title: 'Uwagi' });
const det = M.detectOperations(fields);
eq('13 known operations + 1 unknown pair detected', det.length, 14);
const order = det.map(o => o.label);
eq('Milling comes BEFORE Drilling and tapping (not the column order)', order.indexOf('Milling') < order.indexOf('Drilling and tapping'), true);
eq('the unknown pair goes last', order[13], 'Lakier');
eq('status field paired by title', det.find(o => o.label === 'Welding').statusFieldId, 'field_21');
const stages = M.operationStages(det);
eq('the two orders share a stage', stages[0] === stages[1], true);
eq('laser cutting and bending share a stage', stages[2] === stages[3], true);
eq('welding is its own stage, after cutting to size', stages[order.indexOf('Welding')] > stages[order.indexOf('Cut to size')], true);

// --- cells -------------------------------------------------------------------
eq('empty link list is absent', M.cellPresent([]), false);
eq('link chip is present', M.cellPresent([{ id: 1, value: 'Northwind' }]), true);
eq('select option reads by name', M.cellDone({ id: 5, value: 'Gotowe' }, 'gotowe'), true);
eq('another status is not done', M.cellDone({ id: 6, value: 'W toku' }, 'Gotowe'), false);
eq('blank doneValue: any status counts', M.cellDone('x', ''), true);
eq('no status is never done', M.cellDone(null, ''), false);

// --- fixture -------------------------------------------------------------------
// 1 Machine (ZL): Assembly
//   2 Frame (ZL): Welding -> Milling -> Wiercenie -> Painting     [welded: done]
//     3,4,5 profiles (CZ): Material order -> Cut to size    [all done]
//     6 plate (CZ): Material order -> Laser cutting            [done]
//   7 Drive (ZL): Assembly
//     8 motor (CZ): Part order                                 [not ordered-done]
//     9 gear (CZ): Part order                                  [done]
//   10 cover (CZ, directly on the machine): 3D printing
// 11 loose bolt (CZ, no parent): Part order
const OPS = det.map((o, i) => ({ key: o.label, stage: stages[i], order: M.isOrderOperation(o), present: r => !!(r.ops && r.ops[o.label] !== undefined), done: r => !!(r.ops && r.ops[o.label]) }));
const rows = [
  { id: 1, t: 'ZL', n: 'Machine', ops: { 'Assembly': 0 } },
  { id: 2, t: 'ZL', n: 'Frame', p: [1], ops: { 'Welding': 1, 'Milling': 0, 'Drilling and tapping': 0, 'Painting': 0 } },
  { id: 3, t: 'CZ', p: [2], ops: { 'Material order': 1, 'Cut to size': 1 } },
  { id: 4, t: 'CZ', p: [2], ops: { 'Material order': 1, 'Cut to size': 1 } },
  { id: 5, t: 'CZ', p: [2], ops: { 'Material order': 1, 'Cut to size': 1 } },
  { id: 6, t: 'CZ', p: [2], ops: { 'Material order': 1, 'Laser cutting': 1 } },
  { id: 7, t: 'ZL', n: 'Drive', p: [1], ops: { 'Assembly': 0 } },
  { id: 8, t: 'CZ', p: [7], ops: { 'Part order': 0 } },
  { id: 9, t: 'CZ', p: [7], ops: { 'Part order': 1 } },
  { id: 10, t: 'CZ', p: [1], ops: { '3D printing': 0 } },
  { id: 11, t: 'CZ', ops: { 'Part order': 0 } },
];
const opt = { idOf: r => r.id, parentsOf: r => r.p || [], isAssembly: r => r.t === 'ZL', labelOf: r => r.n || '#' + r.id, ops: OPS };
const T = M.buildProdTree(rows, opt);
const N = (g, op) => T.nodes.get(M.ptNodeId(g, op));
const cnt = n => n ? n.done + '/' + n.total : null;

eq('roots: the machine, then the loose group', T.roots, ['1', '']);
eq('machine has two sub-assemblies', T.groups.get('1').children, ['2', '7']);
eq('parts are not groups', T.groups.has('3'), false);
eq('frame group counts itself + 4 parts', T.groups.get('2').members, 5);
eq('frame nodes in the agreed order', T.groups.get('2').nodes.map(x => x.split('|')[1]),
  ['Material order', 'Laser cutting', 'Cut to size', 'Welding', 'Milling', 'Drilling and tapping', 'Painting']);
eq('operations nobody carries make no node (no Turning on the frame)', N('2', 'Turning') === undefined, true);
eq('aggregated count: material ordered 4/4', cnt(N('2', 'Material order')), '4/4');
eq('aggregated count: cut to size 3/3', cnt(N('2', 'Cut to size')), '3/3');
eq('aggregated count: drive parts ordered 1/2', cnt(N('7', 'Part order')), '1/2');
eq('a node knows WHICH rows are done (the list behind the count)', [N('7', 'Part order').rowIds, N('7', 'Part order').doneIds], [['8', '9'], ['9']]);

// edges
const has = (a, b) => T.edges.some(e => e[0] === a && e[1] === b);
eq('inside a row: material order -> cutting', has('2|Material order', '2|Cut to size'), true);
eq('no false edge between two kinds of cutting', has('2|Laser cutting', '2|Cut to size') || has('2|Cut to size', '2|Laser cutting'), false);
eq('part -> assembly: cutting feeds welding', [has('2|Cut to size', '2|Welding'), has('2|Laser cutting', '2|Welding')], [true, true]);
eq('welding -> milling -> drilling -> painting', [has('2|Welding', '2|Milling'), has('2|Milling', '2|Drilling and tapping'), has('2|Drilling and tapping', '2|Painting')], [true, true, true]);
eq('MERGE: the frame\'s last node feeds the machine\'s assembly', has('2|Painting', '1|Assembly'), true);
eq('MERGE: only the sink crosses (not welding)', has('2|Welding', '1|Assembly'), false);
eq('MERGE: the drive feeds the machine', has('7|Assembly', '1|Assembly'), true);
eq('a part directly on the machine feeds its assembly', has('1|3D printing', '1|Assembly'), true);
eq('machine assembly waits for all three', N('1', 'Assembly').preds.slice().sort(), ['1|3D printing', '2|Painting', '7|Assembly']);
eq('the graph is acyclic (every edge goes forward in a topological order)', (() => {
  const indeg = new Map([...T.nodes.keys()].map(k => [k, 0])); T.edges.forEach(e => indeg.set(e[1], indeg.get(e[1]) + 1));
  const q = [...indeg].filter(x => x[1] === 0).map(x => x[0]); let seen = 0;
  while (q.length) { const a = q.pop(); seen++; for (const b of T.nodes.get(a).succs) { indeg.set(b, indeg.get(b) - 1); if (indeg.get(b) === 0) q.push(b); } }
  return seen === T.nodes.size;
})(), true);

// statuses
eq('done: welding', N('2', 'Welding').status, 'done');
eq('BOTTLENECK: milling (welding done, 0 milled)', N('2', 'Milling').status, 'ready');
eq('waiting: drilling (milling not done)', N('2', 'Drilling and tapping').status, 'waiting');
eq('waiting: painting', N('2', 'Painting').status, 'waiting');
eq('round 7: drive parts 1/2 is an ORDER node -- in progress, never "can start"', [N('7', 'Part order').status, N('7', 'Part order').order, N('7', 'Part order').startIds], ['progress', true, []]);
eq('waiting: drive assembly (parts not all in)', N('7', 'Assembly').status, 'waiting');
eq('ready: an operation with nothing before it and nothing done (3D print)', N('1', '3D printing').status, 'ready');
eq('an order nobody placed yet is plain "waiting" -- no mark (round 7)', N('', 'Part order').status, 'waiting');
eq('summary: orders are not among what can start', T.summary, { nodes: 12, done: 4, ready: 2 });
eq('roll-up of the machine: nodes below, steps that can start, sub-assemblies', [T.groups.get('1').roll.nodes, T.groups.get('1').roll.ready, T.groups.get('1').roll.groups], [11, 2, 2]);
eq('roll-up counts PARTS (distinct rows): frame + cover can start work; the motor to order does not count', [T.groups.get('1').roll.parts, T.groups.get('2').roll.parts, T.groups.get('7').roll.parts], [2, 1, 0]);
eq('orders are told by name when the setup says nothing', [M.isOrderOperation({ label: 'Material order' }), M.isOrderOperation({ label: 'Welding' }), M.isOrderOperation({}, 'Part order')], [true, false, true]);
eq('...and the setup\'s own answer wins', [M.isOrderOperation({ label: 'Material order', order: false }), M.isOrderOperation({ label: 'Welding', order: true })], [false, true]);
eq('detected operations carry the flag', det.filter(o => o.order).map(o => o.label), ['Part order', 'Material order']);

// --- round 2: the simple view (one row per operation) ---------------------------
const R = M.operationRows(T, det.map(o => o.label));
eq('operation rows follow the operation list, empty ones left out', R.map(r => r.op),
  ['Part order', 'Material order', 'Laser cutting', 'Cut to size', 'Welding', 'Milling', 'Drilling and tapping', '3D printing', 'Painting', 'Assembly']);
const row = op => R.find(r => r.op === op);
eq('an operation is summed over assemblies (orders: drive 1/2 + loose 0/1)', [row('Part order').done, row('Part order').total], [1, 3]);
eq('assembly: 0 of 2 (machine + drive)', [row('Assembly').done, row('Assembly').total, row('Assembly').status], [0, 2, 'waiting']);
eq('milling is the bottleneck row', [row('Milling').status, row('Milling').ready], ['ready', 1]);
eq('a finished operation reads done', row('Welding').status, 'done');
eq('an order row is never "ready" (drive 1/2, loose 0/1 -> in progress)', row('Part order').status, 'progress');
eq('nodes behind a row: in progress before waiting', row('Part order').nodes, ['7|Part order', '|Part order']);
eq('an operation row knows it is an order', [row('Part order').order, row('Milling').order], [true, false]);
eq('totals of the rows equal the totals of the nodes', R.reduce((a, r) => a + r.total, 0), [...T.nodes.values()].reduce((a, n) => a + n.total, 0));
eq('what drilling waits for: milling on the same frame', M.waitsFor(T, '2|Drilling and tapping'), [{ id: '2|Milling', op: 'Milling', group: '2' }]);
eq('what the machine waits for: three unfinished feeders', M.waitsFor(T, '1|Assembly').map(w => w.id).sort(), ['1|3D printing', '2|Painting', '7|Assembly']);
eq('a ready node waits for nothing', M.waitsFor(T, '2|Milling'), []);
eq('a done node waits for nothing', M.waitsFor(T, '2|Welding'), []);

// finishing milling moves the bottleneck one step on
rows[1].ops['Milling'] = 1;
const T2 = M.buildProdTree(rows, opt);
eq('after milling: drilling is the bottleneck', [T2.nodes.get('2|Milling').status, T2.nodes.get('2|Drilling and tapping').status], ['done', 'ready']);

// an assembly with NO operation of its own is skipped by the merge
const rows3 = [
  { id: 1, t: 'ZL', ops: { 'Assembly': 0 } }, { id: 2, t: 'ZL', p: [1], ops: {} },
  { id: 3, t: 'ZL', p: [2], ops: { 'Welding': 1 } }, { id: 4, t: 'CZ', p: [2], ops: { 'Part order': 1 } },
];
const T3 = M.buildProdTree(rows3, opt);
eq('merge skips an assembly without operations', [T3.edges.some(e => e[0] === '3|Welding' && e[1] === '1|Assembly'), T3.edges.some(e => e[0] === '2|Part order' && e[1] === '1|Assembly')], [true, true]);
eq('top assembly is the bottleneck once everything below is done', T3.nodes.get('1|Assembly').status, 'ready');

// no type field: a row with children is an assembly; a parent loop does not hang
const T4 = M.buildProdTree([{ id: 1, ops: { 'Assembly': 0 } }, { id: 2, p: [1], ops: { 'Part order': 1 } }, { id: 8, p: [9], ops: { 'Welding': 0 } }, { id: 9, p: [8], ops: { 'Welding': 0 } }],
  { ...opt, isAssembly: null });
eq('children decide who is an assembly', [T4.groups.has('1'), T4.groups.has('2')], [true, false]);
eq('a parent loop still yields a finite tree', T4.nodes.size > 0, true);

// a parent WITHOUT the assembly type is still a group (untyped parents exist on the real BOM)
const T5 = M.buildProdTree([{ id: 1, t: 'ZL', ops: { 'Assembly': 0 } }, { id: 2, p: [1], ops: { 'Assembly': 0 } }, { id: 3, t: 'CZ', p: [2], ops: { 'Part order': 1 } }, { id: 4, t: 'ZL', p: [1], ops: { 'Part order': 0 } }], opt);
eq('an untyped row with children is its own group', [T5.groups.has('2'), cnt(T5.nodes.get('2|Part order')), T5.nodes.get('2|Assembly').status], [true, '1/1', 'ready']);
eq('a typed assembly without children is still a group', T5.groups.has('4'), true);
eq('openToDepth(1) opens the top assembly only', [...M.openToDepth(T, 1)], ['1']);
eq('openToDepth(0) opens nothing', [...M.openToDepth(T, 0)], []);
// --- round 3: the name of an assembly, and its picture ------------------------------
eq('number + part name', M.assemblyLabel('1.3.1', 'HEB', 'B02-02.01.00.100'), '1.3.1 · HEB');
eq('no part name -> the drawing number stands in', M.assemblyLabel('1.4', '', 'B02-04.00.00.000'), '1.4 · B02-04.00.00.000');
eq('a blank-looking part name counts as empty', M.assemblyLabel('1.5', '   ', 'B02-05.00.00.000'), '1.5 · B02-05.00.00.000');
eq('nothing to fall back on -> the number alone', M.assemblyLabel('1.5', null, ''), '1.5');
eq('line breaks in a name are flattened', M.assemblyLabel('1.1', 'Profil\nL=40', ''), '1.1 · Profil L=40');
eq('first attachment with a stored name', M.firstAttachment([{ visible_name: 'x' }, { name: 'a.png', is_image: true }]).name, 'a.png');
eq('an empty attachment cell has no picture', [M.firstAttachment([]), M.firstAttachment(null), M.firstAttachment('')], [null, null, null]);
// --- round 6: what ONE ELEMENT waits for (the maintainer's B02 1.4 case) -------------------------
// 20 assembly "1.4": Painting (its own row has painting only)
//   21 "1.4.8"  part: Milling (open) -> Painting
//   22 "1.4.13" part: Drilling and tapping (open) -> Painting
//   23 "1.4.2"  part: Painting only                       -> can start
//   24 "1.4.5"  part: Milling (done) -> Painting       -> can start
//   25 "1.4.9"  part: Milling (open) -> Wiercenie (open) -> Painting   -> the NEAREST one
//   26 "1.4.1"  sub-assembly: Welding (open)              -> feeds the head's first operation
//   27 "1.4.6"  part: Laser cutting (open), nothing after  -> feeds the head too
const rows6 = [
  { id: 20, t: 'ZL', n: '1.4', ops: { 'Painting': 0 } },
  { id: 21, t: 'CZ', p: [20], ops: { 'Milling': 0, 'Painting': 0 } },
  { id: 22, t: 'CZ', p: [20], ops: { 'Drilling and tapping': 0, 'Painting': 0 } },
  { id: 23, t: 'CZ', p: [20], ops: { 'Painting': 0 } },
  { id: 24, t: 'CZ', p: [20], ops: { 'Milling': 1, 'Painting': 0 } },
  { id: 25, t: 'CZ', p: [20], ops: { 'Milling': 0, 'Drilling and tapping': 0, 'Painting': 0 } },
  { id: 26, t: 'ZL', n: '1.4.1', p: [20], ops: { 'Welding': 0 } },
  { id: 27, t: 'CZ', p: [20], ops: { 'Laser cutting': 0 } },
];
const T6 = M.buildProdTree(rows6, opt);
const B = (id, op) => M.rowBlockers(T6, id, op).map(b => b.op + (b.own ? '' : '@' + (b.row || b.group)));
eq('1.4.8 waits for ITS OWN milling', B(21, 'Painting'), ['Milling']);
eq('1.4.13 waits for ITS OWN drilling', B(22, 'Painting'), ['Drilling and tapping']);
eq('a part with painting only can start', B(23, 'Painting'), []);
eq('a part whose milling is done can start', B(24, 'Painting'), []);
eq('two open steps before: the nearest one is named', B(25, 'Painting'), ['Drilling and tapping']);
eq('...and that nearest one waits for the one before it', B(25, 'Drilling and tapping'), ['Milling']);
eq('the first operation of a part waits for nothing', B(21, 'Milling'), []);
eq('the assembly\'s own row: a part below it and the sub-assembly, each named', B(20, 'Painting').sort(), ['Laser cutting@27', 'Welding@26']);
eq('an operation the element does not carry is never named', (() => {
  for (const [id, mine] of T6.rowOps) for (const o of mine) for (const b of M.rowBlockers(T6, id, o.op)) {
    if (b.own && !mine.some(x => x.op === b.op)) return 'row ' + id + ' named ' + b.op;
  }
  return 'ok';
})(), 'ok');
eq('an operation the row does not have asks nothing', B(23, '3D printing'), []);
eq('a done row waits for nothing', M.rowBlockers(T, 2, 'Welding'), []);
const NB = M.nodeBlockers(T6, '20|Painting');
eq('the node: 6 open rows, 2 can start', [NB.open, NB.canStart], [6, 2]);
eq('...and the reasons merged by operation', NB.waits.map(w => w.op + (w.own ? '' : '@' + w.group) + ':' + w.rows.length).sort(),
  ['Laser cutting@20:1', 'Milling:1', 'Welding@26:0', 'Drilling and tapping:2'].sort());
// round 7, correction 3: the three states of an order -- delivered / ordered / not ordered
const OPS8 = OPS.map(o => (o.order ? { ...o, sent: r => !!(r.sent && r.sent[o.key]) } : o));
const T8 = M.buildProdTree([
  { id: 1, t: 'ZL', ops: { 'Assembly': 0 } },
  { id: 2, t: 'CZ', p: [1], ops: { 'Part order': 1 }, sent: { 'Part order': 1 } },   // delivered (sent AND done -> counted as done only)
  { id: 3, t: 'CZ', p: [1], ops: { 'Part order': 0 }, sent: { 'Part order': 1 } },   // ordered
  { id: 4, t: 'CZ', p: [1], ops: { 'Part order': 0 }, sent: { 'Part order': 1 } },   // ordered
  { id: 5, t: 'CZ', p: [1], ops: { 'Part order': 0 } },                                        // not ordered
  { id: 6, t: 'CZ', p: [1], ops: { 'Milling': 0 }, sent: { 'Milling': 1 } },                      // "sent" means nothing on a shop operation
], { ...opt, ops: OPS8 });
const O8 = T8.nodes.get('1|Part order');
eq('order node (no order status, the "sent" fallback): 1 delivered of 4, 2 ordered, the rest (1) not ordered', [O8.done, O8.total, O8.ordered, O8.rowState, O8.total - O8.done - O8.ordered], [1, 4, 2, { 3: 'ordered', 4: 'ordered', 5: 'none' }, 1]);
eq('...still never "can start"', [O8.status, O8.startIds], ['progress', []]);
eq('a shop operation never counts "ordered"', [T8.nodes.get('1|Milling').ordered, T8.nodes.get('1|Milling').status], [0, 'ready']);
eq('the operation row sums it', M.operationRows(T8, det.map(o => o.label)).find(r => r.op === 'Part order').ordered, 2);
eq('without a "sent" reader nothing is ordered (old configs)', T.nodes.get('7|Part order').ordered, 0);
const F8 = [{ id: 'f1', title: 'Part order' }, { id: 'f2', title: 'Part order status' }, { id: 'f3', title: 'PART ORDER sent' },
  { id: 'f4', title: 'order status Part order' }, { id: 'f5', title: 'Material order sent' }];
eq('the "sent" and order-status fields are found by name, diacritics and case folded', M.orderFieldsByName(F8, 'Part order'), { sentId: 'f3', statusId: 'f4' });
eq('...per operation', M.orderFieldsByName(F8, 'MATERIAL ORDER'), { sentId: 'f5', statusId: null });
eq('...and nothing is invented', M.orderFieldsByName(F8, 'Welding'), { sentId: null, statusId: null });
// --- round 8: the state of an order comes from the OUTGOING ORDER's status -----------------
const S = v => M.orderStateOf(v).state;
eq('northwind defaults: the six statuses that mean "not ordered yet"', ['In preparation', 'New order', 'Quoting', 'Cancelled', '', null].map(S), ['none', 'none', 'none', 'none', 'none', 'none']);
eq('northwind defaults: ordered / to check / completed / problem', ['Ordered', 'Delivered for checking', 'Completed', 'Complaint', 'Attention - update'].map(S), ['ordered', 'check', 'completed', 'problem', 'problem']);
eq('values are compared with case, diacritics and dash kind folded', ['ordered', 'NEW ORDER', 'Attention – update'].map(S), ['ordered', 'none', 'problem']);
eq('an unknown status is "not ordered" AND reported', M.orderStateOf('Wysłane kurierem'), { state: 'none', unmapped: ['Wysłane kurierem'] });
eq('a row on two orders: the most pressing status wins', [S(['Ordered', 'Complaint']), S(['Completed', 'Ordered']), S(['New order', 'Ordered'])], ['problem', 'ordered', 'ordered']);
const CUSTOM = { ordered: ['Sent'], problem: ['Claim'], notOrdered: ['Draft'] };
eq('the mapping is configuration: another customer\'s words', ['Sent', 'Claim', 'Draft', 'Ordered'].map(v => M.orderStateOf(v, CUSTOM).state), ['ordered', 'problem', 'none', 'none']);
eq('...its own "Ordered" is then unmapped', M.orderStateOf('Ordered', CUSTOM).unmapped, ['Ordered']);
eq('...and a bucket the config leaves out keeps the default (completed, toCheck)', [M.orderStateOf('Completed', CUSTOM).state, M.orderStateMap(CUSTOM).toCheck, M.orderStateMap(null).ordered], ['completed', M.PT_DEFAULT_ORDER_STATES.toCheck, ['Ordered']]);
eq('an explicitly EMPTY bucket is empty, not the default', M.orderStateOf('Complaint', { problem: [] }), { state: 'none', unmapped: ['Complaint'] });
const OPS9 = OPS.map(o => (o.order ? { ...o, orderState: r => M.orderStateOf(r.ost), sent: () => true } : o));
const mkOrd = (id, done, ost) => ({ id, t: 'CZ', p: [1], ops: { 'Part order': done, 'Milling': 0 }, ost });
const T9 = M.buildProdTree([{ id: 1, t: 'ZL', ops: { 'Assembly': 0 } },
  mkOrd(2, 1, 'Ordered'),                    // 1 delivered: the ROW is ticked, whatever the order says
  mkOrd(3, 0, 'Complaint'),                   // 2 problem
  mkOrd(4, 0, 'Delivered for checking'),   // 3 to check
  mkOrd(5, 0, 'Completed'),                 // 4 ordered, not ticked
  mkOrd(6, 0, 'Ordered'),                    // 5 ordered
  mkOrd(7, 0, 'New order'),              // 6 not ordered
  mkOrd(8, 0, ''),                             // 6 not ordered (no order at all)
  mkOrd(9, 0, 'Something new'),                   // unmapped -> not ordered, reported
], { ...opt, ops: OPS9 });
const O9 = T9.nodes.get('1|Part order');
eq('all six states on one node: 1/8 delivered, 2 ordered (one of them completed), 1 to check, 1 problem', [O9.done, O9.total, O9.ordered, O9.completed, O9.check, O9.problem], [1, 8, 2, 1, 1, 1]);
eq('...per row', O9.rowState, { 3: 'problem', 4: 'check', 5: 'completed', 6: 'ordered', 7: 'none', 8: 'none', 9: 'none' });
eq('...the unknown value is kept for the tooltip', O9.unmapped, ['Something new']);
eq('...the order status wins over the "sent" fallback (every row is "on an order" here)', O9.ordered, 2);
eq('the chip words, most pressing first', [M.orderWords(O9, false), M.orderWords(O9, true)], [['1 problem', '1 to check', '2 ordered'], ['1 problem', '1 to check', '2 ordered', '3 not ordered']]);
eq('ONLY "delivered" unblocks the next operation: of 8 parts one can be milled', T9.nodes.get('1|Milling').startIds, ['2']);
eq('the operation row sums the states', (r => [r.ordered, r.check, r.problem])(M.operationRows(T9, det.map(o => o.label)).find(r => r.op === 'Part order')), [2, 1, 1]);
// round 7 (Q11 = b): the node is framed as soon as ONE element can start
eq('painting on 1.4: nothing done, 2 of 6 can start -> ready', [T6.nodes.get('20|Painting').status, T6.nodes.get('20|Painting').startIds], ['ready', ['23', '24']]);
eq('milling on 1.4: 1/3 done, the other two can start -> ready, not "in progress"', T6.nodes.get('20|Milling').status, 'ready');
eq('drilling on 1.4: one can start (1.4.13), one waits for its milling -> ready', [T6.nodes.get('20|Drilling and tapping').status, T6.nodes.get('20|Drilling and tapping').startIds], ['ready', ['22']]);
eq('1.4 counts distinct parts that can start: 21, 22, 23, 24, 25, 27 + the sub-assembly 26', T6.groups.get('20').roll.parts, 7);
const T7 = M.buildProdTree([{ id: 1, t: 'ZL', ops: { 'Assembly': 0 } }, { id: 2, t: 'CZ', p: [1], ops: { 'Milling': 0, 'Painting': 0 } }, { id: 3, t: 'CZ', p: [1], ops: { 'Painting': 1 } }], opt);
eq('some done and the rest blocked -> in progress, no frame', [T7.nodes.get('1|Painting').status, T7.nodes.get('1|Painting').startIds], ['progress', []]);
eq('nothing done and everything blocked -> waiting', T7.nodes.get('1|Assembly').status, 'waiting');
eq('first fixture: drilling on the frame waits for the frame\'s own milling', M.rowBlockers(T, 2, 'Drilling and tapping').map(b => [b.op, b.own]), [['Milling', true]]);
eq('first fixture: the machine waits for the cover, the frame and the drive', M.rowBlockers(T, 1, 'Assembly').map(b => b.op + '@' + (b.row || b.group)).sort(), ['3D printing@10', 'Painting@2', 'Assembly@7'].sort());
eq('first fixture: the drive waits for the motor order only', M.rowBlockers(T, 7, 'Assembly').map(b => b.op + '@' + b.row), ['Part order@8']);

// --- T2250: every project at once, filtered by ONE operation (the maintainer's B02 example, 2026-11-21) ---
// B02: 1.1.1 (welding not done, its part cut) / 1.2.1 (welding TICKED while its part is not cut --
// the data-quality hint) / 1.3.1 (welding done, part cut) / 1.4 > 1.4.1 (welding not done, part not cut),
// 1.4.8 (a part: material not ordered, then milling) / 1.4.2 > 1.4.2.1 (four bought parts in, welding not done).
// B03: 2.1 (welding can start). Every one of the frames is milled after welding (ACMEMILL).
const P = {};
const W = (id, num, t, parent, proj, ops) => { P[id] = proj; return { id, num, t, p: parent ? [parent] : [], ops }; };
const RW = [
  W(100, '1.1', 'ZL', null, 'B02', { 'Assembly': 0 }),
  W(101, '1.1.1', 'ZL', 100, 'B02', { 'Welding': 0, 'Milling': 0 }),
  W(102, '1.1.1.1', 'CZ', 101, 'B02', { 'Cut to size': 1 }),
  W(110, '1.2', 'ZL', null, 'B02', { 'Assembly': 0 }),
  W(111, '1.2.1', 'ZL', 110, 'B02', { 'Welding': 1, 'Milling': 0 }),
  W(112, '1.2.1.1', 'CZ', 111, 'B02', { 'Cut to size': 0 }),
  W(120, '1.3', 'ZL', null, 'B02', { 'Assembly': 0 }),
  W(121, '1.3.1', 'ZL', 120, 'B02', { 'Welding': 1, 'Milling': 0 }),
  W(122, '1.3.1.1', 'CZ', 121, 'B02', { 'Cut to size': 1 }),
  W(130, '1.4', 'ZL', null, 'B02', { 'Assembly': 0 }),
  W(131, '1.4.1', 'ZL', 130, 'B02', { 'Welding': 0, 'Milling': 0 }),
  W(132, '1.4.1.1', 'CZ', 131, 'B02', { 'Cut to size': 0 }),
  W(138, '1.4.8', 'CZ', 130, 'B02', { 'Material order': 0, 'Milling': 0 }),
  W(140, '1.4.2', 'ZL', 130, 'B02', { 'Assembly': 0 }),
  W(141, '1.4.2.1', 'ZL', 140, 'B02', { 'Welding': 0, 'Milling': 0 }),
  ...[142, 143, 144, 145].map((id, i) => W(id, '1.4.2.1.' + (i + 1), 'CZ', 141, 'B02', { 'Part order': 1 })),
  W(200, '2.1', 'ZL', null, 'B03', { 'Welding': 0 }),
  W(201, '2.1.1', 'CZ', 200, 'B03', { 'Cut to size': 1 }),
  W(202, '2.1.2', 'CZ', 200, 'B03', { 'Cut to size': 1, 'Milling': 1 }),
];
const TW = M.buildProdTree(RW, opt);
const numOf = id => RW.find(r => String(r.id) === String(id)).num;
const WL = M.workList(TW, { op: 'Milling', projectOf: id => P[id], sortOf: numOf });
const say = it => numOf(it.rowId) + ' ' + it.state + (it.state === 'waiting' ? ' ' + [...new Set(it.blockers.map(b => b.op))].join('+') : '');
eq('filter Milling: B02 only (B03 has milling done)', WL.projects.map(g => g.project), ['B02']);
eq('filter Milling on B02: 1.2.1 and 1.3.1 can start; 1.1.1 / 1.4.1 / 1.4.2.1 wait for welding; 1.4.8 for the material',
  WL.projects[0].items.map(say), ['1.2.1 start', '1.3.1 start', '1.1.1 waiting Welding', '1.4.1 waiting Welding', '1.4.2.1 waiting Welding', '1.4.8 waiting Material order']);
eq('...the project header counts: 2 can start, 4 waiting', [WL.projects[0].start, WL.projects[0].waiting, WL.start, WL.waiting], [2, 4, 2, 4]);
const it = num => WL.projects[0].items.find(x => numOf(x.rowId) === num);
eq('1.1.1: welding itself can start (its part is cut) -> nothing behind it', it('1.1.1').then, []);
eq('1.4.1: welding waits for the part 1.4.1.1 (cutting) -> one step deeper', it('1.4.1').then.map(b => b.op + '@' + numOf(b.row)), ['Cut to size@1.4.1.1']);
eq('1.4.2.1: all four parts delivered -> welding can start, nothing deeper', it('1.4.2.1').then, []);
eq('data-quality hint: 1.2.1 welding ticked while 1.2.1.1 is not cut', it('1.2.1').warn.map(w => [w.op, w.blockers.map(b => numOf(b.row))]), [['Welding', ['1.2.1.1']]]);
eq('...1.3.1 has none (its part is cut)', it('1.3.1').warn, []);
eq('elementStep on a done operation', M.elementStep(TW, 202, 'Milling').state, 'done');
eq('elementStep on an operation the element does not carry', M.elementStep(TW, 202, 'Welding'), null);
const SHOP = det.filter(o => !M.isOrderOperation(o)).map(o => o.label);
const WA = M.workList(TW, { op: '', projectOf: id => P[id], sortOf: numOf, shopOps: SHOP });
eq('blank filter: what can start now, per project, numeric order',
  WA.projects.map(g => g.project + ': ' + g.items.map(x => numOf(x.rowId) + ' ' + x.op).join(', ')),
  ['B02: 1.1.1 Welding, 1.2.1 Milling, 1.2.1.1 Cut to size, 1.3.1 Milling, 1.4.1.1 Cut to size, 1.4.2.1 Welding', 'B03: 2.1 Welding']);
eq('blank filter never lists an order (1.4.8 material) nor a waiting step', WA.waiting, 0);
const WB = M.workList(TW, { op: 'Material order', projectOf: id => P[id], sortOf: numOf });
eq('filter on an order: 1.4.8 says "order", never "can start"', WB.projects[0].items.map(say), ['1.4.8 order']);
const TN = M.buildProdTree([W(1, '1.10', 'CZ', null, 'X', { 'Welding': 0 }), W(2, '1.9', 'CZ', null, 'X', { 'Welding': 0 })], opt);
eq('numeric collation: 1.10 after 1.9',
  M.workList(TN, { op: 'Welding', projectOf: id => P[id], sortOf: id => (id === '1' ? '1.10' : '1.9') }).projects[0].items.map(x => x.rowId), ['2', '1']);
eq('the order number is found by name', M.orderNoFieldByName([{ id: 'f1', title: 'Order number Milling' }], 'Milling'), 'f1');
eq('the members index: 1.4 holds itself + 1.4.8 (1.4.1 and 1.4.2 are groups of their own)', TW.membersOf.get('130'), ['130', '138']);
// --- T2250 round 2: counters per operation (in ELEMENTS) and the tiles on top ---
const ORD = new Set(['111', '121']);   // 1.2.1 / 1.3.1 milling sits on an outgoing order (ACMEMILL PRJ.9764)
const CN = M.operationCounts(TW, { inOrder: (id, op) => op === 'Milling' && ORD.has(String(id)) });
const pick = (k, keys) => keys.map(x => CN.get(k)[x]);
eq('Milling over B02 + B03: 2 can start, 4 waiting, 1 of 7 done, 14 %, 2 in order, 0 ticked early',
  pick('Milling', ['start', 'waiting', 'done', 'total', 'pct', 'inOrder', 'check']), [2, 4, 1, 7, 14, 2, 0]);
eq('...the same 2 / 4 as the work list (start + waiting = not done)', [CN.get('Milling').start, CN.get('Milling').waiting], [WL.start, WL.waiting]);
eq('Welding: 1.1.1, 1.4.2.1, 2.1 can start, 1.4.1 waits; 1.2.1 ticked too early', pick('Welding', ['start', 'waiting', 'done', 'total', 'check']), [3, 1, 2, 6, 1]);
eq('an order never "can start": Zamowienie materialu = 0 start, 1 waiting, not on an order', pick('Material order', ['start', 'waiting', 'inOrder']), [0, 1, 0]);
eq('R5 counter list: defaults = the bar of variant A (start, waiting, check on; done, pct, inOrder off)', M.counterList(null).map(c => c.key + (c.on ? '+' : '-')), ['start+', 'waiting+', 'done-', 'pct-', 'inOrder-', 'check+']);
eq('counter list: the saved order wins, unknown keys dropped, a new counter appended with its default',
  M.counterList([{ key: 'pct', on: true }, { key: 'bogus', on: true }, { key: 'start', on: false }]).map(c => c.key + (c.on ? '+' : '-')),
  ['pct+', 'start-', 'waiting+', 'done-', 'inOrder-', 'check+']);
eq('R5 counter list: default icons and labels', M.counterList(null).map(c => c.icon + ':' + c.label).slice(0, 2), ['Play:Can start', 'Hourglass:Waiting']);
const OWN = M.counterList([{ key: 'start', on: true, label: 'Otwarte', icon: 'FolderOpen' }, { key: 'waiting', on: true, label: '  ' }]);
eq('R5 counter list: an own label / icon wins, a blank label falls back to the default', [OWN[0].label, OWN[0].icon, OWN[0].defaultLabel, OWN[1].label], ['Otwarte', 'FolderOpen', 'Can start', 'Waiting']);
const RF = M.groupsWithOp(TW, 'Milling');
eq('R5 groupsWithOp: every group holding the op, plus the path up to it', [...RF].every(g => g === '' || TW.groups.get(g)), true);
eq('R5 groupsWithOp: a group with a Milling node is in, and so is its parent', [...TW.nodes.values()].filter(n => n.op === 'Milling').every(n => RF.has(n.group) && (TW.groups.get(n.group).parent == null || RF.has(TW.groups.get(n.group).parent))), true);
const RB = M.groupsWithOp(TW, 'Material order');
eq('R5 groupsWithOp: groups with no such operation anywhere below are left out (only 1.4.8 carries the material order)', RB.size > 0 && RB.size < TW.groups.size && [...RB].every(g => g === '' || TW.groups.has(g)), true);
eq('R5 groupsWithOp: no operation = null (nothing filtered)', M.groupsWithOp(TW, ''), null);
eq('R2.2: a field in front of the name (the project code)', M.assemblyLabel('1.3.1', 'HEB', '', 'B02'), 'B02 · 1.3.1 · HEB');
eq('...empty lead = the name as before', M.assemblyLabel('1.3.1', '', 'RYS-7', ''), '1.3.1 · RYS-7');
// --- T2250 round 4: operation marker + icons ----------------------------------
eq('R4: no marker saved (a widget from before round 4) = icon', M.markerOf(undefined), 'icon');
eq('R4: the three markers are kept, anything else = icon', ['color', 'iconColor', 'icon', 'bogus'].map(M.markerOf), ['color', 'iconColor', 'icon', 'icon']);
eq('R4: every default operation has its own icon', new Set(M.PT_DEFAULT_OPERATIONS.map(o => o.icon)).size, M.PT_DEFAULT_OPERATIONS.length);
eq('R4: detect stores the default icon', ['Welding', 'Milling', 'Lakier'].map(n => det.find(o => o.label === n).icon), ['Flame', 'Cog', 'CircleDot']);
eq('R4: a saved op without icon (the northwind config) gets it by name, case-insensitive', M.operationIcon({ label: 'painting' }), 'PaintRoller');
eq('R4: a picked icon wins over the default', M.operationIcon({ label: 'Welding', icon: 'Zap' }), 'Zap');
eq('R4: an unknown operation gets the dot', M.operationIcon({ label: 'Polerowanie' }), M.PT_FALLBACK_ICON);

// --- T2250 round 6: lookup cells, order gate, skipped rows, group line text --------
const LK = [{ id: 498, value: { id: 4081, color: 'dark-yellow', value: 'New order' } }];
eq('R6: a lookup of a single select reads its option name (was [object Object])', M.cellName(LK), 'New order');
eq('R6: ...and maps to its order state', M.orderStateOf(LK.map(M.cellName)).state, 'none');
eq('R6: orderGate, both lists empty = today (null)', M.orderGate(['Completed'], [], []), null);
eq('R6: orderGate: Completed in the done list = done', M.orderGate(['Completed'], ['Completed'], ['Cancelled']), 'done');
eq('R6: orderGate: case + diacritics folded', M.orderGate(['completed'], ['Completed'], []), 'done');
eq('R6: orderGate: every order cancelled = ignore', M.orderGate(['Cancelled'], ['Completed'], ['Cancelled']), 'ignore');
eq('R6: orderGate: one cancelled, one completed = done (the cancelled one does not count)', M.orderGate(['Cancelled', 'Completed'], ['Completed'], ['Cancelled']), 'done');
eq('R6: orderGate: one completed, one still ordered = null (not done)', M.orderGate(['Completed', 'Ordered'], ['Completed'], ['Cancelled']), null);
eq('R6: orderGate: no order status = null', M.orderGate([], ['Completed'], ['Cancelled']), null);
// skipRow: the drive's motor (8, not ordered) is a standard part from stock -> skipped
const TS = M.buildProdTree(rows, { ...opt, skipRow: r => r.id === 8 });
const NS = TS.nodes.get(M.ptNodeId('7', 'Part order'));
eq('R6: a skipped row carries no operation (drive parts ordered 1/1, was 1/2)', NS ? NS.done + '/' + NS.total : null, '1/1');
eq('R6: ...the skipped row is still in the hierarchy (its group is the drive)', TS.groupOfRow.get('8'), '7');
eq('R6: ...and has no operations of its own', TS.rowOps.get('8'), []);
eq('R6: ...the drive assembly no longer waits for it', M.rowBlockers(TS, '7', 'Assembly').some(b => b.row === '8'), false);
eq('R6: without skipRow nothing changes', T.nodes.get(M.ptNodeId('7', 'Part order')).total, 2);
// order gate inside the tree: through present()/done() the way index.jsx wires it
const GATE = { 8: ['Cancelled'], 9: ['Completed'], 11: ['Completed'] };
const OPSG = OPS.map(o => ({ ...o,
  present: r => o.present(r) && !(o.order && M.orderGate(GATE[r.id] || [], ['Completed'], ['Cancelled']) === 'ignore'),
  done: r => o.done(r) || (o.order && M.orderGate(GATE[r.id] || [], ['Completed'], ['Cancelled']) === 'done') }));
const TG = M.buildProdTree(rows, { ...opt, ops: OPSG });
const cG = M.operationCounts(TG, {}).get('Part order');
eq('R6: order gate in the tree: motor cancelled (left out), gear done, bolt Completed = done -> 2/2, 0 waiting', [cG.done, cG.total, cG.waiting], [2, 2, 0]);
eq('R6: ...before the gate the same op counted 1 done of 3, 2 waiting', (c => [c.done, c.total, c.waiting])(M.operationCounts(T, {}).get('Part order')), [1, 3, 2]);
eq('R6.1: group line text, default', M.groupRowText('', 24), { before: 'in', after: '· 24 elements' });
eq('R6.1: ...one element = the singular word', M.groupRowText('', 1).after, '· 1 element');
eq('R6.1: own template and words', M.groupRowText('{count} {elements} w {name}', 3, 'trumna', 'trumny'), { before: '3 trumny w', after: '' });
eq('R6.1: a template without {name} keeps the name after the text', M.groupRowText('Grupa', 2), { before: 'Grupa', after: '' });
eq('R6.1: rows in Simple: group (default) | elements', ['elements', 'group', undefined, 'x'].map(M.simpleRowsOf), ['elements', 'group', 'group', 'group']);

// --- T2271: person per operation + status tabs ----------------------------------------
eq('T2271 person field found by name, case / diacritics / dash folded', M.personFieldByName([{ id: 'p1', title: 'person – Cut to size' }, { id: 'p2', title: 'Person - welding' }], 'Welding'), 'p2');
eq('...with the setup prefix', M.personFieldByName([{ id: 'p3', title: 'Kto: Welding' }], 'Welding', 'Kto: '), 'p3');
eq('...none -> null', M.personFieldByName([{ id: 'p2', title: 'Person - welding' }], 'Painting'), null);
eq('link ids of a cell', [M.linkIds([{ id: 5, value: 'Jan' }, { id: 7, value: 'Ola' }]), M.linkIds(null), M.linkIds([])], [['5', '7'], [], []]);
const PM = [['', [], false], ['5', ['5', '7'], true], ['5', ['7'], true], ['none', [], true], ['none', ['7'], true], ['5', ['5'], false]];
eq('person match: everyone / mine / unassigned / no field', PM.map(a => M.personMatches(...a)), [true, true, false, true, false, false]);
eq('status tab default = can start; unknown falls back', [M.statusTabOf(undefined), M.statusTabOf('done'), M.statusTabOf('x', 'all')], ['start', 'done', 'all']);
const SC = M.statusCounts(T);
eq('status counts on the machine fixture: 18 pairs = 10 done + 2 can start + 6 waiting', [SC.all, SC.done, SC.start, SC.waiting, SC.ordered, SC.check, SC.problem], [18, 10, 2, 6, 0, 0, 0]);
const IS = [[2, 'Milling'], [2, 'Drilling and tapping'], [2, 'Welding'], [8, 'Part order']];
eq('item state: frame milling can start, drilling waits, welding done, motor (not ordered) waits', IS.map(([r, o]) => M.itemState(T, r, o).status), ['start', 'waiting', 'done', 'waiting']);
eq('item state: an operation the row does not carry -> null', M.itemState(T, 2, 'Turning'), null);
const PERS = { '2|Milling': ['5'], '10|3D printing': [] };   // only these two operations HAVE a person field
const keepWho = who => (id, op) => { const k = id + '|' + op; return M.personMatches(who, PERS[k] || [], k in PERS); };
eq('person 5: one pair (frame milling, can start)', (c => [c.all, c.start])(M.statusCounts(T, keepWho('5'))), [1, 1]);
eq('unassigned: the cover print only', (c => [c.all, c.start])(M.statusCounts(T, keepWho('none'))), [1, 1]);
eq('operation counters recount for the person (Milling 1 start / 1 total; Welding gone)', (m => [m.get('Milling').start, m.get('Milling').total, m.has('Welding')])(M.operationCounts(T, { keep: keepWho('5') })), [1, 1, false]);
const WS = M.workList(T, { status: 'start' });
eq('work list by status "can start": exactly the 2 pairs, count = list length', [WS.items, WS.projects.flatMap(g => g.items.map(x => x.rowId + ' ' + x.op))], [2, ['2 Milling', '10 3D printing']]);
eq('work list by status "done" on Cut to size: the three profiles, done included', M.workList(T, { status: 'done', op: 'Cut to size' }).items, 3);
eq('work list by status "all" = every pair', M.workList(T, { status: 'all' }).items, SC.all);
eq('status counts agree with the work list for every tab', M.PT_STATUS_TABS.every(t => M.workList(T, { status: t.key }).items === SC[t.key]), true);
const pStart = (id, op) => M.statusMatches(M.itemState(T, id, op), 'start');
eq('groups with something to start: machine (cover) + frame (milling), never the drive', [...M.groupsWhere(T, pStart)].sort(), ['1', '2']);
eq('node passes: drive assembly has nothing to start', M.nodePasses(N('7', 'Assembly'), pStart), false);
// the warning triangle: B02 1.2.1 welding ticked too early -> listed under "problem"
const TWS = M.statusCounts(TW);
eq('B02: the ticked-too-early welding is a "problem" pair (and still "done")', [M.itemState(TW, 111, 'Welding'), TWS.problem], [{ status: 'done', warn: true }, 1]);
eq('...the problem list on Welding names exactly 1.2.1', M.workList(TW, { status: 'problem', op: 'Welding', sortOf: numOf }).projects.flatMap(g => g.items.map(x => numOf(x.rowId))), ['1.2.1']);
// T2272: "Technologia niewymagana" -- a HALL (not ours to make) above the machine. The hall row is
// skipped through skipRow; it even carries a contractor on painting, which must count nowhere.
const rowsH = [{ id: 20, t: 'ZL', n: 'Hall', ops: { 'Painting': 0 } }, ...rows.map(r => r.id === 1 ? { ...r, p: [20] } : r)];
const skipHall = r => r.id === 20;
const TH = M.buildProdTree(rowsH, { ...opt, skipRow: skipHall });
const TH0 = M.buildProdTree(rowsH, opt);
const TR = M.buildProdTree(rows, opt);   // the same rows as they stand now (earlier cases ticked some), without the hall
eq('T2272: the skipped hall is a group flagged skipped, with no operation of its own', [TH.groups.get('20').skipped, TH.groups.get('20').nodes.length, TH.rowOps.get('20')], [true, 0, []]);
eq('T2272: ...the machine under it is NOT skipped and hangs under the hall', [TH.groups.get('1').skipped, TH.groups.get('1').parent], [false, '20']);
eq('T2272: ...every node of the machine branch counts exactly as without the hall', [...TH.nodes.values()].map(n => n.id + '=' + n.done + '/' + n.total + ':' + n.status).sort(), [...TR.nodes.values()].map(n => n.id + '=' + n.done + '/' + n.total + ':' + n.status).sort());
eq('T2272: ...status tab counts equal the tree without the hall (hall in no counter)', M.statusCounts(TH), M.statusCounts(TR));
eq('T2272: ...summary (steps, can start) equal too', TH.summary, TR.summary);
eq('T2272: control -- NOT skipped, the hall painting is a node and a waiting pair', [TH0.groups.get('20').skipped, !!TH0.nodes.get(M.ptNodeId('20', 'Painting')), M.statusCounts(TH0).all - M.statusCounts(TR).all], [false, true, 1]);
eq('T2272: a skipped PART is no group, so nothing is flagged', [...M.buildProdTree(rows, { ...opt, skipRow: r => r.id === 8 }).groups.values()].some(g => g.skipped), false);
// T2272 follow-up 2: skipHide -- the skipped hall is NO group, its children move up a level.
const THH = M.buildProdTree(rowsH, { ...opt, skipRow: skipHall, skipHide: true });
const nodeSig = t => [...t.nodes.values()].map(n => n.id + '=' + n.done + '/' + n.total + ':' + n.status + ':' + n.startIds.join(',')).sort();
eq('T2272 hide: the hall is no group, nothing is flagged skipped', [THH.groups.has('20'), [...THH.groups.values()].some(g => g.skipped)], [false, false]);
eq('T2272 hide: the machine is the top of its branch (root, depth 0), roots = the tree without the hall', [THH.groups.get('1').parent, THH.groups.get('1').depth, THH.roots], [null, 0, TR.roots]);
eq('T2272 hide: every node counts exactly as without the hall', nodeSig(THH), nodeSig(TR));
eq('T2272 hide: status tab counts + summary equal (hall in no counter)', [M.statusCounts(THH), THH.summary], [M.statusCounts(TR), TR.summary]);
eq('T2272 hide: person filter (T2271) counts equal: person 5 / unassigned', ['5', 'none'].map(w => M.statusCounts(THH, keepWho(w))), ['5', 'none'].map(w => M.statusCounts(TR, keepWho(w))));
eq('T2272 hide: operation counters + work list equal', [[...M.operationCounts(THH).entries()], M.workList(THH, { status: 'all' }).items], [[...M.operationCounts(TR).entries()], M.workList(TR, { status: 'all' }).items]);
eq('T2272 hide: grey mode (default) unchanged -- the hall is still a skipped group', [TH.groups.get('20').skipped, TH.groups.get('1').parent], [true, '20']);
// a hall in the MIDDLE (project > hall > machine) with a part of its own: the part joins the project.
const rowsM = [{ id: 30, t: 'ZL', n: 'Project', ops: { 'Assembly': 0 } }, { id: 31, t: 'ZL', n: 'Hall', p: [30], ops: { 'Painting': 0 } },
  { id: 32, t: 'CZ', p: [31], ops: { '3D printing': 0 } }, ...rows.filter(r => r.id !== 11).map(r => r.id === 1 ? { ...r, p: [31] } : r)];
const skip31 = r => r.id === 31;
const TMG = M.buildProdTree(rowsM, { ...opt, skipRow: skip31 });
const TMH = M.buildProdTree(rowsM, { ...opt, skipRow: skip31, skipHide: true });
eq('T2272 hide (middle): machine hangs under the project, the hall part is in the project group', [TMH.groups.has('31'), TMH.groups.get('1').parent, TMH.groupOfRow.get('32'), TMH.groups.get('30').children], [false, '30', '30', ['1']]);
eq('T2272 hide (middle): grey keeps the hall between them', [TMG.groups.get('31').skipped, TMG.groups.get('1').parent, TMG.groupOfRow.get('32')], [true, '31', '31']);
eq('T2272 hide (middle): status counts + summary equal to grey mode', [M.statusCounts(TMH), TMH.summary], [M.statusCounts(TMG), TMG.summary]);
eq('T2272 hide (middle): the hall painting counts nowhere in either mode', [!!TMH.nodes.get(M.ptNodeId('30', 'Painting')), !!TMG.nodes.get(M.ptNodeId('31', 'Painting'))], [false, false]);
eq('T2272 hide: a skipped PART stays as it was (no group to hide)', nodeSig(M.buildProdTree(rows, { ...opt, skipRow: r => r.id === 8, skipHide: true })), nodeSig(M.buildProdTree(rows, { ...opt, skipRow: r => r.id === 8 })));
// --- T2323: words through i18n -- the model hands out CODES, the widget writes them -----
eq('T2323 orderParts: codes, most pressing first', M.orderParts(O9, true), [{ kind: 'problem', count: 1 }, { kind: 'check', count: 1 }, { kind: 'ordered', count: 2 }, { kind: 'notOrdered', count: 3 }]);
eq('T2323 orderWords: the caller\'s words (say) replace the English default', M.orderWords(O9, false, (k, c) => k + '=' + c), ['problem=1', 'check=1', 'ordered=2']);
eq('T2323 counterList: a designer label is marked custom, a default one is not', (l => [l[0].custom, l[0].label, !!l[1].custom])(M.counterList([{ key: 'start', on: true, label: 'Otwarte' }, { key: 'waiting', on: true }])), [true, 'Otwarte', false]);
{
  // Every key the widget builds at RUN TIME (prefix + code) must exist in every locale -- the
  // static-key scan of test_i18n_locales cannot see these, and a missing one renders the raw key.
  const LOC = path.join(__dirname, '..', 'src', 'i18n', 'locales');
  const partsSrc = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/ProdTree/prodTreeParts.jsx'), 'utf8');
  const badgeKinds = [...partsSrc.match(/export const BADGE = \{([\s\S]*?)\n\};/)[1].matchAll(/^\s*(\w+):/gm)].map(m => m[1]);
  const want = [
    ...badgeKinds.map(k => 'badge.' + k), ...M.PT_STATUS_TABS.map(t => 'tab.' + t.key), ...M.PT_COUNTERS.map(c => 'counter.' + c.key),
    ...M.PT_PERSON_WORD_KEYS.map(k => 'person.' + k), ...['problem', 'check', 'ordered', 'notOrdered'].map(k => 'order.' + k),
    ...['simple', 'advanced', 'work'].map(v => 'view.' + v), ...['done', 'ready', 'waiting'].map(v => 'statusTitle.' + v),
  ];
  const has = (o, k) => { const parts = k.split('.'); const last = parts.pop(); const g = parts.reduce((a, x) => (a ? a[x] : null), o); return !!g && (typeof g[last] === 'string' || Object.keys(g).some(x => x.startsWith(last + '_'))); };
  const missing = [];
  for (const lng of ['en', 'pl', 'de', 'es', 'it']) {
    const pt = JSON.parse(fs.readFileSync(path.join(LOC, lng, 'common.json'), 'utf8')).prodTree || {};
    for (const k of want) if (!has(pt, k)) missing.push(lng + ':prodTree.' + k);
  }
  eq('T2323 every run-time prodTree key (' + want.length + ' x 5 languages, ' + badgeKinds.length + ' badge kinds) exists', missing, []);
  const enPt = JSON.parse(fs.readFileSync(path.join(LOC, 'en', 'common.json'), 'utf8')).prodTree;
  eq('T2323 EN defaults equal the model\'s English labels (zero change for EN)', [M.PT_STATUS_TABS.every(t => enPt.tab[t.key] === t.label), M.PT_COUNTERS.every(c => enPt.counter[c.key] === c.label), enPt.groupText === M.PT_GROUP_TEXT], [true, true, true]);
  // the maintainer 2026-12-05: no "czeka" and no "gotowe" in the Polish words (Gotowe = done in EDABLO).
  const plTxt = JSON.stringify(JSON.parse(fs.readFileSync(path.join(LOC, 'pl', 'common.json'), 'utf8')).prodTree).toLowerCase();
  eq('T2323 PL words avoid "czeka" and "gotow"', [plTxt.includes('czeka'), plTxt.includes('gotow')], [false, false]);
  // Chat decision 2026-12-06: an assembly is "złożenie" in PL (as on the 3D model and the BOM, ZL), never "zespół".
  // the maintainer 2026-12-06: "podzespoły" stays (sub-parts include single parts — a bolt is not an assembly), so only a bare "zesp" fails.
  eq('T2323 PL assembly word is "złożenie", no bare "zesp" ("podzespoły" allowed)', [plTxt.replace(/podzesp/g, '').includes('zesp'), plTxt.includes('z podzespołami'), plTxt.includes('złożeń'), plTxt.includes('części bez złożenia')], [false, true, true, true]);
  // Logic decides on codes, never on a translated word (the old `t === 'can start'`).
  const dir = path.join(__dirname, '..', 'src', 'widgets', 'ProdTree');
  const cmp = fs.readdirSync(dir).filter(f => /\.jsx?$/.test(f) && f !== 'prodTreeModel.js')   // the model matches FIELD names by convention (data, not UI words)
    .flatMap(f => (fs.readFileSync(path.join(dir, f), 'utf8').match(/[=!]==?\s*'(can start|waits for: |[A-Za-z]+ [a-z][^']*)'/g) || []).map(m => f + ': ' + m));
  eq('T2323 no comparison against a written word in widgets/ProdTree', cmp, []);
}
console.log(NL + pass + ' passed, '  + fail + ' failed'); process.exit(fail ? 1 : 0);
