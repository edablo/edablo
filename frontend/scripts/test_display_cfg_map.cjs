// SPDX-License-Identifier: AGPL-3.0-or-later
// test_display_cfg_map.cjs — T1476
//
// The Display chapter picks its panel from a table now (widgetConfig/
// viewDisplayCfgs/index.js) instead of an eighteen-branch ternary. A table is
// only better than a chain if it stays COMPLETE: a chain that forgets a type
// still ends in "otherwise the table config", and so does a map -- which is
// exactly why an incomplete map is invisible. Nobody sees it until someone opens
// the setup of that one widget and finds the table's chapter under a scheduler.
//
// So the gate asks the question the chain could not be asked: does every view
// type the app can RENDER have a panel here? The list of types is read from
// widgets/viewTypes.js, not restated -- restating it would let the two drift and
// the test would confirm the map against itself.
//
// Two documented exceptions, each asserted at its own source rather than taken
// on trust:
//   * 'table' has no entry ON PURPOSE -- it IS DISPLAY_CFG_DEFAULT.
//   * 'master_detail' (linked-only) never reaches this dispatch: it has no
//     view_display chapter in NAV_VIEW_ITEMS, so the rail never offers it. The
//     test checks THAT, so the exception stops being true the moment the panel
//     starts offering the chapter.
//
// Mutation control (run it, do not trust it): delete the `matrix` line from
// DISPLAY_CFG_BY_VIEW and this file must fail. A parity test that passes with a
// type removed is measuring its own vocabulary.
//
// Run: node frontend/scripts/test_display_cfg_map.cjs
const fs = require('fs');
const path = require('path');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

const map = rd('components/widgetConfig/viewDisplayCfgs/index.js');
const panel = rd('components/WidgetConfigPanel.jsx');
const viewTypes = rd('widgets/viewTypes.js');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

const block = (name) => {
  const m = new RegExp('export const ' + name + ' = \\{([\\s\\S]*?)\\n\\};').exec(map);
  if (!m) return {};
  const out = {};
  for (const line of m[1].split('\n')) {
    const e = /^\s*(\w+):\s*\{(.*)\},\s*$/.exec(line);
    if (e) out[e[1]] = e[2];
  }
  return out;
};
const byView = block('DISPLAY_CFG_BY_VIEW');
const byWidget = block('DISPLAY_CFG_BY_WIDGET');

// ── 1. the panel dispatches through the table, and the long line is gone
ok(/displayCfgFor\(\{ isData, widgetType, viewType: editView\?\.type \}\)/.test(panel),
   'WidgetConfigPanel asks displayCfgFor for the Display chapter');
// the shape, not the length: `RICH` on line 108 is over 300 characters, mentions
// ImageDisplayCfg and is FINE -- it is already a map. What must not come back is
// a CHAIN, so count ternaries on the line rather than characters in it.
const chains = panel.split('\n').filter((l) => (l.match(/ \? /g) || []).length >= 3 && /DisplayCfg|Cfg /.test(l));
ok(chains.length === 0,
   `no ternary chain dispatches Display panels (found ${chains.length}: ${chains.map((l) => l.trim().slice(0, 40)).join(' | ')})`);

// ── 2. every renderable view type has a panel, or a reason it does not
const planned = [...viewTypes.matchAll(/\{\s*type:\s*'(\w+)'/g)].map((m) => m[1]);
ok(planned.length >= 11, `viewTypes.js parsed (${planned.length} types) — a zero here would make every check below vacuous`);
for (const t of planned) {
  if (t === 'table') { ok(!(t in byView), "'table' has no entry — it IS the default"); continue; }
  if (t === 'master_detail') continue;   // checked below, at its own source
  ok(t in byView, `view type '${t}' has a Display panel in DISPLAY_CFG_BY_VIEW`);
}
ok('pivot' in byView, "the linked-only 'pivot' view has a Display panel");
const nav = /const NAV_VIEW_ITEMS = \{([\s\S]*?)\n\};/.exec(panel);
ok(nav && !/^\s*master_detail:/m.test(nav[1]),
   "'master_detail' has no view_display chapter, which is why it needs no entry");

// ── 3. the envelope-less widgets, which must be caught BEFORE the view map
for (const w of ['chart', 'grid', 'image', 'pivot', 'stat', 'tree']) {
  ok(w in byWidget, `standalone '${w}' widget keeps its own Display panel`);
}
ok(/\(!isData && own\(DISPLAY_CFG_BY_WIDGET, widgetType\)\) \|\| own\(DISPLAY_CFG_BY_VIEW, viewType\) \|\| DISPLAY_CFG_DEFAULT/.test(map),
   'the lookup keeps the chain\'s order: widget, then view, then the default');

// ── 4. the fallback is explicit, and a key cannot reach Object.prototype
ok(/export const DISPLAY_CFG_DEFAULT = \{ Cfg: TableDisplayCfg/.test(map), 'the default is the table config, named');
ok(/hasOwnProperty\.call\(map, key\)/.test(map),
   "a view type out of a saved config cannot resolve to Object.prototype ('constructor' is a string too)");

// ── 5. the asymmetries, and which of them is still one
//
// This block pinned TWO of them. T1776 (the maintainer, 2026-09-19) removed the tree's
// on purpose, and this assertion is why the removal could not land quietly: the
// gate held the old shape, said so, and made the change argue for itself. The
// pivot's survives, so it is still asserted in the same words.
//
// Why the tree's was never really a judgement: the widget carried a SECOND,
// independent editor for the same three keys (parentFieldId, startOpen,
// showCounts) inside its Data chapter, so it looked like the widget did not need
// `structure` when in fact it had a duplicate of it. T1776 deleted the duplicate
// and gave the widget the same panel the view has.
ok(/fullBleed: true/.test(byWidget.pivot || ''), 'the pivot WIDGET takes fullBleed (as the chain had it)');
ok(!/fullBleed: true/.test(byView.pivot || ''), 'the pivot VIEW does not (as the chain had it)');
ok(/structure: true/.test(byView.tree || ''), 'the tree VIEW adds structure');
ok(/structure: true/.test(byWidget.tree || ''), 'the tree WIDGET adds it too, since T1776');

// ── 6. T1776: three more widget types that used to render their fields panel in
// the DATA chapter and now answer the same Display component as their view.
// Asserted from the map alone -- test_display_chapter_parity.cjs asserts the
// resolved components and the rail; this one guards the shape of the table.
for (const [widget, view] of [['matrix', 'matrix'], ['scheduler', 'scheduler'], ['map', 'route']]) {
  ok(!!byWidget[widget], `${widget} has a widget entry (T1776)`);
  ok(!!byView[view], `${view} still has its view entry`);
  const cfg = (byWidget[widget] || '').match(/Cfg:\s*(\w+)/);
  const vcfg = (byView[view] || '').match(/Cfg:\s*(\w+)/);
  ok(!!cfg && !!vcfg && cfg[1] === vcfg[1],
     `${widget} widget and ${view} view name the SAME component (${cfg ? cfg[1] : '?'} / ${vcfg ? vcfg[1] : '?'})`);
}

if (fails.length) {
  console.error(`FAIL test_display_cfg_map: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_display_cfg_map (${pass} checks)`);
