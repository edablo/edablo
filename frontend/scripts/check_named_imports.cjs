#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * check_named_imports.cjs (T1583)
 *
 * An imported NAME must exist in the module it is imported from.
 *
 * On 2026-09-06 three separate sessions broke `origin/dev` with the same bug in
 * one day, and the third one blocked the whole fleet's deploy for the evening:
 *
 *   db5d1134 [T1404]  `rowBgColor` imported from `components/table/tableHelpers`
 *                     -- it lives in `utils/chipColors.js`.        fix 48b010a4
 *   668518fe [T1475]  "the setting-row merge left four imports with nothing to
 *                     import for".
 *   e3c4b0f7 [T1478]  the Timer split: `useTimerEntries.js:31` asks
 *                     `./timerModel` for seven names and five are not there --
 *                     three live in `utils/storage.js`, one in
 *                     `state/undoStore.js`, and `storeKey` exists NOWHERE: it
 *                     was a local const in the old `index.jsx:58` and the split
 *                     dropped it.
 *
 * Every gate was green for all three. That is not bad luck, it is arithmetic:
 *
 *   - `esbuild` without `--bundle` is a SYNTAX check. It never opens the module
 *     it is importing from, so a missing export is invisible to it BY
 *     CONSTRUCTION. Turning `--bundle` on is not the fix -- INSTRUKCJA rules it
 *     out on purpose, because bundling tries to resolve fonts and aliases and
 *     buries you in phantom errors (KL-217 measured that too).
 *   - `check_import_cycles.cjs` builds the very same module graph this gate
 *     needs, but it answers a different question -- cycles and orphans. On the
 *     exact HEAD where the build was broken it printed
 *     `OK (614 modules, 1 cycle(s))` and exited 0.
 *   - `edablo-build-ok` would catch it, but it runs AFTER the deploy, i.e.
 *     after the breakage has already stopped everyone else.
 *
 * The trap itself was written down twice and neither entry helped any of the
 * three sessions: KL-217 ("esbuild per-file and edablo-lint do NOT prove that
 * an imported module EXISTS ... a gate never seen red for a class does not
 * guard that class") and KL-545 ("a gate for DEAD imports does not see MISSING
 * ones, and it is the second class that kills a feature"). KL-545 was then
 * fixed AT SOURCE on the backend -- F821 is wired into check_dead_imports.py as
 * a hard rule. The frontend got no counterpart, and the frontend is the side
 * currently doing a run of large-file splits. This gate is that counterpart.
 *
 * WHAT IT CHECKS, and only this:
 *   `import { a, b as c } from './x'`   -> './x' must export `a` and `b`
 *   `import d from './x'`               -> './x' must have a default export
 *   `export { a } from './x'`           -> same rule, re-exports included
 *   a relative specifier that looks like JS must RESOLVE to a file
 *
 * WHAT IT DELIBERATELY DOES NOT DO:
 *   - bare specifiers (`react`, `lucide-react`): resolving those means reading
 *     node_modules, which is the dependency this gate exists to avoid. It has
 *     to run in a worktree with no install.
 *   - `import * as ns from './x'`: a namespace has no name list to check.
 *   - `.css`, `.json`, `?worker`, `?raw`, assets: not modules with exports.
 *
 * A module whose own export list cannot be fully computed -- because it does
 * `export * from 'some-package'` -- is marked OPAQUE and every import from it is
 * skipped. Guessing there would produce exactly the false accusation that makes
 * people disable a gate.
 *
 * An unresolvable relative path is REPORTED, never passed over in silence. That
 * is not pedantry: the session that hit db5d1134 nearly missed their own bug
 * because `grep tableHelpers.js` came back empty and they read it as "grep is
 * lying" rather than "wrong extension" -- the module is `.jsx`. A gate that goes
 * quiet when it cannot find a file falls into the very trap it is guarding.
 *
 *   node frontend/scripts/check_named_imports.cjs [--root DIR] [files...]
 *     --root DIR          repo root (default: two levels up from this script)
 *     --baseline FILE     known violations that do not fail the run
 *     --write-baseline    freeze today's violations into the baseline
 *     files...            narrow the REPORT to these files (the graph is always
 *                         whole -- an export set cannot be computed from a
 *                         subset, and a narrow run that silently checked less
 *                         would be KL-729's shape)
 *
 * Exit 0 clean, 1 on an unbaselined violation, 2 on a usage/setup problem.
 */
'use strict';

const fs = require('fs');
const path = require('path');

let espree;
try {
  espree = require('espree');
} catch {
  // espree ships with eslint, which the surrounding gate already depends on. If
  // it is missing, node_modules is not installed -- say so and get out of the
  // way rather than failing a commit over a setup problem.
  console.error('check_named_imports: espree not available (npm install in frontend/) -- skipped.');
  process.exit(0);
}

// ---------------------------------------------------------------- arguments

const argv = process.argv.slice(2);
let root = null;
let baselineFile = null;
let writeBaseline = false;
const targetArgs = [];

for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--root') root = argv[++i];
  else if (a === '--baseline') baselineFile = argv[++i];
  else if (a === '--write-baseline') writeBaseline = true;
  else targetArgs.push(a);
}

if (!root) root = path.resolve(__dirname, '..', '..');
root = path.resolve(root);
const SRC = path.join(root, 'frontend', 'src');
if (!baselineFile) baselineFile = path.join(root, 'backend', 'scripts', 'named_imports_baseline.txt');

if (!fs.existsSync(SRC)) {
  console.error(`check_named_imports: ${SRC} not found (wrong --root?)`);
  process.exit(2);
}

const rel = (p) => path.relative(root, p);

// ------------------------------------------------------------------ sources

function listSources(dir) {
  const out = [];
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    if (ent.name === 'node_modules' || ent.name.startsWith('.')) continue;
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) out.push(...listSources(p));
    else if (/\.jsx?$/.test(ent.name)) out.push(p);
  }
  return out;
}

