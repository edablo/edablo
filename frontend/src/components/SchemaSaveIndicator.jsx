// SPDX-License-Identifier: AGPL-3.0-or-later
import { useSchemaSaveJobs, dismissSchemaSave } from '../state/schemaSaveStatus';
import { ACCENT, Z } from '../constants';
import { Check, AlertCircle, X } from 'lucide-react';

// T192: bottom-right pills for background schema saves (conditional-rollup
// edits fired from FieldEditorModal). One pill per job: spinner while the
// serialized GET+PUT runs, a brief green check on success (auto-clears in the
// store), a persistent red error with an x to dismiss. Mounted once in Layout
// so a save survives closing the modal and navigating between pages.

const _pill = {
  display: 'flex', alignItems: 'center', gap: 8,
  padding: '8px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 500,
  background: 'var(--surface-0, #fff)', color: 'var(--text-1, #1f2937)',
  border: '1px solid var(--surface-2, #e5e7eb)',
  boxShadow: 'var(--shadow-menu)', maxWidth: 340,
};

export default function SchemaSaveIndicator() {
  const jobs = useSchemaSaveJobs();
  if (!jobs.length) return null;
  return (
    <div style={{ position: 'fixed', right: 16, bottom: 16, zIndex: Z.overlay,
                  display: 'flex', flexDirection: 'column', gap: 8, pointerEvents: 'none' }}>
      <style>{'@keyframes edabloSchemaSaveSpin { to { transform: rotate(360deg); } }'}</style>
      {jobs.map(j => (
        <div key={j.id} className="text-xs" style={{ ..._pill, pointerEvents: 'auto' }}>
          {j.state === 'saving' && (
            <span aria-hidden style={{ width: 13, height: 13, flexShrink: 0, borderRadius: '50%',
              border: '2px solid var(--surface-2, #e5e7eb)', borderTopColor: ACCENT,
              animation: 'edabloSchemaSaveSpin 0.8s linear infinite' }} />
          )}
          {j.state === 'done' && <Check size={14} strokeWidth={3} className="text-green-600" aria-hidden />}
          {j.state === 'error' && <AlertCircle size={14} strokeWidth={2.5} className="text-red-600" aria-hidden />}
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {j.state === 'saving' && <>Saving &lsquo;{j.label}&rsquo;&hellip; you can keep working</>}
            {j.state === 'done' && <>Saved &lsquo;{j.label}&rsquo;</>}
            {j.state === 'error' && <span style={{ whiteSpace: 'normal' }}>
              Saving &lsquo;{j.label}&rsquo; failed: {j.error} — reopen the field to fix it.</span>}
          </span>
          {j.state === 'error' && (
            <button type="button" onClick={() => dismissSchemaSave(j.id)}
              style={{ marginLeft: 4, border: 'none', background: 'transparent', cursor: 'pointer',
                       color: 'var(--text-2, #6b7280)', lineHeight: 1, flexShrink: 0 }} className="text-sm">
              <X size={14} aria-hidden />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
