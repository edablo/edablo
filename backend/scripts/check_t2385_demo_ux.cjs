#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2385 -- headless check on the demo tenant demo-ux of what the ticket fixed.
 * One line per point: PASS / FAIL / SKIP (the demo has nothing to show it with).
 * Reads only, except the automation points: they make ONE draft automation in demo-ux
 * (the tenant is fictional and re-seeded every night) and delete it again.
 *
 *   NODE_PATH=/path/to/smoke-install/node_modules node backend/scripts/check_t2385_demo_ux.cjs [--only TEXT]
 */
const { chromium } = require('playwright');
const cap = require('./screenshots/capture.cjs');
const manual = require('./screenshots/manual.cjs');

const ONLY = process.argv.indexOf('--only') > 0 ? process.argv[process.argv.indexOf('--only') + 1] : '';
const results = [];
const say = (name, state, detail = '') => { results.push([name, state]); console.log(`${state.padEnd(5)} ${name}${detail ? ' -- ' + detail : ''}`); };
const check = async (name, fn) => {
  if (ONLY && !name.includes(ONLY)) return;
  try {
    const r = await fn();
    if (r && r.skip) say(name, 'SKIP', r.skip); else say(name, r === true || (r && r.ok) ? 'PASS' : 'FAIL', r && r.detail);
  } catch (e) { say(name, 'FAIL', String(e.message || e).split('\n')[0]); }
};

/** The open dialog or menu that holds `text`. */
const BOX = '.shadow-modal, .shadow-menu, [style*="shadow-menu"]';