/** Resolve a relative import the way Vite does: exact, +.js/.jsx, /index.js(x).
 *  Same shape as check_import_cycles.cjs -- one resolution rule for the tree. */
function resolveImport(fromFile, spec) {
  if (!spec || spec[0] !== '.') return null;   // bare package -> not our graph
  const base = path.resolve(path.dirname(fromFile), spec);
  const candidates = [base, `${base}.js`, `${base}.jsx`,
    path.join(base, 'index.js'), path.join(base, 'index.jsx')];
  for (const c of candidates) {
    if (!/\.jsx?$/.test(c)) continue;          // .css/.json imports are not modules here
    try {
      if (fs.statSync(c).isFile()) return c;
    } catch { /* not there, try next */ }
  }
  return null;
}

/** A relative specifier that we EXPECT to be a JS module -- so failing to
 *  resolve it is a finding, not a shrug. Assets and query-suffixed imports
 *  (`?worker`, `?raw`, `?url`) are Vite's business, not ours. */
function looksLikeModule(spec) {
  if (!spec || spec[0] !== '.') return false;
  if (spec.includes('?')) return false;
  return !/\.(css|scss|sass|less|json|svg|png|jpe?g|gif|webp|woff2?|ttf|otf|eot|mp[34]|webm|txt|md|wasm|glsl|frag|vert)$/i.test(spec);
}

const files = listSources(SRC);
const astOf = new Map();

function astFor(file) {
  if (astOf.has(file)) return astOf.get(file);
  let ast = null;
  try {
    ast = espree.parse(fs.readFileSync(file, 'utf8'), {
      ecmaVersion: 'latest',
      sourceType: 'module',
      ecmaFeatures: { jsx: true },
      loc: true,
    });
  } catch (err) {
    // A syntax error is the esbuild gate's job to report, not ours. Skipping a
    // file costs us its exports -- so it becomes OPAQUE below, never "exports
    // nothing", which would accuse every one of its importers.
    console.error(`check_named_imports: skipped ${rel(file)} (parse error: ${err.message})`);
  }
  astOf.set(file, ast);
  return ast;
}

