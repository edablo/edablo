#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T1985: the connection screens an END USER sees (DbOfflineOverlay's two tiers)
// speak the panel language. They were hard-coded EN.
//
// Pinned:
//   1. common.json -> connection.* has the SAME key set in every shipped language,
//      no empty value, and reconnectingIn keeps {{seconds}} and the <b> tag Trans needs;
//   2. every connection.* key the component uses exists in EN;
//   3. the old literal EN sentences are gone from both components;
//   4. `common` stays in the preloaded ns list -- these screens appear exactly when
//      the server is unreachable, so a lazily fetched namespace would never arrive.
//
//   node frontend/scripts/test_connection_overlay_i18n.cjs
'use strict';
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const LANGS = ['en', 'pl', 'de', 'es', 'it'];
let pass = 0;
const fail = [];
const check = (label, cond, detail) => {
  if (cond) { pass++; console.log(`  ok   ${label}`); }
  else { fail.push(label); console.log(`  FAIL ${label}${detail ? ' -- ' + detail : ''}`); }
};

const load = (l) => JSON.parse(fs.readFileSync(path.join(SRC, 'i18n', 'locales', l, 'common.json'), 'utf8'));
const blocks = Object.fromEntries(LANGS.map((l) => [l, load(l).connection || null]));
const enKeys = Object.keys(blocks.en || {}).sort();
check('en has a connection block', enKeys.length > 0);

for (const l of LANGS) {
  const b = blocks[l];
  check(`${l}: connection block present`, !!b);
  if (!b) continue;
  check(`${l}: same keys as en`, JSON.stringify(Object.keys(b).sort()) === JSON.stringify(enKeys),
    Object.keys(b).sort().join(','));
  check(`${l}: no empty value`, Object.values(b).every((v) => typeof v === 'string' && v.trim()));
  check(`${l}: reconnectingIn keeps {{seconds}} inside <b>`, /<b>[^<]*\{\{seconds\}\}[^<]*<\/b>/.test(b.reconnectingIn || ''));
}

const files = ['components/DbOfflineOverlay.jsx'];
const OLD = ['Connection lost', "We can't reach the server", 'Retry now'];
for (const f of files) {
  const src = fs.readFileSync(path.join(SRC, f), 'utf8');
  const used = [...src.matchAll(/(?:t\(|i18nKey=)['"]connection\.([A-Za-z]+)['"]/g)].map((m) => m[1]);
  check(`${f}: uses connection.* keys`, used.length > 0);
  for (const k of used) check(`${f}: key connection.${k} exists in en`, enKeys.includes(k));
  const code = src.replace(/\/\/.*$/gm, '');           // comments may quote the old text
  for (const s of OLD) check(`${f}: no literal "${s}"`, !code.includes(s));
}

const idx = fs.readFileSync(path.join(SRC, 'i18n', 'core.js'), 'utf8');
const ns = (idx.match(/PANEL_NS = \[([^\]]*)\]/) || [])[1] || '';
check("i18n preloads 'common' (offline screens need it in memory)", /'common'/.test(ns), ns);

console.log(`\n${pass} passed, ${fail.length} failed`);
process.exit(fail.length ? 1 : 0);
