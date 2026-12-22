// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarLogoSetup.jsx -- the logo block of the sidebar setup modal.
// T2420: TWO equal, independently usable slots -- "Light logo" and "Dark logo" --
// each with its own upload and remove. Either can be set alone (before, the dark
// one was locked until a light one existed and the labels did not say which file
// was which). A tenant with a single logo keeps working: pickSidebarLogo falls
// back to the other file. Owns the logo state; the modal hands over the booted
// URLs and the draft (hideLogo, colour, tone).
import { useState, useEffect, useRef } from 'react';
import { Loader2, Upload, Trash2 } from 'lucide-react';
import { uploadSidebarLogo, deleteSidebarLogo } from '../api/system';
import BrandLogo from './BrandLogo';
import { sidebarColorSwatchTone } from './sidebarColors';
import { pickSidebarLogo } from './sidebarLogoPick';

const MAX_BYTES = 2 * 1024 * 1024;

// One preview tile: the same pick rule as the real sidebar, on the bar colour
// that mode will really get.
function LogoPreview({ mode, draft, logoUrl, logoDarkUrl, bust }) {
  const isDark = mode === 'dark';
  // T952: the "Light" tile is the sidebar the tenant gets in light mode -- the
  // DARK tone when they picked it -- so it is checked against that background.
  const lightBg = sidebarColorSwatchTone(draft.globalColor, draft.sidebarTone) || (draft.sidebarTone === 'dark' ? '#3b3a39' : '#fbebbc'); // edablo-lint-allow-literal (default-hue preview swatch)
  const bg = draft.hideLogo ? 'var(--surface-2)' : (isDark ? '#262629' : lightBg);
  const darkChrome = isDark || draft.sidebarTone === 'dark';
  const pick = draft.hideLogo ? null : pickSidebarLogo(logoUrl, logoDarkUrl, darkChrome);
  const withBust = (u) => u + (u.includes('?') ? '&t=' : '?t=') + bust;
  return (
    <div className="flex flex-col items-center gap-1">
      <div className="flex items-center justify-center rounded-lg border border-line"
        style={{ width: 104, height: 48, background: bg }}>
        {draft.hideLogo
          ? <span className="text-2xs text-fg-faint">No logo</span>
          : pick
            ? <img src={withBust(pick.url)} alt="Logo" style={{ height: 28, width: 'auto', maxWidth: '100%', objectFit: 'contain', ...pick.style }} />
            : <BrandLogo height={26} dark={darkChrome} />}
      </div>
      <span className="text-2xs text-fg-faint">{isDark ? 'Dark' : 'Light'}</span>
    </div>
  );
}

// One upload slot: label + Upload + Remove. Identical for both files.
function LogoSlot({ label, hint, hasFile, busy, onPick, onRemove, testId }) {
  return (
    <div className="flex items-center gap-2" data-testid={testId}>
      <span className="text-xs font-medium text-fg-2 w-20 flex-shrink-0">{label}</span>
      <button onClick={onPick} disabled={busy} title={hint} data-testid={testId + '-upload'}
        className="flex items-center gap-1.5 text-xs font-medium text-fg-2 border border-line hover:bg-canvas disabled:opacity-60 px-2.5 py-1.5 rounded-lg">
        {busy ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} {hasFile ? 'Replace' : 'Upload'}
      </button>
      <button data-tap onClick={onRemove} disabled={busy || !hasFile} title={'Remove ' + label.toLowerCase()} data-testid={testId + '-remove'}
        className="flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:text-danger disabled:opacity-40">
        <Trash2 size={14} />
      </button>
    </div>
  );
}