// ------------------------------------------------------- what a module exports

/** Every name bound by a pattern -- `export const {a, b: [c]} = x` is legal. */
function patternNames(node, out) {
  if (!node) return out;
  switch (node.type) {
    case 'Identifier': out.add(node.name); break;
    case 'ObjectPattern': for (const p of node.properties) {
      patternNames(p.type === 'RestElement' ? p.argument : p.value, out);
    } break;
    case 'ArrayPattern': for (const e of node.elements) patternNames(e, out); break;
    case 'AssignmentPattern': patternNames(node.left, out); break;
    case 'RestElement': patternNames(node.argument, out); break;
    default: break;
  }
  return out;
}

// file -> {names:Set, opaque:boolean}. `opaque` means "this module's export list
// is not fully knowable here", which mutes checks against it.
const exportsCache = new Map();

function exportsOf(file, seen) {
  if (exportsCache.has(file)) return exportsCache.get(file);
  // A cycle of `export * from` cannot be resolved by descending further; return
  // an empty contribution for the re-entry and let the outer frame finish.
  seen = seen || new Set();
  if (seen.has(file)) return { names: new Set(), opaque: false };
  seen.add(file);

  const ast = astFor(file);
  if (!ast) {
    const unknown = { names: new Set(), opaque: true };
    exportsCache.set(file, unknown);
    return unknown;
  }

  const names = new Set();
  let opaque = false;

  for (const node of ast.body) {
    if (node.type === 'ExportDefaultDeclaration') {
      names.add('default');
    } else if (node.type === 'ExportNamedDeclaration') {
      if (node.declaration) {
        const d = node.declaration;
        if (d.type === 'VariableDeclaration') {
          for (const decl of d.declarations) patternNames(decl.id, names);
        } else if (d.id) {
          names.add(d.id.name);           // function / class declaration
        }
      }
      for (const spec of node.specifiers) {
        names.add(spec.exported.name || spec.exported.value);
      }
      // `export { a } from './x'` also depends on './x' having `a` -- that is
      // checked in the import pass, which walks re-exports too.
    } else if (node.type === 'ExportAllDeclaration') {
      if (node.exported) {
        names.add(node.exported.name || node.exported.value);   // export * as ns from
        continue;
      }
      const target = resolveImport(file, node.source.value);
      if (!target) {
        // `export * from 'some-package'` -- we do not read node_modules, so this
        // module's export list is genuinely unknown. Muting is the only honest
        // answer; guessing would accuse every importer of a name we cannot see.
        opaque = true;
        continue;
      }
      const inner = exportsOf(target, seen);
      if (inner.opaque) opaque = true;
      for (const n of inner.names) if (n !== 'default') names.add(n);
    }
  }

  const res = { names, opaque };
  exportsCache.set(file, res);
  return res;
}

// ------------------------------------------------------------------ the check

const findings = [];   // {key, file, line, text}

function report(file, line, text) {
  findings.push({ key: `${rel(file)}\t${text}`, file, line, text });
}

