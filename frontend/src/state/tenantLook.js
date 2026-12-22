// SPDX-License-Identifier: AGPL-3.0-or-later
// state/tenantLook.js -- T1923: corner roundness and UI font are the TENANT's
// look, not each reader's preference.
//
// Until T1923 both were per-browser choices in the Appearance menu (T210 corners,
// T211 font: edablo_radius / edablo_font in localStorage). The maintainer, 2026-10-19: one
// value per tenant, set by the designer in Sidebar setup, applied for everyone.
// Users keep only what really is theirs -- the light/dark appearance and High
// contrast (ThemeContext).
//
// Storage: full_config.json `radius` (0..100) and `font` (registry id), saved by
// both sidebar writers and projected by GET /api/menu. Absent -> the defaults
// below, so a tenant that never chose gets HALF of the stock rounding (the maintainer)
// and Inter.
//
// Ownership follows useAccentTheme (state/accentTheme.js), for the same reasons:
//   * the authoritative value arrives with getMenu, and only that value is
//     written to the pre-paint cache (public/prepaint.js reads it before React,
//     so a reload does not flash the default first);
//   * the live-preview event from Sidebar setup sets STATE ONLY, never the
//     cache, so a preview nobody saved cannot leak into the next load.
// The cache keys are NEW names on purpose: the old per-user keys held each
// reader's own pick, and reading them as a cache would show that pick until
// getMenu answers. They are deleted on first mount instead.
import { useEffect, useState } from 'react';
import { getMenu } from '../api/system';
import { readRaw, writeRaw, removeKey } from '../utils/storage';
import { FONT_STACKS, DEFAULT_FONT } from '../theme/fonts';

export const DEFAULT_RADIUS = 50;
const LOOK_PREVIEW_EVENT = 'edablo:look-changed';
const RADIUS_KEY = 'edablo_tenant_radius';
const FONT_KEY = 'edablo_tenant_font';
const LEGACY_KEYS = ['edablo_radius', 'edablo_font'];

export function normRadius(v) {
  const n = parseInt(v, 10);
  return Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : DEFAULT_RADIUS;
}
export function normFont(f) {
  return Object.prototype.hasOwnProperty.call(FONT_STACKS, f) ? f : DEFAULT_FONT;
}

// Every corner in the app multiplies by --radius-factor (tailwind rounded-*
// scale + inline calc() sites); circles and 999/9999 pills are excluded.
function applyRadius(radius) {
  document.documentElement.style.setProperty('--radius-factor', String(radius / 100));
}
function applyFont(font) {
  const root = document.documentElement;
  // The default face = the :root declaration in index.css -- drop the inline
  // override so the stylesheet stays the single source of the default stack.
  if (font === DEFAULT_FONT) root.style.removeProperty('--font-ui');
  else root.style.setProperty('--font-ui', FONT_STACKS[font]);
}

/** Live preview from Sidebar setup: state only, the cache is not touched. */
export function previewTenantLook(patch) {
  window.dispatchEvent(new CustomEvent(LOOK_PREVIEW_EVENT, { detail: patch }));
}

export function useTenantLook() {
  const [radius, setRadius] = useState(() => normRadius(readRaw(RADIUS_KEY)));
  const [font, setFont] = useState(() => normFont(readRaw(FONT_KEY)));

  useEffect(() => {
    LEGACY_KEYS.forEach(removeKey);
    let alive = true;
    const load = () => getMenu().then((d) => {
      if (!alive) return;
      // Unconditional, like accentColor (T938): null is how a tenant goes back
      // to the default, and `if (d.radius)` would keep a stale value forever.
      const r = normRadius(d?.radius);
      const f = normFont(d?.font);
      setRadius(r); setFont(f);
      writeRaw(RADIUS_KEY, String(r));
      writeRaw(FONT_KEY, f);
    }).catch(() => {});
    load();
    window.addEventListener('edablo:menu-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:menu-changed', load); };
  }, []);

  useEffect(() => {
    const onPreview = (e) => {
      const p = e.detail || {};
      if ('radius' in p) setRadius(normRadius(p.radius));
      if ('font' in p) setFont(normFont(p.font));
    };
    window.addEventListener(LOOK_PREVIEW_EVENT, onPreview);
    return () => window.removeEventListener(LOOK_PREVIEW_EVENT, onPreview);
  }, []);

  useEffect(() => { applyRadius(radius); }, [radius]);
  useEffect(() => { applyFont(font); }, [font]);

  return { radius, font };
}
