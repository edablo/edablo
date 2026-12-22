// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiProposalBits.jsx -- T2073: the small pieces the AI proposal list,
// the review page and the page strip share (status words, "who asked", the chip).
import { Check, TriangleAlert, CircleHelp } from 'lucide-react';
import { ACCENT } from '../constants';

export const STATUS_COPY = {
  proposed: 'Waiting for review', applying: 'Being applied', applied: 'Applied',
  failed: 'Failed', rejected: 'Rejected', undone: 'Undone', superseded: 'Superseded',   // T2247
};

export function whoLine(row) {
  const by = row?.instance ? `AI (${row.instance})` : ((row?.source === 'panel' || row?.source === 'assistant') ? 'AI in the panel' : 'AI');
  const req = row?.created_by ? ` at the request of ${row.created_by}` : '';
  return `${by}${req}`;
}

export function fmtWhen(ts) {
  if (!ts) return '';
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? String(ts) : d.toLocaleString();
}

// `stale` (T2146): an `applying` row nobody has reported on for
// ai_proposals.APPLYING_STALE_MINUTES -- a closed tab, not work in progress.
export function StatusChip({ status, stale = false }) {
  const stuck = status === 'applying' && stale;
  const tone = status === 'applied' ? 'var(--success, #16a34a)'
    : (status === 'failed' || status === 'rejected' || stuck) ? 'var(--danger, #dc2626)'
    : status === 'proposed' ? ACCENT : 'var(--fg-muted)';
  return (
    <span className="text-2xs font-semibold rounded-full px-2 py-0.5 shrink-0"
          style={{ border: `1px solid ${tone}`, color: tone }}>
      {stuck ? 'Stuck while applying' : (STATUS_COPY[status] || status)}
    </span>
  );
}


// T2259: can a WAITING proposal still be applied? The server checks it against the
// structure on every read (backend/proposal_freshness.py, a dry read -- no op runs):
// `applicable`, `conflict` (with reasons; the row is shown under Needs attention,
// never closed on its own) or `unknown` (left in Waiting: in doubt, nothing is hidden).
// A proposal whose changes are all in place never reaches here: it is closed as
// superseded by `system`.
const FRESH = {
  applicable: { label: 'Can be applied', tone: 'var(--success, #16a34a)', Icon: Check },
  conflict: { label: 'Conflict', tone: 'var(--danger, #dc2626)', Icon: TriangleAlert },
  unknown: { label: 'Cannot check', tone: 'var(--fg-muted)', Icon: CircleHelp },
};

export function freshnessText(freshness) {
  const reasons = (freshness?.reasons || []).filter(Boolean);
  return reasons.length ? reasons.join('; ') : '';
}

export function FreshnessChip({ freshness, withReason = false }) {
  const f = FRESH[freshness?.state];
  if (!f) return null;
  const why = freshnessText(freshness);
  const { Icon } = f;
  return (
    <span className="text-2xs font-semibold rounded-full px-2 py-0.5 inline-flex items-center gap-1 min-w-0"
          data-proposal-freshness={freshness.state} title={why || undefined}
          style={{ border: `1px solid ${f.tone}`, color: f.tone, maxWidth: withReason ? '100%' : undefined }}>
      <Icon size={12} className="shrink-0" />
      <span className={withReason ? 'min-w-0' : 'shrink-0'} style={withReason ? { overflowWrap: 'anywhere' } : undefined}>
        {f.label}{withReason && why && freshness.state === 'conflict' ? `: ${why}` : ''}
      </span>
    </span>
  );
}
