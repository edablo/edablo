#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_zindex_scale.cjs (T1488) -- the layer scale exists once, in two syntaxes
 * that cannot drift, and the gate that guards it actually refuses things.
 *
 * The scale has to be written twice: `Z` in constants.js for an inline style,
 * and theme.extend.zIndex in tailwind.config.js for a className. Two copies of
 * one table is the shape that produced the bug in T1492 -- where one copy was
 * quietly nine keys short and a brown option went grey on screen. So the first
 * assertion here is not "the scale exists" but "the two copies agree, key for
 * key AND value for value".
 *
 *     node frontend/scripts/test_zindex_scale.cjs
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..', '..');
let passed = 0, failed = 0;
const ok = (l, c, x) => { if (c) { passed++; console.log('PASS  ' + l); }
  else { failed++; console.log('FAIL  ' + l + (x ? '\n      => ' + x : '')); } };

const pairs = (block) =>
  Object.fromEntries([...block.matchAll(/(\w+)\s*:\s*'?(\d+)'?/g)].map(m => [m[1], Number(m[2])]));

const cjs = fs.readFileSync(path.join(ROOT, 'frontend/src/constants.js'), 'utf8');
const tw = fs.readFileSync(path.join(ROOT, 'frontend/tailwind.config.js'), 'utf8');
const mZ = /export const Z = \{([\s\S]*?)\};/.exec(cjs);
const mT = /zIndex: \{([\s\S]*?)\},\n/.exec(tw);
ok('constants.js exports a Z scale', !!mZ);
ok('tailwind.config.js extends zIndex', !!mT);
const Z = mZ ? pairs(mZ[1]) : {}, T = mT ? pairs(mT[1]) : {};

ok('the two copies name the SAME layers',
   JSON.stringify(Object.keys(Z).sort()) === JSON.stringify(Object.keys(T).sort()),
   'Z: ' + Object.keys(Z).join(',') + ' | tailwind: ' + Object.keys(T).join(','));
const drift = Object.keys(Z).filter(k => Z[k] !== T[k]);
ok('...and give every layer the SAME number', drift.length === 0,
   drift.map(k => `${k}: ${Z[k]} vs ${T[k]}`).join(', '));

// The order is the whole point of a scale: a name is useless if panel outranks
// modal. Pinned as a sequence, so adding a rung in the wrong place fails here.
// T1600 added dropTarget/drag/alert -- the first rungs added since the scale
// landed, and the first change that MOVES components between layers. The list is
// spelled out rather than derived on purpose (that is this file's design): a new
// rung must be added here deliberately, in its place, by whoever adds it.
const ORDER = ['panel', 'modal', 'overlay', 'popover', 'dialog', 'inspector',
               'dropTarget', 'drag', 'alert', 'toast', 'skiplink'];
ok('the scale carries exactly the ' + ORDER.length + ' named layers',
   JSON.stringify(Object.keys(Z)) === JSON.stringify(ORDER), Object.keys(Z).join(','));
const ascending = ORDER.every((k, i) => i === 0 || Z[ORDER[i - 1]] < Z[k]);
ok('every layer sits strictly above the one before it', ascending,
   ORDER.map(k => `${k}=${Z[k]}`).join(' '));

// The numbers are the ones already in the tree. If someone "tidies" them into a
// clean 100/200/300 ladder, every existing component silently changes layer.
ok('the numbers are the ones the code already used, not a tidy new ladder',
   Z.popover === 9999 && Z.dialog === 10000 && Z.toast === 99999 && Z.skiplink === 100000,
   JSON.stringify(Z));

ok("SmartPortal's default is the NAME, not the number",
   /zIndex = Z\.popover/.test(fs.readFileSync(path.join(ROOT, 'frontend/src/components/SmartPortal.jsx'), 'utf8')));

// ---- the gate refuses something, and lets local stacking through ----
const gate = (args) => {
  try { execFileSync('python3', [path.join(ROOT, 'backend/scripts/check_zindex.py'), '--root', ROOT, ...args],
                     { encoding: 'utf8', stdio: 'pipe' }); return 0; }
  catch (e) { return e.status; }
};
ok('the gate is green on the tree as it stands', gate([]) === 0);

const victim = path.join(ROOT, 'frontend/src/utils/portal.js');
const orig = fs.readFileSync(victim, 'utf8');
try {
  fs.writeFileSync(victim, orig + '\nexport const _probe = { zIndex: 12345 };\n');
  ok('a NEW app-level value (12345) is refused', gate([]) === 1);
  fs.writeFileSync(victim, orig + '\nexport const _probe = { zIndex: 12345 }; // edablo-lint-allow-zindex: probe\n');
  ok('...unless the line carries the named exception marker', gate([]) === 0);
  // CONTROL: without this, a gate that refuses EVERY number would pass the test
  // above while making local stacking impossible. 42 is not a layer choice.
  fs.writeFileSync(victim, orig + '\nexport const _probe = { zIndex: 42 };\n');
  ok('CONTROL: local stacking below 100 is NOT the gate\'s business', gate([]) === 0);

  // The gate's FIRST version was blind to `z-[N]` -- the `\\b` sat after the
  // alternation, and after a closing bracket there is no word boundary, so every
  // bracketed class was thrown away while the bare `z-100` form still matched and
  // made the gate look healthy. It cost 32 values in 26 files, and they were the
  // worst 32: z-[9999], z-[10000], z-[100], z-[300]. The docstring had promised
  // that form the whole time. So both spellings are exercised here, and the
  // bracketed one FIRST -- it is the common one in this repo.
  fs.writeFileSync(victim, orig + '\nexport const _p = <div className="fixed z-[12345] flex" />;\n');
  ok('a NEW layer written as z-[12345] is refused (the form the gate was blind to)',
     gate([]) === 1);
  fs.writeFileSync(victim, orig + '\nexport const _p = <div className="fixed z-12345 flex" />;\n');
  ok('...and the bare z-12345 form too', gate([]) === 1);
  // Negative controls for that same regex: none of these is a layer choice.
  for (const cls of ['-z-[10]', 'translate-z-[100px]', 'w-[9999px]']) {
    fs.writeFileSync(victim, orig + `\nexport const _p = <div className="${cls}" />;\n`);
    ok(`CONTROL: '${cls}' is not a layer and is left alone`, gate([]) === 0);
  }

  // A sentence ABOUT a z-index is not one. Three real comments were being
  // counted as code -- and in the uncomfortable direction: a comment describing
  // an old bug ("LongTextModal (z-[200]) hid AttachmentModal (z-[80])") raised
  // the baseline, so deleting that comment would have "paid off" a debt that
  // never existed.
  fs.writeFileSync(victim, orig + '\n// a note about z-[9999] and zIndex: 10000 in prose\n');
  ok('CONTROL: a comment mentioning z-[9999] is prose, not a layer', gate([]) === 0);
  fs.writeFileSync(victim, orig + '\n/* block comment naming z-[9999] */\n');
  ok('CONTROL: a block comment naming a layer is prose too', gate([]) === 0);
  // ...and the same value OUTSIDE a comment must still be refused, or the two
  // assertions above would pass on a gate that had simply stopped working.
  fs.writeFileSync(victim, orig + '\nexport const _p = <div className="z-[9999]" />;\n');
  ok('...while the same value in CODE is still refused', gate([]) === 1);
} finally {
  fs.writeFileSync(victim, orig);
}
ok('the probe file was restored', fs.readFileSync(victim, 'utf8') === orig);

console.log('\n' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
