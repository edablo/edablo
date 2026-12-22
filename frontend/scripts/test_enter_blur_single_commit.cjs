#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_enter_blur_single_commit.cjs
 * Regression guard for "one Enter, two identical writes" -- T1025.
 * Run: node frontend/scripts/test_enter_blur_single_commit.cjs   (plain node)
 *
 * The class: a text field that commits on blur AND commits again in its Enter
 * handler sends the same write twice. The second call still sees the OLD value
 * in props -- the parent only updates when the request returns -- so a guard
 * like `v !== item.name` does not stop it, and both writes carry the same
 * collection revision. Harmless until T1025 added the stale-write guard; after
 * it, the redundant write is refused and a single-tab user is told "someone
 * saved these layouts after you loaded them".
 *
 * Measured on the deployed build before the fix: renaming a layout sent two
 * identical PUTs with the same baseRev in 6 runs out of 6, one of them 409 --
 * and in 2 of those the 409 came FIRST, so which of the two identical writes
 * lost was arbitrary. The forms list sent the same pair and got 200,200 only
 * because its second request left after the first response had bumped the rev.
 *
 * Asserts: in files that commit on blur, no Enter branch calls the same commit
 * before blurring. Enter must blur and let the blur handler commit once.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', 'src');
const FILES = ['components/RecordLayoutsPanel.jsx'];

let pass = 0; const fail = [];
const check = (name, ok, detail) => { if (ok) { pass++; console.log('  OK   ' + name); }
  else { fail.push(name); console.log('  FAIL ' + name + (detail ? '  -- ' + detail : '')); } };

for (const rel of FILES) {
  const src = fs.readFileSync(path.join(ROOT, rel), 'utf8');

  // Every handler named in an onBlur={...} is a commit function for this test.
  const committers = [...src.matchAll(/onBlur=\{(\w+)\}/g)].map(m => m[1]);
  check(`${rel}: has at least one onBlur commit handler to guard`,
        committers.length > 0, 'found none -- the guard would be vacuous');

  // Pair the handlers PER ELEMENT: only a field that commits on blur is in
  // scope. The "add" input one screen down also handles Enter, but it commits a
  // NEW item and has no onBlur -- requiring blur() there would be wrong.
  const elements = [...src.matchAll(/<input\b[\s\S]*?\/>/g)].map(m => m[0]);
  const guarded = elements.filter(el => /onBlur=\{\w+\}/.test(el) && /onKeyDown=\{/.test(el));
  check(`${rel}: found a field that both commits on blur and handles keys`,
        guarded.length > 0, 'nothing to guard -- the test would pass vacuously');

  for (const el of guarded) {
    const committer = el.match(/onBlur=\{(\w+)\}/)[1];
    const kd = el.slice(el.indexOf('onKeyDown='));
    if (!/'Enter'|"Enter"/.test(kd)) continue;
    const callsCommit = new RegExp('\\b' + committer + '\\s*\\(').test(kd);
    check(`${rel}: Enter does not call ${committer}() on a blur-committing field`,
          !callsCommit,
          callsCommit ? 'Enter must blur and let onBlur commit once' : '');
    check(`${rel}: Enter blurs that field so onBlur still commits`,
          /\.blur\(\)/.test(kd), 'without blur() the Enter key would commit nothing');
  }
}

console.log();
console.log(`${pass} passed, ${fail.length} failed` + (fail.length ? ': ' + fail.join(', ') : ''));
process.exit(fail.length ? 1 : 0);
