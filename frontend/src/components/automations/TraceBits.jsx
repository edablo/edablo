// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/TraceBits.jsx
// T81 S4: the T21 S7 execution-trace UI relocated 1:1 from AutomationEditor.jsx
// -- the coloured halo wrapper placed AROUND a card (TraceCardWrap), the status
// legend and the run-selector bar. Status colours come from ./runTrace; the
// editor projects a run onto node ids and passes plain props down.
import { History, ChevronDown } from 'lucide-react';
import { relTime } from './AutomationRow';
import { traceStatusColor } from './runTrace';
import { selectCls } from '../fieldDensity';

// --- T21 S7 execution-trace UI ----------------------------------------------------
// A thin coloured halo + status pill placed AROUND a card, so colouring a node never
// touches the card's own markup. `status` is a canonical trace status (success | error
// | started | disabled), or undefined to render the card untouched.
function TraceCardWrap({ status, children }) {
  if (!status) return children;
  const color = traceStatusColor(status);
  return (
    <div className="relative rounded-lg" style={{ boxShadow: `0 0 0 1.5px ${color}` }}>
      {children}
      <span className="absolute -top-2 right-2 z-10 inline-flex items-center px-1.5 py-0.5 rounded-full text-2xs font-medium leading-none capitalize"
        style={{ background: color, color: '#fff' /* edablo-lint-allow-literal (white on the trace colour) */ }}>
        {status}
      </span>
    </div>
  );
}

// Small status key shown next to the run selector while a trace is active.
function TraceLegend() {
  const items = [['success', 'ok'], ['error', 'failed'], ['started', 'running'], ['retried', 'trying again'], ['disabled', 'skipped']];
  return (
    <span className="inline-flex items-center gap-2 flex-wrap">
      {items.map(([st, lbl]) => (
        <span key={st} className="inline-flex items-center gap-1 text-2xs text-fg-faint">
          <span className="inline-block w-2 h-2 rounded-full" style={{ background: traceStatusColor(st) }} />
          {lbl}
        </span>
      ))}
    </span>
  );
}

// Run selector: pick a past run to overlay its outcome on the cards above. `runs` is
// null while loading, [] when the automation never ran. matched/total surfaces the rare
// case where the chosen run's steps don't line up with the workflow's current version.
function TraceBar({ runs, selectedRunId, onSelect, matched, total }) {
  const has = Array.isArray(runs) && runs.length > 0;
  const on = selectedRunId != null && selectedRunId !== '';
  return (
    <div className="flex items-center gap-2 flex-wrap rounded-lg border border-line bg-surface-2 px-3 py-2">
      <History size={14} className="text-fg-faint shrink-0" />
      <span className="text-xs text-fg-muted shrink-0">Execution trace</span>
      {runs === null ? (
        <span className="text-xs text-fg-faint">loading…</span>
      ) : !has ? (
        <span className="text-xs text-fg-faint">no runs yet</span>
      ) : (
        <>
          <div className="relative">
            <select className={selectCls('inline', 'appearance-none pl-2 pr-6 text-fg-2')}
              value={selectedRunId ?? ''} onChange={e => onSelect(e.target.value || null)}>
              <option value="">— off —</option>
              {runs.map(r => (
                <option key={r?.id} value={r?.id}>
                  {(relTime(r?.started_on) || `Run #${r?.id ?? ''}`) + ' · ' + String(r?.status || '')}
                </option>
              ))}
            </select>
            <ChevronDown size={12} className="absolute right-2 top-1.5 text-fg-faint pointer-events-none" />
          </div>
          {on && <TraceLegend />}
          {on && total > 0 && matched === 0 ? (
            <span className="text-2xs text-fg-muted">this run's steps don't match the current version</span>
          ) : on && matched < total ? (
            <span className="text-2xs text-fg-faint">{matched} of {total} steps shown</span>
          ) : null}
        </>
      )}
    </div>
  );
}

export { TraceCardWrap, TraceLegend, TraceBar };
