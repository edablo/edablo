#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_import_cycle_gate.cjs (T792) — regression guard for the gate itself
// (check_import_cycles.cjs), which is what stands between us and a third
// occurrence of the T791 white screen.
//
// A gate that silently stops catching things is worse than no gate, so this
// runs it against synthetic fixtures where the right answer is known:
//   1. eager read of a `const` imported from a module in the same cycle -> FAIL
//   2. the same read moved into a function (the T791 fix)               -> pass
//   3. the same shape without a cycle                                   -> pass
//   4. eager read of a hoisted `export default function`                -> pass
//      (initialised at module instantiation, never in the TDZ)
//   5. eager read reached through a namespace import                    -> FAIL
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const GATE = path.join(__dirname, 'check_import_cycles.cjs');

/** Build a throwaway repo-shaped tree and run the gate over it. */
function runCase(name, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 't792-'));
  const src = path.join(root, 'frontend', 'src');
  fs.mkdirSync(src, { recursive: true });
  for (const [rel, body] of Object.entries(files)) {
    const target = path.join(src, rel);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, body);
  }
  const res = spawnSync(process.execPath, [
    GATE, '--root', root, '--all', '--baseline', path.join(root, 'no-baseline.txt'),
  ], { encoding: 'utf8' });
  fs.rmSync(root, { recursive: true, force: true });
  return { name, code: res.status, out: `${res.stdout || ''}${res.stderr || ''}` };
}

const CYCLE_TAIL = "import { LIST } from './a';\nexport function useList() { return LIST.length; }\n";

const cases = [
  {
    name: 'eager read inside a cycle fails',
    expect: 1,
    files: {
      'a.js': "import { useList } from './b';\nimport { SEED } from './b';\nexport const LIST = [1, 2, 3];\nexport const META = SEED.map((s) => s);\nexport const size = () => useList();\n",
      'b.js': "import { LIST } from './a';\nexport const SEED = [1];\nexport function useList() { return LIST.length; }\n",
    },
  },
  {
    name: 'the same read deferred into a function passes',
    expect: 0,
    files: {
      'a.js': "import { useList } from './b';\nimport { SEED } from './b';\nexport const LIST = [1, 2, 3];\nexport function meta() { return SEED.map((s) => s); }\nexport const size = () => useList();\n",
      'b.js': "import { LIST } from './a';\nexport const SEED = [1];\nexport function useList() { return LIST.length; }\n",
    },
  },
  {
    name: 'eager read without a cycle passes',
    expect: 0,
    files: {
      'a.js': "import { SEED } from './b';\nexport const META = SEED.map((s) => s);\n",
      'b.js': "export const SEED = [1];\n",
    },
  },
  {
    name: 'hoisted function export read inside a cycle passes',
    expect: 0,
    files: {
      'a.js': "import Widget from './b';\nexport const LIST = [1];\nexport const REGISTRY = { table: Widget };\n",
      'b.js': `${CYCLE_TAIL}export default function Widget() { return null; }\n`,
    },
  },
  {
    name: 'namespace read inside a cycle fails',
    expect: 1,
    files: {
      'a.js': "import * as b from './b';\nexport const LIST = [1];\nexport const META = b.SEED.map((s) => s);\n",
      'b.js': "import { LIST } from './a';\nexport const SEED = [1];\nexport function useList() { return LIST.length; }\n",
    },
  },
];

let failures = 0;
for (const c of cases) {
  const res = runCase(c.name, c.files);
  if (res.code === c.expect) continue;
  failures++;
  console.error(`FAIL ${c.name} — expected exit ${c.expect}, got ${res.code}`);
  console.error(res.out.split('\n').slice(0, 6).map((l) => `      ${l}`).join('\n'));
}

if (failures) {
  console.error(`test_import_cycle_gate: ${failures} case(s) wrong — the T791 gate is not doing its job.`);
  process.exit(1);
}
console.log(`test_import_cycle_gate: OK (${cases.length} cases)`);
