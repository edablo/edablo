// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState } from 'react';
import { BR_HEX } from '../utils/chipColors';
import { SERIES_COLORS, categoricalTone } from '../utils/categoricalColors';

// T1040: a grid of basic colours for config panels.
//
// the maintainer's report on the chart Colors block was that a full RGB picker is the
// wrong tool for "make this bar green": the native input asks for a colour out
// of sixteen million, when the panel needs the handful that already look right
// in this product. So the palette is NOT free-form -- it is the chart series
// palette (utils/categoricalColors, tone-aware, the same list the chart picks
// from on its own), the row's own default pinned first, and the Baserow chip
// greys. A hand-picked colour therefore matches what the product would have
// chosen, and #d7d8d9 -- the grey the "(empty)" segment uses -- is one click
// away instead of a hex to remember. The native input survives behind the "#"
// swatch for the rare exact brand hex.
//
// Rendered INLINE rather than through a portal: this lives inside the widget
// config panel, which scrolls and is CSS-transformed in the designer. The
// SmartPortal dance in fieldEditor/optionsPanels exists precisely because an
// anchored popover in a transformed parent lands in the wrong place; a
// disclosure has no anchoring to get wrong.
//
// Three other private swatch grids exist (widgetConfig/ButtonsTab BTN_COLORS,
// fieldEditor/optionsPanels, TableColorRulesEditor). They are deliberately NOT
// touched here -- see the T1040 note; this component is the shape they should
// converge on when one of them is next opened.

const NEUTRALS = [BR_HEX.gray, BR_HEX['dark-gray']];

const norm = (h) => (typeof h === 'string' ? h.trim().toLowerCase() : '');

export default function ColorSwatchGrid({ value, pinned = null, onChange }) {
  const [custom, setCustom] = useState(false);
  const swatches = [...(pinned ? [pinned] : []), ...SERIES_COLORS, ...NEUTRALS]
    .filter((hex, i, all) => hex && all.findIndex((x) => norm(x) === norm(hex)) === i);
  const sel = norm(categoricalTone(value));   // T954: a colour saved before the tone still marks its swatch
  return (
    <div className="pt-1 pb-1.5 pl-8">
      <div className="grid grid-cols-8 gap-1">
        {swatches.map((hex) => (
          <button
            key={hex}
            type="button"
            onClick={() => onChange(hex)}
            title={pinned && norm(hex) === norm(pinned) ? `Default (${hex})` : hex}
            aria-label={hex}
            className={`h-5 w-5 rounded-lg border cursor-pointer ${norm(hex) === sel ? 'border-fg-2 ring-1 ring-fg-2' : 'border-line'}`}
            style={{ background: hex }}
          />
        ))}
        <button
          type="button"
          onClick={() => setCustom((v) => !v)}
          title="Custom color"
          aria-label="Custom color"
          className="h-5 w-5 rounded-lg border border-line text-2xs text-fg-faint hover:text-fg-2 cursor-pointer"
        >
          #
        </button>
      </div>
      {custom && (
        <input
          type="color"
          value={categoricalTone(value) || pinned || SERIES_COLORS[0]}
          onChange={(e) => onChange(e.target.value)}
          className="mt-1 h-6 w-full p-0 rounded-lg border border-line cursor-pointer bg-transparent"
        />
      )}
    </div>
  );
}
