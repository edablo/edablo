// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiProposalNotifier.jsx -- T2073 (AI Builder E): "a new AI proposal is waiting".
//
// The customer's Claude proposes through the connector (edablo_propose, T2072)
// while the owner may have the panel open; this puts a toast with a Review
// button in front of them within seconds. Mounted once, in Layout.
//
// T2149: the new-proposal signal comes over the global SSE stream (`proposal`, via
// useAppSSE) and only then does this ask; the 5 s poll cost 720 requests per hour per
// tab at zero activity. The poll stays at POLL_MS as the fallback, because the stream
// reaches one process: a proposal created through LIVE is not heard by a tab on the
// beta build sharing the same table. It is cheap by construction:
//   - only for a designer/owner (canDesign) -- nobody else may review;
//   - only while the tab is VISIBLE -- a background tab asks nothing, and asks at once
//     on coming back, and after the stream reconnects;
//   - stops for good on 404/403 -- an older backend, or a workspace without it.
// The FIRST answer only seeds what is already pending: opening the panel must
// not toast ten proposals from last week, only ones that arrive while it is open.
import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { listProposals, rowsOf } from '../api/aiBuilder';
import { canDesign } from '../utils/roles';
import { setPendingProposals } from '../state/aiProposalPending';   // T2150 (Ś-5)
import { whoLine } from './AiProposalBits';
import { AI_PROPOSAL_EVENT, CONNECTION_RESTORED } from '../hooks/useAppSSE';
import { AFTER_BOOT_MS } from '../state/afterBoot';

export const POLL_MS = 60000;

export default function AiProposalNotifier() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const seenRef = useRef(null);   // Set of ids already known; null = not seeded yet
  const allowed = canDesign(user);

  useEffect(() => {
    if (!allowed) return undefined;
    let stopped = false;
    let timer = null;
    let busy = false;
    let again = false;
    const tick = async () => {
      if (stopped) return;
      if (busy) { again = true; return; }   // a signal during a request asks once more after it
      busy = true;
      if (timer) { clearTimeout(timer); timer = null; }
      if (document.visibilityState === 'visible') {
        try {
          const rows = rowsOf(await listProposals({ status: 'proposed', limit: 20 }));
          setPendingProposals(rows.length);
          if (seenRef.current == null) {
            seenRef.current = new Set(rows.map(r => r.id));
            // T2150 (Ś-5): proposals that were already waiting get ONE summary toast,
            // not one each -- a proposal filed while the tab was closed was otherwise
            // never announced at all.
            if (rows.length) {
              window.dispatchEvent(new CustomEvent('edablo:toast', { detail: {
                message: rows.length === 1 ? 'An AI proposal is waiting for your review' : `${rows.length} AI proposals are waiting for your review`,
                type: 'success',
                action: { label: 'Review', run: () => navigate(rows.length === 1 ? `/ai-proposals/${encodeURIComponent(rows[0].id)}` : '/ai-proposals') },
              } }));
            }
          } else {
            for (const r of rows) {
              if (seenRef.current.has(r.id)) continue;
              seenRef.current.add(r.id);
              // T2108 (the maintainer 2026-10-30): the in-panel assistant already shows its
              // own proposal as a card in the chat; a toast on top of it covered
              // that card's "See preview". Connector and other people's proposals
              // still toast.
              if (r.source === 'assistant' && r.created_by && r.created_by === user?.email) continue;
              window.dispatchEvent(new CustomEvent('edablo:toast', { detail: {
                message: `New AI proposal from ${whoLine(r)}${r.summary ? `: ${r.summary}` : ''}`,
                type: 'success',
                action: { label: 'Review', run: () => navigate(`/ai-proposals/${encodeURIComponent(r.id)}`) },
              } }));
            }
          }
        } catch (e) {
          if (e?.status === 404 || e?.status === 403) { stopped = true; return; }
          // Anything else (offline, a 5xx) is the next tick's problem; the
          // offline overlay already tells the user the server is away.
        }
      }
      busy = false;
      if (stopped) return;
      if (again) { again = false; tick(); return; }
      timer = setTimeout(tick, POLL_MS);
    };
    const onVisible = () => { if (document.visibilityState === 'visible') tick(); };
    // T2494: a proposal applied or undone (here, in another tab, or by the connector) can change the draft menu.
    // Nothing said so, and a page Claude had just added was missing from the menu until a reload.
    const onProposal = () => { tick(); window.dispatchEvent(new CustomEvent('edablo:menu-changed')); };
    window.addEventListener(AI_PROPOSAL_EVENT, onProposal);
    window.addEventListener(CONNECTION_RESTORED, tick);
    document.addEventListener('visibilitychange', onVisible);
    timer = setTimeout(tick, AFTER_BOOT_MS);   // T2525: the page's own requests go first
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      window.removeEventListener(AI_PROPOSAL_EVENT, onProposal);
      window.removeEventListener(CONNECTION_RESTORED, tick);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [allowed, navigate, user?.email]);

  return null;
}
