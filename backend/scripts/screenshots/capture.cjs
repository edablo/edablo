#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2350 -- the product screenshots, taken by a machine: every widget type, view type,
 * chart variant, record-card widget and settings screen of the demo tenant demo-rental,
 * as PNGs in docs/screenshots/ plus manifest.json (key -> files; keys: catalog.cjs).
 *
 * WHAT to shoot is not a list here: the script reads the PUBLISHED page configs and
 * card layouts of the tenant and photographs the first widget that shows each key, so
 * a type added to the demo seed gets its picture on the next run.
 *
 * Same picture every time: demo-rental is re-seeded with DEMO_TODAY, the browser's clock is
 * pinned to that day, the times of edits and comments (real, made by the activity seed)
 * are spaced evenly before it, animations are off. Map tiles come from the network.
 *
 * Nobody's data: a user whose address is not on example.com is replaced by an invented
 * one in every API answer, and a picture whose page still shows another address FAILS
 * the run. Nothing is written: every saving request is refused in the browser.
 *
 * Run (from the development machine; the two seeds run on the production host first):
 *   DEMO_TODAY=2026-12-19 python3 backend/scripts/seed_demo_northfield.py
 *   DEMO_TODAY=2026-12-19 python3 backend/scripts/seed_demo_northfield_activity.py < <cred>
 * DEMO_TODAY is the day of the run: the demo's formulas and filters read the server's date.
 *   NODE_PATH=/path/to/smoke-install/node_modules \
 *     node backend/scripts/screenshots/capture.cjs [--out DIR] [--only TEXT]
 * --only re-takes the files whose name contains TEXT and updates just those in the manifest.
 * --part manual takes only the pictures of manual.cjs (setup windows, field editor, menus).
 * SHOTS_DIST=frontend/dist shows that build instead of the one the beta serves: a new
 * screen needs its picture BEFORE CI lets the beta have it.
 */
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');
const { expectedKeys, widgetKeys, IMPOSSIBLE } = require('./catalog.cjs');
const manualPictures = require('./manual.cjs');
const { DAY, NOW, dressed, OWN, standIns, prepareStandIns } = require('./demo.cjs');

const ROOT = path.resolve(__dirname, '../../..');
const arg = (name, dflt) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : dflt; };
const OUT = path.resolve(arg('--out', path.join(ROOT, 'docs/screenshots')));
const ONLY = arg('--only', '');
/** --only a,b,c: files whose name contains one of these. */
const wants = (file) => !ONLY || ONLY.split(',').some((x) => file.includes(x));
const PART = arg('--part', '');
const PARTIAL = Boolean(ONLY || PART);   // the rest of the folder and of the manifest stays
const HOST = process.env.SHOTS_HOST || 'https://demo-rental.example.com';
const DOMAIN = new URL(HOST).hostname.split('.').slice(-2).join('.');   // our own address is not for a picture
const LOGIN = process.env.SHOTS_LOGIN || 'claude.nf@example.com';
const CRED = process.env.SHOTS_CRED || '/srv/.edablo-demo-rental-claude.cred';
const WIDE = { width: 1440, height: 900 };
const TALL = { width: 1440, height: 2000 };   // a widget is cut off at the window edge, so crops get a tall one

const MAX_H = 1000;

const PEOPLE = [['Thomas Reed', 'thomas.reed@northfield.example'], ['Emma Clarke', 'emma.clarke@northfield.example'], ['Ryan Brooks', 'ryan.brooks@northfield.example']];
const FICTIONAL = /@(?:[a-z0-9-]+\.)*(?:example\.(?:com|org|net)|[a-z0-9-]+\.(?:example|demo))$/i;
const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const TIMED = /^\/api\/(audit|comments|provision|snapshots|recovery|webhooks|automations|api-tokens|tokens|ai)\b/;

const expected = new Set(expectedKeys(ROOT));
const shots = [];
const failures = [];
const refused = new Set();
let swaps = [];
const realNames = [];   // words no picture may show
/** A name as the logs may hold it: either order, with and without diacritics. */
const spellings = (name) => {
  const w = String(name || '').trim().split(/\s+/).filter(Boolean);
  const flat = (x) => x.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l').replace(/Ł/g, 'L');
  return [...new Set([w, [...w].reverse()].map((x) => x.join(' ')).filter(Boolean).flatMap((x) => [x, flat(x)]))];
};
const log = (...a) => console.log('[shots]', ...a);
const slug = (key) => key.replace(/[^a-z0-9]+/gi, '-');
/** A picture is named after the most telling of the keys it is the first to show. */
const nameOf = (fresh) => slug(fresh.find((k) => k.startsWith('feature:')) || fresh.find((k) => k.startsWith('chart:bar:') && !k.endsWith('vertical'))
  || fresh.find((k) => /^(chart|linked|view):/.test(k) && k !== 'chart:bar') || fresh[fresh.length - 1]) + '.png';

