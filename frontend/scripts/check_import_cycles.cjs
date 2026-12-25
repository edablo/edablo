#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * check_import_cycles.cjs (T792) -- static gate for the T791 bug class.
 *
 * The bug: a module that sits in an import cycle reads an imported binding
 * WHILE IT INITIALISES (module-level `const X = IMPORTED.map(...)`,
 * `Object.fromEntries(IMPORTED...)`, `IMPORTED[key]`, ...). Whether that read
 * lands before or after the other module finished evaluating depends on the
 * order the bundler happens to emit modules into a chunk -- so the code can
 * work for two months and then throw "Cannot access X before initialization"
 * on a commit that never touched either file (T791: white screen on beta,
 * thrown before React mounted, no login field).
 *
 * Reads hidden inside a function, an arrow or a getter are fine -- that IS the
 * T791 fix -- so they are ignored here.
 *
 * The gate is deliberately narrow: it only flags reads of bindings imported
 * from a module in the SAME strongly connected component (i.e. an actual
 * cycle). Everything else initialises in a fixed order and cannot hit TDZ.
 *
 * Usage:
 *   node frontend/scripts/check_import_cycles.cjs [--root DIR] [files...]
 *     Files are the ones being committed (repo-root, absolute or
 *     frontend-relative). A new violation fails the gate when it sits in a
 *     cycle that any of those files belongs to; violations elsewhere are
 *     printed as notes so one session's commit is not blocked by another's
 *     (see Key learnings, T801).
 *   ... --all                 every new violation fails (used by full sweeps)
 *   ... --list-cycles         print the import cycles and exit 0
 *   ... --write-baseline      re-burn the baseline file from current state
 *
 * Exit: 0 = no new violations, 1 = new violation(s), 2 = setup problem.
 *
 * Baseline: backend/scripts/import_cycle_baseline.txt, one `path::binding`
 * per line. Existing debt is absorbed so the gate does not block every
 * commit; the list is meant to shrink, never grow.
 */
'use strict';

const fs = require('fs');
const path = require('path');

let espree;
try {
  espree = require('espree');
} catch (err) {
  // eslint is a hard dependency of the surrounding gate, and espree ships with
  // it -- if it is missing, node_modules is not installed at all. Say so and
  // get out of the way rather than failing a commit for a setup problem.
  console.error('check_import_cycles: espree not available (npm install in frontend/) -- skipped.');
  // T1665: exit 0 stays right for the HUMAN callers this was written for -- a setup
  // problem must not fail somebody's commit. It is WRONG for a machine-readable
  // mode: --orphans-porcelain answers "the orphan set is []" on stdout, and an
  // empty set from a gate that never ran is indistinguishable from a clean tree.
  // Measured 2026-09-12 while building the ratchet: with the streams merged the
  // caller ingests this SENTENCE as an orphan path; with them separated it ingests
  // nothing and prints PASS. Both are the failure the ratchet's own header forbids,
  // so the refusal belongs HERE, where the reason is known.
  process.exit(process.argv.includes('--orphans-porcelain') ? 2 : 0);
}

// ---------------------------------------------------------------- arguments

const argv = process.argv.slice(2);
let root = null;
let baselineFile = null;
let writeBaseline = false;
let failAll = false;
let listCycles = false;
let listOrphans = false;
let strictOrphans = false;   // T1499: --list-orphans reports, --strict-orphans REFUSES
let porcelain = false;       // T1665: machine-readable orphan list, one path per line
const targetArgs = [];

for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--root') root = argv[++i];
  else if (a === '--baseline') baselineFile = argv[++i];
  else if (a === '--write-baseline') writeBaseline = true;
  else if (a === '--all') failAll = true;
  else if (a === '--list-cycles') listCycles = true;
  else if (a === '--list-orphans') listOrphans = true;
  else if (a === '--strict-orphans') { listOrphans = true; strictOrphans = true; }
  // T1665: one path per line, nothing else, exit 0 whatever it finds. The
  // orphan RATCHET compares two of these (base vs head) and fails only on the
  // difference, so it needs a list it can trust -- parsing the human report
  // would tie a gate to the wording of an explanation, which is the class of
  // mistake this repo spent 2026-09-12 removing. Reporting only; the refusal
  // still belongs to --strict-orphans.
  else if (a === '--orphans-porcelain') { listOrphans = true; porcelain = true; }
  else targetArgs.push(a);
}

