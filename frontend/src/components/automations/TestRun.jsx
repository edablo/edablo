// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/TestRun.jsx — the Test run / Run now control of the
// editor, moved out of AutomationEditor.jsx (T1057).
//
// T144 S6 — TEST RUN, Baserow-style: arming makes the DRAFT graph execute on the
// next trigger event for a few minutes. While armed we poll the history and the
// moment a new run lands we auto-select it, so the canvas lights up with the trace.
// T1057 — a Manual or Periodic trigger needs no event: the server starts the draft
// at once (`started`), and the same polling just waits for the run to appear.
import { useEffect, useRef, useState } from 'react';
import { Loader2, Play } from 'lucide-react';
import { apiPost, apiPatch } from '../../api/client';
import { newestRun, runFinished } from './runTrace';

const START_WAIT_MS = 60000;   // how long to look for a run that was started at once
const RESULT_WAIT_MS = 120000; // how long to follow it once it is there: tries take time (T2733)
const newestId = (runs) => Number(newestRun(runs)?.id) || 0;

export default function TestRun({ workflowId, onDemand, runs, loadRuns, onRun, busy, setMsg }) {
  const [until, setUntil] = useState(null);            // ISO string while waiting
  const [started, setStarted] = useState(false);
  const [now, setNow] = useState(Date.now());          // 1s heartbeat for the countdown
  const lastRunId = useRef(0);
  const ours = useRef(0);                              // the run that this press started
  const waiting = !!until && new Date(until).getTime() > now;

  useEffect(() => {
    if (!until) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [until]);

  useEffect(() => {
    if (!waiting) return undefined;
    const t = setInterval(async () => {
      const run = newestRun(await loadRuns());
      const seen = Number(run?.id) || 0;
      if (seen > lastRunId.current) {
        lastRunId.current = seen;
        ours.current = seen;
        onRun(String(seen));
        if (started) setUntil(new Date(Date.now() + RESULT_WAIT_MS).toISOString());
      }
      // T2733: a run is listed while it still goes; stop only at its result
      if (started && ours.current && seen >= ours.current && runFinished(run)) setUntil(null);
    }, 3000);
    return () => clearInterval(t);
  }, [waiting, started, loadRuns, onRun]);

  const start = async () => {
    if (busy) return;
    setMsg(null);
    try {
      lastRunId.current = newestId(runs);
      ours.current = 0;
      const r = await apiPost(`/api/automations/${workflowId}/test`, {});
      setNow(Date.now());
      setStarted(!!r?.started);
      setUntil(r?.started ? new Date(Date.now() + START_WAIT_MS).toISOString()
        : (r?.allow_test_run_until || new Date(Date.now() + 5 * 60000).toISOString()));
    } catch (e) {
      setMsg({ kind: 'err', text: e?.message || 'Could not start the test run' });
    }
  };
  const stop = async () => {
    setUntil(null);
    try { await apiPatch(`/api/automations/${workflowId}`, { allow_test_run: false }); } catch { /* disarms itself anyway */ }
  };

  if (!waiting) {
    return (
      <button onClick={start} disabled={busy}
        className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2 shrink-0 disabled:opacity-40"
        title={onDemand ? 'Run the saved draft once, now' : 'Run the draft on the next trigger event and show the trace'}>
        <Play size={12} /> {onDemand ? 'Run now' : 'Test run'}
      </button>
    );
  }
  const left = Math.max(0, Math.floor((new Date(until).getTime() - now) / 1000));
  return (
    <div className="flex items-center gap-1.5 shrink-0 text-xs rounded-lg px-2 py-1.5 border border-line bg-surface-2 text-warn">
      <Loader2 size={12} className="animate-spin" />
      {started ? <span>Started, waiting for the result</span> : (
        <>
          <span>Test armed · {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} — trigger it now</span>
          <button onClick={stop} className="underline hover:no-underline">stop</button>
        </>
      )}
    </div>
  );
}
