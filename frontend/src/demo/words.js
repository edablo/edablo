// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/words.js -- T2645: the demo page's own words, all five languages (about 1 KB
// each), inside its first file. Fetched as a file apart they cost one more round
// trip before the first text, and the text is what a visitor on a phone waits for.
import en from '../i18n/locales/en/demo.json';
import pl from '../i18n/locales/pl/demo.json';
import de from '../i18n/locales/de/demo.json';
import es from '../i18n/locales/es/demo.json';
import it from '../i18n/locales/it/demo.json';

export const WORDS = { en: { demo: en }, pl: { demo: pl }, de: { demo: de }, es: { demo: es }, it: { demo: it } };