if (!root) root = path.resolve(__dirname, '..', '..');
root = path.resolve(root);
const SRC = path.join(root, 'frontend', 'src');
if (!baselineFile) baselineFile = path.join(root, 'backend', 'scripts', 'import_cycle_baseline.txt');

if (!fs.existsSync(SRC)) {
  console.error(`check_import_cycles: ${SRC} not found (wrong --root?)`);
  process.exit(2);
}

const rel = (p) => path.relative(root, p);

// ------------------------------------------------------------ module graph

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

/** Resolve a relative import the way Vite does: exact, +.js/.jsx, /index.js(x). */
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

/**
 * Which of a module's exports are safe to read while a cycle is still
 * unwinding. A function declaration is initialised when the module is
 * INSTANTIATED -- before a single line of any module in the cycle runs -- so it
 * can never be caught in the TDZ. `const`/`let`/`class` and every expression
 * export can be, and those are exactly what this gate is about. Without this
 * distinction every component registry in the repo (`{ table: ViewRouter }`,
 * all `export default function` components) reads as a violation and the
 * signal drowns.
 */
function collectExportKinds(ast) {
  const localHoisted = new Set();
  for (const node of ast.body) {
    if (node.type === 'FunctionDeclaration' && node.id) localHoisted.add(node.id.name);
    if (node.type === 'ExportNamedDeclaration' && node.declaration
      && node.declaration.type === 'FunctionDeclaration' && node.declaration.id) {
      localHoisted.add(node.declaration.id.name);
    }
  }
  const kinds = new Map();   // exported name -> 'hoisted' | 'tdz'
  for (const node of ast.body) {
    if (node.type === 'ExportDefaultDeclaration') {
      const decl = node.declaration;
      const hoisted = !!decl && (decl.type === 'FunctionDeclaration'
        || (decl.type === 'Identifier' && localHoisted.has(decl.name)));
      kinds.set('default', hoisted ? 'hoisted' : 'tdz');
    } else if (node.type === 'ExportNamedDeclaration') {
      if (node.source) continue;                     // re-export chain: stay careful
      const decl = node.declaration;
      if (decl && decl.type === 'FunctionDeclaration' && decl.id) {
        kinds.set(decl.id.name, 'hoisted');
      } else if (decl && decl.type === 'VariableDeclaration') {
        for (const d of decl.declarations) if (d.id.type === 'Identifier') kinds.set(d.id.name, 'tdz');
      } else if (decl && decl.id) {
        kinds.set(decl.id.name, 'tdz');              // class declaration
      }
      for (const spec of node.specifiers || []) {
        const exported = spec.exported.name || spec.exported.value;
        kinds.set(exported, localHoisted.has(spec.local.name) ? 'hoisted' : 'tdz');
      }
    }
  }
  return kinds;
}

const files = listSources(SRC);
const asts = new Map();          // file -> Program
const bindingsOf = new Map();    // file -> Map(localName -> {source, imported})
const edgesOf = new Map();       // file -> Set(file)
const exportKindsOf = new Map(); // file -> Map(exportedName -> 'hoisted'|'tdz')

