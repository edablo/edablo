// SPDX-License-Identifier: AGPL-3.0-or-later
// state/accentTheme.js
// Global app accent (CSS vars on :root), derived from a palette colour id.
// One seed per hue: the saturated `.dark` shade from sidebarColors. The id fed
// in is the tenant's OPTIONAL accentColor when set, else the sidebar colour id
// (T938) -- the derivation itself is id-agnostic and unchanged.
//
// T761 (2026-07-31) -- the light-mode ramp is GONE; `.dark` IS the light accent.
// T100-S0 rendered the seed at a fixed HSL L=0.52 to brighten it for white
// surfaces, but fixed HSL L is not fixed perceptual lightness: contrast on white
// ranged 1.17 (fern) .. 7.56 (indigo), and brand orange sat at 2.71 -- so every
// `bg-accent` button (194 of them) carried an unreadable white label. The seed
// palette was already tuned for legibility: all 36 land 4.92 .. 7.90 on white,
// and white-on-seed is the same figure, so text and buttons fix together.
// Side effect: the sidebar's active item and the rest of the UI now share ONE
// tone instead of two shades of a hue -- which was the reported bug.
//
// DARK mode keeps the T100 brightening: the seed is tuned for a pastel sidebar,
// not for a dark surface, and reads as mud there. The original rule was simply
// applied to the wrong mode -- a tone picked for dark backgrounds was shipping
// on white. Orange stays pinned to brand #f47c20 in dark for the same reason.
//
// The hex fallbacks in index.css (:root / html.dark) cover pre-JS / login render;
// once the sidebar config resolves we overwrite these inline on :root.
import {
  SIDEBAR_COLOR_MAP,
  sidebarColorSection,
  sidebarColorSectionDark,
} from '../components/sidebarColors';
// T952: the hex/HSL/WCAG helpers below used to be defined in this file. They now
// live in utils/colorMath.js because sidebarColors.js needs the same maths for
// the dark sidebar tone and cannot import this module (cycle). Bodies unchanged.
import {
  clamp,
  rgbToHex,
  hexToChannels,
  hexToHsl,
  hslToRgb,
  walkToContrast,
} from '../utils/colorMath';

// Brand orange, pinned exactly (D1). Only the base tone is pinned now -- strong
// and the channels are computed from it like every other hue (T765).
const ORANGE = '#f47c20';

// DARK-MODE ramp targets (HSL). Light mode no longer ramps -- see header.
const ACCENT_L = 0.52;
const S_MIN = 0.60;
const S_MAX = 0.92;

// Light mode: `--accent-strong` (hover/pressed) sits one step below the seed.
// Floor keeps the darkest seeds (fern L=0.23) off black.
const STRONG_DROP  = 0.08;
const STRONG_FLOOR = 0.15;

// Dark mode contrast gate (T765). Measured against the LIGHTEST surface an accent
// can land on across all three dark tones -- which is navy's --surface-2, not
// graphite's: #1b2739 and #262629 look nothing alike but their luminances differ
// in the fourth decimal, and navy edges it. Aiming at graphite left fuchsia at
// 4.49 on navy. Clear the lightest and the rest follow. A colour already above
// the floor is returned untouched -- brand orange sits at 5.57 and never moves.
const DARK_SURFACE = '#1b2739';
const DARK_MIN_CR  = 4.5;
const LIFT_STEP    = 0.01;
const LIFT_CEIL    = 0.95;
const STRONG_CEIL  = 0.97;

/**
 * The T100 ramp: a bright, saturated take on the hue, honouring the same pins as
 * before (brand orange D1, the neutral rows T752/T759). T761 removed it from the
 * foreground because it fails contrast there -- but it was never wrong as a
 * BRIGHT tone, which is exactly what a 10%-opacity tint and the dark base both
 * want. So it survives here under its own name instead of being deleted.
 */
function brandRamp(id, seed) {
  if (!id || id === 'orange' || !SIDEBAR_COLOR_MAP[id]) return ORANGE;
  const pinned = SIDEBAR_COLOR_MAP[id].accent;
  if (pinned) return pinned;
  const { h, s } = hexToHsl(seed);
  return rgbToHex(hslToRgb(h, clamp(s, S_MIN, S_MAX), ACCENT_L));
}

/**
 * Raise HSL lightness until `hex` clears DARK_MIN_CR against the dark surface.
 * Hue and saturation are untouched, so the tenant's colour stays recognisably
 * itself -- it only gets bright enough to read. Returns `hex` unchanged when it
 * already clears the floor.
 */
function liftForDark(hex) {
  return walkToContrast(hex, DARK_SURFACE, DARK_MIN_CR, +1, LIFT_CEIL, LIFT_STEP);
}

/**
 * `--accent-strong` for dark. Goes UP, not down: both of its jobs invert on a
 * dark surface -- `hover:bg-accent-strong` should brighten a button rather than
 * dim it, and `text-accent-strong` needs MORE contrast against the background,
 * not less. Same one-step distance as light, opposite direction.
 */
