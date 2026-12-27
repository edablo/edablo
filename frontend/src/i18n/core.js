// SPDX-License-Identifier: AGPL-3.0-or-later
// i18n/index.js — interface internationalisation (T34).
//
// Library, not a hand-rolled t(): i18next + react-i18next. Reason = plurals.
// Polish has 3 integer plural forms, German its own rules, and the UI is full of
// "{N} rows" / "{N} selected" strings. i18next selects the right form via
// Intl.PluralRules (CLDR) out of the box. Interpolation, EN fallback chain, and
// per-namespace lazy loading come for free.
//
// Translation surfaces (the "what to translate" split lives in docs/archive/PROMPT_T34_i18n.md):
//   - END-USER + BUILDER-TENANT chrome  -> translated (these keys).
//   - Product-build infra (Deploy/Publish, Backlog) -> stays EN forever (NOT keyed).
//   - User content (table/field/option titles, values, widget titles) -> never touched.
//
// ── i18n GUARD (E18) ────────────────────────────────────────────────────────
// UI language drives ONLY system TEXT + plural SELECTION. It must NEVER drive how
// field VALUES (numbers/dates) are formatted — that is a separate axis, a per-field
// property backed by native Baserow. We therefore register NO interpolation
// formatter, so i18next never applies locale-aware number/date formatting to
// interpolated values ({{count}} is inserted verbatim). Plural selection uses
// Intl.PluralRules, which is category selection, not value formatting.

import i18next from 'i18next';
import { initReactI18next } from 'react-i18next';
import resourcesToBackend from 'i18next-resources-to-backend';
import { readRaw, writeRaw } from '../utils/storage';

// Autonyms: each language is shown in its own language (picker convention) — these
// labels are intentionally NOT translated.
export const SUPPORTED_LANGS = [
  { code: 'en', label: 'English' },
  { code: 'pl', label: 'Polski' },
  { code: 'de', label: 'Deutsch' },
  { code: 'es', label: 'Español' },
  { code: 'it', label: 'Italiano' },
];

export const LANG_KEY = 'edablo:lang';
export const DEFAULT_LANG = 'en';
const CODES = SUPPORTED_LANGS.map(l => l.code);

/**
 * The language the user PICKED, or null if they never picked one.
 *
 * The distinction is the whole point (T1596): `readRaw(LANG_KEY, DEFAULT_LANG)`
 * used to fold "chose English" and "chose nothing" into the same 'en', which is
 * exactly the pair that has to stay apart -- a stored 'en' is a decision and
 * beats the browser forever, an absent key is not a decision and lets the
 * browser speak. A value we no longer support counts as no choice.
 */
export function storedLang() {
  const v = readRaw(LANG_KEY, null);
  return CODES.includes(v) ? v : null;
}

/**
 * The browser's preferred language, narrowed to what we actually ship (null if
 * none of its tags matches). `navigator.languages` is the ordered preference
 * list, so a visitor whose first choice we lack still gets their second before
 * falling through to EN; `navigator.language` is the single-tag fallback for
 * browsers without the list. Region is dropped ('pl-PL' -> 'pl') because
 * locales/ holds base codes only -- the same reason init() runs load:
 * 'currentOnly'.
 */
export function detectBrowserLang() {
  try {
    const tags = (typeof navigator !== 'undefined' && navigator)
      ? (navigator.languages?.length ? navigator.languages : [navigator.language])
      : [];
    for (const tag of tags) {
      if (!tag) continue;
      const base = String(tag).toLowerCase().split('-')[0];
      if (CODES.includes(base)) return base;
    }
  } catch { /* no-navigator guard (SSR, thumbnail capture) */ }
  return null;
}

/**
 * The language to render in. Their own choice if they ever made one, otherwise
 * the browser's, otherwise EN.
 *
 * T1596: the case this exists for is the PUBLIC FORM -- the one surface a
 * stranger opens. They are not signed in, they have nothing in storage, and
 * they will never reach the panel's language picker, so `DEFAULT_LANG` was not
 * a fallback for them but a verdict: English, always, however many translations
 * we ship. Detection changes only that branch. A stored choice still wins, and
 * that is not a nicety -- a Pole who set the panel to English on a Polish
 * laptop must not have it taken back on the next reload.
 */
export function resolveLang() {
  return storedLang() || detectBrowserLang() || DEFAULT_LANG;
}

// Lazy per-language, per-namespace loading via dynamic import. Each
// locales/<lng>/<ns>.json becomes its own chunk (kept OUT of the main bundle,
// consistent with the manualChunks strategy in vite.config.js).
const backend = resourcesToBackend(
  (lng, ns) => import(`./locales/${lng}/${ns}.json`)
);

// The panel's text files, all of them before its first screen.
export const PANEL_NS = ['common', 'table', 'settings', 'wcp', 'assistant'];

// init() preloads every namespace in `ns` for both the active language and the
// fallback (EN) before the returned promise resolves. main.jsx awaits this so the
// first paint already has translations (no flash of raw keys).
// ONE init per page, the first caller decides: the panel through ./index.js (all of
// PANEL_NS), the public demo page with its own words only (T2645, demo/main.jsx),
// which it hands over as `resources` -- those are not fetched, the rest still is.
let _ready = null;
export function initI18n({ lng = resolveLang(), ns = PANEL_NS, resources } = {}) {
  if (!_ready) {
    _ready = i18next
      .use(backend)
      .use(initReactI18next)
      .init({
        lng,
        ...(resources ? { resources, partialBundledLanguages: true } : {}),
        fallbackLng: DEFAULT_LANG,
        supportedLngs: CODES,
        load: 'currentOnly',                 // only base codes exist; never split en-US -> en
        ns: [...ns],                         // a copy: loadNamespaces() adds to it
        defaultNS: 'common',
        interpolation: { escapeValue: false }, // React already escapes; no double-escape
        returnNull: false,
        returnEmptyString: false,            // empty value -> fall through to EN
        react: { useSuspense: false },       // we gate the initial render on the promise instead
      });
  }
  return _ready;
}

/** The language the panel is shown in right now (T2559: sent with requests that
 *  make the server write a mail -- it stores nobody's language itself). */
export function uiLang() {
  return i18next.language || resolveLang();
}

/** Change UI language: persist, update <html lang>, swap i18next resources. */
export async function setLanguage(code) {
  const next = CODES.includes(code) ? code : DEFAULT_LANG;
  writeRaw(LANG_KEY, next);
  try { document.documentElement.lang = next; } catch { /* SSR/no-DOM guard */ }
  await i18next.changeLanguage(next);
}

// Reflect the ACTIVE language on <html> immediately (a11y / native form widgets)
// -- the resolved one, not the stored one, or a detected language would leave
// <html lang="en"> lying to a screen reader on the public form.
try { document.documentElement.lang = resolveLang(); } catch { /* no-DOM guard */ }

export default i18next;