for (const file of files) {
  let ast;
  try {
    ast = espree.parse(fs.readFileSync(file, 'utf8'), {
      ecmaVersion: 'latest',
      sourceType: 'module',
      ecmaFeatures: { jsx: true },
      loc: true,
    });
  } catch (err) {
    // A syntax error is the esbuild gate's job to report, not ours; skipping
    // one file only costs us its edges.
    console.error(`check_import_cycles: skipped ${rel(file)} (parse error: ${err.message})`);
    continue;
  }
  asts.set(file, ast);

  const bindings = new Map();
  const edges = new Set();
  for (const node of ast.body) {
    const isImport = node.type === 'ImportDeclaration';
    const isReexport = (node.type === 'ExportNamedDeclaration' || node.type === 'ExportAllDeclaration') && node.source;
    if (!isImport && !isReexport) continue;
    const target = resolveImport(file, node.source.value);
    if (!target) continue;
    edges.add(target);
    if (!isImport) continue;   // `export ... from` creates no local binding
    for (const spec of node.specifiers) {
      const imported = spec.type === 'ImportDefaultSpecifier' ? 'default'
        : spec.type === 'ImportNamespaceSpecifier' ? '*'
          : (spec.imported && (spec.imported.name || spec.imported.value)) || spec.local.name;
      bindings.set(spec.local.name, { source: target, imported });
    }
  }
  bindingsOf.set(file, bindings);
  edgesOf.set(file, edges);
  exportKindsOf.set(file, collectExportKinds(ast));
}

// Dynamic `import()` is intentionally NOT an edge: it runs after both modules
// finished initialising, so it cannot produce the TDZ this gate is about.
//
// It IS a reference, though, which is a different question -- and the reason
// --list-orphans below walks the whole AST for `import(...)` and for the
// `new URL('./x', import.meta.url)` form Vite compiles into a worker. Answering
// "who reaches this file" with the static graph alone reports the entire CAD
// viewer, the lazy Chart and the icon library as dead code; every one of them is
// live. (T964: an ad-hoc grep gave exactly that answer and nine files nearly got
// deleted on the strength of it.)
function collectReferences(ast, file, out) {
  // Vite query suffixes are references too: `./occtWorker.js?worker` is how the
  // CAD viewer pulls in its WASM worker, and `?url` / `?raw` appear for assets.
  // The cycle graph deliberately ignores them (a separate bundle cannot cause a
  // TDZ), so the stripping lives here rather than in resolveImport.
  const resolveRef = (spec) =>
    typeof spec === 'string' ? resolveImport(file, spec.split('?')[0]) : null;
  const seen = new Set();
  (function walk(node) {
    if (!node || typeof node !== 'object' || seen.has(node)) return;
    seen.add(node);
    if ((node.type === 'ImportDeclaration'
      || node.type === 'ImportExpression'
      || node.type === 'ExportNamedDeclaration'
      || node.type === 'ExportAllDeclaration')
      && node.source && node.source.type === 'Literal') {
      const t = resolveRef(node.source.value);
      if (t) out.add(t);
    }
    // new Worker(new URL('./occtWorker.js', import.meta.url)) and friends.
    if (node.type === 'NewExpression' && node.callee && node.callee.name === 'URL'
        && node.arguments && node.arguments[0] && node.arguments[0].type === 'Literal') {
      const t = resolveRef(node.arguments[0].value);
      if (t) out.add(t);
    }
    for (const key of Object.keys(node)) {
      if (key === 'loc' || key === 'range' || key === 'parent') continue;
      const v = node[key];
      if (Array.isArray(v)) v.forEach(walk);
      else if (v && typeof v === 'object' && typeof v.type === 'string') walk(v);
    }
  })(ast);
}

