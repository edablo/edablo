// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/freshBefore.js -- T2135 / T2149: the before-state DataProposalCard
// reads right before applying (why: see its header). `read` is getBrRecord.
// writeShape: read shape -> write shape. One copy, in state/proposalProbe.js -- the
// apply uses the same function to tell whether a write that got no answer landed (T2146).
import { writeShape, sameWritten } from '../../state/proposalProbe';


const READ_BATCH = 6;

// The proposal row with every row.update's before-state read NOW. Returns the row to
// apply and the names of fields whose value changed since the proposal.
// `from` (T2728): the steps before it are saved already and keep what was read then.
export async function withFreshBefore(row, read, from = 0) {
  const ops = row?.proposal?.ops || [];
  const moved = [];
  const readOne = async (op, i) => {
    if (op.kind !== 'row.update' || i < from) return op;
    const t = op.target || {};
    const cur = await read(t.tableId, t.rowId, null, null, { exact: true });   // T2579: with the option ids
    const before = {};
    for (const k of Object.keys(op.payload || {})) {
      // A field the record does not answer for keeps the value the server read.
      before[k] = cur && k in cur ? writeShape(t.before?.[k], cur[k]) : (t.before?.[k] ?? null);
      if (t.before && !sameWritten(t.before[k], cur?.[k] ?? null)) moved.push(k);
    }
    return { ...op, target: { ...t, before } };
  };
  // T2149: a proposal may carry hundreds of ops; not hundreds of GETs at once.
  const fresh = [];
  for (let i = 0; i < ops.length; i += READ_BATCH) {
    fresh.push(...await Promise.all(ops.slice(i, i + READ_BATCH).map((op, k) => readOne(op, i + k))));
  }
  return { row: { ...row, proposal: { ...row.proposal, ops: fresh } }, moved };
}
