// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ProposalReview.jsx -- T1754 S2: ONE review surface for every AI feature.
//
// WHAT IS ACTUALLY SHARED, and what is not. Four AI features each built their
// own "here is what I propose -- take it or leave it": AiExtractModal (ghost
// values with checkboxes), RichTextAiAssist (a rendered preview with Accept /
// Discard / Regenerate), automations/GenerateDialog (a spec preview and "Create
// draft"), fieldEditor/FormulaPanel (a formula dropped into the editor with
// "Undo AI change"). Four surfaces, four wordings, four spellings of the same
// three buttons -- and a fifth on the way with every new feature.
//
// What they share is the FRAME: a heading that says what is being proposed, a
// risk cue, a busy state, one place errors appear, and the same three actions in
// the same order with the same words. What they do NOT share is the BODY: a
// values diff, rendered HTML, a node list and a formula are genuinely different
// things to look at, and pretending otherwise would produce a component with a
// `kind` switch inside -- which is four components again, wearing one name.
//
// So the body is `children` and the frame is here. The test of whether this
// split is right: adding an AI feature should mean writing a body, not another
// set of buttons.
//
// TWO EXPORTS, because the four features come in two chromes and one component
// serving both would need a `kind` switch -- four components wearing one name
// again. AiExtractModal is a MODAL: it already has a header and a scrolling
// body, and its actions live in a footer. RichTextAiAssist is a POPOVER with
// the review inline. So:
//   ProposalActions  the error line + the three buttons -- the atom both use,
//                    and the thing that was spelled four different ways
//   ProposalReview   the inline frame (heading, risk, body) WITH those actions
// The modal imports the atom into its footer; the popovers take the frame.
//
// ⚠ THIS COMPONENT NEVER WRITES. It renders a proposal and reports what the
// user chose. Applying is state/proposalApply (for the features that write at
// all) and it stays there -- the review must be usable by the features that
// only fill an editor, where there is nothing to apply and the editor owns its
// own undo. A review that also wrote would force those two to invent a write.

import { Sparkles, Check, X, RefreshCw, AlertTriangle } from 'lucide-react';
import { ACCENT } from '../constants';

// Shared with RichTextAiAssist's original wording, deliberately: it had the
// clearest of the four and there is no reason to invent a fifth.
export const actionBtn = (primary, off) => ({
  display: 'inline-flex', alignItems: 'center', gap: 5,
  border: primary ? 'none' : '1px solid var(--line)',
  background: primary ? ACCENT : 'transparent',
  color: primary ? 'var(--accent-fg)' : 'var(--fg-muted)',
  borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '5px 11px', fontWeight: 600,
  cursor: off ? 'not-allowed' : 'pointer', opacity: off ? 0.55 : 1,
  fontFamily: 'inherit',
});

const RISK_COPY = {
  low: null,
  medium: 'Review this before applying.',
  high: 'High risk — this rewrites or removes data. A backup is made first; read the impact before you confirm.',
};

/**
 * The three actions every AI proposal offers, in one order with one wording,
 * plus the ONE place an error appears -- including a partial-apply report from
 * state/proposalApply.describeResult, which lands where the user is already
 * looking rather than in a toast that outlives the dialog.
 *
 * `discardLabel` exists because the modal calls it "Cancel" and the popovers
 * call it "Discard"; the WORDS are the feature's (and its i18n's), the ORDER
 * and the behaviour are not.
 */
export function ProposalActions({
  busy = false, error = '', canApply = true, applyLabel = 'Apply',
  discardLabel = 'Discard', onApply, onDiscard, onRefine, refineLabel = 'Regenerate',
  busyLabel = 'Working…',
}) {
  return (
    <>
      {error && (
        <span className="text-2xs" role="alert"
              style={{ display: 'flex', alignItems: 'flex-start', gap: 5, color: 'var(--danger, #dc2626)' }}>
          <AlertTriangle size={12} style={{ flexShrink: 0, marginTop: 1 }} />
          {error}
        </span>
      )}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <button type="button" onClick={onApply} disabled={busy || !canApply}
                className="text-xs" style={actionBtn(true, busy || !canApply)}>
          {busy ? <RefreshCw size={14} className="animate-spin" /> : <Check size={14} />}
          {busy ? busyLabel : applyLabel}
        </button>
        <button type="button" onClick={onDiscard} disabled={busy}
                className="text-xs" style={actionBtn(false, busy)}>
          <X size={14} /> {discardLabel}
        </button>
        {onRefine && (
          <button type="button" onClick={onRefine} disabled={busy}
                  title="Generate another version"
                  className="text-xs" style={{ ...actionBtn(false, busy), marginLeft: 'auto' }}>
            <RefreshCw size={14} /> {refineLabel}
          </button>
        )}
      </div>
    </>
  );
}


/**
 * @param {string}   title        what is being proposed ("AI fill", "Draft automation")
 * @param {string}   summary      one line under the title; optional
 * @param {'low'|'medium'|'high'} risk  how loud the frame is. NOT a permission:
 *                                permission is the endpoint's, always.
 * @param {boolean}  busy         a call is in flight
 * @param {string}   error        shown in the one place errors appear
 * @param {boolean}  canApply     the primary action is available
 * @param {string}   applyLabel   "Apply" / "Create draft" / "Accept"
 * @param {func}     onApply      required
 * @param {func}     onDiscard    required
 * @param {func}     onRefine     optional -- "Regenerate". Absent = no button.
 * @param {node}     children     the body: the diff / preview / list
 * @param {node}     footNote     small print under the actions; optional
 */
export default function ProposalReview({
  title, summary, risk = 'low', busy = false, error = '',
  canApply = true, applyLabel = 'Apply', onApply, onDiscard, onRefine,
  refineLabel = 'Regenerate', children, footNote,
}) {
  const riskNote = RISK_COPY[risk] || null;
  return (
    <div data-proposal-review style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
        <Sparkles size={12} style={{ color: ACCENT, flexShrink: 0, alignSelf: 'center' }} />
        <span className="text-xs" style={{ fontWeight: 600 }}>{title}</span>
        {summary && (
          <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>{summary}</span>
        )}
      </div>

      {riskNote && (
        <span className="text-2xs"
              style={{ display: 'flex', alignItems: 'flex-start', gap: 5, color: 'var(--fg-muted)' }}>
          <AlertTriangle size={12} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
          {riskNote}
        </span>
      )}

      {/* The body. Whatever the feature needs the user to actually look at. */}
      {children}

      <ProposalActions
        busy={busy} error={error} canApply={canApply} applyLabel={applyLabel}
        onApply={onApply} onDiscard={onDiscard} onRefine={onRefine} refineLabel={refineLabel} />

      {footNote && (
        <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>{footNote}</span>
      )}
    </div>
  );
}
