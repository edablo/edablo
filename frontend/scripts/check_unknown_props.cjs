#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/check_unknown_props.cjs -- T1637.
 *
 * A prop PASSED to one of our own components that the component never ACCEPTS.
 * React drops unknown props silently, so the control the caller thought it was
 * configuring simply does not exist, and nothing anywhere says so.
 *
 * WHY THIS GATE EXISTS RATHER THAN A THIRD PER-COMPONENT TEST. T1498 fixed SIX
 * instances on 2026-09-06 and closed. A seventh appeared four days later
 * (T1537): a new widget passed `right` and `headingSize` to WidgetHeader, which
 * takes neither, so its Refresh button was missing from the DOM while esbuild,
 * eslint, edablo-build, every .cjs guard and a full API measurement were green.
 * Only clicking the page found it. Two guards already do this check for ONE
 * component each (test_tablegrid_modals_context, test_raw_overlays_props); the
 * rule belongs to the TREE, not to a third hand-written copy.
 *
 * WHAT IT DELIBERATELY DOES NOT DO, so nobody reads more into a green run:
 *   * a prop that IS in the signature and is never used there is a DIFFERENT
 *     class and is not checked here -- better one class caught surely than two
 *     with holes (the ticket says so out loud);
 *   * a call site with {...spread}, a component with a rest param or a bare
 *     `props` argument, and any import it cannot resolve to a file are all
 *     UNDECIDABLE and skipped, not guessed. It prints how many, every run, so a
 *     green result is never mistaken for full coverage.
 *
 * TWO FALSE-POSITIVE CLASSES COST THE FIRST TWO RUNS AND ARE WHY THE CODE LOOKS
 * THE WAY IT DOES:
 *   1. Matching components by BARE NAME. This tree has two LinkedRecordPicker,
 *      two Section and two Badge in different directories, so a name-keyed index
 *      compares a call site against somebody else's component: 60 "hits", nearly
 *      all of them that mistake. Imports are resolved to an actual FILE here.
 *   2. `const X = lazyWithReload(() => import('./X'), 'x')` is a LOADER, not a
 *      definition -- the arrow takes no parameters, so reading them says "accepts
 *      nothing" and every prop looks unknown: 82 of 86 hits in the second run.
 *      A wrapped function with zero parameters is undecidable and skipped.
 *
 * Baseline: backend/scripts/unknown_props_baseline.txt, per file, may SHRINK and
 * never grow. It landed EMPTY -- the class had zero live instances when the gate
 * was written -- so the gate's whole job is to refuse the eighth.
 *
 * Usage: check_unknown_props.cjs --root <ABSOLUTE tree> [files...]
 * --root must be absolute: a gate that derives its target from its own __file__
 * checks the tree the SCRIPT sits in, not the one you are committing (KL-704).
 */
const fs = require('fs');
const path = require('path');

const args = process.argv.slice(2);
const rootIdx = args.indexOf('--root');
if (rootIdx < 0 || !args[rootIdx + 1]) { console.error('check_unknown_props: --root <abs path> is required'); process.exit(2); }
const ROOT = args[rootIdx + 1];
if (!path.isAbsolute(ROOT)) { console.error(`check_unknown_props: --root must be ABSOLUTE, got '${ROOT}' (KL-704)`); process.exit(2); }
const named = args.filter((a, i) => i !== rootIdx && i !== rootIdx + 1 && !a.startsWith('--'));

const SRC = path.join(ROOT, 'frontend', 'src');
if (!fs.existsSync(SRC)) { console.log('check_unknown_props: no frontend/src in this tree -- nothing checked'); process.exit(0); }

let espree;
try { espree = require(path.join(ROOT, 'frontend', 'node_modules', 'espree')); }
catch { console.log('check_unknown_props: espree not installed -- skipped'); process.exit(0); }

