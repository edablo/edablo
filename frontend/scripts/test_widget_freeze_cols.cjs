#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_widget_freeze_cols.cjs -- T1941: a table widget's designer setting
// "Freeze columns" (typeConfig.frozenCols, 0..3) reaches the freeze hook and
// pins on every viewport; 0 / absent keeps the old narrow-only pin.
'use strict';
const path = require('path');
const fs = require('fs');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const HOOK = path.join(SRC, 'components', 'table', 'useColumnFreeze.js');
const norm = requireExport(HOOK, 'normFrozenCols');
const MAX = requireExport(HOOK, 'MAX_DESIGN_FROZEN');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

ok(MAX === 6, 'designer cap is 6 columns (shared with the auto cap)', MAX);
for (const [inp, want] of [[undefined, 0], [null, 0], ['', 0], [0, 0], [1, 1], ['2', 2], [3, 3], [5, 5], [6, 6], [9, 6], [-1, 0], ['x', 0]]) {
  ok(norm(inp) === want, 'normFrozenCols(' + JSON.stringify(inp) + ') = ' + want, norm(inp));
}

const hook = fs.readFileSync(HOOK, 'utf8');
ok(/const freezeOn = isRaw \|\| designFrozen > 0 \|\| \(stickyFirstCol && narrow\);/.test(hook),
   'a designer freeze turns pinning on regardless of viewport; 0 keeps the narrow-only pin');
ok(/if \(!isRaw\) setFrozenColsCount\(Math\.max\(1, designFrozen\)\)/.test(hook), 'widget count follows the config; Raw Data keeps its own');
ok(/cumLeft \+= \(colSize\?\.\(colId\) \?\? columnSizing\[colId\] \?\? 150\)/.test(hook) && /colSize: \(id\) => table\.getColumn\(id\)\?\.getSize\(\)/.test(fs.readFileSync(path.join(SRC, 'components', 'TableGrid.jsx'), 'utf8')),
   'frozen offsets use the DRAWN column width (min-width clamp), not the saved one');
ok(/persist = isRaw/.test(hook), 'only Raw Data persists to edablo_freeze_* (widgets never write localStorage)');

const grid = fs.readFileSync(path.join(SRC, 'components', 'TableGrid.jsx'), 'utf8');
ok(/frozenCols = 0,/.test(grid) && /tableId, isRaw, stickyFirstCol, frozenCols, onFrozenColsChange, colsReady,/.test(grid), 'TableGrid takes frozenCols and hands it to the hook');
const tw = fs.readFileSync(path.join(SRC, 'widgets', 'Table', 'index.jsx'), 'utf8');
ok(/frozenCols=\{config\.frozenCols\}/.test(tw), 'the table widget passes the view config value');
const cfg = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'viewDisplayCfgs', 'GridChromeCfg.jsx'), 'utf8');
ok(/Freeze columns/.test(cfg) && /ch\(\{ frozenCols:/.test(cfg) && /type="number"/.test(cfg), 'designer panel: a number field writing frozenCols');
// T1941 round 2 (the maintainer): the column header is the natural place -- "Freeze up to here" / unfreeze
// write the SAME view value; Raw Data keeps its per-browser count.
ok(/if \(!isRaw && onFrozenColsChange\) \{ onFrozenColsChange\(normFrozenCols\(newCount\)\); return; \}/.test(hook), 'header "Freeze up to here" writes the view value (capped)');
ok(/if \(!isRaw && onFrozenColsChange\) \{ onFrozenColsChange\(0\); return; \}/.test(hook), 'header unfreeze clears the view value');
ok(/onFrozenColsChange=\{onTypeConfigChange \? \(n\) => onTypeConfigChange\(\{ frozenCols: n \|\| undefined \}\) : null\}/.test(tw), 'widget wires the header to its view typeConfig');
const modals = fs.readFileSync(path.join(SRC, 'components', 'table', 'TableGridModals.jsx'), 'utf8');
ok(/onSetFreezeUpToHere=\{canEditFreeze \? setFreezeUpToHere : null\}/.test(modals), 'header menu offers freezing wherever the view can be edited, not only in Raw Data');
const wf = fs.readFileSync(path.join(SRC, 'utils', 'widgetFormat.js'), 'utf8');
ok(/table: \[[^\]]*'frozenCols'/.test(wf), 'format painter carries frozenCols with the other grid presentation keys');

console.log('test_widget_freeze_cols: ' + pass + ' passed, ' + fails.length + ' failed');
for (const f of fails) console.log('  FAIL: ' + f);
process.exit(fails.length ? 1 : 0);
