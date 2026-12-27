// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Topbar.jsx
import { canDesign, notPreviewing, canDevelop, canEditInterface } from '../utils/roles';
import { useEffect, useState, Suspense } from "react";
import { setPagePath } from "../state/pageActions";   // T745: breadcrumb -> printout header
import { useLocation }         from "react-router-dom";
import { getMenu, peekMenu } from "../api/system";
import { withSystemSections, shouldShowWorkspace, isManagementTenant, isSingleMode, manyCompanies, installationOptions, hasVisibleClientSections } from "../config/systemSections";
import SvgIcon               from "./IconPicker/SvgIcon";
import { useAuth }             from "../context/AuthContext";
import { usePreview }          from "../context/PreviewContext";
import { Menu, Undo2, Redo2, SlidersHorizontal } from 'lucide-react';
import DesignerLayoutTools from './DesignerLayoutTools';   // T2223: lock / guides / overlay-width reset
import ThemePicker from './ThemePicker';
import GlobalSearch from './GlobalSearch';
import NotificationsPanel from './NotificationsPanel';
import HealthPill from './HealthPill';
import BetaChannelControls from './BetaChannelControls';
import HelpPanel from './HelpPanel';
import AssistantButton from './assistant/AssistantButton';   // T2108: "Help me build", self-gated (designer, not View-As, AI on)
import lazyWithReload from '../utils/lazyWithReload';
// T2157: the developer-only dev stats pill is its own chunk, fetched the first
// time canDev/betaDevTools lets it render.
const DevStatsPill   = lazyWithReload(() => import('./DevStatsPill'), 'dev-stats');
import ViewAsMenu from './ViewAsMenu';
import DevicePreviewButton from './DevicePreviewButton';   // T2591
import { undoStore, useUndoState } from '../state/undoStore';
import UndoHistoryMenu from './UndoHistoryMenu';
import { useDbHealth } from '../context/DbHealthContext';
import { useTranslation } from 'react-i18next';
import { lazyDialog } from './lazyPart';
const InterfacePublishControls = lazyDialog(() => import('./InterfacePublishControls'), 'publishcontrols');   // T2647: Designer only
const DisplaySettingsModal = lazyDialog(() => import('./DisplaySettingsModal'), 'displaysettings');   // T2647

function findBreadcrumb(menu, pathname) {
  let best = null;
  for (const sec of menu) {
    for (const s of (sec.subsections ?? [])) {
      if (pathname === s.url || pathname.startsWith(s.url + "/")) {
        if (!best || s.url.length > (best.sub?.url?.length ?? 0)) {
          best = { sec, sub: s };
        }
      }
    }
  }
  return best;
}

