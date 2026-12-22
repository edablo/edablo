// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/bits.jsx — T81-S0: shared micro-controls of the field
// editor (checkbox / radio rows). Extracted verbatim from FieldEditorModal.jsx.
import { ACCENT } from '../../constants';

export function Check({ checked, onChange, label }) {
  return (
    <label className="text-sm" style={{ display: 'flex', alignItems: 'center', gap: 7, cursor: 'pointer', color: 'var(--fg-2)', userSelect: 'none' }}>
      <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} style={{ accentColor: ACCENT }} />
      {label}
    </label>
  );
}

// T52: simple radio row (date default mode). Mirrors <Check> styling.
export function Radio({ checked, onChange, label }) {
  return (
    <label className="text-sm" style={{ display: 'flex', alignItems: 'center', gap: 7, cursor: 'pointer', color: 'var(--fg-2)', userSelect: 'none' }}>
      <input type="radio" checked={checked} onChange={() => onChange()} style={{ accentColor: ACCENT }} />
      {label}
    </label>
  );
}
