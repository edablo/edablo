#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_panel_tour.cjs -- T1542 part (2): the first-run tour.
 *
 * WHAT IS WORTH GUARDING HERE is not "five bubbles exist" -- it is the two rules
 * that came out of building it, both of which are easy to undo by accident:
 *
 *  1. A STEP WHOSE ANCHOR IS NOT ON SCREEN WAITS; it is never shown floating.
 *     Two of the five confirmed bubbles point at Designer-only controls, and the
 *     tour runs at first entry, in Live. Showing them anyway would teach controls
 *     the reader cannot find. The maintainer's call: three now, two after the switch.
 *  2. "SEEN" IS A SET, NOT A BOOLEAN. If it were a boolean, finishing the three
 *     visible bubbles would mark the tour done and the other two would never
 *     appear -- the feature would look complete and silently deliver 3/5.
 *  3. T1740: EVERY STEP MUST BE REACHABLE BY SOMEBODY. Two ways it stopped being:
 *     the `mode` bubble pointed at a pill that an owner WITHOUT the designer
 *     capability does not have, and `template` pointed inside a modal the tour
 *     never opens. Both fail the same silent way -- the step waits for an anchor
 *     that will not come, which is indistinguishable from a finished tour. So the
 *     branch gate and the fallback anchor are guarded here, not just the anchors.
 *  4. T1740: "seen" also lives on the ACCOUNT (T1526 ui-prefs), because closing the
 *     tour on the laptop has to close it on the tablet. The browser copy stays as
 *     a first-paint cache, and the two merge as a UNION.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'widgets', '..', 'components', 'PanelTour.jsx');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const src = fs.readFileSync(SRC, 'utf8');

