// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ProgressBar.jsx
// Shared progress-bar renderer for number fields (F12). Used by the table cell
// read-branch (useTableData.buildColumns cellFn) and the record-detail number
// field (FieldValue in FieldDisplay). Presentational only -- NEVER validates or
// clamps the underlying value; only the visual WIDTH is clamped to [0,max].
//
// Colour is a PER-FIELD scheme (field_meta): the fill is interpolated in HSL
// from `start`->`end` by the fill fraction (utils/progressColor). start === end
// gives a constant colour. `max` is also per-field. `mode` is per-widget:
//   'bar'      -> bar only
//   'value'    -> number only (no bar)
//   'barValue' -> bar + number
//
// T1194: the value keeps a RESERVE to its left so that every row's number is
// right-aligned on the same edge and every bar therefore ends at the same x --
// without it "0%" and "100%" would give visibly different bar lengths down a
// column. That reserve used to be a flat 3.25rem, which matched nothing in the
// data: measured on a real percent column, "98%" is 29px of ink inside a 52px
// box, so 23px stood empty INSIDE the label and another 8px of gap sat in front
// of it -- 31px of nothing to separate a 29px number from its bar (the maintainer,
// 2026-08-27). `reserve` replaces the guess with the widest label the FIELD can
// actually produce: its `max`, run through the same formatter as the value.
// Callers pass the string; the width comes from an invisible copy of it rather
// than from arithmetic on px, so it stays correct in any font, at any zoom, and
// for any prefix/suffix. No `reserve` -> the box sizes to its own content,
// which is what a lone bar outside a column wants anyway.
import { progressFillColor } from '../utils/progressColor';

export default function ProgressBar({ value, max = 100, start, end, label = null, mode = 'barValue', reserve = null }) {
  // Value-only: no bar, just the number.
  if (mode === 'value') {
    return <span className="text-xs text-fg-2 tabular-nums block w-full text-right">{label}</span>;
  }
  const m = (typeof max === 'number' && max > 0) ? max : 100;
  const n = Number(value);
  const frac = isNaN(n) ? 0 : Math.max(0, Math.min(1, n / m));
  const fill = progressFillColor(frac, start, end);
  return (
    <div className="flex items-center gap-1.5 w-full min-w-0 h-full">
      <div className="relative flex-1 h-2.5 rounded-full bg-surface-2 overflow-hidden min-w-[2rem]">
        <div className="absolute inset-y-0 left-0 rounded-full transition-[width] duration-200"
          style={{ width: (frac * 100) + '%', background: fill }} />
      </div>
      {mode === 'barValue' && label != null && (
        <span className="text-xs text-fg-2 tabular-nums shrink-0 text-right grid">
          {/* Both children occupy the same grid cell, so the box is as wide as
              the WIDER of them -- the sizer when the current value is shorter,
              the value itself when a row somehow exceeds `max`. The sizer is
              aria-hidden and never painted; it exists only to be measured. */}
          {reserve != null && (
            <span aria-hidden="true" className="invisible col-start-1 row-start-1 whitespace-pre">{reserve}</span>
          )}
          <span className="col-start-1 row-start-1">{label}</span>
        </span>
      )}
    </div>
  );
}
