#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_graph_layout.cjs
 * Regression guard for the T21 S8 graph transform (workflow -> React Flow).
 * Run: node frontend/scripts/test_graph_layout.cjs   (plain node, no build)
 *
 * Loads the REAL code so the test tracks the source:
 *   components/automations/graphLayout.js -> whole module evaluated with its
 *     imports (nodeKind, chainFrom) injected from the REAL editorSerde.js.
 * Asserts: linear spine order/positions, the router cut (the walk must NOT
 * fall through the router into its else lane), lane column maths, branch edge
 * labels ('Otherwise' fallback for the unnamed default lane), ghost nodes for
 * empty branches, edge id format `${parent}->${child}` (the runTrace
 * takenEdges key), and the defensive orphan column.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

function readLines(rel) {
  return fs.readFileSync(path.join(SRC, rel), 'utf8').split(NL);
}
// A top-level function block: from the line starting with `prefix` to the first
// bare `}` line (column 0). All extracted functions are top-level in source.
function fnBlock(lines, prefix) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== '}') j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

// Real graph-walk helpers from editorSerde.js (graphLayout's only imports).
const serde = readLines('components/automations/editorSerde.js');
const helpersSrc = fnBlock(serde, 'function isRowTrigger') + NL + fnBlock(serde, 'function nodeKind') + NL + fnBlock(serde, 'function chainFrom')
  + NL + fnBlock(serde, 'function iterChildren');

// The whole graphLayout module: pure JS, so strip the import line and the
// `export ` keywords and evaluate it with the helpers in scope.
const layoutSrc = fs.readFileSync(
  path.join(SRC, 'components/automations/graphLayout.js'), 'utf8')
  .split(NL)
  .filter(l => !l.startsWith('import '))
  .map(l => l.replace(/^export /, ''))
  .join(NL);

const mod = new Function(
  helpersSrc + NL + layoutSrc + NL +
  'return { buildFlow, NODE_W, ROW_H, COL_W, ITER_INDENT };'
)();
const { buildFlow, ROW_H, COL_W, ITER_INDENT } = mod;

let failed = 0;
function ok(name, cond) {
  if (cond) { console.log('  ok  ' + name); }
  else { failed++; console.log('FAIL  ' + name); }
}
const byId = (r, id) => r.rfNodes.find(n => n.id === String(id));
const edge = (r, id) => r.rfEdges.find(e => e.id === id);

// --- empty / missing root ---------------------------------------------------
ok('empty inputs -> empty flow', (() => {
  const r = buildFlow([], {});
  return r.rfNodes.length === 0 && r.rfEdges.length === 0;
})());
ok('graph without root -> empty flow', (() => {
  const r = buildFlow([{ id: 1, type: 'rows_updated' }], {});
  return r.rfNodes.length === 0 && r.rfEdges.length === 0;
})());

// --- linear spine -------------------------------------------------------------
{
  const nodes = [
    { id: 1, type: 'rows_updated', service: {} },
    { id: 2, type: 'local_baserow_update_row', service: {} },
    { id: 3, type: 'http_request', service: {} },
  ];
  const graph = { 0: 1, 1: { next: { '': [2] } }, 2: { next: { '': [3] } }, 3: { next: { '': [] } } };
  const r = buildFlow(nodes, graph);
  ok('linear: three nodes placed', r.rfNodes.length === 3);
  ok('linear: spine stays in column 0', r.rfNodes.every(n => n.position.x === 0));
  ok('linear: rows stack by ROW_H', byId(r, 1).position.y === 0 && byId(r, 2).position.y === ROW_H && byId(r, 3).position.y === 2 * ROW_H);
  ok('linear: edge ids are parent->child', !!edge(r, '1->2') && !!edge(r, '2->3') && r.rfEdges.length === 2);
  ok('linear: spine edges unlabeled', edge(r, '1->2').label === '' && edge(r, '1->2').isElse === false);
}

