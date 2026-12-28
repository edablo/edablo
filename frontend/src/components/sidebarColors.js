// SPDX-License-Identifier: AGPL-3.0-or-later
// components/sidebarColors.js
// Shared sidebar color palette (E3, extended to 36 in T752, 38 in T2619, 39 in T2626, 40 in T2662). Stored per-item as
// the `id` string (e.g. 'orange'), NEVER as raw hex.
//
//   .light      sidebar bg tint (Tailwind 100/200 level)
//   .hover      sidebar item hover -- ONE STEP LIGHTER THAN `.light`, which is not
//               the same thing as `.sectionBg`: for the 200-level rows (green..slate)
//               hover sits at 100 and sectionBg at 50. Was Sidebar.jsx _COLOR_PALETTES.
//   .sectionBg  ultra-subtle section background (50 level, barely visible)
//   .border     sidebar item border (400 level) -- also from _COLOR_PALETTES
//   .dark       saturated accent for the sidebar active-item state (text/border/ring)
//               AND the seed the global accent is derived from (state/accentTheme.js)
//   .accent     OPTIONAL pinned accent, bypasses derivation entirely (see below)
//
// THIS FILE IS THE SINGLE SOURCE OF TRUTH for the palette (T752). Sidebar.jsx
// derives its chrome from here via sidebarPalette(); backend/pdf_render.py mirrors
// the `sectionBg` column and is guarded by scripts/check_palette_sync.py.
// Adding a colour = adding ONE row here (+ rerunning that script for the PDF map).
//
// Dark-mode section backgrounds are derived at runtime from `.dark` via
// sidebarColorSectionDark / sidebarColorSwatchDark (see below) -- no extra
// data stored in this array.
//
// T952: the DARK tone (a navy sidebar in light mode) adds NO rows here -- it is
// derived from `.dark` at runtime, see sidebarPalette(id, tone) at the bottom.
//
// Rows 1-18 are the original Tailwind-derived hues. Rows 19-36 (T752) fill the
// widest gaps on the hue wheel -- their L/C were interpolated in OKLCH between
// each new hue's two neighbours, so they inherit the palette's existing
// lightness/chroma rhythm instead of sitting flat on one curve.
import { hexToHsl, withLightness, walkToContrast } from '../utils/colorMath';

