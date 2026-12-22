#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_page_chrome.cjs -- T1670
 *
 * The page-chrome rules, now that they live in a file of their own and can be
 * asserted without a browser. They could not before: they sat inside a 900-line
 * component, so the only way to ask "does a restricted view still render?" was to
 * open the app.
 *
 * The rules are older than this file and each carries its ticket. Two of them are
 * the kind that fail QUIETLY:
 *   T861 -- per-view role visibility was authored and read NOWHERE, so a view set
 *           to "Office only" stayed in front of every other role. The filter is
 *           the fix; an assertion that only counts views would not notice it
 *           coming back.
 *   T63  -- the tab bar is chrome only when there is a choice, EXCEPT in Designer,
 *           where it hosts "+ Add view". Hiding it at one view would strand the
 *           designer with no way to add a second, which is a dead end rather than
 *           a cosmetic slip.
 */
'use strict';
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const CHROME = path.join(__dirname, '..', 'src', 'utils', 'pageChrome.js');
const pageChrome = requireExport(CHROME, 'pageChrome');
const visibleTabs = requireExport(CHROME, 'visibleTabs');   // T1749

let pass = 0, fail = 0;
const ok = (l, c, d) => { c ? pass++ : fail++; console.log((c ? 'ok    ' : 'FAIL  ') + l + (c ? '' : '  -- ' + JSON.stringify(d))); };

const owner = { role: 'owner' };
const tech = { role: 'technik', roles: ['technik'] };
const view = (id, extra) => ({ id, ...extra });
const cfg = (...views) => ({ views });

ok('the module loaded', typeof pageChrome === 'function');

// ── T861: a view gated to another role must not reach this viewer ────────────
{
  const c = cfg(view('v1'), view('v2', { visibleTo: ['ksiegowa'] }));
  const asTech = pageChrome({ config: c, activeView: c.views[0], user: tech, editMode: false });
  ok('a view restricted to another role is filtered OUT for a plain viewer',
     asTech.views.length === 1 && asTech.views[0].id === 'v1', asTech.views.map((v) => v.id));
  ok('...and allViews still reports the unfiltered truth, so nothing is lost silently',
     asTech.allViews.length === 2, asTech.allViews.length);
  const asOwner = pageChrome({ config: c, activeView: c.views[0], user: owner, editMode: true });
  ok('the owner keeps seeing everything', asOwner.views.length === 2, asOwner.views.length);
}

// ── T63: the tab bar is chrome only when there is a choice -- except in Designer
{
  const one = cfg(view('v1'));
  ok('one view in Live renders no tab bar -- a lone tab is noise',
     pageChrome({ config: one, activeView: one.views[0], user: tech, editMode: false }).showViewTabs === false);
  ok('...but Designer ALWAYS keeps it, or there is no way to add a second view',
     pageChrome({ config: one, activeView: one.views[0], user: owner, editMode: true }).showViewTabs === true);
  const two = cfg(view('v1'), view('v2'));
  ok('two visible views show the bar in Live too',
     pageChrome({ config: two, activeView: two.views[0], user: tech, editMode: false }).showViewTabs === true);
}

// ── T261/T755/T824: the document actions and the row that holds them ─────────
{
  const c = cfg(view('v1', { allowCopyLink: false }));
  ok('copy-link is opt-OUT: false turns it off',
     pageChrome({ config: c, activeView: c.views[0], user: owner, editMode: false }).allowCopyLink === false);
  const d = cfg(view('v1'));
  ok('...and absent means ON, which is what `!== false` encodes',
     pageChrome({ config: d, activeView: d.views[0], user: owner, editMode: false }).allowCopyLink === true);
}
{
  // The row and the tabs are gated SEPARATELY on purpose: a single-view page in
  // Live is exactly where the export matters most, so hiding the tab must not
  // take the actions with it.
  const c = cfg(view('v1'));
  const r = pageChrome({ config: c, activeView: c.views[0], user: owner, editMode: false });
  ok('one view in Live: no tabs, but the action row survives',
     r.showViewTabs === false && r.showActionRow === true, r);
}

// ── shapes the page can legitimately hand it ────────────────────────────────
ok('no config at all does not throw', (() => {
  const r = pageChrome({ config: null, activeView: null, user: owner, editMode: false });
  return Array.isArray(r.views) && r.views.length === 0;
})());
ok('a config with no views is empty, not undefined',
   pageChrome({ config: {}, activeView: null, user: owner, editMode: true }).allViews.length === 0);

// ── T1749: the tab's own condition, on top of the role filter ───────────────
//
// KL-1085: assert the SHAPE OF THE INPUT before the output. A harness whose
// module half-loaded returns [] from every call, and [] reads as "the filter
// hid everything" -- a plausible wrong answer rather than an obvious failure.
ok('visibleTabs is actually loaded (not a half-loaded module)',
   typeof visibleTabs === 'function', { got: typeof visibleTabs });

const V = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];
const ids = (r) => r.map(v => v.id).join(',');

ok('no verdicts at all: every tab stands', ids(visibleTabs(V, {}, false)) === 'a,b,c');
ok('a false verdict removes exactly that tab',
   ids(visibleTabs(V, { b: false }, false)) === 'a,c');
ok('pending is NOT shown -- an unanswered tab must not flash in and out',
   ids(visibleTabs(V, { b: 'pending' }, false)) === 'a,c');
ok('a passing rule leaves no verdict, so the tab stands',
   ids(visibleTabs(V, { b: undefined }, false)) === 'a,b,c');

// The two refusals. Both are T1123, and both are the kind that would "work"
// if removed -- which is why they need an assertion rather than a comment.
ok('Designer shows every tab, whatever the verdicts say',
   ids(visibleTabs(V, { a: false, b: false, c: 'pending' }, true)) === 'a,b,c');
ok('every rule saying no still leaves the FIRST tab, never an empty strip',
   ids(visibleTabs(V, { a: false, b: false, c: false }, false)) === 'a');
ok('...and the same when all of them are merely pending',
   ids(visibleTabs(V, { a: 'pending', b: 'pending', c: 'pending' }, false)) === 'a');

// A rule may never GRANT. The role filter runs first and produces the list this
// function receives, so a tab the role cannot see is not in `views` at all --
// no verdict can put it back.
ok('a verdict for an id that is not in the list changes nothing',
   ids(visibleTabs(V, { zzz: false }, false)) === 'a,b,c');

// Shapes the page can legitimately hand it.
ok('no views does not throw', ids(visibleTabs(undefined, {}, false)) === '');
ok('no verdict map does not throw', ids(visibleTabs(V, undefined, false)) === 'a,b,c');
ok('an empty list stays empty rather than becoming a one-tab list',
   visibleTabs([], { x: false }, false).length === 0);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
