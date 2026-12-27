// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Sidebar.jsx — pastelowy pasek boczny (read-only nav)
// Owner edits via centered SidebarSetupModal (event edablo:open-sidebar-setup).
// draftConfig (live preview from the modal) overrides menu when present.
import { canDesign, notPreviewing, canEditInterface, isOwnerRole, canSeeByPerms } from '../utils/roles';
import { usePreview } from '../context/PreviewContext';
import { useEffect, useState, useMemo, useRef } from "react";
import { useLocation } from "react-router-dom";
import { useAuth }                from "../context/AuthContext";
import { getMenu, peekMenu } from "../api/system";
import { withSystemSections, shouldShowWorkspace, isManagementTenant, isSingleMode, manyCompanies, installationOptions, hasVisibleClientSections } from "../config/systemSections";
import { useTheme }    from "../context/ThemeContext";
import SidebarNav      from "./SidebarNav";
import SidebarFooter   from "./SidebarFooter";
import BrandLogo       from "./BrandLogo";
import { pickSidebarLogo } from "./sidebarLogoPick";
import { useSidebarEditDraft, ensureSidebarDraft } from "../state/sidebarEditStore";
import { previewFromDraft } from "./sidebarDraft";
import { getStoredSidebarColor, getStoredSidebarTone, storeSidebarTone } from '../state/accentTheme';
import { sidebarPalette, normalizeSidebarTone, SIDEBAR_TEXT } from './sidebarColors';
import { ChevronsLeft, ChevronsRight, SquarePen, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export const C = {
  bg:"#fef3c7", hover:"#fff7ed", border:"#fdba74", text:SIDEBAR_TEXT, active:"#c2410c", tone:'tint',
};

// T752: the per-colour table used to be duplicated here as _COLOR_PALETTES. It now
// lives in sidebarColors.js (single source of truth) and is projected by
// sidebarPalette(); unknown/absent id still falls back to the cream C default.
// T952: the tone rides along -- 'dark' asks for the derived deep chrome of the
// same hue. A tenant with no colour set who picks the dark tone still gets a
// sidebar, so the fallback resolves the DEFAULT HUE in that tone rather than
// dropping back to the cream C (which would silently ignore the choice).
const _getPalette = (cid, tone = 'tint') =>
  sidebarPalette(cid, tone) ?? (tone === 'dark' ? sidebarPalette('orange', 'dark') : C);




export default function Sidebar({ collapsed=false, onToggle, onClose, draftConfig=null }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [menu, setMenu]                   = useState(() => peekMenu()?.menu ?? []); // seed from last-known menu so a Layout remount (per-route in App.jsx) never flashes empty user-nav
  // T1739: "menu is []" and "menu has not arrived yet" are different answers, and
  // shouldShowWorkspace needs the difference (an empty tenant keeps the Workspace
  // group; a pending request must not make it flash in and then out).
  const [menuLoaded, setMenuLoaded]       = useState(() => !!peekMenu());
  const [open, setOpen]                   = useState(null);
  const [customPalette, setCustomPalette] = useState(() => getStoredSidebarColor()); // T100: cached tenant hue -> no orange flash on refresh
  const [sidebarTone, setSidebarTone]     = useState(() => getStoredSidebarTone()); // T952: 'tint' | 'dark'
  const [logoUrl, setLogoUrl]             = useState(null); // null = edablo lockup (BrandLogo) fallback
  const [logoDarkUrl, setLogoDarkUrl]     = useState(null); // T2186: optional dark-theme logo
  const [hideLogo, setHideLogo]           = useState(false);
  const { user } = useAuth();
  const location = useLocation();

  const { theme } = useTheme();
  // T952: the sidebar's tone is a CONFIG choice, not a function of the app theme.
  // Until now the dark chrome below was reachable only by flipping the whole app
  // to dark mode, so "navy sidebar, light panel" was unexpressible. Now:
  //   tone 'dark'  -> the hue's derived deep chrome, in BOTH themes (a tenant who
  //                   chose a coloured dark sidebar keeps it when the app goes
  //                   dark; the neutral surface-2 treatment stops being the only
  //                   option there).
  //   tone 'tint'  -> exactly the previous behaviour: pastel in light, neutral
  //                   tokens in dark. Untouched, so nobody's sidebar moves.
  // The accent is deliberately NOT part of this: deriveAccent() still seeds from
  // the row's `.dark`, so a navy sidebar leaves the panel's buttons on the same
  // vivid blue they had before.
  const _tone = normalizeSidebarTone(sidebarTone);
  const _basePalette = (customPalette && typeof customPalette === 'string')
    ? _getPalette(customPalette, _tone)
    : (customPalette ?? (_tone === 'dark' ? _getPalette(null, 'dark') : C));
  const palette = (_tone !== 'dark' && theme === 'dark')
    ? { bg:'var(--surface-2)', hover:'var(--line)', border:'var(--line-2)', text:'var(--fg-2)', active:_basePalette.active, tone:'tint' }
    : _basePalette;
  // Dark chrome under the logo/lockup: either the tenant picked the dark tone or
  // the whole app is in dark mode. Was `theme === 'dark'` alone, which inverted a
  // dark tenant logo into oblivion the moment a navy sidebar shipped in light mode.
  const darkChrome = _tone === 'dark' || theme === 'dark';
  const isOwner = user?.role === "owner";
  const { previewMode } = usePreview() ?? {};
  // T63-S2: sidebar edit affordances follow the `designer` capability (View-As
  // ignored), not owner-only — a designer edits the sidebar on their tenant domain.
  const editMode = canEditInterface(user, previewMode);
  // T849 in-place sidebar editing: once the designer touches the nav (right-
  // click / drag), sidebarEditStore holds the authoritative draft — render from
  // its preview so every mutation shows instantly (optimistic), falling back to
  // the server menu otherwise. The Setup modal's live preview (draftConfig)
  // still wins while the modal is open.
  const liveDraft = useSidebarEditDraft();
  // Client sections come from the menu API; product chrome (Workspace) is shipped
  // in code and appended here. Owner-only data-admin group, gated via
  // shouldShowWorkspace(): hidden while previewing a role, and for a DESIGNER also
  // hidden in Live (so Live reads as a clean "what a user sees", matching the
  // dev-only topbar chrome). A NON-designer owner has no mode pill, so it always
  // shows for them -- never a lock-out of their own tenant admin. notPreviewing()
  // reads view_as directly, so the role-preview case holds even though user.role
  // stays "owner" during a T65 slot preview.
  // The client half of the nav, hoisted out of displayMenu because the Workspace
  // gate below needs to know whether it is empty (T1739).
  const clientMenu = useMemo(
    () => draftConfig ?? ((editMode && liveDraft) ? previewFromDraft(liveDraft, true) : menu),
    [draftConfig, editMode, liveDraft, menu],
  );
  const showSystemSections = shouldShowWorkspace({
    isOwner,
    isDesigner: canDesign(user),
    previewMode,
    previewingRole: !notPreviewing(user),
    // undefined while the menu is in flight -- see shouldShowWorkspace.
    hasClientSections: menuLoaded ? hasVisibleClientSections(clientMenu) : undefined,
  });
  // Customers group is owner-of-EDABLO only. T1151: showSystemSections no longer
  // implies owner (a designer sees the Workspace group now), so the owner check
  // has to be spelled out here -- without it a non-owner designer on the EDABLO
  // tenant would have inherited the customer roster along with Databases.
  const showManagement = showSystemSections && isOwner && isManagementTenant(user);
  const displayMenu = useMemo(
    () => {
      const base = withSystemSections(clientMenu, showSystemSections, showManagement, isOwner, canDesign(user),
                                      isSingleMode(user), manyCompanies(user), installationOptions(user));   // T2338, T2358
      // RBAC View-As fidelity: when an owner previews as a role (rolesOf -> the
      // previewed slot, NOT 'owner'), narrow the sidebar by each item's per-item
      // visibleTo so owner-only nav (e.g. an Offers section) disappears, mirroring
      // the widget gate (InterfaceCanvas allowedByRoles). A real owner (not
      // previewing) -> isOwnerRole short-circuits to god-mode (unchanged). The
      // server already narrows for real non-owners; this is the preview mirror +
      // defense-in-depth. (The single-string user.role read 'owner' during a T65
      // slot preview and leaked every section; rolesOf reads the previewed slot.)
      if (isOwnerRole(user)) return base;
      return base
        .filter(sec => canSeeByPerms(sec, user))   // T918: {visibleTo, ownerOnly}, one predicate
        .map(sec => ({
          ...sec,
          subsections: (sec.subsections ?? []).filter(sub => canSeeByPerms(sub, user)),
        }));
    },
    [clientMenu, showSystemSections, showManagement, user]
  );

  const normUrl = url => url && url.startsWith('/panel') ? url.slice(6) || '/' : (url || '/');

  // Laduj menu + kolor przy starcie
  useEffect(() => {
    getMenu().then(data => {
      setMenu(data?.menu ?? []);
      setMenuLoaded(true);
      setCustomPalette(data?.color || null); // T2296: unconditional -- a stale cached hue must not survive a menu with no colour
      setSidebarTone(data?.sidebarTone || null); // T952: unconditional (clearing back to tint must stick)
      storeSidebarTone(data?.sidebarTone || null);
      if (data?.logoUrl) setLogoUrl(data.logoUrl + "?t=" + Date.now());
      setLogoDarkUrl(data?.logoDarkUrl ? data.logoDarkUrl + "&t=" + Date.now() : null);
      setHideLogo(!!data?.hideLogo);
    }).catch(() => {});
  }, []);

  // T849b: in Designer mode load the FULL nav config up front (not lazily on the
  // first right-click), because hidden items are rendered greyed in place and the
  // server menu never carries them. Re-runs when the draft is invalidated (a
  // Setup-modal save fires edablo:menu-changed), so hidden items come straight back.
  useEffect(() => {
    if (editMode && !liveDraft) ensureSidebarDraft().catch(() => {});
  }, [editMode, liveDraft]);

  // Reaktywne otwieranie sekcji przy nawigacji (uwzglednia sekcje systemowe)
  // T2507: `held` = the page on which a section was opened to name a new page in it; the
  // menu reload that follows must not fold it again. Going to another page ends that.
  const held = useRef(null);
  const openSection = id => { held.current = location.pathname; setOpen(id); };
  useEffect(() => {
    if (!displayMenu.length || held.current === location.pathname) return;
    held.current = null;
    const active = displayMenu.find(sec =>
      sec.subsections?.some(s => {
        const n = normUrl(s.url);
        return location.pathname === n || location.pathname.startsWith(n + "/");
      })
    );
    if (active) setOpen(active.id);
  }, [location.pathname, displayMenu]);

  // Odswiezaj menu po zmianach etykiet/kolejnosci
  useEffect(() => {
    const reload = () => getMenu().then(d => {
      setMenu(d?.menu ?? []);
      setMenuLoaded(true);
      setCustomPalette(d?.color || null); // T2296: unconditional (see above)
      setSidebarTone(d?.sidebarTone || null); // T952: unconditional (clearing back to tint must stick)
      storeSidebarTone(d?.sidebarTone || null);
      setLogoUrl(d?.logoUrl ? d.logoUrl + "?t=" + Date.now() : null);
      setLogoDarkUrl(d?.logoDarkUrl ? d.logoDarkUrl + "&t=" + Date.now() : null);
      setHideLogo(!!d?.hideLogo);
    }).catch(() => {});
    window.addEventListener("edablo:menu-changed", reload);
    return () => window.removeEventListener("edablo:menu-changed", reload);
  }, []);

  // Zastosuj nowy kolor od razu (live preview)
  useEffect(() => {
    const apply = e => setCustomPalette(e.detail);
    window.addEventListener("edablo:color-changed", apply);
    return () => window.removeEventListener("edablo:color-changed", apply);
  }, []);

  // T952: sidebar tone live preview (detail: 'tint' | 'dark'). Same rule as the
  // accent above -- state only, never the boot cache, so a cancelled preview
  // can't poison the next load.
  useEffect(() => {
    const apply = e => setSidebarTone(e.detail ?? null);
    window.addEventListener("edablo:tone-changed", apply);
    return () => window.removeEventListener("edablo:tone-changed", apply);
  }, []);

  // Zastosuj nowe logo od razu (live preview)
  useEffect(() => {
    const apply = e => { setLogoUrl(e.detail.logoUrl ?? null); if ('logoDarkUrl' in e.detail) setLogoDarkUrl(e.detail.logoDarkUrl ?? null); setHideLogo(!!e.detail.hideLogo); };
    window.addEventListener("edablo:logo-changed", apply);
    return () => window.removeEventListener("edablo:logo-changed", apply);
  }, []);

  useEffect(() => { if (collapsed) { setOpen(null); } }, [collapsed]);

  // T1684: the app-wide accent is NO LONGER applied from here. A navigation
  // component owning an application-wide colour meant that unmounting it (kiosk)
  // left the accent to boot alone, and boot reads a cache this effect was the
  // only writer of. Ownership moved to `useAccentTheme`, mounted by Layout.
  // What stays below is the sidebar's OWN chrome, which keeps the SIDEBAR hue --
  // one tone per world, deliberately not re-coupled to the app accent.

  const toggle = id => { if (!collapsed) setOpen(p => p===id ? null : id); };

  return (
    <nav data-app-sidebar className="h-full flex flex-col flex-shrink-0 overflow-hidden transition-all duration-200"
      style={{ width:collapsed?56:224, background:palette.bg, borderRight:`1px solid ${palette.border}` }}>

      {/* Naglowek */}
      <div className="flex items-center flex-shrink-0" style={{
        minHeight:52, borderBottom:`1px solid ${palette.border}`,
        padding:collapsed?"0 4px":"0 8px", justifyContent:collapsed?"center":"flex-start",
      }}>
        {!collapsed && (
          <div className="flex-1 flex items-center overflow-hidden px-1">
            {!hideLogo && (
              (() => {
                // T2420: one pick rule shared with the Setup previews; works with
                // either file alone (light only, dark only, or both).
                const pick = pickSidebarLogo(logoUrl, logoDarkUrl, darkChrome);
                return pick
                  ? <img src={pick.url} alt="Logo" style={{ height:38,width:"auto",maxWidth:"100%",objectFit:"contain", ...pick.style }} />
                  : <BrandLogo height={34} dark={darkChrome} />;
              })()
            )}
          </div>
        )}
        {onToggle && (
          <button onClick={onToggle} title={collapsed ? tc('chrome.menuExpand') : tc('chrome.menuCollapse')}
            className="rounded-lg p-1.5 transition-colors flex-shrink-0"
            style={{ color:palette.text, opacity: darkChrome ? 0.55 : 0.75 }}
            onMouseEnter={e=>{e.currentTarget.style.background=palette.hover;e.currentTarget.style.opacity=1;}}
            onMouseLeave={e=>{e.currentTarget.style.background="transparent";e.currentTarget.style.opacity=darkChrome?0.55:0.75;}}>
            {collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
          </button>
        )}
        {onClose && !onToggle && (
          <button onClick={onClose} aria-label="Close menu" className="ml-auto p-2 rounded-lg" style={{ color:palette.active }}><X size={20} /></button>
        )}
      </div>

      {/* Nawigacja */}
      <SidebarNav menu={displayMenu} open={open} toggle={toggle} openSection={openSection}
        collapsed={collapsed} location={location} onClose={onClose} C={palette}
        editMode={editMode && !draftConfig} />

      {/* Edit-sidebar shortcut — owner edit mode (T57: real owner role, not dev host) */}
      {editMode && !collapsed && (
        <div style={{ padding:"4px 8px 4px", display:"flex", alignItems:"center", gap:4 }}>
          <button onClick={() => window.dispatchEvent(new CustomEvent("edablo:open-sidebar-setup"))} title="Edit sidebar"
            data-tour="sidebar-edit"
            style={{ padding:"5px 8px",border:"none",borderRadius:'calc(8px * var(--radius-factor, 1))',
              background:"transparent",cursor:"pointer",display:"flex",alignItems:"center",
              color:palette.text }}
            onMouseEnter={e=>e.currentTarget.style.background=palette.hover}
            onMouseLeave={e=>e.currentTarget.style.background="transparent"}>
            <SquarePen size={14} style={{opacity:0.55}} />
          </button>
        </div>
      )}

      <SidebarFooter user={user} collapsed={collapsed} C={palette} menu={menu} />

    </nav>
  );
}
