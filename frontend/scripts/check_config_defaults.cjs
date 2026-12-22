#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * check_config_defaults.cjs (T1515) -- static gate for the KL-698 class.
 *
 * The bug: a LITERAL default in a destructuring -- `const { rules = [] } =
 * config` -- builds a BRAND NEW array every render whenever the key is absent.
 * Feed that name to a hook dependency array and the dependency never compares
 * equal to itself: the memo recomputes forever, and when the effect behind it
 * sets state, the state change re-renders, which builds another new `[]`, which
 * re-fires the effect. The widget fetches in a loop until the browser gives up.
 *
 * Measured 2026-09-05 (KL-698, T1404): page x_t1308tree fired 4154 requests to
 * /tables/938/data in 9 seconds, control pages 55 and 84, console full of
 * ERR_INSUFFICIENT_RESOURCES. Measured again 2026-09-06 (KL-703, T1419):
 * AlertBoard and Calculator ate 9.00 s of script time in a 10 s window on an
 * UNCONFIGURED widget, control 0.02 s, and 0.01 s after the fix.
 *
 * Why a gate and not a third Key Learning: the class was written up as KL-698,
 * fixed in four widgets, and came back in two more inside a week -- then a
 * parser sweep for this ticket found 40 live sites in 28 files, so it never
 * actually left. A trap that returns for the Nth time gets its source closed,
 * not its description rewritten (INSTRUKCJA, "Key learnings").
 *
 * What is flagged: a destructured binding whose default is an empty array or
 * empty object literal, AND whose name appears in the dependency array of a
 * useMemo / useEffect / useCallback / useLayoutEffect in the SAME function
 * scope. Both halves are required, because the literal alone is harmless --
 * it is reaching a dependency array that turns it into a loop. Fix: import
 * EMPTY_LIST / EMPTY_OBJECT from `utils/stableEmpty` (module-level
 * Object.freeze, one stable reference for the life of the page).
 *
 * Scope: frontend/src only. `frontend/scripts/` is deliberately NOT scanned --
 * nothing there renders, so a fresh `[]` per call costs an allocation and
 * cannot loop (decision recorded here rather than left to accident, T1515).
 *
 * Opt-out: `// stable-default-ok: <reason>` on the binding's line or the line
 * above -- for a value that genuinely must be a new reference each time.
 *
 * Baseline: config_defaults_baseline.txt freezes the sites that existed when
 * the gate landed. It is DEBT and may shrink, never grow; a new site fails.
 *
 * Usage:
 *   node frontend/scripts/check_config_defaults.cjs [--root DIR] [files...]
 *   node frontend/scripts/check_config_defaults.cjs --update   # rewrite baseline
 *     File arguments are accepted and ignored, so the gate takes the same
 *     argument list as its siblings.
 *
 * Exit: 0 = clean, 1 = violation(s), 2 = setup problem.
 */
'use strict';

const fs = require('fs');
const path = require('path');

let espree;
try {
  espree = require('espree');
} catch (err) {
  // espree ships with eslint, a hard dependency of the surrounding gate.
  // Missing means node_modules is not installed -- a setup problem, not a
  // reason to fail somebody's commit.
  console.error('check_config_defaults: espree not available (npm install in frontend/) -- skipped.');
  process.exit(0);
}

const argv = process.argv.slice(2);
let root = null;
let update = false;
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === '--root') { root = argv[i + 1]; i += 1; }
  else if (argv[i] === '--update') { update = true; }
}
if (!root) root = path.resolve(__dirname, '..', '..');
const SRC = path.join(root, 'frontend', 'src');
// The baseline hangs off --root, NOT off __dirname: the debt list describes the
// TREE being checked, so running this script against a worktree has to read
// that worktree's list, not the one sitting next to the copy that happens to be
// executing (KL-704 -- a gate that infers its target from its own path reports
// on a tree nobody asked about, and says OK while doing it).
const BASELINE = path.join(root, 'frontend', 'scripts', 'config_defaults_baseline.txt');
if (!fs.existsSync(SRC)) {
  console.error('check_config_defaults: no frontend/src under ' + root + ' -- skipped.');
  process.exit(2);
}

