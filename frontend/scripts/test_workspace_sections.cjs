#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_workspace_sections.cjs
 * Who sees which Workspace entries -- T1151 (the maintainer, 2026-08-26).
 * Run: node frontend/scripts/test_workspace_sections.cjs   (plain node, no framework)
 *
 * A designer who is not the owner now gets the Workspace group, but only the
 * four entries that answer "what is happening and where does it come from".
 * The other four are excluded because they ESCALATE, not because they are
 * senior: Users and Roles grant capabilities (a designer would be one click
 * from granting themselves anything), API access mints a native Baserow token
 * that bypasses the panel's permission layer entirely, and Recovery writes rows
 * back into live data.
 *
 * The server (permissions.can_admin_workspace + the owner gates on
 * provision/tokens/recovery) is what actually decides -- this file guards the
 * MENU, whose only failure mode is silent: an entry drawn for someone who will
 * be refused on click, or an entry missing for someone entitled to it.
 *
 * Extracts the REAL functions from source (same loader as test_stack_layout).
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'config/systemSections.js'), 'utf8');
const code = src.replace(/export (function|const)/g, '$1');
const { SYSTEM_SECTIONS, withSystemSections, workspaceSubsections, shouldShowWorkspace,
        isSingleMode, isManagementTenant } =
  eval('(function(){' + code +
       '\n;return { SYSTEM_SECTIONS, withSystemSections, workspaceSubsections, shouldShowWorkspace,' +
       ' isSingleMode, isManagementTenant };})()');

let pass = 0, fail = 0;
function assert(name, cond, detail) {
  if (cond) { pass++; console.log('PASS  ' + name); }
  else { fail++; console.error('FAIL  ' + name + (detail !== undefined ? '  ' + JSON.stringify(detail) : '')); }
}

// T1805: `sys_ai` joins the owner-only half, and this line IS the decision the
// assertion below demands -- not bookkeeping after the fact. The AI kill-switch
// and its budgets are a safety control with a money side, and the route that
// serves them answers `require_owner` in router_ai; a designer seeing the entry
// would be chrome offering a door the API refuses.
// T723 S8: `sys_usage` too -- plan and limits are commercial, router_usage answers require_owner.
const OWNER_ONLY = ['sys_users', 'sys_roles', 'sys_api_tokens', 'sys_my_copy', 'sys_recovery', 'sys_ai', 'sys_usage', 'sys_integrations'];
const DESIGNER_OK = ['sys_rawdata', 'sys_snapshots', 'sys_automations', 'sys_webhooks', 'sys_ai_proposals'];
const ws = SYSTEM_SECTIONS[0];
// Taken BEFORE any filtering runs, because the assertion at the bottom is about
// MUTATION, not about how many entries there happen to be. It used to read
// `=== 8`, which fails for whoever adds the ninth -- a true statement about the
// menu masquerading as a statement about the filter. (T1805 was that ninth.)
const SUBSECTION_COUNT_AT_LOAD = ws.subsections.length;

// ── the split itself ──────────────────────────────────────────────
const ownerIds = workspaceSubsections(ws, true).map(s => s.id);
const desIds = workspaceSubsections(ws, false).map(s => s.id);
assert('owner sees every Workspace entry', ownerIds.length === ws.subsections.length, ownerIds);
assert('designer sees exactly the five windows',
  JSON.stringify(desIds.slice().sort()) === JSON.stringify(DESIGNER_OK.slice().sort()), desIds);
for (const id of OWNER_ONLY) {
  assert(`designer does NOT see ${id}`, !desIds.includes(id));
}
// Every entry is classified. A NEW subsection added without a decision would
// silently land in the designer's menu; this is the assertion that stops it.
assert('every entry is either ownerOnly or a designer window',
  ws.subsections.every(s => OWNER_ONLY.includes(s.id) === !!s.ownerOnly),
  ws.subsections.map(s => [s.id, !!s.ownerOnly]));

// ── the group gate ────────────────────────────────────────────────
const G = (o) => shouldShowWorkspace(Object.assign(
  { isOwner: false, isDesigner: false, previewMode: false, previewingRole: false }, o));
