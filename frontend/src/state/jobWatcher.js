// SPDX-License-Identifier: AGPL-3.0-or-later
// state/jobWatcher.js
// T1116 S3: follows a background write to its end and reports what happened.
//
// The pill used to count client-side chunk boundaries (T1092), which meant the
// progress lived in ONE tab's memory: refresh, and the count vanished while the
// write carried on. Progress now comes from the job row, so it survives a
// refresh, shows up in a second tab, and -- most importantly -- a FAILURE is
// still there to be reported even if the tab that started it is long gone.
//
// Polling rather than SSE, deliberately: sse.py's global channel is one flat set
// of subscribers with no tenant scoping, so job ids and row counts would reach
// every connected client. A 1s poll for the 10-20s a batch write takes (T1104)
// costs nothing and is tenant-safe by construction.
import i18n from 'i18next';
import { apiGet, apiPost } from '../api/client';
import { showToast, showLoadingToast, updateToast, dismissToast } from '../utils/toast';

// Not every caller has a t(): useTableData, which owns the paste/fill write path,
// has no i18n at all. A missing translator must never be the reason a failure
// goes unreported, so fall back to the i18n instance directly.
const _tr = (t) => t || ((k, o) => i18n.t(k, { ns: 'table', ...(o || {}) }));

const POLL_MS = 1000;
// A job that stops answering must not leave a pill spinning forever. The server
// interrupts a job whose worker stopped heartbeating after 60s, so this only has
// to outlast that plus a slow poll.
const GIVE_UP_MS = 5 * 60 * 1000;

const watched = new Set();   // job ids already being followed, so a resume after
                             // refresh cannot double-attach to the same job

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

/** Ask a job to stop, then WAIT for it to actually be finished, and report what
 *  it managed to delete.
 *
 *  The waiting is the important half. Restoring rows while the worker is still
 *  deleting is a race the user sees as "I pressed undo, the rows came back, then
 *  they vanished again" -- a chunk already in flight cannot be recalled.
 *  Cancelling only shortens the wait to one chunk; correctness comes from not
 *  starting until the job is in a terminal state.
 *
 *  Returns the ids that were actually deleted, which is what undo must restore.
 */
export async function cancelAndSettle(jobId) {
  try { await apiPost(`/api/jobs/${jobId}/cancel`, {}); } catch { /* it may have just finished */ }
  const deadline = Date.now() + 3 * 60 * 1000;
  for (;;) {
    let job = null;
    try { job = await apiGet(`/api/jobs/${jobId}`); } catch { /* transient; retry below */ }
    if (job && ['done', 'error', 'cancelled', 'interrupted'].includes(job.status)) {
      return { job, deletedIds: job.result?.deleted_ids || [] };
    }
    if (Date.now() > deadline) return { job, deletedIds: job?.result?.deleted_ids || [] };
    await sleep(500);
  }
}

/** Follow one job to a terminal state.
 *  onProgress(done, total) and onSettled(job) let the caller drive its own UI --
 *  useRowOps uses onSettled to confirm or lift tombstones, which is why a failed
 *  delete puts the rows BACK instead of leaving the grid lying. */
export async function watchJob(jobId, { label, onProgress, onSettled } = {}) {
  if (!jobId || watched.has(jobId)) return null;
  watched.add(jobId);
  const toastId = label ? showLoadingToast(label) : null;
  const deadline = Date.now() + GIVE_UP_MS;
  let job = null;
  try {
    for (;;) {
      await sleep(POLL_MS);
      try {
        job = await apiGet(`/api/jobs/${jobId}`);
      } catch {
        // A poll can fail for reasons that have nothing to do with the job (a
        // deploy restarting the panel mid-write is routine here). Keep trying
        // until the deadline rather than declaring failure on one bad request.
        if (Date.now() > deadline) break;
        continue;
      }
      onProgress?.(job.done ?? 0, job.total ?? 0);
      if (toastId && (job.total ?? 0) > 0 && job.status === 'running') {
        updateToast(toastId, `${label} ${job.done ?? 0}/${job.total}`);
      }
      if (['done', 'error', 'interrupted', 'cancelled'].includes(job.status)) break;
      if (Date.now() > deadline) { job = { ...(job || {}), status: 'unknown' }; break; }
    }
  } finally {
    if (toastId) dismissToast(toastId);
    watched.delete(jobId);
  }
  onSettled?.(job);
  return job;
}

