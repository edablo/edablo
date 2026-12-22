#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_carry_into_designer.cjs -- T1765: a builder surface
 * reached from Live carries the reader in; it does not bounce them silently.
 *
 * WHAT IS WORTH GUARDING, and why each is easy to undo by accident:
 *
 *  1. THE CAPABILITY IS UNCHANGED. Raw Data stays Designer-only (T1151). The
 *     fix must read `canDesign(user)` and send everyone else down the SAME
 *     redirect as before. A "simplification" that drops that test turns a
 *     wording fix into a permissions change, and it would look tidier.
 *  2. IT SWITCHES IN PLACE. switchInterfaceMode ends in a reload, which would
 *     discard the very destination the reader is standing on -- the whole point
 *     of the hook. The in-app pair (marker + the preview flag syncInterfaceMode
 *     reads back) is the move HealthPill.goTo documents (T1278). Flipping the
 *     marker alone leaves the edit chrome believing it is still Live.
 *  3. IT SAYS SO. A mode that changes by itself, unannounced, is its own small
 *     surprise: the pill in the corner now reads Designer and nobody said why.
 *  4. IT IS FIXED AT THE DESTINATION, not on the link. Measured 2026-09-19 on a
 *     fresh tenant in Live: of the EIGHT Workspace entries exactly ONE bounced
 *     (databases); snapshots, recovery, automations, webhooks, api-access, users
 *     and roles all opened. So this is a property of the PAGE -- and fixing it
 *     at the page covers every way in (sidebar, the Start screen's tile, a
 *     bookmark, a deep link) instead of the one that was reported.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const hook = fs.readFileSync(path.join(SRC, 'hooks/useCarryIntoDesigner.js'), 'utf8');
const page = fs.readFileSync(path.join(SRC, 'pages/RawDataPage.jsx'), 'utf8');

console.log('== the capability is unchanged ==');
ok('only a reader who can design is carried', /if \(!canDesign\(user\)\) \{ onDenied\?\.\(\); return; \}/.test(hook),
   'without this the fix becomes a permissions change, and a tidier-looking one');
// T2018: a NON-owner still takes the original redirect; an owner without
// Designer is sent to Users (where they grant it) with a sentence, not to /home.
ok('a non-owner still takes the original redirect',
   /if \(!isOwner\) \{ navigate\('\/', \{ replace: true \}\); return; \}/.test(hook)
   && /onDenied: \(\) => leaveRawData\(navigate, isOwner\)/.test(page));
ok('T2018: an owner without Designer lands on Users, told why',
   /navigate\('\/workspace\/users', \{ replace: true \}\)/.test(hook) && /Turn on Designer for your account/.test(hook));

console.log('\n== it switches IN PLACE ==');
ok('the marker is flipped', /setInterfaceMode\('design'\)/.test(hook));
ok('...and so is the preview flag the gate reads back', /setPreviewMode\?\.\(false\)/.test(hook),
   'the marker alone leaves the edit chrome believing it is still Live');
