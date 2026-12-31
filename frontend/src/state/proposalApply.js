// SPDX-License-Identifier: AGPL-3.0-or-later
// state/proposalApply.js -- T1754 S3: applying a Proposal, and taking it back.
//
// ONE place where an AI feature's approved changes actually get written, so
// there is one place where "what happens when op 3 of 5 fails" has an answer.
// Before this, four features each answered it differently and two of them did
// not answer it at all.
//
// THE SHAPE. Each op kind has an EXECUTOR: a function that performs the op and
// hands back the inverse of what it just did. The inverse is produced by the
// executor, at execution time, because only then is the BEFORE state known --
// asking the server (or the model) to describe the inverse up front is how you
// get an undo that restores a value the row no longer had.
//
// That one mechanism serves both jobs, which is why they cannot drift apart:
//   SUCCESS  -> the collected inverses become ONE undoStore step (Ctrl+Z takes
//               the whole proposal back in a single press, not op by op)
//   FAILURE  -> the collected inverses run immediately, newest first, and the
//               caller is told what applied, what was rolled back, and why
// A half-applied proposal that says nothing is the outcome this file exists to
// prevent; an empty catch here would rebuild exactly that.
//
// ROLLBACK CAN ITSELF FAIL. If undoing op 2 throws while unwinding op 3, the
// user is left mid-way and MUST be told which ops are still applied -- that is
// reported, never swallowed. "Rolled back" is a claim, and a claim nobody
// checked is worse than no claim.
//
// T2071 (AI Builder C): the BUILD executors. Each creates or rewrites a piece
// of STRUCTURE -- a table, a field, a page, the menu, a record card or form --
// and each inverse is CONDITIONAL, which is new here: a created table is
// deleted only while it still holds nothing but what Baserow seeded, a created
// field only while no row has a value in it. When the condition fails the
// inverse THROWS with a sentence, so the op lands in `stranded` and the user
// reads "the field has values; it was left in place" instead of losing data to
// an undo. An undo that destroys what the user typed after the proposal is
// worse than no undo.
//
// Every call a proposal makes -- op and inverse -- carries the provenance
// headers (proposalOps.provenanceHeaders), so the audit rows the routes write
// say "AI (<instance>) at the request of <actor>" rather than looking like a
// click. The headers are threaded EXPLICITLY through the api helpers (they
// rebuild apiFetch options from an allow-list, T136 S5) -- never set globally,
// because a designer's autosave running in the same second must not be tagged
// as the model's doing.
//
// WHY THIS FILE IS ON THE eslint no-restricted-imports ALLOWLIST (T136): it
// imports the write helpers AND registers the matching inverse on undoStore.
// It is on that list so the four AI features can come OFF it -- they stop
// importing write helpers the moment their apply goes through here, which is
// the allowlist shrinking rather than growing.


import { undoStore } from './undoStore';
import { assertHighRiskAlone, provenanceHeaders, proposalLabel, assertOpAllowed } from './proposalOps';
import { outcomeUnknown, couldPass } from './proposalProbe';
import { EXECUTORS } from './proposalExecutors';
import { unwind, runInverse as runOne } from './proposalInverse';
import { execRowUpdateRun, redoAll, rowUpdateTarget, runLength } from './proposalRowRun';   // T2728
import { isPackage, opHasRefs, producedId } from './proposalPackage';
import { resolveProposal } from '../api/aiBuilder';

// The read-only half lives in proposalProbe.js (T2146), the executors in
// proposalExecutors.js and the inverses in proposalInverse.js (T2153); callers
// keep importing everything about applying a proposal from here.
export { outcomeUnknown, couldPass, writeShape, restoreDefinition, restoreValue, INVERSE_KINDS, checkInverse,
         describeResult } from './proposalProbe';
export { EXECUTORS } from './proposalExecutors';
export { runInverse, runInverseOps } from './proposalInverse';

// ---- apply -----------------------------------------------------------------