function strongForDark(hex) {
  const { h, s, l } = hexToHsl(hex);
  return rgbToHex(hslToRgb(h, s, Math.min(STRONG_CEIL, l + STRONG_DROP)));
}

/**
 * Derive accent CSS values for a sidebar colour id.
 * @param {string|null} id  sidebar colour id (e.g. 'blue'); null/unknown -> orange default
 * @param {boolean} isDark  dark-mode active (affects --accent-bg only)
 * @returns {{accent:string, accentStrong:string, accentRgb:string, accentBg:(string|null)}}
 */
export function deriveAccent(id, isDark) {
  const bg = (isDark ? sidebarColorSectionDark(id) : sidebarColorSection(id))
    ?? (isDark ? sidebarColorSectionDark('orange') : sidebarColorSection('orange'));

  // Unknown / not-yet-resolved id falls back to the canonical orange row.
  const seed = SIDEBAR_COLOR_MAP[id]?.dark ?? SIDEBAR_COLOR_MAP.orange.dark;

  // --- LIGHT: the seed IS the accent (T761) --------------------------------
  // No ramp, no saturation floor, no pinned escape hatches -- every row in the
  // palette already clears AA on white (4.92 .. 7.90), neutrals included, and
  // this is the exact tone the sidebar's own active item uses.
  if (!isDark) {
    const { h, s, l } = hexToHsl(seed);
    return {
      accent: seed,
      accentStrong: rgbToHex(hslToRgb(h, s, Math.max(STRONG_FLOOR, l - STRONG_DROP))),
      accentRgb: hexToChannels(seed),
      // Tints keep the bright ramp (T768). A dark seed at 10% opacity over white
      // barely carries any chroma -- white dominates -- so selections came out
      // grey. Measured after T761: tint lightness held (-4.6%) but saturation
      // fell 51% on average and 95% at worst. The ramp puts the colour back.
      accentTintRgb: hexToChannels(brandRamp(id, seed)),
      accentBg: bg,
    };
  }

  // --- DARK: pick a base tone, then lift it until it reads (T765) ----------
  // Base tone still honours the pins -- brand orange (D1) and the neutral rows
  // (T752/T759) choose their own, the ramp handles everything else. All three
  // paths then meet ONE contrast gate, so nothing is special-cased twice and a
  // colour that already reads is passed straight through.
  const accent = liftForDark(brandRamp(id, seed));
  return {
    accent,
    accentStrong: strongForDark(accent),
    accentRgb: hexToChannels(accent), // read off the hex -> bit-identical to var(--accent)
    accentTintRgb: hexToChannels(accent), // already bright here, no separate ramp needed
    accentBg: bg,
  };
}

/**
 * Apply accent vars to :root. Idempotent; safe to call on every colour/theme change.
 * No cleanup — inline props on documentElement should persist even if the caller
 * (Sidebar) transiently unmounts.
 */
export function applyAccentTheme(id, isDark) {
  if (typeof document === 'undefined') return;
  const a = deriveAccent(id, isDark);
  const root = document.documentElement.style;
  root.setProperty('--accent', a.accent);
  root.setProperty('--accent-strong', a.accentStrong);
  root.setProperty('--accent-rgb', a.accentRgb);
  root.setProperty('--accent-tint-rgb', a.accentTintRgb);
  if (a.accentBg) root.setProperty('--accent-bg', a.accentBg);
}

// --- First-paint flash guard (T100) ----------------------------------------
// The sidebar colour id is only known once getMenu() resolves; until then the
// sidebar renders the C default (cream/orange) and :root carries the orange
// hex fallback from index.css, so a refresh briefly flashes orange before the
// real tenant hue lands. We cache the LAST KNOWN colour id and re-apply it
// before React's first render. localStorage is per-origin and each tenant lives
// on its own host, so a single key is already effectively per-tenant. Only the
// AUTHORITATIVE colour (from getMenu) is ever written here — never a live
// preview tick — so a cancelled colour preview can't poison the next load.
const SIDEBAR_COLOR_KEY = 'edablo_sidebar_color';

export function storeSidebarColor(id) {
  try {
    if (typeof id === 'string' && id) localStorage.setItem(SIDEBAR_COLOR_KEY, id);
    else localStorage.removeItem(SIDEBAR_COLOR_KEY); // reset-to-default -> orange fallback
  } catch { /* storage blocked (private mode) -> degrade to the live flash */ }
}

export function getStoredSidebarColor() {
  try { return localStorage.getItem(SIDEBAR_COLOR_KEY) || null; }
  catch { return null; }
}

// T938: sibling cache for the OPTIONAL accent override. Same rules as the
// sidebar key: only the authoritative getMenu value is ever written (never a
// live preview tick); null/absent clears -> boot falls back to the sidebar id.
const ACCENT_COLOR_KEY = 'edablo_accent_color';

