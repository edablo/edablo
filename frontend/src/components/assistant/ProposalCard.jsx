// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/ProposalCard.jsx -- T2108 (AI Builder G3): a proposal
// the assistant prepared, shown inside the conversation.
//
// The card does NOT apply anything -- the model never does (T1754, T2106), and
// neither does the chat. "Review" opens THE review screen of T2073
// (/ai-proposals/<id>), the same one a connector proposal lands on: render of the
// draft, Apply / Reject, Undo from history. One screen, two doors.
//
// The status shown is read from the proposal itself (GET /api/ai-builder/
// proposals/<id>), not from the conversation, so after Apply or Reject on the
// review screen the card says so -- on return to a page (location change), on the
// tab regaining focus, whenever the panel reopens (the card remounts), and while
// the review screen of this very proposal is open (see REVIEW_POLL_MS).
import { useEffect, useRef, useState, useCallback } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Sparkles, ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getProposal } from '../../api/aiBuilder';
import { StatusChip } from '../AiProposalBits';

const REVIEW_POLL_MS = 3000;

export default function ProposalCard({ proposal, onNavigate }) {
  const { t } = useTranslation('assistant');
  const navigate = useNavigate();
  const loc = useLocation();
  const [live, setLive] = useState(null);
  const id = proposal?.id;
  // T2162: no setState after unmount -- a getProposal answer that lands after the
  // card is gone is dropped (the chat can unmount it mid-request).
  const aliveRef = useRef(true);
  useEffect(() => { aliveRef.current = true; return () => { aliveRef.current = false; }; }, []);

  const refresh = useCallback(() => {
    if (!id) return;
    // The row itself, as the review page reads it. NOT `p.proposal`: that key is
    // the proposal's ops payload and carries no status (measured on beta: the
    // card stayed "Waiting for review" after Apply because it read that one).
    getProposal(id).then(p => { if (aliveRef.current) setLive(p); }).catch(() => { /* the card keeps what the chat said */ });
  }, [id]);

  useEffect(() => { refresh(); }, [refresh, loc.key]);
  useEffect(() => {
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [refresh]);
  // Undo / Reject on the review screen re-read the proposal IN PLACE -- no route
  // change, no event -- so while that screen shows THIS proposal the card asks
  // again every few seconds. Scoped to that one page: a long conversation does
  // not turn into N pollers everywhere else.
  const onItsPage = !!id && loc.pathname.endsWith(`/ai-proposals/${encodeURIComponent(id)}`);
  useEffect(() => {
    if (!onItsPage) return undefined;
    const t = setInterval(() => { if (document.visibilityState === 'visible') refresh(); }, REVIEW_POLL_MS);
    return () => clearInterval(t);
  }, [onItsPage, refresh]);

  if (!id) return null;
  const status = live?.status || proposal.status || 'proposed';
  const summary = live?.summary || proposal.summary || t('card.fallbackSummary');
  const will = Array.isArray(proposal.will) ? proposal.will.slice(0, 4) : [];

  const open = () => {
    onNavigate?.();
    navigate(`/ai-proposals/${encodeURIComponent(id)}`);
  };

  return (
    <div data-assistant-proposal={id}
         className="border border-line rounded-xl bg-surface px-3 py-2.5 flex flex-col gap-2"
         style={{ maxWidth: '92%' }}>
      <div className="flex items-center gap-2">
        <Sparkles size={14} className="text-accent flex-shrink-0" />
        <span className="text-xs text-fg-muted flex-1">{t('card.proposal')}</span>
        <StatusChip status={status} />
      </div>
      <div className="text-sm text-fg font-medium break-words">{summary}</div>
      {will.length > 0 && (
        <ul className="text-xs text-fg-2 list-disc pl-5 space-y-0.5">
          {will.map((w, i) => <li key={i} className="break-words">{w}</li>)}
        </ul>
      )}
      <div className="flex items-center gap-2">
        <button onClick={open} data-assistant-review={id} data-tap="1"
          className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg bg-accent text-accent-fg hover:bg-accent-strong">
          {status === 'proposed' ? t('card.seePreview') : t('card.open')} <ArrowRight size={12} />
        </button>
        {status === 'proposed' && (
          <span className="text-xs text-fg-muted">{t('card.nothingChanges')}</span>
        )}
        {status === 'applied' && (
          <span className="text-xs text-fg-muted">{t('card.appliedNote')}</span>
        )}
      </div>
    </div>
  );
}
