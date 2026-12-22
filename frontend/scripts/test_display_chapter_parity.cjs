#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_display_chapter_parity.cjs -- T1776
 *
 * One rule, asserted from several sides: the SAME thing must open the SAME
 * Display chapter however it happens to be mounted -- as a standalone widget, as
 * a view of a data widget, and (T1806) as a view inside a LINKED widget, which
 * reaches its panel through a ternary ladder of its own instead of the map.
 *
 * Before this ticket four types failed it, and failed it invisibly. Matrix,
 * scheduler and route map rendered one component -- literally the same export --
 * in the Display chapter as a view and in the DATA chapter as a standalone
 * widget, so "where do I set the axes" had two answers depending on how the
 * thing had been mounted. The tree was worse: two INDEPENDENT editors for the
 * same three keys, which had already drifted in their wording.
 *
 * Why a gate and not a comment: nothing mechanical connected the two maps in
 * viewDisplayCfgs/index.js, so the next widget could be added to one and not the
 * other, exactly as these four were. The failure is silent -- both chapters
 * render something, they just render it in different places.
 */
'use strict';
const path = require('path');
const fs = require('fs');
const { requireExport } = require('./src_module.cjs');

const SRC = path.join(__dirname, '..', 'src');
const IDX = path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'index.js');
const displayCfgFor = requireExport(IDX, 'displayCfgFor');

// navConfig.jsx is NOT loaded through src_module: it carries JSX icons, so the
// loader raises "React is not defined" -- loudly, which is the T1782 fix doing
// its job. It is read as text instead, the same way test_buttons_chapter_parity
// reads it, and the parse is asserted before anything is concluded from it.
const NAV_SRC = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'navConfig.jsx'), 'utf8');
const NAV_AVAILABLE = {};
for (const m of NAV_SRC.matchAll(/^\s{2}(\w+):\s*\[([^\]]*)\]/gm)) {
  NAV_AVAILABLE[m[1]] = m[2].split(',').map(x => x.trim().replace(/^'|'$/g, ''));
}

let pass = 0, fail = 0;
const ok = (l, c, d) => { c ? pass++ : fail++; console.log((c ? 'ok    ' : 'FAIL  ') + l + (c ? '' : '  -- ' + JSON.stringify(d))); };

// KL-1085: prove the modules actually loaded before believing anything they say.
// A half-loaded module hands back undefined, and `undefined === undefined` would
// make every parity assertion below PASS while proving nothing at all -- the
// most expensive shape of green there is.
ok('displayCfgFor loaded', typeof displayCfgFor === 'function', typeof displayCfgFor);
ok('NAV_AVAILABLE parsed out of the source',
   Object.keys(NAV_AVAILABLE).length > 8 && Array.isArray(NAV_AVAILABLE.table),
   Object.keys(NAV_AVAILABLE).length);

// The four pairs. The widget key and the view key are NOT always the same
// string -- the route map is `map` as a widget and `route` as a view -- which is
// precisely the kind of seam a map-to-map comparison would miss.
const PAIRS = [
  { widget: 'matrix',    view: 'matrix' },
  { widget: 'scheduler', view: 'scheduler' },
  { widget: 'map',       view: 'route' },
  { widget: 'tree',      view: 'tree' },
];

for (const { widget, view } of PAIRS) {
  const asWidget = displayCfgFor({ isData: false, widgetType: widget });
  const asView   = displayCfgFor({ isData: true,  viewType: view });
  ok(`${widget}: the widget resolves a Display panel of its own`,
     !!asWidget.Cfg && asWidget.Cfg.name !== 'TableDisplayCfg', asWidget.Cfg && asWidget.Cfg.name);
  ok(`${widget}: widget and view open the SAME component`,
     asWidget.Cfg === asView.Cfg, { widget: asWidget.Cfg?.name, view: asView.Cfg?.name });
  ok(`${widget}: the rail actually offers the chapter`,
     (NAV_AVAILABLE[widget] || []).includes('view_display'), NAV_AVAILABLE[widget]);
}

// The tree's props asymmetry was the one viewDisplayCfgs/index.js named and
// refused to change without a ticket. T1776 is that ticket, so it is asserted
// rather than left to the comment.
ok('tree: the widget gets `structure` too, not only the view',
   displayCfgFor({ isData: false, widgetType: 'tree' }).props?.structure === true,
   displayCfgFor({ isData: false, widgetType: 'tree' }).props);

