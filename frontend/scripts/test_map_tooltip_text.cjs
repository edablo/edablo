// SPDX-License-Identifier: AGPL-3.0-or-later
// T2693: map tooltips show record text as text.
// Run: node frontend/scripts/test_map_tooltip_text.cjs
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const textNode = requireExport(path.join(__dirname, '../src/utils/textNode.js'), 'textNode');
global.document = { createElement: () => ({ textContent: '' }) };

let fails = 0;
const check = (name, ok) => { if (!ok) { fails++; console.log('  FAIL ' + name); } };
const node = textNode('A <b>B</b>');
check('the text is set as text', node.textContent === 'A <b>B</b>' && !('innerHTML' in node));

const hook = fs.readFileSync(path.join(__dirname, '../src/widgets/RouteMap/useLeafletRoute.js'), 'utf8');
const all = hook.match(/bindTooltip\(.{0,9}/g) || [];
check('every tooltip is given an element', all.length >= 3 && all.every((s) => s.startsWith('bindTooltip(textNode(')));

if (fails) { console.log(`FAILED: ${fails}`); process.exit(1); }
console.log('all passed');
