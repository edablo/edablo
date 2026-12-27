// SPDX-License-Identifier: AGPL-3.0-or-later
// App.jsx
// All pages use Interface Builder (InterfacePage).
// Only /login is a dedicated route. Everything else loads InterfacePage.

import { BrowserRouter, Routes, Route, Navigate, useNavigate, useLocation } from "react-router-dom";
import { useEffect } from "react";
import { getMenu } from "./api/system";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { DraftProvider } from "./context/DraftContext";
import { PreviewProvider } from "./context/PreviewContext";
import Layout from "./components/Layout";
import Spinner from "./components/Spinner";
import { notPreviewing } from "./utils/roles";
import { loginPathFor, safeNext } from "./state/loginReturn";
import { Suspense } from "react";
import lazyWithReload from "./utils/lazyWithReload";
import Login from "./pages/Login";
import TwoFactorGate from "./components/TwoFactorGate";   // T2365
import InterfacePage from "./pages/InterfacePage";
// T1591: the WORKSPACE pages are owner-only ROUTES, and a route is the one
// boundary where the cut is unambiguous -- a reader never navigates here, so the
// code has no business in the chunk that paints their first page. Measured
// before the change: the designer/admin surface (config panel, automations,
// webhooks, recovery, snapshots, icon search) sat in a 1231 kB chunk that
// index.html preloaded for everyone.
//
// lazyWithReload rather than React.lazy (T1138): a deploy replaces dist wholesale,
// so a tab open across one asks for a chunk name that no longer exists.
const InvitePage = lazyWithReload(() => import('./pages/InvitePage'), 'invite');   // T2647
const PublicFormPage = lazyWithReload(() => import('./pages/PublicFormPage'), 'publicform');   // T2647
const RawDataPage = lazyWithReload(() => import('./pages/RawDataPage'), 'rawdata');
const AutomationsPage = lazyWithReload(() => import('./pages/AutomationsPage'), 'automations');
const WebhooksPage = lazyWithReload(() => import('./pages/WebhooksPage'), 'webhooks');
const UsersPage = lazyWithReload(() => import('./pages/UsersPage'), 'users');
const ApiAccessPage = lazyWithReload(() => import('./pages/ApiAccessPage'), 'apiaccess');
const RolesPage = lazyWithReload(() => import('./pages/RolesPage'), 'roles');
const AiSettingsPage = lazyWithReload(() => import('./pages/AiSettingsPage'), 'aisettings');   // T1805
const IntegrationsPage = lazyWithReload(() => import('./pages/IntegrationsPage'), 'aisettings');   // T1805
const AiProposalsPage = lazyWithReload(() => import('./pages/AiProposalsPage'), 'aiproposals');   // T2073
const AiProposalPage = lazyWithReload(() => import('./pages/AiProposalPage'), 'aiproposal');   // T2073
const UsagePage = lazyWithReload(() => import('./pages/UsagePage'), 'usage');   // T723 S8
const SnapshotsPage = lazyWithReload(() => import('./pages/SnapshotsPage'), 'snapshots');
const MyCopyPage = lazyWithReload(() => import('./pages/MyCopyPage'), 'my-copy');   // T2436
const RecoveryPage = lazyWithReload(() => import('./pages/RecoveryPage'), 'recovery');
const CustomersPage = lazyWithReload(() => import('./pages/CustomersPage'), 'customers');
import { DbHealthProvider } from "./context/DbHealthContext";
import { ThemeProvider } from "./context/ThemeContext";
import DbOfflineOverlay from "./components/DbOfflineOverlay";
import KioskSaveFailureBanner from "./components/KioskSaveFailureBanner";   // T1698 (c)
import MaintenanceBanner from "./components/MaintenanceBanner";   // T1993
import ForceReloadOverlay from "./components/ForceReloadOverlay";
import UpdateToast from "./components/UpdateToast";

function FirstPageRedirect() {
  const { user } = useAuth();
  const navigate  = useNavigate();
  useEffect(() => {
    if (!user) return;
    getMenu().then(menuData => {
      const menu = menuData?.menu ?? [];
      for (const sec of menu) {
        const firstSub = sec.subsections?.[0];
        if (firstSub?.url) {
          const url = firstSub.url.startsWith('/panel')
            ? firstSub.url.slice(6) || '/'
            : firstSub.url;
          if (url !== '/') { navigate(url, { replace: true }); return; }
        }
      }
      // No page found in menu — fall back to /home (renders InterfacePage via '*' route)
      navigate('/home', { replace: true });
    }).catch(() => { navigate('/home', { replace: true }); });
  }, [user]); // eslint-disable-line
  return <Spinner fullscreen />;
}

function Protected({ children }) {
  const { user } = useAuth();
  const location = useLocation();
  if (user === undefined) return <Spinner fullscreen />;
  // T1957: carry the requested URL across the sign-in (a record link from a
  // notification must open the record, not the first menu page).
  if (!user) return <Navigate to={loginPathFor(location.pathname + location.search)} replace />;
  return <TwoFactorGate><Layout>{children}</Layout></TwoFactorGate>;
}

