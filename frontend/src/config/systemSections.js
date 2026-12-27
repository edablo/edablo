// SPDX-License-Identifier: AGPL-3.0-or-later
// config/systemSections.js
// PRODUCT navigation chrome (the "Workspace" group) — shipped in code, identical
// for every tenant, delivered via git/deploy. This is the half the developer owns.
// The OTHER half — each client's own sections — lives in their per-tenant
// sidebar_config/full_config.json (gitignored, owner-editable, never in git).
//
// The sidebar menu API (/api/config/menu) returns CLIENT sections only. Sidebar.jsx
// and Topbar.jsx merge these system sections onto the END of that list (owner only)
// via withSystemSections(). SidebarNav already draws a divider before any section
// flagged system:true, so this group renders below the client sections and expands
// downward like any other section.
//
// Shape mirrors the built menu (subsections, not subs). Icons are lucide names.

export const SYSTEM_SECTIONS = [
  {
    id: 'sys_workspace',
    label: 'Workspace',
    icon: 'LayoutGrid',         // section icon (lucide)
    color: null,
    // T929: owner-only spelled the canonical way. Naming 'owner' INSIDE visibleTo
    // is the pre-T920 dialect the role strip no longer speaks (it draws owner as
    // a separate locked chip and stores business slots only), and it was the last
    // copy of that dialect left in code. Same gate either way -- canSeeByPerms
    // short-circuits on the owner role -- and the call site gates on isOwner too.
    visibleTo: [],
    ownerOnly: true,
    hidden: false,
    system: true,
    subsections: [
      // T2018: designerOnly -- Raw Data is a BUILDER surface (useRawAccess), the
      // only entry here an owner WITHOUT Designer cannot open. See workspaceSubsections.
      { id: 'sys_rawdata', designerOnly: true, label: 'Databases', icon: 'Database', url: '/workspace/databases', visibleTo: null, hidden: false },
      { id: 'sys_snapshots',   label: 'Snapshots',   icon: 'Archive',  url: '/workspace/snapshots',   visibleTo: null, hidden: false },
      // T2436: owner only, like /api/copies. In every edition: a customer's copy is theirs.
      { id: 'sys_my_copy', ownerOnly: true, label: 'My copy', icon: 'HardDriveDownload', url: '/workspace/my-copy', visibleTo: null, hidden: false },
      // T2356: platformOnly -- Recovery restores from our host's backups; a self-hosted
      // installation has backup.sh / restore.sh instead, and /api/recovery answers 404.
      { id: 'sys_recovery', ownerOnly: true, platformOnly: true, installationOption: 'recovery', label: 'Recovery',    icon: 'LifeBuoy', url: '/workspace/recovery',    visibleTo: null, hidden: false },
      { id: 'sys_automations', label: 'Automations', icon: 'Zap',      url: '/workspace/automations', visibleTo: null, hidden: false },
      { id: 'sys_webhooks',    label: 'Webhooks',    icon: 'Webhook',  url: '/workspace/webhooks',    visibleTo: null, hidden: false },
      { id: 'sys_api_tokens', ownerOnly: true,  label: 'API access',  icon: 'KeyRound', url: '/workspace/api-access',   visibleTo: null, hidden: false },
      { id: 'sys_users', ownerOnly: true,       label: 'Users',       icon: 'Users',    url: '/workspace/users',       visibleTo: null, hidden: false },
      { id: 'sys_roles', ownerOnly: true,       label: 'Roles',       icon: 'Tags',     url: '/workspace/roles',       visibleTo: null, hidden: false },
      // T1805: added LAST on purpose -- the eight above are where owners already
      // reach by muscle memory, and AI is a setting you visit twice, not a surface
      // you work in. ownerOnly matches the route's server-side gate exactly
      // (router_ai.require_owner): chrome that offers a page the API refuses is
      // worse than no chrome at all.
      { id: 'sys_ai', ownerOnly: true,          label: 'AI',          icon: 'Sparkles', url: '/workspace/ai',          visibleTo: null, hidden: false },
      // T723 S8: the customer's own "used of allotted". ownerOnly matches the
      // route's gate (router_usage.require_owner): plan and limits are the
      // commercial side of the workspace, next to Users and API access.
      // T2150 (Ś-5): the door to /ai-proposals. Until now the only way in was a toast
      // that lasts seconds, so a proposal filed while nobody watched was never seen.
      // NOT ownerOnly: the route is Protected and the notifier already serves every
      // designer (canDesign), so a designer window like Automations.
      // `badge` names the store SidebarNav reads for the waiting count.
      { id: 'sys_ai_proposals', badge: 'aiProposals', label: 'AI proposals', icon: 'ClipboardCheck', url: '/ai-proposals', visibleTo: null, hidden: false },
      // T2338: platformOnly -- plans and limits do not exist in a self-hosted
      // installation (EDABLO_MODE=single), where /api/usage answers 404.
      // T2358: multiTenant -- it exists wherever there are plans, so also in a self-hosted
      // installation for many companies (Recovery, the other platformOnly entry, does not).
      { id: 'sys_usage', ownerOnly: true, platformOnly: true, multiTenant: true, label: 'Usage',       icon: 'Gauge',    url: '/workspace/usage',       visibleTo: null, hidden: false },
      // T2357: singleOnly -- the mirror of platformOnly. Keys of outside services sit in
      // the .env of a self-hosted installation; on our servers they are the platform's,
      // and /api/integrations answers 404.
      { id: 'sys_integrations', ownerOnly: true, singleOnly: true, label: 'Integrations', icon: 'Plug', url: '/workspace/integrations', visibleTo: null, hidden: false },
    ],
  },
];