// The CALL, not the word: the hook's header explains why switchInterfaceMode is
// wrong here, and a bare-word test would fail on the explanation -- which is the
// assertion policing its own documentation rather than the code.
ok('no reload: switchInterfaceMode is never CALLED here',
   !/switchInterfaceMode\s*\(/.test(hook) && !/import \{[^}]*switchInterfaceMode/.test(hook),
   'a reload would discard the destination the reader is standing on');

console.log('\n== it says so ==');
ok('the switch is announced', /showToast\(/.test(hook) && /open in Designer/.test(hook),
   'a mode that changes by itself, unannounced, is its own surprise');

console.log('\n== it is fixed at the DESTINATION ==');
ok('the page owns the decision, not a link handler', /useCarryIntoDesigner\(\{ user, ready:/.test(page));
// The sidebar must NOT grow a private copy of this: two answers to "what happens
// when Databases is clicked in Live" is how the two drift.
for (const f of ['components/SidebarNav.jsx', 'components/SidebarNavMenu.jsx', 'components/Sidebar.jsx']) {
  const p = path.join(SRC, f);
  if (!fs.existsSync(p)) continue;
  ok(`${f} has no private copy of the switch`, !/setInterfaceMode\('design'\)/.test(fs.readFileSync(p, 'utf8')),
     'the destination answers this once, for every way in');
}

console.log('\n== an explicit switch OUT of Designer wins (T1924) ==');
// the maintainer 2026-10-19: Live on the Databases page reloaded in place, the carry saw
// a Live reader on a Designer page and switched straight back. The switch must
// LEAVE the page; the carry stays for arrivals.
const iv = fs.readFileSync(path.join(SRC, 'state/interfaceView.js'), 'utf8');
const layout = fs.readFileSync(path.join(SRC, 'components/Layout.jsx'), 'utf8');
ok('leaving Designer on a Designer-only page navigates away instead of reloading',
   /else if \(mode !== 'design' && isDesignerOnlyPath\(window\.location\.pathname\)\) \{\s*window\.location\.assign\(getLastAwayPage\(\) \|\| BASENAME \+ '\/'\)/.test(iv),
   'a reload in place lands Live on Raw Data and the carry undoes the switch');
ok('Raw Data is on the Designer-only list', /DESIGNER_ONLY = \[[^\]]*'\/workspace\/databases'/.test(iv));
ok('the remembered page is never Designer-time and never a Designer-only page',
   /if \(getInterfaceMode\(\) === 'design' \|\| isDesignerOnlyPath\(pathname\)\) return;/.test(iv));
ok('Layout records the page on every navigation', /rememberAwayPage\(window\.location\.pathname, window\.location\.search\)/.test(layout));
ok('the carry itself is unchanged (arrivals still carried)', /setInterfaceMode\('design'\)/.test(hook) && /isModeSwitching\(\)/.test(hook));

// Behaviour, not only shape: run the real path helpers.
{
  const store = {};
  const consts = (iv.match(/^const (BASENAME|DESIGNER_ONLY|AWAY_KEY) = .*$/gm) || []).join('\n');
  ok('the three constants are found in the source', consts.split('\n').length === 3, consts);
  const body = consts + '\n' + iv.slice(iv.indexOf('// ── Designer-only pages (T1924)'), iv.indexOf('// ── read namespace'));
  const getInterfaceMode = () => store.edablo_iface_mode || 'live';
  const readSessionRaw = (k, fb) => (k in store ? store[k] : fb);
  const writeSessionRaw = (k, v) => { store[k] = String(v); };
  const mod = new Function('getInterfaceMode', 'readSessionRaw', 'writeSessionRaw',
    body.replace(/export function/g, 'function') + '\nreturn { isDesignerOnlyPath, rememberAwayPage, getLastAwayPage };')(getInterfaceMode, readSessionRaw, writeSessionRaw);
  ok('/panel/workspace/databases is Designer-only', mod.isDesignerOnlyPath('/panel/workspace/databases'));
  ok('/panel/workspace/databases/12/r/3 is Designer-only', mod.isDesignerOnlyPath('/panel/workspace/databases/12/r/3'));
  ok('/panel/workspace/databasesX is not', !mod.isDesignerOnlyPath('/panel/workspace/databasesX'));
  ok('/panel/workspace/users is not', !mod.isDesignerOnlyPath('/panel/workspace/users'));
  ok('nothing remembered -> null (caller falls back to home)', mod.getLastAwayPage() === null);
  mod.rememberAwayPage('/panel/orders', '?tab=2');
  ok('a Live page is remembered with its query', mod.getLastAwayPage() === '/panel/orders?tab=2', mod.getLastAwayPage());
  mod.rememberAwayPage('/panel/workspace/databases', '');
  ok('arriving on Databases does not overwrite it', mod.getLastAwayPage() === '/panel/orders?tab=2', mod.getLastAwayPage());
  store.edablo_iface_mode = 'design';
  mod.rememberAwayPage('/panel/designer-only-draft', '');
  ok('pages visited in Designer are not remembered', mod.getLastAwayPage() === '/panel/orders?tab=2', mod.getLastAwayPage());
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
