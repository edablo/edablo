// SPDX-License-Identifier: AGPL-3.0-or-later
// i18n/index.js -- the panel's door to i18n: importing it starts the load of all the
// panel's texts. The work is in ./core.js; a page that wants fewer texts first (the
// public demo page, T2645) calls core's initI18n() itself before this file is reached.
import i18next, { initI18n } from './core';

export * from './core';
export const i18nReady = initI18n();
export default i18next;
