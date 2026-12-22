#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_widget_format.cjs
 * Regression guard for the canvas format clipboard — T1246.
 * Run: node frontend/scripts/test_widget_format.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/widgetFormat.js -> pickWidgetFormat, applyableWidgetFormat,
 *                                formatTypeKey, formatBase
 *
 * Why this file exists at all: before T1246 neither format clipboard had a single
 * test, which is how a six-name deny-list survived fourteen months of widget
 * growth while the widget set outgrew it. The assertions below are the boundary
 * itself -- content, data, behaviour and access on one side, look on the other --
 * so a future key added to the wrong list fails here instead of on a tenant.
 *
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/widgetFormat.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const {
  UNIVERSAL_FMT_KEYS, TYPE_FMT_KEYS, NESTED_FMT_KEYS, isProgressBar,
  formatTypeKey, formatBase, pickWidgetFormat, applyableWidgetFormat,
} = new Function(code + NL +
  'return {UNIVERSAL_FMT_KEYS, TYPE_FMT_KEYS, NESTED_FMT_KEYS, isProgressBar, formatTypeKey, formatBase, pickWidgetFormat, applyableWidgetFormat};')();

let failed = 0;
function ok(cond, msg) {
  if (cond) { console.log('  ok  ' + msg); return; }
  failed++; console.log('  FAIL ' + msg);
}

// A stat tile carrying one of everything: look, words, binding, actions, access.
const STAT = {
  // look — must travel
  headingSize: 'lg', textSize: 'xl', align: 'center', frameStyle: 'card',
  bgColor: 'indigo', decimals: 0, separator: 'space', prefix: '', suffix: ' PLN',
  titleMode: 'visible', descriptionMode: 'visible',
  colorRules: [{ id: 'a', operator: '=', value: '0', color: '#22c55e', applyBg: true },
               { id: 'otherwise', operator: 'otherwise', color: '#ef4444', applyBg: true }],
  drillWidthPx: 720,
  // words — must NOT travel
  title: 'Sprzet w wynajmie', description: 'Ile sztuk jest u klientow',
  titleIcon: 'Truck', descriptionIcon: 'Info', subtitle: 'legacy',
  // binding — must NOT travel
  tableId: 862, field: 'field_11714', aggregation: 'count_records',
  multiAgg: { sources: {} }, where: "x='1'", _fieldLabel: 'Ilosc',
  // actions — must NOT travel
  onClick: { action: 'filtered_list' }, statJump: { enabled: true, pageId: 'p1' },
  print: true, drillWidthResizable: true, toolbarConfig: { showLink: true },
  // access — must NOT travel, in every shape it is written in
  ownerOnly: true, visibleTo: ['role2'], visibleWhen: { op: '=', value: 1 },
  onClickPerms: { visibleTo: ['role1'] }, statJumpPerms: { ownerOnly: true },
  pdf: { visibleTo: ['role3'] },
};

console.log('format travels:');
const picked = pickWidgetFormat(STAT, 'stat');
for (const k of ['headingSize', 'textSize', 'align', 'frameStyle', 'bgColor',
                 'decimals', 'separator', 'suffix', 'titleMode', 'descriptionMode',
                 'colorRules', 'drillWidthPx']) {
  ok(k in picked, k + ' is carried');
}
ok(picked.colorRules[0].value === '0', 'conditional colours keep their thresholds');
ok(picked.colorRules[1].operator === 'otherwise', "the 'otherwise' sentinel rule survives");

console.log(NL + 'content never travels (the maintainer 2026-08-29):');
for (const k of ['title', 'description', 'subtitle', 'titleIcon', 'descriptionIcon']) {
  ok(!(k in picked), k + ' stays with the target');
}

console.log(NL + 'data binding never travels:');
for (const k of ['tableId', 'field', 'aggregation', 'multiAgg', 'where', '_fieldLabel']) {
  ok(!(k in picked), k + ' stays with the target');
}

console.log(NL + 'behaviour never travels:');
for (const k of ['onClick', 'statJump', 'print', 'drillWidthResizable', 'toolbarConfig']) {
  ok(!(k in picked), k + ' stays with the target');
}

console.log(NL + 'access never travels, in every shape it is written in:');
// OP_PERM_KEYS is the runtime gate list, NOT the register of role gates: link/unlink
// and the stat tile's own gates sit outside it, and the PDF gate is not even named
// *Perms (it is pdf.visibleTo). An allow-list has to hold for all of them.
for (const k of ['ownerOnly', 'visibleTo', 'visibleWhen', 'onClickPerms', 'statJumpPerms', 'pdf']) {
  ok(!(k in picked), k + ' stays with the target');
}

console.log(NL + 'paste PAINTS, it does not merge:');
const plain = pickWidgetFormat({ headingSize: 'sm' }, 'stat');   // a source with no colours
const onto = applyableWidgetFormat(plain, 'stat', 'stat');
ok('colorRules' in onto, 'an allow-listed key the SOURCE lacks is still written...');
ok(onto.colorRules === undefined, '...as undefined, so the target loses its colours');
ok(onto.headingSize === 'sm', 'and the key the source has arrives');
const back = applyableWidgetFormat(picked, 'stat', 'stat');
ok(Array.isArray(back.colorRules) && back.colorRules.length === 2, 'the other direction still delivers the colours');