if (listOrphans) {
  // Reachability, not just in-degree: a module imported only by another orphan
  // is still dead. Roots are the app entry points -- anything index.html loads.
  // T2601: demo/main.jsx is the entry of the second page of the build (demo.html, the
  // public demo page). An entry, not an exception: it is what an HTML file loads.
  const ENTRIES = ['main.jsx', 'main.js', 'demo/main.jsx'].map(n => path.join(SRC, n)).filter(f => fs.existsSync(f));
  const refs = new Map();
  for (const file of files) {
    const set = new Set(edgesOf.get(file) || []);
    const ast = asts.get(file);
    if (ast) collectReferences(ast, file, set);
    refs.set(file, set);
  }
  const live = new Set();
  const queue = [...ENTRIES];
  while (queue.length) {
    const f = queue.pop();
    if (!f || live.has(f)) continue;
    live.add(f);
    for (const t of (refs.get(f) || [])) queue.push(t);
  }
  // T1499: a module can legitimately be unreachable through this graph -- it is
  // reached from index.html or from a build script, neither of which is parsed
  // here. Such a file goes in this list WITH the path that reaches it, so the
  // next reader can check the claim instead of trusting it. The list is EMPTY
  // and that is the point: an empty allowlist is a gate, a growing one is a
  // second baseline nobody prunes. Kept inline rather than in a baseline file
  // because each entry needs a sentence, and a sentence does not survive a
  // one-path-per-line file.
  const ORPHAN_ALLOW = new Set([
    // 'frontend/src/example.js',   // reached from index.html directly
  ]);
  const orphans = files.filter(f => !live.has(f)).sort()
    .filter(f => !ORPHAN_ALLOW.has(rel(f)));
  if (porcelain) {
    // Sorted already (the .sort() above), so two runs are diffable as-is.
    for (const o of orphans) console.log(rel(o));
    process.exit(0);
  }
  if (!orphans.length) {
    console.log(`check_import_cycles: no orphan modules (${files.length} files, ${live.size} reachable from ${ENTRIES.length} entry point(s))`);
  } else {
    console.log(`check_import_cycles: ${orphans.length} module(s) unreachable from the entry point(s):`);
    for (const o of orphans) console.log(`  ${rel(o)}`);
    console.log('');
    console.log('  Reachability follows static imports, dynamic import() and');
    console.log('  new URL(..., import.meta.url) workers. A hit here is a real');
    console.log('  candidate for deletion -- but read it first: a file can also be');
    console.log('  reached from index.html or a build script, which is outside this graph.');
    if (strictOrphans) {
      console.log('');
      console.log('  Delete it, import it, or -- if it really is reached from outside this');
      console.log('  graph -- add it to ORPHAN_ALLOW in this file together with the path');
      console.log('  that reaches it.');
    }
  }
  // T1499: exit 1 only under --strict-orphans, so the informational callers that
  // existed before this flag keep behaving exactly as they did.
  process.exit(strictOrphans && orphans.length ? 1 : 0);
}

// -------------------------------------------------- strongly connected comps

/** Tarjan, iterative -- the graph is small but the cycles here are ~12 deep. */
function stronglyConnected(nodes, edgesMap) {
  const index = new Map();
  const low = new Map();
  const onStack = new Set();
  const stack = [];
  const comps = [];
  let counter = 0;

  for (const start of nodes) {
    if (index.has(start)) continue;
    const work = [{ node: start, iter: null }];
    while (work.length) {
      const frame = work[work.length - 1];
      const node = frame.node;
      if (frame.iter === null) {
        index.set(node, counter);
        low.set(node, counter);
        counter += 1;
        stack.push(node);
        onStack.add(node);
        frame.iter = Array.from(edgesMap.get(node) || []);
        frame.pos = 0;
      }
      if (frame.pos < frame.iter.length) {
        const next = frame.iter[frame.pos++];
        if (!edgesMap.has(next)) continue;           // outside the graph
        if (!index.has(next)) work.push({ node: next, iter: null });
        else if (onStack.has(next)) low.set(node, Math.min(low.get(node), index.get(next)));
        continue;
      }
      work.pop();
      if (work.length) {
        const parent = work[work.length - 1].node;
        low.set(parent, Math.min(low.get(parent), low.get(node)));
      }
      if (low.get(node) === index.get(node)) {
        const comp = [];
        let member;
        do {
          member = stack.pop();
          onStack.delete(member);
          comp.push(member);
        } while (member !== node);
        if (comp.length > 1) comps.push(comp);
        else if ((edgesMap.get(node) || new Set()).has(node)) comps.push(comp);
      }
    }
  }
  return comps;
}

const components = stronglyConnected(files, edgesOf);
const sccOf = new Map();   // file -> Set(files in the same cycle)
for (const comp of components) {
  const set = new Set(comp);
  for (const f of comp) sccOf.set(f, set);
}

