// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/AiFillSection.jsx — T81-S0: the T24 per-field AI-fill
// config section, extracted verbatim from FieldEditorModal.jsx. Owner-only and
// only for AI_FILL_SUPPORTED types; self-gates and returns null otherwise. All
// state (incl. the AiInstructionEditor ref) stays in the orchestrator.
import Spinner from '../Spinner';
import { HelpTip } from '../../help/HelpText';   // T1112: shared help registry
import AiInstructionEditor from '../AiInstructionEditor';
import { ACCENT } from '../../constants';
import { Sparkles } from 'lucide-react';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import { lblCls, lblHeadCls, AI_FILL_SUPPORTED } from './catalog';

// T24: AI fill — per-field AI compute config (owner-only). The engine
// + the cell/row trigger consume this; here we only persist it.
export default function AiFillSection({ type, canRoleAccess,
  aiEnabled, setAiEnabled, aiSourceKind, setAiSourceKind,
  aiSourceFieldId, setAiSourceFieldId, aiPrompt, setAiPrompt,
  aiRecompute, setAiRecompute, aiModel, setAiModel, aiFields, fieldId, aiEditorRef }) {
  if (!canRoleAccess || !AI_FILL_SUPPORTED.has(type)) return null;
  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
      <span className={lblHeadCls + ' inline-flex items-center gap-1.5'}>
        <Sparkles size={14} /> AI fill
      </span>
      <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
        <input type="checkbox" checked={aiEnabled} onChange={e => setAiEnabled(e.target.checked)} />
        <span className="text-sm text-fg">Enable AI fill for this field</span>
      </label>
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
        A Sparkles action on the cell computes this field with AI.<HelpTip id="aiFill.enable" />
      </span>
      {aiEnabled && (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span className={lblCls}>Source</span>
            <div style={{ display: 'flex', gap: 6 }}>
              {[['attachment', 'An attachment'], ['fields', 'Other fields']].map(([k, lbl]) => (
                <button key={k} type="button" className="text-xs"
                  onClick={() => setAiSourceKind(k)}
                  style={{
                    fontWeight: 600, padding: '4px 10px', borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer',
                    background: aiSourceKind === k ? 'rgb(var(--accent-tint-rgb) / 0.1)' : 'var(--surface-2)',
                    color: aiSourceKind === k ? ACCENT : 'var(--fg-muted)',
                    border: aiSourceKind === k ? `1px solid ${ACCENT}` : '1px solid transparent',
                    transition: 'background 0.15s, color 0.15s, border-color 0.15s',
                  }}>
                  {lbl}
                </button>
              ))}
            </div>
          </div>
          {aiSourceKind === 'attachment' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              <span className={lblCls}>Attachment field</span>
              {aiFields === null ? (
                <div className="flex py-1"><Spinner /></div>
              ) : aiFields.filter(f => f.uidt === 'Attachment').length === 0 ? (
                <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>This table has no attachment (file) fields.</span>
              ) : (
                <Select density="form" className="w-full text-fg disabled:opacity-60"
                  value={aiSourceFieldId} onChange={setAiSourceFieldId}
                  options={[{ value: '', label: '— Select an attachment field —' },
                    ...aiFields.filter(f => f.uidt === 'Attachment').map(f => ({ value: f.id, label: f.title }))]} />
              )}
              <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
                Reads the first file in this field on the row.<HelpTip id="aiFill.attachmentSource" />
              </span>
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span className={lblCls}>Instruction <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional)</span></span>
            <AiInstructionEditor
              ref={aiEditorRef}
              value={aiPrompt}
              onChange={setAiPrompt}
              fields={aiFields}
              excludeId={`field_${fieldId}`}
              placeholder={aiSourceKind === 'attachment'
                ? 'e.g. The total amount due, digits only'
                : 'e.g. A short status based on {Name} and {Budget}'}
            />
            {aiSourceKind === 'fields' && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {(aiFields ?? []).filter(f => f.id !== `field_${fieldId}`).slice(0, 24).map(f => (
                  <button key={f.id} type="button"
                    onClick={() => aiEditorRef.current?.insertField(f.id)}
                    title={`Insert ${f.title}`}
                    className="text-2xs" style={{ padding: '2px 7px', borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer',
                             background: 'var(--surface-2)', color: 'var(--fg-muted)', border: '1px solid var(--line)' }}>
                    {f.title}
                  </button>
                ))}
              </div>
            )}
            <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
              {aiSourceKind === 'fields'
                ? 'Reference other fields by name — type { or click a field above. Their values are read from the same row.'
                : 'Tell the AI what to extract. Leave empty to let it infer from the field name.'}
            </span>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>Model</span>
            <select value={aiModel || ''} onChange={e => setAiModel(e.target.value)}
              className="text-xs" style={{ padding: '3px 6px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                       border: '1px solid var(--line)', background: 'var(--surface)',
                       color: 'var(--fg-2)' }}>
              <option value="">Default (Sonnet)</option>
              <option value="haiku">Haiku (fast, cheapest)</option>
              <option value="opus">Opus (best, priciest)</option>
            </select>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={aiRecompute} onChange={e => setAiRecompute(e.target.checked)} />
            <span className="text-xs" style={{ color: 'var(--fg-muted)' }}>Recompute automatically when the source changes</span>
          </label>
        </>
      )}
    </div>
  );
}