const HOOK = /^(useMemo|useEffect|useCallback|useLayoutEffect)$/;
const OPT_OUT = /stable-default-ok:/;
const FN_TYPES = ['ArrowFunctionExpression', 'FunctionExpression', 'FunctionDeclaration'];
const SKIP_KEYS = ['loc', 'range', 'parent', 'start', 'end'];

function listFiles(dir, out) {
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name);
    const st = fs.statSync(p);
    if (st.isDirectory()) listFiles(p, out);
    else if (/\.jsx?$/.test(name)) out.push(p);
  }
  return out;
}

// An empty `[]` or `{}` -- the two shapes that are a fresh reference every time
// while looking like a constant. `[0]` or `{a:1}` are the same hazard in
// principle, but they are rare and always deliberate; keeping the rule to the
// two empty literals is what makes it obvious rather than arguable.
function isEmptyLiteral(node) {
  if (!node) return false;
  if (node.type === 'ArrayExpression') return node.elements.length === 0;
  if (node.type === 'ObjectExpression') return node.properties.length === 0;
  return false;
}

// Bindings introduced by one ObjectPattern property, with the name the code
// actually uses: `{ rules: myRules = [] }` binds `myRules`, not `rules`.
function patternBindings(pattern, out) {
  if (!pattern || pattern.type !== 'ObjectPattern') return out;
  for (const prop of pattern.properties) {
    if (prop.type !== 'Property') continue;
    const val = prop.value;
    if (!val || val.type !== 'AssignmentPattern') continue;
    if (!isEmptyLiteral(val.right)) continue;
    if (val.left.type !== 'Identifier') continue;
    out.push({
      name: val.left.name,
      line: prop.loc.start.line,
      kind: val.right.type === 'ArrayExpression' ? '[]' : '{}',
    });
  }
  return out;
}

// One scope per function: a name is only a hazard where it is BOTH declared
// with a literal default AND named in a dependency array. Matching file-wide
// would flag a binding in one component because a same-named dependency exists
// in another -- a gate that cries wolf is a gate somebody disarms.
function scanFile(file, rel) {
  const src = fs.readFileSync(file, 'utf8');
  const lines = src.split('\n');
  let ast;
  try {
    ast = espree.parse(src, {
      ecmaVersion: 2022,
      sourceType: 'module',
      loc: true,
      ecmaFeatures: { jsx: true },
    });
  } catch (err) {
    console.error('check_config_defaults: parse failed for ' + rel + ': ' + err.message);
    process.exit(2);
  }

  const scopes = [];
  const open = { decls: [], deps: new Set() };
  scopes.push(open);

  (function walk(node, scope) {
    if (!node || typeof node.type !== 'string') return;

    let inner = scope;
    if (FN_TYPES.includes(node.type)) {
      inner = { decls: [], deps: new Set() };
      scopes.push(inner);
      for (const param of node.params) patternBindings(param, inner.decls);
    } else if (node.type === 'VariableDeclarator') {
      patternBindings(node.id, scope.decls);
    } else if (node.type === 'CallExpression'
               && node.callee.type === 'Identifier' && HOOK.test(node.callee.name)) {
      // The dependency array is the hook's last argument and belongs to the
      // scope holding the CALL, not to the callback's own scope.
      const last = node.arguments[node.arguments.length - 1];
      if (last && last.type === 'ArrayExpression') {
        for (const el of last.elements) {
          if (el && el.type === 'Identifier') scope.deps.add(el.name);
        }
      }
    }

    for (const key of Object.keys(node)) {
      if (SKIP_KEYS.includes(key)) continue;
      const v = node[key];
      if (Array.isArray(v)) v.forEach(c => walk(c, inner));
      else if (v && typeof v.type === 'string') walk(v, inner);
    }
  })(ast, open);

  const hits = [];
  for (const scope of scopes) {
    for (const d of scope.decls) {
      if (!scope.deps.has(d.name)) continue;
      const own = lines[d.line - 1] || '';
      const above = lines[d.line - 2] || '';
      if (OPT_OUT.test(own) || OPT_OUT.test(above)) continue;
      hits.push({ file: rel, line: d.line, name: d.name, kind: d.kind });
    }
  }
  return hits;
}

