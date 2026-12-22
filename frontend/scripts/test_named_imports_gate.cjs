#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_named_imports_gate.cjs (T1583) -- the gate that says an imported name
 * must exist in the module it comes from actually says it, and does not say it
 * where it must stay quiet.
 *
 * The second half is the half that decides whether a gate survives. A checker
 * that accuses a module it merely failed to understand gets switched off within
 * a week, and then it protects nothing -- so most of what follows is CONTROLs:
 * `export * from 'a-package'`, an extensionless import that resolves to `.jsx`,
 * a directory `index.js`, destructured exports, namespace imports.
 *
 * The real cases are pinned too, from git history rather than from a fixture.
 * A fixture proves the gate catches what its author imagined; a real commit
 * proves it catches what actually happened:
 *
 *     db5d1134 [T1404]  rowBgColor imported from tableHelpers (it is in
 *                       chipColors) -- fixed by 48b010a4
 *     e3c4b0f7 [T1478]  the Timer split, five names that timerModel never had
 *                       -- this one blocked the whole fleet's deploy
 *
 * Those two run only when the shas are reachable, so a shallow clone skips them
 * instead of failing for the wrong reason.
 *
 *     node frontend/scripts/test_named_imports_gate.cjs
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync, spawnSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..', '..');
const GATE = path.join(ROOT, 'frontend', 'scripts', 'check_named_imports.cjs');
const NM = path.join(ROOT, 'frontend', 'node_modules');

let passed = 0, failed = 0;
function ok(label, cond, extra) {
  if (cond) { passed++; console.log('PASS  ' + label); }
  else { failed++; console.log('FAIL  ' + label + (extra ? '\n      => ' + String(extra).split('\n').join('\n      ') : '')); }
}

/** Build a throwaway tree of {relPath: source} under frontend/src and run the gate. */
function runOn(fileMap, args) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'namedimp_'));
  for (const [rel, src] of Object.entries(fileMap)) {
    const p = path.join(dir, 'frontend', 'src', rel);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, src);
  }
  // The gate needs espree, which lives in the real tree's node_modules.
  try { fs.symlinkSync(NM, path.join(dir, 'frontend', 'node_modules')); } catch { /* best effort */ }
  const r = spawnSync(process.execPath, [GATE, '--root', dir, ...(args || [])], { encoding: 'utf8' });
  fs.rmSync(dir, { recursive: true, force: true });
  return { rc: r.status, out: (r.stdout || '') + (r.stderr || '') };
}

// ------------------------------------------------------- it catches the class

let r = runOn({
  'a.js': 'export function present() {}\n',
  'b.js': 'import { present, absent } from "./a";\nexport const use = [present, absent];\n',
});
ok('a name the target does not export FAILS', r.rc === 1, r.out);
ok('...and the message names the symbol and the module', /'absent' is not exported by '\.\/a'/.test(r.out), r.out);
ok('CONTROL: the name that IS exported is not accused', !/'present'/.test(r.out), r.out);

r = runOn({
  'a.js': 'export function present() {}\n',
  'b.js': 'import def from "./a";\nexport const use = def;\n',
});
ok('a default import where there is no default export FAILS', r.rc === 1 && /no default export/.test(r.out), r.out);

r = runOn({ 'b.js': 'import { x } from "./nowhere";\nexport const use = x;\n' });
ok('an unresolvable relative path is LOUD, never silently skipped',
   r.rc === 1 && /unresolved module '\.\/nowhere'/.test(r.out), r.out);

r = runOn({
  'a.js': 'export const one = 1;\n',
  'b.js': 'export { one, two } from "./a";\n',
});
ok('a RE-export of a name the target lacks fails too', r.rc === 1 && /'two' is not exported/.test(r.out), r.out);

// --------------------------------------------------------------- the CONTROLs
// Each of these is a shape a naive checker gets wrong, and every wrong answer
// here is a false accusation -- the thing that gets a gate disabled.

r = runOn({
  'a.jsx': 'export function fromJsx() {}\n',
  'b.js': 'import { fromJsx } from "./a";\nexport const use = fromJsx;\n',
});
ok('CONTROL: an extensionless import resolves to .jsx, not just .js', r.rc === 0, r.out);