// MANAGEMENT chrome — the EDABLO control-plane "Customers" group. Shipped in code
// like SYSTEM_SECTIONS, but gated STRICTER: it appears only for the owner of the
// EDABLO management tenant. Every OTHER tenant's owner administers only their own
// data via Workspace; managing the customer roster (tenant lifecycle /
// provisioning / future billing) belongs to EDABLO alone. Kept a SEPARATE group
// (not a Workspace subsection) because the gate differs and the surface is
// platform/tenant management, not current-tenant data admin. The backend mirrors
// the gate (tenant_manager.is_management_tenant + owner of EDABLO). T83-S1.
export const MANAGEMENT_TENANT_ID = 'edablo';

// True when the signed-in user is on the EDABLO management tenant (the
// host-authoritative tenant_id from /me). The owner check is applied separately
// at the call site (see Sidebar/Topbar: showSystemSections && isManagementTenant).
export function isManagementTenant(user) {
  if (isSingleMode(user)) return false;   // T2338: no Customers in a self-hosted installation
  return (user?.tenant_id || '') === MANAGEMENT_TENANT_ID;
}

// T2338 (epic T719): is this a self-hosted, one-tenant installation? Read from
// /me (`edablo_mode`, backend/edablo_mode.py). Anything but an explicit 'single'
// -- including a /me that predates the field -- is the multi-tenant platform, so
// our own servers keep today's chrome. The backend refuses the same surfaces on
// its own; this only keeps the UI from offering a page the API answers 404.
export function isSingleMode(user) {
  return user?.edablo_mode === 'single';
}

// T2358: somebody's own installation, whether it serves one company or many. `single`
// used to answer both questions; an installation for many companies is self-hosted (no
// code-lab, no Recovery, its own keys) and NOT single (it has Customers and Usage).
export function isSelfHosted(user) {
  return user?.self_hosted === true || isSingleMode(user);
}

// What belongs to the INSTALLATION (Integrations, the update notice, the mode): the
// owner of the one company, or -- with many -- the owner of the operator's panel.
// Mirrors backend installation.require_admin.
export function isInstallationAdmin(user) {
  if (!isSelfHosted(user)) return false;
  return isSingleMode(user) || (user?.tenant_id || '') === MANAGEMENT_TENANT_ID;
}