assert('owner sees the group', G({ isOwner: true }) === true);
assert('designer sees the group (T1151)', G({ isDesigner: true }) === true);
assert('plain user does not', G({}) === false);
assert('nobody sees it while previewing a role',
  G({ isOwner: true, previewingRole: true }) === false);
assert('a designer still loses it in Live (clean "what a user sees")',
  G({ isDesigner: true, previewMode: true }) === false);
assert('a NON-designer owner keeps it in Live (no mode pill, no lock-out)',
  G({ isOwner: true, previewMode: true }) === true);

// ── withSystemSections wiring ─────────────────────────────────────
const menu = [{ id: 'client_a' }];
const asOwner = withSystemSections(menu, true, false, true);
const asDesigner = withSystemSections(menu, true, false, false);
// T2357: whole, except the entries only a self-hosted installation has.
const SINGLE_ONLY = ws.subsections.filter(s => s.singleOnly).map(s => s.id);
assert('owner: group appended whole',
  asOwner[1].subsections.length === ws.subsections.length - SINGLE_ONLY.length);
assert('designer: group appended filtered',
  asDesigner[1].subsections.length === DESIGNER_OK.length);
assert('client sections untouched for both',
  asOwner[0].id === 'client_a' && asDesigner[0].id === 'client_a');
assert('no group at all when the gate says no',
  withSystemSections(menu, false, false, true).length === 1);
// The default matters: a caller that forgets the flag must UNDER-show, because a
// missing menu item is cheaper than one that 403s on click.
assert('isOwner defaults to false (fail-closed)',
  withSystemSections(menu, true, false)[1].subsections.length === DESIGNER_OK.length);
// SYSTEM_SECTIONS itself must not be mutated by the filtering.
assert('the shared constant is not mutated',
  SYSTEM_SECTIONS[0].subsections.length === SUBSECTION_COUNT_AT_LOAD,
  [SYSTEM_SECTIONS[0].subsections.length, SUBSECTION_COUNT_AT_LOAD]);

// ── T2018: an owner WITHOUT Designer ───────────────────────────────
// Clicking a section opens its FIRST entry. Databases (designerOnly) first meant
// click -> Raw Data refuses -> bounce to /home -> group collapses; on the
// management tenant `edablo` that hid Users, the page that grants Designer.
const ownerNoDes = workspaceSubsections(ws, true, false).map(s => s.id);
assert('T2018: owner without Designer still sees every entry (T1123: present, never absent)',
  ownerNoDes.length === ws.subsections.length, ownerNoDes);
assert('T2018: ...but the first entry is one they can open',
  !ws.subsections.find(s => s.id === ownerNoDes[0]).designerOnly, ownerNoDes[0]);
assert('T2018: Databases moves to the end for them',
  ownerNoDes[ownerNoDes.length - 1] === 'sys_rawdata', ownerNoDes);
assert('T2018: order unchanged for an owner WITH Designer',
  JSON.stringify(workspaceSubsections(ws, true, true).map(s => s.id)) ===
  JSON.stringify(ws.subsections.map(s => s.id)));
assert('T2018: order unchanged when isDesigner is omitted (old callers)',
  JSON.stringify(workspaceSubsections(ws, true).map(s => s.id)) ===
  JSON.stringify(ws.subsections.map(s => s.id)));
assert('T2018: designer non-owner unchanged',
  JSON.stringify(workspaceSubsections(ws, false, true).map(s => s.id)) === JSON.stringify(desIds));
assert('T2018: withSystemSections threads isDesigner',
  withSystemSections(menu, true, false, true, false)[1].subsections[0].id !== 'sys_rawdata');
assert('T2018: Customers stays LAST, below Workspace, on the management tenant',
  (() => { const m = withSystemSections(menu, true, true, true, false);
           return m[0].id === 'client_a' && m[1].id === 'sys_workspace' && m[2].id === 'sys_management'; })());
assert('T2018: only Databases is designerOnly',
  JSON.stringify(ws.subsections.filter(s => s.designerOnly).map(s => s.id)) === '["sys_rawdata"]');

