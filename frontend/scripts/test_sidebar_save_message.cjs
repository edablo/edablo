#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_sidebar_save_message.cjs -- T2297.
 *
 * The Sidebar Setup save toast NAMES the colour and tone it wrote when either
 * changed. Contoso rev 7 saved {olive, light} from a dialog opened on
 * {amber, dark}; the owner remembered choosing dark. The tone is not lost by the
 * code (verify_t2297_sidebar_tone.cjs), so the fix is that the save SAYS what it
 * saved. Loaded for real (src_module.cjs), not grepped.
 *
 * Run: node frontend/scripts/test_sidebar_save_message.cjs
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}
const M = loadModule(path.join(ROOT, 'frontend/src/components/sidebarDraft.js'));
if (M.__error) { console.log('FAIL  could not load sidebarDraft.js: ' + M.__error); process.exit(1); }
const f = M.sidebarSaveMessage;
const label = (id) => ({ olive: 'Olive', amber: 'Amber' })[id];

const contoso = f({ globalColor: 'amber', sidebarTone: 'dark' }, { globalColor: 'olive', sidebarTone: 'tint' }, true, label);
chk('contoso rev 7 case names the colour AND the light tone', /Olive/.test(contoso) && /light tone/.test(contoso), contoso);
chk('...and still says draft + Publish (T2296)', /draft/i.test(contoso) && /Publish/.test(contoso), contoso);
const keep = f({ globalColor: 'amber', sidebarTone: 'dark' }, { globalColor: 'olive', sidebarTone: 'dark' }, true, label);
chk('colour only: the toast says the tone stayed dark', /Olive, dark tone/.test(keep), keep);
const toneOnly = f({ globalColor: 'amber', sidebarTone: 'tint' }, { globalColor: 'amber', sidebarTone: 'dark' }, true, label);
chk('tone only: named too', /Amber, dark tone/.test(toneOnly), toneOnly);
const none = f({ globalColor: 'amber', sidebarTone: 'dark' }, { globalColor: 'amber', sidebarTone: 'dark' }, true, label);
chk('look unchanged (a menu edit): no colour/tone in the sentence', !/tone/.test(none) && /Saved to draft/.test(none), none);
const nullTint = f({ globalColor: null, sidebarTone: null }, { globalColor: null, sidebarTone: 'tint' }, true, label);
chk('null and "tint" are the same tone (no false "changed")', !/tone/.test(nullTint), nullTint);
const flat = f({ globalColor: null, sidebarTone: 'tint' }, { globalColor: 'olive', sidebarTone: 'tint' }, false, label);
chk('non-namespaced tenant: no Publish hint', /^Sidebar saved: sidebar Olive, light tone\.$/.test(flat), flat);
const def = f({ globalColor: 'olive', sidebarTone: 'dark' }, { globalColor: null, sidebarTone: 'dark' }, true, label);
chk('back to the default colour says "Default"', /Default, dark tone/.test(def), def);

const modal = fs.readFileSync(path.join(ROOT, 'frontend/src/components/SidebarSetupModal.jsx'), 'utf8');
chk('the Setup dialog builds its toast with sidebarSaveMessage', modal.includes('sidebarSaveMessage('));

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
