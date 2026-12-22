// SPDX-License-Identifier: AGPL-3.0-or-later
// theme/display.js — the registry of user-tunable display parameters (T975).
//
// Why a registry and not a hand-written form: every parameter needs the same
// five things stated once — a CSS variable, a default, a legal range, a label,
// and whether it differs per colour mode. DisplaySettingsModal renders straight
// from this list and ThemeContext applies it.
//
// The stored shape is keyed by CSS VARIABLE, not by our own id:
//
//   edablo_display = {"both":{"--fs-xs":"12.5px"},"light":{"--shadow-menu-a":"0.14"},"dark":{}}
//
// so the boot script in index.html is a generic replay loop — it sets whatever
// it finds and knows nothing about which parameters exist. Adding a slider
// later means editing THIS FILE ONLY; there is no second copy to keep in sync
// (the trap that produced the generated font block, T969).
//
// Defaults are the values the four design axes settled on (T971 type, T956
// icons, T964 shadows) and live in index.css. Only DEVIATIONS are stored: an
// untouched app writes nothing, and "Restore defaults" is a delete rather than
// a re-write of numbers that would go stale the day a default changes.

/** scope: 'both' = one value app-wide · 'mode' = separate light/dark values. */
export const DISPLAY_PARAMS = [
  // Corner roundness is NOT here: it predates this window as its own slider
  // (T210) and, since T1923, is the tenant's setting in Sidebar setup.

  // Shadows: OPACITY only. Geometry (blur, offset) is what says "menu" versus
  // "modal", so it stays fixed.
  { id: 'shadowMenu',   group: 'depth', scope: 'mode', cssVar: '--shadow-menu-a',
    label: 'Menus and dropdowns', min: 0, max: 0.8, step: 0.01, decimals: 2,
    def: { light: 0.10, dark: 0.45 } },
  { id: 'shadowModal',  group: 'depth', scope: 'mode', cssVar: '--shadow-modal-a',
    label: 'Dialogs and drawers', min: 0, max: 0.9, step: 0.01, decimals: 2,
    def: { light: 0.25, dark: 0.60 } },
  { id: 'shadowCard',   group: 'depth', scope: 'mode', cssVar: '--shadow-card-a',
    label: 'Widget cards',        min: 0, max: 0.8, step: 0.01, decimals: 2,
    def: { light: 0.10, dark: 0.35 } },
  { id: 'shadowFrozen', group: 'depth', scope: 'mode', cssVar: '--shadow-frozen-a',
    label: 'Frozen column edge',  min: 0, max: 0.6, step: 0.01, decimals: 2,
    def: { light: 0.07, dark: 0.30 } },

  // Type: the three interface sizes. Line height follows the size by ratio in
  // index.css, so there is no fourth knob and no way to set 16px text on a
  // 15px line.
  { id: 'fontSm',  group: 'type', scope: 'both', cssVar: '--fs-sm',  unit: 'px',
    label: 'Content and dialogs', min: 13, max: 16,   step: 0.5, decimals: 1, def: 14 },
  { id: 'fontXs',  group: 'type', scope: 'both', cssVar: '--fs-xs',  unit: 'px',
    label: 'Default interface',   min: 11, max: 13.5, step: 0.5, decimals: 1, def: 12 },
  { id: 'font2xs', group: 'type', scope: 'both', cssVar: '--fs-2xs', unit: 'px',
    label: 'Labels and meta',     min: 10, max: 12,   step: 0.5, decimals: 1, def: 11 },

  // Icons: the three ladder steps. Illustration icons (18+) are sized to their
  // own box and stay literal (T956).
  { id: 'iconTop',  group: 'icon', scope: 'both', cssVar: '--icon-top',  unit: 'px',
    label: 'Top bar',            min: 14, max: 20, step: 1, decimals: 0, def: 16 },
  { id: 'iconTool', group: 'icon', scope: 'both', cssVar: '--icon-tool', unit: 'px',
    label: 'Toolbars and menus', min: 12, max: 17, step: 1, decimals: 0, def: 14 },
  { id: 'iconMark', group: 'icon', scope: 'both', cssVar: '--icon-mark', unit: 'px',
    label: 'Marks inside text',  min: 10, max: 14, step: 1, decimals: 0, def: 12 },
];

