#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * seam_scan.cjs (T1691) -- where can this function be CUT?
 *
 * Slides windows over a function body and, for each one, measures three things
 * with SCOPE ANALYSIS rather than text:
 *   IN    names defined above the window and read inside it     -> parameters
 *   OUT   names defined in the window and read below it         -> exports
 *   DOWN  names defined below the window and read inside it     -> disqualifying
 * A window with DOWN > 0 cannot move without dragging code after it, so those
 * are dropped rather than ranked.
 *
 * ⚠ THE SCORE IS A FILTER FOR CANDIDATES, NOT A RANKING BETWEEN THEM, and the
 * output repeats that because the first row of a table reads like a verdict.
 * Measured in T1678: the window with the BEST score (six in, ZERO out) was the
 * WRONG cut -- its zero came from the boundary slicing THROUGH a subsystem
 * (the undo/redo stacks stayed behind while the operations on them left), not
 * from closing one. T1670 has the opposite case, where the measurement overruled
 * three hand-picked hypotheses. Neither teaches the rule alone.
 *
 * Why a parser and not a regex. The scratchpad version this replaces (T1670,
 * T1678, T1534) had two measured faults, both of them the family this repo keeps
 * hitting -- counting TEXT instead of BINDINGS:
 *   1. no scope analysis: `size` from a JSX attribute was paired with a `const
 *      size` inside a nested function 200 lines away, a coupling that does not
 *      exist;
 *   2. bindings from a MULTI-LINE destructure (`const { a, b, c } = ...` spread
 *      over several lines) never entered the "defined above" set at all, because
 *      the regex worked per line -- so a window that plainly read `saveError`
 *      reported two inputs, neither of them it.
 * espree + eslint-scope remove both AT THE SOURCE instead of describing them:
 * every name here is resolved through the scope chain to the binding it actually
 * refers to.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const FE = path.join(__dirname, '..');
const espree = require(path.join(FE, 'node_modules', 'espree'));
const eslintScope = require(path.join(FE, 'node_modules', 'eslint-scope'));
const visitorKeys = require(path.join(FE, 'node_modules', 'eslint-visitor-keys')).KEYS;

function die(msg) { console.error('seam_scan: ' + msg); process.exit(2); }

const argv = process.argv.slice(2);
const flag = (name, dflt) => {
  const i = argv.indexOf('--' + name);
  return i === -1 ? dflt : argv[i + 1];
};
const FILE = argv.find((a, i) => !a.startsWith('--') && (i === 0 || !argv[i - 1].startsWith('--')));
if (!FILE) die('usage: seam_scan.cjs <file> [--function NAME] [--min 40] [--max 120] [--top 8]');
const MIN = Number(flag('min', 40));
const MAX = Number(flag('max', 120));
const TOP = Number(flag('top', 8));
const WANT_FN = flag('function', null);

let src;
try { src = fs.readFileSync(FILE, 'utf8'); } catch (e) { die('cannot read ' + FILE + ' -- ' + e.message); }

let ast;
try {
  ast = espree.parse(src, {
    ecmaVersion: 'latest', sourceType: 'module', loc: true, range: true,
    ecmaFeatures: { jsx: true },
  });
} catch (e) {
  // A parse error is NOT "no seams found": say which it is.
  die('cannot parse ' + FILE + ' (line ' + (e.lineNumber || '?') + '): ' + e.message);
}
const sm = eslintScope.analyze(ast, {
  ecmaVersion: 2022, sourceType: 'module', ignoreEval: true, childVisitorKeys: visitorKeys,
});

// --- the function to cut -------------------------------------------------
const fns = [];
(function walk(node, parent) {
  if (!node || typeof node.type !== 'string') return;
  if (/Function(Declaration|Expression)|ArrowFunctionExpression/.test(node.type)) {
    let name = node.id && node.id.name;
    if (!name && parent && parent.type === 'VariableDeclarator' && parent.id.type === 'Identifier') name = parent.id.name;
    if (node.body.type === 'BlockStatement') {
      fns.push({ name: name || '(anonymous)', node, lines: node.loc.end.line - node.loc.start.line });
    }
  }
  for (const k of visitorKeys[node.type] || []) {
    const v = node[k];
    if (Array.isArray(v)) v.forEach((c) => walk(c, node));
    else if (v && typeof v.type === 'string') walk(v, node);
  }
})(ast, null);
if (!fns.length) die('no function with a block body in ' + FILE);
const target = WANT_FN
  ? fns.find((f) => f.name === WANT_FN)
  : fns.slice().sort((a, b) => b.lines - a.lines)[0];
if (!target) die('no function named ' + WANT_FN + ' (found: ' + fns.map((f) => f.name).join(', ') + ')');

const body = target.node.body.body;
if (body.length < 3) die(target.name + ' has ' + body.length + ' top-level statement(s) -- nothing to slide a window over');

// --- every binding declared inside the target, and every read of it ------
const fnRange = target.node.range;
const inside = (r) => r[0] >= fnRange[0] && r[1] <= fnRange[1];
const lineOf = (pos) => src.slice(0, pos).split('\n').length;

