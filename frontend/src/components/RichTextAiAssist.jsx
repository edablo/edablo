// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RichTextAiAssist.jsx
// AI writing assistant popover for RichTextEditor. ONE entry point (the
// Sparkles button in the editor toolbar): preset quick-actions that rewrite
// the existing content + a free-prompt box for anything else (and for writing
// new content when the field is empty). The model's output is shown as a
// PROPOSAL (rendered preview) with Accept / Discard / Regenerate — nothing
// touches the field until the user accepts. Mirrors the formula AI assist
// (Sparkles, Ctrl/Cmd+Enter, busy state) for a consistent panel-wide feel.
//
// Reuse, no new mechanics: SmartPortal for anchoring/click-away, useEscapeKey
// for Escape, RichTextPreview for the proposal render (same mdToHtml/DOMPurify
// pipeline as every other rich-text value), apiPost for the call.
import { useRef, useState, useCallback } from 'react';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { apiPost } from '../api/client';
import { RichTextPreview } from './RichTextCell';
import { ACCENT } from '../constants';
import { Sparkles, X } from 'lucide-react';
import { ProposalActions } from './ProposalReview';   // T1754 S4

// Preset quick-actions. Each prefills + auto-runs an instruction that operates
// on the existing content — so the common "improve what's here" case is one
// click, no typing. Disabled when the field is empty (nothing to rewrite).
const PRESETS = [
  { key: 'improve',      label: 'Improve',           instr: 'Improve the writing: clarity, flow and word choice. Keep the meaning and every concrete value (numbers, codes, names, prices) unchanged.' },
  { key: 'grammar',      label: 'Fix grammar',       instr: 'Fix spelling, grammar and punctuation only. Do not change the wording, tone or meaning beyond what is needed for correctness.' },
  { key: 'professional', label: 'More professional', instr: 'Rewrite in a more professional, business-appropriate tone. Keep the meaning and every concrete value unchanged.' },
  { key: 'shorten',      label: 'Shorten',           instr: 'Make the content more concise while keeping all key information and concrete values.' },
];

const stripTags = (h) => String(h || '').replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim();

