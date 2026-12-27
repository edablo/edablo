#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/check_view_scope.cjs -- T1436: a view renderer that fetches
 * rows must ACCEPT the host record's row scope.
 *
 * WHY THIS EXISTS. `scopeRowIds` is how a linked record widget says "these rows,
 * not the whole table". LinkedViewWidget passes it, ViewRouter forwards it in
 * ...rendererProps -- and a renderer that simply has no such parameter drops it
 * in SILENCE. Nothing throws, no gate reddens; the widget just shows the whole
 * table inside a record. A missing argument is not an error, it is different
 * data, which is why four view types (tree, scheduler, matrix, route) shipped
 * that way and an audit had to find it by reading.
 *
 * The contract used to live in a three-line idiom PASTED into eight renderers.
 * Copied contracts are forgotten invisibly -- so this checks the one thing that
 * cannot be forgotten quietly: the parameter is in the signature.
 *
 * Usage: check_view_scope.cjs [--root <abs path>] [--self-test]
 * --root defaults to this checkout; --self-test proves the checker can go RED.
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

// A view that legitimately takes no row scope, and why. Not printing a list of
// rows is a fine answer; nobody having decided is not.
const EXCUSED = {
  record_detail: 'renders ONE record, not a list -- there is no row set to scope',
};

function parseRoot(root) {
  const src = fs.readFileSync(path.join(root, 'frontend/src/widgets/viewRenderers.js'), 'utf8');
  const block = (src.split('export const VIEW_RENDERERS = {')[1] || '').split('\n};')[0];
  if (!block) throw new Error('VIEW_RENDERERS not found in viewRenderers.js -- the registry moved');
  const keys = [...block.matchAll(/^\s*([a-z_]+):/gm)].map((m) => m[1]);
  if (!keys.length) throw new Error('VIEW_RENDERERS parsed to ZERO view types -- refusing to report OK');
  const imports = Object.fromEntries([...src.matchAll(/import\s+(\w+)\s+from\s+'\.\/([\w/]+)'/g)].map((m) => [m[1], m[2]]));
  const lazy = Object.fromEntries([...block.matchAll(/^\s*([a-z_]+):\s*(?:lazyWithReload|lazyPart)\(\(\) => import\('\.\/([\w/]+)'\)/gm)].map((m) => [m[1], m[2]]));
  const direct = Object.fromEntries([...block.matchAll(/^\s*([a-z_]+):\s*(\w+),/gm)].map((m) => [m[1], m[2]]));
  return keys.map((k) => {
    const mod = lazy[k] || imports[direct[k]] || null;
    const cands = mod ? [`frontend/src/widgets/${mod}/index.jsx`, `frontend/src/widgets/${mod}.jsx`] : [];
    const rel = cands.find((c) => fs.existsSync(path.join(root, c)));
    return { type: k, rel };
  });
}

function run(root) {
  const problems = [];
  const views = parseRoot(root);
  for (const v of views) {
    if (!v.rel) { problems.push(`view type '${v.type}': renderer module could not be resolved from viewRenderers.js`); continue; }
    const sig = (fs.readFileSync(path.join(root, v.rel), 'utf8').match(/export default function \w+\(\{[^)]*\}\)/) || [''])[0];
    if (!sig) { problems.push(`view type '${v.type}': no default-exported component signature found in ${v.rel}`); continue; }
    if (sig.includes('scopeRowIds')) continue;
    if (EXCUSED[v.type]) continue;
    problems.push(`view type '${v.type}' (${v.rel}) does not accept scopeRowIds -- inside a linked record `
      + 'widget it will fetch the WHOLE table and say nothing');
  }
  for (const t of Object.keys(EXCUSED)) {
    const v = views.find((x) => x.type === t);
    if (!v) problems.push(`EXCUSED names view type '${t}', which no longer exists -- drop the exception`);
    else if (v.rel && (fs.readFileSync(path.join(root, v.rel), 'utf8').match(/export default function \w+\(\{[^)]*\}\)/) || [''])[0].includes('scopeRowIds')) {
      problems.push(`EXCUSED names '${t}', but it DOES accept scopeRowIds now -- an unneeded exception would `
        + 'excuse it again if the parameter were ever removed');
    }
  }
  return { problems, count: views.length };
}

const args = process.argv.slice(2);
const rootArg = (args.find((a) => a.startsWith('--root=')) || '').slice(7)
  || (args.includes('--root') ? args[args.indexOf('--root') + 1] : '')
  || path.join(__dirname, '..', '..');

if (args.includes('--self-test')) {
  // The control this checker must pass before anyone trusts it: strip the
  // parameter from one renderer in a COPY and demand a red. A checker nobody
  // forced to fail is not evidence (KL-704).
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 't1436-'));
  for (const rel of ['frontend/src/widgets/viewRenderers.js', 'frontend/src/widgets/Scheduler/index.jsx']) {
    fs.mkdirSync(path.join(tmp, path.dirname(rel)), { recursive: true });
    fs.copyFileSync(path.join(rootArg, rel), path.join(tmp, rel));
  }
  // every other renderer resolves to nothing in the copy, so only Scheduler is judged
  const before = run(tmp);
  const p = path.join(tmp, 'frontend/src/widgets/Scheduler/index.jsx');
  fs.writeFileSync(p, fs.readFileSync(p, 'utf8').replace(', scopeRowIds = null }', ' }'));
  const after = run(tmp);
  const strippedNamed = after.problems.some((x) => x.includes("'scheduler'") && x.includes('scopeRowIds'));
  fs.rmSync(tmp, { recursive: true, force: true });
  const unresolvedBefore = before.problems.filter((x) => x.includes('could not be resolved')).length;
  console.log(`check_view_scope --self-test: stripping the parameter is ${strippedNamed ? 'CAUGHT' : 'MISSED'}`
    + ` (${unresolvedBefore} unresolved modules in the partial copy, as expected)`);
  process.exit(strippedNamed ? 0 : 1);
}

let res;
try { res = run(rootArg); }
catch (e) { console.log('check_view_scope: ' + e.message); process.exit(2); }
if (res.problems.length) {
  console.log(`check_view_scope: ${res.problems.length} problem(s) across ${res.count} view type(s)`);
  for (const p of res.problems) console.log('  - ' + p);
  console.log('\nAdd `scopeRowIds` to the component signature and pass it to its row fetch');
  console.log('(useSchemaThenRows takes it directly), or add the type to EXCUSED with the reason.');
  process.exit(1);
}
console.log(`check_view_scope: OK (${res.count} view type(s) accept the host row scope, `
  + `${Object.keys(EXCUSED).length} documented exception(s)) in ${rootArg}`);
