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
import { ArrowLeft, ChevronsLeft, ChevronsRight, Loader2, Menu, Moon, Sun, X } from 'lucide-react';
import { ThemeProvider, useTheme } from '../context/ThemeContext';
import { StaticAuthProvider } from '../context/AuthContext';
import { PreviewProvider } from '../context/PreviewContext';
import { DraftProvider } from '../context/DraftContext';
import { DbHealthProvider } from '../context/DbHealthContext';
import ProposalPagePreview from '../components/ProposalPagePreview';
import WidgetErrorBoundary from '../components/WidgetErrorBoundary';
import RecordHostStack from '../components/RecordHostStack';
import RecordFormHost from '../components/RecordFormHost';
import useEscapeKey from '../hooks/useEscapeKey';
import SvgIcon from '../components/IconPicker/SvgIcon';
import { setPreviewData, clearPreviewData, onPreviewWrite } from '../api/previewData';
import { broadcastLocalChange } from '../hooks/usePageSSE';
import i18next from '../i18n';
import { readSessionJSON, writeSessionJSON, removeSessionKey } from '../utils/storage';
import { LANGS, loadDemoList, loadDemo, rememberLang, forgetDemoSettings } from './demoData';
import DemoDrawing from './drawings';
import { sidebarPalette, normalizeSidebarTone } from '../components/sidebarColors';
import { applyAccentTheme } from '../state/accentTheme';

const person = (me, tenantName) => ({
  name: me?.name || 'Alex Morgan', email: me?.email || 'alex.morgan@demo.example',
  role: 'owner', roles: ['owner'], real_role: 'owner', real_roles: ['owner'], view_as: [],
  initials: String(me?.name || 'Alex Morgan').split(' ').map(p => p[0]).join('').slice(0, 2).toUpperCase(),
  env: 'live', tenant_id: 'demo', tenant_name: tenantName || 'Demo',
  designer: false, developer: false, is_dev_tenant: false, interface_namespaced: true,
  roles_config: { config: {}, active: [] }, previews_off: [],
});

// Every widget of a page, whatever view and section it sits in.
const widgetsOf = (cfg) => ((cfg && cfg.views) || []).flatMap(v => (v.sections || []).flatMap(sec => (sec.body && sec.body.layout) || []));

// The website the demos belong to. On the beta preview the website itself is a
// preview, one address over. "Use this template" leads to its install section.
const siteHref = (base) => (base === '/demo' ? '/' : '/site-preview/');
const installHref = (base) => siteHref(base) + '#self-host';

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
    <div className="flex flex-col items-end gap-1 min-[600px]:order-3" data-demo-lang={lang}>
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
      className="rounded-lg border border-line p-1.5 text-fg-2 hover:border-accent min-[600px]:order-4">
      {dark ? <Sun size={14} /> : <Moon size={14} />}
    </button>
  );
}

