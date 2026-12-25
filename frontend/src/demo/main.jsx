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
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '../index.css';
import '../state/pointerModality';
import i18next, { i18nReady } from '../i18n';
import { readRaw, writeRaw } from '../utils/storage';
import DemoApp from './DemoApp';
import { demoBase, pickLang } from './demoData';

const base = demoBase();
const lang = pickLang();

// A visitor has never chosen a theme here: follow the device, light or dark.
if (!readRaw('edablo_theme')) writeRaw('edablo_theme', 'system');

i18nReady
  .then(() => i18next.changeLanguage(lang))
  .then(() => i18next.loadNamespaces(['demo']))
  .catch(() => {})
  .then(() => {
    try { document.documentElement.lang = lang; } catch { /* no DOM */ }
    createRoot(document.getElementById('root')).render(
      <StrictMode><DemoApp base={base} lang={lang} /></StrictMode>,
    );
  });
