// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/runTrace.js — T21 S7 (execution trace).
//
// Pure helpers that project ONE run's node_histories onto the workflow's nodes so a
// chosen past run can be visualised: the editor (S7) colours each node card by what
// happened in that run, and the read-only graph (S8) reuses the very same map for the
// "orange path". No rendering and no I/O live here — just data — which keeps it unit-
// testable (frontend/scripts/test_run_trace.cjs) and shared across both surfaces.
//
// Shapes (confirmed on the live Baserow engine 2026-06-21; see RunHistoryPanel):
//   AutomationWorkflowHistory.node_histories[] = AutomationNodeHistory
//   AutomationNodeHistory { id, status, node, parent_node_id, node_label, ... }
//     - `node`           = the AutomationNode id (the SAME id the editor keys cards on)
//     - `parent_node_id` = the node this one ran after (-> a traversed edge)
//   StatusF41Enum = success | error | disabled | started
import { runStatusColor } from './AutomationRow';

// Canonical status bucket + severity rank. A node can appear more than once in a run
// (router iterations / loops); we keep the MOST important status so nothing hides a
// problem: an error anywhere wins (the failure must stay visible), a step we only ever
// saw "started" outranks a past "success" (it may not have finished), and "disabled"
// (intentionally skipped) is the faintest.
const RANK = { error: 3, started: 2, success: 1, disabled: 0 };

export function normTraceStatus(status) {
  const s = String(status == null ? '' : status).toLowerCase();
  if (s.includes('error') || s.includes('fail')) return 'error';
  if (s.includes('start')) return 'started';
  if (s.includes('disab')) return 'disabled';
  if (s.includes('success') || s.includes('finish') || s.includes('ok')) return 'success';
  return s || 'unknown';
}

function worse(a, b) {
  if (!a) return b;
  if (!b) return a;
  return (RANK[b] == null ? -1 : RANK[b]) > (RANK[a] == null ? -1 : RANK[a]) ? b : a;
}

// run -> { byNode: { [nodeId:string]: status }, takenEdges: Set<"parentId->childId"> }.
// Keys are STRINGS (ids coerced) so an int-vs-string id never silently breaks the join
// to the editor's cards. takenEdges drives the graph overlay (S8) — which edges lit up.
export function runToNodeStatus(run) {
  const byNode = {};
  const takenEdges = new Set();
  const hist = Array.isArray(run && run.node_histories) ? run.node_histories : [];
  for (const h of hist) {
    if (!h || h.node == null) continue;
    const id = String(h.node);
    byNode[id] = worse(byNode[id], normTraceStatus(h.status));
    if (h.parent_node_id != null) takenEdges.add(String(h.parent_node_id) + '->' + id);
  }
  return { byNode, takenEdges };
}

// Colour for a trace status. green=success, red=error, blue=started, faint=disabled.
// success / error / fallback delegate to runStatusColor so the editor overlay, the log
// panel and the list row never disagree on a colour; started + disabled are trace-only.
export function traceStatusColor(status) {
  const s = String(status == null ? '' : status).toLowerCase();
  if (s.includes('start')) return '#2563eb';
  if (s.includes('disab')) return 'var(--fg-faint)';
  return runStatusColor(status);
}
