#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_t697_owner_hide.cjs -- "Hide from owner in Live" is a view preference,
 * not a permission. What must hold: it answers only for the owner, only outside
 * Designer, never together with ownerOnly (that would be "nobody"), it never
 * touches the permission predicate, and it survives the widget envelope.
 * Run: node frontend/scripts/test_t697_owner_hide.cjs
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const roles = path.join(SRC, 'utils/roles.js');
const env = path.join(SRC, 'components/widgetConfig/envelopeMachinery.js');
const ownerHides = requireExport(roles, 'ownerHides');
const canSeeByPerms = requireExport(roles, 'canSeeByPerms');
const flattenForPanel = requireExport(env, 'flattenForPanel');
const applyEnvelopePatch = requireExport(env, 'applyEnvelopePatch');

let pass = 0, fail = 0;
const ok = (label, cond) => { cond ? pass++ : fail++; console.log((cond ? 'PASS' : 'FAIL') + '  ' + label); };

const who = (real, designer, roles = real) => ({ roles, real_roles: real, designer });
const OWNER = who(['owner'], true), BOTH = who(['owner', 'role2'], true);
const OFFICE = who(['owner'], true, ['role2']);   // the owner previewing Office with View-As
const H = { hideForOwner: true };
ok('owner in Live: hidden', ownerHides(H, OWNER, false) === true);
ok('owner holding a second role in Live: hidden', ownerHides(H, BOTH, false) === true);
ok('owner in Designer: shown', ownerHides(H, OWNER, true) === false);
ok('another role (also an owner previewing it): shown', ownerHides(H, OFFICE, false) === false);
ok('an owner WITHOUT Designer: shown, they could never bring it back', ownerHides(H, who(['owner'], false), false) === false);
ok('an Office designer (/me lends them owner, T2416): shown', ownerHides(H, who(['role2'], true, ['role2', 'owner']), false) === false);
ok('key absent / false / no perms at all: shown',
  !ownerHides({}, OWNER, false) && !ownerHides({ hideForOwner: false }, OWNER, false) && !ownerHides(undefined, OWNER, false));
ok('ownerOnly wins, the item cannot vanish for everyone', ownerHides({ ...H, ownerOnly: true }, OWNER, false) === false);
ok('the PERMISSION predicate ignores it: owner', canSeeByPerms(H, OWNER) === true);
ok('the PERMISSION predicate ignores it: excluded role stays excluded',
  canSeeByPerms({ ...H, visibleTo: ['role1'] }, OFFICE) === false);

const w = { type: 'data', shared: { tableId: 1, permissions: { visibleTo: ['role2'] } }, views: [{ viewId: 'v', type: 'table', typeConfig: {} }] };
const on = applyEnvelopePatch(w, 0, { hideForOwner: true });
ok('envelope: written next to visibleTo, which survives',
  on.shared.permissions.hideForOwner === true && on.shared.permissions.visibleTo[0] === 'role2');
ok('envelope: not filed under the view', !('hideForOwner' in on.views[0].typeConfig));
ok('envelope: read back by the panel', flattenForPanel(on, 0).hideForOwner === true);
ok('envelope: switched off again', !applyEnvelopePatch(on, 0, { hideForOwner: undefined }).shared.permissions.hideForOwner);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
