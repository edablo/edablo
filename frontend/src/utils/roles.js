// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/roles.js — T56 composable roles helpers (frontend mirror of backend
// permissions.coerce_roles + any-overlap gates). Single source for "what role
// SET does this user effectively have" plus the overlap tests, so every UI gate
// (widgets, action buttons, Raw Data) agrees with the server one-to-one.
// T1107: roles have NO colour. A role is its label (plus the Users icon where a
// badge needs one); "selected" is the panel's accent, like every other toggle.
//
// T1500: this header named a SECOND list semantic, `someRole` -- the grant-list
// form for raw_data_roles / schema_edit_roles. Raw Data has been decided by
// CAPABILITY since 947ba556 (2026-06-29), so that function had no callers and
// this comment described a rule the code no longer had. Both are gone;
// allowedByRoles (visibleTo-style: empty/absent list => visible to ALL) is the
// one list semantic there is. T1568 finished the job on the server side, where
// those two lists outlived their client counterpart by three months.

// The user's effective role SET (array) for UI gating. Prefers user.roles (T56),
// falls back to the legacy single user.role, else empty.
export function rolesOf(user) {
  if (Array.isArray(user?.roles) && user.roles.length) return user.roles;
  if (user?.role) return [user.role];
  return [];
}

// True if the user holds the owner tag (god-mode in the UI mirror).
export function isOwnerRole(user) {
  return rolesOf(user).includes('owner');
}

// The user's REAL role SET (array), View-As IGNORED. Mirrors the backend
// permissions.effective_roles (which also ignores view_as). Reads `real_roles`
// from /me; falls back to the legacy single `real_role`, else empty. Use this
// for edit-capability gating (editMode) where an owner who is PREVIEWING as a
// role must STILL count as the real owner.
export function realRolesOf(user) {
  if (Array.isArray(user?.real_roles) && user.real_roles.length) return user.real_roles;
  if (user?.real_role) return [user.real_role];
  return [];
}

// T63: may this user drive the DEVELOPER code-lab (deploy/publish, "What's next"
// backlog, build log)? Mirrors backend permissions.can_develop — the `developer`
// capability AND being in the dev tenant. /me already resolves owner=>developer
// and developer-implies-designer, and sets is_dev_tenant, so this is a straight
// read. A client-tenant owner is developer-by-implication but is never in the
// dev tenant, so the code-lab stays hidden for them.
export function canDevelop(user) {
  return !!(user?.developer && user?.is_dev_tenant);
}

// T63-S2: may this user enter interface DESIGN mode (edit page configs, record
// layouts/forms, sidebar nav)? Mirrors backend permissions.can_design — the
// `designer` capability, honored on EVERY tenant (no dev-tenant gate, unlike
// canDevelop). /me resolves owner=>designer and developer-implies-designer, so
// this is a straight read of the View-As-independent flag. This replaces the
// old owner-only `editMode = <real owner> && ...` derivation (T1500 cut the
// predicate itself, dead since that move) so a client-tenant designer can edit
// their own interface without being owner.
export function canDesign(user) {
  return !!user?.designer;
}

// T2416: may this user BUILD (pages, sections, widgets, fields, tables, views)?
// Mirrors backend permissions_common.can_build: the REAL owner or the designer
// capability, View-As ignored. NOT for users/roles/table access/tokens/security/
// billing -- those stay on the real owner (realRolesOf(user).includes('owner')).
export function canBuild(user) {
  return realRolesOf(user).includes('owner') || canDesign(user);
}

// T2416: the REAL owner (View-As ignored) -- for the owner-only surfaces.
export function isRealOwner(user) {
  return realRolesOf(user).includes('owner');
}

// visibleTo-style gate: empty/absent `allowed` => visible to all; otherwise
// visible iff at least one of the user's roles is listed.
export function allowedByRoles(allowed, user) {
  if (!Array.isArray(allowed) || allowed.length === 0) return true;
  const rs = rolesOf(user);
  return allowed.some(r => rs.includes(r));
}

