#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_stable_table_refs.cjs — regression guard for the 2026-07-03 main-thread
// livelock: inline `?? []` fed into useReactTable creates a fresh array EVERY render
// (see TableGrid.jsx EMPTY_COLS note). An unstable `columns`/`data` reference
// makes TanStack enqueue internal state resets during render -> re-render ->
// fresh [] -> livelock (permanent freeze when the user interacts mid-load).
// Rule enforced here: within every file that calls useReactTable(, no line may
// feed it an inline `?? []` for data:/columns:, and the identifier assigned to
// columns/data must not itself be declared as `<x> ?? []` on a plain const.
'use strict';
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const files = [];
(function walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === 'node_modules') continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.jsx?$/.test(e.name)) files.push(p);
  }
})(SRC);

let failures = 0;
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  if (!src.includes('useReactTable(')) continue;
  const lines = src.split('\n');
  lines.forEach((ln, i) => {
    // 1) inline unstable fallback directly in table options — catches chains too
    //    (data: a ?? b ?? [] slipped through round 1; any `?? []` tail is unstable)
    if (/\b(data|columns)\s*:\s*[A-Za-z_$][\w$.]*(\s*\?\?\s*[A-Za-z_$][\w$.]*)*\s*\?\?\s*\[\]/.test(ln)) {
      console.error(`FAIL ${path.relative(SRC, f)}:${i + 1} — inline \`?? []\` fed to useReactTable (unstable ref = TanStack livelock): ${ln.trim()}`);
      failures++;
    }
    // 2) bare const fallback that typically feeds the table (effectiveCols/rows/data-ish names) — chains included
    if (/const\s+(effectiveCols|effectiveData|rows|cols|tableData|tableCols|filteredData)\s*=\s*[A-Za-z_$][\w$.]*(\s*\?\?\s*[A-Za-z_$][\w$.]*)*\s*\?\?\s*\[\]\s*;/.test(ln)) {
      console.error(`FAIL ${path.relative(SRC, f)}:${i + 1} — unstable \`?? []\` const in a useReactTable file: ${ln.trim()}`);
      failures++;
    }
  });
}

if (failures) {
  console.error(`test_stable_table_refs: ${failures} unstable reference(s).`);
  process.exit(1);
}
console.log('test_stable_table_refs: OK (no inline ?? [] feeding useReactTable)');
