// SPDX-License-Identifier: AGPL-3.0-or-later
// T1319: dependency ladder math for the Timeline -- pulls the REAL module, no framework.
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/Timeline/dependencyGraph.js'), 'utf8').replace(/export /g, '');
const M = new Function(src + '\n; return { buildSuccessors, buildPredecessors, chainFrom, dependentsToShift, connectorPath };')();
const { buildSuccessors, buildPredecessors, chainFrom, dependentsToShift, connectorPath } = M;
let pass = 0, fail = 0; const J = JSON.stringify;
const eq = (l, got, exp) => { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + l + (ok ? '' : `  => ${J(got)}  expected ${J(exp)}`)); };
const L = (...ids) => ids.map((i) => ({ id: i, value: 'r' + i }));
const rows = [
  { Id: 6, 'Depends on': [] }, { Id: 7, 'Depends on': L(6) }, { Id: 9, 'Depends on': L(6, 7) },
  { Id: 11, 'Depends on': L(9) }, { Id: 12, 'Depends on': L(11) }, { Id: 13, 'Depends on': [] },
];
const succ = buildSuccessors(rows, 'Depends on'), pred = buildPredecessors(rows, 'Depends on');
eq('successors of API', succ.get('6'), ['7', '9']);
eq('predecessors of Integration', pred.get('9'), ['6', '7']);
eq('no depends title -> empty maps', buildSuccessors(rows, null).size, 0);
eq('chain from root, BFS, each once', chainFrom(succ, 6), ['7', '9', '11', '12']);
eq('chain from leaf', chainFrom(succ, 12), []);
eq('upstream chain via predecessors', chainFrom(pred, 12), ['11', '9', '6', '7']);
const cyc = buildSuccessors([{ Id: 1, D: L(2) }, { Id: 2, D: L(1) }, { Id: 3, D: L(2) }], 'D');
eq('cycle does not loop', chainFrom(cyc, 1), ['2', '3']);
eq('push +3 moves the ladder', dependentsToShift(succ, 6, 3, 'push'), ['7', '9', '11', '12']);
eq('push -3 moves nothing', dependentsToShift(succ, 6, -3, 'push'), []);
eq('rigid -3 moves the ladder', dependentsToShift(succ, 6, -3, 'rigid'), ['7', '9', '11', '12']);
eq('off moves nothing', dependentsToShift(succ, 6, 3, 'off'), []);
eq('0 days moves nothing', dependentsToShift(succ, 6, 0, 'rigid'), []);
eq('accepts plain id arrays too', chainFrom(buildSuccessors([{ id: 1, D: [] }, { id: 2, D: [1] }], 'D'), 1), ['2']);
eq('connector: forward elbow', connectorPath(100, 20, 200, 60), 'M100,20 H150 V60 H200');
eq('connector: minimum stub when close', connectorPath(100, 20, 112, 60), 'M100,20 H108 V60 H112');
eq('connector: routes around when successor starts before predecessor ends', connectorPath(200, 20, 100, 60), 'M200,20 H208 V38 H92 V60 H100');
console.log(`\n=== ${pass} passed, ${fail} failed ===`); process.exit(fail ? 1 : 0);
