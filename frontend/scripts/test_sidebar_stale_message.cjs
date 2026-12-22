#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_sidebar_stale_message.cjs -- T1782.
 *
 * A 409 FROM THIS ENDPOINT IS NOT A FAILURE, AND THE WORDING DECIDES WHETHER
 * THE PERSON KNOWS THAT. Both sidebar writers used to say "Sidebar save
 * failed: …" for every error. For a stale write that sentence is wrong twice
 * over: nothing broke, and retrying -- the thing "failed" invites -- cannot
 * help, because somebody else saved a newer menu and the only way forward is
 * to load it. T1767 split the same two readings apart in SaveErrorBanner for
 * page configs, on the same grounds.
 *
 * The helper is loaded for real, not read as text: a message this test only
 * grepped for would still pass if the branch that selects it were removed.
 *
 * Run: node frontend/scripts/test_sidebar_stale_message.cjs
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const DRAFT = path.join(ROOT, 'frontend/src/components/sidebarDraft.js');

let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

const M = loadModule(DRAFT);
if (M.__error) { console.log('FAIL  could not load sidebarDraft.js: ' + M.__error); process.exit(1); }

console.log('the code the server sends is the code the client branches on');
chk('the constant matches the server literal', M.STALE_SIDEBAR_CODE === 'stale_sidebar_config');
// The server side of this pair is asserted in backend/scripts/test_sidebar_rev.py
// ("named so a client can branch on it"). Two halves of one contract, so both
// are pinned -- a rename on either side has to break a test.
const routerSrc = fs.readFileSync(path.join(ROOT, 'backend/router_sidebar.py'), 'utf8');
chk('...and the router really emits that string', routerSrc.includes('"stale_sidebar_config"'));

console.log('');
console.log('the sentence a stale 409 gets');
const stale = M.staleSidebarMessage({ code: 'stale_sidebar_config', message: 'whatever' });
chk('a stale 409 gets its own message', typeof stale === 'string' && stale.length > 0, stale);
chk('it says somebody ELSE changed it, not that saving failed',
    /someone else/i.test(stale) && !/failed/i.test(stale), stale);
chk('and it says what to DO -- retrying is useless, reloading is not',
    /reload/i.test(stale), stale);

console.log('');
console.log('everything else keeps the caller\'s own wording');
chk('another 409 is not treated as stale',
    M.staleSidebarMessage({ code: 'something_else', message: 'x' }) === null);
chk('a plain error with no code is not treated as stale',
    M.staleSidebarMessage(new Error('network down')) === null);
chk('null/undefined do not throw',
    M.staleSidebarMessage(null) === null && M.staleSidebarMessage(undefined) === null);

console.log('');
console.log('BOTH writers use it -- a guard that depends on the screen is worse than none');
for (const w of ['frontend/src/state/sidebarEditStore.js',
                 'frontend/src/components/SidebarSetupModal.jsx']) {
  const t = fs.readFileSync(path.join(ROOT, w), 'utf8');
  chk(`${path.basename(w)} consults staleSidebarMessage`, t.includes('staleSidebarMessage('));
  chk(`${path.basename(w)} still has a fallback for ordinary failures`, /save failed/i.test(t));
}
// The in-place editor must also DROP its draft, or the person goes on editing a
// version that no longer exists and every later save 409s.
const store = fs.readFileSync(path.join(ROOT, 'frontend/src/state/sidebarEditStore.js'), 'utf8');
chk('the in-place editor drops its stale draft so the next gesture re-bootstraps',
    /if \(stale\) full = null;/.test(store));

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
