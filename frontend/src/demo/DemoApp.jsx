// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/DemoApp.jsx -- T2601: the public demo page.
//
//   <base>/            the start page: one tile per demo that is ready
//   <base>/<demo id>   one demo: its pages, drawn by the REAL page widgets on
//                      sample data that lives in this browser tab
//
// NOT the panel: no sign-in, no session, no server behind it. The person the
// widgets see is made up (StaticAuthProvider), the data comes from static files
// (demoData.js), every change stays in the memory of this tab
// (api/previewWrites.js) and nothing is sent anywhere (closedNetwork.js).
// The bar on top says so in the language of the page.
import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Loader2, Moon, Sun } from 'lucide-react';
import { ThemeProvider, useTheme } from '../context/ThemeContext';
import { StaticAuthProvider } from '../context/AuthContext';
import { PreviewProvider } from '../context/PreviewContext';
import { DraftProvider } from '../context/DraftContext';
import { DbHealthProvider } from '../context/DbHealthContext';
import ProposalPagePreview from '../components/ProposalPagePreview';
import WidgetErrorBoundary from '../components/WidgetErrorBoundary';
import SvgIcon from '../components/IconPicker/SvgIcon';
import { setPreviewData, clearPreviewData, onPreviewWrite } from '../api/previewData';
import { broadcastLocalChange } from '../hooks/usePageSSE';
import i18next from '../i18n';
import { readSessionJSON, writeSessionJSON, removeSessionKey } from '../utils/storage';
import { LANGS, loadDemoList, loadDemo, rememberLang } from './demoData';
import DemoDrawing from './drawings';

const person = (me, tenantName) => ({
  name: me?.name || 'Alex Morgan', email: me?.email || 'alex.morgan@demo.example',
  role: 'owner', roles: ['owner'], real_role: 'owner', real_roles: ['owner'], view_as: [],
  initials: String(me?.name || 'Alex Morgan').split(' ').map(p => p[0]).join('').slice(0, 2).toUpperCase(),
  env: 'live', tenant_id: 'demo', tenant_name: tenantName || 'Demo',
  designer: false, developer: false, is_dev_tenant: false, interface_namespaced: true,
  roles_config: { config: {}, active: [] }, previews_off: [],
});

// Where "Use this template" leads: the install section of the website. On the
// beta preview the website itself is a preview, one address over.
const installHref = (base) => (base === '/demo' ? '/#self-host' : '/site-preview/#self-host');

const PAGE_KEY = 'edablo-demo:page';
// The page a language change left open: { id, page }, read once.
function takeOpenPage(demoId) {
  const v = readSessionJSON(PAGE_KEY, null); removeSessionKey(PAGE_KEY);
  return v && v.id === demoId && Number.isInteger(v.page) ? v.page : 0;
}

// The language of the page: { lang, setLang }. Chosen by the visitor in the bar.
const LangContext = createContext({ lang: 'en', setLang: () => {} });

// EN PL DE ES IT, always visible. A change of language loads the demo's data in
// that language, which starts it anew -- so a visitor who has changed something
// is told first and decides (the maintainer, 2026-12-25).
function LangSwitch({ dirty }) {
  const { t } = useTranslation('demo');
  const { lang, setLang } = useContext(LangContext);
  const [ask, setAsk] = useState(null);
  const pick = (l) => { if (l === lang) return; if (dirty) setAsk(l); else setLang(l); };
  return (
    <div className="flex flex-col items-end gap-1 sm:order-3" data-demo-lang={lang}>
      <div role="group" aria-label={t('bar.language')} className="flex overflow-hidden rounded-lg border border-line">
        {LANGS.map(l => (
          <button key={l} type="button" onClick={() => pick(l)} aria-pressed={l === lang} data-demo-lang-pick={l}
            className={'px-1.5 py-1 text-2xs font-medium uppercase ' + (l === lang ? 'bg-accent text-accent-fg' : 'text-fg-2 hover:text-fg')}>
            {l}
          </button>
        ))}
      </div>
      {ask && (
        <div role="alert" data-demo-lang-ask={ask} className="flex max-w-xs flex-col items-end gap-1 text-right text-2xs text-fg-2">
          <span>{t('bar.langRestart')}</span>
          <span className="flex gap-2">
            <button type="button" data-demo-lang-keep="1" onClick={() => setAsk(null)} className="rounded-lg border border-line px-2 py-0.5 text-fg-2 hover:border-accent">{t('bar.langKeep')}</button>
            <button type="button" data-demo-lang-go="1" onClick={() => { const l = ask; setAsk(null); setLang(l); }} className="rounded-lg bg-accent px-2 py-0.5 font-medium text-accent-fg">{t('bar.langGo')}</button>
          </span>
        </div>
      )}
    </div>
  );
}

