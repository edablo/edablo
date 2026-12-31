// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/DemoRun.jsx -- one opened demo: its pages, drawn by the REAL page widgets
// on sample data that lives in this browser tab (T2601).
//
// T2645: loaded on demand (demo/loadRun.js). Everything heavy of the public page
// hangs here -- widgets, record card, forms -- so the start page does not wait for it.
import { startTransition, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ChevronsLeft, ChevronsRight, X } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import { StaticAuthProvider } from '../context/AuthContext';
import { PreviewProvider } from '../context/PreviewContext';
import { DraftProvider } from '../context/DraftContext';
import { DbHealthProvider } from '../context/DbHealthContext';
import { DrawNearContext } from '../context/DrawNearContext';
import ProposalPagePreview from '../components/ProposalPagePreview';
import WidgetErrorBoundary from '../components/WidgetErrorBoundary';
import Toast from '../components/Toast';
import { RecordHostStack, RecordFormHost } from '../components/LazyRecordHosts';
import useEscapeKey from '../hooks/useEscapeKey';
import SvgIcon from '../components/IconPicker/SvgIcon';
import { PageIdContext } from '../context/PageIdContext';
import { setPreviewData, clearPreviewData, onPreviewWrite } from '../api/previewData';
import { broadcastLocalChange } from '../hooks/usePageSSE';
import { readSessionJSON, writeSessionJSON, removeSessionKey } from '../utils/storage';
import { sidebarPalette, normalizeSidebarTone } from '../components/sidebarColors';
import { applyAccentTheme } from '../state/accentTheme';
import { loadDemo, rememberLang, forgetDemoSettings } from './demoData';
import { LangContext, PAGE_KEY } from './demoContext';
import { DemoBar, Waiting } from './DemoBar';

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

// The page a language change left open: { id, page }, read once.
function takeOpenPage(demoId) {
  const v = readSessionJSON(PAGE_KEY, null); removeSessionKey(PAGE_KEY);
  return v && v.id === demoId && Number.isInteger(v.page) ? v.page : 0;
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

function OpenDemo({ base }) {
  const { demoId, '*': rest } = useParams();
  const recordInAddress = !!rest;               // /<demo>/r/...: its window is wanted at once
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
    loadDemo(demoId, lang, base).then(d => { if (!live) return; _spent = true; forgetDemoSettings(); setPreviewData(d, { writable: true }); startTransition(() => setData(d)); },
      () => { if (live) setData(false); });
    const off = onPreviewWrite(ids => { setDirty(true); ids.forEach(broadcastLocalChange); });
    return () => { live = false; off(); clearPreviewData(); };
  }, [demoId, lang, base]);

  // T2742: the pages of a demo share one address, so the offer to undo is taken away by hand.
  useEffect(() => () => { window.dispatchEvent(new CustomEvent('edablo:toast-dismiss', { detail: { group: 'undo' } })); }, [page]);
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
        <DemoBar base={base} inDemo dirty={dirty} pageName={current ? current.label : ''} onMenu={() => setDrawer(true)} menuLabel={tc('chrome.openMenu')} />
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
                  <DrawNearContext.Provider value={true}>
                    <ProposalPagePreview key={`${data.id}:${page}`} pageId={current.pageConfig.pageId} config={current.pageConfig} />
                  </DrawNearContext.Provider>
                </WidgetErrorBoundary>
              )}
            </main>
          </div>
        </div>
        {/* The record card and the form open in the panel's own windows; the card's
            place in the address (/<demo>/r/...) is theirs, as in the panel. */}
        <WidgetErrorBoundary variant="panel" widgetType="demo_record" widgetId={`${data.id}:record`}>
          <PageIdContext.Provider value={current?.pageConfig?.pageId ?? null}>{/* as in the panel: the lists in a card follow the page's changes (T2663) */}
            <RecordHostStack wait={!recordInAddress} widgets={widgetsOf(current?.pageConfig)} />
          </PageIdContext.Provider>
          <RecordFormHost wait />
        </WidgetErrorBoundary>
        <Toast />
      </div>
    </StaticAuthProvider>
  );
}

export default function DemoRun({ base }) {
  const start = useMemo(() => person(null, 'Demo'), []);
  return (
    <DbHealthProvider>
      <StaticAuthProvider user={start}>
        <DraftProvider>
          <PreviewProvider>
            <OpenDemo base={base} />
          </PreviewProvider>
        </DraftProvider>
      </StaticAuthProvider>
    </DbHealthProvider>
  );
}
