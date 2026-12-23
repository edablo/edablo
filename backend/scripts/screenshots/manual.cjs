// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2369 -- the pictures the user manual shows besides the widgets themselves: setup
 * windows, the field editor, menus, dialogs. Called by capture.cjs with its signed-in page.
 *
 * One picture = one recipe, in recipes/<area>.cjs:
 *
 *   module.exports = {
 *     'setup-kanban-display.png': async (t) => t.setup('view:kanban', 'view_display'),
 *     'db-menu.png': async (t) => { await t.database('Equipment'); ...; return null; },
 *   };
 *
 * A recipe brings the screen to the state the manual describes and returns the element to
 * photograph: a locator, null for the whole window, or { loc, pad: 12 } for a margin.
 * A recipe with no reader is noise: test_manual_coverage.cjs has the names the manual uses.
 *
 * NOTHING IS SAVED. Every request that is not a plain read is answered here with "ok", so a
 * recipe may click, fill in and save; the next one starts from a reload. t.fake() gives a
 * screen data the demo tenant cannot hold (a waiting proposal, a webhook with a history).
 */
const fs = require('fs');
const path = require('path');
const { widgetKeys } = require('./catalog.cjs');
const { dressed } = require('./demo.cjs');

const DIR = path.join(__dirname, 'recipes');
const SRC = path.resolve(__dirname, '../../../frontend/src');
// POSTs that only read. Everything else that is not a GET never leaves the browser.
const READS = /\/(tab-counts|query|data|rows\/query|aggregate|aggregates|chart-aggregate|pivot-aggregate|widget-aggregate\/multi|calc\/eval|stats?|pivot|chart|counts?|link-children(-count)?|options|search|batch|lookup|resolve|usage-check|validate|integrity|route|geocode|reverse)$/;

