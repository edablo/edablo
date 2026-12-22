#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_start_screen.cjs -- T1752 S1/S2: who sees the Start
 * screen, who sees a sentence, and which sentence.
 *
 * WHAT IS WORTH GUARDING, and it is not the pixels:
 *
 *  1. A MENU THAT HAS NOT LOADED MUST CLAIM NOTHING. "No sections" and "we have
 *     not asked yet" are one keystroke apart and mean opposite things. If a
 *     pending menu read as empty, a real tenant would flash the Start screen
 *     over its own pages on every navigation, and a real user would be told
 *     "there are no pages for Technician" about a tenant full of them -- a
 *     sentence they would then repeat to their administrator.
 *  2. A RESTRICTED USER MUST NOT LEARN THAT A PAGE EXISTS. The 'missing' answer
 *     is deliberately the same for a typo and for a page their role may not see;
 *     splitting them is an existence leak, and it is the kind that looks like an
 *     improvement in a diff.
 *  3. THE START SCREEN IS FOR SOMEONE WHO CAN ACT. Offering "create a table" to
 *     a reader who cannot is worse than the blank it replaces.
 *  4. Each tile the TOUR anchors must carry its attribute as a LITERAL, or the
 *     anchor sweep in test_panel_tour.cjs cannot see it -- and an unchecked
 *     anchor is how a tour step silently stops firing (T1740).
 */
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

const startBranch = requireExport(path.join(SRC, 'components/NoPageHere.jsx'), 'startBranch');

let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const eq = (l, got, want) => ok(l + ' -> ' + want, got === want, 'got ' + got);

console.log('== a tenant with nothing built ==');
eq('owner/designer, no sections', startBranch({ canDesign: true, hasClientSections: false }), 'start');
eq('...even while a page is role-blocked', startBranch({ canDesign: true, roleBlocked: true, hasClientSections: false }), 'start');
eq('a plain user with a role', startBranch({ canDesign: false, role: 'role1', hasClientSections: false }), 'role');
eq('a plain user with no role at all', startBranch({ canDesign: false, hasClientSections: false }), 'missing');

console.log('\n== the menu has not answered yet: claim NOTHING ==');
for (const unknown of [undefined, null]) {
  eq(`designer, hasClientSections=${unknown}`, startBranch({ canDesign: true, hasClientSections: unknown }), 'missing');
  eq(`user with a role, hasClientSections=${unknown}`,
     startBranch({ canDesign: false, role: 'role1', hasClientSections: unknown }), 'missing');
}
// The one thing a pending menu MAY still answer, because it does not depend on
// the menu at all: the caller already knows the page is in nav but blocked.
eq('role-blocked is still role-blocked while pending',
   startBranch({ canDesign: false, roleBlocked: true, hasClientSections: null }), 'blocked');

console.log('\n== an established tenant is untouched ==');
eq('designer, sections exist', startBranch({ canDesign: true, hasClientSections: true }), 'missing');
eq('user with a role, sections exist', startBranch({ canDesign: false, role: 'role1', hasClientSections: true }), 'missing');
eq('role-blocked wins over "missing"', startBranch({ canDesign: false, roleBlocked: true, hasClientSections: true }), 'blocked');

console.log('\n== the sentences, and the one that must stay ambiguous ==');
const src = fs.readFileSync(path.join(SRC, 'components/NoPageHere.jsx'), 'utf8');
// T2296: the sentences live in the translation layer (common:noPage.*), so the
// wording is checked in the English source locale and the wiring in the component.
const noPage = JSON.parse(fs.readFileSync(path.join(SRC, 'i18n/locales/en/common.json'), 'utf8')).noPage || {};
ok('the role sentence names the role and the person who can help',
   /t\('noPage\.noPagesForRole', \{ role: roleLabel\(role\) \}\)/.test(src)
   && /no pages for \{\{role\}\} yet/.test(noPage.noPagesForRole || '') && /ask your administrator/.test(noPage.noPagesForRole || ''));
ok("'missing' is still the unchanged sentence -- no existence leak",
   /t\('noPage\.missing'\)/.test(src) && noPage.missing === "This page doesn't exist.");

console.log('\n== the Start screen offers only what works today ==');
const start = fs.readFileSync(path.join(SRC, 'components/StartScreen.jsx'), 'utf8');
// T2294: the screen's texts live in the translation layer (templates:start.*), so
// a sentence this file used to find in the JSX is looked up where it now lives.
const startTexts = JSON.parse(fs.readFileSync(path.join(SRC, 'i18n/locales/en/templates.json'), 'utf8')).start;
ok('the three v1 tiles are the shipped features',
   /data-start-tile="data"/.test(start) && /data-start-tile="template"/.test(start)
   && /data-start-tile="invite"/.test(start));
ok('T2150: the Describe tile is present whether AI is on or off (greyed WITH a reason, owner gets the way to the switch)',
   /data-start-tile="describe"/.test(start) && /\/workspace\/ai/.test(start) && /tt\('start\.aiOffOwner'\)/.test(start)
   && /AI is off for this workspace/.test(startTexts.aiOffOwner) && /AI is off for this workspace/.test(startTexts.aiOffOther));
