// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/progressColor.js -- progress-bar colour + display-mode helpers.
//
// Colour model is now PER-FIELD (field_meta): each field carries optional
// { progressStart, progressEnd, progressMax }. The bar fill for a fraction t in
// [0,1] is interpolated in HSL along the SHORTEST hue path, so a red->green
// scheme passes through yellow (a traffic-light ramp from two stops).
// progressStart === progressEnd yields a constant colour. Interpolating hue (not
// RGB) is deliberate: an RGB red->green blend muddies to olive at the midpoint.
//
// Display MODE is PER-WIDGET (per placement): 'bar' | 'value' | 'barValue'.
//   bar      -> just the bar
//   value    -> just the number (no bar)  == "this is a plain number here"
//   barValue -> bar + number
// resolveProgressMode() also understands the legacy per-widget shape
// (display/numberDisplay 'progress' + showValue/valueOnly) so old configs keep
// rendering without a data migration.

export const PROGRESS_DEFAULT = { start: '#ef4444', end: '#22c55e', max: 100 };  // red -> green / 100
import { CATEGORICAL_PALETTE, CATEGORICAL_BRAND, categoricalTone } from './categoricalColors';

// Repeatable palette for the field-level colour choice. Predefined swatches beat
// a free colour wheel for reproducibility across fields (Tailwind-500 ramp + brand
// orange). Start/End are picked from these; a stored off-palette hex still renders.
export const PROGRESS_PALETTE = [
  ...CATEGORICAL_PALETTE.slice(0, 17), CATEGORICAL_BRAND,
  '#1e293b', // edablo-lint-allow-literal (near-black end stop, deliberately outside the categorical set)
].map(categoricalTone);

const _HEX = /^#[0-9a-fA-F]{6}$/;
export function isHexColor(v) { return typeof v === 'string' && _HEX.test(v); }

function _hexToHsl(hex) {
  const r = parseInt(hex.slice(1, 3), 16) / 255;
  const g = parseInt(hex.slice(3, 5), 16) / 255;
  const b = parseInt(hex.slice(5, 7), 16) / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  const l = (max + min) / 2;
  let h = 0, s = 0;
  if (d !== 0) {
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    if (max === r)      h = (g - b) / d + (g < b ? 6 : 0);
    else if (max === g) h = (b - r) / d + 2;
    else                h = (r - g) / d + 4;
    h *= 60;
  }
  return { h, s, l };
}

function _hslToHex(h, s, l) {
  h = ((h % 360) + 360) % 360;
  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = l - c / 2;
  let r = 0, g = 0, b = 0;
  if (h < 60)       { r = c; g = x; }
  else if (h < 120) { r = x; g = c; }
  else if (h < 180) { g = c; b = x; }
  else if (h < 240) { g = x; b = c; }
  else if (h < 300) { r = x; b = c; }
  else              { r = c; b = x; }
  const to = (v) => Math.round((v + m) * 255).toString(16).padStart(2, '0');
  return '#' + to(r) + to(g) + to(b);
}

/** Fill colour for fraction t in [0,1], interpolated HSL from start->end along
 *  the shortest hue path. Invalid colours fall back to the traffic-light default. */
export function progressFillColor(t, start, end) {
  // T954: the stored per-field stops render in the active categorical tone.
  const a0 = categoricalTone(isHexColor(start) ? start : PROGRESS_DEFAULT.start);
  const b0 = categoricalTone(isHexColor(end)   ? end   : PROGRESS_DEFAULT.end);
  if (a0 === b0) return a0;
  const f = Math.max(0, Math.min(1, Number(t) || 0));
  const a = _hexToHsl(a0);
  const b = _hexToHsl(b0);
  let dh = b.h - a.h;
  if (dh > 180) dh -= 360; else if (dh < -180) dh += 360;
  const h = a.h + dh * f;
  const s = a.s + (b.s - a.s) * f;
  const l = a.l + (b.l - a.l) * f;
  return _hslToHex(h, s, l);
}

/** Resolve the per-widget display mode from a widget-config object. The new
 *  `progressMode` wins; otherwise fall back to the legacy display/showValue/
 *  valueOnly shape (so pre-existing widget configs keep rendering). Default is
 *  'value' -- a numeric field shows as a plain number until a widget opts into a
 *  bar. Accepts either the grid `fmt` shape (display) or the card/record shape
 *  (numberDisplay). */
export function resolveProgressMode(cfg = {}) {
  const m = cfg.progressMode;
  if (m === 'bar' || m === 'value' || m === 'barValue') return m;
  const isProg = cfg.display === 'progress' || cfg.numberDisplay === 'progress';
  if (!isProg) return 'value';
  if (cfg.valueOnly) return 'value';
  return cfg.showValue === false ? 'bar' : 'barValue';
}

/** T2264: THE precedence for a bar's look, used by every placement that draws
 *  one (card cells via MiniatureCard.withProgress, the record field widget,
 *  table columns via buildColumns). The maintainer 2026-11-22: the FIELD's look
 *  (field_meta progressStart/End/Max, "Edit field" > Progress bar) is the
 *  DEFAULT everywhere; a placement's own barColor / progressMax (NumberProgressCfg)
 *  OVERRIDES it in that one place and always wins. Returns only the props the
 *  placement sets -- spread it AFTER the field, so a placement with nothing set
 *  leaves the field's look (or the built-in default) in charge. barColor is one
 *  constant colour, so it becomes both stops. */
export function placementProgress(placement = {}) {
  const out = {};
  if (isHexColor(placement.barColor)) {
    out.progressStart = placement.barColor;
    out.progressEnd = placement.barColor;
  }
  if (typeof placement.progressMax === 'number' && placement.progressMax > 0) out.progressMax = placement.progressMax;
  return out;
}
