// SPDX-License-Identifier: AGPL-3.0-or-later
// api/aiBuilder.js -- T2073 (AI Builder E): the panel's side of /api/ai-builder.
//
// The routes and the panel.ai_proposals table are T2072's (backend/router_ai_builder.py,
// backend/ai_proposals.py); this file only names them, so the pages that review a
// proposal never spell a URL. Status changes go through ONE route with a
// compare-and-set in SQL: proposed -> applying -> applied | failed | proposed,
// proposed -> rejected, proposed -> superseded (T2247), applied -> undone. A 409 there means "somebody else moved
// it first" (the same proposal applied from MCP while the panel was open) -- the
// page re-reads and says so, it never retries blindly.
import { apiGet, apiPost } from './client';

const BASE = '/api/ai-builder/proposals';

/** status: one of proposed|applying|applied|failed|rejected|undone|superseded, or 'attention' (applying + failed, T2146). */
export function listProposals({ status = '', source = '', limit = 100 } = {}) {
  const q = new URLSearchParams();
  if (status) q.set('status', status);
  if (source) q.set('source', source);
  if (limit) q.set('limit', String(limit));
  return apiGet(`${BASE}?${q.toString()}`);
}

export function getProposal(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}`);
}

/** T2102: later applied proposals that build on what `id` created -- undo them first. */
export function proposalDependents(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}/dependents`);
}

/** T2247: later proposals (waiting or applied, anybody's) that carry some of the
 *  changes of `id`: {total, covered, overlaps: [{id, summary, status, shared}]}. */
export function proposalOverlaps(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}/overlaps`);
}

/** T2113: what a HIGH-RISK proposal will do to data and interface, read live (rows
 *  with a value, kept/lost on a type change, pages/widgets/formulas that break). */
export function getProposalImpact(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}/impact`);
}

/** T2113: the backup the server made at the `applying` lock -- field definition and
 *  exported values / rows. The undo of a type change writes the values back from it. */
export function getProposalBackup(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}/backup`);
}

/** T2450: read-only, before an Undo -- per type change, the rows whose backup value
 *  goes back (the cell still holds what the change left) and the edited cells kept. */
export function getProposalUndoPlan(id) {
  return apiGet(`${BASE}/${encodeURIComponent(id)}/undo-plan`);
}

/** T2519: while a proposal with linked steps is applied -- report which id a named step
 *  produced ({name: id}); the answer carries the steps with real ids where names stood. */
export function resolveProposal(id, bindings = {}) {
  return apiPost(`${BASE}/${encodeURIComponent(id)}/resolve`, { bindings });
}

/** T2519: take one part (step `index`) out of a waiting proposal with linked steps.
 *  409 with the reasons when a later step needs it. Answers the smaller proposal. */
export function dropProposalPart(id, index) {
  return apiPost(`${BASE}/${encodeURIComponent(id)}/drop`, { index });
}

/** to: 'applying' | 'applied' | 'failed' | 'proposed' | 'rejected' | 'undone' | 'superseded'.
 *  `opts` (T2146): timeoutMs / noOfflineReport for the one call that can be slow --
 *  `applying` of a high-risk proposal makes its backup under the lock. */
export function setProposalStatus(id, to, extra = {}, opts = undefined) {
  return apiPost(`${BASE}/${encodeURIComponent(id)}/status`, { to, ...extra }, opts);
}

/** T2476: a signed-in person approves a high-risk proposal for the connector that made
 *  it (15 minutes, one apply). `confirmName` = the object's name as typed, when it has one. */
export function approveProposal(id, confirmName = '') {
  return apiPost(`${BASE}/${encodeURIComponent(id)}/approve`, confirmName ? { confirm_name: confirmName } : {});
}

// The route answers a list either bare or wrapped; read both rather than
// guessing which one this build of the backend picked.
export function rowsOf(res) {
  if (Array.isArray(res)) return res;
  if (Array.isArray(res?.proposals)) return res.proposals;
  if (Array.isArray(res?.items)) return res.items;
  if (Array.isArray(res?.list)) return res.list;
  return [];
}
