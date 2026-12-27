// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/RecordTextAi.jsx -- T2651: AI writes the Text of a
// record card from the designer's own words.
//
// The formula assist's flow (fieldEditor/FormulaPanel: Sparkles, describe,
// Generate, "Undo AI change", Explain) with RichTextAiAssist's review: the answer
// is a PROPOSAL, and nothing changes on the card before Accept. The proposal shows
// first what the card will say for the record open in the designer -- composed by
// the host's own `tokenPreview`, the resolver the card uses -- and below it the
// text with its tokens.
//
// The server has already checked the text (backend/record_text_ai.check_text):
// what arrives here either is a text whose every field, function and condition
// exists, or is a `problem` sentence and no text at all.
//
// Three pieces because CommonFields needs them in three places: the hook holds
// the state, RecordTextAiHeader sits on the Description caption line, and
// RecordTextAiPanel under the editor.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Sparkles, BookOpen, Undo2, AlertTriangle } from 'lucide-react';
import { apiPost } from '../../api/client';
import InlineMd from '../InlineMd';
import { ProposalActions } from '../ProposalReview';

const AI_TIMEOUT_MS = 60000;   // a model call outlives apiPost's 15 s default

export function useRecordTextAi({ tableId, text, onAccept }) {
  const { t } = useTranslation('wcp');
  const [open, setOpen] = useState(false);
  const [desc, setDesc] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [problem, setProblem] = useState('');
  const [proposal, setProposal] = useState(null);     // { text, explanation } | null
  const [prev, setPrev] = useState(null);             // the text before the accepted AI change
  const [note, setNote] = useState('');
  const [explainBusy, setExplainBusy] = useState(false);
  const [explainText, setExplainText] = useState('');
  const lastDesc = useRef('');
  const accepted = useRef(null);                      // the AI text as accepted; null = nothing to undo
  const cur = String(text ?? '');

  // An explanation describes ONE text; the moment the text changes it is stale.
  // The same for "Undo AI change": after typing by hand it would also drop what was typed.
  useEffect(() => {
    setExplainText('');
    if (accepted.current !== null && cur !== accepted.current) { accepted.current = null; setPrev(null); setNote(''); }
  }, [cur]);

  const run = useCallback(async (words) => {
    const d = String(words ?? '').trim();
    if (!d || busy || !tableId) return;
    lastDesc.current = d;
    setBusy(true); setErr(''); setProblem(''); setProposal(null);
    try {
      const r = await apiPost('/api/ai/record-text-assist',
        { tableId: Number(tableId), description: d, currentText: cur }, { timeoutMs: AI_TIMEOUT_MS });
      if (r?.text) setProposal({ text: r.text, explanation: r.explanation || '' });
      else setProblem(r?.problem || t('commonFields.aiNoResult'));
    } catch (e) {
      setErr(e?.message || t('commonFields.aiFailed'));
    } finally {
      setBusy(false);
    }
  }, [busy, tableId, cur, t]);

  const accept = useCallback(() => {
    if (!proposal) return;
    accepted.current = proposal.text;
    setPrev(cur);
    setNote(proposal.explanation);
    onAccept(proposal.text);
    setProposal(null); setOpen(false); setDesc('');
  }, [proposal, cur, onAccept]);

  const discard = useCallback(() => { setProposal(null); setErr(''); setProblem(''); }, []);

  const undo = useCallback(() => {
    if (prev === null) return;
    accepted.current = null;
    onAccept(prev);
    setPrev(null); setNote('');
  }, [prev, onAccept]);

  const explain = useCallback(async () => {
    if (!cur.trim() || explainBusy || !tableId) return;
    setExplainBusy(true); setExplainText('');
    try {
      const r = await apiPost('/api/ai/record-text-explain',
        { tableId: Number(tableId), text: cur }, { timeoutMs: AI_TIMEOUT_MS });
      setExplainText(r?.explanation || t('commonFields.aiExplainFailed'));
    } catch (e) {
      setExplainText(`${t('commonFields.aiExplainFailed')} ${e?.message || ''}`.trim());
    } finally {
      setExplainBusy(false);
    }
  }, [cur, explainBusy, tableId, t]);

  return {
    hasText: !!cur.trim(), open, toggle: () => { setOpen(o => !o); setErr(''); },
    desc, setDesc, busy, err, problem, proposal, prev, note,
    run, regenerate: () => run(lastDesc.current), accept, discard, undo,
    explain, explainBusy, explainText,
  };
}

// On the Description caption line, right side: Explain (only with a text) + AI assist.
export function RecordTextAiHeader({ ai }) {
  const { t } = useTranslation('wcp');
  return (
    <div className="flex items-center gap-2.5">
      {ai.hasText && (
        <button type="button" onClick={ai.explain} disabled={ai.explainBusy} title={t('commonFields.aiExplainTitle')}
          data-record-text-ai="explain"
          className={'flex items-center gap-1 text-xs font-medium text-fg-muted hover:text-fg transition-colors ' + (ai.explainBusy ? 'opacity-50 cursor-not-allowed' : '')}>
          <BookOpen size={14} /> {ai.explainBusy ? t('commonFields.aiExplaining') : t('commonFields.aiExplain')}
        </button>
      )}
      <button type="button" onClick={ai.toggle} data-record-text-ai="toggle"
        className="flex items-center gap-1 text-xs font-semibold text-accent hover:text-accent-strong transition-colors">
        <Sparkles size={14} /> {t('commonFields.aiAssist')}
      </button>
    </div>
  );
}

