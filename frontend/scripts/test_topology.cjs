#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_topology.cjs — T1056 S2.
 * Guard for deriveTopology() in components/automations/editorSerde.js: which
 * container each router closes, and what the actions of each container are.
 *
 * Why it matters: the editor used to assume ONE router, found by scanning the
 * spine, so a router inside a loop lane was invisible to every derived value
 * (branch chains, upstream walk, the add-action menu). The ENGINE has no such
 * limit — measured on the sandbox rig: a router created as a child of an
 * iterator published and ran, and its branch fired for the matching item only
 * (run status=success, exactly one row written).
 *
 * Run: node frontend/scripts/test_topology.cjs   (plain node, no build)
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// editorSerde imports nothing at module scope that we need; strip the import
// lines and the `export` keyword, then evaluate the pure helpers.
const raw = fs.readFileSync(path.join(SRC, 'components/automations/editorSerde.js'), 'utf8');
const src = raw.replace(/^import .*$/gm, '').replace(/^export \{[^}]*\};?$/gm, '').replace(/^export /gm, '');
const { deriveTopology } = new Function(
  'nodeKind',
  src + '\n; return { deriveTopology };'
)(() => '');

let pass = 0, fail = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};

// graph shape: { "<id>": { next: { "<edgeKey>": [childId] }, children: [ids] } }
const chain = (pairs) => {
  const g = {};
  for (const [from, to] of pairs) g[String(from)] = { next: { '': [to] } };
  return g;
};
const kinds = (map) => (id) => map[String(id)] || 'act';

// ── spine only ──────────────────────────────────────────────────────────────
eq('spine: no router',
  deriveTopology(chain([[1, 2], [2, 3]]), 1, kinds({}), []).spine,
  { actions: [2, 3], routerId: null });

eq('spine: router closes it',
  deriveTopology(chain([[1, 2], [2, 9], [9, 99]]), 1, kinds({ 9: 'router' }), []).spine,
  { actions: [2], routerId: 9 });

eq('spine: router first',
  deriveTopology(chain([[1, 9]]), 1, kinds({ 9: 'router' }), []).spine,
  { actions: [], routerId: 9 });

eq('no trigger -> empty spine',
  deriveTopology({}, null, kinds({}), []).spine, { actions: [], routerId: null });

// ── loop lanes ──────────────────────────────────────────────────────────────
const withLoop = {
  '1': { next: { '': [5] } },                       // trigger -> iterator
  '5': { next: {}, children: [6] },                 // iterator, first child 6
  '6': { next: { '': [7] } },
  '7': { next: {} },
};
eq('lane: no router',
  deriveTopology(withLoop, 1, kinds({ 5: 'iter' }), [5]).lanes['5'],
  { actions: [6, 7], routerId: null });

const loopRouter = {
  '1': { next: { '': [5] } },
  '5': { next: {}, children: [6] },
  '6': { next: { '': [8] } },
  '8': { next: { 'edge-a': [10] } },                // router INSIDE the lane
};
const topo = deriveTopology(loopRouter, 1, kinds({ 5: 'iter', 8: 'router' }), [5]);
eq('lane: router closes the lane', topo.lanes['5'], { actions: [6], routerId: 8 });
eq('lane router does not leak into the spine', topo.spine, { actions: [5], routerId: null });
eq('containerOf: the lane owns it', topo.containerOf, { '8': 'iter:5' });

// ── both at once — the case the singleton model could not express ───────────
const both = {
  '1': { next: { '': [2] } },
  '2': { next: { '': [5] } },
  '5': { next: { '': [20] }, children: [6] },
  '6': { next: { '': [8] } },
  '8': { next: {} },                                 // lane router
  '20': { next: {} },                                // spine router AFTER the loop
};
const t2 = deriveTopology(both, 1, kinds({ 5: 'iter', 8: 'router', 20: 'router' }), [5]);
eq('two routers: spine', t2.spine, { actions: [2, 5], routerId: 20 });
eq('two routers: lane', t2.lanes['5'], { actions: [6], routerId: 8 });
eq('two routers: containerOf', t2.containerOf, { '20': 'spine', '8': 'iter:5' });

// ── defensive ───────────────────────────────────────────────────────────────
const cyclic = { '1': { next: { '': [2] } }, '2': { next: { '': [2] } } };
eq('cycle does not hang', deriveTopology(cyclic, 1, kinds({}), []).spine,
  { actions: [2], routerId: null });
eq('unknown iterator id -> empty lane',
  deriveTopology(chain([[1, 2]]), 1, kinds({}), [77]).lanes['77'],
  { actions: [], routerId: null });
eq('nested loops are independent lanes',
  Object.keys(deriveTopology({
    '1': { next: { '': [5] } },
    '5': { next: {}, children: [6] },
    '6': { next: {}, children: [7] },
    '7': { next: {} },
  }, 1, kinds({ 5: 'iter', 6: 'iter' }), [5, 6]).lanes).sort(),
  ['5', '6']);

console.log((fail ? 'FAIL' : 'PASS') + ' topology — ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
