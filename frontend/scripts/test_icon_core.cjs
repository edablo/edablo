#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_icon_core.cjs -- T2647: the icons our templates and demos draw, and
 * those the panel's old short ids stand for, are in IconPicker/iconCore.js. One that is
 * missing still appears, but it brings the whole library (143 KB) to that page.
 */
const fs = require('fs');
const path = require('path');
const FRONT = path.join(__dirname, '..'), ROOT = path.join(FRONT, '..');
const L = require(path.join(FRONT, 'node_modules/lucide-react/dist/cjs/lucide-react.js'));
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x))); };
const read = (f) => fs.readFileSync(path.join(ROOT, f), 'utf8');
const isIcon = (n) => /^[A-Z]/.test(n) && !/^Lucide|Icon$/.test(n) && !!L[n] && typeof L[n] === 'object';

const src = read('frontend/src/components/IconPicker/iconCore.js');
const names = (re) => ((src.match(re) || [])[1] || '').split(',').map((s) => s.trim()).filter(Boolean);
const imported = names(/import \{([^}]*)\}/), core = names(/ICON_CORE = \{([^}]*)\}/);
ok('the list was read', core.length > 100, core.length);
ok('imported and listed are the same', imported.join() === core.join());
ok('each is an icon of lucide', core.every(isIcon), core.filter((n) => !isIcon(n)));

const has = new Set(core);
const compat = [...read('frontend/src/components/IconPicker/icons.js').split('const COMPAT = {')[1].split('};')[0].matchAll(/:\s*'([A-Za-z0-9]+)'/g)].map((m) => m[1]);
ok('every old short id has its icon here', compat.length > 80 && compat.every((n) => has.has(n)), compat.filter((n) => !has.has(n)));

const used = {};
const walk = (o, key, file) => {
  if (typeof o === 'string') { if (/icon/i.test(key) && isIcon(o)) (used[o] ||= new Set()).add(file); }
  else if (o && typeof o === 'object') for (const k of Object.keys(o)) walk(o[k], Array.isArray(o) ? key : k, file);
};
for (const f of fs.readdirSync(path.join(ROOT, 'templates')).filter((n) => n.endsWith('.json'))) walk(JSON.parse(read('templates/' + f)), '', f);
for (const f of fs.readdirSync(path.join(ROOT, 'backend/scripts')).filter((n) => /^seed_demo_.*\.py$/.test(n))) {
  for (const m of read('backend/scripts/' + f).matchAll(/["']([A-Z][A-Za-z0-9]+)["']/g)) if (isIcon(m[1])) (used[m[1]] ||= new Set()).add(f);
}
ok('templates and demo seeds were read', Object.keys(used).length > 50, Object.keys(used).length);
const missing = Object.keys(used).filter((n) => !has.has(n)).map((n) => n + ' (' + [...used[n]].join(', ') + ')');
ok('every icon they use is here', missing.length === 0, missing);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