// T2642: Recovery is an option of a self-hosted installation (EDABLO_RECOVERY, off by
// default). /me says "platform" on our servers, "off" or "nightly" there. The eighth
// argument of withSystemSections: the options this installation has switched on.
export function recoveryOn(user) {
  return isSelfHosted(user) && !!user?.recovery && user.recovery !== 'off' && user.recovery !== 'platform';
}
export function installationOptions(user) {
  return recoveryOn(user) ? ['recovery'] : [];
}

// The seventh argument of withSystemSections: null unless this is a self-hosted
// installation for many companies.
export function manyCompanies(user) {
  if (!isSelfHosted(user) || isSingleMode(user)) return null;
  return { operator: isInstallationAdmin(user) };
}

export const MANAGEMENT_SECTIONS = [
  {
    id: 'sys_management',
    label: 'Customers',
    icon: 'Building2',          // section icon (lucide)
    color: null,
    visibleTo: [],              // T929: owner-only via ownerOnly, see SYSTEM_SECTIONS
    ownerOnly: true,
    hidden: false,
    system: true,
    subsections: [
      { id: 'sys_customers', label: 'All customers', icon: 'List', url: '/workspace/customers', visibleTo: null, hidden: false },
    ],
  },
];

// Merge product chrome onto a client menu. The API returns client-only sections,
// but we defensively drop any section flagged system before appending the canonical
// set, so a stale baked-in entry can never duplicate. System sections are owner-only.
// T1151: `isOwner` is now "may see the Workspace group at all" -- the caller
// passes showSystemSections, which already folds in owner-or-designer via
// shouldShowWorkspace. The per-entry owner split happens in workspaceSubsections,
// so a designer gets the group with four entries rather than no group at all.
// `isOwner` defaults to FALSE on purpose: a caller that forgets it shows the
// designer's four entries rather than all eight. The server decides either
// way, so the cost of the safe default is a missing menu item, and the cost
// of the unsafe one is an entry that 403s on click.
// `isDesigner` defaults to TRUE so a caller that omits it keeps the order it had
// before T2018; Sidebar and Topbar pass canDesign(user).
export function withSystemSections(menu, canSeeWorkspace, isManagement = false, isOwner = false,
                                   isDesigner = true, isSingle = false, many = null, options = []) {
  const client = (Array.isArray(menu) ? menu : []).filter(s => !s?.system);
  if (!canSeeWorkspace) return client;
  // T2338: a self-hosted installation drops the platformOnly entries (Usage, Recovery);
  // T2357: every other one drops the singleOnly entry (Integrations).
  // T2358: self-hosted for many companies (`many`) keeps Usage, drops Recovery, and
  // shows Integrations to the operator only -- the .env is the installation's.
  // T2642: a platformOnly entry that the installation switched on as an option stays.
  const ours = sub => !!sub?.platformOnly && !(sub?.installationOption && options.includes(sub.installationOption));
  const drop = sub => {
    if (isSingle) return ours(sub);
    if (many) return (ours(sub) && !sub?.multiTenant) || (sub?.singleOnly && !many.operator);
    return !!sub?.singleOnly;
  };
  const workspace = SYSTEM_SECTIONS.map(
    sec => ({ ...sec, subsections: workspaceSubsections(sec, isOwner, isDesigner)
      .filter(sub => !drop(sub)) }));
  // The data-admin Workspace group is for every tenant owner; the Customers
  // group is added ONLY for the EDABLO management tenant's owner. `isManagement`
  // already folds in the owner + not-previewing-a-role gate at the call site
  // (it is derived from showSystemSections), so a stale flag can't leak it.
  return isManagement
    ? [...client, ...workspace, ...MANAGEMENT_SECTIONS]
    : [...client, ...workspace];
}

