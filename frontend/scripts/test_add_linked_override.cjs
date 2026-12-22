#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_add_linked_override.cjs -- T2332.
 *
 * "+ New record from picker": the FIELD holds the default (allowAddLinked +
 * addRoles), every PLACEMENT may narrow it under `addLinked` in its own config
 * (absent = inherit, {mode:'off'}, {mode:'roles', roles}). Guarded:
 *   table   - the REAL utils/roles.resolveAddLinked decision table, including
 *             the two things an override must never do: switch on a field that
 *             is off, and admit a role the field refuses;
 *   words   - what "Inherit" says, and the role pool a placement may pick from;
 *   wiring  - all five picker call sites read the ONE resolver (no second copy
 *             of the rule -- the T101 drift), all three setup panels mount the
 *             ONE control, and the picker names its placement to the server.
 * Server twin: backend/scripts/test_add_linked_gate.py.
 * Run: node frontend/scripts/test_add_linked_override.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 300))); };

const R = loadModule(path.join(SRC, 'utils/roles.js'));
if (typeof R.resolveAddLinked !== 'function') throw new Error('utils/roles.js no longer exports resolveAddLinked');
const res = R.resolveAddLinked;
const u = (...roles) => ({ roles });
const ON = { allowAddLinked: true };                               // everyone
const ON12 = { allowAddLinked: true, addRoles: ['role1', 'role2'] };
const OFF = { mode: 'off' };
const only = (...roles) => ({ mode: 'roles', roles });

// ── field alone (inherit) = behaviour before T2332 ──
ok('field off -> nobody, owner included', !res({}, null, u('owner')) && !res({ allowAddLinked: false }, null, u('role1')));
ok('field on, no roles -> everyone', res(ON, undefined, u('role9')));
ok('field roles A,B: A and B add, C does not', res(ON12, null, u('role1')) && res(ON12, null, u('role2')) && !res(ON12, null, u('role3')));
ok('owner always passes the field roles', res(ON12, null, u('owner')));
// ── override: off ──
ok('override off hides + New for A and B', !res(ON12, OFF, u('role1')) && !res(ON12, OFF, u('role2')));
ok('override off hides it for the owner too', !res(ON12, OFF, u('owner')));
// ── override: roles ──
ok('only A: A adds, B does not', res(ON12, only('role1'), u('role1')) && !res(ON12, only('role1'), u('role2')));
ok('only A: owner still adds', res(ON12, only('role1'), u('owner')));
ok('a user holding A among several roles adds', res(ON12, only('role1'), u('role7', 'role1')));
ok('T2334 P3: roles mode with an empty list = All roles (panel convention), still under the field', res(ON12, only(), u('role1')) && !res(ON12, only(), u('role3')) && res(ON12, only(), u('owner')));
ok('T2334 P3: ["owner"] = owner only', !res(ON12, only('owner'), u('role1')) && res(ON12, only('owner'), u('owner')));
// ── never widens ──
ok('override cannot admit a role the field refuses', !res(ON12, only('role3'), u('role3')));
ok('override cannot switch on a field that is off', !res({ allowAddLinked: false }, only('role1'), u('role1')));
ok('override on a field open to everyone narrows it', res(ON, only('role1'), u('role1')) && !res(ON, only('role1'), u('role2')));
// ── malformed = inherit ──
for (const bad of ['off', true, [], { mode: 'on' }, { roles: ['role1'] }]) {
  ok('malformed override ' + JSON.stringify(bad) + ' reads as inherit', res(ON12, bad, u('role1')) && !res(ON12, bad, u('role3')));
}
ok('addLinkedOverride normalises', JSON.stringify(R.addLinkedOverride({ mode: 'roles', roles: ['role1', 5] })) === '{"mode":"roles","roles":["role1"]}'
  && R.addLinkedOverride(null) === null && R.addLinkedOverride({ mode: 'off', roles: ['x'] }).roles === undefined);

// ── words and pool (default role config: role1..role4 active) ──
ok('inherit text: off', R.addLinkedInheritText({}) === 'off');
ok('inherit text: everyone', R.addLinkedInheritText(ON) === 'on: everyone');
ok('inherit text names the roles', R.addLinkedInheritText(ON12) === 'on: Technician, Office', R.addLinkedInheritText(ON12));
ok('inherit text: owner only', R.addLinkedInheritText({ allowAddLinked: true, addRoles: ['owner'] }) === 'on: owner only');
ok('T2334 P3: no private role pool any more', R.addLinkedRolePool === undefined);

