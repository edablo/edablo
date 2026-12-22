#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_colors_chapter.cjs (T1437)
 *
 * A config chapter the rail OFFERS must be a chapter the panel can RENDER.
 *
 * db5d1134 added 'colors' to the scheduler and matrix rails and taught both
 * renderers to read config.colorRules -- but never added them to the condition
 * in ColorsTab. The result was the worst kind of control: the designer opens an
 * enabled chapter and is told "Colors not available for this widget type". As a
 * VIEW it worked the whole time, because the envelope passes widgetType 'table',
 * so the gap only showed on the STANDALONE widget and nothing failed anywhere.
 *
 * Source assertions, not behaviour: the pairing between two lists in two files
 * is what rots, and it rots silently. The browser proof is on the ticket.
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
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// EMPTY, and that is the point. It held chart and master_detail until T1437, when
// the maintainer's decision landed: the map got the feature, those two lost the chapter from
// their rail -- which renders it GREYED rather than absent (T1123), so the designer
// still sees that colour rules exist and simply do not apply there.
// The list may never grow: a new type reaching this state fails the guard.
// T1951 (the maintainer 2026-10-20): master_detail got the chapter BACK -- its left list is a
// ListView that paints cards from colorRules, so T1437's premise did not hold.
const OPEN = new Set([]);

const nav = read('components/widgetConfig/navConfig.jsx');
const tabs = read('components/widgetConfig/DisplayTabs.jsx');

// Every standalone widget type whose rail offers 'colors'.
const offering = [];
for (const m of nav.matchAll(/^\s{2}([a-z_]+):\s*\[([^\]]*)\]/gm)) {
  if (/'colors'/.test(m[2])) offering.push(m[1]);
}
ok('the rail offers colors to somebody', offering.length > 0, offering);

// The WHOLE body of ColorsTab, because its branches are not one condition: 'stat'
// is answered several lines above the row-renderer one. Scoping to a single `if`
// was this test's own first bug -- it reported 'stat' as unhandled while the code
// handled it fine, which is a guard failing for the wrong reason.
const body = tabs.slice(tabs.indexOf('function ColorsTab('));
const handledTypes = new Set([...body.matchAll(/widgetType==="([a-z_]+)"/g)].map(m => m[1]));
ok('ColorsTab still gates on widgetType', handledTypes.size > 0, [...handledTypes].join(','));

// T1951: master_detail has its own panel (MasterDetailConfig), which calls ColorsTab
// with a LITERAL widgetType -- so it reaches ColorsTab as that literal. Read from the
// source: if the literal goes, master_detail falls back to its own name and fails.
const md = read('components/widgetConfig/MasterDetailConfig.jsx');
const mdLit = (/if\s*\(\s*id\s*===\s*['"]colors['"]\s*\)\s*return\s*<ColorsTab\b[^>]*\bwidgetType=["']([a-z_]+)["']/.exec(md) || [])[1];
const SEEN_AS = mdLit ? { master_detail: mdLit } : {};

for (const t of offering) {
  if (OPEN.has(t)) { console.log('OPEN  "' + t + '" offers colors and nothing renders or reads it -- decision pending, T1437'); continue; }
  const handled = handledTypes.has(SEEN_AS[t] || t);
  ok('rail offers colors to "' + t + '" and ColorsTab handles it', handled,
     'no widgetType==="' + t + '" branch -- the chapter opens and refuses');
}
// The list is DEBT, so it has to be checked from the other side too: an entry that
// stopped being a dead end must leave, or the next reader trusts a stale exception.
for (const t of OPEN) {
  ok('"' + t + '" is still genuinely open (drop it from OPEN once it is not)',
     !handledTypes.has(t), 'ColorsTab now handles "' + t + '" -- remove it from OPEN');
}

// The other half of the same contract: a renderer that is OFFERED colour rules
// has to READ them, or the designer saves a rule into a void.
const RENDERER = { scheduler: 'widgets/Scheduler/index.jsx', matrix: 'widgets/Matrix/index.jsx',
                   tree: 'widgets/Tree/index.jsx', timer: 'widgets/Timer/index.jsx',
                   map: 'widgets/RouteMap/index.jsx',
                   master_detail: 'widgets/ListView/index.jsx' };   // T1951: the left list IS a ListView
for (const t of offering) {
  if (!RENDERER[t]) continue;
  const src = read(RENDERER[t]);
  ok('"' + t + '" actually reads colorRules', /colorRules/.test(src),
     RENDERER[t] + ' has no mention of colorRules');
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
