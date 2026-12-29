// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SettingsModal.jsx — Settings modal (vertical left-nav layout)
// Left nav: Account / Language / About — all shared (owner admin lives in the sidebar now).
// User management moved to the Workspace > Users page (/users).
// Record layouts and forms now live on the Raw Data page (per table) — the
// "Manage layouts" button in a widget's config opens the layouts modal directly.
// Props: onClose, C, user, menu
//
// i18n (T34): chrome here is translated via the 'settings' namespace. Tab labels
// resolve at render time through t('tabs.<id>'); the EN strings in ALL_TABS are the
// source/fallback and are not rendered directly. The Language tab is the per-user
// UI-language picker (persisted in localStorage, default EN).

import { useState } from "react";
import { useTranslation } from 'react-i18next';
import { ACCENT } from "../constants";
import { Settings2, CircleUser, Info, Copy, Check, Languages } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import AccountTab from "./AccountTab";
import InstallationMode from './InstallationMode';   // T2358
import Attribution from './Attribution';
import { isInstallationAdmin } from '../config/systemSections';
import { useTheme } from '../context/ThemeContext';
import { useDbHealth } from '../context/DbHealthContext';
import { useVersionStatus, versionStatus } from '../state/versionStatus';
import useLatestRelease from '../hooks/useLatestRelease';
import UpdateHow from './UpdateHow';
import { SUPPORTED_LANGS, setLanguage, resolveLang } from '../i18n';
import { onPageSurface } from './sidebarColors';


// Tab labels are resolved at render via t('tabs.<id>'); the labels below are the
// EN source strings (also the fallback) and are not rendered directly.
const ALL_TABS = [
  { id: 'account',  label: 'Account',  Icon: CircleUser },
  { id: 'language', label: 'Language', Icon: Languages },
  { id: 'about',    label: 'About',    Icon: Info },
];

// Format Unix epoch string (build version) to human-readable
function fmtBuild(v) {
  if (!v) return '—';
  const n = Number(v);
  if (!n) return v;
  const d = new Date(n * 1000);
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
    + ' · '
    + d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false });
}

