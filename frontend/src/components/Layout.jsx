// SPDX-License-Identifier: AGPL-3.0-or-later
// components/Layout.jsx — główny layout: sidebar + topbar + treść
// Desktop: sidebar z przyciskiem collapse (56px/224px)
// Mobile: sidebar jako overlay

import { useState, useEffect, Suspense } from "react";
import lazyWithReload from "../utils/lazyWithReload";
import { useAccentTheme } from '../state/accentTheme';   // T1684
import { useTenantLook } from '../state/tenantLook';     // T1923: tenant corners + font
import { useTheme }    from "../context/ThemeContext";
import { getMenu } from "../api/system";   // T105: single-flight, so this shares the sidebar's fetch
import { useTranslation } from "react-i18next";
import { useAppSSE } from "../hooks/useAppSSE";
import { resumeActiveJobs } from "../state/jobWatcher";   // T1116 S3
import { useFileLinkRenewal } from "../hooks/useFileLinks";   // T2615
import { CONNECTION_RESTORED } from "../hooks/useAppSSE";   // T1116 S6
import Sidebar from "./Sidebar";
import Topbar  from "./Topbar";
import Toast   from "./Toast";
import ActionResultDialog from "./ActionResultDialog";   // T2328
import TableAccessHost from "./rawData/TableAccessHost";   // T2561
import TemplateGallery from "./templates/TemplateGallery";   // T2294: the one template gallery
// T1542: first-run tour (owner only). T2157: its own chunk, mounted only for the
// audience it can speak to -- with `active` false it never showed anything (the
// prefs read and every step wait on it), so not mounting it is the same screen.
const PanelTour = lazyWithReload(() => import("./PanelTour"), "panel-tour");
import { useAuth } from "../context/AuthContext";   // T1542: the tour is owner-only
import { canDesign } from "../utils/roles";          // T1740: which first move the tour offers
import BottomNav from "./BottomNav";   // T1534: the phone's bottom tab bar
import SnapshotBanner from "./SnapshotBanner";
import UpdateAvailableBanner from "./UpdateAvailableBanner";   // T2343
import PublicDemoBanner from "./PublicDemoBanner";   // T2386
import SchemaSaveIndicator from "./SchemaSaveIndicator";   // T192: background schema-save pills
import useEscapeKey from "../hooks/useEscapeKey";
import { getKiosk, subscribeKiosk } from "../state/kioskMode";   // T1534 S3
import useKioskRefresh from "../hooks/useKioskRefresh";   // T1534 S3: timer, hold, Wake Lock
import useBuilderExcursionReturn from "../hooks/useBuilderExcursionReturn";   // T1883
import { useLocation } from "react-router-dom";
import { rememberAwayPage } from "../state/interfaceView";   // T1924
import { isDeviceFrame } from "../state/deviceFrame";   // T2591: no tour inside the device preview
import AiPageHistoryStrip from "./AiPageHistoryStrip";   // T2073: AI changes to this page, with Undo
import AiProposalNotifier from "./AiProposalNotifier";   // T2073: toast when a new AI proposal arrives
import WidgetErrorBoundary from "./WidgetErrorBoundary";   // T2150 (Ś-7)
import { setAssistantOpen } from "./assistant/assistantState";
import AssistantMount from "./assistant/AssistantMount";   // T2108: the "Help me build" side chat; T2149: lazy
import SidebarSetupMount from "./SidebarSetupMount";

