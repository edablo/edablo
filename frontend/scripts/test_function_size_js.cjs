#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_function_size_js.cjs
 * T1574: the JS/JSX half of check_function_size, tested where its parser lives.
 * Run: node frontend/scripts/test_function_size_js.cjs
 *
 * WHY A .cjs GUARD FOR A PYTHON GATE. The gate reads JS through espree, which
 * `npm ci` installs into frontend/node_modules. When ci.yml became two parallel
 * jobs (T1615), the gate's own test -- a .py file -- began running in the
 * BACKEND job, where node_modules does not exist. Run 2592ace1 went red with
 * `REFUSED -- the JS/JSX reader failed: Cannot find module 'espree'`.
 *
 * The gate was RIGHT to refuse: a parser it cannot load has not found zero long
 * functions. So the answer is neither to soften the gate nor to skip these
 * assertions where node is absent -- a skip that reads as a pass is the exact
 * shape this ticket keeps deleting. Instead each half is tested where its
 * toolchain lives: python forms in backend/scripts/test_function_size_gate.py,
 * JS forms here.
 *
 * Every FORM the gate's docstring promises for JS is planted: function
 * declaration, arrow assigned to a const, class method, JSX component. Each at
 * 301 lines -- one over the floor, the size a real function reaches. A sample
 * far above the threshold goes red even when the gate measures something other
 * than what you think (KL-767).
 */
const { execFileSync, spawnSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const GATE = path.join(ROOT, 'backend', 'scripts', 'check_function_size.py');
const SPANS = path.join(ROOT, 'frontend', 'scripts', 'lib', 'functionSpans.cjs');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

const body = (n) => Array.from({ length: n }, (_, i) => `  total += row[${i}];\n`).join('');
const FORMS = {
  'function declaration': `export function plain(row) {\n  let total = 0;\n${body(297)}  return total;\n}\n`,
  'arrow const': `export const arrowed = (row) => {\n  let total = 0;\n${body(297)}  return total;\n};\n`,
  'class method': `export class Holder {\n  method(row) {\n    let total = 0;\n${Array.from({ length: 297 }, (_, i) => `    total += row[${i}];\n`).join('')}    return total;\n  }\n}\n`,
  'JSX component': `export default function Panel({ rows }) {\n  let total = 0;\n${body(297)}  return <div>{total}</div>;\n}\n`,
};

function makeRoot(files) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'fnsize-'));
  for (const [rel, text] of Object.entries(files)) {
    const p = path.join(tmp, rel);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, text);
  }
  const lib = path.join(tmp, 'frontend', 'scripts', 'lib');
  fs.mkdirSync(lib, { recursive: true });
  // A symlink, so node resolves it to its real path and finds the repo's
  // espree; a copy here would be a second version to keep in step.
  fs.symlinkSync(SPANS, path.join(lib, 'functionSpans.cjs'));
  fs.mkdirSync(path.join(tmp, 'frontend', 'src'), { recursive: true });
  return tmp;
}
const run = (root, ...args) => {
  const r = spawnSync('python3', [GATE, '--root', root, ...args], { encoding: 'utf8' });
  return { rc: r.status, out: (r.stdout || '') + (r.stderr || '') };
};

// -- every JS form the docstring promises ----------------------------------
{
  const files = {};
  Object.values(FORMS).forEach((src, i) => { files[`frontend/src/form_${i}.jsx`] = src; });
  const root = makeRoot(files);
  Object.keys(FORMS).forEach((form, i) => {
    const { rc, out } = run(root, `frontend/src/form_${i}.jsx`);
    ok(`js form seen: ${form}`, rc === 1 && out.includes('301 lines'), `${rc} ${out.slice(0, 200)}`);
  });
  // CONTROL: one line shorter must PASS, or the assertions above only prove
  // that something is being rejected, not that the threshold is where we think.
  fs.writeFileSync(path.join(root, 'frontend', 'src', 'form_0.jsx'),
    `export function plain(row) {\n  let total = 0;\n${body(296)}  return total;\n}\n`);
  const c = run(root, 'frontend/src/form_0.jsx');
  ok('CONTROL: 300 lines passes, so the verdict tracks the number', c.rc === 0, `${c.rc} ${c.out.slice(0, 200)}`);
  fs.rmSync(root, { recursive: true, force: true });
}

// -- refusals: "I could not read it" must not look like "it is clean" -------
{
  const root = makeRoot({ 'frontend/src/broken.jsx': 'export default function ({ {\n' });
  const { rc, out } = run(root, 'frontend/src/broken.jsx');
  ok('a js file that does not parse is a REFUSAL (exit 2), not a clean file',
     rc === 2 && out.includes('REFUSED'), `${rc} ${out.slice(0, 200)}`);
  fs.rmSync(root, { recursive: true, force: true });
}

// -- the reader itself ------------------------------------------------------
{
  const { spans } = require('./lib/functionSpans.cjs');
  const s = spans('class C { m(){ const inner = function(){}; } }\nasync function d(){}\nconst e = async () => {};\nexport default function F(){ return <div/>; }');
  const names = s.map((x) => x.name).join(' ');
  ok('the reader names a method by its class, so two `render`s cannot share an entry',
     names.includes('C.m'), names);
  ok('...and a nested function by its parent', names.includes('C.m.inner'), names);
  ok('...and it sees async, arrow and JSX forms', /\bd\b/.test(names) && /\be\b/.test(names) && /\bF\b/.test(names), names);
}

// -- the two halves must stay apart -----------------------------------------
// If the JS fixtures ever migrate back into the .py guard, that guard goes red
// again in the backend job -- and the red would arrive in somebody else's push,
// far from whoever moved them.
{
  const py = fs.readFileSync(path.join(ROOT, 'backend', 'scripts', 'test_function_size_gate.py'), 'utf8');
  ok('the python guard plants no JSX fixtures (it runs where espree is absent)',
     !py.includes('.jsx'), 'a .jsx fixture is back in the backend guard');
  ok('...and it says where its other half went',
     py.includes('test_function_size_js.cjs'));
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