// The other half of the move: the Data chapter must no longer RENDER the fields
// panel. Read as text on purpose -- the question is about one file's JSX, and
// mounting four widget configs to ask it would drag their whole data layer in.
const DATA_ONLY = [
  ['Matrix/Config.jsx', 'MatrixFieldsCfg'],
  ['Scheduler/Config.jsx', 'SchedulerFieldsCfg'],
  ['RouteMap/Config.jsx', 'RouteMapFieldsCfg'],
];
for (const [rel, cfg] of DATA_ONLY) {
  const src = fs.readFileSync(path.join(SRC, 'widgets', rel), 'utf8');
  ok(`${rel}: still EXPORTS ${cfg} (the Display chapter renders it)`,
     src.includes(`export function ${cfg}`));
  ok(`${rel}: no longer renders it in the Data chapter`,
     !new RegExp('<' + cfg + '\\b').test(src));
}
const tree = fs.readFileSync(path.join(SRC, 'widgets', 'Tree', 'Config.jsx'), 'utf8');
for (const key of ['parentFieldId', 'startOpen', 'showCounts']) {
  // `parentFieldId` survives once, in the table picker's reset list -- picking a
  // new table must still clear it. What must be gone is the EDITOR.
  ok(`Tree/Config.jsx: no second editor for ${key}`,
     !new RegExp('ch\\(\\{\\s*' + key + ':').test(tree));
}

// ── T1777: three widgets that had NO Display chapter at all. There is no view
// to be at parity WITH -- a scanner is not a view of anything -- so the rule is
// different and stated as such: the chapter must EXIST, must resolve to the
// widget's own panel rather than the table default, and the rail must offer it.
for (const w of ['scanner', 'timer', 'alerts']) {
  const cfg = displayCfgFor({ isData: false, widgetType: w });
  ok(`${w}: has a Display panel of its own (T1777)`,
     !!cfg.Cfg && cfg.Cfg.name !== 'TableDisplayCfg', cfg.Cfg && cfg.Cfg.name);
  ok(`${w}: the rail offers the chapter`,
     (NAV_AVAILABLE[w] || []).includes('view_display'), NAV_AVAILABLE[w]);
}

// The refusal that matters as much as the three above: `activity` gets NO
// Display chapter, because its only misplaced control went to Interactions and
// an empty chapter is the T1749 bug, not a tidier rail. Asserted so a later
// reader cannot "complete the set" by adding one.
ok('activity is deliberately WITHOUT a Display chapter (nothing would be in it)',
   !(NAV_AVAILABLE.activity || []).includes('view_display'), NAV_AVAILABLE.activity);
ok('...and without a widget entry in the map',
   displayCfgFor({ isData: false, widgetType: 'activity' }).Cfg.name === 'TableDisplayCfg',
   displayCfgFor({ isData: false, widgetType: 'activity' }).Cfg.name);

// The other half of the move: the Data chapter must no longer render what left.
const GONE = [
  ['Scanner/Config.jsx', ['ScannerLabelCfg', 'ScannerOnHitCfg']],
  ['Timer/Config.jsx', ['TimerUnitCfg']],
  ['AlertBoard/Config.jsx', ['AlertBoardBoardCfg']],
  ['Activity/Config.jsx', ['ActivityOpenRecordCfg']],
];
for (const [rel, exports_] of GONE) {
  const src = fs.readFileSync(path.join(SRC, 'widgets', rel), 'utf8');
  for (const ex of exports_) {
    // The EXPORT is asked of the module, not cut out of its text: a text slice
    // breaks the day the declaration moves, and the size ratchets are what move
    // it (check_harness_anchor, T1655). Only the second assertion reads source,
    // and it has to -- "the default export does not RENDER this" is a question
    // about one file's JSX, not about a value the module hands back.
    ok(`${rel}: exports ${ex} for the chapter that renders it`,
       typeof requireExport(path.join(SRC, 'widgets', rel), ex) === 'function');
    // the default export must not render it -- the export exists to be mounted
    // ELSEWHERE, and a widget rendering its own moved block would put it back in
    // Data Source without anyone editing the map.
    // The WHOLE file, not a slice after `export default function`. The slice was
    // the obvious way to ask "does the DEFAULT export render this", and it is an
    // anchor that breaks the day the declaration moves (check_harness_anchor,
    // T1655) -- while the stricter question needs no anchor at all: this module
    // defines the block for somebody ELSE to mount, so it must not render it
    // anywhere in itself.
    ok(`${rel}: does not render ${ex} itself -- it exports it to be mounted elsewhere`,
       !new RegExp('<' + ex + '\\b').test(src));
  }
}

