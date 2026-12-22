// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonColors.js -- T1935: the fills of the coloured ACTION buttons, in
// ONE place for both sides that draw them.
//
// The renderer (components/ActionButton.jsx) and the designer's swatches
// (components/widgetConfig/ButtonsTab.jsx BTN_COLORS) each kept their own copy
// of these hexes, and the swatches additionally passed them through
// categoricalTone() while the buttons did not -- so the swatch could show a
// different shade from the button it configures. Both now read this table.
//
// the maintainer 2026-10-19 (variant B): white labels stay, the fills go one step darker
// so the label clears WCAG AA 4.5:1. Measured before -> after, white on fill:
//   green  #22c55e 2.3 -> #15803d 5.0     blue   #3b82f6 3.7 -> #2563eb 5.2
//   red    #ef4444 3.8 -> #dc2626 4.8     purple #a855f7 4.0 -> #9333ea 5.4
// Hover is one step darker again. Orange (accent), gray and dark are not here:
// they are drawn from theme tokens / unchanged literals in the two files.
// Config is untouched -- buttons still store the colour ID (green, red, ...).
export const BUTTON_FILLS = {
  blue:   { bg: '#2563eb', hover: '#1d4ed8' }, // edablo-lint-allow-literal (button colour variants: data)
  green:  { bg: '#15803d', hover: '#166534' }, // edablo-lint-allow-literal (button colour variants: data)
  red:    { bg: '#dc2626', hover: '#b91c1c' }, // edablo-lint-allow-literal (button colour variants: data)
  purple: { bg: '#9333ea', hover: '#7e22ce' }, // edablo-lint-allow-literal (button colour variants: data)
};