// The bar, as small as the screen. From 600 px: one row (name, notice, switch,
// buttons). Below: one row with the menu button and the name of the open page
// (in a demo) and the buttons, and under it the notice in ONE line with the switch.
function DemoBar({ base, inDemo, dirty, pageName = '', onMenu = null }) {
  const { t } = useTranslation('demo');
  const { t: tc } = useTranslation('common');
  return (
    <header data-demo-bar="1" className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line bg-surface px-3 py-2 min-[600px]:flex-nowrap">
      {onMenu && (
        <button type="button" onClick={onMenu} aria-label={tc('chrome.openMenu')} data-demo-menu="1"
          className="-ml-1 rounded-lg p-1 text-fg-2 hover:text-fg min-[600px]:hidden">
          <Menu size={20} />
        </button>
      )}
      {onMenu && <span className="min-w-0 flex-1 truncate text-sm font-medium text-fg min-[600px]:hidden" data-demo-page-name="1">{pageName}</span>}
      <a href={siteHref(base)} className={'text-sm font-semibold text-fg' + (onMenu ? ' hidden min-[600px]:inline' : '')} data-demo-home="1">edablo</a>
      <div className="order-last flex w-full items-center gap-3 min-[600px]:contents">
        <p className="min-w-0 flex-1 truncate text-xs text-fg-2 min-[1024px]:hidden" data-demo-note="short" title={t('bar.note')}>{t('bar.noteShort')}</p>
        <p className="hidden min-w-0 flex-1 truncate text-xs text-fg-2 min-[1024px]:block" data-demo-note="1" title={t('bar.note')}>{t('bar.note')}</p>
        <LangSwitch dirty={!!dirty} />
      </div>
      {!onMenu && <span className="flex-1 min-[600px]:hidden" />}
      {inDemo && (
        <Link to="/" data-demo-back="1" aria-label={t('bar.all')} className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-line px-2.5 py-1 text-xs text-fg-2 hover:border-accent min-[600px]:order-2">
          <ArrowLeft size={14} /> <span className="hidden min-[820px]:inline">{t('bar.all')}</span>
        </Link>
      )}
      {inDemo && (
        <a href={installHref(base)} data-demo-use="1" className="shrink-0 whitespace-nowrap rounded-lg bg-accent px-3 py-1 text-xs font-medium text-accent-fg min-[600px]:order-2">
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
        <a href={siteHref(base)} data-demo-site="1" className="mb-5 inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-medium text-accent-strong hover:border-accent">
          <ArrowLeft size={16} /> {t('start.site')}
        </a>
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

// T2625: a demo has run in this document. Every demo uses the same table numbers
// (900000001...), and a dozen modules of the panel remember fields, rows, linked
// records and link options by that number, for 30 seconds or for good. The next
// demo -- by tile, by Back, or the same one again -- therefore starts on a clean
// page, as a change of language does. Emptying the memories one by one would
// miss the next one somebody adds.
let _spent = false;
function startClean(lang) {
  rememberLang(lang);      // it may have come from ?lang=, which the tiles do not carry
  window.location.reload();
}

const FOLD_KEY = 'edablo-demo:menu-folded';

function DemoRun({ base }) {
  const { demoId } = useParams();
  const { lang } = useContext(LangContext);
  const [data, setData] = useState(null);       // null = loading, false = failed
  const [page, setPage] = useState(() => takeOpenPage(demoId));
  const [dirty, setDirty] = useState(false);    // the visitor has changed something
  const { t: tc } = useTranslation('common');
  const { t } = useTranslation('demo');
  const [drawer, setDrawer] = useState(false);  // narrow screens: the menu is slid in
  const [folded, setFolded] = useState(() => readSessionJSON(FOLD_KEY, false) === true);   // wide screens: icons only
  const toggleFold = () => setFolded(f => { writeSessionJSON(FOLD_KEY, !f); return !f; });
  useEscapeKey(() => setDrawer(false), drawer);
  // The demo's own colours, read the way the panel's Sidebar reads them: the
  // template's look (globalColor, sidebarTone, accentColor). A pastel menu turns
  // neutral in the dark theme, a dark one keeps its colour in both.
  const { theme } = useTheme();
  const look = data && data.look;
  const tone = normalizeSidebarTone(look && look.sidebarTone);
  const base0 = look ? sidebarPalette(look.globalColor, tone) : null;
  const P = base0 && (tone !== 'dark' && theme === 'dark'
    ? { bg: 'var(--surface-2)', hover: 'var(--line)', border: 'var(--line-2)', text: 'var(--fg-2)', active: 'var(--accent-strong)' }
    : base0);
  const accentId = look ? (look.accentColor || look.globalColor) : null;
  useEffect(() => {
    if (!accentId) return undefined;
    applyAccentTheme(accentId, theme === 'dark');
    return () => applyAccentTheme(null, theme === 'dark');     // back to the page's own colour on the start page
  }, [accentId, theme]);
  const shown = useRef(null);

  useEffect(() => {
    if (_spent) { startClean(lang); return undefined; }
    let live = true;
    // Another demo starts on its first page; another LANGUAGE keeps the page.
    if (shown.current !== demoId) { if (shown.current !== null) setPage(0); shown.current = demoId; }
    setData(null); setDirty(false);
    // The sample rows are registered BEFORE the first widget mounts and are the
    // only thing any read is answered from. Writable: a change stays in them.
    loadDemo(demoId, lang, base).then(d => { if (!live) return; _spent = true; forgetDemoSettings(); setPreviewData(d, { writable: true }); setData(d); },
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
  // Sections that have a page. If any page names no known section, the menu stays one plain list.
  const known = (data.menus || []).filter(m => pages.some(p => p.menu === m.key));
  const sections = known.length > 1 && pages.every(p => known.some(m => m.key === p.menu)) ? known : [];
  // The menu, as in the panel: a column on the left from 600 px that folds to
  // icons with the same button; below 600 px it slides in from the left behind
  // the three-line button of the bar and closes after a choice.
  const pick = (i) => { setPage(i); setDrawer(false); };
  const foldWord = drawer ? t('bar.closeMenu') : (folded ? tc('chrome.menuExpand') : tc('chrome.menuCollapse'));
  const navStyle = P ? { background: P.bg, borderColor: P.border, color: P.text, '--demo-nav-hover': P.hover } : undefined;
  const item = (p, i, slim) => (
    <button key={i} type="button" onClick={() => pick(i)} aria-current={i === page ? 'page' : undefined} data-demo-page={i} title={slim ? p.label : undefined}
      style={P ? { color: i === page ? P.active : P.text, borderColor: i === page ? P.active : 'transparent' } : undefined}
      className={'flex w-full items-center gap-2 rounded-lg border-l-2 py-1.5 text-left text-sm ' + (slim ? 'justify-center px-0 ' : 'px-2.5 ')
        + (P ? 'hover:bg-[var(--demo-nav-hover)] ' + (i === page ? 'font-medium' : '')
          : (i === page ? 'border-accent text-accent-strong font-medium' : 'border-transparent text-fg-2 hover:text-fg'))}>
      {p.icon ? <SvgIcon id={p.icon} size={slim ? 16 : 14} /> : (slim ? <span className="text-xs">{String(p.label || '').slice(0, 2)}</span> : null)}
      {!slim && <span className="min-w-0 truncate">{p.label}</span>}
    </button>
  );
  const menu = (slim) => (
    <>
      <div className={'flex items-center gap-1 pb-2 pt-1 ' + (slim ? 'justify-center' : 'pl-2.5')}>
        {!slim && <p className={'min-w-0 flex-1 text-xs font-semibold' + (P ? '' : ' text-fg')}>{data.label}</p>}
        <button type="button" onClick={() => (drawer ? setDrawer(false) : toggleFold())} data-demo-fold={slim ? 'open' : 'fold'}
          title={foldWord} aria-label={foldWord}
          className={'rounded-lg p-1 ' + (P ? 'opacity-70 hover:opacity-100' : 'text-fg-faint hover:text-fg')}>
          {drawer ? <X size={18} /> : (slim ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />)}
        </button>
      </div>
      {/* The template's menu sections, when it has more than one; pages keep the template's order. */}
      {sections.length > 1
        ? sections.map(sec => (
          <div key={sec.key} className={'mb-1.5' + (slim ? ' border-t pt-1.5 first:border-t-0' + (P ? '' : ' border-line') : '')} style={P && slim ? { borderColor: P.border } : undefined} data-demo-section={sec.key}>
            {!slim && (
              <p className={'flex items-center gap-1.5 px-2.5 pb-0.5 pt-1.5 text-2xs font-medium uppercase ' + (P ? 'opacity-70' : 'text-fg-faint')}>
                {sec.icon && <SvgIcon id={sec.icon} size={12} />} {sec.label}
              </p>
            )}
            {pages.map((p, i) => (p.menu === sec.key ? item(p, i, slim) : null))}
          </div>
        ))
        : pages.map((p, i) => item(p, i, slim))}
    </>
  );
  return (
    <StaticAuthProvider user={me}>
      <div className="flex h-dvh flex-col bg-canvas text-fg" data-demo-run={data.id}>
        <DemoBar base={base} inDemo dirty={dirty} pageName={current ? current.label : ''} onMenu={() => setDrawer(true)} />
        <div className="flex min-h-0 flex-1">
          <nav className={'hidden shrink-0 flex-col gap-0.5 overflow-auto border-r p-2 min-[600px]:flex ' + (P ? '' : 'border-line bg-surface ') + (folded ? 'w-14' : 'w-56')}
            style={navStyle} data-demo-nav="side" data-demo-folded={folded ? '1' : '0'} data-demo-look={look ? look.globalColor : ''}>
            {menu(folded)}
          </nav>
          {drawer && (
            <div className="fixed inset-0 z-50 flex min-[600px]:hidden" role="dialog" aria-modal="true" aria-label={tc('chrome.openMenu')}>
              <div className="absolute inset-0 bg-backdrop" onClick={() => setDrawer(false)} data-demo-drawer-shade="1" />
              <nav className={'relative z-10 flex w-56 max-w-overlay shrink-0 flex-col gap-0.5 overflow-auto border-r p-2' + (P ? '' : ' border-line bg-surface')}
                style={navStyle} data-demo-nav="drawer">
                {menu(false)}
              </nav>
            </div>
          )}
          <div className="flex min-w-0 flex-1 flex-col">
            {/* the key: another page is another scroll area, so it opens at the top (T2625) */}
            <main key={`${data.id}:${page}`} className="min-h-0 flex-1 overflow-auto" data-demo-canvas="1">
              {current && (
                <WidgetErrorBoundary key={`${data.id}:${page}`} variant="panel" widgetType="demo_page" widgetId={`${data.id}:${page}`}>
                  <ProposalPagePreview key={`${data.id}:${page}`} pageId={current.pageConfig.pageId} config={current.pageConfig} />
                </WidgetErrorBoundary>
              )}
            </main>
          </div>
        </div>
        {/* The record card and the form open in the panel's own windows; the card's
            place in the address (/<demo>/r/...) is theirs, as in the panel. */}
        <WidgetErrorBoundary variant="panel" widgetType="demo_record" widgetId={`${data.id}:record`}>
          <RecordHostStack widgets={widgetsOf(current?.pageConfig)} />
          <RecordFormHost />
        </WidgetErrorBoundary>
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
                  <Route path="/:demoId/*" element={<DemoRun base={base} />} />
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
