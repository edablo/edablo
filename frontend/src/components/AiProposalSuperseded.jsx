// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiProposalSuperseded.jsx -- T2247: "this proposal was replaced by a newer one".
//
// Two pieces for the review page (pages/AiProposalPage):
//   SupersedeOffer -- on a WAITING proposal, when a later proposal (anybody's) carries
//     some of the same changes, or when the last Apply changed nothing: says so and
//     offers "Close as superseded". The server closes automatically only what the SAME
//     connector fully replaced (backend/proposal_supersede.py); a partial overlap, or
//     somebody else's proposal, is a person's call -- this is where they make it.
//   SupersededBy -- on a proposal that IS superseded: which proposals replaced it.
import { Link } from 'react-router-dom';
import { Layers } from 'lucide-react';
import { actionBtn } from './ProposalReview';
import { STATUS_COPY } from './AiProposalBits';

const box = { background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' };

function PrpLink({ id }) {
  return <Link to={`/ai-proposals/${encodeURIComponent(id)}`} className="underline">{id}</Link>;
}

function PrpList({ items }) {
  return items.map((o, i) => (
    <span key={o.id}>
      {i > 0 ? ', ' : ''}<PrpLink id={o.id} />
      {o.status ? ` (${(STATUS_COPY[o.status] || o.status).toLowerCase()})` : ''}
    </span>
  ));
}

/** `overlaps` = the answer of GET .../overlaps ({total, covered, overlaps[]}) or null;
 *  `lastAttemptFailed` = the row is `proposed` again after an Apply that changed nothing. */
export function SupersedeOffer({ overlaps, lastAttemptFailed = false, busy = false, error = '', onClose }) {
  const list = overlaps?.overlaps || [];
  if (!list.length && !lastAttemptFailed) return null;
  const shared = Math.min(overlaps?.total || 0, list.reduce((n, o) => Math.max(n, o.shared || 0), 0));
  return (
    <section className="rounded-xl shadow-sm p-4 min-w-0 space-y-2" style={box} data-proposal-overlap={list.length ? (overlaps.covered ? 'covered' : 'partial') : 'last-attempt'}>
      <div className="flex items-start gap-2 min-w-0">
        <Layers size={14} className="shrink-0 mt-0.5 text-fg-muted" />
        <p className="text-sm text-fg min-w-0" style={{ overflowWrap: 'anywhere' }}>
          {list.length > 0 && overlaps.covered && (
            <>All of these changes are also in <PrpList items={list} />. This proposal is probably no longer needed.</>
          )}
          {list.length > 0 && !overlaps.covered && (
            <>Part of these changes{overlaps.total > 1 && shared ? ` (at least ${shared} of ${overlaps.total})` : ''} is
              in <PrpList items={list} />. If the rest is no longer wanted, close this proposal.</>
          )}
          {!list.length && (
            <>The last Apply changed nothing. If these changes are already in place, close this proposal instead of applying it again.</>
          )}
        </p>
      </div>
      {error && <p className="text-2xs" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{error}</p>}
      <button type="button" className="text-xs" style={actionBtn(false, busy)} disabled={busy}
              onClick={() => onClose(list.map(o => o.id))} data-proposal-supersede>
        {busy ? 'Closing…' : 'Close as superseded'}
      </button>
    </section>
  );
}

export function SupersededBy({ ids }) {
  const list = (Array.isArray(ids) ? ids : []).map(id => ({ id }));
  return (
    <section className="rounded-xl shadow-sm p-4 min-w-0" style={box} data-proposal-superseded-by>
      <p className="text-sm text-fg" style={{ overflowWrap: 'anywhere' }}>
        {list.length
          ? <>Superseded by <PrpList items={list} /> — a newer proposal carries these changes.</>
          : <>Closed as superseded — its changes were already in place.</>}
      </p>
    </section>
  );
}