const BASELINE = path.join(ROOT, 'backend', 'scripts', 'unknown_props_baseline.txt');
const baseline = new Map();
if (fs.existsSync(BASELINE)) {
  for (const line of fs.readFileSync(BASELINE, 'utf8').split('\n')) {
    const t = line.trim();
    if (!t || t.startsWith('#')) continue;
    const m = t.match(/^(\S+)\s+(\d+)$/);
    if (m) baseline.set(m[1], Number(m[2]));
  }
}

const files = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.(jsx|js)$/.test(e.name)) files.push(p);
  }
})(SRC);

const parse = (src) => espree.parse(src, { ecmaVersion: 2022, sourceType: 'module', ecmaFeatures: { jsx: true }, loc: true });
const walkAst = (n, fn) => {
  if (!n || typeof n !== 'object') return;
  fn(n);
  for (const k of Object.keys(n)) {
    const v = n[k];
    if (Array.isArray(v)) v.forEach(c => walkAst(c, fn));
    else if (v && typeof v.type === 'string') walkAst(v, fn);
  }
};

const trees = new Map();
const defs = new Map();        // `${file}::${name}` -> {props, rest, bareProps, file}
const defaultOf = new Map();   // file -> name bound by `import X from`
const unparsed = [];

for (const f of files) {
  try { const src = fs.readFileSync(f, 'utf8'); trees.set(f, { src, ast: parse(src) }); }
  catch (e) { unparsed.push(path.relative(ROOT, f)); }
}

const recFor = (fn, f) => {
  const rec = { props: new Set(), rest: false, bareProps: false, file: f };
  const p0 = fn.params[0];
  if (!p0) return rec;
  if (p0.type === 'ObjectPattern') {
    for (const pr of p0.properties) {
      if (pr.type === 'RestElement') rec.rest = true;
      else if (pr.key) rec.props.add(pr.key.name || pr.key.value);
    }
  } else rec.bareProps = true;
  return rec;
};

for (const [f, { ast }] of trees) {
  walkAst(ast, n => {
    if (!/^(FunctionDeclaration|FunctionExpression|ArrowFunctionExpression)$/.test(n.type)) return;
    const name = n.id && n.id.name;
    if (!name || !/^[A-Z]/.test(name)) return;
    defs.set(f + '::' + name, recFor(n, f));
  });
  walkAst(ast, n => {
    if (n.type !== 'VariableDeclarator' || !n.id || !n.id.name || !/^[A-Z]/.test(n.id.name)) return;
    let init = n.init;
    if (!init) return;
    if (init.type === 'CallExpression' && init.arguments.length) init = init.arguments[0];
    if (!init || !/Function|Arrow/.test(init.type)) return;
    if (init.params.length === 0) return;   // lazy loader, not a definition (see header)
    const key = f + '::' + n.id.name;
    if (!defs.has(key)) defs.set(key, recFor(init, f));
  });
  walkAst(ast, n => {
    if (n.type !== 'ExportDefaultDeclaration') return;
    const d = n.declaration;
    if (!d) return;
    if (d.id && d.id.name) defaultOf.set(f, d.id.name);
    else if (d.type === 'Identifier') defaultOf.set(f, d.name);
    else if (/Function|Arrow/.test(d.type)) defaultOf.set(f, (d.id && d.id.name) || path.basename(f).replace(/\.(jsx|js)$/, ''));
    else if (d.type === 'CallExpression') {
      const a0 = d.arguments && d.arguments[0];
      defaultOf.set(f, (a0 && a0.id && a0.id.name) || path.basename(f).replace(/\.(jsx|js)$/, ''));
    }
  });
}
// `props.x` in a file widens every component defined there
for (const [f, { ast }] of trees) {
  walkAst(ast, n => {
    if (n.type === 'MemberExpression' && n.object && n.object.name === 'props' && n.property && n.property.name)
      for (const [, rec] of defs) if (rec.file === f) rec.props.add(n.property.name);
  });
}

const SKIP_ATTR = new Set(['key', 'ref', 'children']);
const stat = { judged: 0, elements: 0, unresolvable: 0, rest: 0, bare: 0, spread: 0 };
const hits = [];
const scope = named.length
  ? files.filter(f => named.some(n => path.resolve(n) === f))
  : files;

