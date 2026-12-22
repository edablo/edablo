#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * measure_touch_target.cjs (T1459) -- what the FINGER hits, not what the box says.
 *
 * WHY THIS EXISTS, next to mobile_measure.cjs rather than inside it.
 * mobile_measure censuses a page for targets under 40 px using
 * getBoundingClientRect. That is the right question for "which controls are too
 * small", and the WRONG one once a control's hit area and its box differ on
 * purpose: a `::after` that reaches outward, a padded label, an overlay. The
 * rect does not include any of them, so a real improvement measures as zero --
 * which is how a fix gets reverted by the next person reading the census.
 *
 * This samples elementFromPoint on a 1 px grid around a control and counts the
 * points that actually resolve to it. Measured on T1460 (chip unlink button):
 * 252 -> 522 px2 while the rect only moved 20x12 -> 28x18, and the rect said
 * nothing at all about the `::after` doing most of the work.
 *
 * It also answers the question that decides whether the extra area was WORTH it:
 * how many of those points sit inside this control's own row but belong to a
 * NEIGHBOUR. A destructive control (unlink, delete) that grows into its
 * neighbour's space has bought reach with the risk of hitting the wrong thing.
 *
 *   node frontend/scripts/measure_touch_target.cjs <url|file> <css-selector> [device]
 *   node frontend/scripts/measure_touch_target.cjs https://dev.example.com/x_p 'button[title=Remove]'
 *
 * device defaults to 'iPhone 13'; any Playwright device name works.
 * Needs the smoke install: NODE_PATH=/path/to/smoke-install/node_modules.
 * Read-only: it opens a page, measures and leaves.
 */
const target = process.argv[2], selector = process.argv[3], device = process.argv[4] || 'iPhone 13';
if (!target || !selector) {
  console.error('usage: measure_touch_target.cjs <url|file> <css-selector> [device]');
  process.exit(2);
}
let playwright;
try { playwright = require('playwright'); } catch {
  console.error('playwright not found -- run with NODE_PATH=/srv/edablo-smoke/node_modules');
  process.exit(2);
}
const { chromium, devices } = playwright;

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...(devices[device] || devices['iPhone 13']) });
  const page = await ctx.newPage();
  await page.goto(target.startsWith('http') || target.startsWith('file:') ? target : 'file://' + target);
  await page.waitForSelector(selector, { timeout: 15000 });
  const out = await page.evaluate((sel) => {
    const el = document.querySelector(sel);
    const r = el.getBoundingClientRect();
    let hits = 0, neighbourInRow = 0;
    const same = (n) => n === el || (n && n.closest && n.closest(sel) === el);
    // A generous window: the reach we are measuring lives OUTSIDE the box.
    for (let x = Math.round(r.left) - 16; x <= Math.round(r.right) + 16; x++) {
      for (let y = Math.round(r.top) - 14; y <= Math.round(r.bottom) + 14; y++) {
        const at = document.elementFromPoint(x, y);
        if (!at) continue;
        if (same(at)) hits++;
        else if (at.closest && at.closest(sel) && y >= r.top && y <= r.bottom) neighbourInRow++;
      }
    }
    const prev = el.previousElementSibling;
    return {
      selector: sel,
      box: Math.round(r.width) + 'x' + Math.round(r.height),
      boxAreaPx: Math.round(r.width * r.height),
      hitAreaPx: hits,
      gapFromPreviousPx: prev ? Math.round(r.left - prev.getBoundingClientRect().right) : null,
      // > 0 means a tap inside THIS control's row can land on another instance of
      // the same control -- for a destructive one, that is a bug the reach caused.
      neighbourInRowPx: neighbourInRow,
      meets40x40: r.width >= 40 && r.height >= 40,
    };
  }, selector);
  console.log(JSON.stringify(out, null, 1));
  await browser.close();
})().catch(e => { console.error(String(e && e.message || e)); process.exit(1); });