// --- router: spine cut + lanes + ghosts + labels ------------------------------
{
  const nodes = [
    { id: 1, type: 'rows_updated', service: {} },
    { id: 10, type: 'local_baserow_update_row', service: {} },
    { id: 2, type: 'router', service: { edges: [
      { uid: 'aa', label: 'Hot' },
      { uid: 'bb', label: '' },
      { uid: 'cc', label: 'Cold' },
    ], default_edge_label: '' } },
    { id: 3, type: 'local_baserow_update_row', service: {} },
    { id: 4, type: 'http_request', service: {} },
    { id: 5, type: 'local_baserow_create_row', service: {} },
  ];
  const graph = {
    0: 1,
    1: { next: { '': [10] } },
    10: { next: { '': [2] } },
    2: { next: { aa: [3], bb: [5], cc: [], '': [] } },
    3: { next: { '': [4] } },
    4: {}, 5: {},
  };
  const r = buildFlow(nodes, graph);
  ok('router: spine = trigger, action, router', byId(r, 1).position.y === 0 && byId(r, 10).position.y === ROW_H && byId(r, 2).position.y === 2 * ROW_H);
  ok('router: walk does not fall through into a lane', byId(r, 3).position.y > byId(r, 2).position.y && byId(r, 5).position.y > byId(r, 2).position.y);
  // 4 lanes (aa, bb, cc, else) -> centred offsets -1.5, -0.5, +0.5, +1.5 * COL_W
  ok('router: lane columns centred around the spine', byId(r, 3).position.x === -1.5 * COL_W && byId(r, 5).position.x === -0.5 * COL_W);
  ok('router: branch chain continues in its own column', byId(r, 4).position.x === byId(r, 3).position.x && byId(r, 4).position.y === byId(r, 3).position.y + ROW_H);
  ok('router: first branch edge carries the label', edge(r, '2->3').label === 'Hot' && edge(r, '2->3').isElse === false);
  ok('router: intra-branch edge unlabeled', edge(r, '3->4').label === '');
  ok('router: unnamed condition branch edge has no label', edge(r, '2->5').label === '');
  const gCC = r.rfNodes.find(n => n.id === 'ghost-cc');
  const gElse = r.rfNodes.find(n => n.id === 'ghost-else-2');
  ok('router: empty named branch -> ghost with its label', !!gCC && gCC.ghost === true && edge(r, '2->ghost-cc').label === 'Cold');
  ok('router: empty default lane -> ghost + Otherwise + dashed flag', !!gElse && gElse.elseGhost === true && edge(r, '2->ghost-else-2').label === 'Otherwise' && edge(r, '2->ghost-else-2').isElse === true);
  ok('router: lanes start one row below the router', gElse.position.y === 3 * ROW_H && byId(r, 3).position.y === 3 * ROW_H);
}

// --- else lane with actions + named default label -----------------------------
{
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 2, type: 'router', service: { edges: [{ uid: 'aa', label: '' }], default_edge_label: 'Fallback' } },
    { id: 7, type: 'http_request', service: {} },
  ];
  const graph = { 0: 1, 1: { next: { '': [2] } }, 2: { next: { aa: [], '': [7] } }, 7: {} };
  const r = buildFlow(nodes, graph);
  ok('else lane: named default label on the edge', edge(r, '2->7').label === 'Fallback' && edge(r, '2->7').isElse === true);
  ok('else lane: two lanes split half a column each', r.rfNodes.find(n => n.id === 'ghost-aa').position.x === -0.5 * COL_W && byId(r, 7).position.x === 0.5 * COL_W);
}

