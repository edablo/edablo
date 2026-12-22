// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BetaMark.jsx
// T1441: ONE beta mark, for every surface that has to say "this type is beta".
//
// It was born inside WidgetPickerPanel (T1411 as an orange "BETA" pill, T1526 as
// the flask -- the same glyph the Topbar and BetaChannelModal use, so a reader
// already knows it from somewhere else). The view TABS bar needed the same mark
// and the rule here is "one component, not N copies" (T963), so it moved out
// rather than being pasted.
//
// Two placements, because the two callers differ and neither should re-style the
// other: the picker pins it to a tile's corner (absolute), the tab sits it in a
// row of text (inline). Everything else -- glyph, size, colour, the data-beta
// hook the contract test reads -- is shared, which is the point.
import { FlaskConical } from 'lucide-react';

export const BETA_HINT = 'Beta - available on the beta channel until it is tested';

export default function BetaMark({ on, title = BETA_HINT, inline = false }) {
  if (!on) return null;
  const style = inline
    ? { display: 'inline-flex', verticalAlign: 'middle', marginLeft: 4, lineHeight: 0, color: 'var(--accent)' }
    : { position: 'absolute', top: 3, left: 3, lineHeight: 0, color: 'var(--accent)' };
  return (
    <span title={title} data-beta="1" style={style}>
      <FlaskConical size={12} strokeWidth={2} />
    </span>
  );
}