// T238: the ONE predicate for "may this user see this section / widget", given the
// perms object (visibleTo + ownerOnly). Mirrors backend permissions.can_access_widget
// byte-for-byte so screen, jump-bar and exported PDF deny exactly the same things:
//   owner (rolesOf, i.e. View-As-adjusted)  -> always visible
//   ownerOnly truthy                        -> owner only
//   visibleTo empty/absent                  -> visible to everyone
//   visibleTo non-empty                     -> at least one role overlaps
// Perms live on the envelope for data widgets and flat on config for the rest, so
// callers should pass `w.shared?.permissions ?? w.config ?? {}` (see permsOf).
export function canSeeByPerms(perms, user) {
  if (isOwnerRole(user)) return true;
  if (perms?.ownerOnly) return false;
  return allowedByRoles(perms?.visibleTo, user);
}

// T697: "keep this out of MY way" -- the owner's Live view without a section or
// widget that is there for somebody else (the Office block the maintainer does not read).
// NOT a permission and deliberately not part of canSeeByPerms or its backend
// mirror: owner stays god-mode in every gate, the data stays reachable, a PDF
// still carries the item. It is a tidy-up of one screen, so it answers only for
//   the owner (View-As-adjusted: previewing Office shows what Office sees)
//   outside Designer (`designing`), or the item could never be switched back on
//   who can also open Designer: an owner without that capability has no way to see
//   that something is hidden, nor to bring it back, so for them nothing is hidden.
// "The owner" is the REAL one: /me adds 'owner' to every designer's roles (T2416,
// all data), and an Office designer is not the person this switch is about.
// Together with ownerOnly it would mean "nobody", so ownerOnly wins.
export function ownerHides(perms, user, designing) {
  return !!perms?.hideForOwner && !perms.ownerOnly && !designing
    && isOwnerRole(user) && isRealOwner(user) && canDesign(user);
}

// T2265: may this user press an ACTION BUTTON? A button's `roles` IS its
// visibleTo (T917), so this is canSeeByPerms over the button's own keys -- the
// client mirror of backend permissions.button_role_allowed. ONE predicate for
// every surface that paints buttons: ActionButton (a button on the bar),
// ButtonDropdown (a row of a menu) and RecordButtonStrip (whether a menu with
// no pressable row is painted at all).
export function canPressButton(button, user) {
  return canSeeByPerms({ visibleTo: button?.roles, ownerOnly: button?.ownerOnly }, user);
}

// The perms object for a widget, matching InterfaceCanvas and backend _widget_perms.
export function permsOf(widget) {
  return widget?.shared?.permissions ?? widget?.config ?? {};
}

// T861: a page VIEW's perms, normalized into the canonical {visibleTo, ownerOnly}
// shape every other gate already speaks. The View visibility tab used to write
// its allowlist under its own `roles` key -- and NOTHING ever read it, so the
// setting was authored, saved, echoed back by the chips, and gated exactly
// nothing from the day it shipped. Reading that key as visibleTo means a view
// restricted before today starts being restricted instead of quietly opening to
// everyone; the tab now writes visibleTo and clears `roles`, so this alias only
// ever serves configs saved before the fix.
export function viewPerms(view) {
  const vt = Array.isArray(view?.visibleTo) ? view.visibleTo
    : (Array.isArray(view?.roles) ? view.roles : []);
  return { visibleTo: vt, ownerOnly: !!view?.ownerOnly };
}

// T861: may this user see a page view at all? ONE predicate for both questions a
// view answers -- whether its tab appears AND whether it may be the view on
// screen -- because asking them separately is exactly what left a restricted
// view tabless but still rendered: the tab strip filtered, while the canvas drew
// whatever views[0] happened to be. `hidden` (the designer's Live-only switch)
// stays in here too, and applies to everyone including the owner, exactly as the
// old tab-strip filter did. editMode passes everything: the designer must still
// reach a view they just hid or restricted.
export function canSeeView(view, user, editMode = false) {
  if (editMode) return true;
  if (view?.hidden) return false;
  return canSeeByPerms(viewPerms(view), user);
}

// T920: field / record-layout role ALLOWLISTS are a FLAT list that keeps the
// owner slot inside it, so "only owner" is stored as ['owner'] and "everyone" as
// an empty list. The canonical role picker (RolePicker, T1099; RolePermsChips
// before) speaks the widget perms pair {visibleTo, ownerOnly}. These two
// translate between them, so ONE control can drive both shapes instead of each
// surface hand-rolling its own.
export function permsFromRoleList(list) {
  const arr = Array.isArray(list) ? list : [];
  const vt = arr.filter(r => r !== 'owner');
  return { visibleTo: vt, ownerOnly: arr.length > 0 && vt.length === 0 };
}
// Inverse. [] = everyone (callers that store null for "no restriction" map it).
export function roleListFromPerms(perms) {
  if (perms?.ownerOnly) return ['owner'];
  const vt = Array.isArray(perms?.visibleTo) ? perms.visibleTo : [];
  if (!vt.length) return [];
  return activeRoles().filter(r => r === 'owner' || vt.includes(r));   // canonical order, owner kept in
}