// Under the editor: the request box, the proposal, the explanation, the undo line.
// `tokenPreview(text) -> composed text` for the record open in the designer, or
// null when the designer has no record to show.
export function RecordTextAiPanel({ ai, tokenPreview = null }) {
  const { t } = useTranslation('wcp');
  const p = ai.proposal;
  const composed = p && tokenPreview ? tokenPreview(p.text) : null;
  return (
    <>
      {ai.open && (
        <div data-record-text-ai="panel" className="mt-1 space-y-2 rounded-lg border border-line bg-surface px-2 py-2">
          <div className="text-2xs text-fg-muted">{ai.hasText ? t('commonFields.aiDescribeEdit') : t('commonFields.aiDescribeNew')}</div>
          <textarea value={ai.desc} onChange={e => ai.setDesc(e.target.value)} rows={3}
            placeholder={ai.hasText ? t('commonFields.aiPlaceholderEdit') : t('commonFields.aiPlaceholderNew')}
            onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); ai.run(ai.desc); } }}
            className="w-full text-xs rounded-lg border border-line bg-canvas text-fg px-2 py-1.5 outline-none focus:border-accent resize-y leading-snug" />
          {!p && (
            <div className="flex justify-end">
              <button type="button" onClick={() => ai.run(ai.desc)} disabled={ai.busy || !ai.desc.trim()}
                data-record-text-ai="generate"
                className={'flex items-center gap-1.5 text-xs font-semibold rounded-lg px-3 py-1.5 bg-accent text-accent-fg transition-opacity ' + ((ai.busy || !ai.desc.trim()) ? 'opacity-55 cursor-not-allowed' : '')}>
                <Sparkles size={14} /> {ai.busy ? t('commonFields.aiGenerating') : t('commonFields.aiGenerate')}
              </button>
            </div>
          )}
          {ai.err && <div className="text-2xs text-danger leading-snug" role="alert">{ai.err}</div>}
          {ai.problem && (
            <div data-record-text-ai="problem" className="flex items-start gap-1.5 text-2xs text-fg-2 leading-snug" role="status">
              <AlertTriangle size={12} className="text-accent flex-shrink-0 mt-0.5" />
              <span>{ai.problem}</span>
            </div>
          )}
          {p && (
            <div data-record-text-ai="proposal" className="space-y-2 border-t border-line pt-2">
              <div className="text-2xs font-bold text-fg-faint uppercase tracking-wide">{t('commonFields.aiProposal')}</div>
              {tokenPreview ? (
                <div className="text-2xs leading-snug rounded-lg border border-line bg-canvas px-2 py-1.5">
                  <div className="text-fg-faint mb-0.5">{t('commonFields.aiForOpenRecord')}</div>
                  <div data-record-text-ai="composed" className="text-fg whitespace-pre-wrap break-words">{composed ? <InlineMd value={composed} /> : '—'}</div>
                </div>
              ) : (
                <div className="text-2xs text-fg-muted leading-snug">{t('commonFields.aiNoSample')}</div>
              )}
              <div className="text-2xs leading-snug rounded-lg border border-line bg-canvas px-2 py-1.5">
                <div className="text-fg-faint mb-0.5">{t('commonFields.aiTextWithTokens')}</div>
                <div data-record-text-ai="tokens" className="text-fg-2 whitespace-pre-wrap break-words font-mono">{p.text}</div>
              </div>
              {p.explanation && <div className="text-2xs text-fg-muted leading-snug">{p.explanation}</div>}
              <ProposalActions busy={ai.busy}
                applyLabel={t('commonFields.aiAccept')} discardLabel={t('commonFields.aiDiscard')}
                refineLabel={t('commonFields.aiRegenerate')} busyLabel={t('commonFields.aiGenerating')}
                onApply={ai.accept} onDiscard={ai.discard} onRefine={ai.regenerate} />
            </div>
          )}
        </div>
      )}
      {ai.explainText && (
        <div data-record-text-ai="explanation" className="mt-1 flex items-start gap-1.5 text-2xs text-fg-muted leading-snug rounded-lg border border-line bg-surface px-2 py-1.5">
          <BookOpen size={12} className="text-accent flex-shrink-0 mt-0.5" />
          <span>{ai.explainText}</span>
        </div>
      )}
      {(ai.note || ai.prev !== null) && (
        <div className="mt-1 flex items-start gap-2">
          {ai.note && (
            <span className="flex-1 flex items-start gap-1.5 text-2xs text-fg-muted leading-snug">
              <Sparkles size={12} className="text-accent flex-shrink-0 mt-0.5" />{ai.note}
            </span>
          )}
          {ai.prev !== null && (
            <button type="button" onClick={ai.undo} data-record-text-ai="undo"
              className="ml-auto flex-shrink-0 flex items-center gap-1 text-2xs text-fg-muted rounded-lg border border-line px-2 py-0.5 hover:bg-surface-2 transition-colors">
              <Undo2 size={12} /> {t('commonFields.aiUndo')}
            </button>
          )}
        </div>
      )}
    </>
  );
}