/** Turn a finished job into something the user actually reads. Never silent:
 *  every non-'done' ending produces a message, because "we deleted it and it
 *  turned out we hadn't" must not be a state anyone can end up in unknowingly. */
export function reportJob(job, t) {
  if (!job) return;
  const tt = _tr(t);
  if (job.status === 'done') {
    const failed = (job.result?.errors || []).length;
    // ok_count is the one counter every kind reports (T1116 S4): a partial paste,
    // import or duplicate used to be announced with result.deleted, which those
    // kinds do not have -- so the message read "Deleted undefined of 40 rows"
    // for a write that deleted nothing at all. The wording is kind-neutral for
    // the same reason: this channel is the only one a failure has, and a channel
    // that describes the wrong operation is one people learn to disbelieve.
    if (failed) showToast(tt('toast.jobPartial', {
      done: job.result?.ok_count ?? job.result?.deleted ?? job.done, total: job.total }));
    return;
  }
  if (job.status === 'cancelled') {
    // The user asked for this by pressing undo. Announcing "the operation
    // failed" for something they deliberately stopped trains people to ignore
    // the failure channel, which is the one thing this design cannot afford.
    return;
  }
  if (job.status === 'interrupted') {
    showToast(tt('toast.jobInterrupted', { done: job.done ?? 0, total: job.total ?? 0 }));
  } else if (job.status === 'unknown') {
    showToast(tt('toast.jobUnknown'));
  } else {
    showToast(tt('toast.jobFailed', { error: (job.error || '').slice(0, 120) }));
  }
}

// T1116 S6: a flapping connection must not turn the collect into a hammer.
// The stream reconnects every 5s while the server is down, and each reconnect
// asks the same question; one call per half-minute answers it just as well.
export const COLLECT_COOLDOWN_MS = 30 * 1000;
let _lastCollectAt = 0;
/** Pure so a test can pin it without a browser: is another collect due? */
export function dueForCollect(lastAt, now, cooldownMs = COLLECT_COOLDOWN_MS) {
  return !lastAt || (now - lastAt) >= cooldownMs;
}

/** On app start and after a reconnect: pick up jobs still running, and surface
 *  failures that ended while nobody was looking.
 *
 *  This is the half of the no-silent-failure guarantee that the pill cannot
 *  provide. A tab that was closed when the write died never showed anything;
 *  the job row waited, and this is where it gets collected. Failures are
 *  acknowledged once shown so the next load does not nag. */
export async function resumeActiveJobs(t, { force = false } = {}) {
  const now = Date.now();
  if (!force && !dueForCollect(_lastCollectAt, now)) return;
  // Only a RECONNECT collect starts the clock. Stamping on mount too would make
  // the cooldown swallow the first reconnect after a page load -- measured: the
  // tab reloaded, the stream came back 20s later, and the collect that was
  // supposed to report the dead write never ran because the mount had just
  // stamped the same clock. The floor exists to damp a flapping stream, not to
  // silence the first thing it has to say.
  if (!force) _lastCollectAt = now;
  let jobs = [];
  try {
    jobs = (await apiGet('/api/jobs/active'))?.jobs || [];
  } catch {
    return;   // best-effort: never block app start on this
  }
  const finished = jobs.filter(j => !['queued', 'running'].includes(j.status));
  finished.forEach(j => reportJob(j, t));
  if (finished.length) {
    try {
      await apiPost('/api/jobs/acknowledge', { job_ids: finished.map(j => j.job_id) });
    } catch { /* it will simply be reported again next load -- the safe direction */ }
  }
  jobs.filter(j => ['queued', 'running'].includes(j.status))
      .forEach(j => { watchJob(j.job_id, { label: t('toast.jobResumed'), onSettled: (done) => reportJob(done, t) }); });
}