// Whether the owner-only Workspace group should appear (sidebar nav + breadcrumb)
// right now. ONE source of truth so the two call sites (Sidebar + Topbar) cannot
// drift on an access gate. Inputs are pre-computed by the caller:
//   isOwner        — the caller's real-owner check
//   isDesigner     — canDesign(user) (the `designer` capability)
//   previewMode    — PreviewContext flag (true in Live / Owner-preview)
//   previewingRole — an active View-As role (previewRoles(user) non-empty)
//   hasClientSections — does the tenant have ANY client nav section right now?
//                       `false` = certainly none; `undefined`/`null` = not loaded
//                       yet (the menu request is still in flight)
// Rules: owner-gated (every tenant's owner administers their OWN data/users, so a
// CLIENT-tenant owner must keep it — never developer-gated, which would require the
// dev tenant and lock client owners out); hidden while previewing a role; for a
// DESIGNER it ALSO hides in Live so it matches the dev-only topbar chrome (a clean
// "what a user sees" preview). A NON-designer owner has no mode pill, so it ALWAYS
// shows for them — they can never be locked out of their own tenant admin.
export function shouldShowWorkspace({ isOwner, isDesigner, previewMode, previewingRole,
                                      hasClientSections }) {
  if (previewingRole) return false;
  // T1151 (the maintainer, 2026-08-26): a DESIGNER who is not the owner belongs here too --
  // "musi wiedziec co sie dzieje i co skad pochodzi". Until now this returned
  // false for them outright, so the group was invisible while the /workspace/*
  // routes stayed reachable by URL: the designer saw a rendered page and a wall
  // of 403s, with no entry point that would have explained either. The four
  // entries they may not use are filtered by ownerOnly in workspaceSubsections,
  // not hidden here -- the group itself is theirs.
  if (!isOwner && !isDesigner) return false;
  // T1739: hiding Workspace from a designer in Live buys a clean "what a user sees"
  // preview -- but on a tenant with ZERO client sections there is nothing else to
  // see, so the rule handed a brand-new owner who had just granted themselves
  // Designer a COMPLETELY EMPTY sidebar and no way back to Users. With no client
  // sections there is no preview to keep clean, so the group stays.
  // Only a definite `false` counts: while the menu is still loading the input is
  // undefined and the old rule holds, so the group can appear late but never
  // flashes in and out.
  if (isDesigner && previewMode && hasClientSections !== false) return false;
  return true;
}

// Does a client menu carry any section a user would actually see? The input to
// shouldShowWorkspace's empty-tenant escape; `system` sections are product chrome
// (we append them ourselves) and `hidden` ones are not drawn, so neither counts.
export function hasVisibleClientSections(menu) {
  return (Array.isArray(menu) ? menu : []).some(s => !s?.system && !s?.hidden);
}

// The Workspace entries THIS caller may actually open. Owner sees all eight; a
// designer sees the four that answer "what is happening and where does it come
// from" (Databases, Snapshots, Automations, Webhooks) and not the four that
// would let them change who may see it (Users, Roles, API access) or write rows
// back into live data (Recovery). Mirrors permissions.can_admin_workspace on the
// server, which is the gate that actually decides -- this only picks what to draw.
//
// T2018: an owner WITHOUT Designer keeps every entry (T1123: present, never
// absent), but the designerOnly ones move to the END. Clicking a section opens
// its FIRST entry, and Databases first meant: click -> Raw Data refuses -> bounce
// to /home -> the Layout remount collapses the group. Measured on the management
// tenant `edablo` (2026-10-24): the owner saw the group "flicker and not open",
// which also hid Users, the one page where they could grant themselves Designer.
export function workspaceSubsections(section, isOwner, isDesigner = true) {
  const subs = Array.isArray(section?.subsections) ? section.subsections : [];
  const mine = isOwner ? subs : subs.filter(sub => !sub?.ownerOnly);
  if (isDesigner) return mine;
  return [...mine.filter(sub => !sub?.designerOnly), ...mine.filter(sub => sub?.designerOnly)];
}
