// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/RunHistoryPanel.jsx — T21 S6. A full run-history / log
// panel for one automation (the list row only shows the single most recent run).
// Opened from the Automations list; a thin read-only window over Baserow's native
// engine via GET /api/automations/{wf}/history. The header shows success/fail
// counters; each run is a collapsible card (status badge + start time + duration +
// test-run chip) that expands to its per-node steps (node_histories: label +
// status + result/message) plus the event_payload that triggered it. Nothing runs
// here — Baserow owns execution; the panel only reads. Escape + click-outside close.
//
// Payload shape (Baserow's list + node_histories and event_payload added by
// backend/automation_history.py, which also turns a refused mail into a failed run, T2497,
// and marks a run that left rows out as `incomplete`, T2623):
//   PaginationSerializerAutomationWorkflowHistory{success_count,fail_count,count,results[]}
//   AutomationWorkflowHistory{id,started_on,completed_on,message,status,is_test_run,event_payload,node_histories[]}
//   AutomationNodeHistory{id,started_on,completed_on,message,status,node,node_type,node_label,parent_node_id,iteration,result}
//   StatusF41Enum = success | error | disabled | started
import { useState, useEffect } from 'react';
import {
  X, History, Loader2, AlertCircle, ChevronRight, CircleCheck, CircleX,
  CircleDot, Ban, Clock, FlaskConical, RotateCcw,
} from 'lucide-react';
import { ACCENT } from '../../constants';
import { apiGet } from '../../api/client';
import useEscapeKey from '../../hooks/useEscapeKey';
import { relTime, prettify, LEFT_OUT } from './AutomationRow';
import { traceStatusColor as statusColor } from './runTrace';

// statusColor is imported from runTrace (traceStatusColor) so the log panel, the editor
// trace overlay (T21 S7) and the list row all share ONE status palette.
function StatusIcon({ status, size = 13 }) {
  const s = String(status || '').toLowerCase();
  const color = statusColor(status);
  if (s.includes('error') || s.includes('fail')) return <CircleX size={size} style={{ color }} />;
  if (s.includes('retr')) return <RotateCcw size={size} style={{ color }} />;   // T2733
  if (s.includes('disab')) return <Ban size={size} style={{ color }} />;
  if (s.includes('start')) return <CircleDot size={size} style={{ color }} />;
  return <CircleCheck size={size} style={{ color }} />;
}

// completed_on - started_on, rendered compactly. null when either end is missing.
function duration(item) {
  const a = item?.started_on ? new Date(item.started_on).getTime() : NaN;
  const b = item?.completed_on ? new Date(item.completed_on).getTime() : NaN;
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  const ms = b - a;
  if (ms < 0) return null;
  if (ms < 1000) return `${ms}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s % 60)}s`;
}
function fullTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString();
}

