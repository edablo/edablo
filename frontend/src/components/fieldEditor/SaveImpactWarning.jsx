// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/SaveImpactWarning.jsx -- the amber panel of the field
// editor (T68 S6, out of FieldEditorModal.jsx with T2475): records that lose a
// value first, saved filters that break second. `warn` comes from saveImpact.js.
import { AlertTriangle } from 'lucide-react';
import { optionLossText } from './saveImpact';

export default function SaveImpactWarning({ warn, onKeep, onConfirm }) {
  return (
    <div className="text-xs" style={{ margin: '0 16px 10px', padding: '10px 12px', background: 'var(--warn-bg)', border: '1px solid var(--warn-line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', color: 'var(--fg-2)', flexShrink: 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, color: 'var(--warn)' }}>
        <AlertTriangle size={14} style={{ flexShrink: 0 }} />
        {warn.options.length > 0 ? 'Removing options clears data in records' : warn.count > 0
          ? `This change will break ${warn.count} saved filter condition${warn.count === 1 ? '' : 's'}`
          : 'This change will break saved view configuration'}
      </div>
      <div style={{ maxHeight: 150, overflowY: 'auto', margin: '6px 0 0 20px' }}>
        {warn.options.map(o => (
          <div key={'o' + o.id} style={{ margin: '2px 0' }}>{optionLossText(o, warn.multiple)}</div>
        ))}
        {warn.options.length > 0 && (
          <div style={{ margin: '2px 0' }}>The history of each record will show the old value.</div>
        )}
        {warn.options.length > 0 && warn.breaks && (
          <div style={{ margin: '8px 0 2px', fontWeight: 600 }}>
            {warn.count > 0 ? `${warn.count} saved filter condition${warn.count === 1 ? '' : 's'} will break too:` : 'Saved view configuration will break too:'}
          </div>
        )}
        {(warn.places || []).map((pl, i) => (
          <div key={i} style={{ margin: '2px 0' }}>
            {pl.label}{pl.section ? ` (${pl.section})` : ''} — {
              [...new Set((pl.issues || []).map(x => x.detail).filter(Boolean))].join('; ')}
          </div>
        ))}
        {(warn.coarse || []).map((c, i) => (
          <div key={'c' + i} style={{ margin: '2px 0' }}>
            {c.label} — used for {(c.breaks || []).join(' and ')}, which the new type does not support
          </div>
        ))}
      </div>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 8 }}>
        <button type="button" onClick={onKeep}
          style={{ padding: '5px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)', border: '1px solid var(--line)', cursor: 'pointer', color: 'var(--fg-2)' }}
          className="text-xs hover:bg-surface-2 transition-colors">
          Keep as is
        </button>
        <button type="button" onClick={onConfirm}
          className="text-xs" style={{ padding: '5px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', cursor: 'pointer', fontWeight: 600, color: 'var(--warn-bg)', background: 'var(--warn)' }}>
          Change anyway
        </button>
      </div>
    </div>
  );
}