/** Real moments -> evenly spaced ones before the pinned hour. Two entries of the same
 *  second stay apart: `oldestFirst` says which of them the list means as the newer. */
function retime(json, oldestFirst) {
  const real = Date.now();
  const at = (v) => {
    const ms = typeof v === 'string' && /^\d{4}-\d\d-\d\d[T ]\d\d:\d\d/.test(v) ? Date.parse(v)
      : typeof v === 'number' && v > 1.7e9 && v < 2.2e9 ? v * 1000
        : typeof v === 'number' && v > 1.7e12 && v < 2.2e12 ? v : NaN;
    return ms > real - 200 * 864e5 && ms < real + 864e5 ? ms : null;
  };
  const seen = [];
  const walk = (o, f) => {
    if (Array.isArray(o)) return o.map((x) => walk(x, f));
    if (o && typeof o === 'object') return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, walk(v, f)]));
    return f(o);
  };
  walk(json, (v) => { const ms = at(v); if (ms != null) seen.push([ms, seen.length]); return v; });
  const rank = new Map([...seen].sort((a, b) => b[0] - a[0] || (oldestFirst ? b[1] - a[1] : a[1] - b[1])).map(([, i], k) => [i, k]));
  let n = 0;
  return walk(json, (v) => {
    const ms = at(v);
    if (ms == null) return v;
    const t = NOW.getTime() - (rank.get(n++) + 1) * 47 * 60e3;
    return typeof v === 'string' ? new Date(t).toISOString() : v > 1e12 ? t : Math.floor(t / 1000);
  });
}

