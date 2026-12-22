#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * check_updater_side_effects.cjs (T1132) -- static gate for the React #185 class.
 *
 * The bug: a state updater is not a place to DO anything. React runs
 * `setX(prev => ...)` updaters during the RENDER phase and may run them more
 * than once, so calling a parent writer from inside one schedules another
 * component's state update while React is rendering. Nothing breaks the cycle:
 * the parent re-renders, the child's update queue is replayed, the updater
 * fires the writer again -- "Maximum update depth exceeded" (minified React
 * error #185), editor frozen or blank.
 *
 * That is T1132 verbatim: PivotWidget's pointerup persisted the dragged column
 * widths by reading them back out of a `setLiveW` updater
 * (`setLiveW(prev => { if (prev) onColWidthsChange(prev); return prev; })`),
 * so a width drag inside a composer section drove
 * onColWidthsChange -> onUpdateWidgetConfig -> patchSectionLayout ->
 * updateConfig -> setConfig, during render. Two crashes on LIVE, tenant northwind,
 * known only from telemetry -- nobody reported them. The fix (T1037) mirrors
 * the in-flight value in a ref and calls the writer from the event handler,
 * outside the updater.
 *
 * What is flagged: a call to an `on<Something>` function (the prop-callback
 * convention, incl. `x.onFoo()` and `onFoo?.()`) in the body of an updater
 * passed to a `set<Something>` call. Nested functions inside the updater are
 * NOT flagged -- they run later, which is exactly what the fix does.
 *
 * Opt-out: `// updater-ok: <reason>` on the call's line or the line above.
 *
 * Usage:
 *   node frontend/scripts/check_updater_side_effects.cjs [--root DIR] [files...]
 *     Tree-wide scan of frontend/src. File arguments are accepted and ignored,
 *     so the gate takes the same argument list as its siblings.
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
  // espree ships with eslint, which is a hard dependency of the surrounding
  // gate. Missing means node_modules is not installed -- a setup problem, not
  // a reason to fail somebody's commit.
  console.error('check_updater_side_effects: espree not available (npm install in frontend/) -- skipped.');
  process.exit(0);
}

const argv = process.argv.slice(2);
let root = null;
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === '--root') { root = argv[i + 1]; i += 1; }
}
if (!root) root = path.resolve(__dirname, '..', '..');
const SRC = path.join(root, 'frontend', 'src');
if (!fs.existsSync(SRC)) {
  console.error('check_updater_side_effects: no frontend/src under ' + root + ' -- skipped.');
  process.exit(2);
}

const SETTER = /^set[A-Z]/;
const HANDLER = /^on[A-Z]/;
const OPT_OUT = /updater-ok:/;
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

function calleeName(c) {
  if (!c) return null;
  if (c.type === 'Identifier') return c.name;
  if (c.type === 'ChainExpression') return calleeName(c.expression);
  if (c.type === 'CallExpression') return calleeName(c.callee);
  if (c.type === 'MemberExpression') {
    return c.property && c.property.type === 'Identifier' ? c.property.name : null;
  }
  return null;
}

// Walk the updater body WITHOUT entering nested functions: those run after the
// render phase, which is the shape the fix takes.
function scanUpdaterBody(node, hits) {
  if (!node || typeof node.type !== 'string') return;
  if (FN_TYPES.includes(node.type)) return;
  if (node.type === 'CallExpression') {
    const name = calleeName(node.callee);
    if (name && HANDLER.test(name)) hits.push({ name, line: node.loc.start.line });
  }
  for (const key of Object.keys(node)) {
    if (SKIP_KEYS.includes(key)) continue;
    const v = node[key];
    if (Array.isArray(v)) v.forEach(c => scanUpdaterBody(c, hits));
    else if (v && typeof v.type === 'string') scanUpdaterBody(v, hits);
  }
}

function walk(node, visit) {
  if (!node || typeof node.type !== 'string') return;
  visit(node);
  for (const key of Object.keys(node)) {
    if (SKIP_KEYS.includes(key)) continue;
    const v = node[key];
    if (Array.isArray(v)) v.forEach(c => walk(c, visit));
    else if (v && typeof v.type === 'string') walk(v, visit);
  }
}

const violations = [];
let parsed = 0;
for (const file of listFiles(SRC, [])) {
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
    console.error('check_updater_side_effects: parse failed for ' + path.relative(root, file) + ': ' + err.message);
    process.exit(2);
  }
  parsed += 1;
  walk(ast, (node) => {
    if (node.type !== 'CallExpression') return;
    const setter = calleeName(node.callee);
    if (!setter || !SETTER.test(setter)) return;
    if (node.arguments.length !== 1) return;
    const arg = node.arguments[0];
    if (arg.type !== 'ArrowFunctionExpression' && arg.type !== 'FunctionExpression') return;
    const hits = [];
    scanUpdaterBody(arg.body, hits);
    for (const h of hits) {
      const own = lines[h.line - 1] || '';
      const above = lines[h.line - 2] || '';
      if (OPT_OUT.test(own) || OPT_OUT.test(above)) continue;
      violations.push({ file: path.relative(root, file), line: h.line, setter, handler: h.name });
    }
  });
}

if (violations.length) {
  console.error('check_updater_side_effects: ' + violations.length + ' side effect(s) inside a state updater (T1132 / React #185):');
  for (const v of violations) {
    console.error('  ' + v.file + ':' + v.line + '  ' + v.setter + '(updater) calls ' + v.handler + '()');
  }
  console.error('');
  console.error('  React runs updaters during render, and may run them twice. Mirror the');
  console.error('  value in a ref and call the writer from the event handler instead');
  console.error('  (see frontend/src/widgets/Pivot/index.jsx, T1037), or mark the line');
  console.error('  `// updater-ok: <reason>` when the call genuinely cannot set state.');
  process.exit(1);
}
console.log('check_updater_side_effects: OK (' + parsed + ' files, no side effects in state updaters)');
process.exit(0);
