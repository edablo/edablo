#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_lead_expand_icon.cjs -- T1945.
 * When a table widget allows opening a record (allowEnlarge), the lead column
 * carries an expand button next to the checkbox / row number: hidden at rest,
 * shown on row hover, always on touch (the maintainer 2026-10-20). It used to show only on
 * hover of the first data cell (lost on a thumbnail, absent on a phone).
 * The lead column widens for it, and header, body, footer, table width and the
 * frozen-column offsets all read ONE width (leadColWidth), so they stay aligned.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'components');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const { requireExport } = require('./src_module.cjs');
const leadColWidth = requireExport(path.join(SRC, 'table', 'tableHelpers.jsx'), 'leadColWidth');
ok('no lead column -> 0', leadColWidth(false, true) === 0);
ok('lead column without expand -> 36 (unchanged)', leadColWidth(true, false) === 36);
ok('lead column with expand -> wider, room for the icon', leadColWidth(true, true) === 56);
// T2085: a table drawn as a tree adds its chevron slot on top -- the SAME helper, a third argument.
ok('hierarchy adds the chevron + outline-number slot (36 -> 76, 56 -> 96)', leadColWidth(true, false, true) === 76 && leadColWidth(true, true, true) === 96);
ok('hierarchy never conjures a lead column of its own', leadColWidth(false, true, true) === 0);
const body = fs.readFileSync(path.join(SRC, 'table', 'TableBody.jsx'), 'utf8');
const head = fs.readFileSync(path.join(SRC, 'table', 'HeaderRow.jsx'), 'utf8');
const foot = fs.readFileSync(path.join(SRC, 'table', 'TableFooter.jsx'), 'utf8');
const grid = fs.readFileSync(path.join(SRC, 'TableGrid.jsx'), 'utf8');
const frz = fs.readFileSync(path.join(SRC, 'table', 'useColumnFreeze.js'), 'utf8');
const helpers = fs.readFileSync(path.join(SRC, 'table', 'tableHelpers.jsx'), 'utf8');
// T2295: further props (the translated label) may follow; what is pinned is the gate --
// rendered on allowEnlarge alone, hover only passed in, never wrapped in a hover condition.
ok('expand button rendered whenever allowEnlarge (not gated on hover)', /\{allowEnlarge && <LeadExpandButton hovered=\{_isRowHovered\} onOpen=\{\(\) => handleEnlargeRow\(_rowId\)\}(?: [a-zA-Z]+=\{[a-zA-Z]+\})* \/>\}/.test(body));
ok('it opens the record and does not toggle the row selection', /onClick=\{e => \{ e\.stopPropagation\(\); onOpen\(\); \}\}/.test(helpers));
ok('hidden at rest, shown on row hover, always on touch', /hovered \? 'opacity-100' : 'opacity-0 \[@media\(hover:none\)\]:opacity-100'/.test(helpers));
ok('it sits beside the checkbox (selection branch untouched)', /canSelect \? \(<span data-row-select-box[^>]*>\{_isRowSelected\?<CheckSquare/.test(body));
// T2044: only the square toggles the selection; the rest of the lead cell is a row click.
ok('T2494: a button for the selected rows brings the boxes by itself', /const canSelect = allowCopy \|\| allowDelete \|\| allowBulkEdit \|\| selectionButtonsOf\(selectionButtons\)\.length > 0;/.test(grid));
ok('T2044: selection toggles only when the click lands in data-row-select-box', /canSelect && e\.target\?\.closest\?\.\('\[data-row-select-box\]'\)/.test(body));
ok('T2044: elsewhere in the lead cell -> open the record when allowed', /\} else if \(allowEnlarge\) \{ handleEnlargeRow\(_rowId\); \}/.test(body));
ok('T2044: hit box 22 px, 32 px on touch', /minWidth:_touchUI\?32:22,height:_touchUI\?32:22/.test(body));
ok('the old hover-only icon replacing the row number is gone', !/allowEnlarge&&_isRowHovered\?<Maximize2/.test(body));
ok('body lead cell width from the shared helper', /data-row-select-cell style=\{\{width:leadColWidth\(hasLeadCol, allowEnlarge, treeOn\)/.test(body));
ok('header lead cell width from the shared helper', /const _thSt = \{width:leadColWidth\(hasLeadCol, allowEnlarge, treeOn\)/.test(head));
ok('footer lead cell width passed in', /<td style=\{\{ width: leadW,/.test(foot) && /leadW=\{leadColWidth\(hasLeadCol, allowEnlarge, treeOn\)\}/.test(grid));
ok('table width uses the same helper (no phantom 36)', (grid.match(/leadColWidth\(hasLeadCol, allowEnlarge, treeOn\)/g) || []).length >= 5 && !/leadColWidth\(hasLeadCol, allowEnlarge\)/.test(grid) && !/hasLeadCol \? 36/.test(grid));
ok('frozen columns start after the real lead width', /const checkboxW = leadW \?\? \(hasLeadCol \? 36 : 0\);/.test(frz) && /leadW: leadColWidth\(hasLeadCol, allowEnlarge, treeOn\)/.test(grid));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
