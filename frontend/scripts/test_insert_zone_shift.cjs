// SPDX-License-Identifier: AGPL-3.0-or-later
// T2507: the "+" zone never covers a widget's lower right corner.   node frontend/scripts/test_insert_zone_shift.cjs
const fs = require('fs'), os = require('os'), path = require('path');
const { pathToFileURL } = require('url');
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'izs-'));
  const to = path.join(dir, 'z.mjs');
  fs.copyFileSync(path.join(__dirname, '..', 'src/utils/insertZoneShift.js'), to);
  const { default: shift } = await import(pathToFileURL(to).href);
  fs.rmSync(dir, { recursive: true });
  const G = { width: 1000, cols: 24, margin: 8 }, colW = (1000 - 8 * 23) / 24;
  let failed = 0;
  const ok = (what, cond, info = '') => { failed += !cond; console.log((cond ? 'PASS  ' : 'FAIL  ') + what + (cond ? '' : '  ' + info)); };
  const free = (layout, y, g = G) => {
    const c = g.width / 2 + shift(layout, y, g), pad = g.sidePad || 0, cw = (g.width - 2 * pad - 8 * 23) / 24;
    return layout.filter(l => l.y + l.h === y).every(l => { const r = pad + (l.x + l.w) * (cw + 8) - 8; return r <= c - 24 || r - 16 >= c + 24; });
  };
  ok('a full-width widget leaves the zone in the middle', shift([{ x: 0, y: 0, w: 24, h: 5 }], 5, G) === 0);
  ok('thirds leave it in the middle', shift([0, 8, 16].map(x => ({ x, y: 0, w: 8, h: 5 })), 5, G) === 0);
  const half = [{ x: 0, y: 0, w: 12, h: 5 }, { x: 12, y: 0, w: 12, h: 5 }];
  ok('halves move it beside the corner', shift(half, 5, G) > 0 && free(half, 5));
  ok('another row does not matter', shift(half, 9, G) === 0);
  let all = true;
  for (const width of [320, 600, 1000, 1700]) for (let w = 1; w <= 24; w++) for (const sidePad of [0, 12]) all = all && free([{ x: 0, y: 0, w, h: 3 }], 3, { ...G, width, sidePad });
  ok('every width of the widget, four canvas widths', all);
  ok('not measured yet: no shift', shift(half, 5, { ...G, width: 0 }) === 0 && colW > 0);
  console.log(`\n${failed} failed`); process.exit(failed ? 1 : 0);
})();