function readBaseline() {
  const counts = new Map();
  if (!fs.existsSync(BASELINE)) return counts;
  for (const raw of fs.readFileSync(BASELINE, 'utf8').split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    counts.set(line, (counts.get(line) || 0) + 1);
  }
  return counts;
}

// Keyed by file and NAME, never by line number: a baseline keyed on lines goes
// stale the first time somebody adds an import above, and a stale baseline is
// noise that gets regenerated instead of paid down.
const keyOf = (h) => h.file + '::' + h.name + h.kind;

const files = listFiles(SRC, []);
const hits = [];
for (const file of files) hits.push(...scanFile(file, path.relative(root, file)));

// A gate that parsed nothing must not report success -- "green on an empty
// list" is the failure mode this whole family of gates exists to prevent.
if (files.length === 0) {
  console.error('check_config_defaults: no .js/.jsx under ' + SRC + ' -- refusing to pass.');
  process.exit(2);
}

if (update) {
  const body = hits.map(keyOf).sort();
  fs.writeFileSync(BASELINE,
    '# Generated by check_config_defaults.cjs --update (T1515).\n'
    + '# Literal `= []` / `= {}` defaults that reach a hook dependency array,\n'
    + '# as they stood when the gate landed. This list is DEBT, not approval:\n'
    + '# it may shrink, never grow. A new entry fails the gate.\n'
    + '# Burning it down is T1557 -- each site needs a MEASUREMENT first\n'
    + '# (KL-703: the symbol nominates, the profile qualifies), because some of\n'
    + '# these loop and some only recompute a memo.\n'
    + '# Off the list: import EMPTY_LIST / EMPTY_OBJECT from utils/stableEmpty,\n'
    + '# or annotate `// stable-default-ok: <reason>`.\n'
    + body.join('\n') + '\n', 'utf8');
  console.log('baseline updated: ' + body.length + ' entries');
  process.exit(0);
}

const base = readBaseline();
const seen = new Map();
const fresh = [];
for (const h of hits) {
  const k = keyOf(h);
  const n = (seen.get(k) || 0) + 1;
  seen.set(k, n);
  if (n > (base.get(k) || 0)) fresh.push(h);
}

if (fresh.length) {
  console.error('check_config_defaults: ' + fresh.length
    + ' literal default(s) reaching a hook dependency array (KL-698 / KL-703):');
  for (const h of fresh) {
    console.error('  ' + h.file + ':' + h.line + '  ' + h.name + ' = ' + h.kind
      + '  -> named in a hook dependency array');
  }
  console.error('');
  console.error('  A literal `[]` / `{}` default is a new reference every render when the');
  console.error('  key is absent, so the dependency never equals itself and the memo or');
  console.error('  effect re-runs forever (measured: 4154 requests in 9 s, KL-698).');
  console.error('  Fix: import { EMPTY_LIST, EMPTY_OBJECT } from utils/stableEmpty and use');
  console.error('  those as the defaults, or mark the line `// stable-default-ok: <reason>`');
  console.error('  when the value genuinely must be fresh each render.');
  process.exit(1);
}

const paid = [...base.keys()].filter(k => !seen.has(k)).length;
if (paid) {
  console.log('check_config_defaults: OK (' + files.length + ' files, ' + hits.length
    + ' baselined; ' + paid + ' fewer than baseline -- run --update to lock it in)');
} else {
  console.log('check_config_defaults: OK (' + files.length + ' files, ' + hits.length
    + ' baselined, no new literal defaults in hook dependencies)');
}
process.exit(0);
