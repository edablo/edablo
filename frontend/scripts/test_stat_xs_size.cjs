#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_xs_size.cjs -- T1946.
 * Stat tile: an XS size step for value, prefix and title, offered ONLY by the
 * stat tile's pickers (the shared HEADING_OPTS has no xs in HEADING_SIZE, so
 * other widgets must not get it); the value stays on ONE line and shrinks to
 * fit instead of wrapping ("102 / 1") or clipping (a clipped number is a wrong
 * number, T711); the title wraps to two lines and then ellipsises.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const { requireExport } = require('./src_module.cjs');
const TS = path.join(SRC, 'utils', 'textSizes.js');
const V = requireExport(TS, 'STAT_VALUE_SIZE'), P = requireExport(TS, 'STAT_PREFIX_SIZE'), T = requireExport(TS, 'STAT_TITLE_SIZE');
const OPTS = requireExport(TS, 'STAT_SIZE_OPTS'), HO = requireExport(TS, 'HEADING_OPTS'), HS = requireExport(TS, 'HEADING_SIZE');
ok('xs value size exists and is smaller than sm', V.xs === 'text-lg' && V.sm === 'text-2xl', JSON.stringify(V));
ok('xs prefix and title sizes exist', P.xs === 'text-sm' && T.xs === 'text-2xs', JSON.stringify([P.xs, T.xs]));
ok('stat picker offers XS first, then the shared S..XL', OPTS[0].value === 'xs' && OPTS.slice(1).map(o => o.value).join() === HO.map(o => o.value).join());
ok('the shared heading options did NOT gain xs (other widgets unchanged)', !HO.some(o => o.value === 'xs') && !('xs' in HS));
const dt = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'DisplayTabs.jsx'), 'utf8');
const cf = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'CommonFields.jsx'), 'utf8');
const wcp = fs.readFileSync(path.join(SRC, 'components', 'WidgetConfigPanel.jsx'), 'utf8');
const sws = fs.readFileSync(path.join(SRC, 'components', 'recordDesigner', 'StatWidgetSetup.jsx'), 'utf8');
ok('value-size picker uses the stat options', /const VALUE_SIZES_CFG = STAT_SIZE_OPTS;/.test(dt));
ok('title picker takes sizeOpts, defaulting to the shared list', /sizeOpts=HEADING_OPTS,titleModeDefault='visible'\}\)\{/.test(cf) && /const sizes=sizeOpts;/.test(cf));
ok('page WCP passes the stat options for a stat tile only', /sizeOpts=\{widgetType==="stat" \? STAT_SIZE_OPTS : undefined\}/.test(wcp));
ok('record-layout stat setup passes them too', /<CommonFields c=\{st\} ch=\{chSt\} sizeOpts=\{STAT_SIZE_OPTS\} \/>/.test(sws));
const st = fs.readFileSync(path.join(SRC, 'widgets', 'StatTile', 'index.jsx'), 'utf8');
ok('value renders through FitText (one line, shrink to fit)', /<FitText align=\{align\} minScale=\{0\.3\}>/.test(st) && /import FitText from '\.\.\/\.\.\/components\/FitText'/.test(st));
ok('value no longer breaks words', !/font-bold leading-none min-w-0 max-w-full break-words/.test(st));
ok('title: two lines, then ellipsis', /whitespace-pre-wrap break-words line-clamp-2 \$\{STAT_TITLE_SIZE/.test(st));
const fit = fs.readFileSync(path.join(SRC, 'components', 'FitText.jsx'), 'utf8');
ok('FitText keeps a single line', /whiteSpace: 'nowrap'/.test(fit));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
