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
// Role colours and colour-rule colours are STORED as hex in Baserow, chosen by
// the owner per tenant. Re-toning the source lists would only affect NEW picks;
// every existing badge would stay loud, so switching tones on the live panel
// would appear to do nothing. `categoricalTone()` therefore maps any canonical
// hex onto its counterpart in the active tone and passes anything else through
// untouched. Stored data is never rewritten -- no migration, and going back to
// variant A is lossless.
//
// -- Where to apply it ----------------------------------------------------
// At the GATE, not at every call site: a module's single colour accessor (the
// way categoricalTone() wraps the select-option and button palettes), so one
// wrap repaints every consumer. (Roles used to be the textbook example; since
// T1107 a role has no colour, so that gate no longer exists.)

// Brand orange is PINNED across all variants: it is the mark, not a categorical
// colour. Same rule as BrandLogo and the BETA channel flask.
const BRAND_ORANGE = '#f47c20'; // edablo-lint-allow-literal (brand pin, tone-invariant)

// Canonical hues: [name, 500-level (today's value), 600-level].
// The 500 column is exactly what the ten lists contained, which is what makes
// the mapper able to recognise stored values.
const HUES = [
  ['red',     '#ef4444', '#dc2626'], ['orange',  '#f97316', '#ea580c'],
  ['amber',   '#f59e0b', '#d97706'], ['yellow',  '#eab308', '#ca8a04'],
  ['lime',    '#84cc16', '#65a30d'], ['green',   '#22c55e', '#16a34a'],
  ['emerald', '#10b981', '#059669'], ['teal',    '#14b8a6', '#0d9488'],
  ['cyan',    '#06b6d4', '#0891b2'], ['sky',     '#0ea5e9', '#0284c7'],
  ['blue',    '#3b82f6', '#2563eb'], ['indigo',  '#6366f1', '#4f46e5'],
  ['violet',  '#8b5cf6', '#7c3aed'], ['purple',  '#a855f7', '#9333ea'],
  ['fuchsia', '#d946ef', '#c026d3'], ['pink',    '#ec4899', '#db2777'],
  ['rose',    '#f43f5e', '#e11d48'],
  ['slate',   '#64748b', '#475569'], // edablo-lint-allow-literal (categorical neutral, not chrome ink)
  ['gray',    '#6b7280', '#4b5563'], // edablo-lint-allow-literal (categorical neutral, not chrome ink)
  ['stone',   '#78716c', '#57534e'],
]; // edablo-lint-allow-literal (canonical categorical palette data)

import { hexToHsl, hslToRgb, rgbToHex } from './colorMath';

/** Pull chroma down and lightness slightly down. Hue untouched, so a colour
 *  stays recognisably itself -- it only stops shouting. */
const damp = (hex, dS, dL) => {
  const { h, s, l } = hexToHsl(hex);
  return rgbToHex(hslToRgb(h, Math.max(0, s * (1 - dS)), Math.max(0, l - dL)));
};

/**
 * The four tone variants the maintainer is choosing between (T954 S3). A is today's
 * appearance, so shipping with A selected changes nothing on screen.
 */
export const TONE_VARIANTS = [
  { id: 'A', label: 'A', name: 'Unchanged',       hint: 'Tailwind 500 — the current appearance' },
  { id: 'B', label: 'B', name: 'One step deeper', hint: '600-level, saturation stays high' },
  { id: 'C', label: 'C', name: 'Muted',           hint: '−25% chroma' },
  { id: 'D', label: 'D', name: 'Strongly muted',  hint: '−45% chroma' },
];

const _variant = (id, base, six) => {
  if (id === 'B') return six;
  if (id === 'C') return damp(base, 0.25, 0.05);
  if (id === 'D') return damp(base, 0.45, 0.07);
  return base;
};

// --- Active tone -----------------------------------------------------------
// Read ONCE at module load, deliberately: the switch reloads the page, so there
// is no reactive machinery here to unpick when the variant is pinned (S4).
// localStorage only -- this is a decision tool, not tenant configuration, so it
// never touches sidebar_config or the backend.
const TONE_KEY = 'edablo_categorical_tone';

export function getCategoricalTone() {
  try { const v = localStorage.getItem(TONE_KEY); return /^[ABCD]$/.test(v || '') ? v : 'A'; }
  catch { return 'A'; }
}

/** Persist and reload -- callers don't need to re-render anything themselves. */
export function setCategoricalTone(id) {
  try {
    if (id === 'A') localStorage.removeItem(TONE_KEY); // A is the default -> store nothing
    else localStorage.setItem(TONE_KEY, id);
  } catch { /* storage blocked -> the switch is a no-op, which is honest */ }
  if (typeof window !== 'undefined') window.location.reload();
}

const TONE = getCategoricalTone();

// hex(lowercased 500-level) -> hex in the active tone. Built once.
const _MAP = Object.fromEntries(
  HUES.map(([, base, six]) => [base.toLowerCase(), _variant(TONE, base, six)])
);

/**
 * Map a stored/literal hex onto the active tone. Unknown colours (a custom hex
 * the owner typed, brand orange, white, a CSS var) pass through untouched.
 * @param {string} hex
 * @returns {string}
 */
export function categoricalTone(hex) {
  if (typeof hex !== 'string' || hex[0] !== '#' || hex.length !== 7) return hex;
  return _MAP[hex.toLowerCase()] ?? hex;
}

/** The canonical palette in the active tone -- for swatch pickers and any
 *  consumer that just needs "a set of distinguishable colours". */
export const CATEGORICAL_PALETTE = HUES.map(([, base, six]) => _variant(TONE, base, six));

/** Brand orange, exported so callers stop re-typing the literal. Never toned. */
export const CATEGORICAL_BRAND = BRAND_ORANGE;

/** Chart/series order: brand orange first (the tone a chart falls back to
 *  anyway), then a hue-wheel walk picked for adjacent-series contrast. */
export const SERIES_COLORS = [
  CATEGORICAL_BRAND,
  ...['blue', 'emerald', 'purple', 'red', 'teal', 'pink', 'yellow', 'sky', 'lime', 'orange', 'violet']
    .map(n => {
      const row = HUES.find(h => h[0] === n);
      return _variant(TONE, row[1], row[2]);
    }),
];
