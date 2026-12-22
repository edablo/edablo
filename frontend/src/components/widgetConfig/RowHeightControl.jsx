// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/RowHeightControl.jsx
// AXIS: the height of ONE ROW (XS..XL, in lines). NOT the widget's Auto/Fixed
// height -- that is HeightModeControl.jsx next door. Same word, different axis.
// T1387: the row-height ladder, ONE component. It was an inline block in
// TableDisplayCfg (DisplayTabs.jsx) -- five buttons, XS..XL, each subtitled in
// LINES ("1 line" .. "6 lines") -- and the tree's card rows needed the very same
// dial. Two copies of a five-button ladder would have been the drifted-list
// story again (KL-677), so the table now renders this too.
//
// Values are the table's: 0/1/2/4/6, mapped to pixels by tableHelpers.PX_MAP
// (30/52/74/96/140). A consumer that needs a derived answer -- "do labels fit"
// (>= 2 lines), "how tall is the photo" (PX_MAP[v]) -- derives it from the
// value; this control only picks the number.
import { F } from './PanelPrimitives';

export const ROW_HEIGHT_LADDER = [
  { v: 0, l: 'XS', s: '1 line' },
  { v: 1, l: 'S',  s: '2 lines' },
  { v: 2, l: 'M',  s: '3 lines' },
  { v: 4, l: 'L',  s: '4 lines' },
  { v: 6, l: 'XL', s: '6 lines' },
];

// A CARD row (tree) defaults to 3 lines: labels need a second line, so the
// default is the first step where they fit. Exported so the two files that
// need the number -- the tree's display cfg and its renderer -- read ONE
// constant instead of each writing `2`. (The TABLE's own default is a separate,
// pre-existing story: constants.js seeds 0 while three fallbacks say `?? 1` --
// not unified here, see T1387's ticket note.)
export const CARD_ROW_HEIGHT_DEFAULT = 2;

export default function RowHeightControl({ value = 1, onChange, label = 'Row height' }) {
  return (
    <F label={label}>
      <div className="flex gap-1.5">
        {ROW_HEIGHT_LADDER.map(r => (
          <button key={r.v} type="button" onClick={() => onChange(r.v)}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors flex flex-col items-center '
              + (value === r.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>
            <span>{r.l}</span>
            <span className="text-2xs" style={{ opacity: 0.6, lineHeight: 1, marginTop: 2 }}>{r.s}</span>
          </button>
        ))}
      </div>
    </F>
  );
}
