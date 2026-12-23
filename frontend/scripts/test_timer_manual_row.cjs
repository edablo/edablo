#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2547: the Timer's Add entry row fits the default width, and no text names a limit of 200
 * records in the "Working on" list (gone since T1449). */
const fs = require('fs');
const path = require('path');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', 'src', p), 'utf8');
let pass = 0, fail = 0;
const ok = (l, c) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l); };

const row = (read('widgets/Timer/index.jsx').match(/data-timer-manual="1">[\s\S]*?timer\.nevermind/) || [''])[0];
const open = read('widgets/Timer/index.jsx').match(/<div className="([^"]*)" data-timer-manual="1">/);
ok('the row wraps', !!open && /\bflex-wrap\b/.test(open[1]));
ok('Add and its X wrap together', /<div className="flex items-center gap-2 shrink-0">\s*<button[^>]*data-timer-addsave/.test(row));
const hint = read('help/registry.toolWidgets.js').match(/'timer\.linkFilter':[\s\S]*?\n  \},/);
ok('the hint names no limit of 200', !!hint && !/200/.test(hint[0]));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
