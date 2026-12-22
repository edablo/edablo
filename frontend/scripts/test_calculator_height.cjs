// SPDX-License-Identifier: AGPL-3.0-or-later
// test_calculator_height.cjs — T1465
//
// A what-if calculator that cannot show its answers is not a smaller version of
// the feature; it is the feature missing. In a fixed 196px box the widget fitted
// its header and one row of inputs, and the RESULTS started below the fold —
// measured on the sandbox as 'Net' visible with 'Gross' and 'Broken' below the
// edge, and on an iPhone 13 as not one result in the viewport, with nothing on
// screen saying there was more.
//
// Three parts have to hold together, and each is useless alone:
//   * the widget MEASURES (useHeightCap, wired to a scroll element it owns);
//   * the canvas LISTENS (onHeightChange, or the widget reports into nothing);
//   * the designer can SWITCH BACK (HeightModeControl, or Auto is a one-way door).
// Any two without the third is a defect this repo already has a name for: a key
// nothing reads (T1381), a control that saves into the void (T1439).
//
// Run: node frontend/scripts/test_calculator_height.cjs
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const rd = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');

const calc = rd('widgets/Calculator/index.jsx');
const canvas = rd('components/InterfaceCanvas.jsx');
const panel = rd('components/WidgetConfigPanel.jsx');
const registry = rd('widgets/registry.js');

let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

// ── 1. the widget measures, through the shared hook and not a private copy
ok(/import \{ useHeightCap \} from '\.\.\/useHeightCap'/.test(calc), 'Calculator imports the shared useHeightCap');
ok(/const \{ scrollCapPx, overflowY \} = useHeightCap\(\{/.test(calc), 'Calculator calls it and takes both outputs');
ok(/onHeightChange = null/.test(calc), 'Calculator accepts onHeightChange from the canvas');
ok(/defaultAuto: true/.test(calc), 'Auto is the default — the answers are the point of the widget');
// the two refs must reach the DOM, or the hook measures nothing and silently
// reports zero: the failure would look like "auto-height does not work"
ok(/<div ref=\{rootRef\}/.test(calc), 'rootRef is attached to the widget root');
ok(/<div ref=\{scrollRef\}/.test(calc), 'scrollRef is attached to the scrolling area');
ok(/maxHeight: scrollCapPx \?\? undefined/.test(calc), 'the cap is applied to that area');
ok(/overflowY: overflowY \?\? 'auto'/.test(calc), 'and so is the overflow the hook decides');
// contentKey has to move when the visible content moves, or the box measures
// once and never again
const ck = (calc.match(/contentKey:[^\n]*/) || [''])[0];
ok(/inputs\.length/.test(ck) && /outputs\.length/.test(ck) && /results/.test(ck),
   `contentKey follows inputs, outputs AND results (found: ${ck.trim()})`);

// ── 2. the canvas listens, on the same terms as the tree
const branch = (canvas.match(/\.\.\.\(\(isTree \|\| isCalc\)[^\n]*/) || [''])[0];
ok(branch.length > 0, 'the canvas wires the height channel for the calculator');
ok(/autoHeight !== false/.test(branch),
   'it honours a designer who pinned Fixed (`!== false`, not `=== true`)');
ok(/isCalc = widget\.type === 'calculator'/.test(canvas), 'isCalc still means the calculator');

// ── 3. the designer can switch back
ok(/import HeightModeControl from '\.\/widgetConfig\/HeightModeControl'/.test(panel),
   'the panel imports the shared Auto/Fixed control');
const gate = (panel.match(/widgetType==="calculator" && \([\s\S]{0,240}?\)\}/) || [''])[0];
ok(/HeightModeControl/.test(gate) && /defaultAuto/.test(gate),
   'and offers it for the calculator, defaulting to Auto');
// Offering it to a widget that does NOT report height would be a control writing
// a key nobody reads — the T1439 shape. So the gate must name a type.
ok(/widgetType==="calculator"/.test(panel), 'the control is gated by widget type, not shown to everything');

// ── 4. a freshly inserted widget has room for an answer. The grid pitch is
// ROW_HEIGHT + MARGIN = 14px, so h is in 14px units.
const sizeOf = (id) => {
  const at = registry.indexOf(`  ${id}: {`);
  const m = registry.slice(at, at + 1400).match(/defaultSize: \{ w: (\d+), h: (\d+) \}/);
  return m ? { w: +m[1], h: +m[2] } : null;
};
const c = sizeOf('calculator'), t = sizeOf('timer');
ok(c && c.h >= 22, `calculator's default box holds its results (h=${c && c.h}, was 14 = header + one input row)`);
ok(t && t.h >= 24, `timer's default box holds a few entries (h=${t && t.h}, was 16 = header + ~1.5 rows)`);
// Not a blanket "bigger is better": the ones that were already sensible stay put,
// so this assertion fails if someone inflates every widget instead.
ok(sizeOf('scanner').h === 20 && sizeOf('scheduler').h === 24,
   'the widgets that were already sized sensibly are untouched (scanner 20, scheduler 24)');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
