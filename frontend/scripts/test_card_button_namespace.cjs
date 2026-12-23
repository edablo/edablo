#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2544: every caller of /api/actions/run looks the button up where its screen was read from.
 * A record card sent draft:false in View-As, which shows the DRAFT card -> "Action not found". */
const fs = require('fs');
const path = require('path');
const read = f => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8').replace(/^\s*(\/\/|\*).*$/gm, '');
let pass = 0, fail = 0;
const ok = (n, c) => { c ? pass++ : fail++; console.log((c ? 'PASS  ' : 'FAIL  ') + n); };
const strip = read('components/RecordButtonStrip.jsx');
ok('record card: the draft flag follows the tab', /const draftLayout = [^;]*isReadDraft\(\)/.test(strip) && /draft: !!draftLayout/.test(strip));
ok('record card: the layout designer preview still reads the draft', /const draftLayout = useContext\(DraftLayoutContext\)/.test(strip));
ok('page', /draft: isReadDraft\(\)/.test(read('hooks/useActions.js')));
ok('selected rows', /draft: isReadDraft\(\)/.test(read('components/table/SelectionActions.jsx')));
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