ok('tour anchors are LITERAL, so the anchor sweep can check them',
   !/data-start-tile=\{testId\}/.test(start),
   'an attribute written from a prop is invisible to test_panel_tour.cjs');
// T2294: the gallery opens with ZERO tables -- the tile that used to be greyed
// ("Add a table first") is the one a brand-new tenant needs most. The old V2
// 'apptemplate' slot is that same tile, shipped, so no slot list remains.
ok('T2294: the template tile opens the gallery and is never disabled',
   /data-start-tile="template"[^>]*onClick=\{openTemplateGallery\}/s.test(start)
   && !/disabled=\{noTables\}/.test(start) && !/Add a table first/.test(start));
ok('T2294: its texts go through the translation layer',
   /title=\{tt\('start\.tileTitle'\)\}/.test(start) && /body=\{tt\('start\.tileBody'\)\}/.test(start));
ok('T2294: no dead slot list is left behind', !/V2_TILES/.test(start));
ok('the checklist is DERIVED, not a stored flag',
   /getBrTables\(\)/.test(start) && /api\/config\/menu/.test(start) && !/setUiPref/.test(start),
   'a stored tick outlives the thing it claims');
// Two of the four rows can only tick as this screen goes away (a page in the menu
// IS what replaces it, and "published" means a page someone else can open).
// Measured on beta: table ✓, invited ✓, page ✗, published ✗ -- correct, and it
// reads as a stuck tracker unless the screen says where the list ends.
ok('...and the list says why two rows tick on the way out',
   /tt\('start\.stepsNote'\)/.test(start) && /this screen steps aside once you have one/.test(startTexts.stepsNote),
   'a list that looks stuck is worse than one that names its own end');
ok('"published" asks whether anyone ELSE can see a page, not whether publish ran',
   /noOfflineReport: true \}\)\s*\n?\s*\.then\(d => \{ if \(alive\) setPublished/.test(start)
   || /setPublished\(\(d\?\.menu \|\| \[\]\)\.some\(s => !s\?\.system\)\)/.test(start),
   'publishing an empty interface publishes nothing anyone can open');
ok('Designer is opened through the ONE mode-switch function',
   /switchInterfaceMode\('design', \{ setPreviewMode \}\)/.test(start),
   'the four-step ritual lives in interfaceView.js; a copy drifts on step three');
// The in-app variant is allowed and is NOT a copy of that ritual: HealthPill.goTo
// documents it (T1278) because a reload would discard the destination. What must
// not happen is the mode being flipped without the preview flag that
// syncInterfaceMode reads back -- that pair is the whole of the in-app move.
ok('...and a builder surface is opened IN-APP, with the preview flag flipped too',
   /setInterfaceMode\('design'\); setPreviewMode\?\.\(false\)/.test(start),
   'Raw Data is Designer-only: from Live the route bounces back to /home');
ok('the data tile uses that path, not a bare navigate',
   /onClick=\{\(\) => openBuilder\('\/workspace\/databases'\)\}/.test(start));

console.log('\n== the empty states name an ADDRESSEE ==');
// Reached on beta for the page (both modes) but NOT for the record: that branch
// needs a record layout that EXISTS and is EMPTY, and a widget with no layout
// picked refuses to open one at all (RecordHostStack's own rule). So the wiring
// is pinned here instead of clicked -- see the ticket's closing note.
const empties = fs.readFileSync(path.join(SRC, 'components/EmptyStates.jsx'), 'utf8');
const rec = fs.readFileSync(path.join(SRC, 'components/RecordDetailBody.jsx'), 'utf8');
ok('the record state is wired with the capability, not a guess',
   /<EmptyRecordLayout canFix=\{canDesign\(user\)\}/.test(rec),
   'who can fix it decides which half of the message they get');
ok('...and someone who cannot act is told who can',
   /Ask whoever set up this panel to add one\./.test(empties));
ok('the page state distinguishes Designer from Live',
   /editMode \? \(/.test(empties) && /still empty — nothing has been added/.test(empties));
ok('the sidebar state offers the way in rather than a full stop',
   /Add the first one/.test(empties));

console.log('\n== T2018: owner of an empty tenant WITHOUT Designer ==');
eq('owner, no Designer, no sections', startBranch({ canDesign: false, isOwner: true, hasClientSections: false }), 'owner-setup');
eq('owner WITH Designer still gets the Start screen', startBranch({ canDesign: true, isOwner: true, hasClientSections: false }), 'start');
eq('owner, no Designer, menu pending -> claim nothing', startBranch({ canDesign: false, isOwner: true, hasClientSections: undefined }), 'missing');
eq('owner, no Designer, sections exist -> unchanged', startBranch({ canDesign: false, isOwner: true, hasClientSections: true }), 'missing');
ok('the owner-setup screen points to Users',
   /to="\/workspace\/users"/.test(fs.readFileSync(path.join(SRC, 'components/NoPageHere.jsx'), 'utf8')));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