export const DISPLAY_GROUPS = [
  { id: 'depth', label: 'Shadow depth',
    note: 'Light and dark are tuned separately: lift that reads on white disappears on near-black.' },
  { id: 'type', label: 'Text size',
    note: 'Moves every interface label at once. Line spacing follows the size.' },
  { id: 'icon', label: 'Icon size',
    note: 'The three roles stay a ladder. Illustration icons keep their own size.' },
];

export const STORAGE_KEY = 'edablo_display';

const BY_VAR = Object.create(null);
DISPLAY_PARAMS.forEach(p => { BY_VAR[p.cssVar] = p; });

const bucketFor = (param, mode) =>
  (param.scope === 'both' ? 'both' : (mode === 'dark' ? 'dark' : 'light'));

/** The default value of a parameter in a given mode. */
export function defaultOf(param, mode) {
  return param.scope === 'mode' ? param.def[mode === 'dark' ? 'dark' : 'light'] : param.def;
}

/** Parse "0.14" / "12.5px" back to a number, clamped to the parameter's range. */
function parseStored(param, raw) {
  const n = parseFloat(raw);
  if (!isFinite(n)) return null;
  return Math.min(param.max, Math.max(param.min, n));
}

export function emptyOverrides() {
  return { both: {}, light: {}, dark: {} };
}

/** Read + sanitise. Unknown variables, wrong buckets and out-of-range values
 *  are dropped rather than trusted: this string is user-editable. */
export function readOverrides() {
  const out = emptyOverrides();
  let parsed;
  try { parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null'); } catch { return out; }
  if (!parsed || typeof parsed !== 'object') return out;
  ['both', 'light', 'dark'].forEach(bucket => {
    const src = parsed[bucket];
    if (!src || typeof src !== 'object') return;
    Object.keys(src).forEach(cssVar => {
      const param = BY_VAR[cssVar];
      if (!param) return;
      if (bucketFor(param, bucket) !== bucket) return;
      const v = parseStored(param, src[cssVar]);
      if (v !== null) out[bucket][cssVar] = v;
    });
  });
  return out;
}

export function writeOverrides(ov) {
  const asCss = { both: {}, light: {}, dark: {} };
  let any = false;
  ['both', 'light', 'dark'].forEach(bucket => {
    Object.keys(ov[bucket] || {}).forEach(cssVar => {
      const param = BY_VAR[cssVar];
      if (!param) return;
      asCss[bucket][cssVar] = ov[bucket][cssVar] + (param.unit || '');
      any = true;
    });
  });
  try {
    if (any) localStorage.setItem(STORAGE_KEY, JSON.stringify(asCss));
    else localStorage.removeItem(STORAGE_KEY);
  } catch { /* private mode or quota: the session still works, it just won't persist */ }
}

/** Effective value right now. */
export function valueOf(ov, param, mode) {
  const v = ov[bucketFor(param, mode)][param.cssVar];
  return (typeof v === 'number') ? v : defaultOf(param, mode);
}

export function isDefault(ov, param, mode) {
  return typeof ov[bucketFor(param, mode)][param.cssVar] !== 'number';
}

/** Count of parameters currently off their default, across both modes. */
export function changedCount(ov) {
  return ['both', 'light', 'dark']
    .reduce((n, b) => n + Object.keys(ov[b] || {}).length, 0);
}

export function setValue(ov, param, mode, value) {
  const bucket = bucketFor(param, mode);
  const next = { both: { ...ov.both }, light: { ...ov.light }, dark: { ...ov.dark } };
  const clamped = Math.min(param.max, Math.max(param.min, Number(value)));
  if (Math.abs(clamped - defaultOf(param, mode)) < 1e-9) delete next[bucket][param.cssVar];
  else next[bucket][param.cssVar] = clamped;
  return next;
}

export function formatValue(param, v) {
  return v.toFixed(param.decimals) + (param.unit || '');
}

/** Apply to <html>. A parameter at its default REMOVES the inline property, so
 *  index.css stays the single source of truth for defaults — the same rule the
 *  font picker follows. */
export function applyDisplay(ov, mode) {
  const style = document.documentElement.style;
  DISPLAY_PARAMS.forEach(param => {
    const v = ov[bucketFor(param, mode)][param.cssVar];
    if (typeof v === 'number') style.setProperty(param.cssVar, v + (param.unit || ''));
    else style.removeProperty(param.cssVar);
  });
}
