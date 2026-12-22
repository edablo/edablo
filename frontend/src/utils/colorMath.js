// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/colorMath.js
// Pure hex / HSL / WCAG helpers. No React, no DOM, no palette knowledge.
//
// T952: these lived inside `state/accentTheme.js` under a comment saying the
// only consumer was the dark-mode contrast gate right below them, so pulling in
// a colour library "would be the tail wagging the dog". That reasoning held for
// exactly one consumer. `components/sidebarColors.js` now needs the same maths
// to derive a dark sidebar tone, and it CANNOT import accentTheme -- accentTheme
// already imports sidebarColors, so the edge would close a cycle. Copying twelve
// lines into the second file is the trap this project keeps re-learning (two
// hand-maintained copies drift), so the maths moves down the dependency chain
// instead: this module imports nothing, both callers import it.
//
// Bodies are unchanged from the accentTheme originals -- this was a move, not a
// rewrite. Anything derived from them (the T761 light seed, the T765 dark lift)
// must come out bit-identical.

export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

const hex2 = (n) => n.toString(16).padStart(2, '0');

export const rgbToHex = ({ r, g, b }) => `#${hex2(r)}${hex2(g)}${hex2(b)}`;

/** Channels straight off a hex, so var(--x) and rgb(var(--x-rgb)) stay bit-identical
 *  (no round-trip through HSL). Space-separated, ready for a CSS opacity modifier. */
export const hexToChannels = (hex) =>
  `${parseInt(hex.slice(1, 3), 16)} ${parseInt(hex.slice(3, 5), 16)} ${parseInt(hex.slice(5, 7), 16)}`;

/** #rrggbb -> { h: 0..360, s: 0..1, l: 0..1 } */
export function hexToHsl(hex) {
  const r = parseInt(hex.slice(1, 3), 16) / 255;
  const g = parseInt(hex.slice(3, 5), 16) / 255;
  const b = parseInt(hex.slice(5, 7), 16) / 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  const l = (max + min) / 2;
  let h = 0, s = 0;
  const d = max - min;
  if (d !== 0) {
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    switch (max) {
      case r: h = (g - b) / d + (g < b ? 6 : 0); break;
      case g: h = (b - r) / d + 2; break;
      default: h = (r - g) / d + 4; break;
    }
    h *= 60;
  }
  return { h, s, l };
}

/** h 0..360, s/l 0..1 -> { r, g, b } 0..255 ints */
export function hslToRgb(h, s, l) {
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
  return {
    r: Math.round((r + m) * 255),
    g: Math.round((g + m) * 255),
    b: Math.round((b + m) * 255),
  };
}

/** Convenience: shift a hex's HSL lightness, hue and saturation untouched. */
export const withLightness = (hex, l) => {
  const hsl = hexToHsl(hex);
  return rgbToHex(hslToRgb(hsl.h, hsl.s, clamp(l, 0, 1)));
};

/** WCAG relative luminance. */
export function relLuminance(hex) {
  const ch = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92));
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}

/** WCAG contrast ratio between two hexes (order-independent, 1..21). */
export function contrastRatio(a, b) {
  const la = relLuminance(a);
  const lb = relLuminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/**
 * Walk a hex's HSL lightness in one direction until it clears `minCr` against
 * `against`. Hue and saturation are never touched, so the tenant's colour stays
 * recognisably itself -- it only moves far enough to read. Returns `hex`
 * unchanged when it already clears the bar.
 *
 * @param {string} hex      starting colour
 * @param {string} against  surface to measure against
 * @param {number} minCr    target contrast ratio
 * @param {number} dir      +1 to brighten, -1 to darken
 * @param {number} limit    lightness the walk stops at (0..1)
 * @param {number} step     lightness increment per iteration
 */
export function walkToContrast(hex, against, minCr, dir, limit, step = 0.01) {
  if (contrastRatio(hex, against) >= minCr) return hex;
  const { h, s, l } = hexToHsl(hex);
  for (let x = l + dir * step; dir > 0 ? x <= limit : x >= limit; x += dir * step) {
    const out = rgbToHex(hslToRgb(h, s, x));
    if (contrastRatio(out, against) >= minCr) return out;
  }
  return rgbToHex(hslToRgb(h, s, limit));
}
