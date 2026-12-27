// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2369 -- docs/manual/en/views and docs/manual/en/record-card. How a recipe works: ../manual.cjs
 *
 * The settings a picture must show are put into the page config or the card layout the
 * browser receives (reshape), as if a designer had saved them; the setup window then shows
 * them and the widget behind is drawn from them. Only GET answers are touched: a request
 * that saves falls through to the engine, which answers it in the browser.
 */
const { day, dressed } = require('../demo.cjs');

// ---- local helpers -----------------------------------------------------------------
let undo = [];

/** Change the JSON answer of a GET; `fn(json, url)` edits it in place or returns a new one.
 *  `ask(url)` may change the address first (drop the ids of columns the server does not have). */
async function reshape(t, re, fn, ask) {
  const h = async (route) => {
    const req = route.request();
    if (req.method() !== 'GET') return route.fallback();
    const url = ask ? ask(req.url()) : req.url();
    let body;
    try {
      const json = dressed(url, await (await route.fetch({ url })).json());
      body = JSON.stringify((await fn(json, url)) || json);
    } catch (e) { t.broke(e); return route.abort(); }
    return route.fulfill({ status: 200, contentType: 'application/json', body });
  };
  await t.page.route(re, h);
  undo.push(() => t.page.unroute(re, h));
}

