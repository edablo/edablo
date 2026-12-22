#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_button_fills.cjs -- T1935: action-button fills keep white labels legible
// (WCAG AA 4.5:1), the renderer and the designer swatches read ONE table, and
// none of the old bright fills is left as a button background.
'use strict';
const path = require('path');
const fs = require('fs');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const FILLS = requireExport(path.join(SRC, 'utils', 'buttonColors.js'), 'BUTTON_FILLS');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

const lin = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const lum = (hex) => { const n = parseInt(hex.slice(1), 16); return 0.2126 * lin(n >> 16 & 255) + 0.7152 * lin(n >> 8 & 255) + 0.0722 * lin(n & 255); };
const onWhite = (hex) => (1 + 0.05) / (lum(hex) + 0.05);

const WANT = { green: ['#15803d', '#166534'], blue: ['#2563eb', '#1d4ed8'], red: ['#dc2626', '#b91c1c'], purple: ['#9333ea', '#7e22ce'] };
for (const [id, [bg, hover]] of Object.entries(WANT)) {
  ok(FILLS[id] && FILLS[id].bg === bg && FILLS[id].hover === hover, id + ': variant B fill + hover', FILLS[id]);
  const r = onWhite(FILLS[id].bg);
  ok(r >= 4.5, id + ': white label >= 4.5:1 (' + r.toFixed(2) + ')');
  ok(lum(FILLS[id].hover) < lum(FILLS[id].bg), id + ': hover is darker than the fill');
}

const ab = fs.readFileSync(path.join(SRC, 'components', 'ActionButton.jsx'), 'utf8');
const bt = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'ButtonsTab.jsx'), 'utf8');
ok(/from '\.\.\/utils\/buttonColors'/.test(ab) && /BUTTON_FILLS/.test(ab), 'ActionButton draws from BUTTON_FILLS');
ok(/from '\.\.\/\.\.\/utils\/buttonColors'/.test(bt) && /BUTTON_FILLS\.(green|red|blue|purple)\.bg/.test(bt), 'designer swatches read BUTTON_FILLS');
ok(!/categoricalTone\(/.test(bt), 'swatches are not re-toned (swatch == rendered button)');
ok(/'--hover-bg': colorStyle\['--hover-bg'\]/.test(ab) && /hover:bg-\[var\(--hover-bg\)\]/.test(ab) && !/style=\{\{ background:/.test(ab),
   'the hover fill is actually applied (no inline background outranking :hover)');
for (const old of ['#22c55e', '#ef4444', '#3b82f6', '#a855f7']) {
  ok(!ab.toLowerCase().includes(old) && !bt.toLowerCase().includes(old), 'old fill ' + old + ' gone from both');
}

console.log('test_button_fills: ' + pass + ' passed, ' + fails.length + ' failed');
for (const f of fails) console.log('  FAIL: ' + f);
process.exit(fails.length ? 1 : 0);