// One undoStore step for `done` (execution order): Ctrl+Z takes it all back at
// once. Grouped by proposalId so the history entry reads as the proposal, not as
// N edits. The label names who proposed and at whose request (T2068 invariant 4).
// T2574: `undoVia(takeBack, undoable)` = the Undo of a STORED proposal: it must also
// report the new status, and there is no Redo after it (`undone` is final).
function recordStep(proposal, label, done, opsTotal, { noRedo = false, undoVia = null } = {}) {
  let left = done;   // T2576: a second try takes back only what the first one could not
  const takeBack = async () => {
    const { stranded } = await unwind(left);
    left = left.filter(d => stranded.some(s => s.op === d.op));
    if (stranded.length) {
      throw Object.assign(new Error(`Undo incomplete: ${stranded.length} change(s) could not be reverted -- `
                    + stranded.map(s => s.error?.message || s.op?.kind).join('; ')), { canPass: stranded.every(s => couldPass(s.error)) });
    }
  };
  undoStore.recordAction({
    label,
    kind: 'proposal',
    op: proposal.source || 'ai',
    meta: { ctx: { proposalId: proposal.id || null, ops: opsTotal, origin: proposal.origin || null } },
    final: !!undoVia,
    undo: undoVia ? () => undoVia(takeBack, done.every(d => d.inverse)) : takeBack,
    redo: async () => {
      // T2519: a redo would make NEW tables, and the later steps hold the ids of the old ones.
      if (noRedo) throw new Error('This proposal built tables that later steps use; apply it again from its page instead of Redo.');
      left = done;
      await redoAll(done);
    },
  });
}

/**
 * Execute a proposal's ops in order.
 *
 * Returns { ok, applied, rolledBack, failedAt, error, stranded, inverseOps,
 * undoable }. `inverseOps` is the data form of the undo (T2073, see runInverse)
 * of every step that is STILL IN THE DATA when this returns, in execution order:
 * all of them on success; on failure, the ones the rollback could not take back
 * and -- T2146 -- the ones that were kept because the run stopped on a step whose
 * outcome is unknown. `stranded` names what the caller must say out loud: ops
 * still applied after a failed rollback, and the op that MAY be applied
 * (`unknown: true` on the entry and on the result). `notSent` = how many steps, the last
 * ones, were never sent while everything before them is saved and kept (T2728).
 */
