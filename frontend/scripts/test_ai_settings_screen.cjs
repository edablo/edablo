#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_ai_settings_screen.cjs -- T1805
 *
 * The screen that turns AI back on, and the three things that can silently
 * decouple from it.
 *
 * Background: `ai_settings.save()` shipped with NO caller (T1753 S5). T1805
 * gave it an owner-only PUT and this page. T1793 had already flipped the default
 * to OFF, so this is not a convenience -- it is the only exit from the state
 * every new workspace now starts in, and the 403 users meet points at it BY NAME
 * in prose.
 *
 * Run: node frontend/scripts/test_ai_settings_screen.cjs
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const ROOT = path.join(__dirname, '..', '..');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

let pass = 0, fail = 0;
const ok = (label, cond, detail) => {
  cond ? pass++ : fail++;
  console.log((cond ? 'ok    ' : 'FAIL  ') + label + (cond ? '' : '  -- ' + JSON.stringify(detail)));
};

const sections = rd('config/systemSections.js');
const app = rd('App.jsx');
const page = rd('pages/AiSettingsPage.jsx');
const usage = fs.readFileSync(path.join(ROOT, 'backend', 'ai_usage.py'), 'utf8');

// Prove the reads landed before concluding anything from them (KL-1085): four
// empty strings would make every `!/x/.test(s)` below pass and prove nothing.
ok('all four sources were read', [sections, app, page, usage].every((s) => s.length > 400),
   [sections.length, app.length, page.length, usage.length]);

// -- 1. the rail entry and the router agree, for EVERY workspace subsection.
//
// Checked across the whole table rather than only the new row: chrome that
// offers a page the router does not serve is a dead link, and chrome missing for
// a page that exists is a screen nobody can reach. Both failures are invisible
// to the build, and the second is exactly what T1805 is fixing -- an endpoint
// with no way to it.
const subs = [...sections.matchAll(/\{\s*id:\s*'(\w+)'[^}]*url:\s*'([^']+)'/g)].map((m) => ({ id: m[1], url: m[2] }));
ok('the workspace subsections parsed', subs.length >= 9, subs.map((s) => s.id));
const routes = new Set([...app.matchAll(/<Route path="([^"]+)"/g)].map((m) => m[1]));
ok('App.jsx routes parsed', routes.size >= 10, routes.size);
for (const { id, url } of subs) {
  ok(`${id}: its url '${url}' is a route App.jsx actually serves`, routes.has(url), [...routes]);
}

// -- 2. the AI entry specifically: owner-only on BOTH sides.
//
// The rail is owner-gated and never developer-gated (INSTRUKCJA: gating on
// developer would need a dev tenant and would cut a client tenant's owner off
// from their own settings). The route's server side is `require_owner` in
// router_ai; an entry that offered the page to anyone else would advertise a
// door the API refuses.
const aiLine = (sections.split('\n').find((l) => l.includes("id: 'sys_ai'")) || '');
ok('the AI rail entry exists', aiLine.length > 20, aiLine.slice(0, 60));
ok('the AI rail entry is ownerOnly', /ownerOnly:\s*true/.test(aiLine), aiLine.trim().slice(0, 120));
ok('the AI rail entry points at /workspace/ai', /url:\s*'\/workspace\/ai'/.test(aiLine), aiLine.trim().slice(0, 120));
const aiRouteBlock = app.slice(app.indexOf('<Route path="/workspace/ai"'), app.indexOf('<Route path="/workspace/ai"') + 220);
ok('the route is wrapped in SystemProtected like its eight neighbours',
   /SystemProtected/.test(aiRouteBlock), aiRouteBlock.slice(0, 120));
ok('the page refuses non-owners on its own, not only via the rail',
   /real_role === 'owner'/.test(page) && /owners only/.test(page));

// -- 3. the refusal's prose and the route are ONE fact, written in two places.
//
// The 403 names the destination as text ("Workspace > AI") because a user needs
// a place, not an endpoint. That string cannot be built from the route
// constant, so nothing mechanical ties them -- rename the page and the sentence
// is wrong with nothing failing. This pair of assertions IS the tie.
ok('the AI refusal names a destination (T1805 scope 3)',
   /An owner can turn them on in Workspace > AI\./.test(usage), 'detail= not found');
ok('...and that destination still exists as a route',
   routes.has('/workspace/ai'));
ok('...and the label in the refusal matches the label in the rail',
   /label:\s*'AI'/.test(aiLine), aiLine.trim().slice(0, 120));
// The superseded wording must be GONE, not merely outvoted: it was true while
// no screen existed and is a dead end now.
ok('the old "off until an owner turns them on" dead end is gone',
   !/They are off until an owner turns them on/.test(usage));

// -- 4. saving the toggle must not wipe what the screen never showed.
//
// The PUT merges server-side against what is stored, so a partial body is the
// safe one. `features` (per-feature overrides) has no control on this page, so
// sending it would mean sending a value the screen invented.
ok('the page saves the kill-switch and the three budgets',
   ['enabled', 'dailyCalls', 'dailyTokens', 'userDailyCalls'].every((k) => page.includes(k)));
const saveBody = page.slice(page.indexOf('const body = {'), page.indexOf('apiPut('));
ok('the save body was located', saveBody.length > 40 && saveBody.length < 600, 'len=' + saveBody.length);
ok('the page never sends `features` -- it has no control for them',
   !/features/.test(saveBody), saveBody.trim().slice(0, 200));
ok('the page PUTs the settings route it reads', /apiPut\('\/api\/ai\/settings'/.test(page));
ok('...and reads the same one', /apiGet\('\/api\/ai\/settings'/.test(page));

// -- 5. an empty budget box is a person mid-edit, not a request for "unlimited".
// The parse happens once, on save. If `parseBudget` ever returned 0 for junk,
// clearing a field would silently mean "no limit" -- the one wrong answer that
// looks calm. The function is LOADED, not cut out of the page by text: it lives
// in its own module for exactly that reason (check_harness_anchor, T1655).
const parseBudget = requireExport(path.join(SRC, 'utils', 'aiBudget.js'), 'parseBudget');
ok('the budget parser loaded', typeof parseBudget === 'function', typeof parseBudget);
ok('the page uses it rather than parsing inline',
   /parseBudget\(/.test(page) && !/parseInt/.test(page));
for (const [input, expect] of [['0', 0], ['20', 20], ['', null], ['  ', null], ['-1', null], ['abc', null], ['3.7', 3]]) {
  ok(`parseBudget(${JSON.stringify(input)}) -> ${JSON.stringify(expect)}`, parseBudget(input) === expect, parseBudget(input));
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