/** Shortest path from `from` back to itself, staying inside its component. */
function cyclePath(from) {
  const scc = sccOf.get(from);
  if (!scc) return [];
  const prev = new Map();
  const queue = [from];
  const seen = new Set([from]);
  while (queue.length) {
    const node = queue.shift();
    for (const next of edgesOf.get(node) || []) {
      if (!scc.has(next)) continue;
      if (next === from) {
        const chain = [node];
        let cur = node;
        while (prev.has(cur)) { cur = prev.get(cur); chain.push(cur); }
        chain.reverse();
        return [...chain, from];
      }
      if (seen.has(next)) continue;
      seen.add(next);
      prev.set(next, node);
      queue.push(next);
    }
  }
  return [];
}

if (listCycles) {
  if (!components.length) console.log('check_import_cycles: no import cycles in frontend/src.');
  components
    .sort((a, b) => b.length - a.length)
    .forEach((comp, i) => {
      console.log(`\ncycle ${i + 1} (${comp.length} modules):`);
      comp.map(rel).sort().forEach((f) => console.log(`  ${f}`));
    });
  process.exit(0);
}

// ------------------------------------------------- module-level eager reads

const LAZY = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);
const SKIP_KEYS = new Set(['loc', 'range', 'start', 'end', 'parent', 'comments', 'tokens']);

/**
 * Walk what actually runs when the module is evaluated. Function bodies do
 * not (that is the fix), class bodies do not, but an IIFE does, and so does
 * `export default X`.
 */
function walkEager(node, onIdentifier) {
  if (!node || typeof node.type !== 'string') return;
  switch (node.type) {
    case 'FunctionDeclaration':
    case 'FunctionExpression':
    case 'ArrowFunctionExpression':
      return;
    case 'ClassDeclaration':
    case 'ClassExpression':
      walkEager(node.superClass, onIdentifier);   // `extends Imported` IS eager
      return;
    case 'ImportDeclaration':
    case 'ExportAllDeclaration':
      return;
    case 'ExportNamedDeclaration':
      if (node.source) return;                    // re-export, no value read
      walkEager(node.declaration, onIdentifier);
      return;                                     // `export { X }` = live binding, not a read
    case 'Identifier':
    case 'JSXIdentifier':
      onIdentifier(node);
      return;
    case 'MemberExpression':
    case 'JSXMemberExpression':
      walkEager(node.object, onIdentifier);
      if (node.computed) walkEager(node.property, onIdentifier);
      return;
    case 'Property':
      if (node.computed) walkEager(node.key, onIdentifier);
      walkEager(node.value, onIdentifier);
      return;
    case 'VariableDeclarator':
      // Only the initialiser runs; the pattern on the left declares names.
      walkEager(node.init, onIdentifier);
      return;
    case 'CallExpression':
    case 'NewExpression':
      if (node.callee && LAZY.has(node.callee.type)) {
        walkEager(node.callee.body, onIdentifier);   // IIFE: its body runs now
      } else {
        walkEager(node.callee, onIdentifier);
      }
      for (const arg of node.arguments || []) walkEager(arg, onIdentifier);
      return;
    default:
      break;
  }
  for (const key of Object.keys(node)) {
    if (SKIP_KEYS.has(key) || key === 'type') continue;
    const value = node[key];
    if (Array.isArray(value)) value.forEach((child) => walkEager(child, onIdentifier));
    else if (value && typeof value === 'object') walkEager(value, onIdentifier);
  }
}

const violations = [];   // {file, line, col, name, source}
for (const [file, ast] of asts) {
  const scc = sccOf.get(file);
  if (!scc) continue;                       // not in a cycle -> order is fixed
  const bindings = bindingsOf.get(file);
  if (!bindings || !bindings.size) continue;
  const seen = new Set();
  for (const statement of ast.body) {
    walkEager(statement, (idNode) => {
      const binding = bindings.get(idNode.name);
      if (!binding || !scc.has(binding.source)) return;
      // A hoisted function export is live before anything in the cycle runs.
      const kinds = exportKindsOf.get(binding.source);
      if (binding.imported !== '*' && kinds && kinds.get(binding.imported) === 'hoisted') return;
      const key = `${idNode.name}@${idNode.loc.start.line}`;
      if (seen.has(key)) return;
      seen.add(key);
      violations.push({
        file,
        line: idNode.loc.start.line,
        col: idNode.loc.start.column + 1,
        name: idNode.name,
        source: binding.source,
      });
    });
  }
}

