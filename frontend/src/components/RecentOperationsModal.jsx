// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecentOperationsModal.jsx -- T1116 S7: the backstop channel.
//
// A background write announces itself in two places, and both are moments: the
// pill lives in one browser tab, the toast lives for seconds. Neither answers
// the question people actually come back with -- "that import I started before
// lunch, did it finish?" -- and until now the panel had no answer at all: the
// job rows were written for the pill and read by nothing else.
//
// So this list is deliberately NOT a failure log. It shows what ran, in order,
// with what it did: a quiet success belongs here as much as a loud failure,
// because the question is asked in both cases and an empty list would be read
// as "nothing ran" rather than "nothing went wrong".
//
// It lives behind the account menu rather than in the Topbar on purpose. The
// Topbar's chrome is shared by every tenant and every role, and a rarely-opened
// per-user list is exactly the kind of icon the T1116 S6 / dev-icons decisions
// said not to add. One entry in a menu people already open is enough.
import { useEffect, useState } from 'react';
import { Loader2, CheckCircle2, XCircle, CircleSlash, AlertTriangle, RotateCw } from 'lucide-react';
import { apiGet } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';

// Job kinds are stored as the endpoint's own name; the user never saw those.
const KIND_LABEL = {
  'bulk-delete': 'Deleted rows',
  'bulk-create': 'Added rows',
  'bulk-patch': 'Edited cells',
  'bulk-duplicate': 'Duplicated rows',
};
const kindOf = (k) => KIND_LABEL[k] || (k || 'Write').replace(/^bulk-/, '');

// A failure arrives as whatever the layer below said, which for a Baserow
// rejection is a status code wrapped around a JSON envelope. The list is read
// by the person who ran the write, not by whoever wrote the client, so pull out
// the human clause and leave the envelope behind. Nothing is hidden: an error
// with no readable part is shown as-is rather than replaced by a shrug.
function humanError(raw) {
  const s = String(raw || '').trim();
  if (!s) return 'failed';
  const detail = s.match(/"detail"\s*:\s*"([^"]+)"/);
  if (detail) return detail[1];
  const err = s.match(/"error"\s*:\s*"([^"]+)"/);
  if (err) return err[1].replace(/^ERROR_/, '').replace(/_/g, ' ').toLowerCase();
  return s.slice(0, 160);
}

// One row, one sentence. `ok_count` is the counter every kind reports (T1116
// S4) -- reading `result.deleted` here would print "undefined" for an import,
// which is the bug that taught the codebase to use ok_count in the first place.
function outcome(job) {
  const r = job.result || {};
  const ok = r.ok_count ?? r.deleted ?? r.created ?? job.done ?? 0;
  const failed = (r.errors || []).length + (r.failures || []).length;
  if (job.status === 'running' || job.status === 'queued') return `${job.done ?? 0} of ${job.total ?? 0} so far`;
  if (job.status === 'cancelled') return `stopped after ${ok} of ${job.total ?? 0}`;
  if (job.status === 'error') return humanError(job.error);
  if (job.status === 'interrupted') return `interrupted after ${ok} of ${job.total ?? 0}`;
  if (r.unknown) return `${ok} of ${job.total ?? 0}, ${r.unknown} not confirmed`;   // T2605
  if (failed) return `${ok} of ${job.total ?? 0}, ${failed} failed`;
  return `${ok} row${ok === 1 ? '' : 's'}`;
}

const STATUS_ICON = {
  done: <CheckCircle2 size={14} className="text-emerald-500" />,
  error: <XCircle size={14} className="text-red-500" />,
  interrupted: <AlertTriangle size={14} className="text-amber-500" />,
  cancelled: <CircleSlash size={14} className="text-fg-faint" />,
};
const iconFor = (s) => STATUS_ICON[s] || <Loader2 size={14} className="animate-spin text-accent" />;

// Relative, because the useful reading is "was that the one I started before
// lunch" and never a timestamp to the second.
function ago(iso) {
  if (!iso) return '';
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export default function RecentOperationsModal({ onClose }) {
  const [jobs, setJobs] = useState(null);
  const [err, setErr] = useState(false);
  // A row that says "table 1158" names nothing a person recognises -- the house
  // rule is real labels, the ones on screen elsewhere. One cheap read, and the
  // id stays as the fallback so an unreadable list beats an empty one.
  const [tableNames, setTableNames] = useState({});
  useEscapeKey(onClose);

  const load = () => {
    setErr(false);
    apiGet('/api/jobs/recent?limit=50')
      .then((r) => setJobs(Array.isArray(r?.jobs) ? r.jobs : []))
      .catch(() => { setErr(true); setJobs([]); });
  };
  useEffect(load, []);
  useEffect(() => {
    apiGet('/api/raw/tables')
      .then((r) => setTableNames(Object.fromEntries((Array.isArray(r) ? r : []).map((t) => [String(t.id), t.name]))))
      .catch(() => { /* ids will do */ });
  }, []);

  return (
    <div className="fixed inset-0 z-[120] flex items-center justify-center bg-backdrop" onMouseDown={onClose}>
      <div className="bg-surface rounded-2xl shadow-modal w-[560px] max-w-overlay max-h-[80vh] flex flex-col"
           onMouseDown={(e) => e.stopPropagation()}>
        <div className="px-4 py-3 border-b border-line flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-fg">Recent operations</h2>
            <p className="text-2xs text-fg-faint">Bulk operations you started in the last 7 days.</p>
          </div>
          <button onClick={load} title="Refresh"
                  className="h-7 w-7 rounded-lg flex items-center justify-center text-fg-faint hover:bg-surface-2 hover:text-fg-2">
            <RotateCw size={14} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-2 py-2">
          {jobs === null && (
            <div className="flex items-center gap-2 justify-center py-10 text-xs text-fg-faint">
              <Loader2 size={14} className="animate-spin" /> Loading…
            </div>
          )}
          {err && (
            <p className="text-xs text-red-500 px-3 py-6 text-center">
              Could not read the operation history. It is a record, not the work itself — nothing has been lost.
            </p>
          )}
          {jobs !== null && !err && jobs.length === 0 && (
            // "Nothing ran" and "nothing went wrong" are different sentences,
            // and an empty list must say the first one out loud.
            <p className="text-xs text-fg-faint px-3 py-10 text-center">
              No bulk operations in the last 7 days. Single edits are not listed here.
            </p>
          )}
          {(jobs || []).map((j) => (
            <div key={j.job_id} className="flex items-start gap-2 px-3 py-2 rounded-lg hover:bg-surface-2">
              <span className="mt-0.5 shrink-0">{iconFor(j.status)}</span>
              <div className="min-w-0 flex-1">
                <p className="text-xs text-fg-2">
                  {kindOf(j.kind)}
                  <span className="text-fg-faint"> · {outcome(j)}</span>
                </p>
                <p className="text-2xs text-fg-faint">
                  {ago(j.created_at)}
                  {j.table_id != null && <> · {tableNames[String(j.table_id)] || `table ${j.table_id}`}</>}
                </p>
              </div>
            </div>
          ))}
        </div>

        <div className="px-4 py-3 border-t border-line flex justify-end">
          <button onClick={onClose}
                  className="h-9 px-3 text-sm rounded-lg text-accent-fg" style={{ background: 'var(--accent)' }}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