/** {column name: field id} of a demo table. */
async function columns(t, table) {
  const d = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
  return Object.fromEntries((Array.isArray(d) ? d : d.fields).map((f) => [f.title, f.id]));
}
/** Id of an option of a select column. */
async function option(t, table, column, title) {
  const d = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
  return (Array.isArray(d) ? d : d.fields).find((f) => f.title === column).options.find((o) => o.title === title).id;
}
async function rows(t, table) {
  const d = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/data?limit=300&sort=-id`);
  return d.rows || d.list || d.results || d;
}

/** Settings of the first demo widget that shows `key`: fn(view it opens with, widget).
 *  alone = the page holds this widget only; h = its height in grid rows. */
async function configure(t, key, fn, { alone = false, h } = {}) {
  const { pg, w } = t.widget(key);
  await reshape(t, new RegExp(`/api/page-config/${pg.id}(\\?|$)`), (j) => {
    for (const s of j.views[0].sections) {
      for (const x of s.body?.layout || []) {
        if (x.id !== w.id) continue;
        fn(x.views?.find((v) => v.viewId === x.viewAccess?.defaultViewId) || x.views?.[0], x);
        if (h) x.h = h;
        if (alone) {   // the whole page is this one widget
          Object.assign(s.body, { layout: [{ ...x, x: 0, y: 0, w: 24 }] });
          j.views[0].sections = [s];
          return;
        }
      }
    }
  });
  return { pg, w };
}
/** The same widget reading another table, with the view's settings replaced. */
function retable(t, w, view, table, typeConfig) {
  w.shared.tableId = t.tableNamed(table).id;
  w.shared.developerFilter = { logicalOperator: 'and', conditions: [] };
  Object.assign(view, { typeConfig, sort: [], group: [], visibleFields: [], userFilter: {} });
}

/** Columns the demo table lacks, for a picture that needs them: specs = [{id, title, uidt, ...}],
 *  value(row) -> {title: value}. */
async function addColumns(t, table, specs, value) {
  const id = t.tableNamed(table).id;
  await reshape(t, new RegExp(`/api/baserow/tables/${id}/fields(\\?|$)`), (j) => {
    (Array.isArray(j) ? j : j.fields).push(...specs.map((s) => ({ base_uidt: s.uidt, primary: false, description: null, system: false, options: [], dtxs: null, dtxp: null, meta: {}, ...s })));
  });
  await reshape(t, new RegExp(`/api/baserow/tables/${id}/data(\\?|$)`), (j) => {
    for (const r of j.rows || j.list || j.results || []) Object.assign(r, value(r));
  }, (url) => {
    const u = new URL(url);
    for (const [k, v] of [...u.searchParams]) {
      if (specs.some((s) => v.includes(s.id))) u.searchParams.set(k, v.split(',').filter((x) => !specs.some((s) => x.includes(s.id))).join(','));
    }
    return u.toString();
  });
}

/** A crop between two points of the screen: from the top of `from` to the top of `to`
 *  (or the bottom of `last`), as wide as `frame`. Returns an invisible box to photograph. */
async function crop(t, frame, { from, to, last, above = 10, below = 10 }) {
  const b = await frame.boundingBox();
  const y0 = from ? (await from.boundingBox()).y - above : b.y;
  const end = to ? (await to.boundingBox()).y - below : last ? await last.boundingBox().then((x) => x.y + x.height + below) : b.y + b.height;
  return box(t, b.x, y0, b.width, end - y0);
}
async function box(t, x, y, w, h) {
  await t.page.evaluate(([x, y, w, h]) => {
    document.getElementById('shot-crop')?.remove();
    const d = document.createElement('div');
    d.id = 'shot-crop';
    d.style.cssText = `position:fixed;left:${x}px;top:${y}px;width:${w}px;height:${h}px;pointer-events:none;z-index:99999`;
    const all = document.createElement('input');   // the engine's checks read the text of what it photographs
    all.value = document.body.innerText.replace(/\s+/g, ' ');   // an input drops line breaks and would glue words together
    all.style.display = 'none';
    d.append(all);
    document.body.append(d);
  }, [x, y, w, h]);
  return t.page.locator('#shot-crop');
}
/** A heading of the open chapter, by its text (shown in capitals, written normally). */
const head = (t, text) => t.page.locator('[data-wcp-chapter]').first().locator(`xpath=.//*[text()[normalize-space()="${text}"]]`).first();
const pane = (t) => t.page.locator('[data-wcp-chapter]').first();

/** The setup window at the right edge and the widget next to it: the crop is both, without the sidebar. */
async function beside(t, key, chapter, scrollTo, { height = 900, then } = {}) {
  const win = await t.setup(key, chapter, { fit: false });
  await t.size(1440, height);
  await win.evaluate((el, h) => Object.assign(el.style, { left: 'auto', right: '16px', top: '152px', height: `${h - 172}px`, maxHeight: 'none' }), height);
  await t.page.waitForTimeout(500);
  if (scrollTo) await head(t, scrollTo).evaluate((el) => { const p = el.closest('[data-wcp-chapter]'); p.scrollTop += el.getBoundingClientRect().top - p.getBoundingClientRect().top - 12; });
  if (then) await then();
  await t.page.waitForTimeout(1200);
  await t.settle();
  return box(t, 224, 140, 1216, height - 140);
}
/** A setup window taller than the engine allows: the whole chapter, however long. */
async function long(t, key, chapter) {
  const win = await t.setup(key, chapter, { fit: false });
  await t.size(1440, 7200);
  for (let i = 0; i < 4; i++) await t.fit(win, pane(t), 7000);
  return win;
}
const cells = (...ids) => ids.map((fieldId) => ({ fieldId }));

// ---- the pictures ------------------------------------------------------------------
const recipes = {
  // ---- views/kanban.md
  'setup-kanban-display.png': async (t) => { await kanban(t); return t.setup('view:kanban', 'view_display'); },
  'setup-kanban-card.png': async (t) => {
    await kanban(t);
    await t.setup('view:kanban', 'view_display');
    return crop(t, pane(t), { from: head(t, 'Photo (top of card)') });
  },
  'daily-kanban-column-menu.png': async (t) => {
    await kanban(t, { lanes: false });
    const { loc } = await t.show('view:kanban');
    await loc.getByTitle('Collapse stack').last().click();
    await loc.getByTitle('Sort column').nth(1).click();
    await t.page.waitForTimeout(400);
    return loc;
  },

  // ---- views/gallery.md
  'setup-gallery-display.png': async (t) => {
    const b = await columns(t, 'Bookings');   // the first demo gallery reads Bookings
    await configure(t, 'view:gallery', (v) => {
      Object.assign(v.typeConfig, { cardSize: 'M', lines: [
        { size: 'main', visibility: 'always', fields: cells(b.Equipment) },
        { size: 'small', visibility: 'hover', fields: cells(b.Customer, b.Number) }] });
    });
    const win = await t.setup('view:gallery', 'view_display', { fit: false });
    await win.getByText('Machine photo', { exact: true }).first().waitFor();   // the fields are loaded
    await t.fit(win, pane(t));
    return win;
  },

  // ---- views/data-widget.md
  'setup-data-widget-views.png': async (t) => {
    await threeViews(t);
    const win = await t.setup(bookings, 'views');
    await win.getByTitle('View options').nth(1).click();
    await t.page.waitForTimeout(300);
    return crop(t, win, { last: t.text('Delete view'), below: 40 });
  },
  'daily-data-widget-switch.png': async (t) => {
    await threeViews(t);
    const { loc } = await t.show(bookings);
    await loc.getByTitle('Switch view').click();
    await t.page.waitForTimeout(300);
    const b = await loc.boundingBox();
    return box(t, b.x, b.y, b.width, 330);
  },

  // ---- views/record-detail.md
  'setup-record-detail.png': async (t) => {
    const row = (await rows(t, 'Employees')).find((r) => r['Full name'] === 'Emma Clarke');
    await configure(t, 'view:record_detail', (v) => Object.assign(v.typeConfig, { recordSource: 'pinned', pinnedRowId: row.id ?? row.Id }));
    return t.setup('view:record_detail', 'view_display');
  },

  // ---- views/scheduler.md
  'setup-scheduler-display.png': async (t) => {
    await scheduler(t);
    const win = await t.setup('view:scheduler', 'view_display');
    return crop(t, win, { to: head(t, 'Workload') });
  },
  'setup-scheduler-workload.png': async (t) => { await scheduler(t); return beside(t, 'view:scheduler', 'view_display', 'Workload', { height: 800 }); },
  'daily-scheduler-board.png': async (t) => {
    await scheduler(t);
    const { loc } = await t.show('view:scheduler');
    return loc;
  },

  // ---- views/route-map.md
  'setup-route-display.png': async (t) => t.setup('view:route', 'view_display'),
  'setup-route-pins.png': async (t) => {
    await configure(t, 'view:route', (v) => Object.assign(v.typeConfig, { routeMode: 'points', clusterFrom: 5 }), { alone: true, h: 44 });
    return beside(t, 'view:route', 'view_display', 'Map shows', { height: 800, then: async () => {
      for (let i = 0; i < 2; i++) { await t.page.locator('.leaflet-control-zoom-out').first().evaluate((el) => el.click()); await t.page.waitForTimeout(900); }
      await t.page.waitForTimeout(4000);
    } });
  },
  'daily-route-toolbar.png': async (t) => {
    await route(t);
    const { loc } = await t.show('view:route');
    await loc.getByText('Optimize list', { exact: true }).click();
    await t.page.waitForTimeout(400);
    return loc;
  },

  // ---- views/table.md
  'setup-table-display.png': async (t) => {
    await configure(t, 'feature:table:tab_counts', (v) => Object.assign(v.typeConfig, { frozenCols: 1 }));
    return t.setup('feature:table:tab_counts', 'view_display');
  },
  'setup-table-interactions.png': async (t) => {
    const win = await t.setup('feature:table:tab_counts', 'interactions');
    await win.evaluate((el) => { el.style.height = `${el.getBoundingClientRect().height + 130}px`; });
    await win.locator('button[title*="Office"]').nth(3).click();
    const menu = await t.page.getByText('Everyone. Uncheck', { exact: false }).boundingBox();
    const b = await win.boundingBox();
    return box(t, b.x, b.y, b.width, Math.max(b.height, menu.y + menu.height + 16 - b.y));
  },
  'setup-table-hierarchy.png': async (t) => t.setup('feature:table:hierarchy', 'view_display'),

  // ---- views/tree.md
  'setup-tree-display.png': async (t) => { await tree(t); return t.setup('view:tree', 'view_display'); },
  'daily-tree-search.png': async (t) => {
    await tree(t);
    const { loc } = await t.show('view:tree');
    await loc.getByPlaceholder('Search the tree').fill('AT-001');
    await loc.getByTitle('Row height').click();
    await t.page.waitForTimeout(600);
    const b = await loc.boundingBox();
    return box(t, b.x, b.y, b.width, 280);
  },

  // ---- views/timeline.md
  'setup-timeline-display.png': async (t) => {
    const win = await t.setup('view:timeline', 'view_display');
    return win;
  },
  'setup-timeline-tasks.png': async (t) => { await tasks(t); return beside(t, 'view:timeline', 'view_display', 'Parent task field', { height: 1010 }); },
  'daily-timeline-toolbar.png': async (t) => {
    await reshape(t, new RegExp(`/api/baserow/tables/${t.tableNamed('Bookings').id}/data(\\?|$)`), (j) => {
      const open = (j.list || j.rows || []).filter((r) => r.Status === 'Reserved');
      open.slice(0, 2).forEach((r) => { r.From = null; });
      if (open[2]) open[2].To = null;
    });
    await configure(t, 'view:timeline', (v) => { v.typeConfig.zoom = 'month'; });
    const { loc } = await t.show('view:timeline');
    await loc.getByText(/unscheduled/).first().click();
    await t.page.waitForTimeout(600);
    return loc;
  },

  // ---- views/matrix.md
  'setup-matrix-display.png': async (t) => { await matrix(t); return t.setup('view:matrix', 'view_display'); },
  'setup-matrix-sort.png': async (t) => { await matrix(t); return t.setup('view:matrix', 'sort'); },

  // ---- views/cards.md
  'setup-cards-content.png': async (t) => {
    const f = await columns(t, 'Equipment');
    await configure(t, 'view:list', (v, w) => retable(t, w, v, 'Equipment', { photoFieldId: f.Photo, photoSide: 'left', slot1FieldId: f.Name,
      slot2Fields: [...cells(f['Inventory number'], f.State), { fieldId: f['Daily rate'], label: 'Per day', progressMode: 'barValue', progressMax: 1200 }] }));
    return t.setup('view:list', 'view_display');
  },
  'setup-cards-levels.png': async (t) => {
    const [k, b, i] = [await columns(t, 'Customers'), await columns(t, 'Bookings'), await columns(t, 'Invoices')];
    await configure(t, 'view:list', (v, w) => retable(t, w, v, 'Customers', { slot1FieldId: k.Name, slot2Fields: cells(k.City), levels: { enabled: true, maxDepth: 5, hideEmptyBranches: false, chain: [
      { linkFieldId: k.Bookings, tableId: t.tableNamed('Bookings').id, recordLayoutId: 'default', card: { slot1FieldId: b.Number, slot2Fields: cells(b.From, b.To) },
        filter: null },
      { linkFieldId: b.Invoices, tableId: t.tableNamed('Invoices').id, recordLayoutId: null, filter: null, card: { slot1FieldId: i.Number, slot2Fields: cells(i.Status) } }] } }));
    return t.setup('view:list', 'levels');
  },
  'setup-cards-quick-actions.png': async (t) => {
    const b = await columns(t, 'Bookings');
    await configure(t, 'view:list', (v, w) => { retable(t, w, v, 'Bookings', { slot1FieldId: b.Number, slot2Fields: cells(b.Customer, b.Status), cardActions: {
      left: { type: 'postpone', fieldId: b.To, value: null, label: 'Extend', icon: 'CalendarPlus' },
      right: { type: 'set', fieldId: b.Status, value: 'Out', label: 'Hand over', icon: 'Check' }, buttons: true } });
      w.shared.developerFilter.conditions.push({ id: 'open', type: 'condition', field: b.Status, fieldUidt: 'SingleSelect', operator: 'equal', value: 'Reserved', _fieldLabel: 'Status' }); });
    await t.setup('view:list', 'interactions');
    return crop(t, pane(t), { from: head(t, 'Quick actions') });
  },

  // ---- views/calendar.md
  'setup-calendar-display.png': async (t) => {
    const f = await columns(t, 'Equipment');
    await configure(t, 'view:calendar', (v, w) => retable(t, w, v, 'Equipment', { dateFieldId: f['Inspection valid until'], titleFieldId: f.Name, labelImageFieldId: f.Photo }));
    const win = await t.setup('view:calendar', 'view_display');
    return win;
  },
  'setup-calendar-special-days.png': async (t) => { await holidays(t); return beside(t, 'view:calendar', 'view_display', 'Special days', { height: 900 }); },
  'daily-calendar-toolbar.png': async (t) => {
    await bookingsCalendar(t);
    const { loc } = await t.show('view:calendar');
    await loc.getByText('Month', { exact: true }).first().click();
    await t.page.waitForTimeout(400);
    return loc;
  },

  // ---- views/production-tree.md
  'setup-prodtree-structure.png': async (t) => { await prodtree(t); await long(t, 'view:prodtree', 'view_display'); return crop(t, pane(t), { from: head(t, 'Structure'), to: head(t, 'Operations') }); },
  'setup-prodtree-operations.png': async (t) => {
    await prodtree(t);
    await long(t, 'view:prodtree', 'view_display');
    return crop(t, pane(t), { from: head(t, 'Operations'), last: t.page.locator('[data-pt-op-order]').last(), below: 6 });
  },
  'setup-prodtree-orders.png': async (t) => { await prodtree(t); await long(t, 'view:prodtree', 'view_display'); return crop(t, pane(t), { from: head(t, 'Order states'), to: head(t, 'Operation bar') }); },
  'setup-prodtree-bar.png': async (t) => { await prodtree(t); await long(t, 'view:prodtree', 'view_display'); return crop(t, pane(t), { from: head(t, 'Operation bar'), to: head(t, 'Layout') }); },
  'setup-prodtree-layout.png': async (t) => { await prodtree(t); await long(t, 'view:prodtree', 'view_display'); return crop(t, pane(t), { from: head(t, 'Layout'), last: head(t, 'Open records with'), below: 88 }); },
  'daily-prodtree-advanced.png': async (t) => (await t.show((w) => w.views?.[0]?.type === 'prodtree' && w.views[0].typeConfig.defaultView === 'advanced')).loc,
  // ---- record-card/*.md
  'card-add-widget-menu.png': async (t) => {
    await openCard(t, 'Bookings', 'Out');
    await t.size(1440, 1150);
    const sec = t.page.locator('[data-canvas-depth]').filter({ has: t.page.locator(`[data-widget-id="${await cell(t, 'Bookings', 'Number')}"]`) }).last();
    await sec.locator('[data-tour="addwidget"] > div').last().click({ force: true });
    const menu = t.page.getByPlaceholder('Search columns...').locator('xpath=ancestor::*[contains(@class,"shadow")][1]');
    await menu.waitFor();
    await menu.evaluate((el) => { for (const x of el.querySelectorAll('*')) if (x.scrollHeight > x.clientHeight + 50) x.scrollTop = 1e4; });
    await t.page.waitForTimeout(400);
    return menu;
  },
  'card-field-data.png': async (t) => cut(t, await cardSetup(t, 'Bookings', 'Out', await cell(t, 'Bookings', 'Customer'), 'Data Source')),
  'card-field-display.png': async (t) => {
    const id = await cell(t, 'Field gallery', 'Price');
    await layout(t, 'Field gallery', (w) => Object.assign(w[id].config, { progressMode: 'barValue', progressMax: 2000 }));
    return cut(t, await cardSetup(t, 'Field gallery', null, id, 'Display'));
  },
  'card-field-choice.png': async (t) => cut(t, await cardSetup(t, 'Field gallery', null, await cell(t, 'Field gallery', 'Multiple select'), 'Display')),
  'card-field-link.png': async (t) => {
    const e = await columns(t, 'Equipment');
    await reshape(t, new RegExp(`/api/baserow/tables/${t.tableNamed('Bookings').id}/fields(\\?|$)`), (j) => { (Array.isArray(j) ? j : j.fields).find((f) => f.title === 'Equipment').allowAddLinked = true; });
    const id = await cell(t, 'Bookings', 'Equipment');
    await layout(t, 'Bookings', (w) => Object.assign(w[id].config, { editable: true, linkDisplay: 'miniatures', linkValueDisplay: 'cards', addLinked: { mode: 'roles', roles: [] },
      linkMiniatureConfig: { photoFieldId: e.Photo, photoSide: 'left', slot1FieldId: e.Name, slot2Fields: cells(e['Inventory number'], e.State) },
      linkFilter: { logicalOperator: 'and', conditions: [{ field: e.State, fieldUidt: 'SingleSelect', operator: 'equal', value: 'Available' }] } }));
    return cut(t, await cardSetup(t, 'Bookings', 'Out', id, 'Display'));
  },
  'card-field-attachments.png': async (t) => cut(t, await cardSetup(t, 'Equipment', null, await cell(t, 'Equipment', 'Photo'), 'Display')),
  'card-field-edit.png': async (t) => {
    const [text, customer, files] = await Promise.all(['Short text', 'Customer', 'Files'].map((n) => cell(t, 'Field gallery', n)));
    await layout(t, 'Field gallery', (w, secs) => {
      for (const id of [text, customer, files]) w[id].config.editable = true;
      secs[0].header.title = 'Example';
      secs[0].body.widgets = { [text]: w[text], [customer]: w[customer], [files]: w[files] };
      secs[0].body.grid = [{ i: text, x: 0, y: 0, w: 12, h: 4 }, { i: customer, x: 12, y: 0, w: 12, h: 4 }, { i: files, x: 0, y: 4, w: 24, h: 8 }];
      secs.splice(1);
    });
    await openCard(t, 'Field gallery', null, 'live');
    await t.page.locator(`[data-widget-id="${text}"]`).getByTitle('Click to edit').first().click();
    await t.page.waitForTimeout(300);
    await t.page.keyboard.press('Control+A');
    return box(t, 361, 112, 1079, 236);
  },
  'card-file-preview-open.png': async (t) => {
    const one = (await rows(t, 'Equipment'))[0].Photo[0];
    const file = (name, ago) => Object.fromEntries(Object.entries(one).map(([k, v]) => [k, /\.jpg$/.test(v) && k !== 'name' && k !== 'url' ? name : k === 'uploaded_at' ? day(-ago, 'T09:00:00Z') : v]));
    const photos = [file('EX-001.jpg', 42), file('EX-001 before handover.jpg', 14)];
    await reshape(t, new RegExp(`/api/baserow/tables/${t.tableNamed('Equipment').id}/(rows|records?|data)/`), (j) => {
      for (const r of [j, j.record, j.row]) if (r?.Photo) r.Photo = photos;
    });
    await openCard(t, 'Equipment', null, 'live');
    const img = t.page.locator('[data-widget-id="' + await cell(t, 'Equipment', 'Photo') + '"] img').first();
    await img.scrollIntoViewIfNeeded();
    await img.evaluate((el) => el.click());
    await t.page.waitForTimeout(3000);
    return null;
  },
  'card-buttons-setup.png': async (t) => {
    const f = await columns(t, 'Bookings');
    await layout(t, 'Bookings', (w) => {
      const c = w.w_buttons.config;
      c.buttons = c.buttons.slice(0, 3).map((b) => ({ ...b, buttonId: b.buttonId || b.id, visibility: 'visible' }));
      c.buttons[0].action = { kind: 'setValues', values: { [f.Status]: 'Reserved' } };
      Object.assign(c.buttons[0], { color: 'green', icon: 'Check', confirm: { required: true, message: 'Confirm this booking?' },
        visibleWhen: { logicalOperator: 'and', conditions: [{ field: f.Status, fieldUidt: 'SingleSelect', operator: 'equal', value: 'Reserved' }] } });
    });
    const win = await cardSetup(t, 'Bookings', 'Out', 'w_buttons', 'Title & frame');
    await win.locator('button:has(svg.lucide-chevron-right)').first().click();
    await t.page.waitForTimeout(600);
    await cut(t, win, { width: 680 });
    return cut(t, win, { width: 680 });
  },
  'card-text-setup.png': async (t) => {
    const f = await columns(t, 'Bookings');
    await layout(t, 'Bookings', (w) => { w.w_txt.config.description = `${['Number', 'Customer'].map((x) => `{{${f[x]}}}`).join(' for ')}, {{${f.Days}}} days.`; });
    const win = await cut(t, await cardSetup(t, 'Bookings', 'Out', 'w_txt', 'Title & frame'));
    return win;
  },
  'card-stat-setup.png': async (t) => cut(t, await cardSetup(t, 'Bookings', 'Out', 'w_inv', 'Data Source')),
  // T2651: the proposal of AI assist. The answer is a fixed one (no model is called for a picture);
  // what the window shows "for the open record" is composed by the product from the demo's own row.
  'card-text-ai.png': async (t) => {
    const f = await columns(t, 'Bookings');
    await layout(t, 'Bookings', (w) => { w.w_txt.config.description = ''; });
    await t.fake(/\/api\/ai\/record-text-assist$/, { problem: '', explanation: 'Says who booked, for how long, and where the equipment is.',
      text: `{{${f.Customer}}} has booking {{${f.Number}}} for {{${f.Days}}} days.\n{{if ${f.Status} = "Out"}}\nThe equipment is with the customer.\n{{else}}\nThe equipment is in the yard.\n{{end}}` });
    const win = await cardSetup(t, 'Bookings', 'Out', 'w_txt', 'Title & frame');
    const ai = (name) => win.locator(`[data-record-text-ai="${name}"]`);
    await ai('toggle').click();
    await ai('panel').locator('textarea').fill('Say who booked and for how many days. Then say whether the equipment is with the customer or in the yard.');
    await ai('generate').click();
    await ai('proposal').waitFor({ timeout: 15000 });
    return cut(t, win);
  },
  'card-stages-setup.png': async (t) => {
    await addColumns(t, 'Bookings', [{ id: 'field_990011', title: 'Status changed by', uidt: 'SingleLineText' }, { id: 'field_990012', title: 'Status changed on', uidt: 'DateTime' }], () => ({}));
    await layout(t, 'Bookings', (w) => { w.w_stages.config.stamp = { byField: 'field_990011', atField: 'field_990012' }; });
    return cut(t, await cardSetup(t, 'Bookings', 'Out', 'w_stages', 'Title & frame'), { width: 680 });
  },
  'card-tabs-setup.png': async (t) => {
    const h = await columns(t, 'Handovers');
    await layout(t, 'Bookings', (w) => {
      const c = w.w_tabs.config;
      c.tabs = c.tabs.slice(0, 2);
      Object.assign(c.tabs[0], { display: 'table', visibleFields: [h.Document, h['Handed over on'], h['Return due']], attachment: { fieldId: h['Customer signature'], mode: 'thumbnails', position: 'right' } });
      Object.assign(c.tabs[1], { display: 'list' });
    });
    return cut(t, await cardSetup(t, 'Bookings', 'Out', 'w_tabs', 'Title & frame'));
  },
  'card-signature-setup.png': async (t) => {
    const win = await cut(t, await cardSetup(t, 'Handovers', null, 'w_sig', 'Data Source'));
    return win;
  },
  'card-history-setup.png': async (t) => cut(t, await cardSetup(t, 'Equipment', null, 'w_hist', 'Title & frame')),
  'card-comments-mention.png': async (t) => {
    const people = { 'anna.lewis': 'Anna Lewis', 'emma.clarke': 'Emma Clarke', 'ryan.brooks': 'Ryan Brooks', 'thomas.reed': 'Thomas Reed' };
    await t.fake(/\/api\/auth\/users-map/, { map: Object.fromEntries(Object.entries(people).map(([k, name]) => [`${k}@northfield.example`, { name, avatarUrl: null }])) });
    const said = (id, who, body, minutes, resolved) => ({ id, author: `${who}@northfield.example`, body, parent_comment_id: null, created_at: Math.round(Date.parse(day(0, 'T08:00:00Z')) / 1000) - minutes * 60, edited_at: null, resolved });
    await t.fake(/\/api\/comments\?/, { items: [said(1, 'thomas.reed', '<p>Is the low loader free on Friday?</p>', 1500, true), said(2, 'emma.clarke', '<p>The customer asked for an earlier return.</p>', 45, false)] });
    await layout(t, 'Bookings', (_w, secs) => { for (const x of secs) for (const g of x.body.grid) if (g.i === 'w_comm') g.h = 44; });
    await openCard(t, 'Bookings', 'Out', 'live');
    await t.size(1440, 1500);
    const c = t.page.locator('[data-widget-id="w_comm"]');
    await c.scrollIntoViewIfNeeded();
    await c.locator('[contenteditable]').click();
    await t.page.keyboard.type('Please call the customer about the return time, @', { delay: 5 });
    await t.page.waitForTimeout(500);
    return c;
  },
  'card-linked-views.png': async (t) => {
    const b = await columns(t, 'Bookings');
    await layout(t, 'Customers', (w) => { const x = w['w_bk']; x.config.envelope.views.push(linkedView(x, 'calendar', { dateFieldId: b.From, endFieldId: b.To, titleFieldId: b.Number }, 'Calendar')); });
    const win = await cardSetup(t, 'Customers', null, 'w_bk', 'Views');
    await win.getByTitle('Add view').evaluate((el) => el.click());
    await t.page.waitForTimeout(300);
    return cut(t, win);
  },
  'card-linked-interactions.png': async (t) => {
    const win = await cut(t, await cardSetup(t, 'Customers', null, 'w_bk', 'Interactions'));
    const [b, u] = [await win.boundingBox(), await win.getByText('User actions', { exact: true }).first().boundingBox()];
    return box(t, b.x, b.y, b.width, u.y - b.y - 8);
  },
  'card-linked-md-setup.png': async (t) => cut(t, await cardSetup(t, 'Customers', null, 'w_bk', 'Display')),
  'card-linked-pivot-setup.png': async (t) => cut(t, await cardSetup(t, 'Customers', null, 'w_piv', 'Metrics')),
  'card-linked-chart-setup.png': async (t) => {
    const b = await columns(t, 'Bookings');   // w_piv reads the customer's bookings
    await layout(t, 'Customers', (w) => { const x = w.w_piv; x.config.envelope.views = [linkedView(x, 'chart', { chartType: 'bar', orientation: 'vertical', stacking: 'none', legend: 'bottom',
      x: { fieldId: b.From, fieldLabel: 'From', dateBucket: 'month', sort: 'x', order: 'asc', includeEmpty: false, filter: null },
      y: { agg: 'sum', fieldId: b['Invoiced net'], fieldLabel: 'Invoiced net', label: 'Invoiced net' }, y2: null, group: null }, 'Chart')]; });
    const win = await cardSetup(t, 'Customers', null, 'w_piv', 'Display');
    await win.getByText('From', { exact: true }).first().waitFor();   // the X axis field, by its loaded name
    return cut(t, win);
  },
  'card-field-form.png': async (t) => {
    await t.mode('design');
    await t.go('/nf_dashboard');
    await t.settle();
    await t.page.waitForTimeout(1500);
    await t.page.evaluate((tableId) => window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail: { tableId, formId: 'fm_new_booking', tableName: 'Bookings' } })), String(t.tableNamed('Bookings').id));
    await t.page.getByRole('button', { name: 'Edit', exact: true }).last().click();
    await t.page.waitForTimeout(1500);
    const w = t.page.locator('[data-widget-id]').filter({ hasText: /^From/ }).last();
    const win = await pick(t, w, 'Data Source');
    await win.getByText('Auto', { exact: true }).last().click();
    await t.page.waitForTimeout(400);
    return cut(t, win);
  },
};

