// SPDX-License-Identifier: AGPL-3.0-or-later
// calendarLabels.js - shared calendar chrome labels for MiniCalendar (date picker)
// and the Calendar view. Single source so both surfaces stay consistent.
//
// Weekday column headers: fixed English, 2-letter, Monday-first. Deliberately NOT
// localized - a 2-letter abbreviation has no clean Intl.DateTimeFormat equivalent
// across locales, and the compact English form reads fine in every UI language.
// Month names: localized via Intl.DateTimeFormat (full month name follows UI lang).
// Both are calendar chrome (navigation/header), not field values, so this stays
// inside the E18 guard (UI language drives chrome text, never field-value formatting).

export const WEEKDAYS_SHORT = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'];

// monthIdx: 0 = January .. 11 = December. lang: active i18n language code (en/pl/de/es/it).
export function monthName(lang, monthIdx) {
  return new Intl.DateTimeFormat(lang || 'en', { month: 'long' })
    .format(new Date(2021, monthIdx, 1));
}
