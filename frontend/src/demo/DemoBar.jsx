// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/DemoBar.jsx -- the bar on top of every demo page, and the waiting line.
//
// T2645: part of the FIRST load of the page. Import nothing here that brings the
// panel's widgets: they come with DemoRun.jsx, when a demo is opened.
import { useContext, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Loader2, Menu, Moon, Sun } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';
import { LANGS } from './demoData';
import { LangContext, installHref, siteHref } from './demoContext';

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
// (in a demo; its label is a panel text, so the demo hands it over) and the buttons, and under it the notice in ONE line with the switch.
export function DemoBar({ base, inDemo, dirty, pageName = '', onMenu = null, menuLabel = '' }) {
  const { t } = useTranslation('demo');
  return (
    <header data-demo-bar="1" className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line bg-surface px-3 py-2 min-[600px]:flex-nowrap">
      {onMenu && (
        <button type="button" onClick={onMenu} aria-label={menuLabel} data-demo-menu="1"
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


export function Waiting({ failed }) {
  const { t } = useTranslation('demo');
  if (failed) return <p className="p-8 text-center text-sm text-danger" data-demo-failed="1">{t('loadFailed')}</p>;
  return <div className="flex items-center justify-center gap-2 p-8 text-xs text-fg-faint"><Loader2 size={14} className="animate-spin" /> {t('loading')}</div>;
}
