// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect } from 'react';
import { ACCENT } from '../../constants';
// components/excelImport/RowRangePicker.jsx — T72 S1
// Choose which sheet rows to import. "All rows" = (headerRow+1) .. last; "Custom"
// lets the user enter 1-indexed sheet row numbers, clamped to the data span.
//
// T2080: the inputs used to clamp on EVERY keystroke, so typing 123 was
// impossible -- the first "1" is below the first data row and was replaced by 2
// before the "2" arrived. The text now stays exactly as typed and is clamped
// only when committed (blur or Enter); a pending value outside the span is
// flagged under the inputs instead of being rewritten under the cursor.

export default function RowRangePicker({ headerRow, totalRows, mode, from, to, onChange }) {
  const firstData = headerRow + 1;
  const clamp = (v) => Math.min(Math.max(firstData, Number.isFinite(v) ? v : firstData), totalRows);

  const [fromText, setFromText] = useState(String(from ?? ''));
  const [toText, setToText] = useState(String(to ?? ''));
  // The committed values can change from outside (All -> Custom, a new header row).
  useEffect(() => { setFromText(String(from ?? '')); }, [from]);
  useEffect(() => { setToText(String(to ?? '')); }, [to]);

  const pickAll    = () => onChange?.({ mode: 'all', from: firstData, to: totalRows });
  const pickCustom = () => onChange?.({ mode: 'custom', from: clamp(from), to: clamp(to) });

  // Commit one end; the other follows when the range would turn inside out.
  const commitFrom = () => {
    const f = clamp(parseInt(fromText, 10));
    setFromText(String(f));
    onChange?.({ mode: 'custom', from: f, to: Math.max(f, clamp(to)) });
  };
  const commitTo = () => {
    const t = clamp(parseInt(toText, 10));
    setToText(String(t));
    onChange?.({ mode: 'custom', from: Math.min(clamp(from), t), to: t });
  };
  const onKey = (commit) => (e) => { if (e.key === 'Enter') { e.preventDefault(); commit(); } };

  const outOfSpan = (txt) => {
    if (txt.trim() === '') return false;
    const n = parseInt(txt, 10);
    return !Number.isFinite(n) || n < firstData || n > totalRows;
  };
  const pendingBad = mode === 'custom' && (outOfSpan(fromText) || outOfSpan(toText));

  return (
    <div>
      <div className="text-xs font-medium text-fg-2 mb-1.5">Rows to import</div>
      <div className="flex items-center gap-4 flex-wrap">
        <label className="flex items-center gap-1.5 text-sm text-fg-2 cursor-pointer">
          <input type="radio" checked={mode === 'all'} onChange={pickAll} style={{ accentColor: ACCENT }} />
          All rows <span className="text-fg-faint">(rows {firstData}–{totalRows})</span>
        </label>
        <label className="flex items-center gap-1.5 text-sm text-fg-2 cursor-pointer">
          <input type="radio" checked={mode === 'custom'} onChange={pickCustom} style={{ accentColor: ACCENT }} />
          Custom
        </label>

        {mode === 'custom' && (
          <div className="flex items-center gap-2 text-sm text-fg-2">
            <span>from</span>
            <input type="number" min={firstData} max={totalRows} value={fromText}
                   onChange={e => setFromText(e.target.value)}
                   onBlur={commitFrom} onKeyDown={onKey(commitFrom)}
                   className="w-20 px-2 py-1 rounded-lg border border-line outline-none" />
            <span>to</span>
            <input type="number" min={firstData} max={totalRows} value={toText}
                   onChange={e => setToText(e.target.value)}
                   onBlur={commitTo} onKeyDown={onKey(commitTo)}
                   className="w-20 px-2 py-1 rounded-lg border border-line outline-none" />
          </div>
        )}
      </div>
      {pendingBad && (
        <div className="text-2xs text-fg-faint mt-1">
          Rows {firstData}–{totalRows} only — the value is adjusted when you leave the field.
        </div>
      )}
    </div>
  );
}
