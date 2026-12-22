// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiProposalApproval.jsx -- T2476 (R2-43): "Approve for the assistant".
//
// A high-risk proposal made through a connector is applied by that connector only after
// a PERSON approved it here. Until T2476 the connector confirmed by sending the object's
// name back -- a name it had just read from edablo, so an assistant steered by text in a
// record could confirm itself. The approval is the step outside the assistant's channel:
// it is given on this page by somebody signed in, lasts APPROVAL_MINUTES on the server
// and is good for ONE apply. Applying on the page itself (the button above) is unchanged.
import { ShieldCheck } from 'lucide-react';
import { actionBtn } from './ProposalReview';

/** The approval still good for the connector, or null. */
export function liveApproval(row, now = Date.now()) {
  const a = row?.approval;
  if (!a || a.used_at) return null;
  const until = new Date(a.expires_at).getTime();
  return Number.isFinite(until) && until > now ? a : null;
}

function hhmm(ts) {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/** `canApprove` = the same condition as Apply (name typed, switch on, not previewing). */
export function ConnectorApproval({ row, busy = false, canApprove = false, onApprove }) {
  if (!row?.token_id) return null;
  const live = liveApproval(row);
  return (
    <div className="space-y-1 pt-2" style={{ borderTop: '1px solid var(--line, #e5e7eb)' }} data-connector-approval={live ? 'approved' : 'waiting'}>
      {live ? (
        <p className="text-xs text-fg flex items-start gap-1">
          <ShieldCheck size={14} className="shrink-0 mt-0.5" />
          <span>
            Approved for the assistant by {live.by || 'a person'} until {hhmm(live.expires_at)}.
            It can apply this change once — go back to the chat and tell it to continue.
          </span>
        </p>
      ) : (
        <>
          <p className="text-2xs text-fg-muted">
            This proposal came from an assistant (connector). It cannot apply a high-risk change by itself:
            either apply it here, or approve it and the assistant applies it — the approval lasts 15 minutes and one apply.
          </p>
          <button type="button" className="text-xs" style={actionBtn(false, busy || !canApprove)}
                  disabled={busy || !canApprove} onClick={onApprove} data-approve-for-assistant>
            <ShieldCheck size={14} /> {busy ? 'Approving…' : 'Approve for the assistant'}
          </button>
        </>
      )}
    </div>
  );
}