r = runOn({
  'dir/index.js': 'export const inIndex = 1;\n',
  'b.js': 'import { inIndex } from "./dir";\nexport const use = inIndex;\n',
});
ok('CONTROL: a directory import resolves to its index.js', r.rc === 0, r.out);

r = runOn({
  'a.js': 'export const { alpha, beta } = window.x;\nexport const [gamma] = window.y;\n',
  'b.js': 'import { alpha, beta, gamma } from "./a";\nexport const use = [alpha, beta, gamma];\n',
});
ok('CONTROL: destructured exports count as exports', r.rc === 0, r.out);

r = runOn({
  'a.js': 'export * from "some-package";\nexport const own = 1;\n',
  'b.js': 'import { own, couldBeFromThePackage } from "./a";\nexport const use = [own, couldBeFromThePackage];\n',
});
ok('CONTROL: a module re-exporting a PACKAGE is opaque -- no guessing, no accusation',
   r.rc === 0, r.out);

r = runOn({
  'a.js': 'export const one = 1;\n',
  'b.js': 'export * from "./a";\n',
  'c.js': 'import { one } from "./b";\nexport const use = one;\n',
});
ok('CONTROL: `export * from` is followed transitively', r.rc === 0, r.out);

r = runOn({
  'a.js': 'export const one = 1;\n',
  'b.js': 'import * as everything from "./a";\nexport const use = everything;\n',
});
ok('CONTROL: a namespace import has no name list and is not accused', r.rc === 0, r.out);

r = runOn({
  'b.js': 'import "./styles.css";\nimport data from "./thing.json";\nimport W from "./w?worker";\nexport const use = [data, W];\n',
});
ok('CONTROL: css / json / ?worker imports are not modules with exports', r.rc === 0, r.out);

r = runOn({
  'b.js': 'import React from "react";\nimport { Check } from "lucide-react";\nexport const use = [React, Check];\n',
});
ok('CONTROL: bare package imports are out of scope (no node_modules read)', r.rc === 0, r.out);

// A narrow call must not turn someone else's breakage into silence -- that is
// KL-729's shape, and it is how a gate reports green for the wrong reason.
r = runOn({
  'a.js': 'export const one = 1;\n',
  'broken.js': 'import { missing } from "./a";\nexport const use = missing;\n',
  'mine.js': 'export const mine = 1;\n',
}, ['frontend/src/mine.js']);
ok('a narrow call does not BLOCK on a file it was not asked about', r.rc === 0, r.out);
ok('...but still PRINTS it -- silence here would be the KL-729 shape',
   /elsewhere in the tree/.test(r.out) && /'missing' is not exported/.test(r.out), r.out);

// ------------------------------------------------- the two real breakages

function gitTree(sha) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'namedimp_git_'));
  try {
    const tar = execFileSync('git', ['-C', ROOT, 'archive', sha, 'frontend/src'],
      { maxBuffer: 1 << 28, encoding: 'buffer' });
    execFileSync('tar', ['-x', '-C', dir], { input: tar });
  } catch { fs.rmSync(dir, { recursive: true, force: true }); return null; }
  try { fs.symlinkSync(NM, path.join(dir, 'frontend', 'node_modules')); } catch { /* best effort */ }
  return dir;
}

for (const [sha, want, label] of [
  ['db5d1134', 1, 'db5d1134 [T1404] rowBgColor imported from the wrong module'],
  ['48b010a4', 0, '48b010a4 -- its fix'],
  ['e3c4b0f7', 1, 'e3c4b0f7 [T1478] the Timer split that blocked the fleet'],
]) {
  const dir = gitTree(sha);
  if (!dir) { console.log('SKIP  ' + label + ' (sha not reachable -- shallow clone?)'); continue; }
  const res = spawnSync(process.execPath, [GATE, '--root', dir], { encoding: 'utf8' });
  fs.rmSync(dir, { recursive: true, force: true });
  ok((want ? 'RED on the real commit: ' : 'GREEN on the real commit: ') + label,
     res.status === want, (res.stdout || '') + (res.stderr || ''));
}

console.log('\n' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
