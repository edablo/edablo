// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/gen_icon_tags.cjs — T951: regenerate IconPicker/iconTags.js.
// Pure node, no framework (house style). NOT a test — run it by hand after a
// lucide-react bump, then commit the regenerated iconTags.js alongside the
// package.json/package-lock.json change:
//
//   cd frontend && node scripts/gen_icon_tags.cjs
//
// Why this file exists: iconTags.js says "auto-generated" but for two bumps
// there was no generator in the repo, so each time someone had to rediscover
// where lucide keeps its tags. It keeps them in two places, and the picker
// needs both:
//   - tags       -> lucide-static@<version>/tags.json (published per release)
//   - categories -> only in the source repo, icons/<kebab>.json
// The old 1.14.0-era map merged the two, so this does too; dropping categories
// would silently narrow icon search ("design", "files", ...).
//
// Keys are Object.keys(require('lucide-react').icons) of the INSTALLED package,
// because that is exactly the list IconPicker/index.jsx enumerates for its grid.
// Deprecated aliases are deliberately absent from that map: they still RENDER
// (icons.js resolves through the namespace) but they are not offered for
// selection, and a tag entry for a name the grid never shows is dead weight.
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');

const FRONTEND = path.resolve(__dirname, '..');
const OUT = path.join(FRONTEND, 'src/components/IconPicker/iconTags.js');
const REPO_TARBALL = 'https://codeload.github.com/lucide-icons/lucide/tar.gz/refs/heads/main';

const sh = (cmd, args, cwd) =>
  execFileSync(cmd, args, { cwd, stdio: ['ignore', 'pipe', 'pipe'] }).toString();

const version = require(path.join(FRONTEND, 'node_modules/lucide-react/package.json')).version;
const { icons } = require(path.join(FRONTEND, 'node_modules/lucide-react'));

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'icontags-'));
try {
  // 1. tags, pinned to the installed lucide version
  sh('npm', ['pack', 'lucide-static@' + version, '--silent'], tmp);
  sh('sh', ['-c', 'tar xzf *.tgz'], tmp);
  const tags = JSON.parse(fs.readFileSync(path.join(tmp, 'package/tags.json'), 'utf8'));

  // 2. categories, from the source repo (main — no per-release tarball exists)
  sh('curl', ['-sL', '-m', '300', REPO_TARBALL, '-o', path.join(tmp, 'lucide.tar.gz')]);
  fs.mkdirSync(path.join(tmp, 'src'));
  sh('tar', ['xzf', 'lucide.tar.gz', '-C', 'src', '--wildcards', '*/icons/*.json'], tmp);
  const repoIcons = path.join(tmp, 'src', fs.readdirSync(path.join(tmp, 'src'))[0], 'icons');

  // 3. name -> kebab stem, straight from the package's own export table.
  //    One export line carries every alias for a glyph, so record all of them.
  const esm = fs.readFileSync(
    path.join(FRONTEND, 'node_modules/lucide-react/dist/esm/lucide-react.mjs'),
    'utf8'
  );
  const kebab = {};
  for (const m of esm.matchAll(/export \{([^}]*)\} from '\.\/icons\/([a-z0-9-]+)\.mjs';/g)) {
    for (const a of m[1].matchAll(/default as ([A-Za-z0-9]+)/g)) {
      if (!(a[1] in kebab)) kebab[a[1]] = m[2];
    }
  }

  const names = Object.keys(icons).sort();
  const out = {};
  const unmapped = [];
  const empty = [];
  for (const name of names) {
    const stem = kebab[name];
    if (!stem) { unmapped.push(name); out[name] = []; continue; }
    const p = path.join(repoIcons, stem + '.json');
    if (fs.existsSync(p)) {
      const j = JSON.parse(fs.readFileSync(p, 'utf8'));
      out[name] = [...new Set([...(j.tags || []), ...(j.categories || [])])];
    } else if (tags[stem]) {
      out[name] = [...new Set(tags[stem])];   // repo renamed past this release
    } else {
      out[name] = [];
      empty.push(name);
    }
  }

  fs.writeFileSync(
    OUT,
    '// Auto-generated lucide icon tags map — regenerate with frontend/scripts/gen_icon_tags.cjs\n' +
      '// Source: github.com/lucide-icons/lucide @ main (lucide-react ' + version + ')\n' +
      'const ICON_TAGS = ' + JSON.stringify(out) + ';\n' +
      'export default ICON_TAGS;\n'
  );

  console.log('lucide-react ' + version + ' -> ' + names.length + ' keys written');
  console.log('unmapped: ' + unmapped.length + (unmapped.length ? ' ' + unmapped.join(' ') : ''));
  console.log('empty:    ' + empty.length + (empty.length ? ' ' + empty.join(' ') : ''));
  if (unmapped.length || empty.length) {
    console.error('WARNING: entries above have no tags — check the export-table regex first.');
    process.exit(1);
  }
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}
