#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_chart_math.cjs -- T2396: chart labels that fit, and ink on a painted card.
 * Pulls the REAL functions out of the sources. Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const load = (file, names) => new Function(
  fs.readFileSync(path.join(SRC, file), 'utf8').replace(/^import .*$/gm, '').replace(/export (function|const)/g, '$1')
  + '\nreturn {' + names.join(',') + '};')();
let fail = 0;
const ok = (name, cond, extra) => { if (!cond) fail += 1; console.log((cond ? '  ok  ' : 'FAIL  ') + name + (cond ? '' : ' => ' + JSON.stringify(extra))); };

const M = load('widgets/Chart/chartMath.js', ['autoLabelAngle', 'numericX', 'pieLabelsThatFit', 'pieOuterPct', 'axisTopFor', 'axisPeak', 'scatterDots', 'yBody', 'y2Body']);
const angle = (o) => M.autoLabelAngle({ lineH: 12, crowded: false, ...o });
ok('a few short labels stay flat', angle({ count: 5, plotW: 600 }) === 0);
ok('a wide chart with 12 months keeps the historic angle', angle({ count: 12, plotW: 900 }) === -25);
ok('12 months on a phone no longer use an angle where they touch', angle({ count: 12, plotW: 260 }) === -45);
ok('very dense -> vertical', angle({ count: 40, plotW: 260 }) === -90);
ok('not measured yet -> historic angle', angle({ count: 12, plotW: null }) === -25);

ok('the axis is measured for its rounded-up top tick', String(M.axisTopFor(99000)).length === 6 && M.axisTopFor(1) === 1);
const bars = [{ a: 60, b: 70 }, { a: 90, b: 5 }];
ok('stacked bars measure the sum, plain ones the largest value', M.axisPeak(bars, ['a', 'b'], true) === 130 && M.axisPeak(bars, ['a', 'b'], false) === 90);
const dots = M.scatterDots([{ x: '1', _key: 'k1' }, { x: '2', _key: 'k2' }, { x: '3', _key: 'k3' }], [5, null, 0], [1, 2, 3]);
ok('a scatter has no dot where there is no record, and keeps a true zero', JSON.stringify(dots.map((d) => [d.x, d.y])) === '[[1,5],[3,0]]', dots);
const LC = load('widgets/recordWidgets/linkedColumns.js', ['linkedColumnKeys']);
ok('tab columns: one prefix, whichever form the config holds', LC.linkedColumnKeys(['field_12', 13, '14', '', null]).join() === 'field_12,field_13,field_14' && LC.linkedColumnKeys(undefined).length === 0);
ok('all numbers -> a scale', JSON.stringify(M.numericX(['10', '2.5', 7])) === '[10,2.5,7]');
ok('one word -> categories', M.numericX(['10', 'Berlin']) === null);
ok('an empty value -> categories', M.numericX(['10', '', '3']) === null);
ok('months are not numbers', M.numericX(['2026-01', '2026-02']) === null);

ok('a sum waits for its value field: until then the chart counts', JSON.stringify([M.yBody({ agg: 'sum', label: 'x' }), M.yBody({ agg: 'sum', fieldId: '7' }), M.yBody(null)]) === '[{"agg":"count"},{"fieldId":"7","agg":"sum"},{"agg":"count"}]');
ok('an unfinished second measure is not asked for', M.y2Body({ agg: 'sum' }) === undefined && M.y2Body(null) === undefined && M.y2Body({ agg: 'count' }).agg === 'count');

const fit = (v) => [...M.pieLabelsThatFit(v, 120)].sort();
ok('balanced slices keep every label', fit([45, 11, 20]).length === 3, fit([45, 11, 20]));
ok('two thin neighbours: only the larger is labelled', JSON.stringify(fit([1000, 3, 2])) === '[0,1]', fit([1000, 3, 2]));
ok('an empty slice has no label', !M.pieLabelsThatFit([10, 0], 120).has(1));
ok('no data -> no labels', M.pieLabelsThatFit([0, 0], 120).size === 0);
ok('a wide pie keeps its size', M.pieOuterPct(900, 60) === 78);
ok('a narrow pie gives way to its labels', M.pieOuterPct(300, 60) < 60 && M.pieOuterPct(300, 60) >= 45);

const C = load('utils/chipColors.js', ['inkOnPaint', 'brToHex']);
const pastel = C.brToHex('light-blue') || '#dbeafe';
ok('dark mode + pastel card -> dark ink, tokens included', C.inkOnPaint(pastel, true)?.['--fg'] === '#374151', C.inkOnPaint(pastel, true));
ok('light mode is left alone', C.inkOnPaint(pastel, false) === null);
ok('a rule tint (rgba) is left alone', C.inkOnPaint('rgba(1,2,3,0.28)', true) === null);
ok('no paint -> nothing', C.inkOnPaint(null, true) === null);
process.exit(fail ? 1 : 0);
