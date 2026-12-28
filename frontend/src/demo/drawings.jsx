// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/drawings.jsx -- T2601: the line drawing on a tile of the start page.
//
// the maintainer's word (2026-12-25): no photos, no screenshots; one small, simple line
// drawing per tile, in one style. These are the drawings he approved (drawn by
// the chat): 48 x 48 box shown at 64 px, nothing filled, stroke 1.9 with round
// caps and joins, one detail in a second colour. The two colours are the ones
// he saw and approved, one pair for light and one for dark.
// Only demos that exist (or are about to: retreat, T2606) have an entry. A demo names its drawing in its entry
// (backend/demo_site.py: 'drawing'); a name that is not here leaves the place
// empty, so a new demo never borrows another one's picture.
import { useTheme } from '../context/ThemeContext';

const INK = { light: '#3c4657', dark: '#c3cad6' };      // edablo-lint-allow-literal (approved drawing colours)
const ACCENT = { light: '#2f6fed', dark: '#6b9bff' };   // edablo-lint-allow-literal (approved drawing colours)

const DRAWINGS = {
  clinic: (accent) => (
    <>
      <path d="M24 9c-3-2.6-6.2-3.5-9-2.3C10.6 8.5 9.5 13 10.6 18c.8 3.6 2 5.5 2.5 9.5.5 4.5 1 11.5 4 11.5 3.4 0 2.7-11 6.9-11s3.5 11 6.9 11c3 0 3.5-7 4-11.5.5-4 1.7-5.9 2.5-9.5C38.5 13 37.4 8.5 33 6.7 30.2 5.5 27 6.4 24 9z" />
      <path stroke={accent} d="M16 14c.4-1.7 1.5-2.7 3.2-3" />
    </>
  ),
  rental: (accent) => (
    <>
      <rect x="6" y="34" width="25" height="8" rx="4" />
      <path d="M9 34v-6h19v6M12 28V16h9l4 12" />
      <path d="M12 38h.1M18.5 38h.1M25 38h.1" />
      <path stroke={accent} d="M25 26l6-17 11 8v11M38 28h7c0 4-2 6-5 6-2 0-3-2-2-6z" />
    </>
  ),
  property: (accent) => (
    <>
      <path d="M9 41V14l14-7v34M23 18h16v23M5 41h38" />
      <path d="M14 18h4M14 25h4M14 32h4" />
      <path stroke={accent} d="M29 41v-8h5v8M29 25h5" />
    </>
  ),
  retreat: (accent) => (
    <>
      <circle cx="24" cy="10" r="4" />
      <path d="M24 17c-4 0-6 3-6 7v6M24 17c4 0 6 3 6 7v6" />
      <path d="M18 22l-8 9M30 22l8 9" />
      <path d="M18 30c-6 1-10 3-10 6 0 2 3 3 7 2l18-5M30 30c6 1 10 3 10 6 0 2-3 3-7 2l-6-1.6" />
      <path stroke={accent} d="M12 43h24" />
    </>
  ),
  production: (accent) => (
    <>
      <path d="M12 6v36M12 25h20v17M12 34h20M12 9c4 1.6 7 1.6 7 5s-3 3.4-7 5" />
      <circle stroke={accent} cx="35" cy="13" r="4" />
      <path stroke={accent} d="M35 5.5V9M35 17v3.5M27.5 13H31M39 13h3.5" />
    </>
  ),
  service: (accent) => (
    <>
      <rect x="6" y="13" width="36" height="24" rx="3" />
      <circle cx="19" cy="25" r="8" />
      <path d="M19 25v-8M19 25l6.9 4M19 25l-6.9 4M10 37v4M38 37v4" />
      <path stroke={accent} d="M32 20h5M32 25h5M32 30h5" />
    </>
  ),
  warehouse: (accent) => (
    <>
      <path d="M7 8v33M41 8v33M7 23h34M7 38h34" />
      <path d="M12 13h9v10h-9zM26 28h10v10H26z" />
      <path stroke={accent} d="M27 14v9M30 14v9M34 14v9M37 14v9" />
      <path d="M12 30h9v8h-9z" />
    </>
  ),
  construction: (accent) => (
    <>
      <path d="M8 41V22l16-12 16 12v19z" />
      <path d="M19 41V29h10v12" />
      <path stroke={accent} d="M4 41h40M4 34h9M35 34h9M4 27h6M38 27h6M4 41V21M44 41V21" />
    </>
  ),
  agency: (accent) => (
    <>
      <path d="M6 9h36v24H6zM18 41h12M24 33v8" />
      <path d="M11 14h12v8H11zM11 27h12" />
      <path stroke={accent} d="M28 28l2-6 9-9 4 4-9 9zM36 16l4 4" />
    </>
  ),
  kitchen: (accent) => (
    <>
      <path d="M9 20h30v15a5 5 0 0 1-5 5H14a5 5 0 0 1-5-5z" />
      <path d="M9 25H5M39 25h4M7 20h34" />
      <path d="M12 20c0-5 5-8 12-8s12 3 12 8M24 12V9" />
      <path stroke={accent} d="M17 31h14" />
    </>
  ),
};

export default function DemoDrawing({ name, className }) {
  const { theme } = useTheme();
  const mode = theme === 'dark' ? 'dark' : 'light';
  const draw = DRAWINGS[name] || null;
  return (
    <svg viewBox="0 0 48 48" width="64" height="64" fill="none" stroke={INK[mode]} strokeWidth="1.9"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      data-demo-drawing={draw ? name : ''} className={'shrink-0 ' + (className || '')}>
      {draw ? draw(ACCENT[mode]) : null}
    </svg>
  );
}
