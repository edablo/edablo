#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_run_trace.cjs
 * Regression guard for the T21 S7 execution-trace projection.
 * Run: node frontend/scripts/test_run_trace.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL pure functions from source so it tracks the actual code:
 *   components/automations/runTrace.js       -> runToNodeStatus, normTraceStatus, traceStatusColor
 *   components/automations/AutomationRow.jsx -> runStatusColor (runTrace delegates to it)
 * Asserts: node_histories -> per-node status with STRING id coercion (the join key to
 * the editor cards), worst-status merge across iterations (error > started > success >
 * disabled), parent_node_id -> takenEdges, null/empty safety, and the status palette.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

function block(lines, prefix, endLine) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== endLine) j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

// runTrace.js delegates its success/error colour to runStatusColor — pull the real one.
const arLines = fs.readFileSync(path.join(SRC, 'components/automations/AutomationRow.jsx'), 'utf8').split(NL);
const runStatusColorSrc = block(arLines, 'export function runStatusColor', '}').replace(/export /, '');

// Strip the import line(s) + the export keyword, then eval with runStatusColor in scope.
const rtCode = fs.readFileSync(path.join(SRC, 'components/automations/runTrace.js'), 'utf8')
  .split(NL).filter(l => !l.trim().startsWith('import ')).join(NL)
  .replace(/export /g, '');
const { runToNodeStatus, normTraceStatus, traceStatusColor, newestRun, runFinished } =
  new Function(runStatusColorSrc + NL + rtCode + NL +
    '; return { runToNodeStatus, normTraceStatus, traceStatusColor, newestRun, runFinished };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}
const edges = r => [...r.takenEdges].sort(); // Set -> stable array for JSON compare

console.log('=== S7 runToNodeStatus (real runTrace code) ===');
eq('null run -> empty byNode', runToNodeStatus(null).byNode, {});
eq('null run -> no edges', edges(runToNodeStatus(null)), []);
eq('missing node_histories safe', runToNodeStatus({ node_histories: null }).byNode, {});

// numeric ids (Baserow returns numbers) MUST coerce to string keys — the join to cards.
eq('numeric id -> string key', runToNodeStatus({ node_histories: [{ node: 5, status: 'success' }] }).byNode, { '5': 'success' });
eq('parent -> takenEdge string', edges(runToNodeStatus({ node_histories: [{ node: 5, parent_node_id: 3, status: 'success' }] })), ['3->5']);
eq('trigger (no parent) -> no edge', edges(runToNodeStatus({ node_histories: [{ node: 1, status: 'success' }] })), []);
eq('node==0 not dropped', runToNodeStatus({ node_histories: [{ node: 0, status: 'success' }] }).byNode, { '0': 'success' });

// worst-status merge across iterations of the same node.
eq('error wins over success', runToNodeStatus({ node_histories: [
  { node: 7, status: 'success' }, { node: 7, status: 'error' },
] }).byNode, { '7': 'error' });
eq('started outranks success', runToNodeStatus({ node_histories: [
  { node: 7, status: 'success' }, { node: 7, status: 'started' },
] }).byNode, { '7': 'started' });
eq('disabled lowest', runToNodeStatus({ node_histories: [
  { node: 7, status: 'disabled' }, { node: 7, status: 'success' },
] }).byNode, { '7': 'success' });

// T2733: a step that Baserow tried again. The later try says how it ended.
eq('retried, then ok', runToNodeStatus({ node_histories: [
  { node: 7, status: 'retried' }, { node: 7, status: 'success' },
] }).byNode, { '7': 'success' });
eq('retried, then failed', runToNodeStatus({ node_histories: [
  { node: 7, status: 'retried' }, { node: 7, status: 'error' },
] }).byNode, { '7': 'error' });
eq('retried, not over yet', runToNodeStatus({ node_histories: [{ node: 7, status: 'retried' }] }).byNode, { '7': 'retried' });

// a small realistic graph: trigger -> action (ok) -> action (failed).
eq('multi-node map', runToNodeStatus({ node_histories: [
  { node: 1, status: 'success' },
  { node: 2, parent_node_id: 1, status: 'success' },
  { node: 3, parent_node_id: 2, status: 'error' },
] }).byNode, { '1': 'success', '2': 'success', '3': 'error' });
eq('multi-node edges', edges(runToNodeStatus({ node_histories: [
  { node: 1, status: 'success' },
  { node: 2, parent_node_id: 1, status: 'success' },
  { node: 3, parent_node_id: 2, status: 'error' },
] })), ['1->2', '2->3']);

console.log('=== S7 status normalisation + palette ===');
eq('norm success', normTraceStatus('success'), 'success');
eq('norm error/fail', normTraceStatus('FAILED'), 'error');
eq('norm started', normTraceStatus('started'), 'started');
eq('norm disabled', normTraceStatus('disabled'), 'disabled');
eq('norm retried', normTraceStatus('retried'), 'retried');
eq('colour retried', traceStatusColor('retried'), 'var(--warn)');
eq('norm unknown passthrough', normTraceStatus('weird'), 'weird');
eq('colour success green', traceStatusColor('success'), '#15803d');
eq('colour error red', traceStatusColor('error'), '#dc2626');
eq('colour started blue', traceStatusColor('started'), '#2563eb');
eq('colour disabled faint', traceStatusColor('disabled'), 'var(--fg-faint)');

// T2733: the editor follows a run to its result, not to its first appearance
eq('newest run', newestRun([{ id: 7 }, { id: '9' }, { id: 8 }]).id, '9');
eq('newest of none', newestRun(null), null);
eq('still going', runFinished({ id: 9, status: 'started', completed_on: null }), false);
eq('ended with an error', runFinished({ id: 9, status: 'error', completed_on: '2026-12-31T10:48:43Z' }), true);
eq('no run', runFinished(null), false);

console.log(NL + (fail === 0 ? 'ALL PASS (' + pass + ')' : fail + ' FAILED, ' + pass + ' passed'));
process.exit(fail === 0 ? 0 : 1);
