// SPDX-License-Identifier: AGPL-3.0-or-later
// [T1288] The occt worker's CSP exemption is addressed by CHUNK NAME, and nothing
// in the build enforces that name -- it is whatever Vite derives from the source
// filename. So this test pins the two ends together.
//
// Why it exists: occt-import-js is an Embind build, and Embind assembles every
// C++ binding at runtime with `new Function(args, body)`. That is a real string
// eval, so the worker cannot run under `script-src 'self'`. Rather than hand the
// whole app 'unsafe-eval', infra/caddy/Caddyfile in the operations repository serves THAT ONE SCRIPT with its
// own looser policy -- legal because a dedicated worker's CSP comes from the
// response headers of its own script, not from the document that spawned it.
//
// The failure this guards against is silent in every way that matters: rename
// occtWorker.js and the config still validates, Caddy still reloads clean, the
// header is simply never applied, and STEP previews die with the exact
// CompileError the exemption was added to fix. Nothing goes red -- which is why
// the check has to live here.
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(root, p), 'utf8');

let failures = 0;
const check = (label, cond, detail) => {
  if (cond) { console.log(`  ok   ${label}`); return; }
  failures++;
  console.log(`  FAIL ${label}${detail ? `\n       ${detail}` : ''}`);
};

console.log('test_occt_worker_csp:');

// T1876: the Caddyfile mirror lives in the operations repository (cloned in the home directory on both
// machines). CI has no clone: loud SKIP there; it runs in edablo-build-ok on the machines and
// in the operations repository pre-commit (OPS_REPO_DIR = the staged tree).
const srv = process.env.OPS_REPO_DIR || path.join(require('os').homedir(), 'the operations repository');
const caddyPath = path.join(srv, 'infra', 'caddy', 'Caddyfile');
if (!fs.existsSync(caddyPath)) {
  console.log(`test_occt_worker_csp: SKIP -- no ${caddyPath} (the operations repository not cloned)`);
  process.exit(0);
}
const caddy = fs.readFileSync(caddyPath, 'utf8');

// 1. The exemption is present at all, and grants exactly what Embind needs.
const line = caddy.split('\n').find((l) => l.includes('header /panel/assets/') && l.includes('occtWorker'));
check('caddy carries a path-scoped header for the occt worker', !!line);

if (line) {
  check("the worker policy grants 'unsafe-eval'", /'unsafe-eval'/.test(line),
    'Embind needs a real string eval; wasm-unsafe-eval alone is not enough.');
  check('the worker policy is not the document policy', !/frame-ancestors/.test(line),
    'It should be a trimmed policy for a worker, not a copy of the page one.');

  // 2. The glob still matches the chunk Vite will emit for the worker source.
  const glob = (line.match(/\/panel\/assets\/(\S+?\.js)/) || [])[1];
  const stem = glob ? glob.replace(/-\*\.js$/, '') : null;
  check('the matcher is a hashed-chunk glob', !!stem && glob.endsWith('-*.js'),
    `got ${glob} -- Vite emits <name>-<hash>.js, so the glob must be <name>-*.js`);

  const src = 'frontend/src/widgets/CadViewer/occtWorker.js';
  const exists = fs.existsSync(path.join(root, src));
  check(`${src} exists`, exists);
  check('matcher name matches the worker source filename', stem === 'occtWorker',
    `caddy matches "${stem}-*.js" but the source file is occtWorker.js -- rename one and the CSP exemption stops applying.`);

  // 3. The chunk is only named after the source because of the ?worker import.
  //    Inline it (?worker&inline) or bundle it differently and the name is gone.
  check('StepView imports the worker with Vite\'s ?worker suffix',
    /from\s+'\.\/occtWorker\.js\?worker'/.test(read('frontend/src/widgets/CadViewer/StepView.jsx')),
    'Without ?worker there is no dedicated chunk to address, and no separate CSP.');
}

// 4. The general policy must NOT also match that path -- a matcher-less `header`
//    beats a path-matched one in Caddy regardless of the order they are written,
//    so the two have to be mutually exclusive or the exemption is dead on arrival.
check('the general CSP is excluded from the worker path',
  /@not_occt\s+not\s+path\s+\/panel\/assets\/occtWorker-\*\.js/.test(caddy) &&
  /header\s+@not_occt/.test(caddy),
  'Expected an @not_occt matcher gating the general header; without it Caddy overwrites the worker policy.');

if (failures) { console.log(`test_occt_worker_csp: ${failures} failure(s)`); process.exit(1); }
console.log('test_occt_worker_csp: OK');
