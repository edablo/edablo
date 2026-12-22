#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/third_party_npm.cjs -- T2356: the licence notices of the npm packages
// that end up in the browser bundle. Their licences (MIT, ISC, BSD, Apache-2.0, LGPL) ask
// for the notice to travel with every copy, and a bundler drops the files that carry it.
//
//   node frontend/scripts/third_party_npm.cjs <output file>
//
// The Dockerfile runs it after `npm ci` and the build, so the list is always the one that
// was really installed. Source of the list: package-lock.json, every package that is not
// `dev`, plus the two build tools that put their own code into the bundle. A package with
// neither a licence file nor a licence name stops the build: somebody has to look at it.
const fs = require('fs');
const path = require('path');

const ALSO = ['node_modules/tailwindcss', 'node_modules/vite'];
const NOTICE = /^(licen[cs]e|copying|copyright|notice)([.\-_].*)?$/i;

function text(dir) {
  const files = fs.readdirSync(dir, { withFileTypes: true })
    .filter((d) => d.isFile() && NOTICE.test(d.name) && !/\.(js|cjs|mjs|ts|map)$/i.test(d.name))
    .map((d) => path.join(dir, d.name)).sort();
  return files.map((f) => fs.readFileSync(f, 'utf8').replace(/\r\n?/g, '\n').trim()).filter(Boolean).join('\n\n');
}

const named = (v) => (typeof v === 'string' ? v : v?.type || v?.name || '');
const repo = (v) => (typeof v === 'string' ? v : v?.url || '').replace(/^git\+/, '').replace(/\.git$/, '');

function collect(root) {
  const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8'));
  const rows = []; const problems = []; const seen = new Set();
  for (const [where, meta] of Object.entries(lock.packages).sort()) {
    if (!where || meta.link || (meta.dev && !ALSO.includes(where))) continue;
    const dir = path.join(root, where);
    if (!fs.existsSync(path.join(dir, 'package.json'))) {
      // A binary for another platform, or an optional peer npm did not install.
      if (!meta.optional && !meta.devOptional && !meta.peer) problems.push(`${where}: not installed`);
      continue;
    }
    const pkg = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
    const id = `${pkg.name}@${pkg.version}`;
    if (seen.has(id)) continue;
    seen.add(id);
    const licence = named(pkg.license) || (pkg.licenses || []).map(named).join(' OR ');
    const notice = text(dir);
    if (!licence && !notice) problems.push(`${id}: no licence named and no licence file`);
    rows.push({ id, licence: licence || 'see the text below', notice, url: repo(pkg.repository) || pkg.homepage || '', author: named(pkg.author) });
  }
  for (const w of ALSO) if (!lock.packages[w]) problems.push(`${w}: not in package-lock.json`);
  return { rows, problems };
}

function render(rows) {
  const line = '='.repeat(78);
  const out = ['Notices of the npm packages in the edablo browser bundle', '',
    `${rows.length} packages. Generated at build time by frontend/scripts/third_party_npm.cjs.`,
    'Everything else that is not ours: THIRD_PARTY_NOTICES.md.'];
  for (const r of rows) {
    out.push('', line, r.id, `Licence: ${r.licence}`);
    if (r.url) out.push(`Source: ${r.url}`);
    out.push('', r.notice || `The package carries no licence file${r.author ? `; its author is ${r.author}` : ''}.`);
  }
  return `${out.join('\n')}\n`;
}

if (require.main === module) {
  const target = process.argv[2];
  if (!target) { console.error('usage: third_party_npm.cjs <output file>'); process.exit(2); }
  const { rows, problems } = collect(path.join(__dirname, '..'));
  if (problems.length || !rows.length) {
    console.error(`third-party notices: ${problems.join('\n  ') || 'no packages found'}`);
    process.exit(1);
  }
  fs.writeFileSync(target, render(rows));
  console.log(`third-party notices: ${rows.length} packages -> ${target}`);
}
module.exports = { collect, render };