const bindings = new Map();          // Variable -> {name, line, isStore}
for (const scope of sm.scopes) {
  if (!inside(scope.block.range)) continue;
  for (const v of scope.variables) {
    if (!v.defs.length) continue;
    const d = v.defs[0];
    if (!d.node || !d.node.range || !inside(d.node.range)) continue;
    // A STORE is different from a value: it is what decides whether a cut closes
    // a subsystem or slices through one (T1678).
    let isStore = false;
    const init = d.node.type === 'VariableDeclarator' ? d.node.init : null;
    if (init && init.type === 'CallExpression' && init.callee.type === 'Identifier') {
      isStore = /^use(Ref|State|Reducer)$/.test(init.callee.name);
    }
    bindings.set(v, { name: v.name, line: d.name.loc.start.line, isStore });
  }
}
const refs = [];                     // {variable, line}
for (const scope of sm.scopes) {
  for (const r of scope.references) {
    if (!r.resolved || !bindings.has(r.resolved)) continue;
    if (!inside(r.identifier.range)) continue;
    refs.push({ v: r.resolved, line: r.identifier.loc.start.line });
  }
}

// --- windows, aligned to top-level statements of the function body -------
// A statement's leading comment block belongs WITH it, and a human cutting by
// hand takes it. Without this the window starts at the first `const` and the
// subsystem's own explanation stays behind -- and, worse, a run of `const`
// declarations sitting under that comment gets left out too, which is how a
// boundary ends up slicing through the thing it was meant to lift (measured on
// the T1678 file: starting at the statement instead of the comment showed FIVE
// stores as inputs that the hand-made cut had inside it).
const srcLines = src.split('\n');
const withLeadingComments = (line) => {
  let a = line;
  while (a > 1) {
    const prev = srcLines[a - 2].trim();
    if (prev.startsWith('//') || prev.startsWith('*') || prev.startsWith('/*')) a--;
    else break;
  }
  return a;
};
const starts = body.map((s) => withLeadingComments(s.loc.start.line));
const ends = body.map((s) => s.loc.end.line);
const rows = [];
for (let i = 0; i < body.length; i++) {
  for (let j = i; j < body.length; j++) {
    const a = starts[i], b = ends[j];
    const size = b - a + 1;
    if (size < MIN || size > MAX) continue;
    const inSet = new Map(), outSet = new Map(), downSet = new Map(), storeSet = new Map();
    for (const { v, line } of refs) {
      const def = bindings.get(v);
      const refInside = line >= a && line <= b;
      const defInside = def.line >= a && def.line <= b;
      if (refInside && !defInside) {
        if (def.line < a) { inSet.set(v, def); if (def.isStore) storeSet.set(v, def); }
        else downSet.set(v, def);
      } else if (!refInside && defInside) outSet.set(v, def);
    }
    if (downSet.size) continue;                    // cannot move: reads its own future
    rows.push({ a, b, size, in: inSet, out: outSet, stores: storeSet });
  }
}

// ⚠ NO `process.exit(0)` ANYWHERE BELOW, and that is the bug this file was
// born with rather than a style preference. `process.exit()` tears the process
// down without waiting for stdout that is still buffered -- and stdout IS
// buffered whenever it is a PIPE, which is every call from a harness or a `|`.
// This tool prints hundreds of lines and its WARNINGS come last, so the exit
// dropped exactly the tail: the "filter, not a ranking" caveat and the list of
// what it cannot answer. Timing-dependent, so it passed locally and failed in
// CI (021a9722, two assertions red about warnings that had been printed). Let
// the process end on its own; set `process.exitCode` if a code is ever needed.
const names = (m) => [...m.values()].map((d) => d.name).sort().join(', ') || '(none)';
function report() {
console.log('seam_scan: %s  ->  function %s (lines %d-%d, %d statements)',
  path.relative(process.cwd(), FILE), target.name,
  target.node.loc.start.line, target.node.loc.end.line, body.length);
if (!rows.length) {
  console.log('  NO window of %d-%d lines is free of downward references.', MIN, MAX);
  console.log('  That is an answer, not an error: every span this size reads something');
  console.log('  defined after it. Widen with --min/--max, or cut a nested function instead.');
  return;
}
rows.sort((x, y) => (x.in.size + x.out.size) - (y.in.size + y.out.size) || y.size - x.size);
console.log('  %d window(s) with ZERO downward references, %d-%d lines:', rows.length, MIN, MAX);
for (const r of rows.slice(0, TOP)) {
  console.log('  lines %d-%d  (%d lines)  in=%d out=%d  stores-in=%d',
    r.a, r.b, r.size, r.in.size, r.out.size, r.stores.size);
  console.log('      in    : ' + names(r.in));
  console.log('      out   : ' + names(r.out));
  if (r.stores.size) console.log('      STORES: ' + names(r.stores) + '   <- state read from above');
}
console.log('');
console.log('  ⚠ THIS IS A FILTER FOR CANDIDATES, NOT A RANKING BETWEEN THEM.');
console.log('    The best-scoring window can be the wrong cut: in T1678 a window with');
console.log('    six in and ZERO out scored best and sliced THROUGH the undo/redo');
console.log('    subsystem -- the stacks stayed behind, the operations left. A low');
console.log('    score earns a READ, not a decision.');
console.log('  ⚠ STORES read from above are the sharpest column, and they ask a QUESTION');
console.log('    rather than giving a verdict -- there are two readings and they want');
console.log('    opposite moves. Either the boundary left the state DECLARATIONS behind,');
console.log('    and pulling the start above them closes the same cut (T1678: starting at');
console.log('    the first statement instead of its comment showed five stores as inputs');
console.log('    that the hand-made cut had inside it); or the extracted piece genuinely');
console.log('    takes state as PARAMETERS, which is what a sub-hook does. Read the names');
console.log('    to tell which: stores the window itself declares are the first case.');
console.log('  ⚠ WHAT THIS DOES NOT ANSWER: anything outside this file (a name imported');
console.log('    here and used there), whether the result would be a sensible MODULE,');
console.log('    and whether the lines in a window belong together at all. It measures');
console.log('    coupling, and coupling is not cohesion.');
}
report();
