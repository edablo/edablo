#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_lang_detect.cjs
 * Regression guard for UI-language RESOLUTION (T1596). Plain node, no framework.
 * Run: node frontend/scripts/test_lang_detect.cjs
 *
 * Extracts the REAL functions from src/i18n/core.js (storedLang,
 * detectBrowserLang, resolveLang) and drives them with a fake navigator +
 * storage, so the precedence below is checked against the shipping code:
 *
 *   the user's own choice  >  the browser's language  >  EN
 *
 * The middle term is the ticket: before T1596 there were only two, and the
 * public form -- the ONE surface a stranger opens -- fell straight to EN with
 * no way back, because the visitor is not signed in and never reaches the
 * language picker. The first term is the part that must not regress in the
 * other direction: someone who set the panel to English on a Polish laptop
 * keeps English.
 *
 * Also guards two things the generic locale gate (test_i18n_locales.cjs)
 * deliberately does NOT: that publicForm.* is translated in EVERY language (a
 * missing translation there falls back to EN, which is the bug this ticket is
 * about), and that the EN submit label still equals FormActionBar's
 * DEFAULT_SUBMIT_LABEL after the import was replaced by a key.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

let passed = 0, failed = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? passed++ : failed++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

// ── extract the real resolution code ─────────────────────────────────────────
const i18nSrc = fs.readFileSync(path.join(SRC, 'i18n/core.js'), 'utf8');
const from = i18nSrc.indexOf('export const SUPPORTED_LANGS');
const to   = i18nSrc.indexOf('// Lazy per-language');
if (from < 0 || to < 0 || to <= from) throw new Error('i18n/core.js: resolution block not found');
const code = i18nSrc.slice(from, to).replace(/^export /gm, '');

// readRaw and navigator arrive as parameters: the extracted block imports the
// first and reads the second off the global, and `typeof navigator` inside the
// function body resolves to the parameter exactly as it would to a global.
const factory = new Function('readRaw', 'navigator',
  code + NL + 'return { SUPPORTED_LANGS, DEFAULT_LANG, storedLang, detectBrowserLang, resolveLang };');

// stored === null models "this browser has never been told a language".
const build = (stored, nav) => factory(
  (_key, fallback = null) => (stored === null ? fallback : stored),
  nav);
const nav = (...tags) => ({ languages: tags, language: tags[0] });

console.log('=== nothing stored: the browser speaks ===');
eq('pl-PL first             -> pl', build(null, nav('pl-PL', 'en-US')).resolveLang(), 'pl');
eq('region stripped, upper  -> pl', build(null, nav('PL-pl')).resolveLang(), 'pl');
eq('bare de                 -> de', build(null, nav('de')).resolveLang(), 'de');
eq('second choice wins      -> de', build(null, nav('fi-FI', 'de-DE')).resolveLang(), 'de');
eq('a language we lack      -> en', build(null, nav('fi-FI')).resolveLang(), 'en');
eq('no languages list       -> es', build(null, { language: 'es-ES' }).resolveLang(), 'es');
eq('empty languages list    -> it', build(null, { languages: [], language: 'it' }).resolveLang(), 'it');
eq('no navigator at all     -> en', build(null, undefined).resolveLang(), 'en');
eq('garbage tags            -> en', build(null, { languages: [null, '', 42] }).resolveLang(), 'en');

console.log(NL + '=== a choice was made: the choice wins ===');
eq('chose en on a PL browser  -> en', build('en', nav('pl-PL')).resolveLang(), 'en');
eq('chose de on a PL browser  -> de', build('de', nav('pl-PL')).resolveLang(), 'de');
eq('chose pl on an EN browser -> pl', build('pl', nav('en-US')).resolveLang(), 'pl');
// A value we no longer ship is not a choice we can honour -- fall through.
eq('stored fr (dropped)       -> pl', build('fr', nav('pl-PL')).resolveLang(), 'pl');
eq('stored fr, browser fi     -> en', build('fr', nav('fi')).resolveLang(), 'en');

console.log(NL + '=== "chose English" and "chose nothing" stay apart ===');
eq('storedLang(): nothing stored', build(null, nav('pl')).storedLang(), null);
eq('storedLang(): en stored     ', build('en', nav('pl')).storedLang(), 'en');
eq('detectBrowserLang(): no match', build(null, nav('fi')).detectBrowserLang(), null);

console.log(NL + '=== every shipped language is reachable from a browser tag ===');
const { SUPPORTED_LANGS } = build(null, nav('en'));
for (const l of SUPPORTED_LANGS) {
  eq('detect ' + l.code + '-XX', build(null, nav(l.code + '-XX')).resolveLang(), l.code);
}

console.log(NL + '=== publicForm is translated everywhere, not EN-fallback ===');
const LOC = path.join(SRC, 'i18n', 'locales');
const read = (lng) => JSON.parse(fs.readFileSync(path.join(LOC, lng, 'common.json'), 'utf8'));
const en = read('en');
const enKeys = Object.keys(en.publicForm || {}).sort();
eq('EN defines publicForm keys', enKeys.length > 0, true);
for (const l of SUPPORTED_LANGS) {
  const d = read(l.code);
  eq(l.code + ': same publicForm keys', Object.keys(d.publicForm || {}).sort(), enKeys);
  const empty = enKeys.filter(k => !String((d.publicForm || {})[k] || '').trim());
  eq(l.code + ': no empty publicForm values', empty, []);
  eq(l.code + ': errors.public_form_save_failed',
     !!String((d.errors || {}).public_form_save_failed || '').trim(), true);
}
// Non-EN must not merely COPY the EN sentence -- that is the EN fallback wearing
// a translation's clothes, and it is what the visitor was getting before.
for (const l of SUPPORTED_LANGS.filter(x => x.code !== 'en')) {
  const d = read(l.code);
  const same = enKeys.filter(k => d.publicForm[k] === en.publicForm[k]);
  // "No" is legitimately identical in several of these languages, and "Password" is
  // the Italian word (T2733).
  const unexpected = same.filter(k => k !== 'no' && !(l.code === 'it' && k === 'passwordLabel'));
  eq(l.code + ': publicForm not copied from EN', unexpected, []);
}

console.log(NL + '=== the submit label kept its shared source ===');
// PublicFormBody stopped importing DEFAULT_SUBMIT_LABEL (a literal cannot be
// translated); this is the invariant that import used to enforce.
const barSrc = fs.readFileSync(path.join(SRC, 'components/FormActionBar.jsx'), 'utf8');
const m = barSrc.match(/DEFAULT_SUBMIT_LABEL\s*=\s*'([^']*)'/);
eq('DEFAULT_SUBMIT_LABEL found', !!m, true);
eq('en.publicForm.submitCreate === DEFAULT_SUBMIT_LABEL', en.publicForm.submitCreate, m && m[1]);

// The two public surfaces must not carry English literals again.
console.log(NL + '=== the public surfaces go through t() ===');
for (const f of ['pages/PublicFormPage.jsx', 'components/PublicFormBody.jsx']) {
  const s = fs.readFileSync(path.join(SRC, f), 'utf8');
  eq(f + ': uses useTranslation', /useTranslation\(/.test(s), true);
  eq(f + ': no DEFAULT_SUBMIT_LABEL import', /from ["'].\/FormActionBar["']/.test(s), false);
}

console.log(NL + 'RESULT: ' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
