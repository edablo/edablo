#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_sort_chapter.cjs
 * T1463: a Sort chapter must WRITE the key its renderer READS.
 * Run: node frontend/scripts/test_sort_chapter.cjs   (plain node, no framework)
 *
 * The bug this pins: the matrix rail offered Sort, WidgetConfigPanel routed it to the
 * generic SortTab (which writes an ARRAY, `setupSort`), and Matrix/index.jsx reads one
 * field plus a direction (`sortFieldId` / `sortDir`). Both halves were correct alone; the
 * PAIRING was wrong, so the designer ordered the cards and nothing moved. Same shape as
 * T1386's dead Auto/Fixed and T1437's unhandled Colors chapter -- a control that promises
 * an effect and does not deliver one. Three occurrences is a class, not a coincidence.
 *
 * Source assertions, not behaviour: what rots is the agreement between two files, and it
 * rots in silence. The browser proof belongs on the ticket.
 *
 * Shaped after test_colors_chapter.cjs (T1437), at that session's suggestion.
 *
 * ONE OF FOUR, AND THE FAMILY HAS A GATE NOW: this file pins its own pair; the
 * CLASS (a rail offering a chapter the editor cannot render) is checked by
 * frontend/scripts/test_chapter_dispatch.cjs, which derives both sides from the
 * registries instead of naming pairs. Kept rather than absorbed because each of
 * these four also carries something the class gate cannot see -- read that one
 * first if you are here after a fifth occurrence (T1599).
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 220))); };

const panel = read('components/WidgetConfigPanel.jsx');
const sibling = read('components/widgetConfig/viewDisplayCfgs/SiblingSortCfg.jsx');

const navBlock = (panel.match(/const NAV_VIEW_ITEMS = \{[\s\S]*?\n\};/) || [''])[0];
const withSort = [...navBlock.matchAll(/^\s*([a-z_]+):\s*\[([^\]]*)\]/gm)]
  .filter(m => /'sort'/.test(m[2])).map(m => m[1]);
ok('view types offering a Sort chapter were found', withSort.length >= 4, withSort);

// The CONDITION only, never the whole block. A control run caught the first version of
// this gate passing with matrix removed from the routing: the word still appeared in the
// `variant={... === 'matrix' ? ...}` expression a few characters later, so the gate matched
// its own output instead of the decision it was checking.
// Anchored on the RETURN it guards, not on a shape that another sort branch also has:
// a first attempt matched the chart's condition instead, which is the same "matched
// something adjacent" failure the gate exists to catch.
const lines = panel.split('\n');
const siblingLine = lines.findIndex((l) => /return <SiblingSortCfg/.test(l));
const cond = siblingLine > 0 ? lines[siblingLine - 1] : '';
ok('the sibling sort CONDITION was found', cond.length > 40, cond.length);

const SIBLING = ['tree', 'matrix'];
const RENDERER = { tree: 'widgets/Tree/index.jsx', matrix: 'widgets/Matrix/index.jsx' };
for (const t of SIBLING) {
  ok(t + ' is named in the sibling sort CONDITION, not left to the generic SortTab',
     new RegExp("'" + t + "'|\"" + t + "\"").test(cond), cond.slice(0, 200));
  ok(t + ' actually offers the chapter it is routed for', withSort.includes(t), withSort);
  const src = read(RENDERER[t]);
  ok(t + "'s renderer reads sortFieldId and sortDir",
     /sortFieldId/.test(src) && /sortDir/.test(src), RENDERER[t]);
  ok(t + "'s renderer does NOT also read setupSort (two formats would be the next bug)",
     !/setupSort/.test(src), (src.match(/.*setupSort.*/g) || []).slice(0, 2));
}
ok('the sibling editor writes sortFieldId', /sortFieldId:/.test(sibling));
ok('the sibling editor writes sortDir', /sortDir:/.test(sibling));
// Look for a WRITE, not a mention: the file EXPLAINS the generic array in prose, and a
// bare /setupSort/ flagged that comment -- a gate failing on its own documentation.
const writesArray = (src) => /setupSort\s*:/.test(src) || /ch\(\{[^}]*setupSort/.test(src);
ok('the sibling editor never WRITES the generic array', !writesArray(sibling),
   (sibling.match(/.*setupSort.*/g) || []).slice(0, 2));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
