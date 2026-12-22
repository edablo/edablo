#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_src_module.cjs (T1655) -- the loader's own gate.
 *
 * src_module.cjs exists because 37 harnesses find their symbol with a TEXT
 * ANCHOR (`export const X`, a named comment block) and lose it the moment the
 * module is split -- the split that the size ratchets themselves force. Measured
 * 2026-09-12: 37 of 37 break when a module becomes `export * from './impl'`,
 * and six of the first seven failures say "not found", not "SyntaxError".
 *
 * So this file checks the loader against the shapes a seam actually produces,
 * and one thing more: THAT AN ABSENT SYMBOL IS ABSENT, never present-and-
 * undefined. A caller asking `'X' in exports` must get a truthful answer,
 * because the whole class being repaired here is an absence that reports as
 * something else.
 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { loadModule, requireExport } = require('./src_module.cjs');

let pass = 0, fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass++; console.log('  ok   ' + what); }
  else { fail++; console.log('  FAIL ' + what + (detail === undefined ? '' : '  <- ' + detail)); }
};

// Written into a real temp dir, because resolution of './impl' is part of what
// is under test and a string-only fixture would not exercise it. The pid is in
// the name so two runs at once cannot delete each other's fixture.
const DIR = fs.mkdtempSync(path.join(os.tmpdir(), 't1655-' + process.pid + '-'));
const w = (name, body) => { const p = path.join(DIR, name); fs.writeFileSync(p, body); return p; };

try {
  {
    w('impl.js', 'export const A = 1;\nexport function B() { return 2; }\n');
    const f = w('barrel.js', "export * from './impl';\n");
    const ex = loadModule(f);
    ok('`export * from` is followed, not cut out', ex.A === 1 && typeof ex.B === 'function', JSON.stringify(Object.keys(ex)));
  }
  {
    w('named.js', 'export const C = 3;\nexport const D = 4;\n');
    const f = w('picky.js', "export { C, D as E } from './named';\n");
    const ex = loadModule(f);
    ok('a named re-export renames as written', ex.C === 3 && ex.E === 4 && !('D' in ex), JSON.stringify(Object.keys(ex)));
  }
  {
    // The shape that made the whole population visible: the declaration stops
    // looking like `export const X`, and every anchor aimed at it misses.
    const f = w('brace.js', 'const F = 5;\nconst G = 6;\nexport { F, G as H };\n');
    const ex = loadModule(f);
    ok('a bare `export { X }` still yields the binding', ex.F === 5 && ex.H === 6, JSON.stringify(Object.keys(ex)));
  }
  {
    const f = w('imports.js',
      "import chain from 'nowhere';\nimport { other } from 'nowhere-else';\n"
      + 'const I = chain.use(1).init(2);\nother();\nexport const J = 7;\n');
    const ex = loadModule(f);
    ok('a top-level call on an imported symbol does not lose the exports', ex.J === 7,
       ex.__error || JSON.stringify(Object.keys(ex)));
  }
  {
    // THE PROBE THAT CATCHES A PLAUSIBLE LIE, contributed by another session after
    // it measured exactly this against an earlier build of this loader. A stubbed
    // import passes `typeof twice === 'function'` and even survives being called;
    // what comes back is a Proxy, so `String(x)` yields garbage or throws, Map
    // keys stop matching, and a harness can go GREEN while testing nonsense. No
    // error anywhere. So the assertion is not "did it load" but "is the value a
    // PRIMITIVE" -- an object where a number belongs is the tell.
    w('dep.js', 'export function twice(n) { return n * 2; }\n');
    const f = w('usesdep.js',
      "import { twice } from './dep';\n"
      + "const tag = (x) => 'k:' + String(x);\n"
      + 'export function run(n) { return tag(twice(n)); }\n');
    const ex = loadModule(f);
    let got;
    try { got = ex.run(3); } catch (e) { got = 'THREW: ' + e.message; }
    ok('a RELATIVE import is followed, so a call returns a primitive and not a stub',
       got === 'k:6' && got !== Object(got), got);
  }
  {
    // The other half of the same rule: a BARE specifier has no file to follow, so
    // it must still be stubbed rather than exploding the whole module.
    const f = w('bare.js', "import React from 'react';\nexport const N = React ? 10 : 0;\n");
    const ex = loadModule(f);
    ok('a BARE specifier is still stubbed, so the module still loads', ex.N === 10, ex.__error);
  }
  {
    const f = w('absent.js', 'export const K = 8;\n');
    const ex = loadModule(f);
    ok('a symbol that is not exported is ABSENT, not present-and-undefined',
       !('L' in ex) && 'K' in ex, JSON.stringify(Object.keys(ex)));
    let msg = '';
    try { requireExport(f, 'L'); } catch (e) { msg = e.message; }
    ok('...and requireExport names the miss AND what it did find',
       /does not export L/.test(msg) && /K/.test(msg), msg || '(it did not throw)');
  }
  {
    // A real .jsx module from the tree: the transform path is the one that two
    // of the three modules (c) could not reach depended on.
    const real = path.resolve(__dirname, '..', 'src', 'components', 'WidgetStates.jsx');
    if (fs.existsSync(real)) {
      const ex = loadModule(real);
      ok('a .jsx module is transformed rather than given up on',
         typeof ex.ViewState === 'function', ex.__error || JSON.stringify(Object.keys(ex)));
    } else {
      console.log('  skip a .jsx module is transformed -- WidgetStates.jsx is gone; this check moved');
    }
  }
  {
    // Injection exists so a harness can keep its OWN fake -- a clipboard it reads
    // back, a frozen clock. If the loader stubbed an injected name anyway, every
    // assertion built on that fake would pass while measuring nothing, which is
    // the failure this whole module is against. So: the injected value must
    // arrive, and it must not be replaced by a stub.
    const f = w('injected.js',
      "import { readJSON, writeJSON } from '../../utils/storage';\n"
      + "export function put(v) { writeJSON('k', v); return readJSON('k', null); }\n");
    const store = {};
    const put = requireExport(f, 'put', { inject: {
      readJSON: (k, d) => (k in store ? store[k] : d),
      writeJSON: (k, v) => { store[k] = v; },
    } });
    ok('an injected binding is used, not replaced by a stub', put(41) === 41 && store.k === 41,
       JSON.stringify(store));
  }
  {
    const f = w('cycle.js', "export * from './cycle';\nexport const M = 9;\n");
    const ex = loadModule(f);
    ok('a self-referential re-export terminates', ex.M === 9, ex.__error);
  }
} finally {
  fs.rmSync(DIR, { recursive: true, force: true });
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
