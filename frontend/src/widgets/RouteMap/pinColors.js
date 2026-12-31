// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/pinColors.js
// T2127: pin colours that stay readable on a map tile. No imports, so a .cjs gate can run it.
//
// WHY: a select option's chip colour is a PASTEL on purpose (it sits behind dark text in a
// table cell). Used as a pin fill under a number it gave pale discs with an unreadable
// white digit. Chips elsewhere stay as they are; only the pin is derived from them.
//   pinFill(hex)  -- same hue, saturated and darkened into a band where a digit reads.
//   inkOn(hex)    -- the ink (dark or white) with the HIGHER WCAG contrast on that fill.

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const parse = (hex) => {
  if (typeof hex !== 'string' || !/^#[0-9a-f]{6}$/i.test(hex)) return null;
  return [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
};
const toHex = (rgb) => '#' + rgb.map(v => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, '0')).join('');

function toHsl([r, g, b]) {
  r /= 255; g /= 255; b /= 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn;
  if (!d) return [0, 0, l];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, s, l];
}
function fromHsl(h, s, l) {
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x]
    : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return [(r + m) * 255, (g + m) * 255, (b + m) * 255];
}

// WCAG 2.x relative luminance and contrast ratio.
export function luminance(hex) {
  const rgb = parse(hex);
  if (!rgb) return 1;
  const [r, g, b] = rgb.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a, b) {
  const la = luminance(a), lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

const INK_DARK = '#111827';   // edablo-lint-allow-literal (digit ink over data colour, theme-independent)
const INK_LIGHT = '#ffffff';  // edablo-lint-allow-literal (digit ink over data colour, theme-independent)
export function inkOn(hex) {
  return contrast(hex, INK_DARK) >= contrast(hex, INK_LIGHT) ? INK_DARK : INK_LIGHT;
}

// Saturated stand-in for a pastel chip colour. It is darkened until the WHITE digit clears 4.5:1,
// whatever the hue: a mid-lightness fill is the one place neither ink reaches it (light-brown
// landed at 4.3 for both), so the fill is the thing that moves, not the ink. A grey (no hue to
// keep) just goes mid-grey. Non-hex in, same out.
export function pinFill(hex) {
  const rgb = parse(hex);
  if (!rgb) return hex;
  const [h, s] = toHsl(rgb);
  const sat = s < 0.08 ? s : clamp(Math.max(s, 0.6), 0, 0.85);
  let l = 0.45, out = toHex(fromHsl(h, sat, l));
  while (contrast(out, INK_LIGHT) < 4.5 && l > 0.1) { l -= 0.02; out = toHex(fromHsl(h, sat, l)); }
  return out;
}

// The colour a pin (or legend dot) wears for a resolved channel `{ hue, fromField }`.
// A field option is a pastel chip and gets the saturated stand-in; a rule's colour is the
// owner's choice and stays as it is.
export function pinHue(channel) {
  if (!channel?.hue) return null;
  return channel.fromField ? pinFill(channel.hue) : channel.hue;
}

// T2127: a field option arrives as a pastel chip colour and is saturated for the pin; a rule colour is left alone.
const pinPaint = (ch, color) => (color && ch?.fromField ? pinFill(color) : color);

// T2123: with BOTH channels painted the fill is the background and the outline is the stripe;
// with one, that colour is the fill. `paint` = rowPaint(). T2151: one answer for the map on
// screen (useLeafletRoute) and the map on paper (routePrintState).
// T2734: the colour goes into the text of a style, so only a colour passes.
const COLOR = /^(#[0-9a-f]{3,8}|[a-z]+|(rgb|hsl)a?\([\d\s.,%/]+\)|var\(--[\w-]+\))$/i;
const onlyColor = (v) => (typeof v === 'string' && COLOR.test(v.trim()) ? v.trim() : null);

export function stopPinColors(paint) {
  const both = !!(paint?.borderColor && paint?.bgColor);
  return {
    fill: onlyColor(both ? pinPaint(paint.bg, paint.bgColor)
      : (paint?.borderColor ? pinPaint(paint.border, paint.borderColor) : pinPaint(paint?.bg, paint?.bgColor))),
    ring: both ? onlyColor(pinPaint(paint.border, paint.borderColor)) : null,
  };
}