// --- T1056 S2: the LIVE graph shape — children is edge-keyed, not an array ----
{
  // Every fixture above writes `children: [20]`. The running engine writes
  // `children: {"": [20]}`, the same keying `next` uses. Reading only the array
  // made every loop look empty: a ghost "empty loop" slot on the canvas and the
  // real body dumped into the orphan column. Assert the live shape explicitly,
  // because a fixture that does not match production is a test of the fixture.
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 5, type: 'iterator', service: {} },
    { id: 20, type: 'local_baserow_get_row', service: {} },
    { id: 30, type: 'router', service: { edges: [{ uid: 'hot', label: 'Hot' }] } },
  ];
  const graph = {
    0: 1,
    1: { next: { '': [5] } },
    5: { children: { '': [20] } },          // <- edge-keyed, as the engine sends it
    20: { next: { '': [30] } },
    30: { next: { hot: [], '': [] } },
  };
  const r = buildFlow(nodes, graph);
  ok('live shape: the loop body is walked, not orphaned',
     !!byId(r, 20) && byId(r, 20).orphan !== true);
  ok('live shape: the body indents into the loop column', byId(r, 20).position.x === ITER_INDENT);
  ok('live shape: no ghost pretending the loop is empty',
     !r.rfNodes.some(n => n.id === 'ghost-iter-5'));
  ok('live shape: a router in that body is reached and drawn',
     !!byId(r, 30) && byId(r, 30).orphan !== true && byId(r, 30).position.x === ITER_INDENT);
  ok('live shape: and it fans its own lanes',
     !!r.rfNodes.find(n => n.id === 'ghost-hot') && !!r.rfNodes.find(n => n.id === 'ghost-else-30'));
  ok('live shape: nothing orphaned at all', r.rfNodes.every(n => n.orphan !== true));
}

// --- T1056 S2: a router INSIDE a loop body -------------------------------------
{
  // spine: trigger -> iterator; the LOOP BODY is: update -> router(Hot|else).
  // Before S2 the canvas only ever fanned the spine's router, so this router
  // drew as a plain node with its branches missing from the picture entirely.
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 5, type: 'iterator', service: { source: "get('previous_node.1')" } },
    { id: 20, type: 'local_baserow_update_row', service: {} },
    { id: 30, type: 'router', service: { edges: [{ uid: 'hot', label: 'Hot' }] } },
    { id: 31, type: 'http_request', service: {} },
  ];
  const graph = {
    0: 1,
    1: { next: { '': [5] } },
    5: { children: [20] },
    20: { next: { '': [30] } },
    30: { next: { hot: [31], '': [] } },
    31: {},
  };
  const r = buildFlow(nodes, graph);
  const laneX = ITER_INDENT;
  ok('lane router: drawn inside the loop column', byId(r, 30).position.x === laneX);
  ok('lane router: sits under the step before it', byId(r, 30).position.y === byId(r, 20).position.y + ROW_H);
  ok('lane router: its branch IS drawn', !!byId(r, 31));
  ok('lane router: branch fans off the ROUTER column, not the spine',
     byId(r, 31).position.x === laneX - 0.5 * COL_W);
  ok('lane router: branch starts one row below the router',
     byId(r, 31).position.y === byId(r, 30).position.y + ROW_H);
  ok('lane router: branch edge carries its label', edge(r, '30->31').label === 'Hot');
  const g = r.rfNodes.find(n => n.id === 'ghost-else-30');
  ok('lane router: its empty else lane gets a ghost keyed by THIS router',
     !!g && g.elseGhost === true && edge(r, '30->ghost-else-30').isElse === true);
  ok('lane router: nothing orphaned', r.rfNodes.every(n => n.orphan !== true));
}

// --- T1056 S2: two routers in one workflow do not collide ---------------------
{
  // spine router AND a router in the loop above it. The old layout keyed the
  // empty default lane as 'ghost-else' for everyone, so the second one either
  // overwrote the first or vanished.
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 5, type: 'iterator', service: {} },
    { id: 30, type: 'router', service: { edges: [] } },
    { id: 40, type: 'router', service: { edges: [] } },
  ];
  const graph = {
    0: 1,
    1: { next: { '': [5] } },
    5: { next: { '': [40] }, children: [30] },
    30: { next: { '': [] } },
    40: { next: { '': [] } },
  };
  const r = buildFlow(nodes, graph);
  const g30 = r.rfNodes.find(n => n.id === 'ghost-else-30');
  const g40 = r.rfNodes.find(n => n.id === 'ghost-else-40');
  ok('two routers: each empty else lane has its OWN ghost', !!g30 && !!g40);
  ok('two routers: the ghosts are distinct nodes', g30.id !== g40.id);
  ok('two routers: both routers are drawn', !!byId(r, 30) && !!byId(r, 40));
  ok('two routers: the spine one still lands on the spine column', byId(r, 40).position.x === 0);
  ok('two routers: nothing orphaned', r.rfNodes.every(n => n.orphan !== true));
}