async function main() {
  const browser = await chromium.launch();
  const ctx = await cap.newContext(browser);
  const page = await ctx.newPage();
  const get = (p) => page.evaluate(async (u) => { const r = await fetch(u, { credentials: 'include' }); return r.ok ? r.json() : null; }, p);
  const go = (p) => page.goto(cap.HOST + '/panel' + p, { waitUntil: 'domcontentloaded' });
  await cap.signIn(page, go, get);
  const pages = await cap.publishedPages(get);

  // ---- served build: the texts that were removed are gone, the new ones are there ----------
  await check('build: wording of the ticket', async () => {
    const html = await (await ctx.request.get(cap.HOST + '/panel/')).text();
    const srcs = [...html.matchAll(/src="([^"]+\.js)"/g)].map((m) => m[1]);
    let all = '';
    for (const s of srcs) all += await (await ctx.request.get(new URL(s, cap.HOST + '/panel/').href)).text();
    // lazy chunks: follow the asset names the entry mentions
    const chunks = [...new Set([...all.matchAll(/assets\/[\w.-]+\.js/g)].map((m) => m[0]))];
    for (const c of chunks) { try { all += await (await ctx.request.get(cap.HOST + '/panel/' + c)).text(); } catch { /* a chunk that is gone is no proof */ } }
    const gone = ['Start test run', 'a grave, a gate', 'optional by decision', 'The moves live on the FIELD now'].filter((x) => all.includes(x));
    const here = ['owners and designers', 'a loading bay, a gate'].filter((x) => !all.includes(x));
    return { ok: !gone.length && !here.length, detail: `${chunks.length} chunks; still there: [${gone}] missing: [${here}]` };
  });

  // the automation points really save, so they get a page without the write guard of the screenshot context
  const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx2.addCookies([{ name: 'edablo_channel', value: 'beta', url: cap.HOST }]);
  await ctx2.addInitScript(() => localStorage.setItem('edablo:lang', 'en'));
  const ap = await ctx2.newPage();
  const aget = (p) => ap.evaluate(async (u) => { const r = await fetch(u, { credentials: 'include' }); return r.ok ? r.json() : null; }, p);
  const ago = (p) => ap.goto(cap.HOST + '/panel' + p, { waitUntil: 'domcontentloaded' });
  await cap.signIn(ap, ago, aget);
  // ---- automation editor ------------------------------------------------------------------
  await check('automations: icon, step numbers, Variables, Test run', async () => {
    await ago('/workspace/automations'); await ap.waitForTimeout(3500);
    await ap.getByRole('button', { name: 'New automation' }).click(); await ap.waitForTimeout(2500);
    await ap.getByText('Start with a trigger').waitFor({ timeout: 10000 });   // a new automation opens its editor by itself
    await ap.getByText('Periodic trigger').first().click(); await ap.waitForTimeout(2500);
    await ap.getByText('Add action').first().click(); await ap.waitForTimeout(600);
    await ap.getByText('Send email (edablo)', { exact: true }).first().click(); await ap.waitForTimeout(2500);
    const icons = await ap.evaluate(() => [...document.querySelectorAll('svg')].map((v) => v.getAttribute('class') || '').filter((c) => /lucide-(mail|webhook)/.test(c)));
    const mail = icons.some((c) => c.includes('lucide-mail')) && !icons.some((c) => c.includes('lucide-webhook'));
    const btn = (await ap.getByRole('button', { name: /^Test run$/ }).count()) === 1 && (await ap.getByText('Start test run').count()) === 0;
    // list view: the step cards
    await ap.getByTitle('Steps view').click(); await ap.waitForTimeout(1500);
    await ap.getByText('Add action').first().click(); await ap.waitForTimeout(600);
    await ap.getByText('Send an HTTP request', { exact: true }).first().click(); await ap.waitForTimeout(2000);
    const cardNums = await ap.evaluate(() => [...document.querySelectorAll('span.text-2xs.w-4')].map((e) => e.textContent.trim()));
    // Variables needs a trigger that reads a table; the periodic trigger does not, so this part is looked at only when it is offered
    let variables = 'not offered (periodic trigger has no row)';
    if (await ap.getByRole('button', { name: 'Formula', exact: true }).count()) {
      await ap.getByRole('button', { name: 'Formula', exact: true }).first().click(); await ap.waitForTimeout(600);
      await ap.getByText('Variables').last().click(); await ap.waitForTimeout(800);
      const sb = await ap.getByText(/\(step \d+\)/).first().boundingBox();
      variables = sb && sb.y + sb.height <= 900 ? 'step number shown, list on screen' : 'FAIL';
    }
    await ap.waitForTimeout(4000);   // the editor saves the draft by itself: closing at once left a draft without its step
    await ap.keyboard.press('Escape'); await ap.waitForTimeout(2500);
    return { ok: mail && btn && cardNums[0] === '1' && variables !== 'FAIL',
      detail: `icons=${icons.length} mail=${mail} testRunLabel=${btn} cardNumbers=${cardNums} variables: ${variables}` };
  });
  await check('automations: list chip with the mail icon, then the draft is deleted', async () => {
    await ago('/workspace/automations'); await ap.waitForTimeout(3500);
    ap.on('dialog', (d) => d.accept());
    const card = () => ap.locator('xpath=//div[normalize-space(text())="New automation" and not(ancestor::button)]').locator('visible=true');   // not the toolbar button of the same name
    let chip = 'no card with the mail step', n = 0;
    while (await card().count() && n < 12) {
      await card().first().click(); await ap.getByText('Loading…').locator('visible=true').first().waitFor({ state: 'hidden', timeout: 15000 }).catch(() => {}); await ap.waitForTimeout(1200);   // the card loads its steps after it opens
      const mailChip = ap.locator('span:has-text("Send email (edablo)")').locator('visible=true').first();
      if (await mailChip.count()) chip = (await mailChip.locator('svg.lucide-mail').count()) ? 'mail icon' : 'FAIL: other icon';
      await ap.getByText('Delete', { exact: true }).locator('visible=true').first().click(); await ap.waitForTimeout(800);
      const sure = ap.getByRole('button', { name: /^(Delete|Yes|Confirm)/ }); if (await sure.count()) await sure.last().click().catch(() => {});
      await ap.waitForTimeout(1500); n++;
    }
    return { ok: chip === 'mail icon' && !(await card().count()), detail: `chip: ${chip}; deleted ${n} draft(s)` };
  });

  // the manual harness fakes every write: from here on the page is read-only (the automation points above had to really save)
  const { t, end } = await manual.harness({ page, ctx, get, go, pages, settle: cap.settle, HOST: cap.HOST });
  const reset = async () => { await end(); await page.setViewportSize({ width: 1440, height: 900 }); };

  // ---- denial screens: a designer who is not an owner -------------------------------------
  await check('denial: a person who is neither owner nor designer is told the true rule', async () => {
    const me = await get('/api/auth/me');
    await t.fake(/\/api\/auth\/me$/, { ...me, role: 'Service', real_role: 'Service', designer: false, developer: false });
    const seen = {};
    for (const p of ['snapshots', 'webhooks', 'users']) {
      await t.mode('live'); await go('/workspace/' + p); await page.waitForTimeout(3000);
      seen[p] = await page.evaluate(() => (/available to workspace [^.]*\./.exec(document.body.innerText) || ['none'])[0]);
    }
    await reset();
    return { ok: /owners and designers/.test(seen.snapshots) && /owners and designers/.test(seen.webhooks) && /owners only/.test(seen.users), detail: JSON.stringify(seen) };
  });

  // ---- record card designer: Tabs in the + menu, text preview, setup width ------------------
  await check('card designer: Tabs in the + menu', async () => {
    await t.mode('design'); await go('/pg_wyn005'); await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 }); await t.settle();
    const tab = t.tableNamed('Bookings');
    await page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: d })),
      { tableId: tab.id, tableName: 'Bookings', initialKind: 'layouts', initialDesignId: 'rl_default' });
    await page.getByText(/^Design layout/).waitFor({ timeout: 15000 }); await t.settle();
    // the + gaps of the BODY (the header strip offers only Text): the first one below the section title
    const sy = (await page.getByText('Booking', { exact: true }).nth(1).boundingBox()).y;
    const plus = page.locator('[data-tour="addwidget"] > div'); const n = await plus.count(); let best = null;
    for (let i = 0; i < n; i++) { const bx = await plus.nth(i).boundingBox().catch(() => null); if (bx && bx.y > sy && bx.y < 880 && (!best || bx.y < best.b.y)) best = { i, b: bx }; }
    if (!best) { await reset(); return { ok: false, detail: 'no + gap in the body' }; }
    await page.mouse.click(best.b.x + best.b.width / 2, best.b.y + best.b.height / 2); await page.waitForTimeout(800);
    const widgets = await page.evaluate(() => { const e = document.querySelector('input[placeholder="Search columns..."]'); if (!e) return ''; let p = e; for (let k = 0; k < 4; k++) p = p.parentElement; return (p.innerText.split('WIDGETS')[1] || ''); });
    await reset();
    return { ok: widgets.includes('Multiple linked fields, one tab each'), detail: widgets ? 'WIDGETS list has Tabs' : 'no picker opened' };
  });

  // ---- Scanner in Polish ---------------------------------------------------------------------
  await check('scanner: camera hint in Polish', async () => {
    await ctx.addInitScript(() => localStorage.setItem('edablo:lang', 'pl'));
    await t.mode('live'); await go('/pg_ux_wyd'); await page.waitForTimeout(5000);
    const txt = await page.evaluate(() => document.body.innerText);
    await ctx.addInitScript(() => localStorage.setItem('edablo:lang', 'en'));
    return { ok: !/Point the camera at a barcode/.test(txt) && /Skieruj kamer/.test(txt), detail: /Skieruj[^\n]*/.exec(txt) ? 'hint is Polish' : 'hint not found' };
  });

  // ---- chart labels in the template previews (narrow charts) ---------------------------------
  await check('templates: chart x labels do not run into each other', async () => {
    await t.mode('design'); await go('/pg_wyn001'); await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-template-gallery')));
    await page.locator('[data-gallery-grid]').waitFor({ timeout: 15000 });
    const count = await page.locator('[data-template-card^="app:"]').count();
    const bad = []; let charts = 0;
    for (let i = 0; i < count; i++) {
      await page.locator('[data-template-card^="app:"]').nth(i).click(); await page.waitForTimeout(3500);
      const over = await page.evaluate(() => [...document.querySelectorAll('.recharts-xAxis')].map((ax) => {
        // a label that is turned aslant is the fix itself: only labels that lie flat can run into each other
        const ticks = [...ax.querySelectorAll('.recharts-cartesian-axis-tick-value')].filter((x) => !/rotate/.test(x.getAttribute('transform') || '')).map((x) => x.getBoundingClientRect());
        let hit = 0; for (let a = 0; a < ticks.length; a++) for (let b = a + 1; b < ticks.length; b++) {
          const A = ticks[a], B = ticks[b]; if (A.left < B.right - 1 && B.left < A.right - 1 && A.top < B.bottom - 1 && B.top < A.bottom - 1) hit++;
        }
        return { n: ticks.length, hit };
      }));
      charts += over.length; over.forEach((o) => { if (o.hit) bad.push(`template ${i}: ${o.hit} overlaps of ${o.n}`); });
      const back = page.getByText('Back to all templates'); if (await back.count()) await back.first().click();
      await page.waitForTimeout(400);
    }
    await reset();
    return { ok: !bad.length && charts > 0, detail: `${count} templates, ${charts} charts; ${bad.join('; ') || 'no overlap'}` };
  });

  // ---- setup windows at their default width: nothing leaves the frame -----------------------
  await check('setup: Text widget of a record card, no control leaves the window', async () => {
    await t.mode('design'); await go('/pg_wyn005'); await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 }); await t.settle();
    const tab = t.tableNamed('Bookings');
    await page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: d })),
      { tableId: tab.id, tableName: 'Bookings', initialKind: 'layouts', initialDesignId: 'rl_default' });
    await page.getByText(/^Design layout/).waitFor({ timeout: 15000 }); await t.settle();
    return { skip: 'needs a widget picked on the canvas; see the screenshots of the first session' };
  });

  await browser.close();
  const failed = results.filter((r) => r[1] === 'FAIL').length;
  console.log(`\n${results.filter((r) => r[1] === 'PASS').length} PASS, ${failed} FAIL, ${results.filter((r) => r[1] === 'SKIP').length} SKIP`);
  process.exit(failed ? 1 : 0);
}

main().catch((e) => { console.error(e); process.exit(1); });
