// SPDX-License-Identifier: AGPL-3.0-or-later
// calendarLabels.js - shared calendar chrome labels for MiniCalendar (date picker)
// and the Calendar view. Single source so both surfaces stay consistent.
//
// Weekday column headers: 2-letter, Monday-first, in the language of the interface
// (T2601: they were fixed English; a Polish calendar read "Mo Tu We"). Written out
// per language, because Intl has no 2-letter weekday form and cutting its short
// form gives wrong ones ("Po" for poniedzialek, where a Polish calendar prints "Pn").
// Month names: localized via Intl.DateTimeFormat (full month name follows UI lang).
// Both are calendar chrome (navigation/header), not field values, so this stays
// inside the E18 guard (UI language drives chrome text, never field-value formatting).

const WEEKDAYS = {
  en: ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'],
  pl: ['Pn', 'Wt', 'Śr', 'Cz', 'Pt', 'So', 'Nd'],
  de: ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'],
  es: ['Lu', 'Ma', 'Mi', 'Ju', 'Vi', 'Sá', 'Do'],
  it: ['Lu', 'Ma', 'Me', 'Gi', 'Ve', 'Sa', 'Do'],
};
export const WEEKDAYS_SHORT = WEEKDAYS.en;

// lang: active i18n language code; an unknown one reads English.
export function weekdaysShort(lang) {
  return WEEKDAYS[String(lang || 'en').toLowerCase().split('-')[0]] || WEEKDAYS.en;
}

// monthIdx: 0 = January .. 11 = December. lang: active i18n language code (en/pl/de/es/it).
export function monthName(lang, monthIdx) {
  return new Intl.DateTimeFormat(lang || 'en', { month: 'long' })
    .format(new Date(2021, monthIdx, 1));
}
