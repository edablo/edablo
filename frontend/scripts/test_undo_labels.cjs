#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_undo_labels.cjs
 * Regression guard for the undo-history STEP LABELS — T1279.
 * Run: node frontend/scripts/test_undo_labels.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/undoLabels.js (+ the real src/utils/cellText.js it reduces rows with)
 * Asserts:
 *   - a settings change is named by the AREA that actually differs, at every
 *     depth the widget keeps state (config, envelope shared, view, typeConfig);
 *   - two areas are both named, three or more collapse to "Settings", and an
 *     identical before/after yields NO step name at all (nothing changed);
 *   - `group` means Chart on a config and Grouping on an envelope view — the
 *     one key whose meaning depends on where it sits;
 *   - drag/resize tells a move from a resize and names the widgets that moved;
 *   - a batch names two objects and counts the rest, keeping the full list for
 *     the row tooltip;
 *   - a row is named by the first NON-EMPTY column value, through Baserow's
 *     array/object cell shapes, truncated so a menu row cannot be blown open;
 *   - widgets are found through sections (v3 pages), not just a flat view layout.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const strip = (s) => s
  .split(NL).filter(l => !/^\s*import\s/.test(l)).join(NL)
  .replace(/export default[^;]*;/g, '')
  .replace(/export (function|const)/g, '$1');

const code = 'const locationText = () => "";' + NL
  + strip(fs.readFileSync(path.join(SRC, 'utils/checklist.js'), 'utf8')) + NL   // T701: cellText reads it
  + strip(fs.readFileSync(path.join(SRC, 'utils/cellText.js'), 'utf8')) + NL
  + strip(fs.readFileSync(path.join(SRC, 'utils/undoLabels.js'), 'utf8'));