// Workspace (owner-only) pages: Databases, Snapshots, Recovery, Automations,
// Users, Roles. Same auth as Protected, plus a View-As fidelity guard: while the
// owner previews a *role* (view_as non-empty), the previewed user has none of
// these pages, so redirect to their landing — matching the menu, which already
// drops the whole Workspace group while previewing a role (withSystemSections is
// fed `isOwner && notPreviewing`). Live and preview-as-Owner keep view_as empty,
// so notPreviewing stays true and these pages remain reachable, exactly as the
// menu keeps showing them in those modes.
function SystemProtected({ children }) {
  const { user } = useAuth();
  const location = useLocation();
  if (user === undefined) return <Spinner fullscreen />;
  if (!user) return <Navigate to={loginPathFor(location.pathname + location.search)} replace />;
  if (!notPreviewing(user)) return <Navigate to="/" replace />;
  return <TwoFactorGate><Layout>{children}</Layout></TwoFactorGate>;
}

// /login while a session already exists (another tab signed in, or a 401 that
// was only a blink): go where ?next= points rather than to the first page (T1957).
function SignedInLoginRedirect() {
  const location = useLocation();
  const next = safeNext(new URLSearchParams(location.search).get("next"));
  return <Navigate to={next || "/"} replace />;
}

function AppRoutes() {
  const { user } = useAuth();
  return (
    <Routes>
      <Route path="/login" element={
        user ? <SignedInLoginRedirect /> : <Login />
      } />
      {/* T83-S5: the /operator entry point is gone (with OperatorLogin + the
          cross-tenant switcher). Every session is now a plain tenant session
          minted at /login on that tenant's own host. */}
      <Route path="/invite/:token" element={<Suspense fallback={<Spinner />}><InvitePage /></Suspense>} />
      {/* T831: public form (no login) — reached via the short /f/<token> redirect. */}
      <Route path="/f/:token" element={<Suspense fallback={<Spinner />}><PublicFormPage /></Suspense>} />
      <Route path="/" element={
        <Protected><FirstPageRedirect /></Protected>
      } />
      <Route path="/workspace/databases" element={
        <SystemProtected><Suspense fallback={<Spinner />}><RawDataPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/databases/:tableId/*" element={
        <SystemProtected><Suspense fallback={<Spinner />}><RawDataPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/automations" element={
        <SystemProtected><Suspense fallback={<Spinner />}><AutomationsPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/webhooks" element={
        <SystemProtected><Suspense fallback={<Spinner />}><WebhooksPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/users" element={
        <SystemProtected><Suspense fallback={<Spinner />}><UsersPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/api-access" element={
        <SystemProtected><Suspense fallback={<Spinner />}><ApiAccessPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/roles" element={
        <SystemProtected><Suspense fallback={<Spinner />}><RolesPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/ai" element={
        <SystemProtected><Suspense fallback={<Spinner />}><AiSettingsPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/integrations" element={
        <SystemProtected><Suspense fallback={<Spinner />}><IntegrationsPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/usage" element={
        <SystemProtected><Suspense fallback={<Spinner />}><UsagePage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/snapshots" element={
        <SystemProtected><Suspense fallback={<Spinner />}><SnapshotsPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/my-copy" element={
        <SystemProtected><Suspense fallback={<Spinner />}><MyCopyPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/recovery" element={
        <SystemProtected><Suspense fallback={<Spinner />}><RecoveryPage /></Suspense></SystemProtected>
      } />
      <Route path="/workspace/customers" element={
        <SystemProtected><Suspense fallback={<Spinner />}><CustomersPage /></Suspense></SystemProtected>
      } />
      {/* T2073: AI proposal review. Protected, not SystemProtected: the owner
          previews a proposal AS a role (View-As) and must stay on this page. */}
      <Route path="/ai-proposals" element={
        <Protected><Suspense fallback={<Spinner />}><AiProposalsPage /></Suspense></Protected>
      } />
      <Route path="/ai-proposals/:id" element={
        <Protected><Suspense fallback={<Spinner />}><AiProposalPage /></Suspense></Protected>
      } />
      <Route path="*" element={
        <Protected><InterfacePage /></Protected>
      } />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider>
    <DbHealthProvider>
      <DbOfflineOverlay />
      {/* T1698 (c): obok overlayow, a nie w `Layout`.
          ⚠ POPRAWKA WLASNEGO UZASADNIENIA, obalonego pomiarem przy weryfikacji: stalo
          tu „w `Layout` znikalaby, bo kiosk odmontowuje chrome" i to jest NIEPRAWDA.
          Kiosk zdejmuje TOPBAR i SIDEBAR, nie `Layout` -- dowodem jest baner holdu
          `data-kiosk-hold`, ktory renderuje sie wlasnie w `Layout` (l. 177) i na kiosku
          dziala. Powod, ktory zostaje, jest slabszy i uczciwszy: to jest komunikat
          globalny o stanie ZAPISU, tej samej rodziny co `DbOfflineOverlay`, i ma stac
          tam, gdzie stoi rodzina -- a nie zalezec od tego, czy strona ma `Layout`. */}
      <KioskSaveFailureBanner />
      <MaintenanceBanner />{/* T1993: read-only while Baserow restarts */}
      <ForceReloadOverlay />
      <UpdateToast />
      <AuthProvider>
        <DraftProvider>
          <PreviewProvider>
          <BrowserRouter basename="/panel">
            <AppRoutes />
          </BrowserRouter>
          </PreviewProvider>
        </DraftProvider>
      </AuthProvider>
    </DbHealthProvider>
    </ThemeProvider>
  );
}
