// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/categoricalColors.js
// ONE source for the categorical palettes -- the colours that are NOT the tenant
// accent: chart series, role badges, colour rules, progress bars, checkbox
// styles, widget button presets.
//
// T954. Before this file those lived in ten hand-maintained lists on Tailwind
// 500 (PROGRESS_PALETTE, the since-removed ROLE_PALETTE, BTN_COLORS, CB_COLORS, plus a PALETTE
// each in TableColorRulesEditor / Chart / HistoryWidget / StatTile). Chart and
// HistoryWidget were near-identical, which is the tell that they were copied.
// the maintainer's report was that they read too loud; toning ten lists by hand would
// have left twelve lists a year from now, so the lists converge here instead --
// the same move T752 made for the sidebar palette.
//
// -- Why a MAPPER and not just toned lists --------------------------------
// the maintainer picked tone C on 2026-12-22 (-25% chroma, -5% lightness; the temporary
// A/B/C/D switch is gone). Colours are STORED as hex in tenant configs, chosen
// from the older, louder list. Changing only the list would touch NEW picks and
// leave every saved rule and series loud, so `categoricalTone()` maps a canonical
// hex onto its toned counterpart when it is DRAWN and passes anything else
// through. Stored data is never rewritten. No toned value is itself a canonical
// one, so mapping twice is harmless.
//
// -- Where to apply it ----------------------------------------------------
// At the GATE where a stored colour is read for drawing, not at every call site.
// Paper has the same table: backend/categorical_colors.py, held equal to this one
// by backend/scripts/check_palette_sync.py.

// Brand orange is never toned: it is the mark, not a categorical colour. Same
// rule as BrandLogo and the BETA channel flask.
const BRAND_ORANGE = '#f47c20'; // edablo-lint-allow-literal (brand pin, never toned)

// Canonical hues: [name, the hex stored in configs, the hex drawn].
const HUES = [
  ['red', '#ef4444', '#d54545'],
  ['orange', '#f97316', '#d26b23'],
  ['amber', '#f59e0b', '#c38824'],
  ['yellow', '#eab308', '#b89320'],
  ['lime', '#84cc16', '#71a128'],
  ['green', '#22c55e', '#309d58'],
  ['emerald', '#10b981', '#208f6a'],
  ['teal', '#14b8a6', '#238f83'],
  ['cyan', '#06b6d4', '#1c91a4'],
  ['sky', '#0ea5e9', '#258bb8'],
  ['blue', '#3b82f6', '#3d79db'],
  ['indigo', '#6366f1', '#6063da'],
  ['violet', '#8b5cf6', '#825adf'],
  ['purple', '#a855f7', '#9b54df'],
  ['fuchsia', '#d946ef', '#c346d5'],
  ['pink', '#ec4899', '#d3488c'],
  ['rose', '#f43f5e', '#d9405b'],
  ['slate', '#64748b', '#5e6878'], // edablo-lint-allow-literal (categorical neutral, not chrome ink)
  ['gray', '#6b7280', '#626670'], // edablo-lint-allow-literal (categorical neutral, not chrome ink)
  ['stone', '#78716c', '#696561'],
];

const _MAP = Object.fromEntries(HUES.map(([, stored, drawn]) => [stored, drawn]));

/**
 * The colour to DRAW for a stored/literal hex. Unknown colours (a custom hex the
 * owner typed, brand orange, white, a CSS var) pass through untouched.
 * @param {string} hex
 * @returns {string}
 */
export function categoricalTone(hex) {
  if (typeof hex !== 'string' || hex[0] !== '#' || hex.length !== 7) return hex;
  return _MAP[hex.toLowerCase()] ?? hex;
}

// Text on DARK surfaces (the maintainer, 2026-12-22): the muted tone is darker than the stored colour, so numbers and
// labels written in it read worse there (lowest contrast 3.09 -> 2.65). Each shade is the muted hue raised until it is
// at least as light as the stored colour, so on any dark surface it reads no worse than before the tone.
// Text only: fills, lines and tints keep the drawn colour, and light mode does not use this.
const DARK_TEXT = { // edablo-lint-allow-literal (categorical neutrals at the end, not chrome ink)
  red: '#e35250', orange: '#e87f3b', amber: '#e2a649', yellow: '#ddb74d',
  lime: '#95c854', green: '#57c078', emerald: '#4fb58d', teal: '#51b4a8',
  cyan: '#4bb4c7', sky: '#46a5d4', blue: '#4784e7', indigo: '#666ae1',
  violet: '#8962e7', purple: '#a45de9', fuchsia: '#d154e3', pink: '#e15598',
  rose: '#e84f67', slate: '#697484', gray: '#6e727c', stone: '#76726e',
};
const _DARK_TEXT = Object.fromEntries(HUES.map(([name, , drawn]) => [drawn, DARK_TEXT[name]]));

/** The colour for TEXT written in a stored or drawn categorical hex. */
export function categoricalText(hex, isDark) {
  const drawn = categoricalTone(hex);
  return (isDark && typeof drawn === 'string' && _DARK_TEXT[drawn.toLowerCase()]) || drawn;
}

/** The palette -- for swatch pickers and any consumer that just needs "a set of
 *  distinguishable colours". */
export const CATEGORICAL_PALETTE = HUES.map(([, , drawn]) => drawn);

/** Brand orange, exported so callers stop re-typing the literal. Never toned. */
export const CATEGORICAL_BRAND = BRAND_ORANGE;

/** Chart/series order: brand orange first (the tone a chart falls back to
 *  anyway), then a hue-wheel walk picked for adjacent-series contrast. */
export const SERIES_COLORS = [
  CATEGORICAL_BRAND,
  ...['blue', 'emerald', 'purple', 'red', 'teal', 'pink', 'yellow', 'sky', 'lime', 'orange', 'violet']
    .map(n => HUES.find(h => h[0] === n)[2]),
];