// ── T2338: EDABLO_MODE=single (self-hosted, one tenant) ─────────────
// /me carries edablo_mode; anything but an explicit 'single' is the platform,
// including a /me from a backend that predates the field.
assert('T2338: no edablo_mode on /me = multi', isSingleMode({ tenant_id: 'edablo' }) === false);
assert('T2338: edablo_mode multi = multi', isSingleMode({ edablo_mode: 'multi' }) === false);
assert('T2338: edablo_mode single = single', isSingleMode({ edablo_mode: 'single' }) === true);
assert('T2338: management tenant unchanged when mode is absent',
  isManagementTenant({ tenant_id: 'edablo' }) === true);
assert('T2338: single has no management tenant (no Customers), even for tenant_id edablo',
  isManagementTenant({ tenant_id: 'edablo', edablo_mode: 'single' }) === false);
{
  const ids = (m) => m.flatMap(sec => (sec.subsections || []).map(sub => sub.id));
  const multi = withSystemSections(menu, true, true, true, true);
  const multiDefault = withSystemSections(menu, true, true, true, true, false);
  const single = withSystemSections(menu, true, false, true, true, true);
  assert('T2338: multi keeps Usage', ids(multi).includes('sys_usage'));
  assert('T2338: omitted isSingle = multi (old callers keep Usage)',
    JSON.stringify(ids(multi)) === JSON.stringify(ids(multiDefault)));
  assert('T2338: single drops Usage', !ids(single).includes('sys_usage'), ids(single));
  assert('T2338: single keeps the owner\'s own admin (Users, Roles, Databases, AI)',
    ['sys_users', 'sys_roles', 'sys_rawdata', 'sys_ai'].every(id => ids(single).includes(id)), ids(single));
  assert('T2356: multi keeps Recovery', ids(multi).includes('sys_recovery'));
  assert('T2356: single drops Recovery', !ids(single).includes('sys_recovery'), ids(single));
  assert('T2338/T2356: only Recovery and Usage are platformOnly',
    JSON.stringify(ws.subsections.filter(s => s.platformOnly).map(s => s.id)) === '["sys_recovery","sys_usage"]');
  assert('T2357: only Integrations is singleOnly', JSON.stringify(SINGLE_ONLY) === '["sys_integrations"]', SINGLE_ONLY);
  assert('T2357: our servers do not offer Integrations (also when isSingle is omitted)',
    !ids(multi).includes('sys_integrations') && !ids(multiDefault).includes('sys_integrations'), ids(multi));
  assert('T2357: our menu is exactly the one before', ids(multi).join() === ['sys_rawdata', 'sys_snapshots', 'sys_my_copy', 'sys_recovery',
    'sys_automations', 'sys_webhooks', 'sys_api_tokens', 'sys_users', 'sys_roles', 'sys_ai', 'sys_ai_proposals', 'sys_usage',
    'sys_customers'].join(), ids(multi));
  assert('T2357: a self-hosted owner gets Integrations', ids(single).includes('sys_integrations'), ids(single));
  assert('T2357: a self-hosted designer does not',
    !ids(withSystemSections(menu, true, false, false, true, true)).includes('sys_integrations'));
  // T2358: a self-hosted installation for many companies.
  const operator = withSystemSections(menu, true, true, true, true, false, { operator: true });
  const company = withSystemSections(menu, true, false, true, true, false, { operator: false });
  assert('T2358: the operator gets Customers, Integrations and Usage, never Recovery',
    ['sys_customers', 'sys_integrations', 'sys_usage'].every(id => ids(operator).includes(id))
    && !ids(operator).includes('sys_recovery'), ids(operator));
  assert('T2358: a company gets Usage; no Integrations (the .env is the operator\'s), no Recovery, no Customers',
    ids(company).includes('sys_usage') && !['sys_integrations', 'sys_recovery', 'sys_customers'].some(id => ids(company).includes(id)),
    ids(company));
  assert('T2358: many = null is our menu, unchanged', JSON.stringify(ids(multi))
    === JSON.stringify(ids(withSystemSections(menu, true, true, true, true, false, null))));
  assert('T2358: Usage is the one platformOnly entry a self-hosted installation for many keeps',
    JSON.stringify(ws.subsections.filter(s => s.multiTenant).map(s => s.id)) === '["sys_usage"]');
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
