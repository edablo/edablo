// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aiProposalActions.js -- T2073 (AI Builder E): apply / undo / reject a STORED proposal.
//
// One place for the three status-changing moves on a panel.ai_proposals row, so
// the review page (pages/AiProposalPage) and the "changed by AI" strip on a page
// in the designer (components/AiPageHistoryStrip) cannot word or order them
// differently. Each returns { ok, message, landing? } and never throws: the
// callers show `message` where the user is looking.
//
// Order is the contract agreed with T2072 (router_ai_builder status route,
// compare-and-set in SQL):
//   apply  proposed -> applying  (taken BEFORE the first op: MCP and this tab
//                                  cannot both run it -- the loser gets 409)
//          applying -> applied {inverse_ops}   on success
//          applying -> proposed {error}        nothing left applied (retryable)
//          applying -> failed   {error, inverse_ops}   something is -- or MAY be --
//                                  still applied: a rollback that stranded a step,
//                                  or a step that got no answer (T2146). The
//                                  inverses of what is still in the data go with it.
//          failed   -> applying  only when nothing of the first try is recorded
//                                  (no inverse_ops, no backup) -- the server decides
//          failed {kept: n} -> applying {rest: n}   the first n steps are saved, the others were
//                                  never sent: only those run, under one Undo with the first (T2728)
//   undo   applied|failed -> undone   only when EVERY stored inverse ran; Ctrl+Z and the
//                                  toast Undo in the tab that applied it do the same (T2574)
//   reject proposed -> rejected {reason?}      reason goes back to the model
//   release applying -> failed {release}       a lock nobody reported on (T2146)
//   supersede proposed -> superseded {superseded_by}   a newer proposal carries it (T2247)
import { friendlyError } from '../utils/friendlyError';
import { setProposalStatus, getProposal, proposalDependents, approveProposal, dropProposalPart } from '../api/aiBuilder';
import { applyProposal, describeResult, runInverseOps, outcomeUnknown, couldPass } from './proposalApply';
import { provenanceHeaders } from './proposalOps';
import { landingPageId } from '../utils/proposalSummary';

// The proposal as applyProposal wants it: the normalised body plus who asked,
// so the undo step and the audit rows say "AI (<instance>) at the request of <login>".
function asProposal(row) {
  const p = row?.proposal || {};
  const origin = { ...(p.origin || {}) };
  if (!origin.instance && row?.instance) origin.instance = row.instance;
  if (!origin.requestedBy && row?.created_by) origin.requestedBy = row.created_by;
  return { ...p, id: p.id || row?.id, source: p.source || row?.source || 'ai',
           summary: p.summary || row?.summary || '', origin };
}

// T2146: the report of how an apply ended is the only record of it. When it is
// lost to the same bad connection that broke the apply, the row stays `applying`
// and the inverses of the kept steps exist nowhere -- so a report that got no
// answer is sent once more before giving up. (A second identical report is
// harmless: the compare-and-set answers 409 to it.)
async function report(id, to, extra) {
  try {
    return await setProposalStatus(id, to, extra);
  } catch (e) {
    if (!outcomeUnknown(e)) throw e;
    await new Promise(r => setTimeout(r, 2000));
    return setProposalStatus(id, to, extra);
  }
}

// T2574: the end of an apply. A 409 to `applied` can mean that the row already says so:
// our first report arrived, or the server closed it itself (proposal_finish).
async function reportApplied(id, inverseOps) {
  try {
    return await report(id, 'applied', { inverse_ops: inverseOps || [] });
  } catch (e) {
    if (e?.status === 409 && (await getProposal(id).catch(() => null))?.status === 'applied') return null;
    throw e;
  }
}