// T924: the ONE derivation of what a role strip actually SHOWS for a {visibleTo,
// ownerOnly} pair, so the chips and any counter next to them cannot drift apart.
// visibleTo is sanitised against the ACTIVE business slots, because two kinds of
// entry can sit in a stored allowlist that the strip never draws: 'owner' (every
// picker before T918/T920 kept it inside the list; it is a separate locked chip
// now) and a slot the owner has since deactivated. Counting or MEASURING those
// ghosts is what made the sidebar counter read 2/6 next to a single lit chip and
// what fired the "every chip on -> everyone" normalisation one chip early,
// silently widening a section.
// `all` is deliberately read off the RAW list: a legacy ['owner'] must keep
// meaning "owner only", never collapse into the empty list that means everyone.
export function permsSelection(perms) {
  const roles = activeBusinessRoles();
  const raw = Array.isArray(perms?.visibleTo) ? perms.visibleTo : [];
  const ownerOnly = !!perms?.ownerOnly;
  const all = !ownerOnly && raw.length === 0;
  const selected = ownerOnly ? [] : (all ? roles : raw.filter(r => roles.includes(r)));
  return { roles, ownerOnly, all, selected };
}

// T101-S2: may this user use the "+New" affordance (new select option / linked
// record) given a field's addRoles allowlist? Mirrors backend can_add_on_field:
// owner always; empty/absent allowlist => everyone; otherwise overlap with the
// user's roles. Front gate for the picker "+"; backend enforces option-add.
export function canAddByRoles(addRoles, user) {
  if (isOwnerRole(user)) return true;
  return allowedByRoles(addRoles, user);
}

// T2332: the "+ New record from picker" decision, in ONE place. The FIELD holds
// the default (field_meta: allowAddLinked + addRoles, FieldEditorModal); every
// PLACEMENT of that field -- a table column, a record-layout / form field
// widget, a linked-records widget -- may carry an override in its own config
// under `addLinked`:
//   absent                          inherit the field (today's behaviour)
//   { mode: 'off' }                 nobody adds here, owner included
//   { mode: 'roles', roles: [...] } only these roles, and the owner -- the SAME
//                                   role-list convention as every role gate in the
//                                   panel (T2334 P3, the maintainer 2026-12-10): [] = all
//                                   roles, ['owner'] = owner only
// The override can only NARROW: the field gate is checked first and the
// override is ANDed on top, so a role the field does not allow gains nothing by
// being listed, and a field with +New switched off cannot be switched on here.
// Mirrors backend add_linked_gate.override_allows -- every picker call site goes
// through resolveAddLinked so the five of them cannot drift apart (the T101 story).
export function addLinkedOverride(raw) {
  if (!raw || typeof raw !== 'object') return null;
  if (raw.mode === 'off') return { mode: 'off' };
  if (raw.mode === 'roles') {
    return { mode: 'roles', roles: Array.isArray(raw.roles) ? raw.roles.filter(r => typeof r === 'string') : [] };
  }
  return null;
}
export function resolveAddLinked(field, override, user) {
  if (field?.allowAddLinked !== true) return false;
  if (!canAddByRoles(field.addRoles, user)) return false;
  const ov = addLinkedOverride(override);
  if (!ov) return true;
  if (ov.mode === 'off') return false;
  if (isOwnerRole(user)) return true;
  return allowedByRoles(ov.roles, user);   // [] = all roles (the field still decides who that is)
}
// What "Inherit" means for this field, in words: "on: Kierownik, Biuro" / "on: everyone" / "off".
export function addLinkedInheritText(field) {
  if (field?.allowAddLinked !== true) return 'off';
  const fr = Array.isArray(field.addRoles) ? field.addRoles : [];
  if (!fr.length) return 'on: everyone';
  const names = sortRoles(fr.filter(r => r !== 'owner')).map(roleLabel);
  return names.length ? `on: ${names.join(', ')}` : 'on: owner only';
}

