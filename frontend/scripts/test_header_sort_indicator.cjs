#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_header_sort_indicator.cjs -- T1932 (variant C).
 *
 * The sort arrow sat on the header cell's left edge at mid height and covered
 * the column name ("↓Data", the maintainer 2026-10-19). Variant C, picked from a mockup:
 * the indicator lives UNDER the name -- chevron centred, 2px bar across the full
 * width at the bottom; level 1 accent + light cell tint, level 2+ grey; every
 * column of a sortable table reserves the band so the header never jumps.
 *
 * Guarded: nothing of the indicator is positioned at the left edge or mid
 * height; the band is reserved in BOTH the cell padding and the computed row
 * height (they must agree or the row clips/gaps); colours come from tokens.
 */
const fs = require('fs');
const path = require('path');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'table', 'HeaderRow.jsx'), 'utf8');
const mark = src.slice(src.indexOf('function SortMark('), src.indexOf('export default function HeaderRow()'));   // anchor-slice-ok: asserts on the JSX markup of SortMark, not a callable

console.log('== under the name, not beside it ==');
ok('SortMark exists and is used for sorted columns', /\{_sortDir && <SortMark dir=\{_sortDir\} level=\{_sortLvl\} \/>\}/.test(src));
ok('the old left-edge, mid-height arrow is gone', !/top:'50%', transform:'translateY\(-50%\)', left:1/.test(src));
ok('chevron is centred horizontally at the bottom', /left:'50%', bottom:2, transform:'translateX\(-50%\)'/.test(mark));
ok('bar spans the full width at the bottom, 2px', /left:0, right:0, bottom:0, height:2/.test(mark));
ok('asc -> ChevronUp, desc -> ChevronDown', /dir === 'asc' \? ChevronUp : ChevronDown/.test(mark));
ok('indicator never takes pointer events (sort click, resize, menu keep working)', (mark.match(/pointerEvents:'none'/g) || []).length === 2);

console.log('\n== levels and colours ==');
ok('level 1 uses the accent token', /first \? 'var\(--accent\)'/.test(mark));
ok('level 2+ uses grey tokens', /'var\(--fg-muted\)'/.test(mark) && /'var\(--fg-faint\)'/.test(mark));
ok('no hard-coded hex colours in the indicator', !/#[0-9a-fA-F]{3,6}\b/.test(mark));
ok('level 1 tints the header cell lightly', /_sortLvl === 0 \? 'linear-gradient\(rgb\(var\(--accent-tint-rgb\) \/ 0\.08\)/.test(src));
ok('level is the column\'s position in the sorting list', /_sortLvl = _sortDir \? sorting\.findIndex\(s => s\.id === h\.column\.id\) : -1/.test(src));

console.log('\n== no jump: the band is reserved, and the height math agrees ==');
ok('band reserved on every column of a sortable table', /const _padB = \(allowUserSort \|\| sorting\?\.length > 0\) \? SORT_BAND : 8;/.test(src));
ok('cell bottom padding is the band', /paddingBottom: _padB/.test(src) && /className="px-\[10px\] pt-2 /.test(src));
ok('computed row height swaps the 8px bottom pad for the band', /headerRowHeight = maxLines \* HEADER_LINE_HEIGHT \+ TH_PAD_V - 8 \+ _padB;/.test(src));
ok('band is part of the height cache signature', /let _hhSig = \(showFieldTypeIcons \? 'i;' : ''\) \+ _padB \+ ';';/.test(src));
const band = Number((src.match(/const SORT_BAND = (\d+);/) || [])[1]);
ok('band = 13px chevron row + 2px bar (mockup)', band === 15, band);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