function ThemeButton() {
  const { t } = useTranslation('demo');
  const { theme, setTheme } = useTheme();
  const dark = theme === 'dark';
  return (
    <button type="button" onClick={() => setTheme(dark ? 'light' : 'dark')} data-demo-theme={theme}
      aria-label={t(dark ? 'bar.light' : 'bar.dark')} title={t(dark ? 'bar.light' : 'bar.dark')}
      className="rounded-lg border border-line p-1.5 text-fg-2 hover:border-accent sm:order-4">
      {dark ? <Sun size={14} /> : <Moon size={14} />}
    </button>
  );
}

// Phone: one row of buttons that never wraps (the way back is its arrow alone),
// and below it the note with the language switch. Desktop: one row.
function DemoBar({ base, inDemo, dirty }) {
  const { t } = useTranslation('demo');
  return (
    <header data-demo-bar="1" className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-surface px-3 py-2 sm:flex-nowrap">
      <Link to="/" className="text-sm font-semibold text-fg" data-demo-home="1">edablo</Link>
      <div className="order-last flex w-full items-start gap-3 sm:contents">
        <p className="min-w-0 flex-1 text-xs text-fg-2" data-demo-note="1">{t('bar.note')}</p>
        <LangSwitch dirty={!!dirty} />
      </div>
      <span className="flex-1 sm:hidden" />
      {inDemo && (
        <Link to="/" data-demo-back="1" aria-label={t('bar.all')} className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-line px-2.5 py-1 text-xs text-fg-2 hover:border-accent sm:order-2">
          <ArrowLeft size={14} /> <span className="hidden sm:inline">{t('bar.all')}</span>
        </Link>
      )}
      {inDemo && (
        <a href={installHref(base)} data-demo-use="1" className="shrink-0 whitespace-nowrap rounded-lg bg-accent px-3 py-1 text-xs font-medium text-accent-fg sm:order-2">
          {t('bar.use')}
        </a>
      )}
      <ThemeButton />
    </header>
  );
}