// T112: may this user WRITE a field's value given the field's global editRoles
// allowlist (field_meta.editRoles)? Mirrors backend field_edit_blocked_cols:
// owner always; empty/absent allowlist => everyone; otherwise overlap with the
// user's (viewing) roles -- so View-As previews the read-only state. Front
// mirror only; the server rejects blocked writes in _reject_hidden_write.
export function canEditByRoles(editRoles, user) {
  if (isOwnerRole(user)) return true;
  return allowedByRoles(editRoles, user);
}

// ── View-As (owner preview) ──────────────────────────────────────────────────
// The roles an owner is currently previewing as. [] = NOT previewing (full
// owner mode: edit mode, designer, god-mode). Tolerates the legacy single-string
// view_as and the T56 list; 'owner' in the set is treated as "not previewing".
export function previewRoles(user) {
  const v = user?.view_as;
  const list = Array.isArray(v) ? v : (typeof v === 'string' && v ? [v] : []);
  return list.filter(r => r && r !== 'owner');
}

// True when there is NO active View-As preview — the drop-in replacement for the
// legacy `(user?.view_as ?? 'owner') === 'owner'` check. Does NOT assert
// ownership (a non-owner has no view_as -> [], so this is true, mirroring the
// old behaviour exactly).
export function notPreviewing(user) {
  return previewRoles(user).length === 0;
}

// T63: may this user edit the interface RIGHT NOW? Single derivation of editMode,
// previously duplicated byte-for-byte across InterfacePage, Topbar, RecordDetailBody
// and useRawAccess. = designer capability (canDesign) AND not in a PreviewContext
// preview AND not in a View-As role preview. previewMode is passed in because it
// lives in PreviewContext, not on /me.
export function canEditInterface(user, previewMode) {
  return canDesign(user) && !previewMode && notPreviewing(user);
}

// ── T65 opaque role slots: tenant-aware label/color/active (ONE chokepoint) ───
// The per-tenant role config rides on /me (user.roles_config = {config, active}).
// AuthContext calls setRolesConfig() once /me resolves; every role picker/badge
// reads labels/colours/active from here, so renaming or (de)activating a slot
// (S2 owner editor) needs zero code change. Falls back to the pool defaults
// (a mirror of backend roles_pool) before /me lands. Future i18n = one place.
const _POOL_SIZE = 20;
export const ROLE_POOL = ['owner', ...Array.from({ length: _POOL_SIZE }, (_, i) => `role${i + 1}`)];
const _DEFAULT_LABELS = { owner: 'Owner', role1: 'Technician', role2: 'Office', role3: 'Manager', role4: 'HR' };
const _DEFAULT_ACTIVE_N = 4;

function _defaultConfig() {
  const cfg = { owner: { label: 'Owner', active: true, locked: true, order: 0 } };
  ROLE_POOL.slice(1).forEach((slot, i) => {
    cfg[slot] = { label: _DEFAULT_LABELS[slot] || '', active: i < _DEFAULT_ACTIVE_N, order: i + 1 };
  });
  return cfg;
}
const _DEFAULT_CONFIG = _defaultConfig();
const _DEFAULT_ACTIVE = ROLE_POOL.filter(r => _DEFAULT_CONFIG[r]?.active);

let _rolesCfg = null;   // { config, active } from /me, or null -> pool defaults

// Called by AuthContext on /me (and by the S2 editor after a save) so the whole
// app picks up new labels/colours/active sets on the next render.
export function setRolesConfig(payload) {
  _rolesCfg = (payload && payload.config) ? payload : null;
}
function _cfg() { return (_rolesCfg && _rolesCfg.config) || _DEFAULT_CONFIG; }

// Ordered ACTIVE slot ids (owner first). Every role picker iterates THIS, so an
// inactive slot never appears anywhere in a chooser — and so the owner-set
// display order (T879 `order`, applied server-side in active_slots()) reaches
// every picker without a single one of them knowing that order exists.
export function activeRoles() {
  return (_rolesCfg && Array.isArray(_rolesCfg.active) && _rolesCfg.active.length)
    ? _rolesCfg.active : _DEFAULT_ACTIVE;
}
// Active business slots (owner excluded) — for the many pickers that render owner
// separately as the exclusive "everything" option.
export function activeBusinessRoles() { return activeRoles().filter(r => r !== 'owner'); }

