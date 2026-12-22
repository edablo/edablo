// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/ModeToggle.jsx -- moved out of ExcelImportModal (T2440, size cap)
import { ACCENT } from '../../constants';

// One labelled segmented control for a "how should I read this column" choice.
// Extracted when T1741 added the second one: Decimal and Day format had
// character-for-character the same markup, and the copy was about to become a
// third if a thousands separator or a time format ever follows. Module level,
// so the modal's own body does not carry it.
export default function ModeToggle({ label, value, options, onChange, hint }) {
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <span className="text-xs font-medium text-fg-2">{label}</span>
      <div className="inline-flex rounded-lg border border-line overflow-hidden text-xs">
        {options.map(([v, lab]) => (
          <button key={v} onClick={() => onChange(v)} className="px-2.5 py-1"
                  style={value === v ? { background: ACCENT, color: 'var(--accent-fg)' } : { color: 'var(--fg-faint)' }}> {}
            {lab}
          </button>
        ))}
      </div>
      <span className="text-xs text-fg-faint">{hint}</span>
    </div>
  );
}
