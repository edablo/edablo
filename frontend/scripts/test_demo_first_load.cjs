#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_demo_first_load.cjs -- T2645: what the public demo page
 * loads before its first text.
 *
 * Follows the STATIC imports from src/demo/main.jsx (a dynamic import() is a later
 * load, so it is not followed). One import of a panel component here and the start
 * page waits for the whole panel again: 712 KB gzip instead of about 155, LCP on a
 * slow phone 7.5 s instead of under 4.
 * Also: closedNetwork stays the first import, and the widgets are still reached,
 * through loadRun.js.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x))); };

const resolve = (from, spec) => ['', '.js', '.jsx', '/index.js', '/index.jsx'].map((e) => path.resolve(path.dirname(from), spec) + e)
  .find((f) => fs.existsSync(f) && fs.statSync(f).isFile());
const STATIC = /^\s*(?:import|export)\s+(?:[^'"();]*?\sfrom\s*)?['"]([^'"]+)['"]/gm;
const specs = (f) => [...fs.readFileSync(f, 'utf8').matchAll(STATIC)].map((m) => m[1]);

function reach(entry) {
  const files = new Set(), packages = new Set(), queue = [path.join(SRC, entry)];
  while (queue.length) {
    const f = queue.pop();
    if (files.has(f)) continue;
    files.add(f);
    if (!/\.jsx?$/.test(f)) continue;
    for (const s of specs(f)) {
      if (!s.startsWith('.')) { packages.add(s); continue; }
      const to = resolve(f, s);
      if (to) queue.push(to); else ok(`import resolves: ${s} in ${path.relative(SRC, f)}`, false, null);
    }
  }
  return { files: [...files].map((f) => path.relative(SRC, f)).sort(), packages: [...packages].sort() };
}

const first = reach('demo/main.jsx');
const PACKAGES = ['i18next', 'i18next-resources-to-backend', 'lucide-react', 'react', 'react-dom/client', 'react-i18next', 'react-router-dom'];
ok('the first load uses only these packages', first.packages.every((p) => PACKAGES.includes(p)), first.packages);
// Components of the panel: the filter helpers are plain functions the sample data needs.
const comps = first.files.filter((f) => /^(components|widgets|pages|hooks|observability)\//.test(f) && !f.startsWith('components/FilterControl/'));
ok('no component, widget, page or hook of the panel in the first load', comps.length === 0, comps);
ok('not the panel\'s door to i18n (it starts the load of all its texts)', !first.files.includes('i18n/index.js'));
ok('the walk is real: start page, bar and network guard are in it', ['demo/DemoApp.jsx', 'demo/DemoBar.jsx', 'demo/closedNetwork.js', 'api/previewData.js'].every((f) => first.files.includes(f)), first.files);
ok('closedNetwork is the first import', specs(path.join(SRC, 'demo/main.jsx'))[0] === './closedNetwork');
ok('an opened demo comes through loadRun', /import\('\.\/DemoRun'\)/.test(fs.readFileSync(path.join(SRC, 'demo/loadRun.js'), 'utf8')));
ok('...and it brings the widgets (the same walk does find them there)', reach('demo/DemoRun.jsx').files.some((f) => f.startsWith('widgets/')));

// T2647: parts that come when a page needs them (components/lazyPart.jsx), in an opened demo
// and in the panel. One static import of any of them and every visit pays for it again:
// before the split the panel's first load was 826 KB gzip, after it 488.
const LATER = ['components/TableGrid.jsx', 'components/ListPanel.jsx', 'components/RecordDetail.jsx',
  'components/table/BulkEditModal.jsx', 'components/table/tableHelpers.jsx', 'components/SidebarSetupModal.jsx',
  'help/registry.js', 'widgets/MasterDetail/index.jsx', 'widgets/Chart/index.jsx', 'components/IconPicker/library.js'];
const there = LATER.filter((f) => fs.existsSync(path.join(SRC, f)));
ok('the later parts were found on the disk', there.length >= 8, LATER.filter((f) => !there.includes(f)));
for (const [name, entry, no] of [['an opened demo', 'demo/DemoRun.jsx', ['@sentry/react', '@tanstack/react-table', 'recharts', '@xyflow/react']], ['the panel', 'main.jsx', ['recharts', '@xyflow/react']]]) {
  const all = reach(entry);
  ok(`${name} starts without the parts that come later`, !there.some((f) => all.files.includes(f)), there.filter((f) => all.files.includes(f)));
  ok(`${name} starts without ${no.join(', ')}`, !no.some((p) => all.packages.includes(p)), no.filter((p) => all.packages.includes(p)));
}

// T2647: icons of the first load have a file of their own (vite.config.js, icons-start);
// one that is missing there brings the panel's whole icon file to the start page.
const KEBAB = { Loader2: 'loader-circle' };
const icons = [...new Set(first.files.filter((f) => /\.jsx?$/.test(f)).flatMap((f) => [...fs.readFileSync(path.join(SRC, f), 'utf8')
  .matchAll(/import\s*\{([^}]*)\}\s*from\s*'lucide-react'/g)].flatMap((m) => m[1].split(',').map((n) => n.trim().split(/\s+as\s+/)[0]).filter(Boolean))))]
  .map((n) => KEBAB[n] || n.replace(/([a-z0-9])([A-Z])/g, '$1-$2').toLowerCase()).sort();
const listed = ((fs.readFileSync(path.join(SRC, '../vite.config.js'), 'utf8').match(/name: 'icons-start',[\s\S]*?icons\[\\\\\/\]\(([a-z0-9|-]+)\)/) || [])[1] || '').split('|').sort();
ok('the start page\'s icons are the ones listed for icons-start', icons.length > 0 && icons.join() === listed.join(), { icons, listed });

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
