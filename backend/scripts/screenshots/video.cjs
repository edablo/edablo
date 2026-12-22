#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2390 -- the demo video of the landing page (site/), recorded by a machine on the demo
 * tenant demo-ux: table -> record -> kanban -> chart -> map -> Ask AI -> Designer adds a
 * widget -> end card. English captions are drawn into the page, so they are burned into
 * the picture; there is no sound.
 *
 * Same guards as the product pictures (capture.cjs / manual.cjs, whose code this uses):
 * real names and addresses are swapped for invented ones in every answer, and NOTHING IS
 * SAVED -- every request that is not a read is answered in the browser with "ok". The AI
 * answers are fixed here (fake()), so the run costs nothing and shows the same every time.
 *
 * How it is recorded: the Chrome screencast (one JPEG per changed frame, with its time),
 * then ffmpeg puts the frames at their times into an H.264 MP4. Loading screens are cut out.
 * The poster is a screenshot of the charts page.
 *
 * Run (from the development machine, after the same seeds as capture.cjs):
 *   NODE_PATH=/path/to/smoke-install/node_modules \
 *     node backend/scripts/screenshots/video.cjs [--out site/img] [--shots DIR]
 * --shots DIR: no recording, one PNG per step into DIR (to check a step quickly).
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');
// The films were cut on the older demo company: its pages and its day, not those of the pictures (T2396 S9).
for (const [k, v] of Object.entries({ SHOTS_HOST: 'https://demo-ux.example.com', SHOTS_LOGIN: 'claude.ux@example.com', SHOTS_CRED: '/srv/.edablo-demo-ux-claude.cred', DEMO_TODAY: '2026-10-14' })) process.env[k] = process.env[k] || v;
const cap = require('./capture.cjs');
const { harness } = require('./manual.cjs');

const ROOT = path.resolve(__dirname, '../../..');
const arg = (name, dflt) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : dflt; };
const OUT = path.resolve(arg('--out', path.join(ROOT, 'site/img')));
const SHOTS = arg('--shots', '');
// the page is laid out at 1440 x 810 (the width the manual pictures use) and filmed at
// 1920 x 1080: the browser draws it 4/3 larger, so text stays sharp
const SIZE = { width: 1440, height: 810 };
const FRAME = { width: 1920, height: 1080 };
const ONLY = arg('--only', '') ? arg('--only', '').split(',') : null;
const PEOPLE = path.join(__dirname, 'people');
const LOGO = fs.readFileSync(path.join(ROOT, 'site/img/logo.svg'), 'utf8');
const log = (...a) => console.log('[video]', ...a);