export async function applyProposal(proposal, { label, executors = EXECUTORS, onProgress,
                                                rollback = true, resolve = resolveProposal, undoVia = null } = {}) {
  let ops = Array.isArray(proposal?.ops) ? proposal.ops : [];
  if (!ops.length) return { ok: true, applied: 0, rolledBack: 0, failedAt: null, error: null, stranded: [] };

  // The client re-checks the allowlist itself, before touching anything. The
  // server validated this when it issued the proposal; between then and now sit
  // a network, a browser and a user. See state/proposalOps.js.
  ops.forEach(assertOpAllowed);
  assertHighRiskAlone(ops);

  const ctx = { headers: provenanceHeaders(proposal), proposalId: proposal?.id || null };
  const done = [];   // { op, undo, redo } in execution order
  // T2519: a proposal whose steps name what earlier steps make. The SERVER puts the
  // real ids in (it verifies each id reported here); this loop only asks and reports.
  const pkg = isPackage(proposal);
  const names = ops.map(op => op?.as ?? null);   // the server's answer carries them too; ours is the order
  const bindings = {};
  for (let i = 0; i < ops.length; i++) {
    let op = ops[i];
    let notSent = false;
    let at = i, unsure = [i];   // T2728: a run of record changes says itself where it stopped
    try {
      // T2728: neighbouring record changes in one request. Not in a package: its steps get
      // their ids one after another.
      const n = pkg || executors !== EXECUTORS ? 1 : runLength(ops, i, rowUpdateTarget);
      if (n > 1) {
        const run = await execRowUpdateRun(ops.slice(i, i + n), ctx, runOne);
        done.push(...run.entries);
        if (run.error) {
          at = i + run.at;
          op = ops[at];
          unsure = run.unsure.map(k => i + k);
          notSent = run.notSent;
          throw run.error;
        }
        i += n - 1;
        if (onProgress) onProgress({ index: i, total: ops.length, op: ops[i] });
        continue;
      }
      if (pkg && opHasRefs(op)) {
        if (!proposal?.id) throw new Error(`ops[${i}]: a step that names an earlier step needs a stored proposal`);
        const res = await resolve(proposal.id, bindings);
        if (!Array.isArray(res?.ops) || res.ops.length !== ops.length) throw new Error('the server returned no steps to run');
        ops = res.ops;
        op = ops[i];
        if (opHasRefs(op)) throw new Error(`ops[${i}] ${op.kind}: what it builds on was not created`);
        assertOpAllowed(op, i);
      }
      const exec = executors[op.kind];
      if (!exec) throw new Error(`ops[${i}]: no executor for ${op.kind}`);
      const { undo, redo, inverse = null, result } = await exec(op, ctx);
      done.push({ op, undo, redo, inverse });
      if (pkg && names[i] != null) {
        const id = producedId(op, result);
        if (id == null) throw new Error(`ops[${i}] ${op.kind}: no id came back for "${names[i]}"`);
        bindings[names[i]] = id;
      }
      if (onProgress) onProgress({ index: i, total: ops.length, op });
    } catch (error) {
      // T2146: we stopped waiting; the server may have finished (outcomeUnknown).
      // Three things follow, and each used to be done the other way round:
      //  * the step is reported as POSSIBLY APPLIED -- never "nothing was changed";
      //  * the steps before it are KEPT, not rolled back: a rollback is N more
      //    writes over the connection that just failed, to a server that may be
      //    busy finishing this very step, and a rollback that half-fails leaves a
      //    state nobody can describe. What is kept is undoable -- as one
      //    undoStore step here, and as inverseOps the caller stores with `failed`;
      //  * the run stops. A later op may build on this one.
      if (outcomeUnknown(error)) {
        if (done.length) {
          recordStep(proposal, `${label || proposalLabel(proposal)} (stopped at step ${at + 1} of ${ops.length})`,
                     done.slice(), ops.length, { noRedo: pkg, undoVia });
        }
        return { ok: false, unknown: true, applied: done.length, total: ops.length, rolledBack: 0,
                 kept: false, failedAt: at, error, stranded: unsure.map(k => ({ op: ops[k], error, unknown: true })),
                 unknownSteps: unsure.map(k => k + 1),
                 inverseOps: done.map(d => d.inverse).filter(Boolean),
                 undoable: done.every(d => d.inverse) };
      }
      // T2728: the steps from `at` on are KNOWN not to have been sent (the server had no time
      // for them). What is saved is kept with its Undo, and the caller may run the rest alone.
      if (notSent) {
        if (done.length) {
          recordStep(proposal, `${label || proposalLabel(proposal)} (${done.length} of ${ops.length} steps)`,
                     done.slice(), ops.length, { undoVia });
        }
        return { ok: false, notSent: ops.length - done.length, applied: done.length, total: ops.length, rolledBack: 0,
                 kept: false, failedAt: at, error, stranded: [],
                 inverseOps: done.map(d => d.inverse).filter(Boolean),
                 undoable: done.every(d => d.inverse) };
      }
      // rollback:false is a NAMED product decision, never a default. T21 settled
      // it for automations: a half-materialized workflow draft is an ordinary
      // draft -- visible, fixable, deletable -- and deleting it would throw away
      // work the user may want to finish. Undoing three cells of a row is
      // obviously right; undoing three quarters of a draft is not.
      // The price of keeping it is that the review MUST say what survived,
      // which is what `applied`/`total` below are for and what describeResult
      // words. "Kept" without a sentence is indistinguishable from "I do not
      // know what happened to my draft".
      if (!rollback) {
        return { ok: false, applied: done.length, total: ops.length, rolledBack: 0,
                 kept: true, failedAt: at, error, stranded: [] };
      }
      const { rolledBack, stranded } = await unwind(done);
      // T2146: what the rollback left behind keeps its inverse (unwind reports
      // newest-first; inverseOps is execution order), so `failed` can be undone
      // later instead of being a dead end with data in it.
      const left = stranded.slice().reverse();
      return { ok: false, applied: 0, total: ops.length, rolledBack, kept: false,
               failedAt: at, error, stranded,
               inverseOps: left.map(x => x.inverse).filter(Boolean),
               undoable: left.every(x => x.inverse) };
    }
  }

  recordStep(proposal, label || proposalLabel(proposal), done, ops.length, { noRedo: pkg, undoVia });

  // T2073: the inverses as data, in execution order, for panel.ai_proposals.
  // `undoable` is false when any op has no data form (template/automation) --
  // then only this tab's undoStore step can take the proposal back.
  const inverseOps = done.map(d => d.inverse).filter(Boolean);
  const undoable = done.every(d => d.inverse);
  return { ok: true, applied: done.length, total: ops.length, rolledBack: 0,
           kept: false, failedAt: null, error: null, stranded: [], inverseOps, undoable };
}