export const SIDEBAR_COLORS = [
  { id: 'orange',     label: 'Orange',     light: '#ffedd5', hover: '#fff7ed', sectionBg: '#fff7ed', border: '#fb923c', dark: '#c2410c' },
  { id: 'amber',      label: 'Amber',      light: '#fef3c7', hover: '#fffbeb', sectionBg: '#fffbeb', border: '#f59e0b', dark: '#b45309' },
  { id: 'yellow',     label: 'Yellow',     light: '#fef9c3', hover: '#fefce8', sectionBg: '#fefce8', border: '#facc15', dark: '#a16207' },
  { id: 'lime',       label: 'Lime',       light: '#ecfccb', hover: '#f7fee7', sectionBg: '#f7fee7', border: '#84cc16', dark: '#4d7c0f' },
  { id: 'green',      label: 'Green',      light: '#bbf7d0', hover: '#dcfce7', sectionBg: '#f0fdf4', border: '#4ade80', dark: '#15803d' },
  { id: 'emerald',    label: 'Emerald',    light: '#a7f3d0', hover: '#d1fae5', sectionBg: '#ecfdf5', border: '#10b981', dark: '#047857' },
  { id: 'teal',       label: 'Teal',       light: '#99f6e4', hover: '#ccfbf1', sectionBg: '#f0fdfa', border: '#2dd4bf', dark: '#0f766e' },
  { id: 'cyan',       label: 'Cyan',       light: '#a5f3fc', hover: '#cffafe', sectionBg: '#ecfeff', border: '#06b6d4', dark: '#0e7490' },
  { id: 'sky',        label: 'Sky',        light: '#bae6fd', hover: '#e0f2fe', sectionBg: '#f0f9ff', border: '#38bdf8', dark: '#0369a1' },
  { id: 'blue',       label: 'Blue',       light: '#bfdbfe', hover: '#dbeafe', sectionBg: '#eff6ff', border: '#60a5fa', dark: '#1d4ed8' },
  { id: 'indigo',     label: 'Indigo',     light: '#c7d2fe', hover: '#e0e7ff', sectionBg: '#eef2ff', border: '#818cf8', dark: '#4338ca' },
  { id: 'violet',     label: 'Violet',     light: '#ddd6fe', hover: '#ede9fe', sectionBg: '#f5f3ff', border: '#8b5cf6', dark: '#6d28d9' },
  { id: 'purple',     label: 'Purple',     light: '#e9d5ff', hover: '#f3e8ff', sectionBg: '#faf5ff', border: '#c084fc', dark: '#7e22ce' },
  { id: 'fuchsia',    label: 'Fuchsia',    light: '#f5d0fe', hover: '#fae8ff', sectionBg: '#fdf4ff', border: '#d946ef', dark: '#a21caf' },
  { id: 'pink',       label: 'Pink',       light: '#fce7f3', hover: '#fdf2f8', sectionBg: '#fdf2f8', border: '#f472b6', dark: '#be185d' },
  { id: 'rose',       label: 'Rose',       light: '#ffe4e6', hover: '#fff1f2', sectionBg: '#fff1f2', border: '#fb7185', dark: '#be123c' },
  { id: 'red',        label: 'Red',        light: '#fee2e2', hover: '#fef2f2', sectionBg: '#fef2f2', border: '#f87171', dark: '#b91c1c' },
  { id: 'slate',      label: 'Slate',      light: '#e2e8f0', hover: '#f1f5f9', sectionBg: '#f8fafc', border: '#94a3b8', dark: '#475569', accent: '#717d8e' }, // edablo-lint-allow-literal (sidebar palette data)
  // -- T752: 11 new hues, filling the widest gaps (hue = OKLCH angle of `.dark`) --
  { id: 'gold',       label: 'Gold',       light: '#fff1e8', hover: '#fffaf6', sectionBg: '#fffaf6', border: '#ffae6e', dark: '#ab5b00' },
  { id: 'chartreuse', label: 'Chartreuse', light: '#fff5dc', hover: '#fffaef', sectionBg: '#fffaef', border: '#f5bf00', dark: '#8c6c00' },
  { id: 'fern',       label: 'Fern',       light: '#f7fac6', hover: '#fbfde6', sectionBg: '#fbfde6', border: '#c5c600', dark: '#737400' },
  { id: 'grass',      label: 'Grass',      light: '#d3facc', hover: '#e9fde6', sectionBg: '#f1feef', border: '#69d658', dark: '#367e2b' },
  { id: 'jade',       label: 'Jade',       light: '#b3f5cd', hover: '#d7fbe5', sectionBg: '#eefdf4', border: '#28cb84', dark: '#017c4c' },
  { id: 'seafoam',    label: 'Seafoam',    light: '#9df5de', hover: '#cdfbee', sectionBg: '#edfdf8', border: '#00c7a8', dark: '#007764' },
  { id: 'turquoise',  label: 'Turquoise',  light: '#9cf3fd', hover: '#ccfaff', sectionBg: '#eefdff', border: '#00c4d4', dark: '#007680' },
  { id: 'azure',      label: 'Azure',      light: '#bfe8ff', hover: '#dff3ff', sectionBg: '#f2faff', border: '#3cb6ee', dark: '#006f98' },
  { id: 'periwinkle', label: 'Periwinkle', light: '#d3d4fe', hover: '#e7e8ff', sectionBg: '#f2f2ff', border: '#8575f9', dark: '#5931d3' },
  { id: 'magenta',    label: 'Magenta',    light: '#efd3ff', hover: '#f6e8ff', sectionBg: '#fbf5ff', border: '#cb6afa', dark: '#911fc0' },
  { id: 'cerise',     label: 'Cerise',     light: '#ffdaee', hover: '#ffecf6', sectionBg: '#fff3f9', border: '#f357be', dark: '#b41486' },
  // -- T752: 7 neutrals. `accent` is PINNED here: deriveAccent() clamps saturation
  // to a 0.60 floor, so an unsaturated seed would come back as a fully saturated
  // hue. Same escape hatch brand orange uses. `slate` carries a pin too (T759) --
  // it used to be the one neutral without one and rendered a saturated blue
  // accent (#3b78ce) that had nothing to do with its grey sidebar.
  { id: 'brown',      label: 'Brown',      light: '#f8dece', hover: '#faece3', sectionBg: '#fef6f1', border: '#cf9771', dark: '#865736', accent: '#a26e4b' },
  { id: 'sand',       label: 'Sand',       light: '#f0e2cb', hover: '#f6eee1', sectionBg: '#fbf7f0', border: '#bca174', dark: '#74603e', accent: '#8f7851' },
  { id: 'olive',      label: 'Olive',      light: '#e1e7cf', hover: '#eef1e4', sectionBg: '#f7f9f1', border: '#a1ab7d', dark: '#606845', accent: '#788158' },
  { id: 'sage',       label: 'Sage',       light: '#d8e9dc', hover: '#e8f2ea', sectionBg: '#f4f9f5', border: '#90ae97', dark: '#536a59', accent: '#68846f' },
  { id: 'stone',      label: 'Stone',      light: '#ebe2db', hover: '#f3eeea', sectionBg: '#faf7f5', border: '#afa399', dark: '#6a625b', accent: '#857970' },
  { id: 'zinc',       label: 'Zinc',       light: '#e0e4ee', hover: '#edeff4', sectionBg: '#f6f8fb', border: '#9fa5b4', dark: '#5f636d', accent: '#767c89' },
  { id: 'graphite',   label: 'Graphite',   light: '#e4e4e2', hover: '#efefee', sectionBg: '#f8f8f7', border: '#a6a5a2', dark: '#646361', accent: '#7d7c79' },
  // -- T2619: 2 muted deep hues. Indigo and teal stay vivid in the dark tone; these stay calm.
  { id: 'navy',       label: 'Navy',       light: '#dbe3ee', hover: '#eaeff5', sectionBg: '#f5f8fb', border: '#8fa5c4', dark: '#3d5475', accent: '#5f7ba3' },
  { id: 'petrol',     label: 'Petrol',     light: '#d3e5e7', hover: '#e5f0f1', sectionBg: '#f3f9f9', border: '#86aeb2', dark: '#3a666b', accent: '#568990' },
  // -- T2626: a muted wine red. Rose and red stay vivid in the dark tone.
  { id: 'bordeaux',   label: 'Bordeaux',   light: '#f0dde1', hover: '#f6eaed', sectionBg: '#fcf6f7', border: '#c497a1', dark: '#6b3a47', accent: '#9c5f6e' },
  // -- T2662: a muted plum. Purple and violet stay vivid in the dark tone.
  { id: 'plum',       label: 'Plum',       light: '#e8deea', hover: '#f2ebf3', sectionBg: '#faf7fb', border: '#b199b8', dark: '#57415e', accent: '#86688f' },
];

