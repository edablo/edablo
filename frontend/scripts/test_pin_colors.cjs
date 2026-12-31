#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2127: pin fills derived from the pastel Baserow chip colours stay readable.
// Evaluates the REAL sources (chipColors.js palette + pinColors.js), not a copy.
const path = require('path'), assert = require('assert');
const { requireExport } = require('./src_module.cjs');
const abs = (p) => path.join(__dirname, '..', p);
const BR_HEX = requireExport(abs('src/utils/chipColors.js'), 'BR_HEX');
const brToHex = requireExport(abs('src/utils/chipColors.js'), 'brToHex');
const pinColors = abs('src/widgets/RouteMap/pinColors.js');
const [pinFill, pinHue, inkOn, contrast, stopPinColors] = ['pinFill', 'pinHue', 'inkOn', 'contrast', 'stopPinColors'].map(k => requireExport(pinColors, k));
const chips = { BR_HEX, brToHex };
const pc = { pinFill, pinHue, inkOn, contrast };

let n = 0, worst = 99, worstName = '';
for (const name of Object.keys(chips.BR_HEX)) {
  const chip = chips.brToHex(name);
  const fill = pc.pinFill(chip);
  const ratio = pc.contrast(fill, pc.inkOn(fill));
  assert(ratio >= 4.5, name + ' fill ' + fill + ' ink ratio ' + ratio.toFixed(2) + ' < 4.5');
  if (ratio < worst) { worst = ratio; worstName = name; }
  n++;
}
// Hue is kept: a blue chip stays blue (b channel dominant), a red one red.
const rgb = (h) => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const blue = rgb(pc.pinFill(chips.brToHex('light-blue'))); assert(blue[2] > blue[0] && blue[2] > blue[1]);
const red = rgb(pc.pinFill(chips.brToHex('light-red'))); assert(red[0] > red[1] && red[0] > red[2]);
// A pastel is darker after, never lighter.
assert(pc.contrast(pc.pinFill(chips.brToHex('light-blue')), '#ffffff') > pc.contrast(chips.brToHex('light-blue'), '#ffffff'));
// Rule colours are the owner's choice: untouched, but ink still follows contrast.
assert.strictEqual(pc.pinHue({ hue: '#ffe9b4', fromField: false }), '#ffe9b4');
assert.strictEqual(pc.inkOn('#ffe9b4'), '#111827');
assert.strictEqual(pc.inkOn('#1d4ed8'), '#ffffff');
assert.strictEqual(pc.pinHue(null), null);
assert.strictEqual(pc.pinFill('var(--accent)'), 'var(--accent)');
// T2151: one answer for the map on screen and the map on paper.
assert.deepStrictEqual(stopPinColors(null), { fill: null, ring: null });
assert.deepStrictEqual(stopPinColors({ bgColor: '#123456', bg: { fromField: false } }), { fill: '#123456', ring: null });
assert.deepStrictEqual(stopPinColors({ borderColor: '#654321', border: { fromField: false } }), { fill: '#654321', ring: null });
assert.deepStrictEqual(stopPinColors({ bgColor: '#123456', bg: {}, borderColor: '#654321', border: {} }), { fill: '#123456', ring: '#654321' });
assert.strictEqual(stopPinColors({ bgColor: '#ffe9b4', bg: { fromField: true } }).fill, pinFill('#ffe9b4'));
// T2734: only a colour reaches the style of a pin.
for (const c of ['rgb(1, 2, 3)', 'var(--accent)', 'teal', '#abc']) assert.strictEqual(stopPinColors({ bgColor: c, bg: {} }).fill, c);
for (const c of ['red;width:9px', '"><b>x</b>', 'url(x)', 7]) assert.deepStrictEqual(stopPinColors({ bgColor: c, bg: {}, borderColor: c, border: {} }), { fill: null, ring: null });
console.log('test_pin_colors: OK (' + n + ' palette colours, worst digit contrast ' + worst.toFixed(2) + ' on ' + worstName + ')');
