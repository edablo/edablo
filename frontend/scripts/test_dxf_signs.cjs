// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_dxf_signs.cjs -- T2597. AutoCAD's signs in DXF texts
// (widgets/CadViewer/dxfSigns.js) and the two places that have to use what they are given:
// DxfView hands the signs to the library's text hook, StepView asks the section before it
// catches a point. Imports the REAL module.
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
let pass = 0, fail = 0;
const ok = (n, c, d) => { if (c) { pass++; console.log('PASS  ' + n); } else { fail++; console.log('FAIL  ' + n + (d === undefined ? '' : '  => ' + JSON.stringify(d))); } };
const dir = path.join(__dirname, '..', 'src', 'widgets', 'CadViewer');

(async () => {
  const { acadSigns } = await import(pathToFileURL(path.join(dir, 'dxfSigns.js')).href);
  const is = (from, to) => ok(`${from} -> ${to}`, acadSigns(from) === to, acadSigns(from));
  is('%%c20', 'Ø20');
  is('45%%d', '45°');
  is('%%p0.1', '±0.1');
  is('100%%%', '100%');
  is('%%uUNDER%%u %%oOVER%%o %%kX%%k', 'UNDER OVER X');
  is('%%C8 %%D %%P %%U%%O', 'Ø8 ° ± ');
  is('\u230012 \u220514', 'Ø12 Ø14');
  is('%%%%%', '%%%');   // one "%%%" = a percent sign; the rest is plain text
  is('50% %% %%x', '50% %% %%x');

  const dxf = fs.readFileSync(path.join(dir, 'DxfView.jsx'), 'utf8');
  ok('DxfView hands the signs to the text hook', /viewer\.onBeforeTextDraw = .*acadSigns\(t\.text\)/.test(dxf));
  const step = fs.readFileSync(path.join(dir, 'StepView.jsx'), 'utf8');
  ok('measuring skips what the section hides: surface, snaps and edges',
    (step.match(/!hidden\(h\.point\)/g) || []).length === 2 && step.includes('if (hidden(v)) return;'));
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