export default function SidebarLogoSetup({ draft, setDraft, boot }) {
  const [logoUrl, setLogoUrl] = useState(null);
  const [logoDarkUrl, setLogoDarkUrl] = useState(null);
  const [logoBust, setLogoBust] = useState(0);
  const [logoBusy, setLogoBusy] = useState(false);
  const [logoErr, setLogoErr] = useState(null);
  const fileRef = useRef(null);
  const darkFileRef = useRef(null);
  useEffect(() => {
    setLogoUrl(boot.url); setLogoDarkUrl(boot.dark); setLogoBust(Date.now());
    setLogoErr(null); setLogoBusy(false);
  }, [boot]);

  const fail = (msg) => { setLogoErr(msg); setTimeout(() => setLogoErr(null), 2000); };
  // Tell the real sidebar (live preview) both URLs at once, so neither is lost.
  const announce = (light, dark, hideLogo) => window.dispatchEvent(new CustomEvent('edablo:logo-changed', {
    detail: { logoUrl: light ? light + '?t=' + Date.now() : null, logoDarkUrl: dark ? dark + '&t=' + Date.now() : null, hideLogo },
  }));

  const upload = async (e, variant) => {
    const file = e.target.files && e.target.files[0];
    if (e.target) e.target.value = '';
    if (!file) return;
    if (file.size > MAX_BYTES) { fail('Max 2 MB'); return; }
    setLogoBusy(true); setLogoErr(null);
    try {
      const res = await uploadSidebarLogo(file, variant);
      const isDark = variant === 'dark';
      const url = (res && res.logoUrl) || (isDark ? '/api/sidebar/logo?variant=dark' : '/api/sidebar/logo');
      const light = isDark ? logoUrl : url;
      const dark = isDark ? url : logoDarkUrl;
      if (isDark) setLogoDarkUrl(url); else setLogoUrl(url);
      setDraft(prev => ({ ...prev, hideLogo: false }));
      setLogoBust(Date.now());
      announce(light, dark, false);
    } catch (err) { fail((err && err.message) || 'Upload failed'); }
    finally { setLogoBusy(false); }
  };
  const remove = async (variant) => {
    setLogoBusy(true); setLogoErr(null);
    try {
      const isDark = variant === 'dark';
      await deleteSidebarLogo(isDark ? 'dark' : undefined);
      const light = isDark ? logoUrl : null;
      const dark = isDark ? null : logoDarkUrl;
      if (isDark) setLogoDarkUrl(null); else setLogoUrl(null);
      setLogoBust(Date.now());
      // Removing the LAST file hides the logo (the old single-logo behaviour).
      const none = !light && !dark;
      if (none) setDraft(prev => ({ ...prev, hideLogo: true }));
      announce(light, dark, none ? true : !!draft.hideLogo);
    } catch (err) { fail((err && err.message) || 'Reset failed'); }
    finally { setLogoBusy(false); }
  };

  return (
    <div className="rounded-xl border border-line p-3">
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2 flex-shrink-0">
          {['light', 'dark'].map(mode => (
            <LogoPreview key={mode} mode={mode} draft={draft} logoUrl={logoUrl} logoDarkUrl={logoDarkUrl} bust={logoBust} />
          ))}
        </div>
        <div className="flex-1 min-w-0 space-y-1.5">
          <LogoSlot label="Light logo" testId="logo-light" hasFile={!!logoUrl} busy={logoBusy}
            hint="Shown on a light sidebar" onPick={() => fileRef.current && fileRef.current.click()} onRemove={() => remove('light')} />
          <LogoSlot label="Dark logo" testId="logo-dark" hasFile={!!logoDarkUrl} busy={logoBusy}
            hint="Shown on a dark sidebar or in dark theme" onPick={() => darkFileRef.current && darkFileRef.current.click()} onRemove={() => remove('dark')} />
          {logoErr
            ? <p className="text-2xs text-danger mt-1">{logoErr}</p>
            : <p className="text-2xs text-fg-faint mt-1">PNG, SVG or WEBP with transparency recommended. Max 2 MB each. Upload one or both; if only one is set it is used for both themes.</p>}
        </div>
      </div>
      <input ref={fileRef} data-testid="logo-light-input" type="file" accept=".png,.svg,.webp,.jpg,.jpeg" onChange={(e) => upload(e, 'light')} style={{ display: 'none' }} />
      <input ref={darkFileRef} data-testid="logo-dark-input" type="file" accept=".png,.svg,.webp,.jpg,.jpeg" onChange={(e) => upload(e, 'dark')} style={{ display: 'none' }} />
    </div>
  );
}