// ── T1777 S2: two widgets that already HAD their chapters -- what moved is
// which chapter answers which question.
ok('chart: the rail now offers Grouping (T1777 S2)',
   (NAV_AVAILABLE.chart || []).includes('grouping'), NAV_AVAILABLE.chart);
{
  const chart = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'ChartDisplayCfg.jsx'), 'utf8');
  ok('chart: the Display component answers a `section`, like the pivot does',
     /section\s*=\s*'appearance'/.test(chart) && /section === 'grouping'/.test(chart));
  const panel = fs.readFileSync(path.join(SRC, 'components', 'WidgetConfigPanel.jsx'), 'utf8');
  // The dispatch is a MAP now, not a rung of the `if` ladder -- WidgetConfigPanel
  // sits on a size cap and T1776 already took one ladder out of it. Assert the
  // map entry, which is what actually routes the chapter.
  ok('chart: the Grouping chapter is routed to it',
     /GROUPING_CFG\s*=\s*\{[^}]*chart:/.test(panel));
  // Stacking stays in Display: it draws a split that already exists. Asserted so
  // a later tidy-up does not sweep it into Grouping "for consistency".
  const groupingHalf = chart.slice(chart.indexOf("section === 'grouping'"), chart.indexOf('  return ('));
  ok('chart: Stacking did NOT go to Grouping -- it draws an existing split',
     !/label="Stacking"/.test(groupingHalf));
}
{
  const stat = fs.readFileSync(path.join(SRC, 'widgets', 'StatTile', 'Config.jsx'), 'utf8');
  ok('stat: NumberFormatBlock is exported for the Display chapter',
     /export function NumberFormatBlock/.test(stat));
  ok('stat: the Data chapter no longer renders it',
     !/<NumberFormatBlock/.test(stat));
  const tabs = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'DisplayTabs.jsx'), 'utf8');
  ok('stat: the Display chapter does render it',
     /<NumberFormatBlock/.test(tabs));
}

