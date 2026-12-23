#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2539: in Settings > User Filters the name of a tab, list or option keeps a readable width;
 * the other controls of the row go to a second line instead of squeezing it to 14 px. */
const fs = require('fs');
const path = require('path');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'widgetConfig', p), 'utf8');
let pass = 0, fail = 0;
const ok = (l, c) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l); };

for (const f of ['UserFiltersTab.jsx', 'ChoiceDropCfg.jsx']) {
  const s = read(f);
  const names = [...s.matchAll(/<(?:InlineRename|NameInput) value=\{(?:tab|drop|ch)\.label\}[\s\S]*?\/>/g)].map(m => m[0]);
  ok(`${f}: both name boxes keep a minimum width`, names.length === 2 && names.every(n => n.includes('!min-w-[8rem]')));
}
ok('the tiles of User Filters wrap', (read('UserFiltersTab.jsx').match(/<SetupTile wrap /g) || []).length === 2);
ok('...and the tile of a choice list and its option rows',
   /<SetupTile wrap /.test(read('ChoiceDropCfg.jsx')) && /flex flex-wrap items-center gap-1\.5 px-2 py-1/.test(read('ChoiceDropCfg.jsx')));
ok('SetupTile wraps only when asked', /\(wrap \? 'flex-wrap ' : ''\)/.test(read('PanelPrimitives.jsx')));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
