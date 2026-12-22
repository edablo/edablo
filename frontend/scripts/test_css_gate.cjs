#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_css_gate.cjs — the CSS parse gate does what it says (T976).
//
// Case one is the exact shape that broke the build on 7fa5a091: a note
// appended AFTER the preceding comment had already closed, so its text sits
// in the declaration block. Case two guards the other direction -- the gate
// must stay silent on a stylesheet that is merely unusual (custom properties,
// nested calc, @font-face, Tailwind directives), or it will be turned off.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { check, selectTargets, allStylesheets } = require('./check_css_parses.cjs');

let failures = 0;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cssgate-'));

function write(name, body) {
  const p = path.join(tmp, name);
  fs.writeFileSync(p, body);
  return p;
}

function silence(fn) {
  const real = console.error;
  console.error = () => {};
  try { return fn(); } finally { console.error = real; }
}

function expect(label, got, want) {
  if (got === want) {
    console.log(`  ok   ${label}`);
  } else {
    console.log(`  FAIL ${label} (got ${got}, want ${want})`);
    failures++;
  }
}

console.log('test_css_gate: a note outside its comment is caught');
expect('prose in the declaration block fails',
  silence(() => check([write('broken.css', [
    ':root {',
    '  --a: 1px;',
    '  /* a comment that closes here */',
    '  and then a note that was never opened as a comment,',
    '  spilling into the block. */',
    '  --b: 2px;',
    '}',
  ].join('\n'))])), 1);

expect('an unbalanced brace fails',
  silence(() => check([write('brace.css', ':root {\n  --a: 1px;\n')])), 1);

console.log('test_css_gate: a legitimate stylesheet passes');
expect('custom properties, calc, at-rules and directives pass',
  silence(() => check([write('fine.css', [
    '@tailwind base;',
    ':root {',
    '  --shadow-menu-a: 0.10;',
    '  --shadow-menu: 0 10px 15px -3px rgb(0 0 0 / var(--shadow-menu-a));',
    '  --lh-sm: calc(var(--fs-sm) * 1.4286);',
    '  /* a comment,',
    '     spanning lines, mentioning } and ; inside */',
    '}',
    '@font-face { font-family: "X"; src: url("/x.woff2") format("woff2"); }',
    '.lucide[width="16"] { width: var(--icon-top); }',
    '@media (prefers-reduced-motion: reduce) { .a { transition: none; } }',
  ].join('\n'))])), 0);

// -------------------------------------------------------------------------
// T1611: which stylesheets an argument list SELECTS. The bug lived here, in
// the argument handling, while every assertion above exercised the parser
// downstream of it -- a gate can be correct and still never be handed a file.
// -------------------------------------------------------------------------
console.log('test_css_gate: the argument list selects something, always');

const all = allStylesheets();
expect('this tree has stylesheets to find at all', all.length > 0, true);

const none = selectTargets([]);
expect('no arguments still selects files', none.targets.length > 0, true);
expect('...and says by which route', typeof none.mode === 'string' && none.mode.length > 0, true);

const jsxOnly = selectTargets(['/x/Foo.jsx', '/x/bar.js']);
expect('an argument list with no .css in it still selects files',
  jsxOnly.targets.length > 0, true);

const named = selectTargets([all[0]]);
expect('a named stylesheet is the one selected', named.targets.length, 1);
expect('...and the route says so', named.mode, 'named');

// CONTROL: the selection must be able to come back EMPTY, or "always selects
// something" is a fact about this repo rather than about the function. The
// first version of this control pointed at `tmp` itself and got 3 -- the
// fixtures written above -- which is a good failure: it proves the walk reads
// the directory it is given rather than a hardcoded path, and it proves this
// control can fail.
expect('the walk reads the directory it is given, not a fixed one',
  allStylesheets(tmp).length, 3);
const emptyDir = fs.mkdtempSync(path.join(tmp, 'empty-'));
expect('CONTROL: a directory with no stylesheets yields nothing to check',
  allStylesheets(emptyDir).length, 0);

// CONTROL, the one that matters (KL-768): the gate must be able to SEE a file
// nobody named. A broken stylesheet reachable only through the fallback has to
// fail -- otherwise "whole tree" could be an empty walk that exits 0.
const picked = selectTargets([]);
expect('CONTROL: what the no-argument run selects is what check() then reads',
  silence(() => check(picked.targets)), 0);
// T1649: these are TWO questions and asking both of `selectTargets([])` made the
// answer depend on something the gate does not test. That function has three
// modes (named / changed vs HEAD / whole tree) and picks by the state of the
// WORKING TREE, so with exactly one stylesheet edited it returns 1 file and
// "the walk is real" went red -- on a correct change, to a correct stylesheet,
// while check_css_parses itself passed. The repo has two stylesheets, so the
// verdict read: 0 dirty -> green, 1 dirty -> RED, 2 dirty -> green again. CI
// never saw it (a fresh checkout has none dirty), so it fired only at the person
// making the change, which teaches ignoring a red gate -- the KL-682 failure.
//
// The "is the walk real" half needs no assertion here at all: the two fixture
// controls above already prove it against a directory this test WROTE -- three
// stylesheets found, an empty directory yielding none. That is a statement about
// the walk, true regardless of what this repo contains.
// Counting the repo instead ("more than one stylesheet") would only trade one
// dependency on incidental state for another: it holds because there happen to be
// two stylesheets today, and would go red the day one is merged away -- again
// without anything being broken.
// What is left worth asserting is the actual KL-768 worry, and it holds in EVERY
// mode: a run given no arguments must never end up with nothing to check.
expect('CONTROL: a no-argument run never selects nothing to check',
  picked.targets.length > 0, true);

// The CLI itself, not only its parts: silence is what T1611 was about, so the
// process must PRINT a verdict even when nothing changed.
const cliOut = execFileSync(process.execPath, [path.join(__dirname, 'check_css_parses.cjs')],
                            { encoding: 'utf8' });
expect('the command prints a verdict naming itself, even with no arguments',
  /check_css_parses: OK \(\d+ stylesheet\(s\), .+\)/.test(cliOut), true);

fs.rmSync(tmp, { recursive: true, force: true });

if (failures) {
  console.log(`\ntest_css_gate: ${failures} FAILURE(S)`);
  process.exit(1);
}
console.log('\ntest_css_gate: all checks passed');
