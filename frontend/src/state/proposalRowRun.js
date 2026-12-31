// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalRowRun.js -- T2728: neighbouring row.update steps of a proposal in one
// request, and their Undo in one. Each step keeps what it had alone: its rights, its history
// entry, its own inverse (`row.patch`, which the server checks step by step) and its own
// place in the report. A proposal that changes 13 BOM rows sent 13 requests, 44 s; now 6 s.
// On the eslint no-restricted-imports ALLOWLIST: it holds a write helper, like proposalExecutors.
import { patchRowsEach } from '../api/rowEdits';
import { eachFew } from '../utils/eachFew';
import { outcomeUnknown, rowHolds, checkInverse } from './proposalProbe';

const placeOf = (t) => (t?.tableId != null && t.rowId != null
  ? JSON.stringify([String(t.tableId), t.pageId ?? null, t.widgetId ?? null]) : null);

/** How many entries from `i` on may travel together: same table and widget, no record twice
 *  (the second change of a record builds on the first). `targetOf` = null for any other entry. */
export function runLength(list, i, targetOf) {
  const place = placeOf(targetOf(list[i]));
  const seen = new Set();
  let n = i;
  while (place && n < list.length) {
    const t = targetOf(list[n]);
    if (placeOf(t) !== place || seen.has(String(t.rowId))) break;
    seen.add(String(t.rowId));
    n++;
  }
  return Math.max(n - i, 1);
}
export const rowUpdateTarget = (op) => (op?.kind === 'row.update' ? op.target : null);

const send = (targets, valuesOf, headers, whole) => patchRowsEach(targets[0].tableId,
  targets.map((t, i) => ({ id: Number(t.rowId), values: valuesOf(i) })), targets[0].pageId ?? null, targets[0].widgetId ?? null, { headers, whole });

// The server stops at a record without an answer, and when its time is up. While `clear` holds
// for every answer, the entries it did not send are sent again: as long as that gets some
// through, and once more when it got none (its time can go on waiting for its turn).
async function sendAll(list, go, clear) {
  const said = await go(list);
  const unsent = () => said.flatMap((e, i) => (e?.notSent ? [i] : []));
  let rest = unsent();
  let empty = rest.length === list.length ? 1 : 0;
  while (rest.length && empty < 2 && said.every(clear)) {
    const now = await go(rest.map(i => list[i]));
    rest.forEach((i, k) => { said[i] = now[k]; });
    const left = unsent();
    empty = left.length === rest.length ? empty + 1 : 0;
    rest = left;
  }
  return said;
}

/** Undo of several row.patch inverses. One entry per inverse: null, or the Error that kept it. */
export async function patchBackRun(invs, headers) {
  const out = await eachFew(invs, inv => checkInverse(inv));   // T2450: a record edited since is left alone
  const go = invs.map((_, i) => i).filter(i => !out[i]);
  if (!go.length) return out;
  const said = await sendAll(go.map(i => invs[i]),
    some => send(some, k => some[k].restore || {}, headers, false).catch(e => some.map(() => e)), e => !e || !outcomeUnknown(e));
  go.forEach((i, k) => { out[i] = said[k]; });
  return out;
}

// One request for these steps -> null or the Error per step.
async function sendSteps(ops, ctx) {
  let said;
  try {
    said = await send(ops.map(o => o.target), i => ops[i].payload, ctx.headers, true);
  } catch (e) {
    said = ops.map((_, i) => (i === 0 || outcomeUnknown(e) ? e : Object.assign(new Error('Not sent'), { notSent: true })));
  }
  // T2146: no answer. A record that holds what was sent is done, and its Undo is owed.
  const open = ops.map((_, i) => i).filter(i => said[i] && outcomeUnknown(said[i]));
  const holds = await eachFew(open, i => rowHolds(ops[i]));
  open.forEach((i, k) => { if (holds[k]) said[i] = null; });
  return said;
}

/**
 * Run several row.update steps. Nothing is written when one of them is refused beforehand.
 * Returns { entries, error, at, unsure, notSent }: the steps that are in the data (as
 * applyProposal keeps them), and when it stopped: why, at which step, and the steps nobody can
 * answer for. `notSent` = the only thing wrong is that the steps from `at` on were never sent.
 */
export async function execRowUpdateRun(ops, ctx = {}, undoOne) {
  const said = await sendAll(ops, some => sendSteps(some, ctx), e => !e || e.notSent);

  const entries = [];
  ops.forEach((op, i) => {
    if (said[i]) return;
    const { tableId, rowId, pageId = null, widgetId = null } = op.target;
    const inverse = { kind: 'row.patch', tableId, rowId, restore: op.target.before || {}, applied: op.payload, pageId, widgetId };
    entries.push({ op, inverse, undo: () => undoOne(inverse, ctx.headers),
                   back: { inv: inverse, many: invs => patchBackRun(invs, ctx.headers) },
                   redo: () => redoRun([op], ctx), again: many => redoRun(many, ctx) });
  });
  const unsure = ops.map((_, i) => i).filter(i => said[i] && outcomeUnknown(said[i]));
  const stop = unsure.length ? unsure[0] : said.findIndex(e => e && !e.notSent);
  const at = stop < 0 ? said.findIndex(Boolean) : stop;
  return { entries, error: at < 0 ? null : said[at], at, unsure, notSent: stop < 0 && at >= 0 };
}

async function redoRun(ops, ctx) {
  const said = await send(ops.map(o => o.target), i => ops[i].payload, ctx.headers, true);
  const why = said.find(e => e && !e.notSent) || said.find(Boolean);
  if (why) throw why;
}

/** Redo in the order of the steps, neighbouring record changes together. */
export async function redoAll(done) {
  for (let i = 0; i < done.length;) {
    const n = runLength(done, i, d => (d.again ? d.op.target : null));
    if (n > 1) await done[i].again(done.slice(i, i + n).map(d => d.op));
    else await done[i].redo();
    i += n;
  }
}