console.log('== the five bubbles the maintainer confirmed, in order ==');
const ids = [...src.matchAll(/\{\s*id:\s*'([a-z]+)'/g)].map(m => m[1]);
// Two ids joined the confirmed five and neither is a sixth bubble:
//   `designer` (T1740) REPLACES `mode` for an owner who has no mode pill, so no
//       reader is ever offered both;
//   `start`    (T1752) fires only where the Start screen renders, which is only
//       on a tenant with nothing built -- it is the path's first step, not an
//       extra bubble on an established panel.
// The confirmed five keep their confirmed ORDER with those removed. That is the
// property worth guarding, and it is stricter than a count: it survives another
// conditional step and still fails if someone reorders the five.
const CONDITIONAL = ['designer', 'start'];
ok('the confirmed five, in order, ignoring the conditional steps',
   ids.filter(x => !CONDITIONAL.includes(x)).join(',') === 'nav,mode,addwidget,template,help', ids.join(','));
ok('the branch step sits beside the one it replaces',
   ids.indexOf('designer') === ids.indexOf('mode') + 1, ids.join(','));
ok('the path step comes FIRST -- it is where a new tenant actually lands',
   ids.indexOf('start') === 0, ids.join(','));

console.log('\n== the two owners get different first moves, never both ==');
ok('`mode` is for an owner who HAS the capability',
   /id: 'mode'[\s\S]{0,200}needs: 'designer'/.test(src));
ok('`designer` is for an owner who has NOT',
   /id: 'designer'[\s\S]{0,200}needs: 'no-designer'/.test(src));
ok('the branch is applied when building the pending list',
   /stepsFor\(\{ designer \}\)\.filter\(s => !shown\.has\(s\.id\)\)/.test(src),
   'pending must come from stepsFor(), or both branches show at once');
ok('a step with no `needs` applies to both', /s\.needs === 'designer' \? !!designer/.test(src));
ok('SKIP still ends the WHOLE list, not just this branch',
   /markTourSkipped\(\); setShown\(new Set\(TOUR_STEPS\.map/.test(src),
   'skipping must survive the reader later gaining the capability');

console.log('\n== "seen" reaches the other device ==');
ok('the account copy is read', /getUiPrefs\(\)/.test(src));
ok('...and written on both marks', /function remember\(value\)[\s\S]{0,160}setUiPref\(SEEN_PREF/.test(src));
ok('...and merged as a union, never replacing the local set',
   /setShown\(prev => new Set\(\[\.\.\.prev, \.\.\.remote\]\)\)/.test(src));
ok('nothing is shown before the account answered', /if \(!active \|\| !prefsRead\) return undefined/.test(src),
   'speaking from the empty browser cache is what made a dismissed tour come back');

console.log('\n== a pending step WAITS for its anchor ==');
// T1682: the filter moved into utils/anchorVisible.js, so this assertion had to be
// repaired -- and a repair aimed at the NEW TEXT is how the property drops out
// silently (reported by `lokalnie access editable czy nie`, 2026-09-12). The
// PROPERTY is unchanged and is what is checked: the step list is computed by a LIVE
// lookup on every pass, never cached. What changed is the question that lookup asks
// -- present became present AND visible -- so both halves are named, in the two
// files that now hold them.
const VIS = path.join(__dirname, '..', 'src', 'utils', 'anchorVisible.js');
const vis = fs.readFileSync(VIS, 'utf8');
ok('steps are filtered by a live anchor lookup',
   /visibleSteps\(pending\)/.test(src) && /document\.querySelector/.test(vis),
   'PanelTour must call visibleSteps(pending) inside look(); anchorVisible must query the document');
ok('...and the lookup asks about VISIBILITY, not mere presence',
   /getBoundingClientRect/.test(vis) && /width\s*>\s*0/.test(vis),
   'a zero-sized anchor is hidden -- see T1682');
ok('a step may name SEVERAL anchors, first visible wins',
   /anchorSelectors\(s\)\.find\(sel => anchorVisible\(q\(sel\)\)\)/.test(vis),
   'the "From template" step needs a fallback: its own anchor lives inside a modal');
ok('...and the resolved anchor is what the caller gets',
   /\{ \.\.\.s, sel: hit \}/.test(vis), 'the bubble is positioned from step.sel');
ok('it keeps looking (no event exists for a mode change)', /setInterval\(look/.test(src));
ok('...and stops looking once nothing is pending', /if \(!pending\.length\) return undefined/.test(src));

console.log('\n== "seen" is a SET, so 3/5 cannot pass for finished ==');
ok('shown steps are stored as a list', /writeJSON\(SEEN_KEY, \[\.\.\.ids\]\)/.test(src));
ok('finishing a run records only the steps it showed', /queue\.forEach\(s => next\.add\(s\.id\)\)/.test(src));
ok('SKIP is the one gesture that ends it for good', /markTourSkipped[\s\S]{0,120}writeRaw\(SEEN_KEY, '1'\)/.test(src));
ok("the legacy '1' flag reads as everything", /raw === '1'\) return new Set\(TOUR_STEPS/.test(src));

console.log('\n== EVERY step has an anchor that exists in the tree ==');
// The probe caught this and the unit test had not: two steps named attributes
// nobody ever added, so they could never appear. The tour would have delivered
// 3 of 5 for ever, looking complete. An anchor selector is a PROMISE about the
// DOM; this checks the promise against the source that must keep it.
const ROOT = path.join(__dirname, '..', 'src');
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap(e =>
  e.isDirectory() ? walk(path.join(d, e.name)) : (/\.jsx?$/.test(e.name) ? [path.join(d, e.name)] : []));
// T1740, TWO repairs to this sweep, both of which made it answer its own question:
//  (a) the tree INCLUDED PanelTour.jsx, so every anchor was satisfied by the step's
//      own declaration -- `tree.includes('data-tour="help"')` was true because the
//      selector string is right there. The file that makes the promise cannot be
//      the file that keeps it, so it is excluded.
//  (b) the value alphabet was [a-z]+, so data-nav-id="sys_workspace" was skipped in
//      SILENCE -- an unguarded anchor, the exact hole this sweep exists to close.
// A step whose `sel` is a LIST is swept selector by selector: the regex is global.
const tree = walk(ROOT).filter(f => !f.endsWith('PanelTour.jsx'))
  .map(f => fs.readFileSync(f, 'utf8')).join('\n');
const sections = fs.readFileSync(path.join(ROOT, 'config', 'systemSections.js'), 'utf8');
for (const m of src.matchAll(/'\[([a-z-]+)(?:="([a-z0-9_-]+)")?\]'/g)) {
  const [, attr, val] = m;
  const needle = val ? `${attr}="${val}"` : attr;
  // An attribute written from DATA (`data-nav-id={sec.id}`) never appears as a
  // literal, so for those the promise has two halves: something renders the
  // attribute, and the id is a real section id. Checking only the first half would
  // accept `data-nav-id="typo"`.
  const rendered = attr === 'data-nav-id'
    ? tree.includes(attr) && sections.includes(`'${val}'`)
    : tree.includes(needle);
  ok(`anchor ${needle} is really rendered by src/`, rendered,
     'no element carries it -- that step can never show');
}

console.log('\n== anchors reuse what the panel already carries ==');
ok('sidebar uses the existing data-app-sidebar', /\[data-app-sidebar\]/.test(src));
ok('mode pill uses the existing data-panel-mode', /\[data-panel-mode\]/.test(src));
ok('no raw localStorage (the shared helpers never throw)', !/localStorage\./.test(src));

console.log('\n== T1885: the guide can be asked for again, from Help ==');
const help = fs.readFileSync(path.join(ROOT, 'components', 'HelpPanel.jsx'), 'utf8');
ok('replay forgets what was shown in the browser AND on the account',
   /export function replayTour\(\)\s*\{\s*writeJSON\(SEEN_KEY, \[\]\);\s*remember\(\[\]\);/.test(src),
   'clearing only the browser copy is the bug the tester hit: the account copy re-closes it');
ok('...and tells the mounted tour to start over', /dispatchEvent\(new Event\(TOUR_REPLAY_EVENT\)\)/.test(src));
ok('the mounted tour listens and resets its in-memory set',
   /addEventListener\(TOUR_REPLAY_EVENT, onReplay\)/.test(src) && /onReplay = \(\) => \{ setShown\(new Set\(\)\)/.test(src));
ok('Help offers "Show getting started guide" and calls replayTour',
   /Show getting started guide/.test(help) && /replayTour\(\)/.test(help));
ok('...only to the audience the tour mounts for (owner)', /mayReplayTour = user\?\.role === 'owner'/.test(help));
ok('the bubble is placed by placeBubble(), not the old below-and-clamp rule',
   /placeBubble\(el\.getBoundingClientRect\(\)/.test(src) && !/window\.innerHeight - 180/.test(src));

console.log('\n== T1885: the font picker is a folded field, not a standing list ==');
// T1923: the field moved out of ThemePicker into FontField.jsx (tenant setting,
// Sidebar setup). Same assertions, read from where the control lives now.
const fontField = fs.readFileSync(path.join(ROOT, 'components', 'FontField.jsx'), 'utf8');
ok('the list renders only while unfolded', /\{fontOpen && \(\s*<div data-font-list="1"/.test(fontField));
ok('the field shows the current face in its own face',
   /data-font-trigger="1"[\s\S]{0,600}fontFamily: FONT_STACKS\[value\]/.test(fontField));
ok('a pick applies the face AND folds the list', /const pickFont = \(id\) => \{ onChange\(id\); foldFonts\(\); \}/.test(fontField));
ok('Escape folds the list before it closes the dialog around it', /useEscapeKey\(foldFonts, fontOpen\)/.test(fontField));
ok('the selected row carries no focus frame', /onClick=\{\(\) => pickFont\(f\.id\)\}[\s\S]{0,200}focus:outline-none/.test(fontField));
ok('...and no background wash either, only the check and accent text',
   !/isActive \? 'text-accent bg-accent-tint/.test(fontField));

console.log('\n== T1923: corners and font are the tenant\'s, not the reader\'s ==');
const theme = fs.readFileSync(path.join(ROOT, 'components', 'ThemePicker.jsx'), 'utf8');
const ctx = fs.readFileSync(path.join(ROOT, 'context', 'ThemeContext.jsx'), 'utf8');
const look = fs.readFileSync(path.join(ROOT, 'state', 'tenantLook.js'), 'utf8');
const setupLook = fs.readFileSync(path.join(ROOT, 'components', 'SidebarSetupLook.jsx'), 'utf8');
const css = fs.readFileSync(path.join(ROOT, 'index.css'), 'utf8');
const prepaint = fs.readFileSync(path.join(ROOT, '..', 'public', 'prepaint.js'), 'utf8');
ok('Display parameters are not offered in the Appearance menu (developer-only, Topbar)',
   !/DisplaySettingsModal|Display parameters<\/span>/.test(theme));
ok('the Appearance menu offers no Corners and no Font', !/Corner roundness|FontField|setFont|setRadius/.test(theme));
ok('...and keeps High contrast', /aria-label="High contrast"/.test(theme));
ok('ThemeContext no longer reads or writes the per-user keys', !/edablo_radius|edablo_font/.test(ctx));
ok('the tenant hook deletes the stale per-user keys', /LEGACY_KEYS = \['edablo_radius', 'edablo_font'\]/.test(look) && /LEGACY_KEYS\.forEach\(removeKey\)/.test(look));
ok('the tenant value comes from getMenu and is applied unconditionally',
   /normRadius\(d\?\.radius\)/.test(look) && /normFont\(d\?\.font\)/.test(look));
ok('default corners = 50, and the stylesheet agrees (0.5)',
   /DEFAULT_RADIUS = 50;/.test(look) && /--radius-factor: 0\.5;/.test(css));
ok('pre-paint reads the tenant cache, not the per-user keys',
   /edablo_tenant_radius/.test(prepaint) && /edablo_tenant_font/.test(prepaint) && !/'edablo_radius'|'edablo_font'/.test(prepaint));
ok('Sidebar setup offers both, with a live preview', /aria-label="Corner roundness"/.test(setupLook) && /<FontField/.test(setupLook) && /previewTenantLook\(patch\)/.test(setupLook));

// T2296: the tour speaks the user's language. Every step's words come from the
// translation layer (the key is built from the id, so the i18n gate cannot see it
// -- this is the check that can), in all five languages, and a language other than
// English carries its OWN text, not an English copy.
console.log('\n== T2296: the tour in the user language ==');
const LOC = path.join(__dirname, '..', 'src', 'i18n', 'locales');
const tourOf = (l) => (JSON.parse(fs.readFileSync(path.join(LOC, l, 'common.json'), 'utf8')).tour || {});
const en = tourOf('en');
ok('no step carries its own English title/body any more', !/title:\s*'/.test(src.slice(src.indexOf('TOUR_STEPS = ['), src.indexOf('];', src.indexOf('TOUR_STEPS = [')))));
ok('the bubble reads title and body through t()', /t\(`tour\.step\.\$\{step\.id\}\.title`\)/.test(src) && /t\(`tour\.step\.\$\{step\.id\}\.body`\)/.test(src));
ok('Skip / Next / Done go through t()', /t\('tour\.skip'\)/.test(src) && /t\('tour\.next'\)/.test(src) && /t\('tour\.done'\)/.test(src));
for (const l of ['en', 'pl', 'de', 'es', 'it']) {
  const tl = tourOf(l);
  const missing = ids.filter((id) => !(tl.step && tl.step[id] && tl.step[id].title && tl.step[id].body));
  ok(`${l}: every step (${ids.length}) has a title and a body`, missing.length === 0, missing);
  if (l !== 'en') {
    const copied = ids.filter((id) => tl.step && en.step && (tl.step[id].title === en.step[id].title || tl.step[id].body === en.step[id].body));
    ok(`${l}: no step is an English copy`, copied.length === 0, copied);
    ok(`${l}: the buttons are translated`, ['skip', 'next', 'done'].every((k) => tl[k] && tl[k] !== en[k]), JSON.stringify(tl));
  }
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