/** Picker layout: 40 colours render as 2 rows of 20 (T752, T2619, T2626, T2662). */
export const SIDEBAR_COLOR_ROW = 20;

/** T938: curated subset offered as GLOBAL ACCENT choices (SidebarSetupModal).
 *  Deliberately shorter than the 40-row sidebar/section palette: the accent
 *  recolors small chrome (buttons, links, selections), where near-duplicate
 *  hues add choice cost but no value. Every id is a regular palette row, so
 *  the whole contrast machinery applies unchanged: AA on white in light mode
 *  (T761) and the dark-mode lift gate (T765). Order follows the hue wheel,
 *  brand orange first (the tone a derived accent falls back to anyway). */
export const ACCENT_COLOR_IDS = [
  'orange', 'amber', 'red', 'pink', 'purple', 'indigo',
  'blue', 'sky', 'teal', 'emerald', 'green', 'slate',
];

/** Sidebar/nav label colour -- neutral dark grey on every hue (INSTRUKCJA: nav text
 *  is never a saturated tone matched to the background). */
export const SIDEBAR_TEXT = '#374151'; // edablo-lint-allow-literal (fixed ink on light sidebar tints, by design)

/** Same rule, inverted: neutral light ink for the DARK tone (T952). Not pure white --
 *  #fff on a deep hue reads as glare on a nav that is mostly resting text. */
export const SIDEBAR_TEXT_DARK = '#e5e7eb'; // edablo-lint-allow-literal (fixed ink on dark sidebar tones, by design)

export const SIDEBAR_COLOR_MAP = Object.fromEntries(SIDEBAR_COLORS.map(c => [c.id, c]));
export const sidebarColorLight   = (id) => SIDEBAR_COLOR_MAP[id]?.light      ?? null;
export const sidebarColorSection = (id) => SIDEBAR_COLOR_MAP[id]?.sectionBg  ?? null;

/** Pinned accent for a colour id, or null when the accent should be derived. */

// --- T952: the DARK tone ----------------------------------------------------
// A second tone for every existing hue, derived at runtime -- NOT eleven more
// rows in the array. A hand-written dark row would need a near-black `.dark`,
// and `.dark` is exactly the tone `deriveAccent()` seeds the light-mode accent
// from (T761), so the whole app would inherit a charcoal accent. Deriving the
// background instead leaves `.dark` alone: pick navy for the sidebar and the
// panel still gets #1d4ed8 for its buttons -- same hue, lighter tone.
//
// Target is a CONTRAST RATIO, not a lightness. `#1d4ed8` already clears 6.76:1
// against white, so a "does white text read?" floor would pass it unchanged and
// call a vivid blue a dark sidebar. Walking down to ~11:1 lands the deep tone
// the eye calls navy (for reference, dark mode's own --surface-2 sits near 14).
const TONE_DARK_CR    = 11;     // sidebar background vs white
const TONE_DARK_FLOOR = 0.06;   // never walk all the way to black
// Steps AWAY from the background, in HSL lightness, for the surfaces layered on
// it. On a light tint these go down; here they go up -- same distance, mirrored.
const TONE_DARK_HOVER_STEP  = 0.07;
const TONE_DARK_BORDER_STEP = 0.13;
// The active item must read against the derived background. `.dark` is invisible
// there, so the walk starts from `.border` (the 400-level shade) and brightens
// until it clears AA.
const TONE_DARK_ACTIVE_CR = 4.5;
const WHITE = '#ffffff'; // edablo-lint-allow-literal (contrast reference, not a UI colour)