// ── wiring ──
const cell = read('components/table/LinkedRecordCell.jsx');
const fw = read('widgets/recordWidgets/FieldWidget.jsx');
const lv = read('widgets/recordWidgets/LinkedViewWidget.jsx');
ok('table cell: resolver + this column\'s override',
   cell.includes('allowAddLinked={resolveAddLinked(lc, widgetColConfig?.columns?.[colId]?.addLinked, user)}'));
ok('field widget (record layout and form): resolver + config.addLinked',
   fw.includes('allowAddLinked={resolveAddLinked(field, config.addLinked, user)}'));
ok('linked view: one verdict feeds all three pickers',
   lv.includes('const _addNew = resolveAddLinked(field, config.addLinked, user);')
   && (lv.match(/allowAddLinked=\{_addNew\}/g) || []).length === 3, (lv.match(/allowAddLinked=\{/g) || []).length);
const all = [cell, fw, lv].join('\n');
const sites = all.match(/allowAddLinked=\{[^\n]*/g) || [];
ok('five picker call sites, none with a hand-written rule',
   sites.length === 5 && sites.every(s => /resolveAddLinked\(|_addNew\}/.test(s)), sites.join(' | '));
ok('no call site rebuilds the rule from canAddByRoles', !/allowAddLinked[^\n]*canAddByRoles/.test(all));
for (const [f, needle] of [
  ['components/widgetConfig/ColumnSettingsPopover.jsx', 'onColPatch({addLinked:v})'],
  ['components/widgetConfig/FieldWidgetDisplayCfg.jsx', 'ch({ addLinked: v })'],
  ['components/widgetConfig/LinkedWidgetConfig.jsx', 'onPatch({ addLinked: v })'],
]) {
  const src = read(f);
  ok(path.basename(f) + ' mounts the ONE override control', src.includes('<AddLinkedOverrideCfg') && src.replace(/\s/g, '').includes(needle.replace(/\s/g, '')));
}
const ctl = read('components/widgetConfig/AddLinkedOverrideCfg.jsx');
ok('control: inherit clears the key', /else onChange\(undefined\)/.test(ctl));
// T2334 P3 (the maintainer 2026-12-10): the SAME control, words and "all" convention as the field's own
// "Roles allowed to add" (fieldEditor/MetaSections AddRolePicker) -- one shape, no private label.
const meta = read('components/fieldEditor/MetaSections.jsx');
ok('control: same RolePicker line as the field editor (title, value mapping)',
   ctl.includes('<RolePicker variant="field" title="Roles allowed to add" value={permsFromRoleList(ov?.roles)}')
   && meta.includes('<RolePicker variant="field" title="Roles allowed to add" value={permsFromRoleList(addRoles)}'));
ok('control: writes through roleListFromPerms like the field editor', ctl.includes('roles: roleListFromPerms(p)') && meta.includes('roleListFromPerms(p)'));
ok('control: no pool, no private hint', !/pool=|hint=/.test(ctl));
ok('RolePicker has no pool parameter', !/pool/.test(read('components/widgetConfig/PanelPrimitives.jsx').match(/export function RolePicker\([^)]*\)/)[0]));
ok('control: a field with + New off is present and disabled, not hidden', /aria-disabled=\{!fieldOn\}/.test(ctl) && /pointer-events-none/.test(ctl));
ok('help entry exists', read('help/registry.js').includes("'link.addNewOverride'"));
const picker = read('components/LinkedRecordPicker.jsx');
ok('picker names its placement to the server (ids only)',
   picker.includes('viaLink: viaLinkOf(brTableId, brFieldId, { pageId, widgetId, viewId, layoutId, recordWidgetId, formId, draft })')
   && picker.includes('? { tableId: brTableId, fieldId: brFieldId, placement }'));

// T2334: a table column's override lives in ONE view's column map, so the active
// view id travels TableGrid -> TableBody -> LinkedRecordCell -> picker placement.
ok('T2334: TableGrid hands the active view to the body', read('components/TableGrid.jsx').includes('cfgViewId: viewScopeId'));
ok('T2334: TableBody hands it to the link cell', read('components/table/TableBody.jsx').includes('viewId={cfgViewId}'));
ok('T2334: the link cell hands it to the picker', read('components/table/LinkedRecordCell.jsx').includes('widgetId={cfgWidgetId} viewId={viewId}'));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
