#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_table_access_reload.cjs -- T2533: the lock of a new (or duplicated)
 * table appears without a page reload. The map behind the lock is read by TableAccessButton;
 * it must be read again each time the list of tables is refetched, not only on mount.
 */
const fs = require('fs');
const path = require('path');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', 'src', p), 'utf8');
let pass = 0, fail = 0;
const ok = (l, c) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l); };

const button = (read('components/rawData/TableAccessDialog.jsx')
  .match(/export function TableAccessButton[\s\S]*?\n\}/) || [''])[0];
ok('the button reloads the map when the list changes', /loadTableAccess\(\)[\s\S]*?\}, \[tables\]\);/.test(button));
ok('...and gets the list of the page, which create and duplicate refetch',
   /<TableAccessButton tables=\{tables\}/.test(read('components/rawData/RawTablesSidebar.jsx')));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
