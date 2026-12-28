// SPDX-License-Identifier: AGPL-3.0-or-later
// T2693: the request wrapper sends only a path the browser leaves as written.
// Run: node frontend/scripts/test_api_path.cjs
const fs = require('fs');
const path = require('path');

const { requireExport } = require('./src_module.cjs');
const assertApiPath = requireExport(path.join(__dirname, '../src/utils/apiPath.js'), 'assertApiPath');

let fails = 0;
const check = (name, got, want) => {
  if (got !== want) { fails++; console.log(`  FAIL ${name}: got ${got}, want ${want}`); }
};
const passes = (p) => { try { assertApiPath(p); return true; } catch { return false; } };

for (const p of ['/api/baserow/tables/5/aggregate', '/api/docs/a.b/c..d', '/api/file?name=../x#y',
  '/api/page-config/x_%20y?draft=1']) check(p, passes(p), true);
for (const p of ['/api/baserow/tables/../../x/aggregate', '/api/a/./b', '/api/a/%2E%2e/b', '/api/a/.%2e',
  '/api/a\\..\\b', '/api/a#/b', '/api/a/.\t./b']) check(JSON.stringify(p), passes(p), false);

const client = fs.readFileSync(path.join(__dirname, '../src/api/client.js'), 'utf8');
check('apiFetch asserts the path', /export async function apiFetch[\s\S]{0,400}assertApiPath\(path\)/.test(client), true);

if (fails) { console.log(`FAILED: ${fails}`); process.exit(1); }
console.log('all passed');