// T1868: a user's held roles in the ONE display order -- the order activeRoles()
// gives every picker. A user's stored list keeps the order the roles were CLICKED
// in, so rendering it raw made the Users list disagree with the Edit user modal
// and the picker next to it. Roles outside the active list (a since-deactivated
// slot) are appended after, in stored order -- never dropped, the user still holds
// them. Display only; the stored list is not rewritten.
export function sortRoles(list) {
  const held = Array.isArray(list) ? list.filter(Boolean) : (list ? [list] : []);
  const canon = activeRoles();
  return [...canon.filter(r => held.includes(r)), ...held.filter(r => !canon.includes(r))];
}

// Human-facing label for a slot id (the editable per-tenant name); falls back to
// the slot id so an unnamed slot still renders something.
export function roleLabel(key) {
  const c = _cfg()[key];
  return (c && c.label) ? c.label : key;
}
// T1107: roleColor() is gone -- a role has no colour. Badges are monochrome
// (label + Users icon); selection state is the panel accent.
// Full clamped config map {slot:{label,active,order[,locked]}} for the S2 editor.

// ── T1751: per-OPERATION role gates ───────────────────────────────────────
// Lifted here from ViewRouter, which still re-exports it. The file that owns
// every other role predicate is where the LAST one belongs -- and the move is
// what let InterfaceCanvas become the second caller without importing a
// component module (the T791 cycle class). ViewRouter gates a data widget's
// active view; InterfaceCanvas gates a registry widget's flat config.
// T244: per-widget ROLE gates on row-operation affordances (open record
// details / add / duplicate / delete). Each toggle key can carry an optional
// sibling `<key>Perms` = {visibleTo:[], ownerOnly:bool} in the view's
// typeConfig -- the SAME perms shape and the SAME predicate (canSeeByPerms,
// T238) as widget/section visibility, so this gate denies exactly like every
// other role gate: owner always passes, empty/absent = everyone, otherwise
// any-overlap with the viewer's (View-As-adjusted) roles. A denied viewer gets
// the affordance forced OFF, which every renderer downstream already handles
// (same as the designer flipping the toggle). PRESENTATION gate, parity with
// the toggles themselves: it hides buttons, it does not secure the API --
// data-write security stays with the server-side field gates
// (roleAccess / editRoles / addRoles).
//
// T1751: TWO callers, because there are two ways a widget reaches a screen. A
// DATA widget is rendered by this router, which gates the active view's flat
// config below. A REGISTRY widget -- matrix, scheduler, scanner, tree, map --
// never passes through here at all, so InterfaceCanvas runs the same function
// over `widget.config` at its single render site. Until then the very same
// toggles were narrowable to a role as a VIEW and not as a WIDGET, and which one
// a designer got depended on how they had added it. One function in two callers
// rather than a gate written inside each widget: a widget added next month
// inherits the gate instead of having to remember it, and the two paths cannot
// drift apart. Both callers skip the gate in edit mode (T244 parity).
const OP_PERM_KEYS = [
  ['allowEnlarge', 'allowEnlargePerms'],
  ['allowAdd',     'allowAddPerms'],
  // T302: adding split into two independent ops, each with its own perms. The
  // third entry is a FALLBACK perm key: a widget migrated to the new toggles
  // that never had its roles re-edited still carries only the old shared
  // allowAddPerms, and both new ops must keep honouring it.
  ['allowAddRow',       'allowAddRowPerms',       'allowAddPerms'],
  ['allowCreateRecord', 'allowCreateRecordPerms', 'allowAddPerms'],
  ['allowCopy',    'allowCopyPerms'],
  ['allowDelete',  'allowDeletePerms'],
  ['allowBulkEdit', 'allowBulkEditPerms'],  // T827: bulk "Edit cells" on the selection bar
  // T1645: the designer's per-role gate on "Save own filters" (T1536). It was
  // authored in InteractionsTab, saved, echoed back by the chips -- and read by
  // NOTHING: one occurrence in the whole repo, at the write site. A viewer of a
  // role the designer had excluded saw the save control exactly like everyone
  // else, and the two screenshots were indistinguishable (T861's shape).
  ['allowSavedFilters', 'allowSavedFiltersPerms'],
  ['allowPublicLink', 'allowPublicLinkPerms'],  // T831: "Public link…" mint action in the row menu
  // T853: the two wire-crossing actions. Unlike the presentation-only toggles,
  // these have server-side mirrors checked against the REAL role -- Export via
  // widget_op_allowed(allowExportPerms) in router_export, Import via
  // allowImportPerms on bulk-create when page/widget context is present. Hiding
  // the button here is the courtesy; the endpoint is the boundary.
  ['allowExport',      'allowExportPerms'],
  ['allowExcelImport', 'allowImportPerms'],
  // T273c: the calendar's open-record key (timeline naming); default-true, so the
  // gate's out[opKey]=false lands exactly on the renderer's `!== false` check.
  ['allowOpenRecord', 'allowOpenRecordPerms'],
  // T837: the USER ACTIONS / viewer-toolbar affordances. Presentation-only keys,
  // so forcing them off IS the whole gate. Listed here rather than in the table
  // branch of InteractionsTab so a key configured on one view type is honoured on
  // every renderer that reads it -- table, list and kanban share allowUserSearch /
  // userFilterButton / allowUserGrouping, and they read them with DIFFERENT
  // defaults (`!!` vs `!== false`); out[opKey]=false denies under both.
  // Export / import stay OFF this list on purpose: hiding those buttons would not
  // close POST /api/export/table or the import write path (T838).
  ['allowUserSearch',        'allowUserSearchPerms'],
  ['allowUserSort',          'allowUserSortPerms'],
  ['userFilterButton',       'userFilterButtonPerms'],
  ['allowUserGrouping',      'allowUserGroupingPerms'],
  ['allowUserRowHeight',     'allowUserRowHeightPerms'],
  ['allowUserResizeColumns', 'allowUserResizeColumnsPerms'],
  ['allowFillHandle',        'allowFillHandlePerms'],
  ['showFooter',             'showFooterPerms'],
  // T1751: the DIRECT-MANIPULATION writes. Every one of these toggles hands the
  // viewer a grip that PATCHES a row -- a kanban card dropped in another stack
  // rewrites the stack field, a calendar chip dropped on another day rewrites the
  // date, a timeline bar dragged rewrites start/end (and, with cascadeMode on,
  // the successors' too), a matrix card rewrites two fields at once, a scheduler
  // block rewrites the resource, and manual order rewrites the position column.
  // Until this line they were the only operations in the panel a designer could
  // switch on but not narrow to a role: the toggle answered "may ANYONE drag
  // here", never "may THIS role". Same standing as duplicate / delete / fill
  // handle (T838): the gate hides the grip, the server-side field gates
  // (editRoles / _reject_hidden_write) refuse the write -- `_require_widget_op`
  // does not stand on row UPDATE, so there is nothing else to mirror it against.
  // Two names for one idea (`allowDrag` on the kanban, `allowDragEdit` on the
  // four others) because the keys are already on disk; renaming would be a
  // migration for a word.
  ['allowDragEdit',          'allowDragEditPerms'],
  ['allowDrag',              'allowDragPerms'],
  ['manualOrderEnabled',     'manualOrderPerms'],
  // T1751: the kanban's two remaining board affordances. Presentation-only, so
  // forcing them off IS the whole gate -- the same standing the viewer-toolbar
  // rows above have had since T837, and the reason they are listed here rather
  // than gated inside Kanban: the renderer reads them with its own defaults
  // (`allowSort = true`, `allowCollapse = true`), and out[opKey]=false denies
  // under those too.
  ['allowSort',              'allowSortPerms'],
  ['allowCollapse',          'allowCollapsePerms'],
  // T1751: the scanner's "Offer to add a row when nothing matches". Its perm key
  // is the canonical `allowAddRowPerms`, NOT a scanner-private one, and that is
  // the whole point: the append calls addBrRow with pageId + widgetId, so the
  // server's _require_widget_op already reads exactly that key on create. Naming
  // it here makes the hidden button and the refused endpoint say the same thing,
  // instead of hiding an affordance the API would still have honoured.
  ['allowAppend',            'allowAddRowPerms'],
];
export function applyOpRoleGates(cfg, user) {
  let out = cfg;
  for (const [opKey, permKey, fallbackPermKey] of OP_PERM_KEYS) {
    const p = cfg?.[permKey] ?? (fallbackPermKey ? cfg?.[fallbackPermKey] : null);
    if (!p) continue;
    const restricted = !!p.ownerOnly || (Array.isArray(p.visibleTo) && p.visibleTo.length > 0);
    if (!restricted || canSeeByPerms(p, user)) continue;
    if (out === cfg) out = { ...cfg };
    out[opKey] = false;
  }
  return out;
}
