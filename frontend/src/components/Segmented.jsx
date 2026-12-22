// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Segmented.jsx
// T1472: ONE segmented control. It already existed as `Seg` inside
// widgetConfig/PanelPrimitives and ten config surfaces use it -- but that module
// is 700 lines and imports the Baserow client, so a widget toolbar could not
// reach for it without dragging all of that into its chunk. The implementation
// moves here, PanelPrimitives re-exports it, and the ten callers do not notice.
//
// The active segment keeps `bg-accent-tint/10 text-accent font-medium`:
// DESIGN_style says a segmented control is NOT a nav row (no "just a rule, no
// background" here) and INSTRUKCJA says the tint is `bg-accent-tint/NN`, never
// `bg-accent/NN`. Before this, three time toolbars had three different answers
// -- /5 with `text-accent-strong`, /10, and /20 with a different border.
//
// `size` is metrics only, never colour: 'md' for a config panel, 'sm' for a
// widget toolbar, where the row is 24-28px tall and text-xs would push it out.
import { memo } from 'react';

const SIZE = {
  md: 'px-2 py-1 text-xs',
  sm: 'px-2 h-6 text-2xs',
};

// T2033: in a config panel the group is full width (a block-level flex), but the
// segments were content-width -- so the row ended in an empty, bordered tail that
// read as "the last pill is stretched" and was NOT a button: a click there did
// nothing. 'md' segments now share the width equally and each whole tile is the
// button. 'sm' stays content-width ON PURPOSE: in a widget toolbar the group is
// shrink-to-fit, and an equal split there would squeeze the longer labels.
const FILL = {
  md: 'flex-1 min-w-0',
  sm: '',
};

function Segmented({ value, onChange, options = [], size = 'md', ariaLabel = undefined }) {
  return (
    <div role="group" aria-label={ariaLabel}
      className="flex rounded-lg border border-line bg-surface overflow-hidden">
      {options.map((o, idx) => {
        const active = (value ?? '') === o.value;
        // T1749: a per-option `disabled`, additive and defaulting to the old
        // behaviour, so every existing call site is untouched. It exists for the
        // T1123 case -- an arm the host CANNOT use stays present and greyed with
        // its reason in `title`, never absent. Dropping the option instead would
        // make the switch look like it never had two sides, which is the exact
        // silence T1123 forbids.
        const off = !!o.disabled;
        return (
          <button key={o.value} type="button" onClick={() => { if (!off) onChange(o.value); }}
            aria-pressed={active} aria-disabled={off || undefined} disabled={off}
            title={o.title ?? undefined}
            className={'flex items-center justify-center ' + (SIZE[size] ?? SIZE.md) + ' '
              + (FILL[size] ?? FILL.md) + ' '
              // T2033: the browser's own black outline replaced by an inset
              // accent ring (visible = --accent-rgb, DESIGN_style), keyboard only.
              + 'truncate focus:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent '
              + (idx ? 'border-l border-line ' : '')
              + (off ? 'text-fg-faint opacity-50 cursor-not-allowed'
                     : active ? 'bg-accent-tint/10 text-accent font-medium'
                              : 'text-fg-muted hover:bg-surface-2')}>
            {o.icon ?? o.label}
          </button>
        );
      })}
    </div>
  );
}

export default memo(Segmented);
