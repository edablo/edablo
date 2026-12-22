#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_t2265_menu_role_gate.cjs -- T2265.
 *
 * A dropdown menu on a section header ("Generate document": the owner's
 * `dropdowns[]` + `dropdown: <id>` on every row, T2057 S3) must behave like the
 * buttons on the bar: each row is gated by ITS OWN roles / ownerOnly / hidden,
 * and a menu with no pressable row is not painted at all. Guarded:
 *   gate   - the REAL utils/roles.canPressButton: empty roles = everyone, a role
 *            list, ownerOnly, the owner always passes;
 *   bar    - the REAL utils/buttonBar with the strip's keep rule: blocked rows
 *            leave the menu, a menu with nothing left is skipped, hidden rows
 *            too, a plain button on the bar is unaffected;
 *   compat - a stored config without dropdowns renders exactly as before;
 *   wiring - ActionButton, ButtonDropdown and RecordButtonStrip all read the
 *            one predicate (no second copy of the rule).
 * Run: node frontend/scripts/test_t2265_menu_role_gate.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 300))); };

const R = loadModule(path.join(SRC, 'utils/roles.js'));
const B = loadModule(path.join(SRC, 'utils/buttonBar.js'));
const V = loadModule(path.join(SRC, 'utils/buttonVisibility.js'));
if (typeof R.canPressButton !== 'function') throw new Error('utils/roles.js no longer exports canPressButton');

const owner = { roles: ['owner'] };
const office = { roles: ['office'] };
const tech = { roles: ['technician'] };

console.log('== gate ==');
ok('no roles -> everyone may press', R.canPressButton({ label: 'x' }, tech));
ok('empty roles -> everyone may press', R.canPressButton({ roles: [] }, tech));
ok('role list admits a holder', R.canPressButton({ roles: ['office'] }, office));
ok('role list refuses a non-holder', !R.canPressButton({ roles: ['office'] }, tech));
ok('ownerOnly refuses a non-owner', !R.canPressButton({ ownerOnly: true }, office));
ok('owner passes ownerOnly and any role list', R.canPressButton({ ownerOnly: true, roles: ['office'] }, owner));

console.log('\n== bar (the strip keep rule) ==');
const header = {
  dropdowns: [{ id: 'dd_docs', label: 'Generate document', icon: 'FilePlus2' }],
  barOrder: ['d:dd_docs', 'b:btn_check'],
};
const n8n = (url) => ({ kind: 'n8n', url, method: 'POST', awaitResult: true });
const buttons = [
  { buttonId: 'btn_ready', label: 'Readiness', icon: 'FileCheck', dropdown: 'dd_docs', visibility: 'dropdown', action: n8n('https://n8n.example/webhook/ready'), confirm: { required: true, message: 'Generate?' }, roles: ['office'] },
  { buttonId: 'btn_ce', label: 'CE declaration', icon: 'BadgeCheck', dropdown: 'dd_docs', visibility: 'dropdown', action: n8n('https://n8n.example/webhook/ce'), ownerOnly: true },
  { buttonId: 'btn_check', label: 'Check documents', action: n8n('https://n8n.example/webhook/check') },
];
const keepFor = (user) => b => !V.isButtonHidden(b) && R.canPressButton(b, user);
const items = (user, list = buttons, hdr = header) => B.barItems(B.normalizeBar(list, hdr), keepFor(user));
const shape = (its) => its.map(i => i.kind === 'dd' ? 'd:' + i.id + '[' + i.buttons.map(b => b.buttonId).join(',') + ']' : 'b:' + i.button.buttonId).join(' ');

ok('owner sees the menu with both rows, then the plain button', shape(items(owner)) === 'd:dd_docs[btn_ready,btn_ce] b:btn_check', shape(items(owner)));
ok('office sees only its row in the menu', shape(items(office)) === 'd:dd_docs[btn_ready] b:btn_check', shape(items(office)));
ok('technician: no pressable row -> NO menu, plain button stays', shape(items(tech)) === 'b:btn_check', shape(items(tech)));
// a row is hidden by visibility:'hidden' (getButtonVis: an explicit visibility wins over the legacy hidden:true)
const hidden = buttons.map(b => (b.buttonId === 'btn_ready' ? { ...b, visibility: 'hidden' } : b));
ok('a hidden row leaves the menu (office then has nothing -> no menu)', shape(items(office, hidden)) === 'b:btn_check', shape(items(office, hidden)));
ok('the menu keeps its label and icon', (() => { const d = items(owner).find(i => i.kind === 'dd'); return d && d.label === 'Generate document' && d.icon === 'FilePlus2'; })());
ok('each row keeps its own action and confirm', (() => { const d = items(owner).find(i => i.kind === 'dd'); return d.buttons[0].action.url.endsWith('/ready') && d.buttons[0].confirm.required === true && d.buttons[1].action.url.endsWith('/ce'); })());

console.log('\n== compat ==');
const flat = [{ buttonId: 'a', label: 'A', action: n8n('https://n8n.example/a') }, { buttonId: 'b', label: 'B', action: n8n('https://n8n.example/b') }];
ok('a config with no dropdowns paints the same flat bar', shape(items(tech, flat, {})) === 'b:a b:b', shape(items(tech, flat, {})));
const ser = B.serializeBar(B.normalizeBar(buttons, header));
ok('serialize keeps every button and the dropdown', ser.buttons.length === 3 && ser.dropdowns.length === 1 && ser.dropdowns[0].icon === 'FilePlus2');

console.log('\n== wiring ==');
const read = p => fs.readFileSync(path.join(SRC, p), 'utf8');
const ab = read('components/ActionButton.jsx');
const dd = read('components/ButtonDropdown.jsx');
const rs = read('components/RecordButtonStrip.jsx');
ok('ActionButton gates with canPressButton', /canPressButton\(button, user\)/.test(ab));
ok('ButtonDropdown filters its rows with canPressButton', /filter\(b => canPressButton\(b, user\)\)/.test(dd));
ok('ButtonDropdown paints nothing when no row is pressable', /if \(!rows\.length\) return null;/.test(dd));
ok('ButtonDropdown builds its menu from the gated rows', /dropdownRows\(rows,/.test(dd));
ok('RecordButtonStrip keep rule includes canPressButton', /canPressButton\(b, user\)/.test(rs));
ok('no surface restates the button gate with canSeeByPerms', ![ab, dd, rs].some(t => /canSeeByPerms\(\{ visibleTo: b(utton)?\.roles/.test(t)));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
