// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/AiCard.jsx — the "AI prompt" step (ai_agent). Moved out of
// StepCards.jsx by T2494. The prompt is a formula (variables from earlier steps
// splice straight in); the answer is the "Result" variable downstream.
// Provider and model come from the list the server can run; a step saved without
// them gets the first one there (backend/automation_ai_models.py).
import { Select } from '../FieldPrimitives';
import { FormulaInput, controlCls, labelCls } from './StepCards';

const OUTPUTS = [{ value: 'text', label: 'text' }, { value: 'choice', label: 'choice' }];
const listed = (names, first, kept) => [{ value: '', label: first },
  ...[...new Set([...names, ...(kept ? [kept] : [])])].map(n => ({ value: n, label: n }))];

export default function AICard({ draft, set, vars, aiModels }) {
  const models = aiModels || {};
  const provider = draft.genType || Object.keys(models)[0] || '';
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Prompt</label>
        <FormulaInput textarea field={draft.prompt} vars={vars}
          placeholder="Summarize this order for the customer…"
          onChange={prompt => set({ ...draft, prompt })} />
      </div>
      <div className="flex gap-2">
        <div style={{ width: 130 }}>
          <label className={labelCls}>Output</label>
          <Select density="form" className="w-full" value={draft.outputType || 'text'}
            onChange={outputType => set({ ...draft, outputType })} options={OUTPUTS} />
        </div>
        <div style={{ width: 120 }}>
          <label className={labelCls}>Temperature</label>
          <input className={controlCls} type="number" min="0" max="2" step="0.1"
            value={draft.temperature ?? ''} placeholder="default"
            onChange={e => set({ ...draft, temperature: e.target.value })} />
        </div>
      </div>
      {draft.outputType === 'choice' && (
        <div>
          <label className={labelCls}>Choices</label>
          <input className={controlCls} value={draft.choices || ''} placeholder="Urgent, Normal, Can wait"
            onChange={e => set({ ...draft, choices: e.target.value })} />
          <p className="text-2xs text-fg-faint mt-1">With commas between them. The answer is always one of these.</p>
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        <div>
          <label className={labelCls}>AI provider</label>
          <Select density="form" className="w-full" value={draft.genType || ''}
            onChange={genType => set({ ...draft, genType, genModel: '' })}
            options={listed(Object.keys(models), 'Server default', draft.genType)} />
        </div>
        <div>
          <label className={labelCls}>Model</label>
          <Select density="form" className="w-full" value={draft.genModel || ''}
            onChange={genModel => set({ ...draft, genType: provider, genModel })}
            options={listed(models[provider] || [], 'Server default', draft.genModel)} />
        </div>
      </div>
      <p className="text-2xs text-fg-faint">Runs on the AI set up on the server. The text of the prompt goes to that provider.</p>
    </div>
  );
}