// Desktop sidebar collapse persists in sessionStorage so it survives the Layout
// remount that happens when navigating across the Protected <-> SystemProtected
// route boundary (e.g. clicking the Workspace group): the wrapper component type
// changes, React remounts Layout, and a plain useState(false) reset the flag,
// springing an intentionally-collapsed sidebar back open. Persisting it keeps a
// minimized sidebar minimized until the user expands it themselves, and makes the
// Workspace group behave like every other section. Tab-scoped, like the app's other
// UI-state keys (_preview, edablo_iface_mode).
const SIDEBAR_COLLAPSED_KEY = 'edablo_sidebar_collapsed';
const readCollapsed = () => {
  try { return sessionStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1'; } catch { return false; }
};

export default function Layout({ children }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const { user } = useAuth();   // T1542: audience gate for the first-run tour
  useBuilderExcursionReturn();   // T1883: Back to the Start screen undoes its mode switch
  // T1924: where to go when the pill leaves Designer on a Designer-only page.
  const loc = useLocation();
  useEffect(() => { rememberAwayPage(window.location.pathname, window.location.search); }, [loc.key]);
  // T1534 S3: a kiosk is a screen nobody is standing at, so the chrome around the
  // page is not merely unused -- it is a set of controls nobody will ever press,
  // on a wall. The flag lives on the PAGE (the maintainer 2026-09-12; a tenant-wide switch
  // was rejected because it cannot leave one screen in the hall on kiosk while
  // everyone else works normally), so it arrives through the store rather than
  // through props: InterfacePage loads the config, and Layout is its parent.
  const [kiosk, setKioskLocal] = useState(getKiosk);
  useEffect(() => subscribeKiosk(() => setKioskLocal(getKiosk())), []);
  const kioskHold = useKioskRefresh();
  const [sideOpen,  setSideOpen]  = useState(false);          // mobile overlay
  useEscapeKey(() => setSideOpen(false), sideOpen);          // T711: Escape closes the drawer (tablets with a keyboard)
  const [collapsed, setCollapsed] = useState(readCollapsed);  // desktop collapse (persisted)
  const [sidebarDraft, setSidebarDraft] = useState(null);     // live preview from setup modal
  useFileLinkRenewal();   // T2615
  useAppSSE();   // sets up the global SSE stream (app-level events)
  // T1116 S3: a batch write outlives the tab that started it. On mount we pick
  // up anything still running (so the pill reappears after a refresh) and, more
  // importantly, report failures that ended while nobody was watching -- the
  // half of "no silent failure" a toast in a closed tab can never deliver.
  const { t: _tJobs } = useTranslation('table');
  // T1116 S6: and AGAIN whenever the connection comes back. Mount alone left a
  // tab that stayed open through an outage without an answer: its watcher gives
  // up after 5 minutes of failed polls and says `unknown`, while the job's real
  // ending waits unacknowledged in Postgres until someone reloads the page.
  // resumeActiveJobs rate-limits itself, so a stream flapping every 5s costs
  // one request per half-minute.
  useEffect(() => {
    resumeActiveJobs(_tJobs, { force: true });
    const again = () => resumeActiveJobs(_tJobs);
    window.addEventListener(CONNECTION_RESTORED, again);
    return () => window.removeEventListener(CONNECTION_RESTORED, again);
  }, [_tJobs]);

  // T1534: the bottom bar needs the same role-filtered menu the sidebar draws,
  // and getMenu is single-flight + briefly cached (T105), so asking here costs
  // nothing beyond the sidebar's own call. It listens to the same
  // 'edablo:menu-changed' the sidebar does, or the bar would keep yesterday's tabs
  // until a reload -- a setting that appears to do nothing until you refresh is
  // the shape this backlog keeps closing.
  // T1684: the app's accent is owned HERE, not inside Sidebar. Layout survives
  // kiosk mode, which unmounts the navigation chrome; the accent must not.
  const { theme } = useTheme();
  useAccentTheme(theme === 'dark');
  useTenantLook();

  const [menu, setMenu] = useState([]);
  useEffect(() => {
    let alive = true;
    const load = () => getMenu().then(d => { if (alive) setMenu(d?.menu ?? []); }).catch(() => {});
    load();
    window.addEventListener('edablo:menu-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:menu-changed', load); };
  }, []);

  const toggleCollapsed = () => setCollapsed(c => {
    const next = !c;
    try { sessionStorage.setItem(SIDEBAR_COLLAPSED_KEY, next ? '1' : '0'); } catch {}
    return next;
  });

  // T711: h-dvh, not h-screen. 100vh is the LARGE viewport on iOS Safari /
  // Android Chrome, so with a non-scrolling body the bottom ~60-100 px of the
  // inner scroller (and the bottom toasts) sat behind the browser toolbar on
  // every page. dvh tracks the visible height.
  return (
    <div className="flex h-dvh bg-canvas overflow-hidden" style={{"--sb-w":collapsed?"56px":"224px"}}   /* T1496: --topbar-h moved to :root */>

      {/* T1469: with a sidebar of several dozen links, a keyboard user had to tab
          through all of them on every page before reaching the content. This is the
          first focusable thing in the document and stays invisible until it HAS
          focus (sr-only until :focus) -- the standard shape, and it costs a mouse
          user nothing. */}
      <a href="#main-content" data-skip-link="1"
        className="sr-only focus:not-sr-only focus:absolute focus:z-skiplink focus:top-2 focus:left-2 focus:rounded-lg focus:bg-surface focus:text-fg focus:px-3 focus:py-2 focus:shadow-modal focus:outline-none focus:ring-2 focus:ring-accent">
        {tc('chrome.skipToContent')}
      </a>

      {/* Sidebar desktop (md+) — wysuwany */}
      {/* T1534 S3 / T1683 / T1684: UNMOUNTED in kiosk, like the Topbar and
          BottomNav below -- since 4dbd29b5. This note has now been wrong in BOTH
          directions in one evening, so read it rather than trusting a memory of
          it: until 4d5b2811 it forbade exactly the change that is now made.
          THE REASON THIS WAS FORBIDDEN IS GONE. The accent used to be owned by
          `Sidebar`: it was the only caller of applyAccentTheme, and the
          localStorage bootAccentTheme reads was written by that same component.
          Unmounting it therefore left a fresh profile -- a wallboard, the machine
          nobody logs into twice -- rendering in the default orange, with the
          symptom pointing at accentTheme.js rather than at kiosk.
          Ownership now lives in `useAccentTheme`, mounted a few lines above,
          which survives kiosk. `frontend/scripts/test_accent_ownership.cjs` is
          what keeps it there: it fails if the sidebar ever applies or persists
          the accent again, or if a second caller appears.
          So unmounting this the way the Topbar and BottomNav below already are
          IS now safe -- and done, below, which is why this note stays: it is the
          record of why the three lines disagreed for a day, not a to-do. The
          second reason to unmount rather than hide: a node hidden by a class is
          still found by document.querySelector, and that is exactly how the
          first-run tour came to point at a sidebar on an unattended screen
          (T1682). Hiding satisfies the eye; unmounting satisfies the DOM. */}
      {!kiosk.enabled && (
      <div className="hidden md:flex flex-shrink-0">
        <Sidebar
          collapsed={collapsed}
          onToggle={toggleCollapsed}
          draftConfig={sidebarDraft}
        />
      </div>
      )}

      {/* Sidebar mobile — overlay */}
      {sideOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex" role="dialog" aria-modal="true" aria-label="Menu">
          <div className="absolute inset-0 bg-backdrop"
               onClick={() => setSideOpen(false)} />
          <div className="relative z-10 flex-shrink-0">
            <Sidebar onClose={() => setSideOpen(false)} />
          </div>
        </div>
      )}

      {/* Główna treść */}
      <div className="flex-1 flex flex-col overflow-hidden min-w-0">
        {!kiosk.enabled && <Topbar onMenuClick={() => setSideOpen(true)} />}

        <SnapshotBanner />
        <PublicDemoBanner />{/* T2386: the public demo resets every night */}
        {!kiosk.enabled && <UpdateAvailableBanner />}{/* T2343: self-hosted only */}
        {!kiosk.enabled && <AiPageHistoryStrip />}

        {/* T875: the new-version hint is a bottom toast (UpdateToast), rendered globally
            in App.jsx next to ForceReloadOverlay - no longer a Topbar pill or a banner.
            No forced timed reload: the user refreshes from the toast, or the new build
            lands on the next natural reload / app open. */}

        {/* T711: overscroll-contain — on Chrome Android a downward swipe on a
            page already at scroll-top otherwise chains to the root and fires
            pull-to-refresh, reloading the SPA mid-task. */}
        {/* T1534 S3: a held kiosk looks EXACTLY like a broken one -- that is why
            the maintainer rejected the silent hold. Above <main> rather than inside it, so
            it cannot be scrolled away from on a screen nobody is touching. */}
        {kioskHold.announce && (
          <div data-kiosk-hold role="status"
               className="flex-shrink-0 px-4 py-2 text-xs text-fg-2 bg-accent-tint/20 border-b border-line">
            Auto-refresh paused - this page has unsaved changes. It resumes when you save or discard them.
          </div>
        )}
        <main id="main-content" className="flex-1 overflow-y-auto overscroll-y-contain">
          <WidgetErrorBoundary variant="page" widgetType="route" widgetId={loc.pathname} resetKeys={[loc.pathname]}>
            {children}
          </WidgetErrorBoundary>
        </main>

        {/* T1534: INSIDE the content column and AFTER <main>, so the bar is a
            sibling of the scroller rather than an overlay on top of it. A fixed
            bar would sit over the last row of every list and need a matching
            bottom padding somewhere else to compensate -- two numbers that drift
            apart. As a flex sibling it simply takes its ~46px and the scroller
            gets the rest, which is also what makes `h-dvh` keep working.
            Renders nothing when no entry is flagged, so a tenant that never
            configured it sees exactly what it saw before. */}
        {!kiosk.enabled && <BottomNav menu={menu} />}
      </div>

      {/* T192: background conditional-rollup saves — fixed bottom-right pills,
          global so a save survives closing the field editor and navigating. */}
      <SchemaSaveIndicator />

      <Toast />
      <TableAccessHost />   {/* T2561: "Who can see this table", opened from anywhere */}
      <ActionResultDialog />   {/* T2328: n8n action results that stay until closed */}
      {/* T2150 (Ś-7): both float over the whole app, so a render throw in either
          used to reach the root boundary and take the open form with it. */}
      <WidgetErrorBoundary variant="silent" widgetType="ai_proposal_notifier" widgetId="notifier">{!isDeviceFrame() && <AiProposalNotifier />}</WidgetErrorBoundary>
      {!kiosk.enabled && (
        <WidgetErrorBoundary variant="panel" widgetType="assistant_panel" widgetId="assistant" label="The assistant couldn't load" retryLabel="Reload panel" note="The page and any open form are untouched." onClose={() => setAssistantOpen(false)}>
          <AssistantMount />
        </WidgetErrorBoundary>
      )}
      <SidebarSetupMount onDraftChange={setSidebarDraft} />
      {/* T2294: mounted once, opened by 'edablo:open-template-gallery' from the Start
          screen tile and from Sidebar Setup -- one place that applies a template. */}
      <TemplateGallery />
      {/* T1542: mounted HERE, in the shell, rather than in InterfacePage -- that
          file sits at 900/900 with its component at 841/841, so a line there would
          force a split for a mount point. The tour needs the shell to exist, which
          is exactly what this component is. Audience gate is the OWNER flag: the
          tour teaches the panel to the person who just got one. */}
      {/* T1682: and NOT on a screen with nobody standing at it. `kiosk.enabled` is
          already in scope above for the chrome, so this costs nothing.
          ⚠ This is NOT the same decision as the visibility filter inside the tour,
          and the two are not two copies of one rule: that one decides WHICH STEPS
          are pointable (never at an element the reader cannot see, on any surface);
          this one decides WHETHER THE TOUR MAY RUN AT ALL. A future anchor that is
          genuinely visible in kiosk would pass the first and must still fail this. */}
      {/* T1740: the capability decides WHICH first move the tour teaches -- the
          mode pill for an owner who has it, "turn on Designer" for one who does
          not (a tenant provisioned before T1739). The audience test stays here,
          outside the component, as it was. */}
      {user?.role === 'owner' && !kiosk.enabled && !isDeviceFrame() && (
        <Suspense fallback={null}><PanelTour active designer={canDesign(user)} /></Suspense>
      )}
      {/* T83-S5: ProvisionTenantModal (operator "create tenant") removed — the
          Customers tab in the edablo tenant owns customer creation now. */}
    </div>
  );
}
