// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/DemoApp.jsx -- T2601: the public demo page.
//
//   <base>/            the start page: one tile per demo that is ready
//   <base>/<demo id>   one demo (DemoRun.jsx): its pages, drawn by the REAL page
//                      widgets on sample data that lives in this browser tab
//
// NOT the panel: no sign-in, no session, no server behind it. The person the
// widgets see is made up (StaticAuthProvider), the data comes from static files
// (demoData.js), every change stays in the memory of this tab
// (api/previewWrites.js) and nothing is sent anywhere (closedNetwork.js).
// The bar on top says so in the language of the page.
//
// T2645: this file and what it imports are the FIRST load of the page. Do not
// import a widget or a panel component here; scripts/test_demo_first_load.cjs
// counts what the first load reaches.
import { lazy, Suspense, useContext, useEffect, useMemo, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Play } from 'lucide-react';
import { ThemeProvider } from '../context/ThemeContext';
import i18next from '../i18n/core';
import { writeSessionJSON } from '../utils/storage';
import { loadDemoAhead, LANGS, loadDemoList, rememberLang } from './demoData';
import { LangContext, PAGE_KEY, siteHref } from './demoContext';
import { DemoBar, Waiting } from './DemoBar';
import DemoDrawing from './drawings';
import { loadRun } from './loadRun';
import './films';            // the player of a[data-film]; a copy of docs_site/films.js (site/build.py)
import './films.css';

function DemoStart({ base }) {
  const { t } = useTranslation('demo');
  const { lang } = useContext(LangContext);
  const [list, setList] = useState(null);       // null = loading, false = failed
  useEffect(() => {
    let live = true;
    loadDemoList(base).then(d => { if (live) setList(d); }, () => { if (live) setList(false); });
    return () => { live = false; };
  }, [base]);
  const tr = (v) => (v && typeof v === 'object' ? (v[lang] || v.en || '') : (v || ''));
  return (
    <div className="flex min-h-dvh flex-col bg-canvas text-fg" data-demo-start="1">
      <DemoBar base={base} inDemo={false} />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8">
        <a href={siteHref(base)} data-demo-site="1" className="mb-5 inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-medium text-accent-strong hover:border-accent">
          <ArrowLeft size={16} /> {t('start.site')}
        </a>
        <h1 className="text-xl font-semibold text-fg">{t('start.title')}</h1>
        <p className="mt-2 max-w-2xl text-sm font-medium text-fg" data-demo-live-note="1">{t('start.note')}</p>
        <p className="mt-1 max-w-2xl text-sm text-fg-2">{t('start.lead')}</p>
        {list === null && <Waiting />}
        {list === false && <Waiting failed />}
        {list && (
          <ul className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {/* The whole tile leads to the demo: its button is stretched over it. The film lies above
                that: a second button of the same height, only outlined, so that one sees two choices and
                nobody takes the film for the demo (T2746). No room for both: one under the other. */}
            {(list.demos || []).map(d => (
              <li key={d.id} data-demo-tile={d.id}
                className="relative flex flex-col gap-2 rounded-xl border border-line bg-surface p-5 hover:border-accent">
                <span className="flex items-center gap-3">
                  <DemoDrawing name={d.drawing} />
                  <span className="text-sm font-semibold text-fg">{tr(d.label)}</span>
                </span>
                <span className="flex-1 text-xs text-fg-2">{tr(d.description)}</span>
                <span className="text-2xs text-fg-faint">{t('start.contains', { pages: d.pages, tables: d.tables })}</span>
                <span className="mt-1 flex flex-wrap gap-2">
                  <Link to={`/${d.id}`} data-demo-try={d.id} data-tap="1" aria-label={`${t('start.try')}: ${tr(d.label)}`}
                    className={`${d.film ? 'flex-auto px-3' : 'px-4'} inline-flex min-h-10 items-center justify-center whitespace-nowrap rounded-lg bg-accent py-2 text-sm font-semibold text-accent-fg after:absolute after:inset-0 after:rounded-xl`}>
                    {t('start.try')}
                  </Link>
                  {d.film && (
                    <a href={`https://www.youtube.com/watch?v=${d.film.youtube}`} target="_blank" rel="noopener" title={d.film.title}
                      data-film={d.film.youtube} data-watch={t('start.filmYouTube')} data-close={t('start.filmClose')}
                      data-try={t('start.filmTry')} data-try-href={`${base}/${d.id}`} data-tap="1"
                      aria-label={`${t('start.film', { length: d.film.length })}: ${tr(d.label)}`}
                      className="relative z-10 inline-flex min-h-10 flex-auto items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-surface px-2 py-2 text-xs font-medium text-fg hover:border-accent">
                      <Play size={14} /> {t('start.film', { length: d.film.length })}
                    </a>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}

// The program of an opened demo is on its way (or lost): the same screen as while
// the demo's data is loading.
function RunWaiting({ base, failed = false }) {
  return <div className="flex min-h-dvh flex-col bg-canvas text-fg"><DemoBar base={base} inDemo /><Waiting failed={failed} /></div>;
}
const LazyRun = lazy(() => loadRun().catch(() => ({ default: ({ base }) => <RunWaiting base={base} failed /> })));
function OpenedDemo({ base }) {
  const { demoId } = useParams();
  const { lang } = useContext(LangContext);
  useState(() => { loadDemoAhead(demoId, lang, base); });      // once, with the first drawing
  return <Suspense fallback={<RunWaiting base={base} />}><LazyRun base={base} /></Suspense>;
}

export default function DemoApp({ base, lang: first }) {
  const [lang, setLangState] = useState(first);
  const langValue = useMemo(() => ({
    lang,
    setLang: (l) => {
      if (!LANGS.includes(l)) return;
      rememberLang(l);
      // Inside a demo the widgets hold what they read (fields, rows, labels) in
      // their own caches, in the old language. A clean start of the page is the
      // only swap that leaves none of it behind; demo and page are kept.
      if (window.__demoOpen) {
        try {
          writeSessionJSON(PAGE_KEY, window.__demoOpen);
          const u = new URL(window.location.href); u.searchParams.delete('lang');
          window.location.replace(u.toString());
          return;
        } catch { /* no storage: go on with the soft change */ }
      }
      try {
        document.documentElement.lang = l;
        // an address that names a language must not bring the old one back on reload
        const u = new URL(window.location.href);
        if (u.searchParams.has('lang')) { u.searchParams.set('lang', l); window.history.replaceState(window.history.state, '', u); }
      } catch { /* no DOM */ }
      i18next.changeLanguage(l).catch(() => {}).then(() => setLangState(l));
    },
  }), [lang]);
  return (
    <LangContext.Provider value={langValue}>
    <ThemeProvider>
      <BrowserRouter basename={base}>
        <Routes>
          <Route path="/" element={<DemoStart base={base} />} />
          <Route path="/:demoId/*" element={<OpenedDemo base={base} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ThemeProvider>
    </LangContext.Provider>
  );
}