/** Derived dark sidebar background for a colour id (T952), or null when unknown. */
export function sidebarToneBg(id) {
  const seed = SIDEBAR_COLOR_MAP[id]?.dark;
  if (!seed) return null;
  return walkToContrast(seed, WHITE, TONE_DARK_CR, -1, TONE_DARK_FLOOR);
}

function _darkTonePalette(c) {
  const bg = walkToContrast(c.dark, WHITE, TONE_DARK_CR, -1, TONE_DARK_FLOOR);
  const { l } = hexToHsl(bg);
  return {
    bg,
    hover:  withLightness(bg, l + TONE_DARK_HOVER_STEP),
    border: withLightness(bg, l + TONE_DARK_BORDER_STEP),
    text:   SIDEBAR_TEXT_DARK,
    active: walkToContrast(c.border, bg, TONE_DARK_ACTIVE_CR, +1, 0.95),
    tone:   'dark',
  };
}

/**
 * Full sidebar chrome palette for a colour id -- the shape Sidebar.jsx renders
 * with. Replaces the hand-maintained _COLOR_PALETTES copy that used to live
 * there (T752); every value is now a projection of the row above.
 * @param {string} id    palette colour id
 * @param {'tint'|'dark'} tone  T952: 'tint' = the pastel sidebar (unchanged
 *                              default), 'dark' = the derived deep tone.
 * @returns {{bg:string,hover:string,border:string,text:string,active:string}|null}
 */
export function sidebarPalette(id, tone = 'tint') {
  const c = SIDEBAR_COLOR_MAP[id];
  if (!c) return null;
  if (tone === 'dark') return _darkTonePalette(c);
  // T957: the tone travels WITH the palette. SidebarNav renders from this object
  // alone (it never sees the config), and its collapsed-mode flyout needs to know
  // whether it is hanging off dark chrome or a pastel tint.
  return { bg: c.light, hover: c.hover, border: c.border, text: SIDEBAR_TEXT, active: c.dark, tone: 'tint' };
}

/**
 * Adapt a sidebar palette for a panel that floats on the PAGE's surface
 * (--popover) rather than on the sidebar itself: UserPopup, SettingsModal.
 *
 * T960. Those panels take the sidebar palette and use `C.text` as their ink,
 * which was safe for as long as the sidebar was always a pastel tint and that
 * ink was #374151. With the T952 dark tone `C.text` is a LIGHT ink, and the
 * panels went unreadable on white -- three components, one wrong assumption, so
 * the fix belongs here rather than as a copied conditional in each of them.
 *
 * What survives from the palette: `active` and `border`, i.e. the tenant's hue.
 * What comes from surface tokens: ink and hover, because those must agree with
 * the surface the panel is actually painted on.
 *
 * @param {object|null} C sidebar palette (as returned by sidebarPalette)
 * @returns {object|null} the same palette, or a surface-safe variant of it
 */
export function onPageSurface(C) {
  if (!C || C.tone !== 'dark') return C;
  return { ...C, text: 'var(--fg)', hover: 'var(--surface-2)' };
}

export const normalizeSidebarTone = (t) => (t === 'dark' ? 'dark' : 'tint');

/** Picker swatch for a colour id in a given tone -- the background the sidebar
 *  would actually render, so the grid previews the choice rather than describing it. */
export const sidebarColorSwatchTone = (id, tone) =>
  (tone === 'dark' ? sidebarToneBg(id) : sidebarColorLight(id));

// Dark-mode tint derived from the saturated `.dark` shade via rgba overlay.
// opacity 0.12 → barely-visible section/widget-frame background in dark mode.
// opacity 0.35 → visible swatch for the background colour picker in dark mode.
function _darkTint(hex, opacity) {
  if (!hex || hex[0] !== '#' || hex.length !== 7) return null;
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r},${g},${b},${opacity})`;
}

/** Section/widget-frame background for dark mode (analogous to sectionBg). */
export const sidebarColorSectionDark = (id) =>
  _darkTint(SIDEBAR_COLOR_MAP[id]?.dark, 0.12);

/** Colour-picker swatch tint for dark mode (higher opacity for visibility). */
export const sidebarColorSwatchDark  = (id) =>
  _darkTint(SIDEBAR_COLOR_MAP[id]?.dark, 0.35);
