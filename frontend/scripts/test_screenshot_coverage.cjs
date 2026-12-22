#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2350 -- every widget type, view type, chart variant and settings screen the code
 * ships has a picture in docs/screenshots/, or a written reason why it cannot.
 * The expected list is parsed from the registries (backend/scripts/screenshots/
 * catalog.cjs), so a new type turns this red until it is in the demo-rental seed and
 * capture.cjs has run. Also: no listed file missing, no picture nobody lists, no
 * reason left for a type that is gone or has a picture after all.
 */
const fs = require('fs');
const path = require('path');
const { expectedKeys, IMPOSSIBLE } = require('../../backend/scripts/screenshots/catalog.cjs');

const ROOT = path.resolve(__dirname, '../..');
const DIR = path.join(ROOT, 'docs/screenshots');

function problems(expected, manifest, onDisk, impossible) {
  const out = [];
  const has = (k) => (manifest.keys[k] || []).length > 0;
  for (const k of expected) if (!has(k) && !impossible[k]) out.push(`no picture: ${k}`);
  for (const k of Object.keys(manifest.keys)) if (!expected.includes(k)) out.push(`picture of a type that no longer exists: ${k}`);
  for (const [k, why] of Object.entries(impossible)) {
    if (!expected.includes(k)) out.push(`reason for a type that no longer exists: ${k}`);
    else if (has(k)) out.push(`listed as impossible, yet it has a picture: ${k}`);
    if (String(why).length < 20) out.push(`no real reason given: ${k}`);
  }
  const listed = new Set([...Object.keys(manifest.files), ...Object.values(manifest.keys).flat()]);
  for (const f of listed) if (!onDisk.includes(f)) out.push(`listed, not on disk: ${f}`);
  for (const f of onDisk) if (!listed.has(f)) out.push(`on disk, not listed: ${f}`);
  return out;
}

let failed = 0;
const ok = (what, cond, detail) => {
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${what}${cond ? '' : '\n      ' + detail}`);
  if (!cond) failed += 1;
};

const expected = expectedKeys(ROOT);
const manifest = JSON.parse(fs.readFileSync(path.join(DIR, 'manifest.json'), 'utf8'));
const onDisk = fs.readdirSync(DIR).filter((f) => f.endsWith('.png'));
const found = problems(expected, manifest, onDisk, IMPOSSIBLE);
ok(`${expected.length} types, ${onDisk.length} pictures, ${Object.keys(IMPOSSIBLE).length} impossible with a reason`,
  found.length === 0, found.join('\n      ') + '\n      fix: add it to backend/scripts/seed_demo_northfield*.py, then run backend/scripts/screenshots/capture.cjs');

// The check itself has to be able to fail.
const catches = (what, args, text) => ok(`catches ${what}`, problems(...args).some((p) => p.includes(text)), 'nothing reported');
catches('a new type without a picture', [[...expected, 'widget:brand_new'], manifest, onDisk, IMPOSSIBLE], 'no picture: widget:brand_new');
catches('a lost file', [expected, manifest, onDisk.slice(1), IMPOSSIBLE], 'listed, not on disk');
catches('an unlisted file', [expected, manifest, [...onDisk, 'x.png'], IMPOSSIBLE], 'on disk, not listed: x.png');
catches('a stale reason', [expected, manifest, onDisk, { ...IMPOSSIBLE, 'widget:gone': 'it was removed long ago' }], 'no longer exists: widget:gone');

process.exit(failed ? 1 : 0);