export default function SettingsModal({ onClose, C, user, menu, initialTab }) {
  useEscapeKey(onClose);
  const { t: tr } = useTranslation(['settings', 'common']);
  // T1775: an UNKNOWN `initialTab` falls back to the first tab. `edablo:open-settings`
  // carries a free-form string and nobody validates it, and the three renders below
  // are explicit `tab === ...` branches -- so a name that matches none of them lit
  // no branch and no nav item: an empty modal, silent, indistinguishable from a
  // hang. It happened once for real (the delete-table shortcut asked for
  // 'snapshots', a tab that never existed here), and the next renamed tab or typo
  // would do it again. Landing on the first tab is wrong in a way the user can SEE
  // and recover from; landing nowhere is not.
  const [tab, setTab] = useState(
    ALL_TABS.some((t) => t.id === initialTab) ? initialTab : ALL_TABS[0].id);
  // T1596: resolveLang(), not storedLang() -- the picker must tick the language
  // the user is LOOKING AT. A visitor whose language came from the browser has
  // nothing stored, and storedLang() would tick English under a Polish UI.
  const [lang, setLang] = useState(resolveLang());
  const { theme } = useTheme();
  const { buildVersion, commit, appVersion } = useDbHealth();
  const { available } = useVersionStatus();
  const release = useLatestRelease(user);   // T2517: a newer release, not only a newer tab
  const latest = release?.latest;
  const [copied, setCopied] = useState(false);
  // T960: the ink here must match the SURFACE this modal sits on, not the
  // sidebar -- see onPageSurface(). The dark-theme branch below predates the
  // tone and stays as it was.
  const P = theme === 'dark'
    ? { text: 'var(--fg)', border: 'var(--line)', active: ACCENT, hover: 'var(--surface-2)' }
    : onPageSurface(C);

  return (
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center"
      style={{ background: 'rgba(0,0,0,0.35)' }}
      onClick={onClose}
    >
      <div
        className="bg-popover rounded-2xl shadow-modal overflow-hidden"
        style={{ width: 'min(680px, var(--overlay-max-w))', maxHeight: '85dvh', display: 'flex', flexDirection: 'column' }}
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4"
             style={{ borderBottom: `1px solid ${P.border}`, flexShrink: 0 }}>
          <span className="text-sm font-semibold flex items-center gap-2" style={{ color: P.text }}>
            <Settings2 size={16} className="flex-shrink-0" />
            {tr('title')}
          </span>
          <button
            onClick={onClose}
            className="text-xl leading-none w-7 h-7 flex items-center justify-center rounded-lg"
            style={{ color: P.active }}
            onMouseEnter={e => e.currentTarget.style.background = P.hover}
            onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
          >×</button>
        </div>

        {/* Body: left nav + right content */}
        <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>

          {/* Left nav */}
          <div style={{
            width: 190,
            borderRight: `1px solid ${P.border}`,
            flexShrink: 0,
            display: 'flex',
            flexDirection: 'column',
            padding: '8px 0',
            overflowY: 'auto',
          }}>
            {ALL_TABS.map(t => (
              <NavItem key={t.id} t={t} label={tr('tabs.' + t.id)} active={tab === t.id} onSelect={setTab} P={P} />
            ))}
          </div>

          {/* Right content */}
          <div style={{ flex: 1, overflowY: 'auto', padding: '20px 24px' }}>

            {tab === 'account' && (
              <AccountTab user={user} P={P} />
            )}

            {tab === 'language' && (
              <div>
                <SectionTitle P={P}>{tr('language.heading')}</SectionTitle>
                <p className="text-xs mb-4 opacity-60" style={{ color: P.text, lineHeight: 1.5 }}>
                  {tr('language.desc')}
                </p>
                <div className="flex flex-col gap-1">
                  {SUPPORTED_LANGS.map(l => {
                    const active = lang === l.code;
                    return (
                      <button key={l.code}
                        onClick={() => { setLang(l.code); setLanguage(l.code); }}
                        className="text-xs flex items-center justify-between w-full text-left rounded-lg transition-colors"
                        style={{
                          padding: '9px 12px',
                          color: active ? P.active : P.text,
                          background: active ? `${P.active}12` : 'transparent',
                          border: active ? `1px solid ${P.active}55` : '1px solid transparent',
                          cursor: 'pointer',
                        }}
                        onMouseEnter={e => { if (!active) e.currentTarget.style.background = P.hover; }}
                        onMouseLeave={e => { if (!active) e.currentTarget.style.background = 'transparent'; }}
                      >
                        <span>{l.label}</span>
                        {active && <Check size={14} style={{ color: P.active }} />}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {tab === 'about' && (
              <div>
                {/* EDABLO brand hero */}
                <div className="flex items-center gap-2.5 pb-5 mb-5" style={{ borderBottom: `1px solid ${P.border}` }}>
                  <img src="/panel/favicon.svg" alt="edablo" style={{ width: 32, height: 32 }} />
                  <span className="text-sm" style={{ fontWeight: 600, letterSpacing: '0.03em', color: P.text }}>edablo</span>
                </div>
                <SectionTitle P={P}>{tr('about.appVersion')}</SectionTitle>
                <div>
                  <div className="flex items-center justify-between py-1.5">
                    <span className="text-xs opacity-60" style={{ color: P.text }}>{tr('about.version')}</span>
                    <span className="text-xs font-medium" data-testid="about-version" style={{ color: P.text }}>{appVersion || '—'}</span>
                  </div>
                  <div className="flex items-center justify-between py-1.5">
                    <span className="text-xs opacity-60" style={{ color: P.text }}>{tr('about.buildDate')}</span>
                    <span className="text-xs font-medium" style={{ color: P.text }}>{fmtBuild(buildVersion)}</span>
                  </div>
                  <div className="flex items-center justify-between py-1.5">
                    <span className="text-xs opacity-60" style={{ color: P.text }}>{tr('about.commit')}</span>
                    {commit ? (
                      <button
                        onClick={() => { try { navigator.clipboard?.writeText(commit); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ } }}
                        title={tr('about.copyCommit')}
                        className="inline-flex items-center gap-1.5"
                        style={{ border: 'none', background: 'transparent', cursor: 'pointer', padding: 0 }}
                      >
                        <code className="text-2xs" style={{ fontFamily: 'monospace', color: P.text }}>{commit}</code>
                        {copied
                          ? <Check size={12} style={{ color: '#16a34a' }} />
                          : <Copy size={12} style={{ color: P.text, opacity: 0.5 }} />}
                      </button>
                    ) : (
                      <code className="text-2xs" style={{ fontFamily: 'monospace', color: P.text, opacity: 0.5 }}>—</code>
                    )}
                  </div>
                </div>

                <div style={{ marginTop: 20, paddingTop: 16, borderTop: `1px solid ${P.border}` }}>
                  <SectionTitle P={P}>{tr('about.status')}</SectionTitle>
                  {!available && latest ? (
                    <div className="flex flex-col gap-1.5" data-testid="about-newer-release">
                      <span className="text-xs font-medium" style={{ color: ACCENT }}>{tr('common:update.available', { version: latest })}</span>
                      <p className="text-2xs opacity-60" style={{ color: P.text }}><UpdateHow oneFile={release.one_file} /></p>
                    </div>
                  ) : !available ? (
                    <div className="flex items-center gap-2">
                      <div style={{ width: 7, height: 7, borderRadius: '50%', background: '#16a34a', flexShrink: 0 }} />
                      <span className="text-xs" style={{ color: '#16a34a' }}>{tr('about.upToDate')}</span>
                    </div>
                  ) : (
                    <div className="flex flex-col gap-2.5">
                      <div className="flex items-center gap-2">
                        <div style={{ width: 7, height: 7, borderRadius: '50%', background: ACCENT, flexShrink: 0 }} />
                        <span className="text-xs font-medium" style={{ color: ACCENT }}>{tr('about.newVersion')}</span>
                      </div>
                      <button
                        onClick={versionStatus.refreshNow}
                        className="self-start flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg transition-colors"
                        style={{ background: ACCENT, color: 'var(--accent-fg)', border: 'none', cursor: 'pointer' }}
                        onMouseEnter={e => { e.currentTarget.style.opacity = '0.88'; }}
                        onMouseLeave={e => { e.currentTarget.style.opacity = '1'; }}
                      >
                        {tr('about.refreshNow')}
                      </button>
                      <p className="text-2xs opacity-50" style={{ color: P.text }}>
                        {tr('about.refreshHint')}
                      </p>
                    </div>
                  )}
                </div>
                {/* T2358: one company or many -- self-hosted, the installation's admin only */}
                {isInstallationAdmin(user) && <InstallationMode P={P} />}
                <Attribution className="mt-5 pt-4 border-t border-line" />
              </div>
            )}

          </div>
        </div>
      </div>
    </div>
  );
}

function NavItem({ t, label, active, onSelect, P }) {
  const { Icon, id } = t;
  return (
    <button
      onClick={() => onSelect(id)}
      className="text-xs flex items-center gap-2.5 w-full text-left transition-colors"
      style={{
        padding: '7px 14px',
        fontWeight: active ? 600 : 400,
        color: active ? P.active : 'var(--fg-muted)',
        background: active ? `${P.active}12` : 'transparent',
        borderTop: 'none',
        borderRight: 'none',
        borderBottom: 'none',
        borderLeft: active ? `3px solid ${P.active}` : '3px solid transparent',
        cursor: 'pointer',
      }}
      onMouseEnter={e => { if (!active) e.currentTarget.style.background = P.hover; }}
      onMouseLeave={e => { if (!active) e.currentTarget.style.background = 'transparent'; }}
    >
      <Icon size={14} className="flex-shrink-0" />
      {label}
    </button>
  );
}

function SectionTitle({ P, children }) {
  return (
    <p className="text-2xs uppercase tracking-wide font-semibold mb-3 opacity-50" style={{ color: P.text }}>
      {children}
    </p>
  );
}