export default function RichTextAiAssist({ anchorRef, getContent, onAccept, onClose }) {
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [proposal, setProposal] = useState(null);   // HTML string | null
  const lastInstrRef = useRef('');                   // for Regenerate

  const hasContent = !!stripTags(getContent ? getContent() : '');

  useEscapeKey(onClose, true);

  const run = useCallback(async (instruction) => {
    const instr = (instruction || '').trim();
    if (!instr || busy) return;
    lastInstrRef.current = instr;
    setBusy(true); setErr(''); setProposal(null);
    try {
      const content = getContent ? getContent() : '';
      const r = await apiPost('/api/ai/text-assist', { instruction: instr, content });
      if (r?.html) setProposal(r.html);
      else setErr('No result — try rephrasing.');
    } catch (e) {
      setErr(e?.message || 'AI assist failed');
    } finally {
      setBusy(false);
    }
  }, [busy, getContent]);

  const chipStyle = (off) => ({
    display: 'inline-flex', alignItems: 'center',
    border: '1px solid ' + (off ? 'var(--line)' : 'rgb(var(--accent-rgb) / 0.5)'),
    background: off ? 'transparent' : '#fff7ed',
    color: off ? 'var(--fg-faint)' : '#9a3412',
    borderRadius: 999, padding: '3px 10px', fontWeight: 600,
    cursor: off ? 'not-allowed' : 'pointer', opacity: off ? 0.55 : 1,
    fontFamily: 'inherit', whiteSpace: 'nowrap',
  });

  const actionBtn = (primary, off) => ({
    display: 'inline-flex', alignItems: 'center', gap: 5,
    border: primary ? 'none' : '1px solid var(--line)',
    background: primary ? ACCENT : 'transparent',
    color: primary ? 'var(--accent-fg)' : 'var(--fg-muted)',
    borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '5px 11px', fontWeight: 600,
    cursor: off ? 'not-allowed' : 'pointer', opacity: off ? 0.55 : 1,
    fontFamily: 'inherit',
  });

  return (
    <SmartPortal anchor={anchorRef} placement="bottom-start" zIndex={9600} onClose={onClose}>
      <div data-dropdown-keep
        style={{
          width: 360, maxWidth: 'var(--overlay-max-w)',
          background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(12px * var(--radius-factor, 1))',
          boxShadow: 'var(--shadow-menu)', overflow: 'hidden',
          fontFamily: 'inherit',
        }}>

        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '9px 12px',
                      borderBottom: '1px solid var(--surface-2, #eee)' }}>
          <Sparkles size={14} style={{ color: ACCENT, flexShrink: 0 }} />
          <span className="text-xs" style={{ fontWeight: 600, color: 'var(--fg)', flex: 1 }}>AI assist</span>
          <button type="button" onClick={onClose}
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)',
                     padding: 2, lineHeight: 0, borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <X size={14} />
          </button>
        </div>

        {/* Body */}
        <div style={{ padding: '11px 12px', display: 'flex', flexDirection: 'column', gap: 9 }}>

          {/* Preset quick-actions (rewrite existing) */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {PRESETS.map(p => (
              <button key={p.key} type="button" disabled={!hasContent || busy}
                title={hasContent ? p.instr : 'Add some text first'}
                onClick={() => run(p.instr)} className="text-2xs" style={chipStyle(!hasContent || busy)}>
                {p.label}
              </button>
            ))}
          </div>

          {/* Free prompt */}
          <textarea value={prompt} onChange={e => setPrompt(e.target.value)} rows={2}
            autoFocus
            placeholder={hasContent
              ? 'Or tell the assistant what to do… (e.g. "translate to English", "add a closing line")'
              : 'Describe what to write… (e.g. "a short professional quote intro")'}
            onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(prompt); } }}
            className="text-xs" style={{ width: '100%', resize: 'vertical', minHeight: 46, padding: '7px 9px',
                     border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)',
                     color: 'var(--fg)', outline: 'none', fontFamily: 'inherit', lineHeight: 1.4 }} />

          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <button type="button" onClick={() => run(prompt)} disabled={busy || !prompt.trim()}
              className="text-xs" style={actionBtn(true, busy || !prompt.trim())}>
              <Sparkles size={14} /> {busy ? 'Generating…' : 'Generate'}
            </button>
            <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>⌘/Ctrl + Enter</span>
          </div>

          {err && <span className="text-2xs" style={{ color: '#dc2626' }}>{err}</span>}

          {/* Proposal — rendered, with Accept / Discard / Regenerate */}
          {proposal !== null && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, borderTop: '1px solid var(--surface-2, #eee)',
                          paddingTop: 9 }}>
              <span className="text-2xs" style={{ fontWeight: 700, color: 'var(--fg-faint)',
                             textTransform: 'uppercase', letterSpacing: '0.04em' }}>Proposal</span>
              <div style={{ maxHeight: 220, overflowY: 'auto', padding: '8px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                            background: 'var(--canvas)', border: '1px solid var(--line)' }}>
                <RichTextPreview value={proposal} />
              </div>
              {/* T1754 S4: the same three actions every AI feature offers, from
                  one place. This one WRITES NOTHING -- Accept hands the HTML to
                  the caller, which saves it through the ordinary rich-text path
                  (mdToHtml/DOMPurify, then a permission-checked PATCH). So it
                  takes the shared REVIEW and not state/proposalApply: there is
                  no op to run, and the editor already owns the undo. Giving it
                  a proposal-level undo step would mean two Ctrl+Z presses for
                  one change. */}
              <ProposalActions
                busy={busy}
                applyLabel="Accept"
                onApply={() => onAccept?.(proposal)}
                onDiscard={() => { setProposal(null); setErr(''); }}
                onRefine={() => run(lastInstrRef.current)}
              />
            </div>
          )}
        </div>
      </div>
    </SmartPortal>
  );
}
