// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalRowMany.js -- T2579: row.update_many, the same values in up to 200 records,
// and its Undo (row.patch_many). One request of the panel's own bulk edit each way: whole
// or not at all. What an Undo may put back is answered by the server (undo-plan, read as
// this person): records that still hold what the step wrote; every other one is left and named.
// T2580: row.shift is the same with the dates of each record in rows[].after.
// On the eslint no-restricted-imports ALLOWLIST: it holds a write helper, like proposalExecutors.
import { bulkPatchBrRows } from '../api/baserow';
import { getProposalUndoPlan } from '../api/aiBuilder';
import { outcomeUnknown, patchManyPlan, leftSentence } from './proposalProbe';

// A card stored before the server named the Raw Data widget: the API client drops a context
// without a widget id, and the route then answers 403 (as in excelImport/importUndo).
const widgetOf = ({ pageId, widgetId }) => widgetId ?? (pageId === '__raw' ? '__raw' : null);

const records = (n) => `${n} record${n === 1 ? '' : 's'}`;

export async function runPatchMany(inv, headers) {
  const plan = await patchManyPlan(inv);
  if (plan.why) throw plan.why;
  if (plan.back.length) {
    try {
      await bulkPatchBrRows(inv.tableId, plan.back, inv.pageId ?? null, widgetOf(inv), { headers });
    } catch (e) {
      // No answer came: every record holds its earlier value = it landed.
      const now = outcomeUnknown(e) ? await patchManyPlan(inv).catch(() => null) : null;
      if (!now || now.held || now.already < plan.back.length + plan.already) throw e;
    }
  }
  return plan.left.length
    ? { note: `${records(plan.back.length + plan.already)} of ${plan.total} put back. ${leftSentence(plan.left)}` }
    : { restored: plan.back.length };
}

export async function execRowUpdateMany(op, ctx = {}) {
  const { tableId, pageId = null, widgetId = null, rows } = op.target;
  const go = () => bulkPatchBrRows(tableId, rows.map(r => ({ ...(op.kind === 'row.shift' ? r.after : op.payload), id: r.id })), pageId, widgetOf(op.target), { headers: ctx.headers });
  try {
    await go();
  } catch (e) {
    // T2146: no answer is not a failure. All records hold the values = the write landed.
    const now = outcomeUnknown(e) && ctx.proposalId ? (await getProposalUndoPlan(ctx.proposalId).catch(() => null))?.rows : null;
    if (!now || now.held !== rows.length) throw e;
  }
  // The server fills in the records and their earlier values when it stores this
  // (proposal_row_many.fill_inverse); in this tab they are the ones of the step.
  const inverse = { kind: 'row.patch_many', tableId, pageId, widgetId, proposalId: ctx.proposalId ?? null };
  return { result: { tableId, count: rows.length }, inverse, undo: () => runPatchMany(inverse, ctx.headers), redo: go };
}
