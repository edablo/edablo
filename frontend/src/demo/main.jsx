// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/main.jsx -- T2601: the entry of the public demo page (demo.html).
//
// Its own entry, not a route of the panel: App.jsx brings the sign-in page, the
// session check, error reporting to our server and the update checks, and a
// page open to everyone has no use for any of them.
//
// ⚠ closedNetwork MUST stay the first import: it shuts the browser's ways out
// before any other module of this page can use them.
import './closedNetwork';
import { StrictMode, startTransition } from 'react';
import { createRoot } from 'react-dom/client';
import '../index.css';
import '../state/pointerModality';
import { initI18n } from '../i18n/core';
import { readRaw, writeRaw } from '../utils/storage';
import DemoApp from './DemoApp';
import { demoBase, pickLang } from './demoData';
import { loadRun, loadRunOnFirstSign } from './loadRun';
import { WORDS } from './words';
import { setClosedWords } from '../api/previewData';

const base = demoBase();
const lang = pickLang();
setClosedWords(WORDS[lang].demo);

// A visitor has never chosen a theme here: follow the device, light or dark.
if (!readRaw('edablo_theme')) writeRaw('edablo_theme', 'system');

// T2645: only the page's own words first; the panel's texts come with the widgets.
initI18n({ lng: lang, ns: ['demo'], resources: WORDS })
  .catch(() => {})
  .then(() => {
    try { document.documentElement.lang = lang; } catch { /* no DOM */ }
    // T2647: as a transition, so the browser gets a turn while the page is being built.
    startTransition(() => createRoot(document.getElementById('root')).render(
      <StrictMode><DemoApp base={base} lang={lang} /></StrictMode>,
    ));
  });

// An address that names a demo needs the widgets at once, in parallel with the texts.
if (window.location.pathname.slice(base.length).replace(/\//g, '')) loadRun().catch(() => {});
else loadRunOnFirstSign();
