// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/demoData.js -- T2601: where the public demo page gets its data.
//
// FINISHED STATIC FILES, written by backend/demo_site.py (nightly on the public
// site, on request on the beta preview):
//   <base>/data/index.json          the list of demos that are ready
//   <base>/data/<id>.<lang>.json    one demo: tables, sample rows, pages
// No session, no database, no API. <base> is the first part of the address
// (/demo on the website, /demo-preview on beta), so one build serves both.
//
// DATES STAY CURRENT WITHOUT THE JOB. A file carries the day it was built. If
// the job has not run, the page moves every date forward itself: by whole days
// for templates whose rows are plain offsets from "today", by whole weeks for
// one whose story depends on weekdays (`dateShift: "weeks"` in the file).
import { readSessionRaw, writeSessionRaw, listKeys, removeKey, listSessionKeys, removeSessionKey } from '../utils/storage';

export const LANGS = ['en', 'pl', 'de', 'es', 'it'];

export function demoBase(pathname = window.location.pathname) {
  const first = pathname.split('/').filter(Boolean)[0] || 'demo';
  return `/${first}`;
}

const LANG_KEY = 'edablo-demo:lang';

/** The language the visitor picked on this page, or null. Kept for the tab's
 *  visit (session storage), so it holds while moving between demos. */
export function chosenLang() {
  const v = readSessionRaw(LANG_KEY, null);
  return LANGS.includes(v) ? v : null;
}
export function rememberLang(lang) {
  if (LANGS.includes(lang)) writeSessionRaw(LANG_KEY, lang);
}

/** ?lang= wins, then the visitor's own choice, then the browser's language,
 *  then English (also when the browser speaks none of the five). */
export function pickLang(search = window.location.search, nav = typeof navigator !== 'undefined' ? navigator : null, chosen = undefined) {
  if (chosen === undefined) chosen = chosenLang();
  const asked = new URLSearchParams(search).get('lang');
  if (LANGS.includes(asked)) return asked;
  if (LANGS.includes(chosen)) return chosen;
  for (const tag of (nav && (nav.languages?.length ? nav.languages : [nav.language])) || []) {
    const base = String(tag || '').toLowerCase().split('-')[0];
    if (LANGS.includes(base)) return base;
  }
  return 'en';
}

// A sample table's number inside a storage key: nine digits from PREVIEW_ID_FLOOR
// (api/previewData.js) up, not part of a longer number.
const SAMPLE_TABLE = /(^|\D)9\d{8}(\D|$)/;

/** T2625: drop what the panel stored under a sample table's number (locked
 *  columns, totals, widths, sorting, a half-filled form). The demos share those
 *  numbers, so it would be applied to another demo's table. Everything else at
 *  this address -- the theme, the panel's own tables -- stays. */
export function forgetDemoSettings() {
  listKeys('').filter(k => SAMPLE_TABLE.test(k)).forEach(removeKey);
  listSessionKeys('').filter(k => SAMPLE_TABLE.test(k)).forEach(removeSessionKey);
}

const _isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const _utc = (iso) => Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10)));

/** How many days to move the sample dates: 0 when the file is from today. */
export function staleDays(builtOn, mode = 'days', today = _isoDay(new Date())) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(builtOn || ''))) return 0;
  const days = Math.round((_utc(today) - _utc(builtOn)) / 86400000);
  if (days <= 0) return 0;
  return mode === 'weeks' ? Math.floor(days / 7) * 7 : days;
}

const _shift = (value, days) => {
  const s = String(value);
  if (!/^\d{4}-\d{2}-\d{2}/.test(s)) return value;
  return new Date(_utc(s) + days * 86400000).toISOString().slice(0, 10) + s.slice(10);
};

/** The payload with every date field moved by `days` (a new object). */
export function shiftDates(payload, days) {
  if (!days) return payload;
  const tables = (payload.tables || []).map(t => {
    const dated = (t.fields || []).filter(f => /^Date/.test(f.uidt || '')).map(f => f.title);
    if (!dated.length) return t;
    return { ...t, rows: (t.rows || []).map(r => { const o = { ...r }; for (const k of dated) if (o[k]) o[k] = _shift(o[k], days); return o; }) };
  });
  return { ...payload, tables };
}

async function getJson(url) {
  const res = await fetch(url, { cache: 'no-cache' });
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

export const loadDemoList = (base = demoBase()) => getJson(`${base}/data/index.json`);

// T2647: the sample file is asked for together with the program that draws it, not after
// it has arrived. Used once: a second opening of the same demo reads the file again.
let ahead = null;
export function loadDemoAhead(id, lang, base = demoBase()) {
  const key = `${base}/${id}.${lang}`;
  if (ahead?.key === key) return;
  ahead = { key, file: readDemo(id, lang, base) };
  ahead.file.catch(() => {});      // loadDemo reports it
}

export function loadDemo(id, lang, base = demoBase()) {
  const mine = ahead?.key === `${base}/${id}.${lang}` ? ahead.file : null;
  ahead = null;
  return mine || readDemo(id, lang, base);
}

async function readDemo(id, lang, base) {
  if (!/^[a-z0-9_-]{1,64}$/.test(String(id))) throw new Error('unknown demo');
  const data = await getJson(`${base}/data/${id}.${lang}.json`);
  const days = staleDays(data.builtOn, data.dateShift);
  return { ...shiftDates(data, days), today: _shift(data.builtOn, days) };      // the day its formulas count from (T2663)
}