for (const f of scope) {
  const t = trees.get(f);
  if (!t) continue;
  const { src, ast } = t;
  const resolve = (from) => {
    const base = path.resolve(path.dirname(f), from);
    for (const c of [base, base + '.jsx', base + '.js', path.join(base, 'index.jsx'), path.join(base, 'index.js')])
      if (trees.has(c)) return c;
    return null;
  };
  const localNames = new Map();
  walkAst(ast, n => {
    if (n.type !== 'ImportDeclaration') return;
    if (!n.source.value.startsWith('.')) return;
    const target = resolve(n.source.value);
    if (!target) return;
    for (const sp of n.specifiers)
      localNames.set(sp.local.name, { file: target, imported: sp.type === 'ImportDefaultSpecifier' ? null : (sp.imported && sp.imported.name) });
  });
  const lines = src.split('\n');
  walkAst(ast, n => {
    if (n.type !== 'JSXOpeningElement' || n.name.type !== 'JSXIdentifier') return;
    const tag = n.name.name;
    if (!/^[A-Z]/.test(tag)) return;
    stat.elements++;
    let def = null;
    if (localNames.has(tag)) {
      const { file: tf, imported } = localNames.get(tag);
      const wanted = imported || defaultOf.get(tf);
      if (wanted) def = defs.get(tf + '::' + wanted);
    } else def = defs.get(f + '::' + tag);
    if (!def) { stat.unresolvable++; return; }
    if (def.rest) { stat.rest++; return; }
    if (def.bareProps) { stat.bare++; return; }
    if (n.attributes.some(a => a.type === 'JSXSpreadAttribute')) { stat.spread++; return; }
    stat.judged++;
    for (const a of n.attributes) {
      if (a.type !== 'JSXAttribute') continue;
      const pn = a.name.name;
      if (SKIP_ATTR.has(pn)) continue;
      const ln = a.loc.start.line;
      // one escape hatch, and it must carry a reason on the same or previous line
      const ctx = (lines[ln - 1] || '') + ' ' + (lines[ln - 2] || '');
      if (/unknown-prop-ok:/.test(ctx)) continue;
      if (!def.props.has(pn)) hits.push({ file: path.relative(ROOT, f), line: ln, tag, prop: pn });
    }
  });
}

const byFile = {};
hits.forEach(h => { byFile[h.file] = (byFile[h.file] || []).concat(h); });
let failed = false;
for (const [file, list] of Object.entries(byFile)) {
  const allowed = baseline.get(file) ?? 0;
  if (list.length > allowed) {
    failed = true;
    console.log(`check_unknown_props: ${file} -- ${list.length} prop(s) nothing receives (baseline ${allowed})`);
    for (const h of list) console.log(`    ${file}:${h.line}  <${h.tag} ${h.prop}={...}> -- ${h.tag} does not accept '${h.prop}'`);
  }
}
if (failed) {
  console.log('');
  console.log('  React DROPS an unknown prop silently, so the control you meant to');
  console.log('  configure is simply absent -- no error, no warning, nothing in the');
  console.log('  build. That is how a widget shipped a Refresh button that was never');
  console.log('  in the DOM (T1537). Fix the CALL SITE, or add the prop to the');
  console.log('  component that should have accepted it. If the prop is genuinely');
  console.log('  meant for something this gate cannot see, put `unknown-prop-ok: <why>`');
  console.log('  in a comment on that line. Do not raise the baseline by hand.');
  process.exit(1);
}
const shrunk = [...baseline.entries()].filter(([f, n]) => n > (byFile[f] || []).length);
if (shrunk.length) console.log(`check_unknown_props: ${shrunk.length} baseline entry(ies) now too generous -- lower them`);
console.log(`check_unknown_props: OK (${stat.judged} of ${stat.elements} component element(s) judged; skipped ${stat.unresolvable} unresolvable, ${stat.rest} rest-param, ${stat.bare} bare-props, ${stat.spread} spread${unparsed.length ? `; ${unparsed.length} file(s) did not parse` : ''})`);
process.exit(0);
