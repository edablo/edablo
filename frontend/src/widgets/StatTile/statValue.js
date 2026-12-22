// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/statValue.js
// T1047 S1: the two pure functions that turn an aggregate value into something a
// human reads -- rule matching and number formatting. Extracted from index.jsx
// verbatim so the section-header BADGE renderer and the tile itself cannot drift:
// the same value, the same rules and the same separator settings must produce the
// same text and the same colour wherever they are drawn. Behaviour is unchanged
// for the tile; this file is a move, not a rewrite.

import { fmtNumber } from '../../utils/numberFormat';
import { categoricalTone, categoricalText } from '../../utils/categoricalColors';

// T1344: ONE number formatter, and it is the grid's. Until now this file built
// its own from Intl + string replaces, and the two disagreed on the character
// that separates thousands: the grid's SPACE_COMMA goes through fr-FR and emits
// U+202F (narrow no-break space), this one emitted U+00A0. Same value, same
// tenant setting, different glyph in the table and in the tile beside it --
// which is exactly the drift T1188 removed for the setting READ and left in
// place for the formatting itself.
//
// Kept here, because they are this file's contract and not the grid's:
//   * null -> em-dash. A tile with no number yet must not print "0.00".
//   * a non-numeric value passes through as text.
//   * the separator names are lower-case here and upper-case in the grid.
// separator: no_formatting | space_comma | space_period | comma_period | period_comma
export const fmtStatNum = (v, decimals = 2, separator = 'space_comma') => {
  if (v == null) return '\u2014';
  const n = Number(v);
  if (isNaN(n)) return String(v);
  // no_formatting has no counterpart in the grid's vocabulary; its else-branch
  // (toFixed) is the same ungrouped output, so it maps onto an unknown name.
  return fmtNumber(n, decimals, separator === 'no_formatting' ? '' : String(separator).toUpperCase());
};

// T1357: what the tile will ACTUALLY format with. An unset key on the widget means
// "inherit from the field", and the config panel has to be able to SAY that -- so
// unset is null-or-absent, never `'key' in config`: WidgetConfigPanel merges patches
// ({...draft, ...patch}), so a patch carrying an undefined value still puts the key
// in the object and `in` would read it as set. Named and shared because the panel
// and the renderer disagreed about it in silence until T1344 made it visible.
export const effNumberFormat = (config, fieldMeta) => ({
  decimals:  (config?.decimals  != null) ? config.decimals  : (fieldMeta?.decimalPlaces ?? 2),
  separator: (config?.separator != null) ? config.separator : (fieldMeta?.separator     ?? config?.startSeparator ?? 'space_comma'),
});

// First match wins -- the semantics the editor states out loud ("Numbers are
// assigned the first color that they match"). Returns the matched rule, or the
// `otherwise` entry, or null. A null value (still loading) matches NOTHING on
// purpose: it keeps a `hide` rule from flickering the tile or badge in and out
// on every poll before a real number has arrived.
// T954: the one gate for the tile, the section badge and the group chips, so the
// stored colour is toned here and the three cannot differ.
export function evalColorRules(val, rules) {
  const r = matchColorRule(val, rules);
  return r?.color ? { ...r, color: categoricalTone(r.color) } : r;
}

function matchColorRule(val, rules) {
  if (!rules?.length || val == null) return null;
  const num = Number(val);
  for (const r of rules) {
    if (r.operator === 'otherwise') return r;
    const rv = Number(r.value ?? 0);
    const hit =
      r.operator === '='  ? num === rv :
      r.operator === '!=' ? num !== rv :
      r.operator === '>'  ? num > rv   :
      r.operator === '<'  ? num < rv   :
      r.operator === '>=' ? num >= rv  :
      r.operator === '<=' ? num <= rv  : false;
    if (hit) return r;
  }
  return rules.find(r => r.operator === 'otherwise') ?? null;
}

// Relative luminance of a #rrggbb string, 1 when unparseable. Used to keep a very
// light rule colour readable as INK: above the threshold the caller falls back to
// the muted foreground instead of painting near-white text on a light surface.
export const statLum = (hex) => {
  const c = (hex || '').replace('#', '');
  if (c.length < 6) return 1;
  const r = parseInt(c.slice(0, 2), 16) / 255;
  const g = parseInt(c.slice(2, 4), 16) / 255;
  const b = parseInt(c.slice(4, 6), 16) / 255;
  return 0.299 * r + 0.587 * g + 0.114 * b;
};

// T1934: how a matched colour rule paints the tile. Light theme is the "vivid"
// variant the maintainer picked against Airtable: the raw 500-level hue as INK read pale
// on its own 13% tint, so the figure blended into the tile. Light now gets a
// stronger tint (20%), a 1px inner edge in the rule colour (an outline drawn
// inward: no layout change, and unlike an inset box-shadow it does not knock out
// the Card frame's drop shadow) and the ink darkened to ~70% (a 500 lands near
// its 700). Dark keeps the pre-T1934 tint; its ink is the
// hue itself, in the lighter text shade of categoricalColors.
export const statRuleInk = (hex, isDark) => {
  const c = (hex || '').replace('#', '');
  if (isDark) return categoricalText(hex, true);   // T954: readable on a dark tile
  if (c.length < 6) return hex;
  const ch = (i) => Math.round(parseInt(c.slice(i, i + 2), 16) * 0.7).toString(16).padStart(2, '0');
  return '#' + ch(0) + ch(2) + ch(4);
};
export const statRuleBg = (hex, isDark) => (isDark
  ? { background: hex + '22' }
  : { background: hex + '33', outline: '1px solid ' + hex + '66', outlineOffset: '-1px' });