// T2574: Ctrl+Z / the Undo of the toast on a STORED proposal = the Undo of its own page:
// the same checks, the same stored inverses, and the proposal reads `undone` after it.
// Until then this undo changed the data and left the row `applied`.
//   ended     resolves when the apply reported its end -- an undo pressed before that waits
//   takeBack  this tab's own rollback, for steps with no stored inverse (template, automation)
//   tab       {back}: the data is already taken back and only the status was not saved -- the
//             step stays on the undo stack (undoStore), and the next try saves the status alone;
//             {own}: this tab took it back with its own rollback, which the server is told
// T2576: `retry` = the failure can pass, so the step stays on the undo stack. A refusal
// (edited since, a later proposal builds on it) moves it away, with a link to its page.
async function undoFromTab(id, ended, inverseOps, takeBack, undoable, tab) {
  // `done`: taken back all the same, this is a note -- the step leaves the undo stack.
  const fail = (message, { retry = false, done = false } = {}) => { throw Object.assign(new Error(message), {
    undoMessage: message, undoRetry: retry, undoDone: done && !retry,
    undoAction: retry ? undefined : { label: 'Open proposal', to: `/ai-proposals/${encodeURIComponent(id)}`, design: true },
  }); };
  await ended;
  let row;
  try { row = await getProposal(id); }
  catch (e) { return fail(`Not undone: the AI proposal could not be read (${e?.message || 'error'}).`, { retry: couldPass(e) }); }
  if (row?.status === 'undone') return;   // taken back elsewhere meanwhile; a second run would write old values again
  if (row?.status === 'applying') {
    // The report of the apply was lost. Without it nothing can read `undone`.
    try { await reportApplied(id, inverseOps()); row = await getProposal(id); }
    catch (e) { return fail(`Not undone: the state of the AI proposal could not be saved (${e?.message || 'error'}).`, { retry: couldPass(e) }); }
  }
  const saveUndone = async () => {
    try { await report(id, 'undone', tab.own ? { taken_back: true } : undefined); }
    catch (e) {
      if (e?.status === 409 && (await getProposal(id).catch(() => null))?.status === 'undone') return;
      const retry = couldPass(e);
      fail(`Undone, but the status of the AI proposal could not be saved (${e?.message || 'error'}).${retry ? ' Undo again to save it.' : ''}`, { retry, done: true });
    }
    // The step that got no answer has no inverse anywhere: only a person can check it.
    if (tab.own && row?.status === 'failed') fail('Undone: the steps that were applied. The step that got no answer was not touched. Check it by hand.', { done: true });
  };
  if (tab.back) return saveUndone();
  // An inverse the server could not vouch for is not stored: then only this tab can take all back.
  if (undoable && (row?.inverse_ops || []).length >= (inverseOps() || []).length) {
    const r = await undoStored(row);
    tab.back = r.ok;
    // T2579: `info` = what was put back and what was left (many records, a type Undo).
    const said = r.message || r.info;
    if (r.ok && !said) return;
    fail(r.unsaved && r.retry ? `${said} Undo again to save it.` : said, { retry: r.retry, done: r.ok });
  }
  await takeBack().catch(e => fail(`${e?.message || 'Undo incomplete'}. The AI proposal still reads as ${row?.status || 'applied'}.`, { retry: !!e?.canPass }));
  tab.back = tab.own = true;
  await saveUndone();
}

// T2575, T2580: with the lock the server works out anew what depends on the data as it is now
// (ai_record_ops.refresh: file lists, the place of a record). ITS steps are the ones to run, all
// of them. Only `before` of a plain record change stays: the card read it a moment ago (freshBefore).
function lockedRow(row, taken) {
  const now = taken?.proposal?.ops;
  if (!Array.isArray(now) || !now.length) return row;
  const old = row.proposal?.ops || [];
  const ops = now.map((o, i) => (o?.kind === 'row.update' && !o.target?.files && old[i]?.kind === o.kind && old[i].target?.before
    ? { ...o, target: { ...o.target, before: old[i].target.before } } : o));
  return { ...row, proposal: { ...row.proposal, ops } };
}

// May Apply be offered on this row? `proposed` always; `failed` only when
// nothing of the first try is recorded as applied (the server enforces the same,
// ai_proposals._GUARD) -- and then only after the reviewer says they checked.
export function canApplyAgain(row) {
  return row?.status === 'failed' && !row?.backup
      && !(Array.isArray(row?.inverse_ops) && row.inverse_ops.length);
}
export function canUndo(row) {
  const has = Array.isArray(row?.inverse_ops) && row.inverse_ops.length > 0;
  return row?.status === 'applied' || (row?.status === 'failed' && has);
}

// T2728: how many steps are left to run when the first ones are saved and the others were
// never sent; 0 for every other row. The server compares the number again.
export function restSteps(row) {
  return row?.status === 'failed' && !row.backup && row.kept > 0 ? Math.max((row.proposal?.ops?.length || 0) - row.kept, 0) : 0;
}

// The result of running only the steps after `first`, told in the numbers of the whole.
function wholeResult(res, first, prior) {
  if (!first) return res;
  return { ...res, before: first, applied: res.applied + first, total: res.total + first,
           failedAt: res.failedAt == null ? null : res.failedAt + first,
           unknownSteps: res.unknownSteps?.map(n => n + first), inverseOps: [...prior, ...(res.inverseOps || [])] };
}