export default function Topbar({ onMenuClick }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const location          = useLocation();
  const { user }          = useAuth();
  const [crumb, setCrumb] = useState(null);

  // T745: publish the breadcrumb so a printout can say where it came from.
  useEffect(() => {
    setPagePath(crumb ? [crumb.sec?.label, crumb.sub?.label].filter(Boolean).join(' / ') : '');
  }, [crumb]);
  // T998 S2 layout lock, layout guides, T113 overlay-width reset: their state and
  // buttons live in DesignerLayoutTools (T2223).
  // T979: dev-only quick access to Display parameters (shadows/text/icon sliders,
  // T975) straight from the Topbar, gated same as the other dev-lab icons below
  // (canDev || betaDevTools). The ThemePicker's own "Display parameters" row
  // stays as-is, visible to everyone -- the maintainer's explicit call, not touched here.
  const [displayOpen, setDisplayOpen] = useState(false);
  const isOwner = user?.real_role === "owner";
  const canDev  = canDevelop(user);   // T63: developer capability AND dev tenant (gates the code-lab)
  // T84 (beta dev-tools): on the BETA build of a client tenant the normal canDev is
  // false (is_dev_tenant is false off the dev host), so the developer tools
  // (Display parameters, stats pill) hide. We surface them on beta for the platform dev.
  //   channel === 'beta' -> served by the DEV build (router_health PANEL_ENV); the
  //   `developer` flag keeps it to the platform dev (a client owner never carries it).
  // Matching authority lives in the backend gate (permissions.can_develop beta branch);
  // this is only what to SHOW. previewing still hides them (handled at each call site).
  // NOTE: hardwired (no Ctrl+Shift+D toggle) per the maintainer — disable when real clients
  // arrive by dropping the `developer` flag from the account, or re-adding the reveal.
  const { channel } = useDbHealth() ?? {};
  const betaDevTools = channel === 'beta' && isOwner && !!user?.developer;
  const { previewMode, setPreviewMode } = usePreview() ?? {};
  // T57: interface-edit affordances (widget outlines, modal-width reset, ViewAsMenu
  // full-edit state) follow the REAL owner role (View-As ignored), domain-agnostic.
  // T63-S2: design affordances (gear/edit chrome) follow the `designer` capability,
  // not owner-only. The code-lab tools ALSO hide while previewing (T62 follow-up):
  // "preview = preview" — a designer in View-As sees exactly the target's topbar;
  // only the ViewAsMenu stays as the escape hatch out of preview.
  const editMode = canEditInterface(user, previewMode);
  // True whenever the owner is previewing (a role via view_as, or the local
  // previewMode toggle). Exact negation of editMode's "not previewing" part, so
  // it tracks the same signal that already hides the widget-outline button.
  const previewing = !!previewMode || !notPreviewing(user);
  const { canUndo, canRedo } = useUndoState();

  useEffect(() => {
    // Match the sidebar: the owner-only Workspace group follows shouldShowWorkspace
    // (hidden while previewing a role, and in Live for a designer -- unless the tenant
    // has no client sections at all, T1739), so a breadcrumb resolves only when shown.
    const resolve = data => {
      const showWs = shouldShowWorkspace({ isOwner, isDesigner: canDesign(user), previewMode, previewingRole: !notPreviewing(user), hasClientSections: hasVisibleClientSections(data?.menu ?? []) });
      // T1151: showWs no longer implies owner, so the management gate and the
      // per-entry split both need isOwner explicitly -- otherwise the breadcrumb
      // would resolve for entries the sidebar does not offer this user.
      setCrumb(findBreadcrumb(withSystemSections(data?.menu ?? [], showWs, showWs && isOwner && isManagementTenant(user), isOwner, canDesign(user), isSingleMode(user), manyCompanies(user), installationOptions(user)), location.pathname));    };
    // Seed synchronously from the last-known menu so a Topbar remount (per-route in
    // App.jsx) never blanks the breadcrumb while getMenu() refreshes — parity with
    // the Sidebar menu seed.
    const cached = peekMenu();
    if (cached) resolve(cached);
    let alive = true;
    const load = () => getMenu().then(d => { if (alive) resolve(d); }).catch(() => {});
    load();
    // T2494: a page renamed or moved to another section keeps its URL, so the path
    // here went on showing the old section and name until the next navigation.
    window.addEventListener('edablo:menu-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:menu-changed', load); };
  }, [location.pathname, isOwner, user, previewMode]);



  return (
    <>
      {/* T2223: the bar WRAPS instead of running off the right edge. A phone
          (and any touch screen: index.css gives every topbar button 40 px) could
          not reach the mode pill, Publish or the beta badge -- measured on beta at
          900 px with a mouse and at 1440 px with a finger, the last controls sat
          past the viewport with no scroll. Below md the bar is two rows on
          purpose: row 1 = menu, where you are, Publish, beta; row 2 = the mode
          pill and the tools (it wraps once more if a developer's full set does
          not fit). From md up the tools wrapper is `display: contents`, so on a
          desktop that fits the order and spacing are exactly what they were;
          wrapping only happens where the row would otherwise be cut off. */}
      <header data-app-topbar className="relative bg-surface border-b border-line px-2 sm:px-4 py-1 flex flex-wrap items-center gap-1.5 sm:gap-3 gap-y-1 sm:gap-y-1 flex-shrink-0"
              style={{ minHeight: 52 }}>

        {/* Hamburger */}
        <button
          onClick={onMenuClick}
          className="md:hidden p-1.5 text-fg-muted hover:text-fg rounded-lg hover:bg-surface-2"
          aria-label={tc('chrome.openMenu')}
        >
          <Menu size={20} />
        </button>

        {/* Breadcrumb */}
        {crumb && (
          // T2223: overflow-hidden, so a squeezed crumb never paints its flex-shrink-0
          // section icon over a neighbour (it used to land on undo/redo). Below md it
          // shares row 1 with the mode pill + Publish and gives way to them (min-w-0,
          // the title truncates); from md up a 6rem floor makes the bar wrap first.
          <nav className="flex items-center gap-1.5 text-xs min-w-0 md:min-w-[6rem] overflow-hidden flex-1">
            <SvgIcon id={crumb.sec.icon} size={16} className="flex-shrink-0 [&>svg]:w-4 [&>svg]:h-4 text-fg-muted" />
            <span className="text-fg-muted truncate hidden sm:block">{crumb.sec.label}</span>
            <span className="text-fg-muted hidden sm:block">/</span>
            {crumb.sub.icon && <SvgIcon id={crumb.sub.icon} size={16} className="flex-shrink-0 [&>svg]:w-4 [&>svg]:h-4 text-fg-muted" />}
            <span className="text-fg font-medium truncate">{crumb.sub.label}</span>
          </nav>
        )}
        {!crumb && <div className="flex-1"/>}

        {/* T2223: row 2 below md (basis-full forces the break, order-2 puts it
            after the row-1 items). md+ = `contents`: its children are the bar's own
            flex items again, so the md:order-* below restore the desktop order
            Publish -> mode pill -> beta at the right end. */}
        <div data-topbar-tools className="max-md:order-2 max-md:basis-full max-md:flex max-md:flex-wrap max-md:items-center max-md:gap-1 md:contents">


        {/* Global session Undo / Redo (all data edits this session).
            T711: below `sm` the two buttons hide and only the history chevron
            stays -- its rows undo/redo the same stack. Measured 2026-09-02 at
            390 px: the icon cluster left the breadcrumb 21 px, so the page
            title read "P..". */}
        <div className="flex items-center gap-0.5 flex-shrink-0">
          <button onClick={() => undoStore.undo()} disabled={!canUndo}
            title={tc('chrome.undoLast')} aria-label={tc('chrome.undoLastAria')}
            className={'hidden sm:inline-flex p-1.5 rounded-lg transition-colors ' + (canUndo ? 'text-fg hover:bg-surface-2' : 'text-fg-faint opacity-40 cursor-default')}>
            <Undo2 size={16} />
          </button>
          <button onClick={() => undoStore.redo()} disabled={!canRedo}
            title={tc('chrome.redoTitle')} aria-label={tc('chrome.redoAria')}
            className={'hidden sm:inline-flex p-1.5 rounded-lg transition-colors ' + (canRedo ? 'text-fg hover:bg-surface-2' : 'text-fg-faint opacity-40 cursor-default')}>
            <Redo2 size={16} />
          </button>
          <UndoHistoryMenu />
        </div>

        <GlobalSearch />
        {/* T49 S3: the notification bell — every user has their own inbox, so this
            is NOT gated on a role or capability (unlike the code-lab icons below).
            Stays visible while previewing: notifications are addressed to the REAL
            logged-in user, and View-As is a UI preview, not an identity switch. */}
        <NotificationsPanel />
        {/* T1149: Health Center — "something is broken and here is where".
            Deliberately NOT wrapped in `!previewing` like the icons below: this
            must be readable in LIVE, which is the entire point (T694 could only
            be seen from inside Raw Data with Designer on — by someone who had
            therefore already gone looking). Its own gate lives in
            useFieldIssues (canDesign && notPreviewing), so under View-As of a
            business role it renders null instead of showing that role a signal
            it will never have. */}
        {/* T1346: the two developer diagnostics ride only on lg+ -- on an iPad in portrait
            (768 px) they were the last 67 px the topbar could not fit. */}
        <div className="hidden lg:contents"><HealthPill /></div>
        {/* T1747 (was T973/T63): NO gate here any more. The guide is for every
            signed-in role -- a Technician who cannot look up how to filter a
            table asks the owner instead -- and the assistant inside decides its
            own audience (canDesign), mirroring the server's own gate rather than
            guessing at it. The old `editMode` test is what made a non-owner
            designer meet a 403 that read "Owner only". */}
        <HelpPanel /><AssistantButton />

        {/* T261: page-level copy-link / print / PDF moved OUT of the Topbar into
            the page's own header row (InterfacePage view-tabs bar). The Topbar is
            app chrome; those three act on the document on screen. */}

        {/* T209: appearance picker popover (Light / Dark / Black / Navy)
            replaced the blind light-dark toggle. */}
        <ThemePicker />

        {/* T83-S5: the operator "enter as dev" tenant switcher lived here. It is
            gone along with the operator session -- a session can no longer act on
            any tenant but its own. Customer management = Customers tab (edablo). */}

        {/* T63: topbar tools are CAPABILITY-gated, not owner-gated. Owner is a
            data/admin role and grants itself design/develop in User accounts.
            Display parameters + stats pill = developer (canDev); pill + Publish =
            designer (canDesign). Each item keeps its own capability gate below. */}
            {/* T979: Display parameters shortcut — developer / beta gate,
                opens DisplaySettingsModal directly. */}
            {(canDev || betaDevTools) && !previewing && <button
              onClick={() => setDisplayOpen(true)}
              title="Display parameters"
              className="p-1.5 text-fg-muted hover:text-fg hover:bg-surface-2 rounded-lg flex-shrink-0 flex items-center justify-center"
            >
              <SlidersHorizontal size={16} />
            </button>}
            <DesignerLayoutTools editMode={editMode} />

            {/* T989/T1011: live server telemetry pill (pool / RSS / p95 + popover) —
                same dev/beta CAPABILITY gate as the code-lab icons above, but
                T993: deliberately NOT hidden while previewing. Everything else
                here obeys "previewing = see exactly what the target role sees"
                because it ACTS on the panel and would leak a control into a
                preview. This pill observes the MACHINE, not the page: it is
                not tenant interface content, and watching it is exactly what a
                developer wants to do while using the panel as a user (Live) or
                as a role (View-As) — which previously meant sitting in the
                Designer, where a stray touch drags widgets. The previewed role
                still cannot reach it: (canDev || betaDevTools) is untouched.
                T1011: moved from next to Backlog to here — right before Publish,
                after the outline toggle — per the maintainer (screenshot with arrows). */}
            {(canDev || betaDevTools) && <div className="hidden lg:contents"><Suspense fallback={null}><DevStatsPill /></Suspense></div>}

        </div>{/* /data-topbar-tools (T2223) */}

            {/* T2223 (the maintainer, variant A): the mode pill sits in ROW 1 on a phone,
                right side, just left of Publish -- mirroring the desktop. DOM order
                gives that below md; md:order-2 = right after Publish (md:order-1) on
                a desktop, where it always was. It carries the beta entry
                (right-click / long-press on the active Designer segment). */}
            {canDesign(user) && <div className="flex-shrink-0 md:order-2 flex items-center gap-1 empty:hidden"><DevicePreviewButton /><ViewAsMenu user={user} setPreviewMode={setPreviewMode} /></div>}

            {/* T69/T63: interface Publish (draft -> live) = DESIGNER power
                (publishes layouts/interface for the designer's own tenant).
                Self-gated (designer + interface_namespaced) -> null for flat
                tenants. Hidden while previewing (Live/View-As).
                T2223: row 1 on a phone; md:order-1 keeps it before the mode
                pill on a desktop; empty:hidden so a flat tenant (null) adds no
                extra gap. */}
            {editMode && <div className="flex-shrink-0 md:order-1 empty:hidden"><InterfacePublishControls /></div>}

            {/* T67/T63: the unified interface MODE pill [Live | View-As | Designer]
                is rendered at the start of the tools wrapper above (T2223) --
                same gate, canDesign(user). */}
            {/* T84: beta indicator -- icon-only, orange (#f47c20 pinned), far right after mode pill.
                T2223: md:order-3 = still last on a desktop; row 1 on a phone. */}
            <BetaChannelControls className="md:order-3" />
      </header>

      {displayOpen && <DisplaySettingsModal onClose={() => setDisplayOpen(false)} />}
    </>
  );
}
