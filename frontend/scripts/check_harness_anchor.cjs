#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * check_harness_anchor.cjs -- T1655
 *
 * A harness must not reach into `frontend/src` by CUTTING THE SOURCE at the text
 * `export const X`. Measured 2026-09-12 across the whole population: split one
 * such module and 37 of 37 harnesses break -- and SIX OF SEVEN failures say
 * "not found", not "syntax error". The anchor is the defect, not the syntax: the
 * harness assumes the declaration is spelled one particular way, so any seam that
 * moves it takes the harness with it. And moving declarations is what the SIZE
 * RATCHETS THEMSELVES FORCE, which is why this is a recurring class and not an
 * accident.
 *
 * `src_module.cjs` follows the export instead of cutting for it.
 *
 * ── WHY A RATCHET AND NOT A MIGRATION ────────────────────────────────────────
 * The four modules that stood AT their ratchet ceiling were migrated (T1531's
 * pilot). The remaining 31 are not near one: the closest has 452 lines of slack
 * and none has a function in function_size_baseline. So there is no seam coming
 * for them, and rewriting 31 working gates to prove a point would degrade 31
 * gates in one commit for no measured gain -- which is exactly the argument that
 * shaped the pilot.
 *
 * What DOES need holding is the decision: the loader is for NEW harnesses and for
 * any that just broke. That is a promise kept by memory, and memory is what fails
 * at the seventh harness. This gate turns it into a mechanism: the existing 35 are
 * baselined, and a NEW one cannot join them.
 *
 * ⚠ SOME ANCHOR-SLICING IS DELIBERATE and must stay possible. A few modules are
 * intentionally dependency-free so a harness can evaluate them without building an
 * import tree -- there "the gate reads exactly what production reads" is the point,
 * and loading through a resolver would weaken it. Those carry the marker.
 *
 * Run: node frontend/scripts/check_harness_anchor.cjs [--root <abs>] [--regen]
 * Exit 0 = nothing above baseline, 1 = a file went over, 2 = cannot answer.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const MARKER = 'anchor-slice-ok:';
const DIRS = ['frontend/scripts', 'backend/scripts'];
const BASELINE_REL = 'backend/scripts/harness_anchor_baseline.txt';