async function newContext(browser, extra = {}) {
  const ctx = await browser.newContext({ viewport: WIDE, deviceScaleFactor: 1, locale: 'en-GB', timezoneId: 'Europe/Warsaw', colorScheme: 'light', ...extra });
  await ctx.addCookies([{ name: 'edablo_channel', value: 'beta', url: HOST }]);
  await ctx.addInitScript(() => {
    localStorage.setItem('edablo:lang', 'en');
    localStorage.setItem('edablo_theme', 'light');
    localStorage.setItem('edablo_tour_seen', '1');   // a fresh login is greeted by the tour, over the picture
  });
  // T2375: the manual shows what a picture linked from another website looks like (blocked), with
  // an invented *.example address. That one is staged, so its report does not go to GlitchTip.
  // Every other report does: the first full run found a real one (the Stat formula preview).
  await ctx.route((u) => /^\/api\/\d+\/security\/$/.test(u.pathname), (route) => {
    let host = '';
    try { host = new URL(JSON.parse(route.request().postData())['csp-report']['blocked-uri']).hostname; } catch { /* "eval", "inline": not an address */ }
    return host.endsWith('.example') ? route.abort() : route.continue();
  });
  await ctx.route((u) => u.origin === HOST && u.pathname.startsWith('/api/'), async (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    const saves = ['PUT', 'PATCH', 'DELETE'].includes(req.method())
      || (req.method() === 'POST' && /page-config|sidebar|record-layouts|record-forms|publish|\/rows\b|comments|user-prefs|logout/.test(p));
    if (saves) { refused.add(`${req.method()} ${p}`); return route.fulfill({ status: 403, contentType: 'application/json', body: '{"detail":"screenshots never write"}' }); }
    if (/stream|\/events|sse/.test(p) || req.method() !== 'GET') return route.continue();
    let res;
    try { res = await route.fetch(); } catch { return route.abort().catch(() => {}); }
    if (!/json/.test(res.headers()['content-type'] || '')) return route.fulfill({ response: res });
    let body;
    try { body = await res.text(); } catch { return route.abort().catch(() => {}); }   // the page moved on
    for (const [from, to] of swaps) body = body.split(from).join(to);
    if (TIMED.test(p)) { try { body = JSON.stringify(retime(JSON.parse(body), p.startsWith('/api/comments'))); } catch { /* not json after all */ } }
    if (/^\/api\/(page-config|record-layouts)\//.test(p)) { try { body = JSON.stringify(dressed(p, JSON.parse(body))); } catch { /* not json after all */ } }
    return route.fulfill({ response: res, body });
  });
  return ctx;
}

/** T2357: a page only a self-hosted installation has, on the demo tenant of our servers:
 *  /me says `single`, and the page's own data comes from the real backend module, run here
 *  on an .env with a few services filled in -- not from a hand-made answer. */
let selfHosted = false;   // main() switches it off again: the manual shows every screen
async function asSelfHosted(ctx) {
  selfHosted = true;
  const env = { EDABLO_PUBLIC_URL: 'https://panel.example.com', EDABLO_SMTP_HOST: 'smtp.example.com', EDABLO_SMTP_USER: 'panel@example.com', EDABLO_SMTP_PASSWORD: 'x',
    N8N_WEBHOOK_HOSTS: 'n8n.example.com', N8N_WEBHOOK_SECRET: 'x', ANTHROPIC_API_KEY: 'x', COMPOSE_PROFILES: 'pdf', GEO_PROVIDER: 'locationiq' };
  const body = execFileSync('python3', ['-c', `
import json, sys
sys.path.insert(0, sys.argv[1])
from backend import integrations as i, update_check as u
env = json.loads(sys.argv[2])
print(json.dumps({"items": i.status(env), "addresses": i.addresses(env), "docs": i.docs_url(u.default_image())}))
`, ROOT, JSON.stringify(env)], { encoding: 'utf8' });
  const at = (p) => (u) => u.origin === HOST && u.pathname === p;
  await ctx.route(at('/api/auth/me'), async (route) => {
    if (!selfHosted) return route.fallback();
    const res = await route.fetch();
    return route.fulfill({ response: res, json: { ...(await res.json()), edablo_mode: 'single', self_hosted: true } });
  });
  // T2358: Settings > About, "Installation". The shape of backend/installation.py describe()
  // for one company (test_selfhosted_multi.py pins the fields the screen reads).
  await ctx.route(at('/api/installation'), (route) => !selfHosted ? route.fallback() : route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ self_hosted: true, mode: 'single', domain: 'example.com', domain_configured: true,
      is_operator: false, can_switch: true, company_name: 'Northfield Rentals', company_subdomain: 'northfield', company_address_template: 'https://{name}.example.com',
      company_address_after: 'https://northfield.example.com',
      operator_address_after: 'https://panel.example.com' }) }));
  await ctx.route(at('/api/integrations'), (route) => !selfHosted ? route.fallback() : route.fulfill({ status: 200, contentType: 'application/json', body }));
}

/** T2436: the demo company has no key and no copy, and screenshots never write, so this
 *  screen gets invented ones: a key that was set and one finished copy. */
async function demoCopies(ctx) {
  const at = `${DAY}T08:00:00Z`;
  const recipient = 'age1example', who = 'owner@northfield.example';
  await ctx.route((u) => u.pathname === '/api/copies', (route) => route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ needs_code: false, daily: { enabled: true, hour: 20, tz: 'Europe/Warsaw' },
      computers: [{ id: 'a', name: 'Daily copy to a computer', created_at: at, last_used_at: at }], key: { recipient, confirmed_at: at, confirmed_by: who },
      list: [{ id: 1, status: 'ready', with_files: true, recipient, size_bytes: 48_600_000, created_at: at, finished_at: at, downloaded_at: at, downloaded_by: who,
        summary: { tables: 14, rows: 2310, attachments: 96, missing: 0, interfaces: true, snapshot_at: at } }] }) }));
  await ctx.route((u) => u.pathname === '/api/copy-uploads', (route) => route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ upload: null, part: 1 }) }));
}