// ---- record cards ------------------------------------------------------------------
/** Open a record card; mode 'design' shows the layout designer of its default layout.
 *  `row` = a text in one of its columns, or nothing for the first record. */
async function openCard(t, table, row, mode = 'design') {
  const tab = t.tableNamed(table);
  const all = await rows(t, table);
  const hit = row ? all.find((r) => Object.values(r).some((v) => v === row)) : all[0];
  if (!hit) throw new Error(`no record "${row}" in ${table}`);
  await t.mode(mode);
  await t.go(`/nf_dashboard/r/${tab.id}/${hit.id ?? hit.Id}/rl_default`);
  await t.page.locator('[data-widget-id^="w_"]').first().waitFor({ timeout: 25000 });
  await t.settle();
}
/** Change the card layout of a table as a designer would have saved it: fn({widget id: widget}, sections). */
async function layout(t, table, fn) {
  await reshape(t, new RegExp(`/api/record-layouts/${t.tableNamed(table).id}(\\?|$)`), (j) => {
    const secs = j.layouts.find((l) => l.layoutId === 'rl_default').sections;
    fn(Object.assign({}, ...secs.map((s) => s.body.widgets || {})), secs);
  });
}
/** The id of the widget that shows a column on a card: w_field_N. */
const cell = async (t, table, name) => 'w_' + (await columns(t, table))[name];
/** The setup of one widget of a card, open on the tab `label`, as a window of its own. */
async function cardSetup(t, table, row, widget, label) {
  await openCard(t, table, row);
  return pick(t, t.page.locator(`[data-widget-id="${widget}"]`).first(), label);
}
/** Click a widget in the designer, float its window and open one tab. */
async function pick(t, w, label) {
  await t.size(1440, 1500);
  await w.scrollIntoViewIfNeeded();
  const at = await w.boundingBox();
  await w.click({ position: { x: at.width - 60, y: Math.min(16, at.height / 2) }, force: true });
  const win = t.page.locator('[data-setup-panel]').last();
  await win.waitFor();
  const float = win.getByTitle('Undock (float)');
  if (await float.count()) await float.click();
  // the browser remembers where a window stood: forget it
  undo.push(() => t.page.evaluate(() => Object.keys(localStorage).filter((k) => k.includes('setupWin')).forEach((k) => localStorage.removeItem(k))));
  await win.getByRole('button', { name: label, exact: true }).last().click();
  await t.settle(win);
  return win;
}
/** Grow the window to all its settings. */
async function cut(t, win, { width = 560, max = 1400 } = {}) {
  await win.evaluate((el, w) => Object.assign(el.style, { top: '40px', left: '240px', width: `${w}px`, maxHeight: 'none' }), width);
  await t.page.waitForTimeout(500);
  await win.evaluate((el, most) => {
    const need = Math.max(0, ...[...el.querySelectorAll('*')].filter((x) => /auto|scroll/.test(getComputedStyle(x).overflowY)).map((x) => x.scrollHeight - x.clientHeight));
    el.style.height = `${Math.min(el.getBoundingClientRect().height + need, most)}px`;
  }, max);
  await t.page.waitForTimeout(300);
  return win;
}
/** One more view on a linked records widget, shown first. */
function linkedView(widget, type, typeConfig, name) {
  const env = widget.config.envelope;
  const v = { ...JSON.parse(JSON.stringify(env.views[0])), viewId: `v_shot_${type}`, name, type, typeConfig, sort: [], group: [], visibleFields: [] };
  return v;
}

