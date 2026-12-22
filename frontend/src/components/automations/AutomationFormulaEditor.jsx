// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/AutomationFormulaEditor.jsx — T141.
// The automation-side formula surface. It is the SAME editor the field formulas
// use (components/FormulaEditor) driven in its VARS dialect: references are node
// outputs — get('previous_node.<id>.field_<id>') — instead of field('Title').
// So the automations editor inherits, for free: reference highlighting,
// field+function autocomplete, Ctrl+Space insert, the full Baserow function
// catalogue and bracket/quote handling.
//
// On top of the shared editor this adds three automation-only affordances:
//   • Variables palette (T144 S2) — the Baserow-style Data / Functions /
//     Operators picker (./VariablePicker), inserting at the live caret through
//     FormulaEditor's insertApiRef bridge.
//   • "Uses:" legend — the raw get('previous_node.5.field_9281') tokens are
//     unreadable, and the highlight layer cannot swap them for labels (it must
//     stay metrics-identical to the textarea or the caret drifts), so the human
//     names of every referenced variable are listed under the box instead.
//   • Ask AI — natural language -> formula, via POST /api/ai/automation-formula-assist
//     (owner-gated; the model gets the variable catalogue + the Baserow syntax
//     reference). NOTHING is written: the formula lands in the box, the user
//     reviews it, Baserow validates on publish.
import { useRef, useState } from 'react';
import SmartPortal from '../SmartPortal';
import { Sparkles, Loader2, Info, Braces } from 'lucide-react';
import FormulaEditor from '../FormulaEditor';
import VariablePicker from './VariablePicker';
import { apiPost } from '../../api/client';
import { refsUsed } from './conditionTree';

export default function AutomationFormulaEditor({
  value, onChange, variables, tableId, triggerNodeId, rowIsList = true, target = 'value',
  placeholder, minHeight, disabled,
}) {
  const [aiOpen, setAiOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);      // {kind:'ok'|'err', text}
  const pickerAnchorRef = useRef(null);
  const insertApi = useRef(null);              // filled by FormulaEditor (caret insert)

  const used = refsUsed(value, variables);

  async function ask() {
    const desc = prompt.trim();
    if (desc.length < 2 || busy) return;
    setBusy(true); setNote(null);
    try {
      const r = await apiPost('/api/ai/automation-formula-assist', {
        tableId: tableId ?? null,
        triggerNodeId: triggerNodeId ?? null,
        rowIsList,
        description: desc,
        currentFormula: String(value ?? ''),
        target,
      });
      const f = String(r?.formula || '').trim();
      if (!f) throw new Error('No formula returned');
      onChange(f);
      setNote({ kind: 'ok', text: String(r?.explanation || 'Formula generated — review it before publishing.') });
      setPrompt('');
    } catch (e) {
      setNote({ kind: 'err', text: e?.message || 'AI assist failed' });
    } finally { setBusy(false); }
  }

  return (
    <div className="space-y-1.5">
      <FormulaEditor value={String(value ?? '')} onChange={onChange} variables={variables || []}
        placeholder={placeholder} minHeight={minHeight} disabled={disabled} insertApiRef={insertApi} />

      {used.length > 0 && (
        <p className="text-2xs text-fg-faint flex items-start gap-1">
          <Info size={12} className="mt-0.5 shrink-0" />
          <span>Uses: {used.join(', ')}</span>
        </p>
      )}

      <div ref={pickerAnchorRef} className="relative flex items-center gap-3">
        <button type="button" onClick={() => { setPickerOpen(o => !o); setAiOpen(false); }} disabled={disabled}
          className="inline-flex items-center gap-1 text-2xs text-fg-muted hover:text-accent disabled:opacity-40">
          <Braces size={12} /> Variables
        </button>
        <button type="button" onClick={() => { setAiOpen(o => !o); setPickerOpen(false); }} disabled={disabled}
          className="inline-flex items-center gap-1 text-2xs text-fg-muted hover:text-accent disabled:opacity-40">
          <Sparkles size={12} /> Ask AI
        </button>
        {pickerOpen && (
          // T2385: SmartPortal, not an absolute box -- inside the card (overflow-hidden) the
          // list was cut off and its end could not be clicked.
          <SmartPortal anchor={pickerAnchorRef} placement="bottom-start" onClose={() => setPickerOpen(false)}>
            <VariablePicker variables={variables || []} onClose={() => setPickerOpen(false)}
              onInsert={(text, back) => { insertApi.current?.insert(text, back); }} />
          </SmartPortal>
        )}
      </div>

      {aiOpen && (
        <div className="flex items-start gap-1.5">
          <input autoFocus value={prompt} onChange={e => setPrompt(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); ask(); } }}
            placeholder="Describe it, e.g. status is Done and the amount is over 1000"
            className="flex-1 text-sm bg-canvas border border-line rounded-lg px-2.5 py-1.5 text-fg-2 outline-none focus:border-accent" />
          <button type="button" onClick={ask} disabled={busy || prompt.trim().length < 2}
            className="inline-flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2 disabled:opacity-40">
            {busy ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />} Generate
          </button>
        </div>
      )}

      {note && (
        <p className="text-2xs" style={{ color: note.kind === 'ok' ? 'var(--fg-muted)' : '#dc2626' }}>{note.text}</p>
      )}
    </div>
  );
}
