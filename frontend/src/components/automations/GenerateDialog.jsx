// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/GenerateDialog.jsx — T21 S3 (NL -> automation).
// "Describe it, Claude drafts it": a prompt box -> POST /api/automations/generate
// -> a human-readable PREVIEW of the backend-normalized spec (trigger, condition
// branches, actions, plus the model's notes about anything it could not express)
// -> explicit "Create draft", which materializes the spec through
// generateSpec.materializeSpec and hands the new workflow id to the caller
// (AutomationsPage opens the S2 editor on it for review + tweak). Generation
// itself writes NOTHING and the draft is NEVER published here — Publish stays an
// explicit editor action. On a mid-way materialize failure the partial draft is
// offered for opening (it is an ordinary draft: visible, fixable, deletable).
// Escape + click-outside close, matching RunHistoryPanel/AutomationEditor.
import { useState } from 'react';
import {
  X, Sparkles, Loader2, AlertCircle, AlertTriangle, GitBranch, CornerDownRight,
} from 'lucide-react';
import { ACCENT } from '../../constants';
import { apiPost } from '../../api/client';
import useEscapeKey from '../../hooks/useEscapeKey';
import { actionLabel } from './StepCards';
import { TRIGGER_TYPES } from './TriggerCard';
import { materializeSpec } from './generateSpec';
import { ProposalActions } from '../ProposalReview';   // T1754 S4

const pad2 = (n) => String(n ?? 0).padStart(2, '0');

function triggerLine(t) {
  if (!t) return '';
  if (t.type === 'periodic') {
    return `On a schedule — every ${String(t.interval || 'DAY').toLowerCase()} at ${pad2(t.hour)}:${pad2(t.minute)}`;
  }
  const tt = TRIGGER_TYPES.find(x => x.type === t.type);
  return `${tt ? tt.label : t.type} — ${t.tableName || `table ${t.tableId}`}`;
}

// One value of the spec: formulas render mono (they run at execution time),
// plain literals render as ordinary text.
function ValChip({ v }) {
  const text = v ? String(v.text ?? '') : '';
  if (!text) return <span className="text-fg-faint">(empty)</span>;
  return v.formula
    ? <code className="font-mono text-2xs bg-surface-2 px-1 py-0.5 rounded-lg break-all">{text}</code>
    : <span className="break-all">{text}</span>;
}