// T2113: `confirmName` is the name the reviewer typed for a HIGH-RISK proposal.
// The server compares it with the object's current name on the `applying`
// transition (400 otherwise), takes the lock and makes the backup under it
// (T2146); the apply below then runs the one op. A refusal is worded for the user.
// `rest` (T2728): run only the steps the last attempt did not send (restSteps).
export async function applyStored(stored, { confirmName = '', rest = false } = {}) {
  let row = stored;
  const first = rest ? stored.kept : 0;
  const prior = rest ? stored.inverse_ops || [] : [];
  try {
    // The backup of a big table takes longer than the 15 s default: giving up
    // early would leave the lock taken and this tab saying "could not start".
    const taken = await setProposalStatus(row.id, 'applying', rest ? { rest: first } : confirmName ? { confirm_name: confirmName } : {},
                                          confirmName ? { timeoutMs: 150_000, noOfflineReport: true } : undefined);
    row = lockedRow(row, taken);
  } catch (e) {
    if (e?.status === 409 && /^Not applied, nothing was changed/.test(e?.message || '')) return { ok: false, message: e.message };   // T2519
    if (e?.status === 409) return { ok: false, message: 'This proposal was already applied or picked up elsewhere (another tab or the connector). Reload to see its current state.' };
    if (e?.status === 400 && /confirm_name|exact name/i.test(e?.message || '')) {
      return { ok: false, message: 'The name you typed does not match the current name of the field or table. Nothing was changed.' };
    }
    if (e?.status === 403) return { ok: false, message: e?.message || 'Not allowed' };
    if (outcomeUnknown(e)) {
      // T2146: nothing ran from this tab -- but the server may have taken the lock.
      return { ok: false, message: 'The server did not answer in time, so nothing was applied from here. '
                                 + 'Reload in a moment: if the proposal reads "Being applied", it can be released after a few minutes.' };
    }
    return { ok: false, message: friendlyError(e, { fallback: 'Could not start applying' }) };
  }
  let res;
  let end;
  const ended = new Promise(r => { end = r; });
  const tab = { back: false, own: false };
  const all = async (takeBack) => {
    await takeBack();
    const { stranded } = first ? await runInverseOps(prior, provenanceHeaders(asProposal(row))) : { stranded: [] };
    if (stranded.length) throw new Error(`Undo incomplete: ${stranded.map(s => s.error?.message).filter(Boolean).join('; ')}`);
  };
  const undoVia = (takeBack, undoable) => undoFromTab(row.id, ended, () => res?.inverseOps, () => all(takeBack), undoable, tab);
  try {
    try {
      const p = asProposal(row);
      res = wholeResult(await applyProposal(first ? { ...p, ops: p.ops.slice(first) } : p, { undoVia }), first, prior);
    } catch (e) {
      // applyProposal refuses up front (allowlist) by throwing; nothing ran.
      const message = friendlyError(e, { fallback: 'Apply failed' });
      await setProposalStatus(row.id, first ? 'failed' : 'proposed',
                              { error: message, ...(first ? { inverse_ops: prior, kept: first } : {}) }).catch(() => {});
      return { ok: false, message };
    }
    return await reportEnd(row, res);
  } finally {
    end();
  }
}

// How the apply ended, told to the server; the answer for the person. Never throws.
async function reportEnd(row, res) {
  if (!res.ok) {
    const message = describeResult(res);
    // `failed` whenever something is, or may be, still in the data (T2146): an
    // unknown outcome used to go back to `proposed` -- an invitation to run a
    // row.create a second time. The inverses of the kept steps travel with it.
    const unclear = res.unknown || res.stranded?.length;
    const left = unclear || res.before || (res.notSent && res.applied);
    const extra = { error: message };
    if (left && res.inverseOps?.length) extra.inverse_ops = res.inverseOps;
    // T2728: the steps that are not in the data were never sent (or rolled back whole): they
    // can be run alone.
    if (left && !unclear && res.undoable !== false) extra.kept = res.notSent ? res.applied : res.before;
    let saved = true;
    try { await report(row.id, left ? 'failed' : 'proposed', extra); } catch { saved = false; }
    return { ok: false, message: saved || !left ? message
      : `${message} The status could not be saved either — this proposal will read "Being applied"; do not apply it again.` };
  }
  try {
    await reportApplied(row.id, res.inverseOps);
  } catch (e) {
    // The ops ran; only the bookkeeping failed. Say so -- "failed" here would
    // invite a second apply on top of the first.
    return { ok: true, landing: landingPageId(row?.proposal?.ops),
             message: `Applied, but the status could not be saved (${e?.message || 'error'}). Do not apply it again.` };
  }
  return { ok: true, landing: landingPageId(row?.proposal?.ops), message: '' };
}

// T2146: hand back a lock nobody reported on (a closed tab, a dead connector).
// The server refuses while the lock is fresh and writes the error itself.
export async function releaseStored(row) {
  try {
    await setProposalStatus(row.id, 'failed', { release: true });
    return { ok: true, message: '' };
  } catch (e) {
    return { ok: false, message: friendlyError(e, { fallback: 'Could not release the proposal' }) };
  }
}

