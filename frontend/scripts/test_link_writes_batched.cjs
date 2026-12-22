#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_link_writes_batched.cjs (T654) — link edits from UI surfaces go through
// the delta batch endpoint, never one request per click.
//
// The stampede this guards against has now been fixed twice: T307 in the grid
// cell, T654 in the record-detail widget. Both times the shape was the same --
// LinkedRecordPicker calls onSave once PER CLICK, so a surface that forwards
// each call straight to /links/<field>/<row> turns a burst of clicks into a
// burst of round-trips and drains the PG pool. batchBrLinks takes add/remove
// deltas, so a burst collapses into one request.
//
// Rule enforced here: no component/hook/widget calls addBrLink() or
// removeBrLink() directly. The api layer still exports them (that is where they
// are defined and re-exported); everything above it uses batchBrLinks, on its
// own or through hooks/useLinkBatch.js.
'use strict';
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
// Where the single-shot helpers legitimately appear: their definition. The
// compatibility re-export that used to sit beside it (api/noco.js) went away
// with T892-A, so the allowlist is down to the one real home.
const ALLOWED = new Set(['api/baserow.js']);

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
  const rel = path.relative(SRC, f).split(path.sep).join('/');
  if (ALLOWED.has(rel)) continue;
  const lines = fs.readFileSync(f, 'utf8').split('\n');
  lines.forEach((ln, i) => {
    const code = ln.trim();
    // Prose about the old endpoints is fine; a call is not.
    if (code.startsWith('//') || code.startsWith('*') || code.startsWith('/*')) return;
    if (/\b(addBrLink|removeBrLink)\s*\(/.test(code)) {
      console.error(`FAIL ${rel}:${i + 1} — single-shot link write (use batchBrLinks / useLinkBatch): ${code.slice(0, 120)}`);
      failures++;
    }
  });
}

if (failures) {
  console.error(`test_link_writes_batched: ${failures} single-shot link write(s) outside the api layer.`);
  process.exit(1);
}
console.log(`test_link_writes_batched: OK (${files.length} files, link writes are batched)`);