function ActionLine({ a }) {
  const meta = actionLabel(a.type);
  const I = meta.Icon;
  return (
    <div className="flex items-start gap-2 text-xs text-fg-2">
      <I size={14} className="mt-0.5 shrink-0" style={{ color: ACCENT }} />
      <div className="min-w-0 flex-1">
        <span className="font-medium">{meta.label}</span>
        {a.tableName && <span className="text-fg-muted">{` → ${a.tableName}`}</span>}
        {a.type === 'http_request' && (
          <div className="text-fg-muted mt-0.5">{a.method} <ValChip v={a.url} /></div>
        )}
        {a.rowId && a.type !== 'local_baserow_create_row' && String(a.rowId.text ?? '') !== '' && (
          <div className="text-fg-muted mt-0.5">row: <ValChip v={a.rowId} /></div>
        )}
        {Array.isArray(a.mappings) && a.mappings.length > 0 && (
          <div className="mt-0.5 space-y-0.5">
            {a.mappings.map((m, i) => (
              <div key={i} className="text-fg-muted">
                {(m.fieldName || `field ${m.fieldId}`) + ' = '}<ValChip v={m.value} />
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function GenerateDialog({ onClose, onCreated }) {
  const [prompt, setPrompt] = useState('');
  const [spec, setSpec] = useState(null);
  const [notes, setNotes] = useState([]);
  const [busy, setBusy] = useState(null);          // null | 'gen' | 'create'
  const [error, setError] = useState(null);
  const [partialId, setPartialId] = useState(null); // workflow id of a partial draft after a failed create
  useEscapeKey(onClose);

  async function generate() {
    setBusy('gen'); setError(null); setPartialId(null);
    try {
      const r = await apiPost('/api/automations/generate', { prompt: prompt.trim() });
      setSpec(r?.spec || null);
      setNotes(Array.isArray(r?.notes) ? r.notes : []);
      if (!r?.spec) setError('No usable draft came back — try rephrasing.');
    } catch (e) {
      setError(e?.message || 'Generation failed');
    } finally {
      setBusy(null);
    }
  }

  async function create() {
    if (!spec) return;
    setBusy('create'); setError(null); setPartialId(null);
    try {
      const r = await materializeSpec(spec);
      onCreated?.(r.workflowId);
    } catch (e) {
      setError(e?.message || 'Could not create the draft');
      if (e?.workflowId != null) setPartialId(e.workflowId);
      setBusy(null);
    }
  }

  const branches = (spec && spec.branches) || [];
  const elseActions = (spec && spec.elseActions) || [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4"
         style={{ background: 'rgba(0,0,0,0.45)' }} onClick={onClose}>
      <div className="bg-surface rounded-xl shadow-modal w-full max-w-xl flex flex-col" style={{ maxHeight: '86vh' }}
           onClick={e => e.stopPropagation()}>
        {/* header */}
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          <Sparkles size={16} style={{ color: ACCENT }} />
          <h2 className="text-sm font-semibold text-fg flex-1">Generate with AI</h2>
          <button onClick={onClose} className="text-fg-faint hover:text-fg-2"><X size={16} /></button>
        </div>

        {/* body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          <div>
            <textarea
              className="w-full text-sm bg-canvas border border-line rounded-lg px-2.5 py-2 text-fg-2 outline-none focus:border-accent min-h-[72px]"
              value={prompt} onChange={e => setPrompt(e.target.value)}
              placeholder={'Describe the automation, e.g. "when Status changes to Done, set the completion date to today and call my webhook"'} />
            <p className="text-2xs text-fg-faint mt-1">
              Claude drafts a workflow from your tables — you review it in the editor before anything is published.
            </p>
          </div>

          {error && (
            <div className="flex items-start gap-2 text-xs rounded-lg border border-line p-2.5 bg-danger-bg text-danger">
              <AlertCircle size={14} className="mt-0.5 shrink-0" />
              <div className="min-w-0">
                <div>{error}</div>
                {partialId != null && (
                  <button onClick={() => onCreated?.(partialId)}
                    className="mt-1 underline underline-offset-2">
                    A partial draft was created — open it in the editor
                  </button>
                )}
              </div>
            </div>
          )}

          {spec && (
            <div className="rounded-lg border border-line overflow-hidden">
              <div className="px-3 py-2 bg-surface-2 text-sm text-fg-2 font-medium">{spec.name}</div>
              <div className="px-3 py-3 space-y-2.5">
                {/* trigger */}
                <div className="flex items-start gap-2 text-xs text-fg-2">
                  <span className="text-2xs uppercase tracking-wide text-fg-faint mt-0.5 shrink-0 w-10">When</span>
                  <span>{triggerLine(spec.trigger)}</span>
                </div>

                {/* unconditional actions */}
                {(spec.actions || []).map((a, i) => (
                  <div key={i} className="flex items-start gap-2">
                    <span className="text-2xs uppercase tracking-wide text-fg-faint mt-0.5 shrink-0 w-10">{i === 0 ? 'Do' : ''}</span>
                    <div className="min-w-0 flex-1"><ActionLine a={a} /></div>
                  </div>
                ))}

                {/* condition branches */}
                {branches.map((b, i) => (
                  <div key={i} className="rounded-lg border border-line">
                    <div className="px-2.5 py-2 border-b border-line bg-surface flex items-start gap-2">
                      <GitBranch size={14} className="mt-0.5 shrink-0" style={{ color: ACCENT }} />
                      <div className="min-w-0 text-xs text-fg-2">
                        <span className="font-medium">{`If${b.label ? ` — ${b.label}` : ''}`}</span>
                        <div className="mt-0.5">
                          <code className="font-mono text-2xs bg-surface-2 px-1 py-0.5 rounded-lg break-all">{b.formula}</code>
                        </div>
                      </div>
                    </div>
                    <div className="px-2.5 py-2 space-y-1.5">
                      {(b.actions || []).length === 0
                        ? <p className="text-2xs text-fg-faint">No actions on this branch.</p>
                        : b.actions.map((a, j) => <ActionLine key={j} a={a} />)}
                    </div>
                  </div>
                ))}
                {branches.length > 0 && (
                  <div className="rounded-lg border border-line">
                    <div className="px-2.5 py-2 border-b border-line bg-surface flex items-center gap-2 text-xs text-fg-2">
                      <CornerDownRight size={14} className="shrink-0" style={{ color: ACCENT }} />
                      <span className="font-medium">Otherwise</span>
                    </div>
                    <div className="px-2.5 py-2 space-y-1.5">
                      {elseActions.length === 0
                        ? <p className="text-2xs text-fg-faint">Does nothing when no branch matches.</p>
                        : elseActions.map((a, j) => <ActionLine key={j} a={a} />)}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {spec && notes.length > 0 && (
            <div className="flex items-start gap-2 text-xs rounded-lg border border-line p-2.5" style={{ color: '#b45309' }}>
              <AlertTriangle size={14} className="mt-0.5 shrink-0" />
              <ul className="space-y-0.5 min-w-0">
                {notes.map((n, i) => <li key={i}>{n}</li>)}
              </ul>
            </div>
          )}
        </div>

        {/* footer */}
        <div className="flex items-center gap-2 px-4 py-3 border-t border-line">
          <div className="flex-1" />
          {/* T1754 S4: once there IS a spec to look at, this is a proposal like
              any other and takes the shared actions -- same three, same order,
              same words as the AI fill dialog and the rich-text assistant.
              Before that there is nothing to review, so the plain Generate
              button stays: a review surface with nothing in it would be a
              worse lie than four button rows.
              The error block above keeps its own place on purpose -- it carries
              the "open the partial draft" link, which is this feature's, not
              something the shared atom should learn. */}
          {!spec && (
            <button onClick={generate} disabled={busy != null || prompt.trim().length < 3}
              className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 rounded-lg border border-line text-fg-2 hover:bg-surface-2 disabled:opacity-50">
              {busy === 'gen' ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />}
              Generate
            </button>
          )}
          {spec && (
            <ProposalActions
              busy={busy != null}
              busyLabel={busy === 'create' ? 'Creating…' : 'Generating…'}
              applyLabel="Create draft"
              onApply={create}
              onDiscard={onClose}
              onRefine={prompt.trim().length < 3 ? undefined : generate}
            />
          )}
        </div>
      </div>
    </div>
  );
}