export function storeAccentColor(id) {
  try {
    if (typeof id === 'string' && id) localStorage.setItem(ACCENT_COLOR_KEY, id);
    else localStorage.removeItem(ACCENT_COLOR_KEY);
  } catch { /* storage blocked (private mode) -> degrade to the live flash */ }
}

export function getStoredAccentColor() {
  try { return localStorage.getItem(ACCENT_COLOR_KEY) || null; }
  catch { return null; }
}

// T952: third sibling -- the sidebar TONE ('tint' | 'dark'). Cached for the same
// reason as the hue: the tone only arrives with getMenu, and without a cache a
// refresh on a navy sidebar flashes the pastel default first. Unlike the two
// keys above this one never reaches :root -- the accent is deliberately
// tone-independent -- it exists purely so Sidebar's first render is right.
const SIDEBAR_TONE_KEY = 'edablo_sidebar_tone';

export function storeSidebarTone(tone) {
  try {
    if (tone === 'dark') localStorage.setItem(SIDEBAR_TONE_KEY, 'dark');
    else localStorage.removeItem(SIDEBAR_TONE_KEY); // 'tint' is the default -> store nothing
  } catch { /* storage blocked (private mode) -> degrade to the live flash */ }
}

export function getStoredSidebarTone() {
  try { return localStorage.getItem(SIDEBAR_TONE_KEY) || null; }
  catch { return null; }
}

// Called once from main.jsx before mount: paint the accent vars from the cached
// colour so var(--accent)-driven chrome doesn't flash orange on refresh. Reads
// the theme straight from its own localStorage key (no React yet). Safe no-op
// when nothing is cached (resolves to the same orange the CSS fallback shows).
export function bootAccentTheme() {
  let isDark = false;
  try { isDark = localStorage.getItem('edablo_theme') === 'dark'; } catch { /* default light */ }
  // T938: accent override wins; sidebar id stays the derived fallback.
  applyAccentTheme(getStoredAccentColor() ?? getStoredSidebarColor(), isDark);
}

// ── ownership (T1684) ───────────────────────────────────────────────────────
// The app's accent used to be applied from inside Sidebar's render, and Sidebar
// also fetched it, held it in local state and persisted it. So the whole
// lifecycle of an application-wide colour lived in a NAVIGATION component, and
// unmounting that component -- which kiosk mode wants to do, exactly as it
// already does with Topbar and BottomNav -- left the accent applied by nothing
// but boot. Boot reads localStorage, which that same effect was the only writer
// of, so a FRESH kiosk profile (a wallboard nobody logs into twice) rendered in
// the default orange and the symptom pointed at this file, nowhere near the
// cause.
//
// This hook is that ownership, mounted by Layout. It costs no extra request:
// Layout already calls getMenu() and already listens for `edablo:menu-changed`;
// it simply dropped `color` and `accentColor` on the floor.
//
// TWO RULES CARRIED OVER VERBATIM, because both are load-bearing and both would
// survive a rewrite that only checks the happy path:
//   1. `accentColor` is set UNCONDITIONALLY (T938). `d?.accentColor || null`
//      must not become `if (d.accentColor)`: null is how a removed override is
//      CLEARED, and the conditional form leaves a stale one in place forever.
//   2. The live-preview events set STATE ONLY, never the boot cache (T100).
//      The cache is written exclusively from the authoritative getMenu value, so
//      a preview the user cancels cannot poison the next load.
import { useEffect, useState } from 'react';
import { getMenu } from '../api/system';

export function useAccentTheme(isDark) {
  const [color, setColor] = useState(() => getStoredSidebarColor());
  const [accent, setAccent] = useState(() => getStoredAccentColor());

  // Authoritative values: fetch, persist, and re-fetch when a setup save says so.
  useEffect(() => {
    let alive = true;
    const load = () => getMenu().then((d) => {
      if (!alive) return;
      setColor(d?.color || null);             // T2296: unconditional, like the accent -- Live after a Designer session kept the draft hue
      storeSidebarColor(d?.color || null);
      setAccent(d?.accentColor || null);      // unconditional -- see rule 1
      storeAccentColor(d?.accentColor || null);
    }).catch(() => {});
    load();
    window.addEventListener('edablo:menu-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:menu-changed', load); };
  }, []);

  // Live preview from the setup modal: state only -- see rule 2.
  useEffect(() => {
    const onColor = (e) => setColor(e.detail);
    const onAccent = (e) => setAccent(e.detail ?? null);
    window.addEventListener('edablo:color-changed', onColor);
    window.addEventListener('edablo:accent-changed', onAccent);
    return () => {
      window.removeEventListener('edablo:color-changed', onColor);
      window.removeEventListener('edablo:accent-changed', onAccent);
    };
  }, []);

  useEffect(() => { applyAccentTheme(accent ?? color, !!isDark); }, [accent, color, isDark]);

  return { color, accent };
}