function NodeStep({ n }) {
  const label = n?.node_label || prettify(n?.node_type);
  const dur = duration(n);
  // T2497: the reason of a failure first; the data of a step stays short (the graph shows more)
  const data = String(n?.result || '');
  const detail = n?.message || (data.length > 300 ? data.slice(0, 300) + ' …' : data);
  return (
    <div className="flex gap-2 py-1.5 border-b border-line last:border-b-0">
      <div className="pt-0.5"><StatusIcon status={n?.status} size={14} /></div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-xs text-fg-2 truncate">{label}</span>
          {dur ? <span className="text-2xs text-fg-faint shrink-0">{dur}</span> : null}
          <span className="text-2xs shrink-0" style={{ color: statusColor(n?.status) }}>
            {String(n?.status || '')}
          </span>
        </div>
        {detail ? (
          <div className="text-2xs text-fg-faint mt-0.5 break-words whitespace-pre-wrap">
            {String(detail)}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function RunCard({ run, open, onToggle }) {
  const dur = duration(run);
  const steps = Array.isArray(run?.node_histories) ? run.node_histories : [];
  let payloadStr = '';
  if (run?.event_payload != null) {
    try { payloadStr = typeof run.event_payload === 'string' ? run.event_payload : JSON.stringify(run.event_payload, null, 2); }
    catch { payloadStr = String(run.event_payload); }
  }
  return (
    <div className="border border-line rounded-lg overflow-hidden">
      <div className="flex items-center gap-2.5 px-3 py-2 cursor-pointer select-none hover:bg-surface-2"
           onClick={onToggle}>
        <ChevronRight size={14} className="text-fg-faint shrink-0"
          style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
        <StatusIcon status={run?.status} size={14} />
        <div className="flex-1 min-w-0">
          <div className="text-sm text-fg-2 truncate">
            {relTime(run?.started_on) || fullTime(run?.started_on) || `Run #${run?.id ?? ''}`}
            {run?.status ? (
              <span style={{ color: statusColor(run.status) }}>{` \u00b7 ${run.status}`}</span>
            ) : null}
            {run?.incomplete ? <span style={{ color: LEFT_OUT.color }}>{` \u00b7 ${LEFT_OUT.text}`}</span> : null}
          </div>
          <div className="text-2xs text-fg-faint truncate">
            {fullTime(run?.started_on)}{dur ? ` \u00b7 ${dur}` : ''}
          </div>
        </div>
        {run?.is_test_run ? (
          <span className="inline-flex items-center gap-1 text-2xs text-fg-faint px-1.5 py-0.5 rounded-lg border border-line shrink-0">
            <FlaskConical size={12} /> test
          </span>
        ) : null}
      </div>
      {open && (
        <div className="px-3 py-2.5 border-t border-line bg-surface-2 space-y-3">
          {run?.message ? (
            <div className="text-xs text-fg-muted break-words whitespace-pre-wrap">{String(run.message)}</div>
          ) : null}
          <div>
            <div className="text-2xs uppercase tracking-wide text-fg-faint mb-0.5">
              {steps.length ? 'Steps' : 'No step details'}
            </div>
            {steps.length > 0 && (
              <div>
                {steps.map((n, i) => <NodeStep key={n?.id ?? i} n={n} />)}
              </div>
            )}
          </div>
          <div>
            <div className="text-2xs uppercase tracking-wide text-fg-faint mb-1">Triggered by</div>
            {payloadStr ? (
              <pre className="text-2xs text-fg-muted bg-surface rounded-lg border border-line p-2 overflow-auto max-h-48 whitespace-pre-wrap break-words">{payloadStr}</pre>
            ) : (
              <div className="text-xs text-fg-faint">No payload (manual or scheduled run).</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function RunHistoryPanel({ auto, onClose }) {
  const [data, setData] = useState(null);   // null = loading, {...} = loaded
  const [err, setErr] = useState(null);
  const [expanded, setExpanded] = useState(() => new Set());
  useEscapeKey(onClose);

  useEffect(() => {
    let alive = true;
    (async () => {
      setErr(null);
      try {
        const h = await apiGet(`/api/automations/${auto.id}/history`);
        if (alive) setData(h || {});
      } catch (e) {
        if (alive) setErr(e?.message || 'Failed to load run history');
      }
    })();
    return () => { alive = false; };
  }, [auto?.id]);

  const runs = Array.isArray(data?.results) ? [...data.results] : [];
  runs.sort((a, b) => new Date(b?.started_on || 0) - new Date(a?.started_on || 0));
  const successCount = Number(data?.success_count ?? 0);
  const failCount = Number(data?.fail_count ?? 0);

  function toggle(id) {
    setExpanded(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.45)' }} onClick={onClose}>
      <div className="bg-surface rounded-xl shadow-modal w-full max-w-2xl max-h-[85vh] flex flex-col border border-line"
           onClick={e => e.stopPropagation()}>
        {/* header */}
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line shrink-0">
          <History size={18} style={{ color: ACCENT }} />
          <div className="flex-1 min-w-0">
            <div className="text-sm font-semibold text-fg truncate">Run history</div>
            <div className="text-xs text-fg-faint truncate">{auto?.name || 'Automation'}</div>
          </div>
          {data && (
            <div className="flex items-center gap-3 text-xs shrink-0">
              <span className="inline-flex items-center gap-1" style={{ color: '#15803d' }}>
                <CircleCheck size={14} /> {successCount}
              </span>
              <span className="inline-flex items-center gap-1" style={{ color: '#dc2626' }}>
                <CircleX size={14} /> {failCount}
              </span>
            </div>
          )}
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2 ml-1 shrink-0">
            <X size={18} />
          </button>
        </div>

        {/* body */}
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2">
          {data === null && !err && (
            <div className="flex items-center gap-2 text-sm text-fg-faint py-10 justify-center">
              <Loader2 size={14} className="animate-spin" /> Loading run history…
            </div>
          )}
          {err && (
            <div className="flex items-start gap-2 text-sm rounded-lg border border-line p-3 bg-danger-bg text-danger">
              <AlertCircle size={14} className="mt-0.5 shrink-0" />
              <div>{err}</div>
            </div>
          )}
          {data && !err && runs.length === 0 && (
            <div className="flex flex-col items-center justify-center gap-2 py-14 text-center text-fg-faint">
              <Clock size={28} style={{ opacity: 0.3 }} />
              <p className="text-sm">This automation hasn't run yet.</p>
              <p className="text-xs max-w-xs">Runs appear here once the trigger fires or you use “Test run”.</p>
            </div>
          )}
          {data && !err && runs.length > 0 && runs.map(r => (
            <RunCard key={r?.id} run={r} open={expanded.has(r?.id)} onToggle={() => toggle(r?.id)} />
          ))}
        </div>
      </div>
    </div>
  );
}