/** Caption bar and a visible pointer (a headless browser draws none), redrawn on every page load. */
function overlay() {
  const draw = () => {
    if (document.getElementById('demo-caption')) return;
    const css = document.createElement('style');
    css.textContent = `
      #demo-caption{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147483647;pointer-events:none;
        background:rgba(17,24,39,.88);color:#fff;font:600 19px/1.35 system-ui,-apple-system,"Segoe UI",sans-serif;
        padding:10px 22px;border-radius:12px;max-width:1160px;white-space:nowrap;text-align:center;box-shadow:0 8px 24px rgba(0,0,0,.25);transition:opacity .35s}
      #demo-caption:empty{opacity:0}
      #demo-caption.top{bottom:auto;top:62px}
      .leaflet-tile{opacity:1!important}
      #demo-cursor{position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;width:22px;height:22px;transform:translate(-200px,-200px)}
      #demo-ring{position:fixed;z-index:2147483646;pointer-events:none;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;
        border:3px solid rgba(245,158,11,.9);opacity:0;transform:scale(.4);transition:opacity .45s,transform .45s}`;
    document.documentElement.appendChild(css);
    const c = document.createElement('div');
    c.id = 'demo-caption';
    c.textContent = window.__demoCaption || '';
    document.documentElement.appendChild(c);
    const p = document.createElement('div');
    p.id = 'demo-cursor';
    p.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22"><path d="M3 2l7 19 2.6-7.4L20 11z" fill="#111827" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    document.documentElement.appendChild(p);
    const r = document.createElement('div');
    r.id = 'demo-ring';
    document.documentElement.appendChild(r);
    const at = window.__demoAt || [-200, -200];
    p.style.transform = `translate(${at[0]}px,${at[1]}px)`;
    // dragover: while the browser itself drags something (a table row), there is no mousemove
    for (const t of ['mousemove', 'dragover']) window.addEventListener(t, (e) => { window.__demoAt = [e.clientX, e.clientY]; p.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; }, true);
    window.addEventListener('mousedown', (e) => {
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
      r.style.transition = 'none'; r.style.opacity = '1'; r.style.transform = 'scale(.4)';
      requestAnimationFrame(() => { r.style.transition = ''; r.style.opacity = '0'; r.style.transform = 'scale(1.6)'; });
    }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', draw); else draw();
}

async function main() {
  const browser = await chromium.launch();
  // sign in on a context that is not filmed; the filmed one starts signed in
  const ctx0 = await cap.newContext(browser);
  const p0 = await ctx0.newPage();
  const get0 = (p) => p0.evaluate(async (u) => { const r = await fetch(u, { credentials: 'include' }); return r.ok ? r.json() : null; }, p);
  await cap.signIn(p0, (p) => p0.goto(cap.HOST + '/panel' + p, { waitUntil: 'domcontentloaded' }), get0);
  const pages = await cap.publishedPages(get0);
  const state = await ctx0.storageState();
  await ctx0.close();

  const ctx = await cap.newContext(browser, { viewport: SIZE, deviceScaleFactor: FRAME.width / SIZE.width, storageState: state });
  await ctx.addInitScript(overlay);
  const page = await ctx.newPage();
  await page.clock.setFixedTime(cap.NOW);
  const get = (p) => page.evaluate(async (u) => { const r = await fetch(u, { credentials: 'include' }); return r.ok ? r.json() : null; }, p);
  let caption = '';
  const go = async (p) => {
    await page.goto(cap.HOST + '/panel' + p, { waitUntil: 'domcontentloaded' });
    await page.evaluate((c) => { window.__demoCaption = c; const el = document.getElementById('demo-caption'); if (el) el.textContent = c; }, caption);
  };
  const settle = cap.settle;
  await go('/pg_wyn001');   // get() asks from the panel's address
  await page.locator('[data-app-topbar]').first().waitFor({ timeout: 30000 });
  const { t, end } = await harness({ page, ctx, get, go, pages, settle, HOST: cap.HOST });
  // the film keeps one window size: a recipe of the manual pictures may ask for a taller one
  page.setViewportSize = async () => {};
  t.size = async () => {};
  t.fit = async () => {};
  // portraits of invented people (generated pictures, T2390): served here, never uploaded
  await ctx.route((u) => u.origin === cap.HOST && /demo-person-0\d/.test(u.search), (route) => {
    const n = /demo-person-(0\d)/.exec(route.request().url())[1];
    return route.fulfill({ status: 200, contentType: 'image/jpeg', body: fs.readFileSync(path.join(PEOPLE, `person-${n}.jpg`)) });
  });

  // ---- the film's own verbs ------------------------------------------------------------
  const say = async (text, top = false) => {
    caption = text;
    await page.evaluate(([c, up]) => { window.__demoCaption = c; const el = document.getElementById('demo-caption'); if (el) { el.textContent = c; el.classList.toggle('top', up); } }, [text, top]);
  };
  // v3 pace (the maintainer 2026-12-15): every pause is cut to 70 % of what reads comfortably
  const wait = (ms) => page.waitForTimeout(SHOTS ? Math.min(ms, 300) : Math.round(ms * 0.7));
  /** Glide the pointer to the middle of `loc` (or to a point of it: fx, fy in 0..1). */
  const glide = async (loc, fx = 0.5, fy = 0.5) => {
    await loc.waitFor({ timeout: 25000 });
    await loc.scrollIntoViewIfNeeded();
    const b = await loc.boundingBox();
    const to = [b.x + b.width * fx, b.y + b.height * fy];
    const n = Math.max(8, Math.round(Math.hypot(to[0] - mouse[0], to[1] - mouse[1]) / 30));
    await page.mouse.move(to[0], to[1], { steps: n });
    mouse = to;
    await wait(150);
  };
  const click = async (loc, fx, fy) => { await glide(loc, fx, fy); await page.mouse.down(); await page.mouse.up(); await wait(280); };
  const type = async (loc, text) => { await loc.pressSequentially(text, { delay: SHOTS ? 0 : 40 }); };
  const loaded = async () => { await settle(page, page.locator('body'), 20000); };
  let n = 0;
  const step = async (name, fn) => {
    log('step', name);
    if (ONLY && !ONLY.includes(name)) return;
    try { await fn(); } catch (e) {
      if (!SHOTS) throw e;
      // a trial run goes on, so one run shows every scene that breaks
      await page.screenshot({ path: path.join(SHOTS, `fail-${name}.png`) }).catch(() => {});
      log('FAILED', name, String(e.message || e).split('\n')[0]);
      await end();
      await page.keyboard.press('Escape').catch(() => {});
      return;
    }
    const broke = await end();
    if (broke) { if (!SHOTS) throw broke; log('BROKE', name, String(broke.message || broke)); }
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${String(++n).padStart(2, '0')}-${name}.png`) });
  };

  // ---- recording -------------------------------------------------------------------------
  let mouse = [640, 360];
  const frames = [];
  let cdp = null;
  // loading screens are cut out: frames that come while paused are dropped, and the time
  // they took is taken off every later frame, so the film goes straight to the loaded page
  let paused = false, pauseAt = 0, skip = 0;
  const now = () => Date.now() / 1000;
  const cut = async (fn) => {
    paused = true; pauseAt = now();
    try { await fn(); } finally { skip += now() - pauseAt; paused = false; }
    // the screencast sends a frame only when the screen changes: move the pointer a pixel
    // so the loaded page gets its first frame now, not with the next change
    await page.mouse.move(mouse[0] + 1, mouse[1]);
    await page.mouse.move(mouse[0], mouse[1]);
  };
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 't2390-frames-'));
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });

  await t.mode('live');
  await go('/pg_wyn005');
  await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
  await loaded();
  if (!SHOTS) {
    cdp = await ctx.newCDPSession(page);
    cdp.on('Page.screencastFrame', async (f) => {
      if (paused) { cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {}); return; }
      const file = path.join(dir, `f${String(frames.length).padStart(5, '0')}.jpg`);
      frames.push({ file, ts: f.metadata.timestamp - skip });
      fs.writeFileSync(file, Buffer.from(f.data, 'base64'));
      cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
    });
    await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: FRAME.width, maxHeight: FRAME.height, everyNthFrame: 1 });
  }

  const poster = path.join(OUT, 'demo-poster.png');
  // the poster: the page the film is proudest of, as a sharp picture rather than a video frame
  const still = async () => {
    if (SHOTS) return;
    await page.screenshot({ path: poster });
    execFileSync('python3', ['-c', 'import sys\nfrom PIL import Image\nImage.open(sys.argv[1]).convert("RGB").quantize(256, dither=Image.Dither.NONE).save(sys.argv[1], optimize=True)', poster]);
  };
  await story({ t, page, ctx, go, say, wait, glide, click, type, loaded, step, get, cut, still });

  let stopAt = 0;
  if (!SHOTS) {
    stopAt = now() - skip;
    await cdp.send('Page.stopScreencast');
    await new Promise((r) => setTimeout(r, 500));
  }
  await browser.close();
  if (SHOTS) { log('shots in', SHOTS); return; }

  // ---- frames -> mp4 -------------------------------------------------------------------------
  // each frame lasts until the next one; the last one holds the end card
  const list = frames.map((f, i) => `file '${f.file}'\nduration ${Math.max(0.001, ((frames[i + 1]?.ts ?? Math.max(stopAt, f.ts + 1)) - f.ts)).toFixed(4)}`).join('\n')
    + `\nfile '${frames[frames.length - 1].file}'\n`;
  fs.writeFileSync(path.join(dir, 'list.txt'), list);
  const mp4 = path.join(OUT, 'demo.mp4');
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', path.join(dir, 'list.txt'),
    '-vf', `fps=30,scale=${FRAME.width}:${FRAME.height}:flags=lanczos:out_range=tv,format=yuv420p`, '-c:v', 'libx264', '-preset', 'slow', '-crf', '30',
    '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-an', mp4], { stdio: 'inherit' });
  const secs = (Math.max(stopAt, frames[frames.length - 1].ts) - frames[0].ts).toFixed(1);
  log(`${frames.length} frames, ${secs} s -> ${mp4} (${(fs.statSync(mp4).size / 1048576).toFixed(2)} MB), poster ${poster} (${Math.round(fs.statSync(poster).size / 1024)} KB)`);
  fs.rmSync(dir, { recursive: true, force: true });
}

/** The film (v3, T2390): something happens all the time, a cut every 1.5 to 3 seconds. */
async function story({ t, page, ctx, go, say, wait, glide, click, type, loaded, step, get, cut, still }) {
  const R = Object.assign({}, ...['admin', 'database', 'designer', 'views', 'widgets'].map((f) => require(`./recipes/${f}.cjs`)));
  const text = (x) => page.getByText(x, { exact: true }).first();
  const open = (id, ready) => cut(async () => {
    await go('/' + id);
    await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    if (ready) await page.locator(ready).first().waitFor({ timeout: 25000 });
    await loaded();
    await page.waitForTimeout(300);
  });
  /** A picture recipe of the manual (recipes/*.cjs) as one quick shot: its loading is cut out. */
  const flash = async (file, caption, hold = 1500, fx = 0.5, fy = 0.4) => {
    await say(caption);
    let got = null;
    await cut(async () => {
      await page.keyboard.press('Escape').catch(() => {});
      got = await R[file](t);
      const loc = got && got.loc ? got.loc : got;
      if (loc) await loc.scrollIntoViewIfNeeded().catch(() => {});
      await loaded();
      await page.evaluate(() => document.getElementById('shot-crop')?.remove());
    });
    const loc = got && got.loc ? got.loc : got;
    if (loc && await loc.isVisible().catch(() => false)) await glide(loc, fx, fy).catch(() => {});
    await wait(hold);
  };
  const SHOT = (n) => (SHOTS ? page.screenshot({ path: path.join(SHOTS, n + '.png') }) : null);
  const fieldsOf = async (table) => {
    const f = await get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
    return Object.fromEntries((f.fields || f.list || f).map((x) => [x.title, x]));
  };
  const fid = (fields, name) => 'field_' + String(fields[name].id).replace('field_', '');

  // ---- 1. the data ------------------------------------------------------------------------
  await t.mode('live');
  await step('table', async () => {
    await say('Your business data, in tables you shape yourself');
    await open('pg_wyn005');
    await wait(700);
    await glide(text('BK-2026-0411'));
    await glide(text('BK-2026-0532'));
    await wait(700);
  });

  // ---- 2. a record, edited live -------------------------------------------------------------
  const ex = await fieldsOf('Field examples');
  await step('edit', async () => {
    // the record card shows one short section: the four kinds of value edited below
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Field examples').id}(\\?|$)`), (env) => {
      for (const lay of env.layouts) {
        const w = (name, extra = {}) => ({ type: 'field', config: { fieldId: fid(ex, name), lastKnownTitle: name, editable: true, ...extra } });
        lay.sections = [{ id: 'sec_demo', header: { ...lay.sections[0].header, title: 'Site job' }, body: { kind: 'composer',
          grid: [{ i: 'w_n', x: 0, y: 0, w: 12, h: 4 }, { i: 'w_s', x: 12, y: 0, w: 12, h: 4 }, { i: 'w_m', x: 0, y: 4, w: 12, h: 4 },
            { i: 'w_d', x: 12, y: 4, w: 12, h: 4 }, { i: 'w_c', x: 0, y: 8, w: 24, h: 4 }],
          widgets: { w_n: w('Name'), w_s: w('Single select', { selectStyle: 'filled' }), w_m: w('Multiple select'), w_d: w('Date'), w_c: w('Customer') } } },
          ...lay.sections.slice(1, 2)];
      }
      return env;
    });
    await say('Open a record and change it right there');
    await cut(async () => { await t.record('Field examples', 'Site Potsdam'); await page.waitForTimeout(400); });
    await wait(800);
    const card = page.locator('[data-widget-id="w_s"]');
    await say('Pick a status');
    await click(card, 0.3, 0.7);
    await wait(500);
    await click(page.getByText('Done', { exact: true }).last());
    await wait(900);
    await SHOT('edit-single');
    await say('Add tags');
    await click(page.locator('[data-widget-id="w_m"]'), 0.6, 0.7);
    await wait(500);
    await click(page.getByText('Outdoor', { exact: true }).last());
    await wait(400);
    await page.keyboard.press('Escape');
    await wait(700);
    await SHOT('edit-multi');
    await say('Set a date');
    await click(page.locator('[data-widget-id="w_d"]'), 0.3, 0.7);
    await wait(500);
    await click(page.getByRole('button', { name: '21', exact: true }).last());
    await wait(900);
    await SHOT('edit-date');
    await say('Link it to a customer');
    await click(page.locator('[data-widget-id="w_c"]').locator('svg.lucide-link, svg.lucide-link-2').last());
    await wait(900);
    await SHOT('edit-link-open');
    await click(page.getByText('Greenfield Council', { exact: true }).last());
    await wait(500);
    await click(page.getByText('Done', { exact: true }).last());
    await wait(900);
  });

  // ---- 3. buttons, automations, PDF ---------------------------------------------------------
  const bk = await get(`/api/baserow/tables/${t.tableNamed('Bookings').id}/data?limit=300`);
  const bkRows = bk.list || bk.rows || bk;
  await step('button', async () => {
    await t.fake('**/api/actions/run', { ok: true, kind: 'n8n', queued: false, result: { dialog: {
      title: 'Availability check', lines: ['BK-2026-0532: all 3 machines are free on the requested days.', 'Transport booked with the north yard truck.'],
      tables: [{ title: 'Machines', columns: ['Machine', 'Yard', 'Free from'], rows: [['Mini excavator 1.8 t', 'North yard', '21 Oct'], ['Plate compactor', 'North yard', '21 Oct'], ['Site dumper', 'South yard', '20 Oct']] }] } } });
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Bookings').id}(\\?|$)`), (env) => {
      for (const lay of env.layouts) {
        lay.sections[0].header.pdf = { ...(lay.sections[0].header.pdf || {}), enabled: true };
        lay.pdf = { ...(lay.pdf || {}), enabled: true };
        const bw = lay.sections.flatMap((s) => Object.values(s.body?.widgets || {})).find((x) => x.type === 'buttons');
        if (bw) bw.config.buttons.unshift({ id: 'b_check', label: 'Check availability', icon: 'Zap', color: 'blue', visibility: 'visible', action: { kind: 'n8n', workflow: 'availability' } });
      }
      return env;
    });
    await say('Buttons run your automations and show the answer');
    await cut(async () => { await t.record('Bookings', 'BK-2026-0532'); await page.waitForTimeout(500); });
    await wait(600);
    await click(page.getByText('Check availability', { exact: true }).first());
    await page.getByText('Availability check', { exact: true }).first().waitFor({ timeout: 8000 });
    await wait(2200);
    await SHOT('button-result');
  });
  await step('pdf', async () => {
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Bookings').id}(\\?|$)`), (env) => {
      for (const lay of env.layouts) lay.toolbarConfig = { ...(lay.toolbarConfig || {}), pdf: { ...(lay.toolbarConfig?.pdf || {}), enabled: true } };
      return env;
    });
    await page.route('**/api/pdf/**', (route) => route.continue());
    await say('Any record as a PDF, in one click');
    await cut(async () => {
      await go('/pg_wyn005');
      await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
      await loaded();
    });
    const row = text('BK-2026-0532').locator('xpath=ancestor::tr[1]');
    await glide(row.locator('td').first());
    await click(row.getByTitle('Open record').first());
    const printer = page.locator('button[title="Print or save this record as PDF"]').first();
    await cut(async () => { await printer.waitFor({ timeout: 25000 }); await loaded(); });
    await wait(500);
    await click(printer);
    await cut(async () => { await page.locator('div.fixed.inset-0 canvas').first().waitFor({ timeout: 90000 }); await page.waitForTimeout(1500); });
    await wait(2400);
    await SHOT('pdf');
    await page.unroute('**/api/pdf/**');
  });

  await step('kanban', async () => {
    await say('Drag a card to change its status');
    await open('pg_wyn003');
    await wait(600);
    const card = text('BK-2026-0310');
    await glide(card);
    const from = await card.boundingBox();
    const to = await text('Handed over').boundingBox();
    await page.mouse.down();
    await page.mouse.move(from.x + 20, from.y + 10, { steps: 4 });
    await page.mouse.move(to.x + 60, to.y + 160, { steps: 30 });
    await wait(300);
    await page.mouse.up();
    await wait(900);
  });

  // ---- 4. pictures: people and machines ----------------------------------------------------------
  const emp = await fieldsOf('Employees');
  const PHOTO = 'field_99901';
  const TEAM = [['Thomas Reed', '01'], ['Paul Harris', '07'], ['Emma Clarke', '02'], ['Ryan Brooks', '05'], ['Anna Lewis', '06']];
  const MORE = [['Lena Weber', 'Mechanic', 'South yard', '04'], ['Marco Diaz', 'Yard keeper', 'South yard', '03'], ['Mei Tanaka', 'Manager', 'North yard', '08']];
  const pic = (n) => [{ name: `demo-person-${n}`, visible_name: `portrait-${n}.jpg`, is_image: true, mime_type: 'image/jpeg', size: 40000, image_width: 480, image_height: 480, sig: 'demo', exp: 4102444800 }];
  const team = async (kind) => {
    const id = t.tableNamed('Employees').id;
    await t.fake(new RegExp(`/api/baserow/tables/${id}/fields(\\?|$)`), (j) => {
      (j.fields || j).push({ id: PHOTO, title: 'Photo', uidt: 'Attachment', base_uidt: 'Attachment', primary: false, description: null, system: false, options: [], dtxs: null, dtxp: null, meta: {} });
      return j;
    });
    const dress = (j) => {
      const list = j.list || j.rows || j.results;
      if (!list) return j;
      for (const r of list) { const hit = TEAM.find(([n]) => n === r['Full name']); if (hit) r.Photo = pic(hit[1]); }
      if (!list.some((r) => r.id === 9001)) {
        MORE.forEach(([n, job, yard, p], i) => list.push({ ...list[list.length - 1], Id: 9001 + i, id: 9001 + i, 'Full name': n, Job: job, Yard: yard, Photo: pic(p), Email: n.toLowerCase().replace(' ', '.') + '@northfield.example' }));
      }
      if (j.total != null) j.total = list.length;
      if (j.pageInfo?.totalRows != null) j.pageInfo.totalRows = list.length;
      return j;
    };
    await t.fake(new RegExp(`/api/baserow/tables/${id}/(data|rows/query)(\\?|$)`), dress);
    await t.fake(/\/api\/page-config\/pg_wyn004(\?.*)?$/, (cfg) => {
      for (const sec of cfg.views[0].sections) for (const w of sec.body?.layout || []) {
        const v = w.views[0];
        w.shared = { ...(w.shared || {}), tableId: id, developerFilter: { logicalOperator: 'and', conditions: [] } };
        Object.assign(v, { sort: [], group: [], userFilter: {}, visibleFields: [] });
        const lines = [{ size: 'main', visibility: 'always', fields: [{ fieldId: fid(emp, 'Full name') }] }, { size: 'small', visibility: 'always', fields: [{ fieldId: fid(emp, 'Job') }, { fieldId: fid(emp, 'Yard') }] }];
        v.type = kind;
        v.typeConfig = kind === 'kanban'
          ? { stackFieldId: fid(emp, 'Job'), showUncategorized: false, cardSize: 'M', autoHeight: true, photoFieldId: PHOTO, lines }
          : { photoFieldId: PHOTO, cardSize: 'M', lines };
        w.views = [v];
        w.viewAccess = { ...(w.viewAccess || {}), enabledTypes: [v.type], defaultViewId: v.viewId, allowUserSwitch: false };
        if (w.config) w.config.title = 'Team';
      }
      return cfg;
    });
  };
  const fleetFields = await fieldsOf('Equipment');
  const cell = (name) => ({ fieldId: fid(fleetFields, name) });
  const fleet = (kind) => t.fake(/\/api\/page-config\/pg_wyn004(\?.*)?$/, (cfg) => {
    for (const sec of cfg.views[0].sections) for (const w of sec.body?.layout || []) {
      const v = w.views[0];
      v.sort = []; v.group = []; v.userFilter = {};
      if (kind === 'kanban') {
        v.type = 'kanban';
        v.typeConfig = { stackFieldId: fid(fleetFields, 'State'), showUncategorized: false, cardSize: 'M', autoHeight: true, photoFieldId: fid(fleetFields, 'Photo'),
          lines: [{ size: 'main', visibility: 'always', fields: [cell('Name')] }, { size: 'small', visibility: 'always', fields: [cell('Inventory number')] }] };
      } else {
        v.type = 'gallery';
        v.typeConfig = { photoFieldId: fid(fleetFields, 'Photo'), cardSize: 'M',
          lines: [{ size: 'main', visibility: 'always', fields: [cell('Name')] }, { size: 'small', visibility: 'always', fields: [cell('Inventory number'), cell('State')] }] };
      }
      w.views = [v];
      w.viewAccess = { ...(w.viewAccess || {}), enabledTypes: [v.type], defaultViewId: v.viewId, allowUserSwitch: false };
    }
    return cfg;
  });
  await step('team', async () => {
    await team('gallery');
    await say('Your team, with photos');
    await open('pg_wyn004', 'img');
    await wait(900);
    await glide(page.locator('[data-widget-id] img').nth(2));
    await wait(1100);
  });
  await step('team-board', async () => {
    await team('kanban');
    await say('Or a board by job');
    await open('pg_wyn004', 'img');
    await wait(900);
    await glide(page.locator('[data-widget-id] img').nth(4));
    await wait(900);
  });
  await step('covers', async () => {
    await fleet('kanban');
    await say('The whole fleet as cards with pictures');
    await open('pg_wyn004', 'img');
    await wait(900);
    await glide(page.locator('[data-widget-id] img').nth(2));
    await wait(1000);
  });
  await step('gallery', async () => {
    await fleet('gallery');
    await say('Or as a photo gallery: click to enlarge');
    await open('pg_wyn004', 'img');
    await wait(800);
    await click(page.locator('[data-widget-id] img').nth(3));
    await wait(1800);
  });

  // ---- 5. calendar, map, charts -----------------------------------------------------------------------
  await step('calendar', async () => {
    await say('Inspections on a calendar');
    await open('pg_wyn007');
    await wait(700);
    const ev = page.locator('[data-widget-id]').first().getByText(/^IN-/).first();
    if (await ev.count()) { await click(ev); await wait(1300); } else await wait(1300);
  });
  await step('map', async () => {
    await say('Deliveries on a map');
    await open('pg_ux_log', '.leaflet-tile-loaded');
    await wait(700);
    await glide(page.locator('.leaflet-marker-icon').nth(4));
    await wait(1300);
  });
  await step('chart', async () => {
    await say('Charts and tiles that count for you');
    await open('pg_ux_rap', '.recharts-surface');
    await cut(async () => {   // not filmed: the caption and the pointer step aside for the poster
      const aside = (v) => page.evaluate((x) => { for (const id of ['demo-cursor', 'demo-caption']) document.getElementById(id).style.visibility = x; }, v);
      await aside('hidden');
      await still();
      await aside('');
    });
    await wait(700);
    await glide(page.getByText('Earthmoving', { exact: true }).nth(1), 0.9, -4);
    await wait(1100);
  });

  // ---- 6. every kind of widget, fast ------------------------------------------------------------------
  const MONTAGE = [
    ['pg_wyn002', 'Timeline'], ['pg_ux_plan', 'Scheduler board'], ['pg_ux_przyj', 'Wizard and calculator'],
    ['pg_ux_struk', 'Tree and matrix'], ['pg_ux_wyd', 'Scanner and list'], ['pg_ux_wmd', 'Master and detail'],
    ['pg_wyn006', 'Timer'], ['pg_ux_prod', 'Production tree'], ['pg_wyn008', 'Pivot table'],
    ['pg_wyn001', 'Tiles, alerts, activity, image, text'],
  ];
  await step('montage', async () => {
    for (const [id, name] of MONTAGE) {
      await say(`Widgets: ${name}`);
      await open(id);
      const ws = page.locator('[data-widget-id]');
      const n = await ws.count();
      await glide(ws.nth(Math.min(1, n - 1)), 0.5, 0.3).catch(() => {});
      await wait(700);
    }
  });
  await step('drawing', async () => {
    await say('Drawings and 3D models open in the browser');
    await open('pg_ux_dok');
    await click(page.locator('[title*="bracket-fb-120.step"], [alt*="bracket-fb-120.step"]').first());
    await cut(async () => { await page.locator('canvas').first().waitFor({ timeout: 30000 }); await page.waitForTimeout(3500); });
    await wait(2200);
    await SHOT('drawing');
  });
  await step('dark', async () => {
    await say('Light or dark: your choice');
    await open('pg_ux_rap', '.recharts-surface');
    await wait(500);
    await click(page.getByTitle(/Appearance/).first());
    await wait(500);
    await click(page.getByText('Dark', { exact: true }).last());
    await wait(1600);
    await click(page.getByTitle(/Appearance/).first());
    await wait(300);
    await click(page.getByText('Light', { exact: true }).last());
    await wait(700);
  });

  // ---- 7. Ask AI ---------------------------------------------------------------------------------------------
  await step('ask-ai', async () => {
    const bookings = await fieldsOf('Bookings');
    await t.fake('**/api/ai/operator', { conditions: [{ field: fid(bookings, 'Status'), operator: 'equal', value: 'Handed over' }],
      logicalOperator: 'and', mode: 'view', sort: [{ fieldId: fid(bookings, 'To'), desc: true }], group: [], columns: [],
      explanation: 'Bookings handed over and not yet returned, latest return first', dropped: [], rawQuery: '' });
    await t.fake(/\/api\/page-config\/pg_wyn005(\?.*)?$/, (cfg) => {
      for (const s of cfg.views[0].sections) for (const w of s.body?.layout || []) for (const v of w.views || []) if (v.type === 'table') Object.assign(v.typeConfig, { userFilterButton: true });
      return cfg;
    });
    await say('Ask in plain words: AI proposes the view');
    await open('pg_wyn005');
    await wait(500);
    await click(page.getByTitle('Describe what you want to see').first());
    const box = page.getByPlaceholder(/^Describe what you want to see/);
    await box.waitFor({ timeout: 8000 });
    await type(box, 'Equipment out on rent, latest return first');
    await page.keyboard.press('Control+Enter');
    await page.getByText('Proposed view').first().waitFor({ timeout: 10000 });
    await wait(1800);
  });

  // ---- 8. the platform underneath: quick cuts ---------------------------------------------------------------
  await t.mode('design');
  await step('power', async () => {
    await flash('admin-webhook-calls.png', 'Webhooks, with every call logged', 1500, 0.5, 0.5);
    await flash('auto-editor-graph.png', 'Automations, drawn as a flow', 1500, 0.5, 0.5);
    await flash('auto-run-history.png', 'Every run, step by step', 1500, 0.5, 0.5);
    await flash('admin-api-data-token-new.png', 'API tokens for your other systems', 1500, 0.5, 0.6);
    await flash('admin-roles-list.png', 'Roles for your people', 1300, 0.5, 0.3);
    await flash('admin-roles-row-visibility.png', 'Each role sees only its rows', 1400, 0.5, 0.3);
    await flash('admin-permissions-field-hidden.png', 'and only its fields', 1400, 0.5, 0.5);
  });
  await step('view-as', async () => {
    await say('Check it: view the page as that role');
    await cut(async () => { await go('/pg_wyn004'); await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 }); await loaded(); });
    await click(page.locator('[data-mode-segment="View-As"]'));
    await wait(400);
    await click(page.getByText('Driver', { exact: true }).last());
    await wait(300);
    await click(page.getByRole('button', { name: /^Apply preview/ }).first());
    await cut(async () => { await page.waitForTimeout(1200); await loaded(); });
    await wait(1400);
    await page.getByRole('button', { name: /Exit/ }).first().click();
    await page.waitForTimeout(800);
    await t.mode('design');
  });
  await step('database', async () => {
    await flash('db-editor-toolbar.png', 'The database itself: tables and fields', 1500, 0.3, 0.3);
    await flash('db-table-access.png', 'Who may open each table', 1400, 0.5, 0.5);
    await flash('admin-server-stats.png', 'And a live look at the server', 1500, 0.5, 0.5);
  });

  // ---- 9. build it yourself --------------------------------------------------------------------------------
  await step('designer', () => designer({ t, page, open, wait, click, glide, type, say, SHOT }));
  await step('dock', async () => {
    await say('The setup window docks where you need it');
    await t.mode('design');
    // starts floating beside the chart; docked it takes 520 px of the page
    await page.evaluate(() => localStorage.setItem('setupWin:pageWidget', JSON.stringify({ mode: 'float', x: 760, y: 90, w: 620, h: 660, dockW: 520 })));
    await open('pg_ux_rap', '.recharts-surface');
    await wait(400);
    const w = page.locator('[data-widget-id]').nth(4);
    await glide(w, 0.5, 0.5);
    await page.mouse.dblclick(...(await (async () => { const b = await w.boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; })()));
    await page.locator('[data-wcp-chapter]').first().waitFor({ timeout: 8000 });
    await wait(800);
    await say('Dock it right');
    await click(page.getByTitle('Dock right').first());
    await wait(1100);
    await say('Dock it left');
    await click(page.getByTitle('Dock left').first());
    await wait(1100);
    await say('Or drag it free, anywhere');
    // grabbed by the title in its header: a button there would take the click instead
    const head = page.locator('[data-wcp-chapter]').first().locator('xpath=ancestor::*[contains(@class,"fixed")][1]').getByText(/^Chart\s+—/i).first();
    const hb = await head.boundingBox();
    const from = [hb.x + hb.width * 0.5, hb.y + hb.height / 2];
    await page.mouse.move(from[0], from[1], { steps: 10 });
    await page.mouse.down();
    await page.mouse.move(from[0] + 30, from[1] + 10, { steps: 5 });
    await page.mouse.move(640, 200, { steps: 35 });
    await page.mouse.up();
    await wait(2200);
    const fb = await page.locator('[data-wcp-chapter]').first().locator('xpath=ancestor::*[contains(@class,"fixed")][1]').boundingBox();
    log('setup window after the drag', JSON.stringify(fb));
    await SHOT('dock-float');
  });
  await step('end', async () => {
    await say('');
    await page.setContent(`<!doctype html><html><body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
      background:#fffaf2;font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;color:#1f2937">
      <div style="text-align:center">
        <div style="display:flex;align-items:center;justify-content:center;gap:18px">
          <div style="width:96px;height:96px">${LOGO}</div>
          <div style="font-size:72px;font-weight:700;letter-spacing:-1px">edablo</div>
        </div>
        <div style="font-size:26px;margin-top:18px;color:#4b5563">The open-source panel builder for your business data</div>
        <div style="font-size:30px;font-weight:600;margin-top:42px;color:#c2410c">github.com/edablo/edablo</div>
        <div style="font-size:18px;margin-top:14px;color:#6b7280">Free software under the GNU AGPL-3.0</div>
      </div></body></html>`);
    await wait(3500);
  });
}
async function designer({ t, page, open, wait, click, glide, type, say, SHOT }) {
  await say('Build it yourself: add a widget in a few clicks');
  await t.mode('design');
  await open('pg_wyn009');
  await wait(1200);
  const zone = page.locator('[data-tour="addwidget"] > div').last();
  await zone.scrollIntoViewIfNeeded();
  await click(zone);
  await page.getByText('Add widget', { exact: true }).first().waitFor({ timeout: 8000 });
  await wait(900);
  await click(page.getByText('Chart', { exact: true }).last());
  await page.locator('[data-wcp-chapter="data"]').waitFor({ timeout: 10000 });
  await wait(700);
  await click(page.getByTitle('— select table —').first());
  await wait(500);
  await click(page.getByText('Customers', { exact: true }).last());
  await wait(900);
  await click(page.getByRole('button', { name: 'Display', exact: true }).last());
  await wait(800);
  await click(page.locator('[data-wcp-chapter]').getByText('Search field').first());
  await wait(600);
  await click(page.getByText('Type', { exact: true }).last());
  await wait(900);
  await click(page.getByRole('button', { name: 'Title & frame', exact: true }).last());
  await wait(700);
  const title = page.getByPlaceholder('e.g. Page heading').first();
  await click(title);
  await type(title, 'Customers by type');
  await wait(500);
  await click(page.locator('[data-wcp-chapter]').getByRole('button', { name: 'Card', exact: true }).first());
  await wait(700);
  await SHOT('probe-f');
  const win = page.locator('[data-wcp-chapter]').first().locator('xpath=ancestor::*[contains(@class,"fixed") or @role="dialog"][1]');
  await click(win.locator('button:has(svg.lucide-x)').first());
  await wait(600);
  const fresh = page.locator('[data-widget-id]').last();
  await fresh.scrollIntoViewIfNeeded();
  await page.mouse.wheel(0, 400);
  await wait(900);
  await say('Your new chart, live on the page', true);
  await glide(fresh, 0.45, 0.55);
  await wait(2200);
}
// T2395: the tutorial recorder (backend/scripts/video/tutorial.cjs) draws the same caption and pointer
module.exports = { overlay };
if (require.main === module) main().catch((e) => { console.error('FAIL ', e); process.exit(1); });
