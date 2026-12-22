// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/numberLocale.js -- T2505: the number format a NEW widget starts with.
//
// The interface language never drives how a value is shown (the guard in i18n/index.js):
// it only picks the first value of a setting, once, when a widget, a badge or a result is
// added. The setting is stored with the widget, looks the same for everybody and can be
// changed there. null = nothing is stored and the widget keeps its built-in format (space,
// comma), which is right for Polish and is what every widget saved before this has.
//
// i18n keeps <html lang> on the active language, so this stays a leaf without imports.
const START = { en: 'comma_period', de: 'period_comma', es: 'period_comma', it: 'period_comma' };

export function startSeparator(lang = typeof document === 'undefined' ? '' : document.documentElement.lang) {
  return START[String(lang || '').slice(0, 2)] ?? null;
}

/** {key: separator} to spread into a new setting; {} when there is nothing to store. */
export function startNumberFormat(key, lang) {
  const s = startSeparator(lang);
  return s ? { [key]: s } : {};
}

/** The same for a result of the calculator, whose list uses the names of the database. */
export function startResultFormat(lang) {
  const s = startSeparator(lang);
  return s ? { separator: s.toUpperCase() } : {};
}