/** NAV_LABELS of the setup window: {chapter id: label}. */
function chapterLabels() {
  const src = fs.readFileSync(path.join(SRC, 'components/widgetConfig/navConfig.jsx'), 'utf8');
  const i = src.indexOf('NAV_LABELS = {');
  return Object.fromEntries([...src.slice(i, src.indexOf('\n};', i)).replace(/\/\/.*$/gm, '').matchAll(/(\w+):\s*'([^']+)'/g)].map((m) => [m[1], m[2]]));
}

/** The `t` a recipe gets, on a signed-in page; nothing it does is saved. Also used by
 *  video.cjs (T2390). end() takes back this recipe's fakes and returns what broke, if anything. */
async function harness({ page, ctx, get, go, pages, settle, HOST }) {
  const labels = chapterLabels();
  const list = await get('/api/baserow/tables');
  const tables = Array.isArray(list) ? list : list.tables || list.list || [];
  const tableNamed = (name) => {
    const t = tables.find((x) => (x.name || x.title) === name);
    if (!t) throw new Error(`no demo table "${name}"`);
    return t;
  };

  let rev = 1e6;
  const held = new Set();
  await ctx.route((u) => u.origin === HOST && u.pathname.startsWith('/api/'), (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (req.method() === 'GET' || (req.method() === 'POST' && READS.test(p))) return route.fallback();
    held.add(`${req.method()} ${p}`);
    rev += 1;
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, _rev: rev }) });
  });

  let fakes = [], broken = null;
  const t = {
    page, get, go, pages, tables, tableNamed, settle: (loc, ms) => settle(page, loc || page.locator('body'), ms),
    /** Interface mode for the next go(): 'design' or 'live'. */
    mode: (m) => page.evaluate((x) => { sessionStorage.setItem('_preview', x === 'design' ? '0' : '1'); sessionStorage.setItem('edablo_iface_mode', x); }, m),
    size: (width, height) => page.setViewportSize({ width, height }),
    /** A route handler that cannot answer says so here: thrown there, it would end the run. */
    broke: (e) => { broken = broken || e; },
    /** Answer `url` (glob or RegExp) with json, or with fn(real json) -> json, for this recipe only. */
    fake: async (url, answer) => {
      const h = async (route) => {
        // page.route runs before the guard above: a save, or a POST that does not only read, must
        // fall through to it, and fn() may only fetch what a read would have fetched
        const req = route.request();
        const reads = req.method() === 'GET' || (req.method() === 'POST' && READS.test(new URL(req.url()).pathname));
        if (!reads && typeof answer === 'function') return route.fallback();
        let json = answer;
        if (typeof answer === 'function') {
          // thrown here it would end the whole run; the picture fails instead
          try { json = await answer(dressed(route.request().url(), await (await route.fetch()).json())); } catch (e) { t.broke(e); return route.abort(); }
        }
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(json) });
      };
      await page.route(url, h);
      fakes.push([url, h]);
    },
    /** First widget of the demo that shows `key` (catalog.cjs) or that passes fn(widget): {pg, w}. */
    widget: (key) => {
      for (const pg of pages) for (const w of pg.items) if (typeof key === 'function' ? key(w) : widgetKeys(w).includes(key)) return { pg, w };
      throw new Error(`no widget in the demo shows ${key}`);
    },
    /** Open the page of a widget; returns {loc, pg, w}. */
    show: async (key, mode = 'live') => {
      const { pg, w } = t.widget(key);
      await t.mode(mode);
      await go('/' + pg.id);
      const loc = page.locator(`[data-widget-id="${w.id}"]`).first();
      await loc.waitFor({ timeout: 25000 });
      await settle(page, loc);
      await loc.scrollIntoViewIfNeeded();
      return { loc, pg, w };
    },
    /** The widget's own menu in the Designer. Sent to its frame, not clicked: a card, a row
     *  or a chart under the pointer opens a menu of its own. */
    widgetMenu: async (loc) => loc.evaluate((el) => {
      const b = el.getBoundingClientRect();
      (el.firstElementChild || el).dispatchEvent(new el.ownerDocument.defaultView.MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: b.left + 40, clientY: Math.max(b.top + 40, 120) }));
    }),
    /** Setup window of a widget, open on `chapter` (NAV_LABELS id: data, view_display, ...).
     *  opts.fit (default true) makes the window as tall as its content, up to 1400 px. */
    setup: async (key, chapter, { fit = true } = {}) => {
      await page.setViewportSize({ width: 1440, height: 1500 });
      const { loc } = await t.show(key, 'design');
      await t.widgetMenu(loc);
      await page.getByText('Settings', { exact: true }).last().click({ timeout: 4000 });
      return t.chapter(chapter, { fit });
    },
    /** Switch the open setup window to another chapter; returns the window. */
    chapter: async (chapter, { fit = true } = {}) => {
      const body = page.locator('[data-wcp-chapter]').first();
      await body.waitFor({ timeout: 8000 });
      const win = body.locator('xpath=ancestor::*[contains(@class,"fixed") or @role="dialog"][1]');
      if (chapter) {
        const tab = win.getByRole('button', { name: labels[chapter], exact: true }).last();
        if (/cursor-default/.test(await tab.getAttribute('class') || '')) throw new Error(`chapter "${labels[chapter]}" is grey for this widget`);
        await tab.click();
        await page.locator(`[data-wcp-chapter="${chapter}"]`).waitFor({ timeout: 5000 });
      }
      if (fit) await t.fit(win, body);
      return win;
    },
    /** Grow (or shrink) a window so that its scrolling part `body` shows all it has. */
    fit: async (win, body, max = 1400) => {
      await page.waitForTimeout(400);
      const need = await body.evaluate((el) => el.scrollHeight - el.clientHeight);
      const b = await win.boundingBox();
      if (need > 0) await win.evaluate((el, h) => { el.style.height = h + 'px'; el.style.maxHeight = 'none'; el.style.top = '40px'; }, Math.min(b.height + need, max));
      await page.waitForTimeout(200);
    },
    /** Databases, one table open. */
    database: async (name) => {
      await go('/workspace/databases/' + tableNamed(name).id);
      await page.getByText(name, { exact: true }).first().waitFor({ timeout: 25000 });
      await settle(page, page.locator('body'));
    },
    /** A record card, as its default layout. `row` = a text in one of its fields, e.g. 'EM-001'. */
    record: async (name, row) => {
      const tab = tableNamed(name);
      const d = await get(`/api/baserow/tables/${tab.id}/data?limit=300&sort=-id`);
      const hit = (d.rows || d.list || d.results || d.data || d).find((r) => Object.values(r).some((v) => v === row || (v && v.value === row)));
      if (!hit) throw new Error(`no record "${row}" in ${name}`);
      const env = await get('/api/record-layouts/' + tab.id);
      const lay = env.layouts.find((l) => l.default) || env.layouts[0];
      await t.mode('live');
      await go(`/${pages[0].id}/r/${tab.id}/${hit.id ?? hit.Id ?? hit._id}/${lay.layoutId}`);
      await page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
      await settle(page, page.locator('body'));
    },
    button: (name) => page.getByRole('button', { name, exact: typeof name === 'string' }).first(),
    text: (x) => page.getByText(x, { exact: typeof x === 'string' }).first(),
  };
  const end = async () => {
    for (const [url, h] of fakes) await page.unroute(url, h);
    fakes = [];
    const was = broken;
    broken = null;
    return was;
  };
  return { t, end, held, broken: () => broken };
}

module.exports = async function manualPictures({ page, ctx, get, go, pages, settle, shoot, attempt, failures, want, HOST }) {
  const recipes = fs.readdirSync(DIR).filter((f) => f.endsWith('.cjs')).sort()
    .flatMap((f) => Object.entries(require(path.join(DIR, f))));
  const { t, end, held, broken } = await harness({ page, ctx, get, go, pages, settle, HOST });

  for (const [file, recipe] of recipes) {
    if (file === 'admin-server-stats.png') continue;   // T2387: a window of our own developers, not for the public docs
    if (!want(file)) continue;
    await attempt(file, async () => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await t.mode('design');
      let got;
      try { got = await recipe(t); } catch (e) { throw broken() || e; }
      if (broken()) throw broken();
      const loc = got && got.loc ? got.loc : got;
      if (loc) await loc.waitFor({ timeout: 5000 });
      await shoot(page, loc || null, file, [], file.replace('.png', ''), got && got.pad);
    });
    await end();
    await page.keyboard.press('Escape');
  }
  if (process.env.SHOTS_DEBUG) console.error(`[shots] answered here, not sent:\n  ${[...held].sort().join('\n  ')}`);
  return failures;
};
module.exports.harness = harness;
