#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_role_seed_vocabulary.cjs
 * Regression guard for "the Add-user modal seeded a role that does not exist"
 * -- T1143 verification, 2026-08-25.
 * Run: node frontend/scripts/test_role_seed_vocabulary.cjs  (plain node)
 *
 * The class of bug: T65 turned roles into OPAQUE SLOTS -- the stored vocabulary
 * is `owner` plus `role1..role20`, and words like "biuro" or "technik" survive
 * only as per-tenant LABELS. UserAccountsPanel kept seeding new users with
 * ['biuro'] from the pre-T65 era. Nothing failed loudly: the picker counts only
 * slots it knows, so it showed 0/5 and the title "none" while the state held one
 * role, the client guard `!roles.length` passed, and the request went out as
 * roles:["biuro"] for the server to answer 400 "Invalid or empty role
 * selection". Measured on sandbox, and 'biuro' is absent from the slot map of
 * every live tenant, so this was broken everywhere, not just there.
 *
 * A unit test cannot mount the modal, so this reads the SOURCE and asserts that
 * no role literal seeded into component state lies outside the slot vocabulary.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const VOCAB = new Set(['owner', ...Array.from({ length: 20 }, (_, i) => `role${i + 1}`)]);

// Files that assign role literals into state. Kept explicit: a broad sweep over
// src/ would trip on i18n labels and on the role-POOL definitions themselves,
// which legitimately carry the old semantic words as default labels.
const FILES = [
  path.join(SRC, 'components', 'UserAccountsPanel.jsx'),
];

const fails = [];
const checked = [];

for (const file of FILES) {
  if (!fs.existsSync(file)) { fails.push(`missing file: ${file}`); continue; }
  const src = fs.readFileSync(file, 'utf8');
  // useState(... ['x'] ...) / useState(... ['x', 'y'] ...) seeds
  const re = /useState\(([^;]*?)\)\s*;/g;
  let m;
  let seen = 0;
  while ((m = re.exec(src)) !== null) {
    const init = m[1];
    if (!/role/i.test(init)) continue;
    const arrays = init.match(/\[[^\]]*\]/g) || [];
    for (const arr of arrays) {
      const literals = (arr.match(/'([^']*)'|"([^"]*)"/g) || [])
        .map(s => s.slice(1, -1))
        .filter(Boolean);
      for (const lit of literals) {
        seen += 1;
        if (!VOCAB.has(lit)) {
          fails.push(`${path.basename(file)}: role seed '${lit}' is not a slot `
            + `(vocabulary is owner + role1..role20; '${lit}' looks like a pre-T65 label)`);
        }
      }
    }
  }
  checked.push(`${path.basename(file)}: ${seen} seeded role literal(s)`);
}

// The guard must be able to FAIL: prove the vocabulary check rejects a label.
if (VOCAB.has('biuro')) fails.push('self-check: vocabulary must not contain pre-T65 labels');

for (const line of checked) console.log('  ' + line);
if (fails.length) {
  console.log('FAIL test_role_seed_vocabulary');
  for (const f of fails) console.log('  - ' + f);
  process.exit(1);
}
console.log('PASS test_role_seed_vocabulary');