// ── T1778: the chart answers "what number is this" in METRICS.
{
  const chart = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'ChartDisplayCfg.jsx'), 'utf8');
  const panel = fs.readFileSync(path.join(SRC, 'components', 'WidgetConfigPanel.jsx'), 'utf8');
  ok('chart: the rail offers Metrics (T1778)',
     (NAV_AVAILABLE.chart || []).includes('metrics'), NAV_AVAILABLE.chart);
  ok('chart: its Display component answers section=metrics',
     /section === 'metrics'/.test(chart));
  // Match on the DECLARATION LINE, not with `[^}]*` -- the map's values contain
  // `{...p}`, so a braces-excluding class stops at the first spread and reports
  // the second entry missing. That cost a run: the code was right, the regex was
  // reading half the line.
  const metricsLine = (panel.split('\n').find(l => l.includes('const METRICS_CFG')) || '');
  ok('chart: the Metrics chapter is routed to it, not to the pivot', /chart:/.test(metricsLine), metricsLine.slice(0, 90));
  ok('pivot keeps its own Metrics panel', /pivot:/.test(metricsLine));
  // The dispatch used to be UNCONDITIONAL -- `id==="metrics"` returned the
  // pivot's panel for any widget, safe only because no other rail listed
  // `metrics`. A guarantee held in another file is not a guarantee.
  ok('the metrics dispatch is no longer unconditional',
     !/if\(id==="metrics"\)\s*return <PivotDisplayCfg/.test(panel));

  // Slice each section by ITS OWN boundary, never by the order of the two.
  // The first version assumed metrics came before grouping; moving the metrics
  // block below two derivations (check_use_before_define asked for it) inverted
  // that order and turned four assertions red for a reason that had nothing to
  // do with the chapters. A test that depends on the order of two independent
  // blocks fails the first time either one legitimately moves.
  const sectionBody = (src, name) => {
    const at = src.indexOf(`section === '${name}'`);
    if (at < 0) return '';
    const rest = src.slice(at);
    // Both boundaries as SHAPES, not literals: the file writes `  return(`
    // without the space, so a literal '\n  return (' never matched and the
    // section body ran to end-of-file, swallowing the Display render it was
    // supposed to be compared against. Every assertion built on it then failed
    // for a reason unrelated to the chapters.
    const ends = [/\n  if \(section ===/, /\n  return\s*\(/]
      .map(re => { const m = re.exec(rest); return m ? m.index : -1; })
      .filter(i => i > 0);
    return ends.length ? rest.slice(0, Math.min(...ends)) : rest;
  };
  const metricsHalf = sectionBody(chart, 'metrics');
  ok('the metrics section body was actually found', metricsHalf.length > 100, 'len=' + metricsHalf.length);
  // The MAIN return, found by exact indentation on its own line. Neither
  // indexOf nor lastIndexOf on '  return (' works: the section early-returns
  // contain `    return (`, and two spaces is a SUBSTRING of four -- so indexOf
  // lands in the first section and lastIndexOf in the last one. Both were tried,
  // both cost a run, and both failed for a reason with nothing to do with the
  // chapters being asserted.
  const lines = chart.split('\n');
  // ...and the space before the paren is optional in this file (`  return(`),
  // which an exact string match missed. Match the SHAPE at that indentation.
  const mainAt = lines.reduce((acc, l, i) => (/^  return\s*\($/.test(l) ? i : acc), -1);
  ok('the main return was found by exact indentation', mainAt > 0, 'line=' + mainAt);
  const displayHalf = lines.slice(mainAt).join('\n');
  for (const m of ['Aggregate', 'Value field']) {
    ok(`chart: Metrics carries "${m}"`, metricsHalf.includes(`label="${m}"`));
    ok(`chart: Display no longer carries "${m}"`, !displayHalf.includes(`label="${m}"`));
  }
  // DRAWING stays put. Asserted so a later tidy-up does not follow the measure.
  for (const m of ['Y axis label', 'Y2 label', 'Y2 chart type', 'Legend']) {
    ok(`chart: "${m}" stayed in Display -- it draws, it does not measure`,
       displayHalf.includes(`label="${m}"`) && !metricsHalf.includes(`label="${m}"`));
  }
}

// ── T1801: every RICH entry must name a REAL page-widget type.
//
// `widgetType` reaches WidgetConfigPanel only from a page widget's `type`, and
// those come from widgets/registry.js. Two entries -- `calendar` and
// `record_detail` -- named VIEW types instead, so they were unreachable, and so
// were the two Config panels they pointed at. Dead code is cheap; a dead PANEL
// is not, because it looks like UI: one of those two put "Color by" and a second
// set of date fields into a setup review and generated work for a surface no
// user can open. This is the gate that stops a third one appearing.
{
  const panel = fs.readFileSync(path.join(SRC, 'components', 'WidgetConfigPanel.jsx'), 'utf8');
  const richLine = (panel.split('\n').find(l => l.includes('const RICH')) || '');
  ok('the RICH map was found', richLine.length > 40, richLine.slice(0, 60));
  const richKeys = [...richLine.matchAll(/(\w+):\s*\w+Cfg|(\w+):\s*\w+Config/g)]
    .map(m => m[1] || m[2]).filter(Boolean);
  ok('RICH parsed to something plausible', richKeys.length > 8, 'keys=' + richKeys.length);
  const reg = fs.readFileSync(path.join(SRC, 'widgets', 'registry.js'), 'utf8');
  const regBody = (/export const WIDGET_REGISTRY\s*=\s*\{([\s\S]*?)\n\};/.exec(reg) || [])[1] || '';
  const widgetTypes = new Set([...regBody.matchAll(/^  (\w+):\s*\{/gm)].map(m => m[1]));
  ok('the widget registry parsed', widgetTypes.size > 10, 'types=' + widgetTypes.size);
  const orphans = richKeys.filter(k => !widgetTypes.has(k));
  ok('every RICH entry names a real page-widget type (T1801)', orphans.length === 0,
     'unreachable: ' + JSON.stringify(orphans));
}

// -- T1806: the Display chapter has TWO dispatchers, and nothing connected them.
//
// A view mounted in a PAGE widget reaches its Display panel through the map
// (WidgetConfigPanel -> displayCfgFor). The SAME view mounted in a LINKED widget
// reaches it through a ternary ladder in LinkedWidgetConfig, where the map is
// only the FALLBACK (T1576). Change an entry in the map -- a different
// component, a new prop -- and the page panel changes while the linked one does
// not. Silently: both surfaces still render something, they just render
// something different.
//
// Measured at ZERO divergences of 12 on 2026-09-21, and that is the argument FOR
// writing it down rather than against it. This pins the state while it is still
// free to pin; without the gate "they agree" ages into "somebody thought so".
//
// Mutation control (run it, do not trust it): change `KanbanDisplayCfg` to
// `ListDisplayCfg` in either source and this block must fail naming kanban.
//
// WHY `fullBleed` IS NOT COMPARED, stated before anything is concluded: the map
// uses it to say "hand the PANEL's fullBleed flag to this component", and the
// linked panel holds no such flag to hand. Counting it would report divergence
// on entries that are correct. The comparison is the COMPONENT, plus the `props`
// the map actually declares.
{
  const LINKED = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'LinkedWidgetConfig.jsx'), 'utf8');
  // Sliced by SHAPE at both ends: the opening anchor is the tab's own id, the
  // closing one is simply the NEXT tab, whichever it happens to be. Naming the
  // next tab ('colors') would break this the day the tabs are reordered, for a
  // reason with nothing to do with the chapters (check_harness_anchor, T1655).
  const from = LINKED.indexOf("if (id === 'view_display')");
  const to = LINKED.indexOf("if (id === '", from + 10);
  const ladder = from >= 0 && to > from ? LINKED.slice(from, to) : '';
  ok('T1806: the linked view_display ladder was sliced out of the source',
     ladder.length > 500, 'len=' + ladder.length);

  const arms = [...ladder.matchAll(/viewType === '(\w+)' \?/g)].map((m) => ({ type: m[1], at: m.index }));
  ok('T1806: the ladder parsed to a plausible set of arms', arms.length >= 7, arms.map((a) => a.type));

  // Ladder-only BY DESIGN: `master_detail` is a linked-only view. It has no map
  // entry and needs none -- the page panel never offers it the chapter, which
  // test_display_cfg_map.cjs asserts at that panel's own source. Named here so
  // it stays an exception somebody chose, not a divergence nobody saw.
  const LADDER_ONLY = new Set(['master_detail']);

  for (let i = 0; i < arms.length; i++) {
    const { type, at } = arms[i];
    const body = ladder.slice(at, i + 1 < arms.length ? arms[i + 1].at : ladder.length);
    const tail = body.slice(body.indexOf('?') + 1);
    const comp = (/<(\w+)/.exec(tail) || [])[1];
    const fromMap = displayCfgFor({ isData: true, viewType: type });
    if (LADDER_ONLY.has(type)) {
      ok(`T1806: '${type}' is ladder-only, and the map deliberately has no entry`,
         fromMap.Cfg.name === 'TableDisplayCfg', fromMap.Cfg.name);
      continue;
    }
    ok(`T1806: '${type}' -- the linked ladder and the map name the SAME component`,
       !!comp && comp === fromMap.Cfg.name, { ladder: comp, map: fromMap.Cfg.name });
    // `props` ride with the map entry (viewDisplayCfgs/index.js says so in
    // words), so an arm the ladder writes out by hand has to write the same
    // ones. Today that is the pivot's `section`.
    for (const [k, v] of Object.entries(fromMap.props || {})) {
      ok(`T1806: '${type}' -- the ladder passes ${k}="${v}", as the map declares`,
         new RegExp(k + '=["{\\s]*[\'"]?' + v).test(tail), tail.slice(0, 140));
    }
  }

  // The control for the paragraph above: record_detail DOES carry fullBleed in
  // the map while its ladder arm passes none, and the two are still called
  // equal. If this ever goes false the exemption has quietly stopped being
  // needed, and the comment explaining it has quietly stopped being true.
  ok('T1806: fullBleed really is a map-only concern (record_detail carries it, the ladder does not)',
     displayCfgFor({ isData: true, viewType: 'record_detail' }).fullBleed === true
       && !/fullBleed/.test(ladder.slice(ladder.indexOf("viewType === 'record_detail'"))),
     'map=' + displayCfgFor({ isData: true, viewType: 'record_detail' }).fullBleed);

  // Every type the ladder does NOT name is identical by CONSTRUCTION -- the last
  // arm calls displayCfgFor. That is the entire guarantee for tree, scheduler,
  // matrix and route, and it is one edit away from being lost: put a component
  // there instead and four types diverge with nothing to show for it.
  ok('T1806: the ladder\'s final arm still falls through to displayCfgFor',
     /displayCfgFor\(\{\s*isData:\s*true,\s*viewType\s*\}\)/.test(ladder), ladder.slice(-200));

  // ...and between the named arms and that fall-through, every renderable view
  // type is covered. The list is READ from viewTypes.js, never restated -- a
  // restated list would confirm this test against its own vocabulary.
  const VT = fs.readFileSync(path.join(SRC, 'widgets', 'viewTypes.js'), 'utf8');
  const allViews = [...VT.matchAll(/\{\s*type:\s*'(\w+)'/g)].map((m) => m[1]);
  ok('T1806: viewTypes.js parsed', allViews.length >= 11, 'types=' + allViews.length);
  const named = new Set(arms.map((a) => a.type));
  for (const t of allViews) {
    if (named.has(t) || t === 'table') continue;   // 'table' IS the default
    ok(`T1806: '${t}' is unnamed by the ladder, so it must reach a real panel through the map`,
       displayCfgFor({ isData: true, viewType: t }).Cfg.name !== 'TableDisplayCfg',
       displayCfgFor({ isData: true, viewType: t }).Cfg.name);
  }
}

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
