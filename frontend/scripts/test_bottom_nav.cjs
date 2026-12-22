#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_bottom_nav.cjs (T1534 S2)
 *
 * The phone's bottom tab bar: which entries it shows, and the three structural
 * promises that are easy to undo by accident.
 *
 * `thumbTabs` is pure and lifted from source. The rest are source assertions,
 * because what rots here is an agreement between files:
 *
 *  * THE FLAG SURVIVES THE WIRE. A per-entry flag has to be declared in the
 *    client normaliser AND in /api/config/menu's projection -- both build an
 *    explicit object. backend/scripts/test_sidebar_sub_keys.py owns that pair;
 *    this file only checks that the bar reads the key those two carry, so a
 *    rename cannot leave three files each half-right.
 *
 *  * THE TOUCH TARGET IS THE SHARED RULE, not a size inside the component.
 *    index.css sizes chrome by attribute (T711); a bar that styled its own tabs
 *    would drift from the topbar and the sidebar the first time that rule moved.
 *
 *  * THE FOUR-ENTRY LIMIT IS **NOT** ENFORCED HERE, and that is deliberate
 *    (the maintainer, T1534): the editor refuses the fifth WITH A REASON. Truncating in
 *    the renderer would hide a configuration the owner made and could not see
 *    fail. This is pinned because it looks exactly like a missing guard, and the
 *    next reader's instinct will be to add one.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');

const nav = read('components/BottomNav.jsx');
const m = nav.match(/export function thumbTabs[\s\S]*?\n\}/);
ok('thumbTabs was lifted out of BottomNav.jsx', !!m, 'the selector was renamed or reshaped');
const thumbTabs = new Function(m[0].replace('export function', 'function') + '\nreturn thumbTabs;')();

const MENU = [
  { label: 'A', subsections: [
    { id: 'p1', label: 'Tasks', url: '/tasks', icon: 'Home', thumbBar: true },
    { id: 'p2', label: 'Hidden from the bar', url: '/p2' }] },
  { label: 'B', subsections: [
    { id: 'p3', label: 'Timer', thumbBar: true },            // no url -> /id
    { id: '',   label: 'No id', thumbBar: true },            // unusable
    { id: 'p4', label: 'Third', url: '/p4', thumbBar: true }] },
];
const tabs = thumbTabs(MENU);
const eq = (label, got, exp) => ok(label + '  => ' + JSON.stringify(got),
  JSON.stringify(got) === JSON.stringify(exp), 'expected ' + JSON.stringify(exp));

eq('only flagged entries appear, in nav order, across sections', tabs.map(t => t.id), ['p1', 'p3', 'p4']);
eq('an entry with no url falls back to its id', tabs.find(t => t.id === 'p3').url, '/p3');
ok('an entry with no id is dropped rather than rendered as a dead tab',
   !tabs.some(t => !t.id), tabs);
eq('nothing flagged -> no tabs at all (a tenant that never configured it sees no bar)',
   thumbTabs([{ label: 'A', subsections: [{ id: 'x', label: 'X' }] }]), []);
eq('junk in, nothing out', [thumbTabs(null).length, thumbTabs([{}]).length, thumbTabs([{ subsections: 5 }]).length], [0, 0, 0]);
ok('the component renders NOTHING when there are no tabs',
   /if \(!tabs\.length\) return null;/.test(nav),
   'an empty bar would still take its ~46px from every phone screen');

// -- the agreements that live in other files --------------------------------
ok('the bar reads the flag the wire carries', /sub\.thumbBar/.test(nav), 'the selector reads some other key');
ok('the bar is phone-only', /md:hidden/.test(nav), 'the bar would appear on desktop, where the sidebar already is');
ok('it hooks the shared touch-target rule by attribute', /data-app-bottomnav/.test(nav));
{
  const css = read('index.css');
  const hits = (css.match(/\[data-app-bottomnav\]/g) || []).length;
  ok('...and index.css sizes it through BOTH triggers (pointer:coarse and data-pointer)',
     hits >= 2, hits + ' occurrence(s) -- T711 sizes chrome under both, or a tablet with a mouse-capable pointer misses one');
}
ok('safe-area-inset-bottom is honoured (a gesture-navigation phone puts a bar under the tabs)',
   /safe-area-inset-bottom/.test(nav));

// -- the deliberate absence -------------------------------------------------
ok('the renderer does NOT cap the tab count -- the editor refuses the fifth, with a reason',
   !/slice\(0,\s*4\)|\.slice\(0, *MAX|MAX_TABS/.test(nav),
   'a cap appeared in the renderer: that hides a configuration the owner made and could not see fail (T1534, the maintainer)');

// -- S1: the ceiling, and where it is refused ------------------------------
{
  const draftSrc = read('components/sidebarDraft.js');
  const cm = draftSrc.match(/export const countThumbTabs[\s\S]*?0\);/);
  ok('countThumbTabs was lifted out of sidebarDraft.js', !!cm, 'the counter was renamed or reshaped');
  const countThumbTabs = new Function(cm[0].replace('export const', 'const') + '\nreturn countThumbTabs;')();

  // Counted over the WHOLE draft: the bar has no sections, so two sections with
  // three flagged entries each are five too many even though neither section
  // looks wrong on its own. A per-section count would let the limit through.
  eq('the count spans sections, not one of them',
     countThumbTabs({ sections: [{ subs: [{ thumbBar: true }, {}] }, { subs: [{ thumbBar: true }] }] }), 2);
  eq('junk counts as nothing rather than throwing',
     [countThumbTabs(null), countThumbTabs({}), countThumbTabs({ sections: [null, { subs: null }] })], [0, 0, 0]);

  const sect = read('components/SidebarSetupSection.jsx');
  ok('the ceiling is stated ONCE, beside the model, and imported',
     /import \{ THUMB_MAX \}/.test(sect) && !/thumbFull \? `Thumb bar is full \(4/.test(sect),
     'a literal 4 appeared in the editor -- two places to change is one too many');
  ok('the limit is refused where the fifth is SWITCHED ON', /thumbFull \?/.test(sect));
  ok('...and the refusal SAYS WHY (a control that just stops responding teaches nothing)',
     /Thumb bar is full/.test(sect));
  ok('...while the control stays PRESENT and greyed, never absent (T1123)',
     /opacity-40 cursor-default/.test(sect) && !/thumbFull &&\s*\(/.test(sect));
  ok('turning one OFF is never blocked, or a full bar could not be changed',
     /if \(sub\.thumbBar \|\| !thumbFull\)/.test(sect),
     'the guard does not let a flagged entry be unflagged while the bar is full');

  const hdr = read('components/SidebarSetupHeader.jsx');
  ok('the counter is stated once, in the header', /\{thumbCount\}\/\{thumbMax\}/.test(hdr));
  ok('...and stays away until the first entry is flagged (nobody asked "0/4")',
     /thumbCount > 0 &&/.test(hdr), 'an empty counter greets every tenant that never wanted a bar');
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
