// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/demoContext.js -- what the start page and an opened demo share (T2645).
import { createContext } from 'react';

// The language of the page: { lang, setLang }. Chosen by the visitor in the bar.
export const LangContext = createContext({ lang: 'en', setLang: () => {} });

// The website the demos belong to. On the beta preview the website itself is a
// preview, one address over. "Use this template" leads to its install section.
export const siteHref = (base) => (base === '/demo' ? '/' : '/site-preview/');
export const installHref = (base) => siteHref(base) + '#self-host';

// Where a language change leaves the open page for the next load.
export const PAGE_KEY = 'edablo-demo:page';