function Waiting({ failed }) {
  const { t } = useTranslation('demo');
  if (failed) return <p className="p-8 text-center text-sm text-danger" data-demo-failed="1">{t('loadFailed')}</p>;
  return <div className="flex items-center justify-center gap-2 p-8 text-xs text-fg-faint"><Loader2 size={14} className="animate-spin" /> {t('loading')}</div>;
}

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
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <h1 className="text-xl font-semibold text-fg">{t('start.title')}</h1>
        <p className="mt-2 max-w-2xl text-sm text-fg-2">{t('start.lead')}</p>
        <p className="mt-1 max-w-2xl text-sm text-fg-2">{t('start.note')}</p>
        {list === null && <Waiting />}
        {list === false && <Waiting failed />}
        {list && (
          <ul className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(list.demos || []).map(d => (
              <li key={d.id}>
                <Link to={`/${d.id}`} data-demo-tile={d.id}
                  className="flex h-full flex-col gap-2 rounded-xl border border-line bg-surface p-5 hover:border-accent">
                  <span className="flex items-center gap-3">
                    <DemoDrawing name={d.drawing} />
                    <span className="text-sm font-semibold text-fg">{tr(d.label)}</span>
                  </span>
                  <span className="flex-1 text-xs text-fg-2">{tr(d.description)}</span>
                  <span className="text-2xs text-fg-faint">{t('start.contains', { pages: d.pages, tables: d.tables })}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}

function DemoRun({ base }) {
  const { demoId } = useParams();
  const { lang } = useContext(LangContext);
  const [data, setData] = useState(null);       // null = loading, false = failed
  const [page, setPage] = useState(() => takeOpenPage(demoId));
  const [dirty, setDirty] = useState(false);    // the visitor has changed something
  const shown = useRef(null);

  useEffect(() => {
    let live = true;
    // Another demo starts on its first page; another LANGUAGE keeps the page.
    if (shown.current !== demoId) { if (shown.current !== null) setPage(0); shown.current = demoId; }
    setData(null); setDirty(false);
    // The sample rows are registered BEFORE the first widget mounts and are the
    // only thing any read is answered from. Writable: a change stays in them.
    loadDemo(demoId, lang, base).then(d => { if (!live) return; setPreviewData(d, { writable: true }); setData(d); },
      () => { if (live) setData(false); });
    const off = onPreviewWrite(ids => { setDirty(true); ids.forEach(broadcastLocalChange); });
    return () => { live = false; off(); clearPreviewData(); };
  }, [demoId, lang, base]);

  useEffect(() => { window.__demoOpen = { id: demoId, page }; return () => { window.__demoOpen = null; }; }, [demoId, page]);

  const me = useMemo(() => person(data && data.me, data && data.label), [data]);
  if (!data) {
    return <div className="flex min-h-dvh flex-col bg-canvas text-fg"><DemoBar base={base} inDemo dirty={dirty} /><Waiting failed={data === false} /></div>;
  }
  const pages = data.pages || [];
  const current = pages[Math.min(page, pages.length - 1)];
  const tab = (p, i, wide) => (
    <button key={i} type="button" onClick={() => setPage(i)} aria-current={i === page ? 'page' : undefined} data-demo-page={i}
      className={(wide ? 'flex w-full items-center gap-2 rounded-lg border-l-2 px-2.5 py-1.5 text-left text-sm '
        : 'flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-xs ')
        + (i === page ? 'border-accent text-accent-strong font-medium' : 'border-transparent text-fg-2 hover:text-fg')}>
      {p.icon && <SvgIcon id={p.icon} size={14} />} {p.label}
    </button>
  );
  return (
    <StaticAuthProvider user={me}>
      <div className="flex h-dvh flex-col bg-canvas text-fg" data-demo-run={data.id}>
        <DemoBar base={base} inDemo dirty={dirty} />
        <div className="flex min-h-0 flex-1">
          <nav className="hidden w-52 shrink-0 flex-col gap-0.5 overflow-auto border-r border-line bg-surface p-2 md:flex" data-demo-nav="side">
            <p className="px-2.5 pb-2 pt-1 text-xs font-semibold text-fg">{data.label}</p>
            {pages.map((p, i) => tab(p, i, true))}
          </nav>
          <div className="flex min-w-0 flex-1 flex-col">
            <nav className="flex overflow-x-auto border-b border-line bg-surface md:hidden" data-demo-nav="top">
              {pages.map((p, i) => tab(p, i, false))}
            </nav>
            <main className="min-h-0 flex-1 overflow-auto" data-demo-canvas="1">
              {current && (
                <WidgetErrorBoundary key={`${data.id}:${page}`} variant="panel" widgetType="demo_page" widgetId={`${data.id}:${page}`}>
                  <ProposalPagePreview key={`${data.id}:${page}`} pageId={current.pageConfig.pageId} config={current.pageConfig} />
                </WidgetErrorBoundary>
              )}
            </main>
          </div>
        </div>
      </div>
    </StaticAuthProvider>
  );
}

export default function DemoApp({ base, lang: first }) {
  const start = useMemo(() => person(null, 'Demo'), []);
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
      <DbHealthProvider>
        <StaticAuthProvider user={start}>
          <DraftProvider>
            <PreviewProvider>
              <BrowserRouter basename={base}>
                <Routes>
                  <Route path="/" element={<DemoStart base={base} />} />
                  <Route path="/:demoId" element={<DemoRun base={base} />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </BrowserRouter>
            </PreviewProvider>
          </DraftProvider>
        </StaticAuthProvider>
      </DbHealthProvider>
    </ThemeProvider>
    </LangContext.Provider>
  );
}
