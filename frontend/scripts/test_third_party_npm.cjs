// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_third_party_npm.cjs -- T2356: the npm licence notices are whole.
//   node frontend/scripts/test_third_party_npm.cjs
const fs = require('fs');
const os = require('os');
const path = require('path');
const { collect, render } = require('./third_party_npm.cjs');

let fail = 0;
const ok = (name, good, detail) => {
  console.log(`${good ? '  ok   ' : '  FAIL '}${name}${good || detail === undefined ? '' : ` -- ${JSON.stringify(detail)}`}`);
  if (!good) fail++;
};

const root = path.join(__dirname, '..');
if (!fs.existsSync(path.join(root, 'node_modules', 'react'))) {
  console.log('  FAIL frontend/node_modules is missing: run npm ci'); process.exit(1);
}
const { rows, problems } = collect(root);
const ids = rows.map((r) => r.id.replace(/@[^@]+$/, ''));
const declared = Object.keys(JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8')).dependencies);
ok('no package without a licence', problems.length === 0, problems);
ok('every dependency of package.json is listed', declared.every((d) => ids.includes(d)), declared.filter((d) => !ids.includes(d)));
ok('build-only tools are not', !ids.includes('eslint') && !ids.includes('autoprefixer'));
ok('tools that leave code in the bundle are', ids.includes('tailwindcss') && ids.includes('vite'));
const occt = rows.find((r) => r.id.startsWith('occt-import-js@'));
ok('occt-import-js carries the LGPL text', /LESSER GENERAL PUBLIC LICENSE/.test(occt?.notice || ''));
ok('react carries its MIT notice', /Copyright[\s\S]*Permission is hereby granted/.test(rows.find((r) => r.id.startsWith('react@'))?.notice || ''));
const out = render(rows);
ok('every package is in the file', rows.every((r) => out.includes(`\n${r.id}\n`)));

// Control: a package that says nothing about its licence must be reported, not skipped.
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'notices-'));
const put = (name, pkg) => {
  fs.mkdirSync(path.join(tmp, 'node_modules', name), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'node_modules', name, 'package.json'), JSON.stringify({ name, version: '1.0.0', ...pkg }));
};
put('mute', {}); put('tailwindcss', { license: 'MIT' }); put('vite', { license: 'MIT' });
fs.writeFileSync(path.join(tmp, 'package-lock.json'), JSON.stringify({ packages: {
  '': {}, 'node_modules/mute': {}, 'node_modules/gone': {}, 'node_modules/other-os': { optional: true },
  'node_modules/tailwindcss': { dev: true }, 'node_modules/vite': { dev: true } } }));
const bad = collect(tmp).problems;
fs.rmSync(tmp, { recursive: true });
ok('NEG an unlicensed and a missing package are reported, an optional one is not',
  bad.length === 2 && /mute@1.0.0/.test(bad.join()) && /gone/.test(bad.join()), bad);

console.log(fail ? `${fail} FAILED` : 'PASS');
process.exit(fail ? 1 : 0);