console.log(NL + 'type-specific format is gated on the type, universal is not:');
const tableFmt = pickWidgetFormat({ rowHeight: 'M', gridLinesV: true, headingSize: 'lg' }, 'table');
const ontoKanban = applyableWidgetFormat(tableFmt, 'table', 'kanban');
ok(ontoKanban.headingSize === 'lg', 'universal keys cross view types');
ok(!('rowHeight' in ontoKanban), "a table's row height is not written onto a kanban");
const ontoTable = applyableWidgetFormat(tableFmt, 'table', 'table');
ok(ontoTable.rowHeight === 'M', 'and it does arrive on another table');

console.log(NL + 'excluded keys take their contents with them:');
// T1244 group chips carry a nested colorRules of their own, bound to a fieldId.
// The allow-list is top-level only, so nothing inside an excluded key can travel.
const withChips = pickWidgetFormat({
  rowHeight: 'S',
  groupChips: [{ id: 'c1', fieldId: 'field_99', agg: 'sum', colorRules: [{ id: 'r', operator: '>', value: '10' }] }],
}, 'table');
ok(!('groupChips' in withChips), 'groupChips does not travel');
ok(!('colorRules' in withChips), 'and its nested colorRules cannot arrive on its own');

console.log(NL + 'the type key follows the envelope:');
ok(formatTypeKey({ type: 'stat', config: {} }) === 'stat', 'a flat widget speaks its widget type');
ok(formatTypeKey({ type: 'data', views: [{ type: 'kanban', typeConfig: {} }] }) === 'kanban',
   'an envelope widget speaks its default VIEW type');
ok(formatBase({ type: 'data', views: [{ type: 'table', typeConfig: { rowHeight: 'L' } }] }).rowHeight === 'L',
   'and its format is read from that view');

console.log(NL + 'T2209 Progress bar: its look travels bar -> bar, what it counts does not:');
// Source: "No data: Show", thin, label percent, legend hidden. Target: "No data: Hide",
// thick, its own roles / sort / colours / status field.
const BAR_SRC = {
  chartType: 'progress', legend: 'hidden', hideWhenEmpty: undefined,
  progress: { label: 'percent', thickness: 'thin', roles: { Done: 'done' }, sort: 'remaining' },
  x: { fieldId: 'f_proj' }, group: { fieldId: 'f_status' }, colors: { Done: '#0a0' },
};
const BAR_DST = {
  chartType: 'progress', legend: 'bottom', hideWhenEmpty: true,
  progress: { label: 'count', thickness: 'thick', roles: { Closed: 'done', Cancelled: 'skip' }, sort: 'options' },
  x: { fieldId: 'f_status2' }, group: null, colors: { Closed: '#f00' },
};
const barFmt = pickWidgetFormat(BAR_SRC, 'chart');
ok(isProgressBar(BAR_SRC) && !isProgressBar({ chartType: 'bar' }), 'a progress bar is told from a plain chart');
ok('hideWhenEmpty' in barFmt, 'No data (hideWhenEmpty) is carried, even unset (paint)');
ok(barFmt.progress && barFmt.progress.label === 'percent' && barFmt.progress.thickness === 'thin', 'label and thickness are carried');
ok(!('roles' in barFmt.progress) && !('sort' in barFmt.progress), 'roles and bar order are not in the carried progress');
// T2211: the legend layout is look, so it travels like label and thickness.
const barLayoutSrc = { ...BAR_SRC, progress: { ...BAR_SRC.progress, legendLayout: 'column' } };
const barLayoutFmt = pickWidgetFormat(barLayoutSrc, 'chart');
ok(barLayoutFmt.progress && barLayoutFmt.progress.legendLayout === 'column', 'legendLayout is carried');
const layoutPainted = applyableWidgetFormat(barLayoutFmt, 'chart', 'chart', BAR_DST);
ok(layoutPainted.progress.legendLayout === 'column' && layoutPainted.progress.roles.Closed === 'done', 'legendLayout arrives, the target roles survive');
ok(!('x' in barFmt) && !('group' in barFmt) && !('colors' in barFmt), 'status field, one-bar-per and colours are not carried');
const painted = applyableWidgetFormat(barFmt, 'chart', 'chart', BAR_DST);
ok('hideWhenEmpty' in painted && painted.hideWhenEmpty === undefined, 'No data on the target is reset to Show');
ok(painted.legend === 'hidden', 'legend arrives');
ok(painted.progress.label === 'percent' && painted.progress.thickness === 'thin', 'label and thickness arrive');
ok(painted.progress.roles.Closed === 'done' && painted.progress.roles.Cancelled === 'skip' && painted.progress.sort === 'options',
   "the target's own roles and bar order survive the merge");
ok(!('x' in painted) && !('group' in painted) && !('colors' in painted), 'x / group / colours of the target are not written');
const plainChart = { chartType: 'bar', stacking: 'stacked' };
const barOnChart = applyableWidgetFormat(barFmt, 'chart', 'chart', plainChart);
ok(!('chartType' in barOnChart) && !('progress' in barOnChart), 'a bar never turns a plain chart into a bar');
const chartOnBar = applyableWidgetFormat(pickWidgetFormat(plainChart, 'chart'), 'chart', 'chart', BAR_DST);
ok(!('chartType' in chartOnBar) && !('progress' in chartOnBar), 'a plain chart never turns a bar into a chart');
const noBase = applyableWidgetFormat(barFmt, 'chart', 'chart');
ok(!('progress' in noBase), 'without the target config nothing nested is written');
ok(!('progress' in applyableWidgetFormat(barFmt, 'chart', 'table', BAR_DST)), 'and never onto another view type');

console.log(NL + (failed ? 'FAIL: ' + failed + ' assertion(s)' : 'PASS test_widget_format'));
process.exit(failed ? 1 : 0);