/** SHOTS_DIST: the interface comes from a local build, the data from the beta. */
async function localBuild(ctx) {
  const dist = path.resolve(process.env.SHOTS_DIST);
  const types = { '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html', '.svg': 'image/svg+xml' };
  await ctx.route((u) => u.origin === HOST && u.pathname.startsWith('/panel'), (route) => {
    // /panel/set-view-as is a POST (T2410): answered with index.html, the switch to Live never reloads.
    // fallback, not continue: the guard that lets only a film's own saves through still sees it.
    if (route.request().method() !== 'GET') return route.fallback();
    const rel = new URL(route.request().url()).pathname.replace(/^\/panel\/?/, '');
    const file = path.join(dist, rel);
    const hit = rel && file.startsWith(dist + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile();
    if (!hit && /\.[a-z0-9]+$/.test(rel)) return route.continue();
    const p = hit ? file : path.join(dist, 'index.html');
    return route.fulfill({ status: 200, path: p, contentType: types[path.extname(p)] });
  });
}

/** Loaded = no spinner or skeleton left inside, and the markup stopped changing. */
async function settle(page, loc, ms = 20000) {
  const end = Date.now() + ms;
  let prev = '', same = 0;
  while (Date.now() < end) {
    const cur = await loc.evaluate((el) => {
      const busy = [...el.querySelectorAll('.animate-spin, .animate-pulse, .edablo-skeleton')].some((x) => x.getClientRects().length);
      const imgs = [...el.querySelectorAll('img')].some((i) => {   // a lazy one below the fold never loads
        const b = i.getBoundingClientRect();
        return !i.complete && b.bottom > 0 && b.top < window.innerHeight;
      });
      return busy || imgs ? '' : `${el.innerHTML.length}:${el.textContent.length}`;
    }).catch(() => '');
    same = cur && cur === prev ? same + 1 : 0;
    prev = cur;
    if (same >= 3) return true;
    await page.waitForTimeout(350);
  }
  return false;
}

async function shoot(page, loc, file, keys, title, pad = 0) {
  const wanted = keys.filter((k) => expected.has(k));
  if (!wants(file)) return;
  const region = loc || page.locator('body');
  if (!(await settle(page, region))) failures.push(`${file}: still loading after 20 s`);
  const read = () => region.evaluate((el) => el.innerText + ' ' + [...el.querySelectorAll('input')].map((i) => i.value).join(' '));
  // T2555: a setting shows "#field_123" until the field names are loaded, and for good when
  // the field is not one of the widget's table. Wait for the first, refuse the second.
  let text = await read();
  for (const end = Date.now() + 15000; /#field_/.test(text) && Date.now() < end; text = await read()) await page.waitForTimeout(350);
  if (/#field_/.test(text)) { failures.push(`${file}: shows a field id instead of its name -- not saved`); return; }
  const leak = (text.match(EMAIL) || []).filter((e) => !FICTIONAL.test(e));
  if (leak.length) { failures.push(`${file}: shows ${leak.length} address(es) outside the fictional domains -- not saved`); return; }
  if (DOMAIN !== 'example.com' && text.includes(DOMAIN)) { failures.push(`${file}: shows the address ${DOMAIN} -- not saved`); return; }
  if (realNames.some((n) => text.toLowerCase().includes(n.toLowerCase()))) { failures.push(`${file}: shows the name of a real person -- not saved`); return; }
  if (/Something went wrong|This page doesn't exist|Widget error|no longer available on this table|No columns selected/i.test(text)) failures.push(`${file}: an error message is on the picture`);
  await page.mouse.move(0, 0);
  // the clock stands still, and Leaflet fades its tiles in by the clock
  const opt = { path: path.join(OUT, file), animations: 'disabled', caret: 'hide', timeout: 20000,
    style: '.leaflet-tile { opacity: 1 !important }' };
  if (loc) {   // a list of 200 cards is one very tall element: keep its top
    await loc.evaluate((el) => el.scrollIntoView({ block: 'start' }));
    await page.waitForTimeout(150);
    const b = await loc.boundingBox();
    const v = page.viewportSize();
    const x = Math.max(0, b.x - pad), y = Math.max(0, b.y - pad);
    opt.clip = { x, y, width: Math.min(b.width + 2 * pad, v.width - x), height: Math.min(b.height + 2 * pad, keys.length ? MAX_H : 1400, v.height - y) };
  }
  await page.screenshot(opt);
  shots.push({ file, keys: wanted, title });
  log(file, wanted.join(' '));
}

async function attempt(name, fn) {
  try { await fn(); } catch (e) {
    failures.push(`${name}: ${String(e.message).split('\n').slice(0, 4).join(' | ').slice(0, 300)}`);
    if (process.env.SHOTS_DEBUG && attempt.page) {   // what the screen looked like when it went wrong
      console.error(`[shots] ${failures[failures.length - 1]}`);
      await attempt.page.screenshot({ path: path.join(process.env.SHOTS_DEBUG, `fail-${name.replace(/\W+/g, '-').slice(0, 60)}.png`) }).catch(() => {});
    }
  }
}

/** The pages, widgets, cards and screens of T2350: one picture per key of catalog.cjs. */
async function basePictures({ ctx, page, get, go, pages }) {
  // ---- whole pages, then one crop per key ------------------------------------
  const covered = new Set();
  standIns.on = false;   // a whole page is shown as it is
  for (const pg of pages) {
    await attempt('page ' + pg.id, async () => {
      await go('/' + pg.id);
      await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
      await shoot(page, null, `page-${slug(pg.id)}.png`, pg.id === 'nf_reports' ? ['screen:section'] : [], 'Page ' + pg.id);
    });
  }
  standIns.on = true;
  await page.setViewportSize(TALL);
  for (const pg of pages) {
    const todo = [];
    for (const w of pg.items) {
      const fresh = widgetKeys(w).filter((k) => expected.has(k) && !covered.has(k));
      if (!fresh.length) continue;
      fresh.forEach((k) => covered.add(k));
      todo.push([w, fresh]);
    }
    if (!todo.length) continue;
    await go('/' + pg.id);
    for (const [w, fresh] of todo) {
      await attempt(`${pg.id} ${w.type}`, async () => {
        const loc = page.locator(`[data-widget-id="${w.id}"]`).first();
        await loc.waitFor({ timeout: 25000 });
        await settle(page, loc);
        if (fresh.includes('feature:table:hierarchy')) {   // opens closed; the picture is about the levels
          for (let i = 0; i < 8; i++) {
            const closed = loc.locator('button[aria-expanded="false"][title^="Expand ("]').first();
            if (!(await closed.count())) break;
            await closed.click();
          }
          await loc.evaluate((el) => el.querySelectorAll('*').forEach((x) => { if (x.scrollTop) x.scrollTop = 0; }));
        }
        await shoot(page, loc, nameOf(fresh), widgetKeys(w),
          w.config?.title || w.views?.[0]?.name || w.type);
      });
    }
  }

  // ---- record cards ------------------------------------------------------------
  const tables = await get('/api/baserow/tables');
  const cards = [];
  for (const t of (Array.isArray(tables) ? tables : tables.tables || tables.list || [])) {
    const env = await get('/api/record-layouts/' + t.id);
    const lay = (env?.layouts || []).find((l) => l.default) || env?.layouts?.[0];
    const kinds = new Set((lay?.sections || []).flatMap((s) => Object.values(s.body?.widgets || {}).map((w) => w.type)));
    if (lay) cards.push({ t, lay, kinds: kinds.size });
  }
  cards.sort((a, b) => b.kinds - a.kinds);   // the richest card first, so one record shows most of them
  for (const { t, lay } of cards) {
    const todo = [];
    for (const s of lay.sections || []) {
      for (const [wid, w] of Object.entries(s.body?.widgets || {})) {
        const keys = ['record:' + w.type, ...(w.type === 'linked' ? widgetKeys({ ...w.config.envelope, type: 'linked' }, 'linked:') : [])];
        // a linked widget is shown by the views only a card can have, not by a plain table in one
        if (w.type === 'linked' && !keys.some((k) => k.startsWith('linked:') && expected.has(k))) continue;
        const fresh = keys.filter((k) => expected.has(k) && !covered.has(k));
        if (!fresh.length) continue;
        fresh.forEach((k) => covered.add(k));
        todo.push([wid, keys, fresh, w]);
      }
    }
    const title = t.name || t.title || String(t.id);
    if (!todo.length) continue;
    const rowId = await fullestRow(get, t.id, todo.some(([, k]) => k.includes('record:comments') || k.includes('record:history')));
    if (!rowId) { failures.push(`table ${title}: no row to open`); continue; }
    const url = `/nf_dashboard/r/${t.id}/${rowId}/${lay.layoutId}`;
    if (!covered.has('feature:record:card') && todo.some(([, k]) => k.includes('record:stages'))) {
      await attempt('record card', async () => {
        await page.setViewportSize(WIDE);
        await go(url);
        await page.locator(`[data-widget-id="${todo[0][0]}"]`).first().waitFor({ timeout: 25000 });
        covered.add('feature:record:card');
        await shoot(page, null, 'feature-record-card.png', ['feature:record:card'], title);
        await page.setViewportSize(TALL);
      });
    }
    await go(url);
    for (const [wid, keys, fresh, w] of todo) {
      await attempt(`card ${title} ${w.type}`, async () => {
        const loc = page.locator(`[data-widget-id="${wid}"]`).first();
        await loc.waitFor({ timeout: 25000 });
        await shoot(page, loc, nameOf(fresh), keys, `${title}: ${w.config?.title || w.type}`);
      });
    }
  }

  // ---- files: the CAD viewer -------------------------------------------------------
  await page.setViewportSize(WIDE);
  for (const [ext, name] of [['step', 'bracket-fb-120.step'], ['dxf', 'bracket-fb-120.dxf']]) {
    await attempt('file ' + ext, async () => {
      await go('/nf_documents');
      await page.locator(`[title*="${name}"], [alt*="${name}"]`).first().click({ timeout: 25000 });
      await page.locator('canvas, svg[viewBox] path').first().waitFor({ timeout: 30000 });
      await page.waitForTimeout(4000);   // the mesh is built in a worker, with no mark in the page when it is done
      await shoot(page, null, `feature-file-${ext}.png`, ['feature:file:' + ext], name);
    });
  }

  // ---- Designer and the owner's screens --------------------------------------------
  await page.evaluate(() => { sessionStorage.setItem('_preview', '0'); sessionStorage.setItem('edablo_iface_mode', 'design'); });
  await attempt('designer', async () => {
    await go('/nf_dashboard');
    await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    await shoot(page, null, 'screen-designer.png', ['screen:designer'], 'Designer');
    await page.locator('[data-widget-id]', { hasText: 'Out on hire' }).last().dblclick();
    await page.waitForTimeout(1500);
    await shoot(page, null, 'screen-widget-setup.png', ['screen:widget_setup'], 'Widget setup');
  });
  await attempt('add widget', async () => {
    await go('/nf_reports');
    await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    await settle(page, page.locator('body'));
    const zone = page.locator('[data-tour="addwidget"] > div').last();   // the + under the last widget
    await zone.scrollIntoViewIfNeeded();
    await zone.hover();
    const b = await zone.boundingBox();
    await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
    await page.getByText('Add widget', { exact: true }).first().waitFor({ timeout: 8000 });
    await shoot(page, null, 'screen-add-widget.png', ['screen:add_widget'], 'Add widget');
  });
  await attempt('publish', async () => {
    await go('/nf_dashboard');
    await page.getByRole('button', { name: 'Publish', exact: true }).first().click({ timeout: 25000 });
    await page.waitForTimeout(1500);
    await shoot(page, null, 'screen-publish.png', ['screen:publish'], 'Publish');
  });
  const sys = fs.readFileSync(path.join(ROOT, 'frontend/src/config/systemSections.js'), 'utf8');
  // self-hosted screens last: from the first one on, the browser is told it is self-hosted
  const entries = [...sys.matchAll(/^ +\{ id: 'sys_([a-z_]+)'.*?label: '([^']+)'.*?url: '([^']+)'/gm)];
  entries.sort((a, b) => a[0].includes('singleOnly: true') - b[0].includes('singleOnly: true'));
  // T2365: show the 2FA rule as an owner who has 2FA sees it (the demo login has none;
  // writes are blocked here, so only the answer to the read is changed).
  await page.route('**/api/auth/2fa/policy', async (route) => {
    let text = await (await route.fetch()).text();
    for (const [from, to] of swaps) text = text.split(from).join(to);   // the same invented names
    await route.fulfill({ json: { roles: [], self_enabled: true,
      without: (JSON.parse(text).without || []).filter((u) => FICTIONAL.test(u.email || '')) } });
  });
  for (const m of entries) {
    if (!expected.has('screen:' + m[1])) continue;
    await attempt('screen ' + m[1], async () => {
      if (m[0].includes('singleOnly: true')) await asSelfHosted(ctx);
      await go(m[3]);
      await page.locator('[data-app-topbar]').first().waitFor({ timeout: 25000 });
      await page.waitForTimeout(1200);
      await shoot(page, null, `screen-${slug(m[1])}.png`, ['screen:' + m[1]], m[2]);
      if (m[1] === 'users') {
        const card = page.locator('div.rounded-xl', { hasText: 'Require two-factor sign-in' }).last();
        await card.scrollIntoViewIfNeeded();
        await shoot(page, card, 'screen-users-2fa.png', ['screen:users'], 'Users: require two-factor sign-in');
      }
    });
  }
  await attempt('installation', async () => {   // T2358; the browser is self-hosted from here on
    await asSelfHosted(ctx);
    await go('/nf_dashboard');
    await page.locator('[data-app-topbar]').first().waitFor({ timeout: 25000 });
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-settings', { detail: { tab: 'about' } })));
    await page.getByTestId('installation-switch-open').click({ timeout: 15000 });
    const panel = page.getByTestId('installation-switch-panel');
    await panel.waitFor({ timeout: 8000 });
    await shoot(page, null, 'screen-installation.png', ['screen:installation'], 'Installation: one company or many');
  });
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  if (!PARTIAL) for (const f of fs.readdirSync(OUT)) if (f.endsWith('.png')) fs.unlinkSync(path.join(OUT, f));
  const browser = await chromium.launch();
  const ctx = await newContext(browser);
  if (process.env.SHOTS_DIST) await localBuild(ctx);
  await demoCopies(ctx);
  const page = await ctx.newPage();
  await page.clock.setFixedTime(NOW);
  const get = (p) => page.evaluate(async (u) => { const r = await fetch(u, { credentials: 'include' }); return r.ok ? r.json() : null; }, p);
  attempt.page = page;
  const go = (p) => page.goto(HOST + '/panel' + p, { waitUntil: 'domcontentloaded' });

  // ---- login -------------------------------------------------------------
  await signIn(page, go, get, () => shoot(page, null, 'screen-login.png', ['screen:login'], 'Login'));

  await prepareStandIns(get);
  const pages = await publishedPages(get);

  if (PART !== 'manual') await basePictures({ ctx, page, get, go, pages });
  selfHosted = false;
  if (PART !== 'base') await manualPictures({ page, ctx, get, go, pages, settle, shoot, attempt, failures, HOST, want: wants });
  await browser.close();

  // ---- smaller files, manifest -------------------------------------------------------
  execFileSync('python3', ['-c', `
import sys
from PIL import Image
for p in sys.argv[1:]:
    Image.open(p).convert("RGB").quantize(256, dither=Image.Dither.NONE).save(p, optimize=True)
`, ...shots.map((s) => path.join(OUT, s.file))]);
  const keys = {};
  for (const s of shots) for (const k of s.keys) (keys[k] = keys[k] || []).push(s.file);
  const missing = [...expected].filter((k) => !keys[k] && !IMPOSSIBLE[k]);
  const manifest = path.join(OUT, 'manifest.json');
  if (PARTIAL && shots.length && fs.existsSync(manifest)) {
    const old = JSON.parse(fs.readFileSync(manifest, 'utf8'));
    for (const s of shots) {
      old.files[s.file] = s.title;
      for (const k of s.keys) old.keys[k] = [...new Set([...(old.keys[k] || []), s.file])];
    }
    const sorted = (o) => Object.fromEntries(Object.entries(o).sort((a, b) => (a[0] < b[0] ? -1 : 1)));
    fs.writeFileSync(manifest, JSON.stringify({ ...old, keys: sorted(old.keys), files: sorted(old.files) }, null, 1) + '\n');
  }
  if (!PARTIAL) {
    // pictures of another program (n8n) or of a test installation: this script cannot retake them, their lines stay
    const byHand = fs.existsSync(manifest) ? Object.entries(JSON.parse(fs.readFileSync(manifest, 'utf8')).files).filter(([, t]) => t.startsWith('by hand:')) : [];
    fs.writeFileSync(manifest, JSON.stringify({
      about: 'T2350: key -> pictures. Written by backend/scripts/screenshots/capture.cjs, checked by frontend/scripts/test_screenshot_coverage.cjs.',
      tenant: 'demo-rental', today: DAY, viewport: WIDE, theme: 'light', language: 'en',
      keys: Object.fromEntries(Object.keys(keys).sort().map((k) => [k, keys[k]])),
      files: Object.fromEntries([...byHand, ...shots.map((s) => [s.file, s.title])].sort((a, b) => (a[0] < b[0] ? -1 : 1))),
      impossible: IMPOSSIBLE }, null, 1) + '\n');
  }
  log(`${shots.length} pictures, ${Object.keys(keys).length} keys shown, ${Object.keys(IMPOSSIBLE).length} impossible`);
  if (refused.size) log('refused writes:', [...refused].join(', '));
  if (!PARTIAL && missing.length) failures.push('no picture for: ' + missing.join(' '));
  failures.forEach((f) => console.error('FAIL ', f));
  process.exit(failures.length ? 1 : 0);
}

/** Sign in as the demo login and learn which real names and addresses every answer must hide.
 *  atForm() runs while the login form is on screen. */
async function signIn(page, go, get, atForm) {
  await go('/login');
  await page.locator('input[placeholder="Password"]').first().waitFor({ timeout: 30000 });
  if (atForm) await atForm();
  await page.locator('input[placeholder="Email or username"]').first().fill(LOGIN);
  await page.locator('input[placeholder="Password"]').first().fill(fs.readFileSync(CRED, 'utf8').split('\n')[0].trim());
  await page.locator('button[type=submit]').first().click();
  await page.locator('[data-app-topbar]').first().waitFor({ timeout: 30000 });

  const users = ((await get('/api/provision/users')) || {}).users || [];
  if (!users.length) throw new Error('no user list -- cannot tell whose names to replace');
  users.filter((u) => !FICTIONAL.test(u.email || '')).forEach((u, i) => {
    const [name, mail] = PEOPLE[i % PEOPLE.length];
    if (u.email) swaps.push([u.email, mail]);
    for (const v of spellings(u.name)) swaps.push([v, name]);
    realNames.push(...spellings(u.name).flatMap((v) => v.split(/\s+/)).filter((w) => w.length > 4));
  });
  // the technical login, seen as the author of edits; on a throwaway installation of a film the login is an invented person already
  if (!LOGIN.endsWith('@northfield.example')) swaps.push([LOGIN, 'anna.lewis@northfield.example']);
  swaps.push([`baserow.${DOMAIN}`, 'baserow.example.com']);
  swaps = swaps.sort((a, b) => b[0].length - a[0].length);
  log(`${users.length} users, ${swaps.length} strings replaced by invented ones`);
}

/** The pages the tenant publishes in its sidebar: [{id, items}]. */
async function publishedPages(get) {
  const nav = JSON.stringify(await get('/api/sidebar/config'));
  const pageIds = [...new Set([...nav.matchAll(/"\/?((?:pg|nf)_[a-z0-9_]+)"/g)].map((m) => m[1]))];
  if (pageIds.length < 10) throw new Error(`only ${pageIds.length} pages found in the sidebar`);
  const pages = [];
  for (const id of pageIds) {
    const cfg = await get('/api/page-config/' + id);
    const items = (cfg?.views?.[0]?.sections || []).flatMap((s) => s.body?.layout || []);
    pages.push({ id, items });
  }
  // a widget that is also on a shared page is shown there, not on somebody's own page
  const own = (p) => OWN.includes(p.id);
  return pages.sort((a, b) => own(a) - own(b));
}

/** The row with the most filled cells and links (and comments and edits, when the card shows them). */
async function fullestRow(get, tid, withLog) {
  const d = await get(`/api/baserow/tables/${tid}/data?limit=400&sort=-id`);   // the newest
  const rows = Array.isArray(d) ? d : d?.rows || d?.list || d?.results || d?.data || [];
  let best = null, top = -1;
  const filled = (r) => Object.values(r).reduce((s, v) => s + (Array.isArray(v) ? Math.min(v.length, 12) : v ? 1 : 0), 0);
  for (const r of rows.sort((a, b) => filled(b) - filled(a)).slice(0, withLog ? 120 : 1)) {
    const id = r.id ?? r.Id ?? r._id;
    let n = filled(r);
    if (withLog) {
      const c = await get(`/api/comments?table_id=${tid}&row_id=${id}`);
      const h = await get(`/api/audit/record?table_id=${tid}&row_id=${id}&limit=20`);
      n += 10 * ((c?.items || []).length + (h?.entries || []).length);
    }
    if (n > top) { top = n; best = id; }
  }
  return best;
}

// T2390: the demo video (video.cjs) signs in, guards and swaps names exactly as the pictures do.
module.exports = { newContext, signIn, publishedPages, settle, localBuild, HOST, NOW, FICTIONAL, EMAIL, realNames };
if (require.main === module) main().catch((e) => { console.error('FAIL ', e); process.exit(1); });