const {
  humanType, widgetName, namesPhrase, stepMeta, widgetArea, widgetEditStep,
  batchStep, layoutOf, findWidget, widgetNames, sectionName, widgetEditLabel,
  movedStep, rowTitle, rowsStep,
} = new Function(code + NL + 'return { humanType, widgetName, namesPhrase, stepMeta, widgetArea, widgetEditStep, batchStep, layoutOf, findWidget, widgetNames, sectionName, widgetEditLabel, movedStep, rowTitle, rowsStep };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

// ── naming a widget ─────────────────────────────────────────────────────────
eq('type humanised', humanType('section_header'), 'Section header');
eq('data type is the Table alias', humanType('data'), 'Table');
eq('title wins', widgetName({ type: 'table', config: { title: 'Zlecenia' } }), 'Zlecenia');
eq('view name when untitled', widgetName({ type: 'table', config: {}, views: [{ name: 'Open' }] }), 'Open');
eq('type when nothing else', widgetName({ type: 'table', config: {} }), 'Table');
eq('one name', namesPhrase(['A']), 'A');
eq('two names', namesPhrase(['A', 'B']), 'A, B');
eq('four names count the rest', namesPhrase(['A', 'B', 'C', 'D']), 'A, B +2');
eq('blank names drop out', namesPhrase(['A', '', null]), 'A');
eq('label object normalises', stepMeta({ label: 'X', op: 'move' }), { label: 'X', op: 'move' });
eq('label string normalises', stepMeta(''), { label: 'Edit', op: null });

// ── which area changed ──────────────────────────────────────────────────────
const W = { id: 'w1', type: 'table', config: { title: 'Zlecenia' }, shared: { tableId: 7, developerFilter: null },
  views: [{ viewId: 'v', name: 'All', type: 'table', sort: [], group: [], typeConfig: { rowHeight: 'S' } }] };
const clone = (o) => JSON.parse(JSON.stringify(o));
const withCfg = (k, v) => { const c = clone(W); c.config[k] = v; return c; };
const withView = (k, v) => { const c = clone(W); c.views[0][k] = v; return c; };
const withTc = (k, v) => { const c = clone(W); c.views[0].typeConfig[k] = v; return c; };

eq('nothing changed', widgetArea(W, clone(W)), null);
eq('columns', widgetArea(W, withCfg('columns', { f1: {} })), 'Columns');
eq('height', widgetArea(W, withCfg('heightCap', 320)), 'Height');
eq('buttons', widgetArea(W, withCfg('buttons', [{ id: 'b' }])), 'Buttons');
eq('developer filter is Filter', widgetArea(W, (() => { const c = clone(W); c.shared.developerFilter = 'x'; return c; })()), 'Filter');
eq('data source', widgetArea(W, (() => { const c = clone(W); c.shared.tableId = 9; return c; })()), 'Data source');
eq('view sort is Sorting', widgetArea(W, withView('sort', [{ f: 1 }])), 'Sorting');
eq('view group is Grouping', widgetArea(W, withView('group', [{ f: 1 }])), 'Grouping');
eq('config group is Chart', widgetArea(W, withCfg('group', 'field_9')), 'Chart');
eq('typeConfig row height', widgetArea(W, withTc('rowHeight', 'L')), 'Row height');
eq('typeConfig tabs', widgetArea(W, withTc('userTabs', [{ id: 't' }])), 'Filter tabs');
// the drag-the-bottom-edge path writes BOTH keys into typeConfig; an envelope
// widget must still say Height, not fall through to "Settings"
eq('typeConfig height (drag resize)', widgetArea(W, (() => { const c = withTc('heightCap', 320); c.views[0].typeConfig.autoHeight = false; return c; })()), 'Height');
eq('typeConfig group is Grouping', widgetArea(W, withTc('group', 'field_9')), 'Grouping');
// a pivot keeps its whole vertical axis under `rows`, written by TWO chapters of
// the setup -- the sub-key decides which one the step is named after
eq('pivot rows.group is Grouping', widgetArea(W, withTc('rows', { group: [{ fieldId: 'f1' }] })), 'Grouping');
eq('pivot rows.<other> is Rows', widgetArea(W, withTc('rows', { showTotals: true })), 'Rows');
eq('view access is Permissions', widgetArea(W, (() => { const c = clone(W); c.viewAccess = { role1: true }; return c; })()), 'Permissions');
eq('two areas are both named', widgetArea(W, (() => { const c = withCfg('columns', {}); c.views[0].sort = [{ f: 1 }]; return c; })()), 'Columns, Sorting');
eq('three areas collapse', widgetArea(W, (() => { const c = withCfg('columns', {}); c.views[0].sort = [{ f: 1 }]; c.config.buttons = []; return c; })()), 'Settings');
eq('unknown key is Settings', widgetArea(W, withCfg('somethingNew', 1)), 'Settings');

eq('step names area then widget', widgetEditStep(W, withCfg('columns', {})), { label: 'Columns — Zlecenia', op: 'columns' });
eq('step falls back to Settings', widgetEditStep(W, withCfg('zzz', 1)), { label: 'Settings — Zlecenia', op: 'settings' });
// a rename coalesces per keystroke and the burst keeps the FIRST label, so the
// name must come from BEFORE the edit -- otherwise it reads "Title — T"
eq('a rename keeps the old name', widgetEditStep(W, withCfg('title', 'T')), { label: 'Title — Zlecenia', op: 'title' });

// ── batches ─────────────────────────────────────────────────────────────────
eq('batch of two keeps no tooltip', batchStep('Deleted', ['A', 'B'], 'remove'), { label: 'Deleted A, B', op: 'remove', full: null });
eq('batch of four carries the full list', batchStep('Deleted', ['A', 'B', 'C', 'D'], 'remove'),
  { label: 'Deleted A, B +2', op: 'remove', full: 'A, B, C, D' });

// ── finding widgets on a v3 (sectioned) page ────────────────────────────────
const CFG = { views: [{ id: 'v1', sections: [
  { id: 's1', header: { title: 'Podsumowanie' }, body: { kind: 'composer', layout: [
    { id: 'w1', type: 'table', config: { title: 'Zlecenia' } },
    { id: 'w2', type: 'stat', config: { title: 'Statystyka biura' } }] } },
  { id: 's2', header: {}, body: { kind: 'full_bleed', widget: { id: 'w3', type: 'chart', config: { title: 'Trend' } } } },
] }] };
eq('view layout flattens sections', layoutOf(CFG, 'v1').map(w => w.id), ['w1', 'w2', 'w3']);
eq('section layout is scoped', layoutOf(CFG, 'v1', 's1').map(w => w.id), ['w1', 'w2']);
eq('widget found inside a section', widgetName(findWidget(CFG, 'v1', 'w2')), 'Statystyka biura');
eq('full-bleed widget found too', widgetName(findWidget(CFG, 'v1', 'w3')), 'Trend');
eq('names in layout order', widgetNames(CFG, 'v1', ['w2', 'w1']), ['Zlecenia', 'Statystyka biura']);
eq('section title', sectionName(CFG, 'v1', 's1'), 'Podsumowanie');
eq('untitled section falls back to position', sectionName(CFG, 'v1', 's2'), 'Section 2');
eq('deferred label names the area', widgetEditLabel('v1', 'w1')(CFG, (() => {
  const c = clone(CFG); c.views[0].sections[0].body.layout[0].config.filters = [{ f: 1 }]; return c;
})()), { label: 'Filter — Zlecenia', op: 'filter' });

// ── drag / resize ───────────────────────────────────────────────────────────
const L = [{ id: 'w1', x: 0, y: 0, w: 12, h: 8, config: { title: 'Zlecenia' } },
           { id: 'w2', x: 12, y: 0, w: 12, h: 8, config: { title: 'Statystyka biura' } }];
eq('a move names the moved widget', movedStep(L, [{ ...L[0], y: 8 }, L[1]]), { label: 'Moved — Zlecenia', op: 'move' });
eq('a resize outranks a move', movedStep(L, [{ ...L[0], h: 12 }, { ...L[1], y: 12 }]), { label: 'Resized — Zlecenia', op: 'resize' });
eq('nothing moved keeps the old wording', movedStep(L, L.map(w => ({ ...w }))), { label: 'Move/resize', op: 'move' });
eq('new widgets are not "moved"', movedStep(L, [...L, { id: 'w9', x: 0, y: 20, w: 4, h: 4 }]), { label: 'Move/resize', op: 'move' });

// ── naming a row ────────────────────────────────────────────────────────────
const KEYS = ['Numer', 'Klient', 'Status'];
eq('first column value', rowTitle({ Numer: 'ZAM/2026/0143', Klient: 'X' }, KEYS), 'ZAM/2026/0143');
eq('empty first column falls through', rowTitle({ Numer: '', Klient: 'Kowalski' }, KEYS), 'Kowalski');
eq('link cell reduces to its label', rowTitle({ Numer: [{ id: 1, value: 'ZAM/9' }] }, KEYS), 'ZAM/9');
eq('select cell reduces to its value', rowTitle({ Numer: { id: 3, value: 'Nowe', color: 'red' } }, KEYS), 'Nowe');
eq('blank row has no name', rowTitle({ Numer: null, Klient: '', Status: null }, KEYS), '');
eq('long value is cut', rowTitle({ Numer: 'x'.repeat(60) }, KEYS).length, 40);
eq('single row step', rowsStep('Deleted', ['ZAM/1'], 1, 'row-delete'), { label: 'Deleted row ZAM/1', op: 'row-delete' });
eq('single unnamed row step', rowsStep('Deleted', [], 1, 'row-delete'), { label: 'Deleted row', op: 'row-delete' });
eq('batch row step', rowsStep('Deleted', ['ZAM/1', 'ZAM/2', 'ZAM/3'], 3, 'row-delete'),
  { label: 'Deleted 3 rows: ZAM/1, ZAM/2 +1', op: 'row-delete' });
eq('batch without names', rowsStep('Added', [], 4, 'row-add'), { label: 'Added 4 rows', op: 'row-add' });

console.log(NL + (fail ? 'FAIL' : 'OK') + '  ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