for (const file of files) {
  const ast = astFor(file);
  if (!ast) continue;

  for (const node of ast.body) {
    const isImport = node.type === 'ImportDeclaration';
    const isReexport = (node.type === 'ExportNamedDeclaration' || node.type === 'ExportAllDeclaration') && node.source;
    if (!isImport && !isReexport) continue;

    const spec = node.source.value;
    if (!looksLikeModule(spec)) continue;
    const line = node.loc.start.line;

    const target = resolveImport(file, spec);
    if (!target) {
      // Loud on purpose. See the header: a silent miss here is the same failure
      // mode as the gate that cannot see the class at all.
      report(file, line, `unresolved module '${spec}' (tried .js, .jsx and index.js(x))`);
      continue;
    }

    const { names: available, opaque } = exportsOf(target);
    if (opaque) continue;   // export list not fully knowable -- never guess

    // Which names does this statement demand from the target?
    const wanted = [];
    if (isImport) {
      for (const s of node.specifiers) {
        if (s.type === 'ImportDefaultSpecifier') wanted.push('default');
        else if (s.type === 'ImportSpecifier') wanted.push(s.imported.name || s.imported.value);
        // ImportNamespaceSpecifier: a namespace has no name list to check.
      }
    } else if (node.type === 'ExportNamedDeclaration') {
      for (const s of node.specifiers) wanted.push(s.local.name || s.local.value);
    }
    // `export * from './x'` demands nothing by name.

    for (const name of wanted) {
      if (available.has(name)) continue;
      const what = name === 'default'
        ? `no default export in '${spec}'`
        : `'${name}' is not exported by '${spec}'`;
      report(file, line, what);
    }
  }
}

// ----------------------------------------------------------------- baseline

function readBaseline() {
  try {
    return new Set(fs.readFileSync(baselineFile, 'utf8')
      .split('\n').filter(l => l && !l.startsWith('#')));
  } catch { return new Set(); }
}

if (writeBaseline) {
  const header = [
    '# named_imports_baseline.txt -- violations of check_named_imports.cjs that',
    '# already existed when the gate landed (T1583). Each line is',
    '# "<file>\\t<what>". This list may SHRINK, never grow: a new missing export',
    '# is a broken build, and the three that landed on 2026-09-06 are why the',
    '# gate exists. Regenerate only after deliberately accepting what is here.',
    `# Written ${new Date().toISOString().slice(0, 10)}.`,
  ].join('\n');
  const body = findings.map(f => f.key).sort().join('\n');
  fs.writeFileSync(baselineFile, header + '\n' + (body ? body + '\n' : ''));
  console.log(`check_named_imports: baseline written (${findings.length} entr${findings.length === 1 ? 'y' : 'ies'}) -> ${rel(baselineFile)}`);
  process.exit(0);
}

const baseline = readBaseline();
let fresh = findings.filter(f => !baseline.has(f.key));

// File arguments narrow what BLOCKS, never the graph and never the report: an
// export set cannot be computed from a subset of the tree, and a narrow run that
// quietly checked less is exactly KL-729 -- green because it was not really
// asked. So violations elsewhere are still printed, they just do not fail the
// caller's commit. Same contract as the cycle gate beside it.
let elsewhere = [];
if (targetArgs.length) {
  const wanted = new Set(targetArgs.map(a => path.resolve(a)));
  elsewhere = fresh.filter(f => !wanted.has(path.resolve(f.file)));
  fresh = fresh.filter(f => wanted.has(path.resolve(f.file)));
}

const line = (f) => `  ${rel(f.file)}:${f.line}  ${f.text}`;
const byPlace = (a, b) => (a.file + a.line).localeCompare(b.file + b.line);

if (elsewhere.length) {
  console.error(`check_named_imports: ${elsewhere.length} violation(s) elsewhere in the tree -- not yours, not blocking:`);
  for (const f of elsewhere.sort(byPlace)) console.error(line(f));
  console.error('');
}

if (!fresh.length) {
  const nb = baseline.size ? `, ${baseline.size} baselined` : '';
  console.log(`check_named_imports: OK (${files.length} modules${nb}) [tree ${root}]`);
  process.exit(0);
}

console.error('check_named_imports: an imported name does not exist in the module it comes from.');
console.error('This is the class that broke origin/dev three times on 2026-09-06 (T1583).');
console.error('');
for (const f of fresh.sort(byPlace)) console.error(line(f));
console.error('');
console.error('Fix the import (the name usually moved to another module), or export the name.');
console.error('Deliberately accepting these: node frontend/scripts/check_named_imports.cjs --write-baseline');
process.exit(1);
