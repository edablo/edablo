// SPDX-License-Identifier: AGPL-3.0-or-later
// context/ThemeContext.jsx — Dark mode (X1 slice 0) + dark tone variants (T209)
// + System/Dim/Soft/High-contrast (T219). Corners (T210) and font (T211) moved
// to the tenant in T1923.
// Reads edablo_theme + edablo_theme_tone + edablo_theme_light + edablo_high_contrast
// from localStorage, applies `dark` class, `data-tone` / `data-light` /
// `data-contrast` attributes to <html>, syncs meta theme-color. The pre-paint
// script (public/prepaint.js) sets everything BEFORE React mounts (no FOUC);
// this provider keeps them in sync after mount and exposes setAppearance /
// setHighContrast / toggle.
//
// T1923: corner roundness and UI font are NOT here any more. They stopped being
// a per-reader preference and became the tenant's look, set by the designer in
// Sidebar setup -- see state/tenantLook.js. FONT_STACKS stays re-exported below
// because the font registry is still read through this module.
//
// `themePref` = raw preference, 'light' | 'dark' | 'system' (edablo_theme).
// 'system' tracks prefers-color-scheme live (matchMedia listener) and is NOT
// itself a class — the public `theme` ('light' | 'dark') is what actually gets
// applied, and stays a drop-in for every existing `theme === 'dark'` call site.
// Dark tone (theme==='dark') = 'graphite' (default) | 'black' | 'navy' | 'dim'
// -> html.dark[data-tone="…"] in index.css; graphite = no attribute.
// Light variant (theme==='light') = 'default' | 'soft' (off-white)
// -> html:not(.dark)[data-light="soft"]; default = no attribute.
// High contrast = independent boolean (edablo_high_contrast) -> [data-contrast=
// "high"], boosts line/muted-text tokens regardless of theme/tone/variant.
import { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { readRaw, writeRaw } from '../utils/storage';
import { FONT_STACKS } from '../theme/fonts';
import {
  readOverrides, writeOverrides, applyDisplay, emptyOverrides,
  setValue as setDisplayParam,
} from '../theme/display';

const ThemeContext = createContext(null);

export const DARK_TONES = ['graphite', 'black', 'navy', 'dim'];
export const LIGHT_VARIANTS = ['default', 'soft'];

// T967: the stacks live in the registry (src/theme/fonts.json), not here. Every
// call site already imports FONT_STACKS from this module, so it is re-exported
// rather than moved -- and the boot map in index.html plus the @font-face rules
// in index.css are generated from that same registry, which is what finally
// makes "keep these in sync" a gate instead of a comment.
export { FONT_STACKS };

// Browser chrome colour per resolved appearance. Light variants (default/soft)
// share one value (matches the static <meta> default in index.html — chrome
// colour is a brand choice, not a literal surface mirror). Keep in sync with
// the boot script in index.html and the --surface values in index.css.
const META_COLOR = {
  light:    '#111111', // edablo-lint-allow-literal (theme ink ramp definition)
  graphite: '#1b1b1d',
  black:    '#0a0a0b',
  navy:     '#111a2b',
  dim:      '#2b2e35',
};

function normThemePref(t) {
  return (t === 'dark' || t === 'system') ? t : 'light';
}
function normTone(t) {
  return DARK_TONES.includes(t) ? t : 'graphite';
}
function normLightVariant(v) {
  return LIGHT_VARIANTS.includes(v) ? v : 'default';
}
function readSystemDark() {
  try { return window.matchMedia('(prefers-color-scheme: dark)').matches; }
  catch { return false; }
}

function applyTheme(resolvedTheme, tone, lightVariant) {
  const root = document.documentElement;
  if (resolvedTheme === 'dark') {
    root.classList.add('dark');
    root.removeAttribute('data-light');
    // graphite = default html.dark literals — no attribute needed.
    if (tone === 'graphite') root.removeAttribute('data-tone');
    else root.setAttribute('data-tone', tone);
  } else {
    root.classList.remove('dark');
    root.removeAttribute('data-tone');
    if (lightVariant === 'soft') root.setAttribute('data-light', 'soft');
    else root.removeAttribute('data-light');
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) {
    meta.setAttribute('content',
      resolvedTheme === 'dark' ? (META_COLOR[tone] ?? META_COLOR.graphite) : META_COLOR.light);
  }
}

function applyContrast(on) {
  const root = document.documentElement;
  if (on) root.setAttribute('data-contrast', 'high');
  else root.removeAttribute('data-contrast');
}

// T975: display parameters (shadow depth, text size, icon size) live in
// theme/display.js -- see that file for the registry and the storage shape.

export function ThemeProvider({ children }) {
  // Raw preference, incl. 'system' — internal name to avoid confusion with the
  // public `theme` below (which stays the RESOLVED 'light'|'dark' value: 12+
  // existing call sites across the app do `theme === 'dark'` directly and must
  // not silently break when the preference is 'system').
  const [themePref, setThemePrefState] = useState(
    () => normThemePref(readRaw('edablo_theme'))
  );
  const [tone, setToneState] = useState(
    () => normTone(readRaw('edablo_theme_tone'))
  );
  const [lightVariant, setLightVariantState] = useState(
    () => normLightVariant(readRaw('edablo_theme_light'))
  );
  const [highContrast, setHighContrastState] = useState(
    () => readRaw('edablo_high_contrast') === '1'
  );
  const [systemDark, setSystemDark] = useState(readSystemDark);
  const [display, setDisplayState] = useState(readOverrides);

  const theme = themePref === 'system' ? (systemDark ? 'dark' : 'light') : themePref;

  // T219: live OS preference — only matters while themePref==='system', but the
  // listener stays mounted so switching TO system later doesn't need a stale read.
  useEffect(() => {
    let mq;
    try { mq = window.matchMedia('(prefers-color-scheme: dark)'); } catch { return undefined; }
    const handler = (e) => setSystemDark(e.matches);
    if (mq.addEventListener) mq.addEventListener('change', handler);
    else mq.addListener(handler); // Safari <14 fallback
    return () => {
      if (mq.removeEventListener) mq.removeEventListener('change', handler);
      else mq.removeListener(handler);
    };
  }, []);

  useEffect(() => {
    applyTheme(theme, tone, lightVariant);     // idempotent under StrictMode; `theme` here = resolved
    writeRaw('edablo_theme', themePref);         // store the PREFERENCE (may be 'system'), not the resolved value
    writeRaw('edablo_theme_tone', tone);
    writeRaw('edablo_theme_light', lightVariant);
  }, [theme, themePref, tone, lightVariant]);

  useEffect(() => {
    applyContrast(highContrast);                   // idempotent under StrictMode
    writeRaw('edablo_high_contrast', highContrast ? '1' : '0');
  }, [highContrast]);

  // T975: shadow depth is stored per colour mode, so this re-applies when the
  // theme flips as well as when a slider moves.
  useEffect(() => {
    applyDisplay(display, theme);            // idempotent under StrictMode
    writeOverrides(display);
  }, [display, theme]);

  const setTheme         = useCallback((t) => setThemePrefState(normThemePref(t)), []);
  const setTone          = useCallback((t) => setToneState(normTone(t)), []);
  const setLightVariant  = useCallback((v) => setLightVariantState(normLightVariant(v)), []);
  const setHighContrast  = useCallback((v) => setHighContrastState(!!v), []);
  /** Set one display parameter for the CURRENT mode; a value equal to the
   *  default drops the override rather than storing it (see display.js). */
  const setDisplayValue  = useCallback(
    (param, value) => setDisplayState(ov => setDisplayParam(ov, param, theme, value)),
    [theme]
  );
  const resetDisplay     = useCallback(() => setDisplayState(emptyOverrides()), []);
  /** One-shot picker helper: 'system' | 'light' | 'soft' | 'graphite' | 'black' | 'navy' | 'dim'. */
  const setAppearance = useCallback((a) => {
    if (a === 'system') { setThemePrefState('system'); return; }
    if (a === 'light' || a === 'soft') {
      setLightVariantState(a === 'soft' ? 'soft' : 'default');
      setThemePrefState('light');
      return;
    }
    setToneState(normTone(a));
    setThemePrefState('dark');
  }, []);
  const toggle = useCallback(() => setThemePrefState(p => (p === 'dark' ? 'light' : 'dark')), []);

  return (
    <ThemeContext.Provider value={{
      theme, themePref, tone, lightVariant, highContrast, display,
      setTheme, setTone, setLightVariant, setHighContrast,
      setDisplayValue, resetDisplay,
      setAppearance, toggle,
    }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  return useContext(ThemeContext) ?? {
    theme: 'light', themePref: 'light', tone: 'graphite', lightVariant: 'default',
    highContrast: false, display: emptyOverrides(),
    setTheme: () => {}, setTone: () => {}, setLightVariant: () => {}, setHighContrast: () => {},
    setDisplayValue: () => {}, resetDisplay: () => {},
    setAppearance: () => {}, toggle: () => {},
  };
}
