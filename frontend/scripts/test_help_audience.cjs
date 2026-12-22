#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_help_audience.cjs -- T1747 pt. 1: WHO gets which half
 * of Help, and that the client's answer matches the server's.
 *
 * THE BUG THIS REPLACES IS THE REASON FOR EVERY ASSERTION BELOW. The "?" button
 * rendered on `editMode` (the designer capability) while the backend answered
 * owner-only, so a non-owner designer saw the control and got a 403 reading
 * "Owner only" -- a gate contradicting the control that offers it. At the same
 * time no other role could reach the guide at all, although GET /api/help/article
 * has always been open to every authenticated user. Both halves of that are easy
 * to reintroduce, and neither fails loudly: one produces a 403 for a reader who
 * was invited to click, the other produces a button nobody sees.
 *
 * SO THE PROPERTY IS A PAIR, not a single gate:
 *   the guide  -- no capability test anywhere on the path
 *   the chat   -- canDesign, the same predicate ai_gate uses server-side
 *                 (FEATURES['help-ask'] is can_admin_workspace = owner OR designer)
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 220))); };

const topbar  = fs.readFileSync(path.join(SRC, 'components/Topbar.jsx'), 'utf8');
const panel   = fs.readFileSync(path.join(SRC, 'components/HelpPanel.jsx'), 'utf8');
const browser = fs.readFileSync(path.join(SRC, 'components/HelpBrowser.jsx'), 'utf8');

console.log('== the guide reaches every role ==');
ok('the Topbar renders Help unconditionally', /\n\s*<HelpPanel \/>/.test(topbar) && !/\{editMode && <HelpPanel/.test(topbar),
   'editMode here is what hid the guide from every non-designer');
ok('the browser is rendered when the reader cannot ask',
   /\{\(!mayAsk \|\| tab === 'guide'\)\s*&&\s*<HelpBrowser \/>\}/.test(panel),
   'a reader with no chat must still land on the guide, not on an empty popover');
ok('nothing on the guide path tests a capability',
   !/canDesign|canEditInterface|isOwner/.test(browser),
   'the guide is reading, not a privilege');

console.log('\n== the chat keeps the audience the SERVER allows ==');
ok('the chat half is gated on canDesign', /const mayAsk = canDesign\(user\);/.test(panel));
// The CALL, not the word. HelpPanel's own comment says "canDesign, NOT
// canEditInterface" -- a bare-word test fails on that sentence, which is the
// assertion policing its own documentation instead of the code. Second time this
// bit me today (see T1765); hence the explicit shape.
ok('...and not on the MODE', !/canEditInterface\s*\(/.test(panel),
   'an owner reading their panel in Live is still entitled to ask; gating on the mode '
   + 'would reproduce the old bug from the other side');
ok('the ask tab is only offered when asking is possible',
   /\{mayAsk && tab === 'ask' &&/.test(panel) && /\{mayAsk && \(/.test(panel),
   'a switch with one position reads as something withheld');

console.log('\n== the index is derived from the files, not restated ==');
ok('the browser asks the server for the list', /apiGet\('\/api\/help\/index'/.test(browser),
   'a hard-coded list goes stale the first time somebody adds an article -- which is '
   + 'exactly the failure point 3 of this ticket is about');
ok('search goes to the server, over bodies', /\?q=' \+ encodeURIComponent/.test(browser),
   'filtering titles in the client answers "did you already know what it is called"');
ok('the article opens through the SHARED modal', /HelpArticleModal/.test(browser),
   'two renderers for one article is two places for it to look different');

const help = fs.readFileSync(path.join(__dirname, '..', '..', 'backend', 'router_help.py'), 'utf8');
console.log('\n== the server halves agree with the client halves ==');
ok('/ask is the AI-gated one', /@router\.post\("\/ask"\)[\s\S]{0,700}?require_ai\(current, "help-ask"\)/.test(help));
ok('/article is open to any authenticated user',
   /@router\.get\("\/article"\)[\s\S]{0,200}?current=Depends\(get_current_user\)/.test(help)
   && !/@router\.get\("\/article"\)[\s\S]{0,300}?_require_owner/.test(help));
ok('/index is open to any authenticated user',
   /@router\.get\("\/index"\)[\s\S]{0,200}?current=Depends\(get_current_user\)/.test(help)
   && !/@router\.get\("\/index"\)[\s\S]{0,400}?require_ai/.test(help),
   'the index lists what /article already serves to everyone');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