// --- T144 S7: iterator lanes ---------------------------------------------------
{
  // spine: trigger -> iterator(kids 20,21) -> http; the loop body must indent
  // and CONSUME rows so the http lands below the kids, not on top of them.
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 5, type: 'iterator', service: { source: "get('previous_node.1')" } },
    { id: 20, type: 'local_baserow_update_row', service: {} },
    { id: 21, type: 'http_request', service: {} },
    { id: 6, type: 'http_request', service: {} },
  ];
  const graph = {
    0: 1,
    1: { next: { '': [5] } },
    5: { next: { '': [6] }, children: [20] },
    20: { next: { '': [21] } },
    21: {}, 6: {},
  };
  const r = buildFlow(nodes, graph);
  ok('iter: kids indented by ITER_INDENT', byId(r, 20).position.x === ITER_INDENT && byId(r, 21).position.x === ITER_INDENT);
  ok('iter: kids stack under the iterator', byId(r, 20).position.y === byId(r, 5).position.y + ROW_H && byId(r, 21).position.y === byId(r, 20).position.y + ROW_H);
  ok('iter: rows consumed — next spine node lands below the loop', byId(r, 6).position.y === byId(r, 21).position.y + ROW_H && byId(r, 6).position.x === 0);
  ok('iter: for-each edge labeled + flagged', edge(r, '5->20').label === 'for each' && edge(r, '5->20').isIter === true);
  ok('iter: spine edge iterator->next still drawn', !!edge(r, '5->6'));
  ok('iter: no orphaned loop steps', r.rfNodes.every(n => n.orphan !== true));
}
{
  // empty loop -> ghost slot; iterator inside a BRANCH indents relative to the lane.
  const nodes = [
    { id: 1, type: 'rows_created', service: {} },
    { id: 2, type: 'router', service: { edges: [{ uid: 'aa', label: 'A' }], default_edge_label: '' } },
    { id: 9, type: 'iterator', service: { source: '' } },
  ];
  const graph = { 0: 1, 1: { next: { '': [2] } }, 2: { next: { aa: [9], '': [] } }, 9: { children: [] } };
  const r = buildFlow(nodes, graph);
  const g = r.rfNodes.find(n => n.id === 'ghost-iter-9');
  ok('iter: empty loop -> ghost-iter slot, flagged', !!g && g.iterGhost === true);
  ok('iter: ghost indents from the LANE column', g.position.x === byId(r, 9).position.x + ITER_INDENT);
  ok('iter: ghost for-each edge', edge(r, '9->ghost-iter-9').label === 'for each');
  // T2494: the "Add action" slot after the loop stands below the body, not on top of it
  ok('iter: the next step goes below the body', byId(r, 9).after === g.position.y + ROW_H);
}

// --- defensive orphan column ---------------------------------------------------
{
  const nodes = [
    { id: 1, type: 'rows_updated', service: {} },
    { id: 99, type: 'http_request', service: {} },
  ];
  const graph = { 0: 1, 1: { next: { '': [] } } };
  const r = buildFlow(nodes, graph);
  const o = byId(r, 99);
  ok('orphan: still rendered, flagged, off to the side', !!o && o.orphan === true && o.position.x === COL_W);
  ok('orphan: no edges invented for it', r.rfEdges.every(e => e.target !== '99' && e.source !== '99'));
}

console.log(failed ? NL + 'test_graph_layout: ' + failed + ' FAILED' : NL + 'test_graph_layout: all assertions passed');
process.exit(failed ? 1 : 0);
