// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/AiProposalsPage.jsx -- T2073 (AI Builder E): every AI proposal of this workspace.
//
// Pending first by default, because that is what somebody opening this page
// came for; the other statuses are one click away. Filters are server-side
// (GET /api/ai-builder/proposals?status=&source=, T2072) so a long history is
// not shipped to the browser to be filtered there.
//
// T2146: "Needs attention" = `applying` + `failed`. Neither had a tab, so a
// proposal stuck mid-apply or ended half-way could be found only under "All",
// among everything else. A row whose lock went stale carries Release right here.
//
// T2259: Waiting lists only what can still be applied -- the server checks every
// waiting proposal against the structure on this read, closes the ones already in
// place (superseded by `system`) and moves the ones in conflict to Needs attention.
// Each waiting row says which it is (FreshnessChip).
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Sparkles, Unlock } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { listProposals, rowsOf } from '../api/aiBuilder';
import { releaseStored } from '../state/aiProposalActions';
import { actionBtn } from '../components/ProposalReview';
import { canDesign } from '../utils/roles';
import Spinner from '../components/Spinner';
import { ACCENT } from '../constants';
import { StatusChip, FreshnessChip, freshnessText, whoLine, fmtWhen } from '../components/AiProposalBits';

const STATUS_TABS = [
  { id: 'proposed', label: 'Waiting' },
  { id: 'attention', label: 'Needs attention' },
  { id: 'applied', label: 'Applied' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'undone', label: 'Undone' },
  { id: 'superseded', label: 'Superseded' },   // T2247
  { id: '', label: 'All' },
];
const SOURCES = [
  { id: '', label: 'Any source' },
  { id: 'mcp', label: 'Connector (MCP)' },
  { id: 'panel', label: 'Panel' },
  { id: 'assistant', label: 'Assistant' },
];

export default function AiProposalsPage() {
  const { user } = useAuth();
  const [status, setStatus] = useState('proposed');
  const [source, setSource] = useState('');
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState('');
  const [tick, setTick] = useState(0);        // bumped after a Release: re-read the list
  const [releasing, setReleasing] = useState('');

  useEffect(() => {
    let off = false;
    setRows(null); setErr('');
    listProposals({ status, source, limit: 200 })
      .then(r => { if (!off) setRows(rowsOf(r)); })
      .catch(e => { if (!off) { setErr(e?.message || 'Could not load proposals'); setRows([]); } });
    return () => { off = true; };
  }, [status, source, tick]);

  async function release(r) {
    setReleasing(r.id);
    const res = await releaseStored(r);
    setReleasing('');
    if (!res.ok) { setErr(res.message); return; }
    setTick(t => t + 1);
  }

  if (!canDesign(user)) {
    return <div className="p-6 text-sm text-fg-muted">AI proposals are reviewed by a designer or the owner of this workspace.</div>;
  }

  return (
    <div className="h-full overflow-y-auto overscroll-y-contain">
      <div className="p-4 sm:p-6 space-y-4 max-w-5xl mx-auto min-w-0">
        <div className="flex items-center gap-2">
          <Sparkles size={16} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold text-fg">AI proposals</h1>
        </div>
        <p className="text-xs text-fg-muted">
          Changes an AI suggested for this workspace. Nothing here is applied until somebody presses Apply.
        </p>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="flex items-center gap-1 flex-wrap" role="tablist">
            {STATUS_TABS.map(t => (
              <button key={t.id || 'all'} type="button" role="tab" aria-selected={status === t.id}
                onClick={() => setStatus(t.id)}
                className="text-xs px-2.5 py-1 rounded-lg"
                style={{
                  border: '1px solid var(--line, #e5e7eb)',
                  borderBottom: status === t.id ? `2px solid ${ACCENT}` : '1px solid var(--line, #e5e7eb)',
                  fontWeight: status === t.id ? 600 : 400,
                  color: status === t.id ? 'var(--fg)' : 'var(--fg-muted)',
                  background: 'transparent',
                }}>
                {t.label}
              </button>
            ))}
          </div>
          <select value={source} onChange={e => setSource(e.target.value)} aria-label="Source"
            className="text-xs rounded-lg px-2 py-1 ml-auto"
            style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)', color: 'var(--fg)' }}>
            {SOURCES.map(s => <option key={s.id || 'any'} value={s.id}>{s.label}</option>)}
          </select>
        </div>

        {err && <p className="text-xs" style={{ color: 'var(--danger, #dc2626)' }}>{err}</p>}
        {rows === null ? <Spinner /> : rows.length === 0 ? (
          <p className="text-sm text-fg-muted py-6 text-center">No proposals here.</p>
        ) : (
          <ul className="rounded-xl shadow-sm overflow-hidden" data-ai-proposals-list
              style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
            {rows.map((r, i) => (
              <li key={r.id} className="flex items-center min-w-0" data-proposal-row={r.id}
                  style={{ borderTop: i ? '1px solid var(--line, #e5e7eb)' : 'none' }}>
                <Link to={`/ai-proposals/${encodeURIComponent(r.id)}`} className="block px-4 py-3 min-w-0 flex-1 hover:bg-surface-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-sm font-medium text-fg flex-1 min-w-0 truncate">{r.summary || `Proposal #${r.id}`}</span>
                    {r.status === 'proposed' && <FreshnessChip freshness={r.freshness} />}
                    <StatusChip status={r.status} stale={r.stale} />
                  </div>
                  <p className="text-2xs text-fg-muted mt-0.5 truncate">
                    {whoLine(r)} · {fmtWhen(r.created_at)}
                    {r.ops_count != null ? ` · ${r.ops_count} change${r.ops_count === 1 ? '' : 's'}` : ''}
                    {r.status === 'rejected' && r.reject_reason ? ` · “${r.reject_reason}”` : ''}
                    {r.status === 'failed' && r.error ? ` · ${r.error}` : ''}
                    {r.status === 'superseded' && r.superseded_by?.length ? ` · Superseded by ${r.superseded_by.join(', ')}` : ''}
                    {r.status === 'superseded' && r.reject_reason ? ` · ${r.reject_reason}` : ''}
                    {r.status === 'proposed' && r.freshness?.state === 'conflict' && freshnessText(r.freshness)
                      ? ` · Conflict: ${freshnessText(r.freshness)}` : ''}
                  </p>
                </Link>
                {r.stale && (
                  <button type="button" className="text-xs mr-3 shrink-0" data-proposal-release={r.id}
                          title="Nobody has reported on this apply — hand the lock back"
                          style={actionBtn(false, releasing === r.id)} disabled={releasing === r.id}
                          onClick={() => release(r)}>
                    <Unlock size={14} /> {releasing === r.id ? 'Releasing…' : 'Release'}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