// ------------------------------------------------------------- baseline I/O

const keyOf = (v) => `${rel(v.file)}::${v.name}`;

function readBaseline() {
  const known = new Set();
  if (!fs.existsSync(baselineFile)) return known;
  for (const raw of fs.readFileSync(baselineFile, 'utf8').split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    known.add(line);
  }
  return known;
}

if (writeBaseline) {
  const header = [
    '# import_cycle_baseline.txt (T792) -- module-level reads of an imported',
    '# binding inside an import cycle that already existed when the gate landed.',
    '# One `path::binding` per line. New entries must not be added: fix the read',
    '# instead (getter or compute-on-use, see Key learnings T791). Regenerate',
    '# after a fix with:',
    '#   node frontend/scripts/check_import_cycles.cjs --write-baseline',
    '',
  ].join('\n');
  const body = Array.from(new Set(violations.map(keyOf))).sort().join('\n');
  fs.writeFileSync(baselineFile, `${header}${body}${body ? '\n' : ''}`);
  console.log(`check_import_cycles: baseline written (${new Set(violations.map(keyOf)).size} entr(ies)) -> ${rel(baselineFile)}`);
  process.exit(0);
}

const baseline = readBaseline();
const fresh = violations.filter((v) => !baseline.has(keyOf(v)));

// ------------------------------------------------------- scope to the commit

/** Map a caller-supplied path (repo-root / absolute / frontend-relative) onto a source file. */
function resolveTarget(spec) {
  const tries = [
    path.resolve(root, spec),
    path.resolve(root, 'frontend', spec),
    path.resolve(spec),
  ];
  for (const t of tries) if (asts.has(t)) return t;
  return null;
}

const targets = targetArgs.map(resolveTarget).filter(Boolean);
const inScope = new Set();
if (failAll || !targets.length) {
  fresh.forEach((v) => inScope.add(v));
} else {
  for (const v of fresh) {
    const scc = sccOf.get(v.file);
    const touched = targets.some((t) => t === v.file || (scc && scc.has(t)));
    if (touched) inScope.add(v);
  }
}

function describe(v, prefix) {
  const chain = cyclePath(v.file).map((f) => path.relative(SRC, f));
  const lines = [
    `${prefix}${rel(v.file)}:${v.line}:${v.col}  ${v.name}  <- ${path.relative(SRC, v.source)}`,
  ];
  if (chain.length) lines.push(`      cycle (${chain.length - 1} hops): ${chain.join(' -> ')}`);
  return lines.join('\n');
}

const blocking = fresh.filter((v) => inScope.has(v));
const elsewhere = fresh.filter((v) => !inScope.has(v));

if (elsewhere.length) {
  console.log(`check_import_cycles: ${elsewhere.length} new eager read(s) outside the cycles you touched (not blocking):`);
  elsewhere.forEach((v) => console.log(describe(v, '  ')));
}

if (!blocking.length) {
  const cycles = components.length;
  console.log(`check_import_cycles: OK (${asts.size} modules, ${cycles} cycle(s), ${baseline.size} baselined read(s))`);
  process.exit(0);
}

console.error('check_import_cycles: eager read of an imported binding inside an import cycle (T791 class).');
console.error('An imported binding read while the module initialises throws "Cannot access X before');
console.error('initialization" as soon as the bundler reorders the chunk -- a white screen, thrown');
console.error('before React mounts. Read it lazily instead: a getter, or a function called at use time.');
console.error('');
blocking.forEach((v) => console.error(describe(v, '  ')));
console.error('');
console.error(`If this read is genuinely safe, say why in ${rel(baselineFile)} and add it there --`);
console.error('but the baseline is meant to shrink, so fixing the read is the expected move.');
process.exit(1);
