// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BrandLogo.jsx
// Canonical edablo logotype — mirrors brand/edablo-brand-mockup.jsx (the Logo block):
// 3x3 orange grid mark + "edablo" wordmark. No Northwind fallback anywhere.
//
// Grid mark colour: PINNED to brand orange (#f47c20), same as favicon.svg/manifest
// icons — the app icon/mark must read identically everywhere, regardless of which
// sidebar accent colour a tenant has picked. Tenant accent (var(--accent), see
// state/accentTheme.js) is UI-chrome theming only (buttons, active states, links)
// and must never drive this mark again.
//
// Wordmark colour:
//   dark === undefined -> "currentColor" + text-fg token (adapts to the live theme; use
//                         on the login card and in the sidebar)
//   dark === true       -> white   (force, e.g. a dark preview swatch)
//   dark === false      -> ink #111827 (force, e.g. a light preview swatch)
const O = '#f47c20';
const F = "'Inter','Segoe UI',system-ui,sans-serif";
const CELLS = [
  [0, 0, 1.0],  [1, 0, 0.50], [2, 0, 0.20],
  [0, 1, 0.30], [1, 1, 0.80], [2, 1, 0.45],
  [0, 2, 0.15], [1, 2, 0.62], [2, 2, 0.90],
];

export default function BrandLogo({ height = 52, dark, className = "" }) {
  const cs = 14, g = 3.5, s0y = 1.5, s0x = 0; // mockup Logo geometry; s0y centers the 49px-tall grid in the 52 viewBox (mockup used s0y=5 which clipped the bottom row at y=54)
  const fill = dark === undefined ? "currentColor" : (dark ? "#ffffff" : "#111827"); // edablo-lint-allow-literal (forced logo ink for previews, by design)
  const cls  = dark === undefined ? `text-fg ${className}`.trim() : className;
  return (
    <svg width={height * (210 / 52)} height={height} viewBox="0 0 210 52"
         className={cls} role="img" aria-label="edablo">
      {CELLS.map(([c, r, op], i) => (
        <rect key={i} x={s0x + c * (cs + g)} y={s0y + r * (cs + g)}
              width={cs} height={cs} rx={cs * 0.2} fill={O} opacity={op} />
      ))}
      <text x="57" y="34" fontFamily={F} fontSize="22" fontWeight="600" fill={fill}>edablo</text>
    </svg>
  );
}
