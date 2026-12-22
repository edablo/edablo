// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/chipColors.js
// Single source of truth for Baserow select-option chip colours.
//
// Imported by:
//   - components/FieldDisplay.jsx        (record-detail / card-view Badge / SingleSelectControl)
//   - components/table/columnHelpers.jsx (table cells, group headers, filter pills)
//
// To reTune saturation for EVERY chip in the app: change CHIP_DIM_RATIO only.

// Baserow select-option colour name → raw hex
// (values verified against Baserow's computed CSS — update when Baserow changes)
export const BR_HEX = {
  'light-blue':    '#f0f4fc', 'blue':           '#dae4fd', 'dark-blue':     '#acc8f8', 'darker-blue':   '#689ef1',
  'light-green':   '#ecfcf1', 'green':          '#d0f6dc', 'dark-green':    '#a0eeba', 'darker-green':  '#41dd75', 'deep-dark-green': '#1db954',
  'light-red':     '#fff2f0', 'red':            '#ffdeda', 'dark-red':      '#ffbdb4', 'darker-red':    '#ff7b69',
  'light-orange':  '#fffbf0', 'orange':         '#fff4da', 'dark-orange':   '#ffe9b4', 'darker-orange': '#ffd269',
  'light-yellow':  '#fffbf0', 'yellow':         '#ffe9b4', 'dark-yellow':   '#ffdd8f', 'darker-yellow': '#ffd269',
  'light-purple':  '#f9f1fd', 'purple':         '#dfb9f7', 'dark-purple':   '#cf96f2', 'darker-purple': '#bf73ee',
  'light-pink':    '#f7e1f2', 'pink':           '#f7b2e7', 'dark-pink':     '#f285d9', 'darker-pink':   '#ff6dde',
  'light-cyan':    '#cff5fa', 'cyan':           '#a0ebf5', 'dark-cyan':     '#70e0ef', 'darker-cyan':   '#41d6ea',
  'light-brown':   '#f5e6dc', 'brown':          '#f5ceb0', 'dark-brown':    '#f5c098', 'darker-brown':  '#f5a96e',
  'light-gray':    '#f5f5f5', 'gray':           '#d7d8d9', 'dark-gray':     '#b5b5b7', 'darker-gray':   '#b5b5b7', // edablo-lint-allow-literal (Baserow chip palette data)
};

// Share of the original colour to keep when mixing with white.
// 0.72 = 72 % original + 28 % white  →  a bit more saturated than the old
// 0.6 pastel, still readable with dark text (T289, the maintainer 2026-07-30: chips
// felt too washed out). Change this ONE constant to retune saturation
// everywhere in the app.
const CHIP_DIM_RATIO = 0.72;

/**
 * Mix a #rrggbb hex colour with white at ratio.
 * Pure JS, zero browser-feature dependencies — works in every environment.
 */
export function mixWithWhite(hex, ratio = CHIP_DIM_RATIO) {
  if (!hex || !hex.startsWith('#') || hex.length < 7) return hex;
  const mix = (offset) => Math.round(parseInt(hex.slice(offset, offset + 2), 16) * ratio + 255 * (1 - ratio));
  return '#' + [1, 3, 5].map(mix).map(v => v.toString(16).padStart(2, '0')).join('');
}

/**
 * True when perceived luminance > 0.55 (hex colour needs dark text).
 */
export function isLightColor(hex) {
  if (!hex || hex.length < 7) return true;
  const r = parseInt(hex.slice(1, 3), 16) / 255;
  const g = parseInt(hex.slice(3, 5), 16) / 255;
  const b = parseInt(hex.slice(5, 7), 16) / 255;
  return (0.299 * r + 0.587 * g + 0.114 * b) > 0.55;
}

/**
 * Resolve a Baserow colour name (or hex passthrough) → dimmed hex, or null.
 *
 * Use for chip background colours (table cells, record detail, group headers).
 * Replaces the old undimmed brHex() in columnHelpers so all call-sites
 * automatically get the pastel variant without any further changes.
 */
export function brToHex(color) {
  if (!color) return null;
  const raw = color.startsWith('#') ? color : (BR_HEX[color] || null);
  return raw ? mixWithWhite(raw) : null;
}

/**
 * Return #374151 (dark) or #ffffff (white) for optimal text contrast on hex bg.
 */
export function textOnHex(hex) {
  if (!hex || !hex.startsWith('#')) return '#374151'; // edablo-lint-allow-literal (contrast ink over data chip colours, theme-independent)
  return isLightColor(hex) ? '#374151' : '#ffffff'; // edablo-lint-allow-literal (contrast ink over data chip colours)
}

/**
 * Resolve { bg, fg } for a chip, ready for use as React inline style values.
 *
 * Replaces badgeColors() in FieldDisplay.jsx.
 */
export function chipStyle(color, fallbackBg = 'var(--surface-2)', fallbackFg = 'var(--fg-muted)') {
  const hex = brToHex(color);
  return { bg: hex ?? fallbackBg, fg: hex ? textOnHex(hex) : fallbackFg };
}

/**
 * Convert a #rrggbb hex to an rgba() string at the given alpha.
 * Used for delicate borders derived from a chip's fg/bg colour.
 * Passes through non-hex input unchanged (e.g. CSS vars).
 */
export function hexToRgba(hex, alpha = 1) {
  if (!hex || !hex.startsWith('#') || hex.length < 7) return hex;
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

// Share of the original colour to keep when mixing with white for row/card
// backgrounds (colour-rules highlighting). Much lower than CHIP_DIM_RATIO
// because this tints a whole row/card, not a small chip — needs to read as
// a subtle accent, not a loud colour block. Retune here to affect every
// colour-rules background across Table/Calendar/Gallery/Kanban/ListView/
// Miniatures/Timeline at once.
export const ROW_BG_DIM_RATIO = 0.22;

// T2396: a colour that comes from an option chip stays a PASTEL in dark mode, while the
// text on it keeps the theme's light ink -- pale on pale. On such an element the ink
// tokens themselves are turned around, so every nested label, hint and icon follows
// without knowing it is painted. Rule colours (rgba over the dark surface) and light
// mode need nothing and get null.
export function inkOnPaint(bg, isDark) {
  if (!isDark || typeof bg !== 'string' || !bg.startsWith('#') || !isLightColor(bg)) return null;
  const ink = textOnHex(bg);
  return { color: ink, '--fg': ink, '--fg-2': ink, '--fg-muted': ink, '--fg-faint': hexToRgba(ink, 0.75),
    '--surface-2': hexToRgba(ink, 0.08), '--line': hexToRgba(ink, 0.22) };
}

/**
 * Row/card background colour for colour-rules highlighting.
 * In light mode mixes the colour with white (pastel tint) so it stays
 * recognisable without dominating the row.
 * In dark mode returns rgba with reduced opacity so the colour stays
 * recognisable but doesn't dominate a dark canvas.
 */
export function rowBgColor(hex, isDark) {
  if (!hex || !hex.startsWith('#') || hex.length < 7) return hex;
  if (!isDark) return mixWithWhite(hex, ROW_BG_DIM_RATIO);
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r},${g},${b},0.28)`;
}