// Cutting the source at the shape of a declaration. Deliberately three patterns
// rather than one loose regex: each is a way the repo has actually done it.
const PATTERNS = [
  /indexOf\(\s*['"]export\s/,              // src.indexOf('export function foo')
  /startsWith\(\s*['"]export\s/,           // lines.findIndex(l => l.startsWith('export const'))
  /replace\(\s*\/\^export\s/,              // src.replace(/^export /gm, '')
];

function argRoot(argv) {
  const i = argv.indexOf('--root');
  if (i === -1) return process.cwd();
  const v = argv[i + 1];
  if (!v || !path.isAbsolute(v)) {
    console.error('check_harness_anchor: --root must be ABSOLUTE -- a relative root '
      + 'resolves against the CALLER cwd and silently checks another tree (KL-704)');
    process.exit(2);
  }
  return v;
}

/**
 * @param only  when non-empty, the ONLY repo-relative paths to read.
 *
 * ⚠ THE LIST NARROWS THE WORK, NOT JUST THE REPORT, and that distinction is the
 * whole point of accepting it. Measured across this repo's gates (T1659): four of
 * the most expensive ones take a file list and scan the entire tree anyway --
 * check_unknown_props costs 6.69 s with one file against 6.99 s with none, and
 * check_named_imports is FASTER without a list, both still reporting "687
 * modules". An argument that filters the output is a gate in the old convention
 * wearing the new one's clothes. The check is one line: run it with a file and
 * without, and compare the CLOCK.
 */
function scan(root, only) {
  const hits = new Map();
  const want = only && only.length ? new Set(only) : null;
  for (const d of DIRS) {
    const dir = path.join(root, d);
    let names = [];
    try { names = fs.readdirSync(dir); } catch { continue; }
    for (const f of names) {
      if (!f.endsWith('.cjs')) continue;
      const rel = d + '/' + f;
      if (want && !want.has(rel)) continue;      // never opened, not merely unreported
      const src = fs.readFileSync(path.join(dir, f), 'utf8');
      // The LINE NUMBER, not only the count. The loop always knew it and threw it
      // away, which made the verdict answerable only with `git log -1 -- <file>`:
      // who last SAVED the file, not who wrote the slice. After a refactor those
      // are different people, and naming the wrong one is worse than naming
      // nobody. With a line, `git blame -L n,n` answers the question actually
      // being asked (T1661/T1673).
      const at = [];
      src.split('\n').forEach((line, i) => {
        if (line.includes(MARKER)) return;
        if (PATTERNS.some((re) => re.test(line))) at.push(i + 1);
      });
      if (at.length) hits.set(rel, at);
    }
  }
  return hits;
}

function readBaseline(p) {
  const out = new Map();
  let txt = '';
  try { txt = fs.readFileSync(p, 'utf8'); } catch { return out; }
  for (const line of txt.split('\n')) {
    const t = line.trim();
    if (!t || t.startsWith('#')) continue;
    const m = /^(\d+)\s+(.+)$/.exec(t);
    if (m) out.set(m[2], Number(m[1]));
  }
  return out;
}

const root = argRoot(process.argv);
// Everything that is not a flag or the --root value is a path to check.
const files = process.argv.slice(2).filter((a, i, all) =>
  !a.startsWith('--') && all[i - 1] !== '--root')
  .map((a) => path.relative(root, path.resolve(a)).split(path.sep).join('/'));
const named = files.filter((f) => DIRS.some((d) => f.startsWith(d + '/')) && f.endsWith('.cjs'));
if (files.length && !named.length) {
  console.log('check_harness_anchor: no harness .cjs among the %d path(s) given -- nothing checked',
    files.length);
  process.exit(2);          // a refusal, not a pass: exit 0 here would read like "clean"
}
const hits = scan(root, process.argv.includes('--regen') ? null : named);
const basePath = path.join(root, BASELINE_REL);

if (process.argv.includes('--regen')) {
  const head = [
    '# Harnesses that reach into frontend/src by CUTTING THE SOURCE at the text of a',
    '# declaration (`export const X`), per file (T1655).',
    '# Format: <count> <path relative to the repo root>',
    '#',
    '# This is DEBT, not permission. A file may drop below its number (lock it in',
    '# with --regen), never rise above it, and a NEW file may not appear here at all.',
    '# The cure is frontend/scripts/src_module.cjs, which follows the export instead',
    '# of cutting for it. If a slice is DELIBERATE -- the module is dependency-free',
    '# on purpose and reading its text IS the point -- put `anchor-slice-ok: <reason>`',
    '# on that line rather than raising the number here.',
    '',
  ].join('\n');
  const body = [...scan(root, null).entries()].sort((a, b) => a[0].localeCompare(b[0]))
    .map(([f, at]) => at.length + ' ' + f).join('\n');
  fs.writeFileSync(basePath, head + body + '\n');
  console.log('check_harness_anchor: baseline rebuilt (%d file(s), %d slice(s))',
    hits.size, [...hits.values()].reduce((a, b) => a + b.length, 0));
  process.exit(0);
}

const base = readBaseline(basePath);
if (!base.size) {
  console.error('check_harness_anchor: baseline missing or empty at ' + BASELINE_REL
    + ' -- refusing to pass, because an empty baseline would make every file look clean');
  process.exit(2);
}

const over = [];
for (const [f, at] of hits) {
  const allowed = base.has(f) ? base.get(f) : 0;
  if (at.length > allowed) over.push([f, at, allowed]);
}

if (over.length) {
  console.log('check_harness_anchor: source-cutting harness(es) added (T1655)');
  for (const [f, at, a] of over) {
    console.log('  %s -- %d anchor slice(s), baseline %d', f, at.length, a);
    // One addressable line per slice. The file:line spelling is the one every
    // other gate in this repo uses and the one `edablo-worktree` reads when it
    // has to say WHO to tell about a red file it is not blocking anyone for.
    for (const n of at) console.log('    %s:%d', f, n);
  }
  console.log('');
  console.log('  A harness that cuts `frontend/src` at the text `export const X` breaks the');
  console.log('  day that declaration moves -- and the size ratchets are what move it.');
  console.log('  Measured: 37 of 37 such harnesses break on that seam, and six of the first');
  console.log('  seven report "X not found" rather than a syntax error, so the failure reads');
  console.log('  like the CODE is broken.');
  console.log('');
  console.log('  Use frontend/scripts/src_module.cjs:');
  console.log("    const { requireExport } = require('./src_module.cjs');");
  console.log("    const fn = requireExport(ABS_PATH_TO_MODULE, 'symbolName');");
  console.log('  It follows re-exports, bare `export { X }` and relative imports, so a split');
  console.log('  file, a renamed seam and a moved symbol all still hand back the function.');
  console.log('');
  console.log('  If the slice is DELIBERATE -- the module is dependency-free on purpose and');
  console.log('  reading its text is the point -- put `' + MARKER + ' <reason>` on that line.');
  process.exit(1);
}

// ⚠ SAY WHAT WAS LOOKED AT, not only what was found. "OK (0 file(s) with 0
// slice(s))" is true of a clean single-file call AND of a sweep that walked
// nothing -- and a caller reading the exit code cannot tell them apart. That
// ambiguity is the shape this repo has hit four times today (KL-682); a gate
// whose OK line does not name its reach is one rename away from being mute.
const scope = named.length
  ? named.length + ' path(s) given'
  : 'whole tree, ' + DIRS.join(' + ');
console.log('check_harness_anchor: OK (%s; %d file(s) with %d baselined slice(s))',
  scope, hits.size, [...hits.values()].reduce((a, b) => a + b.length, 0));
process.exit(0);