const bookings = (w) => w.type === 'data' && w.views.length === 3 && w.views.some((v) => v.type === 'calendar');

async function kanban(t, { lanes = true } = {}) {
  const f = await columns(t, 'Bookings');
  const cancelled = await option(t, 'Bookings', 'Status', 'Cancelled');
  await configure(t, 'view:kanban', (v) => {
    v.typeConfig = { ...v.typeConfig, autoHeight: false, swimlaneFieldId: lanes ? f.Transport : null, hiddenColumns: [cancelled],
      slot1FieldId: f.Number, slot2Fields: cells(f.Customer, f.From), lines: undefined };
  });
}
async function threeViews(t) {
  const { w: board } = t.widget('view:kanban');
  await configure(t, bookings, (_v, w) => {
    w.views = [w.views[0], w.views.find((v) => v.type === 'calendar'), { ...board.views[0], viewId: 'v_shot_kanban', name: 'Kanban' }];
    w.views[0].name = 'Table';
    w.viewAccess.enabledTypes = ['table', 'calendar', 'kanban'];
  });
}
/** The mechanics' week: the demo's service jobs, planned from Monday to Friday; the last one has nobody yet. */
async function scheduler(t) {
  const f = await columns(t, 'Service work');
  const all = await rows(t, 'Service work');
  const people = all.map((r) => r.Mechanic).filter((m) => m?.length);
  const [a, b] = [people[0], people.find((m) => JSON.stringify(m) !== JSON.stringify(people[0]))];
  await reshape(t, new RegExp(`/api/baserow/tables/${t.tableNamed('Service work').id}/data(\\?|$)`), (j) => {
    const list = j.list = JSON.parse(JSON.stringify(all)).sort((x, y) => (x['Job no.'] < y['Job no.'] ? -1 : 1)).slice(0, 9);
    list.forEach((r, i) => {
      const monday = -((new Date(day(0)).getUTCDay() + 6) % 7), long = i % 2 ? 7 : 5;
      const at = (h) => day(monday + (i % 5), `T${String(h).padStart(2, '0')}:00:00Z`);
      Object.assign(r, { Start: at(6), End: at(6 + long), Duration: long * 3600, Mechanic: i === list.length - 1 ? [] : i < 5 ? a : b });
    });
  });
  await configure(t, 'view:scheduler', (v, w) => retable(t, w, v, 'Service work', { resourceFieldId: f.Mechanic, startFieldId: f.Start, endFieldId: f.End, labelFieldId: f.Kind,
    scale: 'week', allowDragEdit: true, showUnassigned: true, hoursFieldId: f.Duration, capacityHours: 25, overloadPct: 100, recordLayoutId: 'default' }), { alone: true });
}
async function matrix(t) {
  const f = await columns(t, 'Equipment');
  await configure(t, 'view:matrix', (v) => Object.assign(v.typeConfig, { extraFieldId: f.State, sortFieldId: f['Inspection valid until'], sortDir: 'asc' }));
}
async function tree(t) {
  const f = await columns(t, 'Equipment');
  await configure(t, 'view:tree', (v) => Object.assign(v.typeConfig, { photoFieldId: f.Photo, slot2Fields: cells(f['Inventory number'], f.State), allowUserRowHeight: true }), { alone: true });
}
/** A manual order column, six stops, one of them with an address nobody looked up yet. */
async function route(t) {
  await addColumns(t, 'Deliveries', [{ id: 'field_990001', title: 'Stop', uidt: 'Number' }], () => ({}));
  await reshape(t, new RegExp(`/api/baserow/tables/${t.tableNamed('Deliveries').id}/data(\\?|$)`), (j) => {
    j.list = j.list.filter((r) => String(r.Date) >= day(0) && /Berlin/.test(JSON.stringify(r['Site address']))).sort((a, b) => a['Delivery no.'].localeCompare(b['Delivery no.'])).slice(0, 6)
      .map((r, i) => ({ ...r, Stop: i + 1, ...(i === 5 ? { 'Site address': 'Carl-Schurz-Strasse 2, 13597 Berlin' } : {}) }));
  }, (url) => url.replace(/(%2C|,)?field_990001/g, ''));
  await configure(t, 'view:route', (v, w) => { w.shared.developerFilter = { logicalOperator: 'and', conditions: [] }; v.sort = []; v.typeConfig.orderFieldId = 'field_990001'; }, { alone: true, h: 40 });
}
/** Work order parts with dates and a "waits for" link: the demo table has the parent only. */
async function tasks(t) {
  const f = await columns(t, 'Work order parts');
  const id = t.tableNamed('Work order parts').id;
  await configure(t, 'view:timeline', (v, w) => {
    retable(t, w, v, 'Work order parts', { startFieldId: 'field_990001', endFieldId: 'field_990002', labelFieldId: f.Name, parentFieldId: f.Parent, parentBarMode: 'bracket',
      dependsFieldId: 'field_990003', cascadeMode: 'push', progressFieldId: f['Progress [%]'], zoom: 'month', rowHeight: 'M' });
  }, { alone: true });
  const all = await rows(t, 'Work order parts');
  const link = (nr) => all.filter((r) => r.Number === nr).map((r) => ({ id: r.id ?? r.Id, value: nr }));
  const P = (a, b, after) => ({ Start: a, End: b, 'Waits for': after ? link(after) : [] });
  const plan = {
    'DB-120': P(day(-9), day(16)), 'DB-120-01': P(day(1), day(7), 'DB-120-01-4'), 'DB-120-01-1': P(day(-9), day(-6)),
    'DB-120-01-2': P(day(-7), day(-5)), 'DB-120-01-3': P(day(-5), day(-2)), 'DB-120-01-4': P(day(-2), day(0), 'DB-120-01-3'),
    'DB-120-02': P(day(8), day(12), 'DB-120-01'), 'DB-120-02-1': P(day(-1), day(1)), 'DB-120-02-2': P(day(2), day(6), 'DB-120-02-1'), 'DB-120-02-3': P(day(-6), day(-2)),
  };
  await addColumns(t, 'Work order parts', [{ id: 'field_990001', title: 'Start', uidt: 'Date', date_format: 'EU' }, { id: 'field_990002', title: 'End', uidt: 'Date', date_format: 'EU' },
    { id: 'field_990003', title: 'Waits for', uidt: 'LinkToAnotherRecord', link_row_table_id: id, link_row_multiple_relationships: true }], (r) => plan[r.Number] || {});
}
/** A table of days off, which the demo tenant does not have. */
async function holidays(t) {
  const HOL = 999001;
  const col = (n, title, uidt, primary = false) => ({ id: `field_99100${n}`, title, uidt, base_uidt: uidt, primary, description: null, system: false, options: [], dtxs: null, dtxp: null, meta: {}, ...(uidt === 'Date' ? { date_format: 'EU' } : {}) });
  const days = [['Company day', day(6), null], ['Depot closed: stocktaking', day(15), day(16)]];
  await reshape(t, /\/api\/baserow\/tables(\?|$)/, (j) => { const l = Array.isArray(j) ? j : j.tables || j.list; l.push({ ...l[0], id: String(HOL), name: 'Holidays', title: 'Holidays' }); });
  await t.fake(new RegExp(`/api/baserow/tables/${HOL}/fields`), { fields: [col(1, 'Name', 'SingleLineText', true), col(2, 'First day', 'Date'), col(3, 'Last day', 'Date')] });
  await t.fake(new RegExp(`/api/baserow/tables/${HOL}/data`), { list: days.map(([Name, a, b], i) => ({ id: i + 1, Name, 'First day': a, 'Last day': b })), total: 2, pageInfo: { totalRows: 2, isLastPage: true } });
  await bookingsCalendar(t, { specialDays: { tableId: HOL, dateFieldId: 'field_991002', endFieldId: 'field_991003', labelFieldId: 'field_991001', mode: 'block' } });
}
async function bookingsCalendar(t, more = {}) {
  const f = await columns(t, 'Bookings');
  await configure(t, 'view:calendar', (v, w) => retable(t, w, v, 'Bookings', { dateFieldId: f.From, titleFieldId: f.Number, size: 'S',
    colorRules: { backgroundField: f.Status, backgroundFieldLabel: 'Status' }, ...more }), { alone: true });
}
async function prodtree(t) {
  const f = await columns(t, 'Work order parts');
  const op = (name, icon, hue, more) => ({ id: 'op_' + name.toLowerCase(), label: name, fieldId: f[name] || f['Laser cutting'], statusFieldId: f[`${name} status`] || f['Laser cutting status'], icon, hue, ...more });
  await configure(t, 'view:prodtree', (v) => Object.assign(v.typeConfig, {
    operations: [op('Cutting', 'Zap', 7), op('Welding', 'Flame', 10), op('Painting', 'PaintRoller', 13, { order: true, orderStatusFieldId: f['Painting status'] })],
    labelLeadFieldId: f['Work order'], defaultView: 'simple', personPrefix: 'Person - ',
    orderStates: { notOrdered: ['To do', 'Offer requested'], ordered: ['In progress', 'Sent'], toCheck: ['Delivered'], completed: ['Finished'], problem: ['Complaint'] },
    orderDoneStates: ['Finished'], orderIgnoreStates: ['Cancelled'] }));
}

module.exports = Object.fromEntries(Object.entries(recipes).map(([file, fn]) => [file, async (t) => {
  for (const f of undo.splice(0)) await f();
  return fn(t);
}]));