// `retry` (T2576) in the answer: the reason can pass (no answer, 5xx); the same Undo may work later.
export async function undoStored(row) {
  const inv = Array.isArray(row?.inverse_ops) ? row.inverse_ops : [];
  if (!inv.length) return { ok: false, message: 'This proposal has no stored undo — it can only be reverted by hand.' };
  // T2102: a later proposal that built on what this one created (fields in its
  // table, widgets on its page) would lose that work and go on saying
  // `applied`. Undo runs newest-first ACROSS proposals too: say which one first.
  let deps = [];
  try { deps = (await proposalDependents(row.id))?.dependents || []; } catch { deps = []; }
  if (deps.length) {
    return { ok: false,
             message: 'Nothing was undone: later proposal(s) build on what this one created — undo '
                    + deps.map(d => d.id).join(', ') + ' first.' };
  }
  // precheck: every inverse is asked first, so a proposal is undone WHOLE or not at all.
  const { rolledBack, stranded, refused, notes = [] } = await runInverseOps(inv, provenanceHeaders(asProposal(row)), { precheck: true });
  if (refused) {
    const edited = stranded.some(s => s.error?.status === 409 && !s.error.named);   // named: the message says why, per record
    return { ok: false, retry: stranded.every(s => couldPass(s.error)),
             message: (edited ? 'Something this proposal changed was edited by hand afterwards. ' : '')
                    + 'Nothing was undone: ' + stranded.map(s => s.error?.message).filter(Boolean).join('; ') + '.' };
  }
  if (stranded.length) {
    const edited = stranded.some(s => s.error?.status === 409);
    const why = stranded.map(s => s.error?.message).filter(Boolean).join('; ');
    return { ok: false, retry: stranded.every(s => couldPass(s.error)),
             message: (edited ? 'Something this proposal changed was edited by hand afterwards, so it was NOT overwritten. ' : '')
                    + `${stranded.length} change(s) could not be undone${rolledBack ? `, ${rolledBack} were` : ''}`
                    + `${why ? ` (${why})` : ''}.` };
  }
  try {
    await report(row.id, 'undone');
  } catch (e) {
    return { ok: true, unsaved: true, retry: couldPass(e), message: `Undone, but the status could not be saved (${e?.message || 'error'}).${notes.length ? ` ${notes.join(' ')}` : ''}` };
  }
  // T2146: the undo of a FAILED proposal takes back what was recorded -- not the
  // step that got no answer, which nobody could write an inverse for.
  // T2450: `info` = what a type Undo did with the values (written back / kept).
  return { ok: true, info: notes.join(' '), message: row?.status === 'failed'
    ? `Undone: the ${inv.length} recorded step(s). Anything the last attempt reported as "may have completed" was not touched — check it by hand.`
    : '' };
}

// T2247: close a WAITING proposal because a newer one carries its changes (`by` =
// those proposals' ids) or because they are already in place (`by` empty).
export async function supersedeStored(row, by = []) {
  try {
    await setProposalStatus(row.id, 'superseded', { superseded_by: by });
    return { ok: true, message: '' };
  } catch (e) {
    return { ok: false, message: e?.status === 409 ? 'The proposal changed state meanwhile.' : friendlyError(e, { fallback: 'Could not close the proposal' }) };
  }
}

// T2476 (R2-43): approve a connector's high-risk proposal so the connector may apply it
// once. Nothing is changed in the data here; the server checks the typed name again.
export async function approveStored(row, { confirmName = '' } = {}) {
  try {
    await approveProposal(row.id, confirmName);
    return { ok: true, message: '' };
  } catch (e) {
    if (e?.status === 400 && /exact name/i.test(e?.message || '')) {
      return { ok: false, message: 'The name you typed does not match the current name of the field or table. Nothing was approved.' };
    }
    if (e?.status === 403 || e?.status === 409) return { ok: false, message: e?.message || 'Not approved' };
    return { ok: false, message: friendlyError(e, { fallback: 'Could not approve' }) };
  }
}

// T2519: take one part out of a waiting proposal with linked steps. The server refuses
// (409, with the reason) when a later step needs it, and checks the rest again.
export async function dropStored(row, index) {
  try {
    await dropProposalPart(row.id, index);
    return { ok: true, message: '' };
  } catch (e) {
    if (e?.status === 409 || e?.status === 403) return { ok: false, message: e?.message || 'This part cannot be taken out.' };
    return { ok: false, message: friendlyError(e, { fallback: 'Could not take the part out' }) };
  }
}

export async function rejectStored(row, reason = '') {
  try {
    const r = String(reason || '').trim();
    await setProposalStatus(row.id, 'rejected', r ? { reason: r } : {});
    return { ok: true, message: '' };
  } catch (e) {
    return { ok: false, message: e?.status === 409 ? 'The proposal changed state meanwhile.' : friendlyError(e, { fallback: 'Reject failed' }) };
  }
}
