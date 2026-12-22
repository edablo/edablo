// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/FormulaPanel.jsx — T81-S0: formula field editor
// (E12 S2): FormulaEditor + AI assist (describe-in-words -> formula, with undo)
// + "Explain" (S4 plain-language explanation). Markup verbatim from the
// FieldEditorModal.jsx monolith; state + the runAi/runExplain calls stay in the
// orchestrator.
import FormulaEditor from '../FormulaEditor';
import { ACCENT } from '../../constants';
import { Sparkles, Undo2, BookOpen } from 'lucide-react';
import { lblCls, inputCls } from './catalog';

export default function FormulaPanel({
  typeLocked, type, tableId, fieldId, saving,
  formula, setFormula, explainText, setExplainText, explainBusy, runExplain,
  aiOpen, setAiOpen, setAiErr, aiDesc, setAiDesc, aiBusy, aiErr, aiNote, setAiNote,
  aiPrev, setAiPrev, runAi,
}) {
  if (typeLocked || type !== 'formula') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span className={lblCls}>Formula</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {formula.trim() && (
            <button type="button" onClick={runExplain} disabled={explainBusy} className="text-xs"
              title="Ask AI to explain what this formula does"
              style={{ display: 'flex', alignItems: 'center', gap: 5, background: 'none', border: 'none',
                       cursor: explainBusy ? 'not-allowed' : 'pointer', color: 'var(--fg-muted)',
                       fontWeight: 500, padding: 0, opacity: explainBusy ? 0.5 : 1 }}>
              <BookOpen size={14} /> {explainBusy ? 'Explaining…' : 'Explain'}
            </button>
          )}
          <button type="button" onClick={() => { setAiOpen(o => !o); setAiErr(''); }} className="text-xs"
            style={{ display: 'flex', alignItems: 'center', gap: 5, background: 'none', border: 'none',
                     cursor: 'pointer', color: ACCENT, fontWeight: 600, padding: 0 }}>
            <Sparkles size={14} /> AI assist
          </button>
        </div>
      </div>

      {aiOpen && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 7, background: 'var(--canvas)',
                      border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
          <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>Describe what this formula should calculate</span>
          <textarea value={aiDesc} onChange={e => setAiDesc(e.target.value)} rows={2}
            placeholder="e.g. days between the start date and today"
            onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); runAi(); } }}
            className={inputCls} style={{ resize: 'vertical', minHeight: 46 }} />
          {aiErr && <span className="text-2xs" style={{ color: '#dc2626' }}>{aiErr}</span>}
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="button" onClick={runAi} disabled={aiBusy || !aiDesc.trim()} className="text-xs"
              style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                       border: 'none', fontWeight: 600, color: 'var(--accent-fg)', background: ACCENT,
                       cursor: (aiBusy || !aiDesc.trim()) ? 'not-allowed' : 'pointer',
                       opacity: (aiBusy || !aiDesc.trim()) ? 0.55 : 1 }}>
              <Sparkles size={14} /> {aiBusy ? 'Generating…' : 'Generate formula'}
            </button>
          </div>
        </div>
      )}

      <FormulaEditor value={formula} onChange={v => { setFormula(v); if (explainText) setExplainText(''); }}
        disabled={saving} excludeFieldId={fieldId} tableId={tableId} />

      {explainText && (
        <div className="text-2xs" style={{ display: 'flex', alignItems: 'flex-start', gap: 6, 
                      color: 'var(--fg-muted)', background: 'var(--canvas)',
                      border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '7px 10px' }}>
          <BookOpen size={12} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />
          <span style={{ lineHeight: 1.5 }}>{explainText}</span>
        </div>
      )}

      {(aiNote || aiPrev !== null) && (
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
          {aiNote && (
            <span className="text-2xs" style={{ flex: 1, color: 'var(--fg-muted)', display: 'flex', gap: 5, alignItems: 'flex-start' }}>
              <Sparkles size={12} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />{aiNote}
            </span>
          )}
          {aiPrev !== null && (
            <button type="button" onClick={() => { setFormula(aiPrev); setAiPrev(null); setAiNote(''); }}
              title="Restore the formula from before this AI change"
              className="text-2xs" style={{ flexShrink: 0, marginLeft: aiNote ? 0 : 'auto', display: 'flex', alignItems: 'center', gap: 4,
                       background: 'none', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '2px 8px',
                       cursor: 'pointer', color: 'var(--fg-muted)' }}>
              <Undo2 size={12} /> Undo AI change
            </button>
          )}
        </div>
      )}

    </div>
  );
}
