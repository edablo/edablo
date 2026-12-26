// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/** T2369 -- docs/manual/en/database, daily. How a recipe works: ../manual.cjs */
const { day } = require('../demo.cjs');

// ---- helpers of this area ---------------------------------------------------------
const FIELDS = 'Field gallery';

/** Right-click menu of a column of the open table. The grid draws only the columns on the
 *  screen, so the screen is made wide for the moment of the click. */
async function columnMenu(t, field) {
  const size = t.page.viewportSize();
  await t.size(7600, 1100);
  const head = t.page.locator('th, [role="columnheader"]').filter({ has: t.page.getByText(field, { exact: true }) }).first();
  await head.waitFor({ timeout: 15000 });
  await head.click({ button: 'right' });
  await t.page.getByText(/Edit field(…|\.\.\.)/).last().waitFor({ timeout: 8000 });
  return size;
}

/** The window "Edit field" of a field, as tall as its content. Returns {win, body}. */
async function edit(t, table, field, { fit = true, height = 1500 } = {}) {
  await t.database(table);
  await columnMenu(t, field);
  await t.page.getByText(/Edit field(…|\.\.\.)/).last().click({ timeout: 5000 });
  await t.size(1440, height);
  return fieldWindow(t, { fit });
}

/** t.fit for a window that is centred with a transform: pinned to the top instead. */
async function fitWindow(t, win, body, max = 1440) {
  await t.page.waitForTimeout(500);
  const need = await body.evaluate((el) => el.scrollHeight - el.clientHeight);
  const { height } = await win.boundingBox();
  await win.evaluate((el, h) => { Object.assign(el.style, { height: h + 'px', maxHeight: 'none', top: '20px', transform: 'translate(-50%, 0)' }); }, Math.min(height + Math.max(need, 0), max));
  await t.page.waitForTimeout(250);
}

async function fieldWindow(t, { fit = true } = {}) {
  const win = t.page.getByRole('button', { name: /^(Save changes|Create field)$/ }).last().locator('xpath=../..');
  await win.waitFor({ timeout: 10000 });
  await t.settle(win);
  const body = win.locator('xpath=./div[contains(@style,"overflow")]').first();
  if (fit) await fitWindow(t, win, body);
  return { win, body };
}

/** The open window made just tall enough to show the part between two of its headings:
 *  what a person gets by dragging the corner and scrolling. No `from` = the top. */
async function part(t, { win, body }, from, to) {
  const at = async (label) => body.evaluate((el, src) => {
    const re = new RegExp(src, 'i');
    const hit = [...el.querySelectorAll('span, div, label, p, button')].find((x) => re.test(x.textContent.trim()) && x.getClientRects().length);
    return hit ? hit.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop : null;
  }, label.source);
  const a = from ? await at(from) : 0;
  const b = to ? await at(to) : await body.evaluate((el) => el.scrollHeight);
  if (a == null || b == null) throw new Error(`no heading ${a == null ? from : to} in the window`);
  const chrome = (await win.boundingBox()).height - (await body.boundingBox()).height;
  await win.evaluate((el, h) => { Object.assign(el.style, { height: h + 'px', maxHeight: 'none', top: '20px', transform: 'translate(-50%, 0)' }); }, Math.min(1400, chrome + b - a + (from ? 0 : -8)));
  await body.evaluate((el, y) => { el.scrollTop = y; }, Math.max(0, a - 10));
  await t.page.waitForTimeout(250);
  return win;
}

/** One check box or switch of a window, by the text next to it. */
const check = (win, label) => win.locator('label', { hasText: label }).locator('input[type=checkbox]').first().check();

/** The rows of the table "Field gallery" as they would look after a few weeks of work: the
 *  seed wrote them all on one day, and it knows no second person for "Collaborators". */
async function examples(t) {
  const id = t.tableNamed(FIELDS).id;
  const fields = await t.get(`/api/baserow/tables/${id}/fields`);
  const idOf = (name) => (fields.list || fields.fields || fields).find((f) => (f.title || f.name) === name).id;
  const is = (k, name) => k === name || k === idOf(name);
  await t.fake(new RegExp(`/api/baserow/tables/${id}/data`), (real) => {
    let n = 4;
    for (const r of real.list || [real]) {
      n += 1;
      delete r._lmb;   // the engine swaps real names in plain answers only, not in a faked one
      for (const k of Object.keys(r)) {
        if (is(k, 'Collaborators')) r[k] = [{ id: 1, name: ['Ryan Brooks', 'Paul Harris', 'Emma Clarke'][n % 3] }];
        else if (is(k, 'Created by')) r[k] = 'Thomas Reed';
        else if (is(k, 'Last modified by')) r[k] = 'Emma Clarke';
        else if (typeof r[k] === 'string' && /^\d{4}-\d\d-\d\dT/.test(r[k])) r[k] = day(n - 14, `T0${n}:${n * 7}:00+00:00`);
      }
    }
    return real;
  });
}

/** One colored label per result of the formula, as "Display as select" stores it. */
async function formulaLabels(t) {
  const tab = t.tableNamed(FIELDS).id;
  const fields = await t.get(`/api/baserow/tables/${tab}/fields`);
  const f = (fields.list || fields.fields || fields).find((x) => (x.title || x.name) === 'Formula as a select');
  await t.fake(new RegExp(`/api/field-meta/${tab}`), (real) => {
    real.fields[f.id] = { ...real.fields[f.id], selectStyle: { options: [{ value: 'Paid', color: 'light-green' }, { value: 'Open', color: 'light-orange' }] } };
    return real;
  });
}

/** One table of the page "Field gallery": the one with this column. */
async function exampleTable(t, column, { width = 1200 } = {}) {
  await t.size(width, 2400);
  await t.mode('live');
  await t.go('/pg_ux_fld');
  const w = t.page.locator('[data-widget-id]').filter({ has: t.page.getByText(column, { exact: true }) }).first();
  await w.waitFor({ timeout: 25000 });
  await t.settle(w);
  return w;
}

/** One section of the record card of "Field gallery". */
async function exampleSection(t, title) {
  await t.record(FIELDS, 'Depot Berlin');
  await t.size(1000, 2400);
  const head = t.page.getByText(title, { exact: true }).nth(1);   // 0 = the jump bar above the card
  await head.waitFor({ timeout: 8000 });
  await t.settle();
  return head.locator('xpath=ancestor::*[.//*[@data-widget-id]][1]');
}

module.exports = {
};

// ---- every field type: its window, and its values on a record card -------------------
const TYPES = {
  text: ['Short text', /^Visible to roles/], 'long-text': ['Formatted text', /^Constraints/], url: ['Link with a text', /^Visible to roles/],
  email: ['Email', /^Panel display/], phone: ['Phone', /^Panel display/], number: ['Price', /^Panel display/],
  rating: ['Rating', /^Constraints/], duration: ['Duration', /^Constraints/], autonumber: ['Autonumber', /^Visible to roles/],
  'single-select': ['Single select', /^Constraints/], 'multiple-select': ['Multiple select', /^Constraints/], boolean: ['Checkbox', /^Panel display/],
  date: ['Date and time', /^Constraints/], 'created-on': ['Created on', /^Visible to roles/], 'last-modified': ['Last modified', /^Visible to roles/],
  link: ['Customer', /^Constraints/], count: ['Count', /^Progress bar/], rollup: ['Rollup', /^Progress bar/], lookup: ['Lookup', /^Panel display/],
  file: ['Files', /^Visible to roles/], collaborators: ['Collaborators', /^Visible to roles/], 'created-by': ['Created by', /^Visible to roles/],
  'last-modified-by': ['Last modified by', /^Visible to roles/], uuid: ['UUID', /^Visible to roles/], formula: ['Formula', /^Progress bar/],
};
for (const [type, [field, to]] of Object.entries(TYPES)) {
  module.exports[`field-edit-${type}.png`] = async (t) => {
    await t.fake('**/formula-preview', { value: 1487.5, error: null, unsupported: false, rowId: 3, rowLabel: 'Depot Berlin' });
    const w = await edit(t, FIELDS, field);
    if (type === 'collaborators') {
      // The page shows the DEFAULT state of a new field (notifications on). The demo field was
      // saved with them off, so tick the box in the open window; nothing is saved.
      const box = t.page.getByLabel('Notify user when added to a record');
      if (await box.count() && !(await box.first().isChecked())) await box.first().check();
    }
    return part(t, w, null, to);
  };
}
const VALUES = { text: 'Text', choices: 'Choices', dates: 'Dates', links: 'Linked records', system: 'Calculated and system', files: 'Files' };
for (const [name, title] of Object.entries(VALUES)) {
  module.exports[`field-values-${name}.png`] = async (t) => { await examples(t); await formulaLabels(t); return { loc: await exampleSection(t, title), pad: 6 }; };
}

// ---- database: tables, fields, rules, display, formulas ------------------------------
/** A dialog or panel by a text in it (every one of them has the modal shadow). */
const modal = (t, text) => t.page.locator('.shadow-modal, .shadow-menu, [data-portal] > div').filter({ hasText: text }).last();
const hit = (t, text) => t.page.getByText(text, { exact: typeof text === 'string' }).last().click({ timeout: 6000 });
const btn = (t, title) => t.page.locator(`button[title^="${title}"]`).first();
/** Right-click menu of a table in the list on the left. */
async function tableMenu(t, name) {
  await t.page.getByText(name, { exact: true }).first().click({ button: 'right' });
  await t.page.getByText('Duplicate', { exact: true }).last().waitFor({ timeout: 5000 });
}
/** In a field window: choose another type. */
async function pickType(t, win, from, to) {
  await win.getByRole('button', { name: from }).first().click();
  await t.page.getByPlaceholder(/Search types/).fill(to);
  await t.page.getByText(to, { exact: true }).last().click();
}
const fieldId = async (t, table, name) => {
  const f = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
  return String((f.list || f.fields || f).find((x) => (x.title || x.name) === name).id).replace('field_', '');
};

// ── pages: one table widget, set up the way a chapter needs it ──────────────────────
const BOOKINGS = 'nf_bookings';
const FLEET = 'nf_fleet';
const DELIVERIES = 'nf_deliveries';
const TOOLS = { allowUserSearch: true, allowUserSort: true, allowUserGrouping: true, userFilterButton: true, allowUserRowHeight: true, allowUserResizeColumns: true, allowExcelImport: true, allowExport: true,
  allowAddRow: true, allowCopy: true, allowDelete: true, allowBulkEdit: true, allowPublicLink: true, allowEnlarge: true, allowSavedFilters: true, pdf: { enabled: true } };

/** Open `page` in Live with its first table view changed by change(typeConfig, view), and only that view. */
async function onPage(t, page, change, { size = [1440, 900] } = {}) {
  await t.fake(new RegExp(`/api/page-config/${page}(\\?.*)?$`), (cfg) => {
    for (const s of cfg.views[0].sections) {
      const w = s.body.layout.find((x) => x.type === 'data' && x.views.some((v) => v.type === 'table'));
      if (!w) continue;
      const v = w.views.find((x) => x.type === 'table');
      change(v.typeConfig, v);
      w.viewAccess = { enabledTypes: ['table'], defaultViewId: v.viewId, allowUserSwitch: false };
      s.body.layout = [{ ...w, y: 0 }];
    }
    return cfg;
  });
  await t.size(...size);
  await t.mode('live');
  await t.go('/' + page);
  await t.page.locator('[data-widget-id] tbody tr td').first().waitFor({ timeout: 25000 });
  await t.settle();
}

async function search(t, text) {
  await t.mode('live');
  await t.size(1440, 900);
  await t.go('/' + BOOKINGS);
  await t.page.waitForTimeout(1200);
  await t.page.keyboard.press('Control+k');
  await t.page.keyboard.type(text, { delay: 30 });
  await t.page.waitForTimeout(2500);
}

/** The engine moves the mouse away before the picture: keep what the hover shows. */
const keepHover = (t) => t.page.evaluate(() => {
  for (const e of ['mouseout', 'mouseover', 'pointerout', 'pointerover']) window.addEventListener(e, (x) => x.stopPropagation(), true);
});

/** Far enough to leave the names of shops off the map. */
async function zoomOut(t) {
  for (let i = 0; i < 4; i++) { await t.page.locator('.leaflet-control-zoom-out').last().click(); await t.page.waitForTimeout(500); }
  await t.page.waitForTimeout(2500);
}

/** Three photos on one machine: the demo has one per machine. */
const photos = (t) => t.fake(new RegExp(`/api/baserow/tables/${t.tableNamed('Equipment').id}/data`), (real) => {
  for (const r of real.list || []) delete r._lmb;
  if (real.list?.length > 1) real.list = real.list.filter((r) => r['Inventory number'] >= 'EX');   // the machine of the picture stands in the first rows
  const first = (real.list || []).find((r) => r['Inventory number'] === 'EX-001' && r.Photo);
  const second = (real.list || []).find((r) => r['Inventory number'] === 'EX-002' && r.Photo);
  const file = (f, name, at) => Object.fromEntries(Object.entries(f).map(([k, v]) => [k, k !== 'name' && k !== 'url' && /\.jpg$/.test(v) ? name : k === 'uploaded_at' ? at : v]));
  if (first && second) first.Photo = [file(first.Photo[0], 'EX-001.jpg', day(-42, 'T09:10:00Z')), file(second.Photo[0], 'EX-001 before handover.jpg', day(-6, 'T07:05:00Z')), file(first.Photo[0], 'EX-001 spring check.jpg', day(-176, 'T12:40:00Z'))];
  return real;
});

/** The import window of Equipment with a file of 120 rows read and its columns joined. */
async function importWindow(t) {
  const kinds = [['Mini excavator 2.0 t', 'Earthmoving', 'Terrano'],
    ['Scissor lift 8 m', 'Access', 'Upreach'], ['Plate compactor 120 kg', 'Compaction', 'Groundline'],
    ['Mini crane 2 t', 'Access', 'Hillmark'], ['Generator 20 kVA', 'Power & climate', 'Voltara'], ['Submersible pump', 'Power & climate', 'Voltara']];
  const lines = Array.from({ length: 120 }, (_, i) => {
    const [name, group, maker] = kinds[i % kinds.length];
    return [`NW-${String(i + 1).padStart(3, '0')}`, name, group, maker, i === 4 ? 'unknown' : 2018 + (i % 8), `${80 + (i % 20) * 15}.00`, 'Supplier list'].join(',');
  });
  const csv = ['Inventory number,Name,Category,Maker / Model,Year built,Daily rate,Source', ...lines].join('\n');
  await t.size(1440, 1400);
  await t.database('Equipment');
  await t.page.locator('[title^="Import from file"]').first().click();
  await t.page.locator('input[type=file]').last().setInputFiles({ name: 'new-machines.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await t.page.getByText('Choose different file').waitFor({ timeout: 20000 });
  await t.page.waitForTimeout(800);
  const win = modal(t, 'Choose different file');
  await win.locator('[data-import-match] select').first().selectOption('upsert').catch(() => {});   // T2433
  await win.locator('[data-import-match] select').nth(1).selectOption({ label: 'Inventory number' }).catch(() => {});
  await t.page.waitForTimeout(500);
  return win;
}

Object.assign(module.exports, {
  'db-overview-links.png': async (t) => { await t.database('Bookings'); return null; },

  // tables.md
  'db-tables-sidebar.png': async (t) => { await t.database('Equipment'); await tableMenu(t, 'Equipment'); return null; },
  'db-table-access.png': async (t) => {
    await t.database('Invoices');
    await tableMenu(t, 'Invoices');
    await hit(t, 'Who can see this table');
    const w = modal(t, 'Only these roles');
    await w.getByText('Only these roles', { exact: true }).click();
    for (const r of ['Office', 'Mechanic']) await w.locator('label', { hasText: r }).last().click();
    return w;
  },
  'db-table-delete.png': async (t) => {
    await t.fake('**/api/raw/trashed-tables', (real) => ({ ...real, window_hours: 72 }));   // the normal time; the demo server keeps more
    await t.database('Documents');
    await tableMenu(t, 'Documents');
    await hit(t, 'Delete');
    const w = modal(t, 'Delete table');
    await w.locator('input').last().fill('Docum');
    return w;
  },
  'db-tables-recently-deleted.png': async (t) => {
    await t.fake('**/api/raw/trashed-tables', { window_hours: 72, list: [
      { id: 9002, name: 'Deliveries copy', trashed_at: day(0, 'T06:10:00+00:00'), purge_at: day(3, 'T06:10:00+00:00'), hours_left: 69, field_count: 7 },
      { id: 9001, name: 'Old price list', trashed_at: day(-2, 'T13:20:00+00:00'), purge_at: day(1, 'T13:20:00+00:00'), hours_left: 28, field_count: 5 }] });
    await t.database('Equipment');
    await hit(t, 'Recently deleted');
    await t.page.getByText('Old price list').waitFor();
    return { loc: modal(t, 'Recently deleted tables'), pad: 42 };
  },
  'db-add-database.png': async (t) => {
    await t.fake('**/api/raw/database', (real) => ({ ...real, max_databases: 3 }));
    await t.database('Equipment');
    await t.page.getByText('Add database').first().click();
    const w = modal(t, 'Create new');
    await w.locator('input').first().fill('Workshop');
    return w;
  },
  'db-structure-changes.png': async (t) => {
    const id = t.tableNamed('Equipment').id;
    await t.fake(/\/api\/snapshots\/?$/, { list: [{ id: 12, tenant_id: 'demo-rental', schema_name: 'snap_demo_12', label: 'Before the price change', created_at: day(-2, 'T07:15:00+00:00'), created_by: 'Thomas Reed', app_id: 1, table_count: 14, size_bytes: 3145728, status: 'ready', auto: false }] });
    const row = (x) => ({ table_id: id, live_name: x.name, point_name: x.name, point_params: {}, live_params: {}, point_options: [], live_options: [], primary: false, changes: [], reversibility: 'full', blocked_reason: null, trash_state: null, params_known: true, ...x });
    const fields = [
      row({ field_id: 1, name: 'Fuel type', status: 'deleted', live_name: null, live_type: null, point_type: 'single_select', trash_state: 'restorable' }),
      row({ field_id: 2, name: 'Photo', status: 'added', point_name: null, point_type: null, live_type: 'file', live_values: 58 }),
      row({ field_id: 3, name: 'Year built', status: 'type_changed', point_type: 'text', live_type: 'number', reversibility: 'lossy', live_values: 58 }),
      row({ field_id: 4, name: 'State', status: 'options_changed', point_type: 'single_select', live_type: 'single_select' })];
    await t.fake('**/api/recovery/restore-preview*', { point: { at: day(-2, 'T07:15:00+00:00') }, may_rewind_data: true, trash_hours: 72, partial: false,
      tables: [{ id, name: 'Equipment' }], tables_only_in_point: [], tables_only_live: [], fields, counts: { deleted: 1, added: 1, type_changed: 1, options_changed: 1 }, changed: 4 });
    await t.go('/workspace/snapshots');
    await btn(t, 'Structure changes since').click();
    await t.page.getByText('Fuel type').waitFor({ timeout: 8000 });
    return modal(t, 'Restore to this point');
  },

  // editor-tools.md
  'db-editor-toolbar.png': async (t) => {
    const view = (viewId, name) => ({ viewId, name, type: 'table', userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: {} });
    await t.fake('**/saved-views', { views: [view('v_all', 'All records'), view('v_service', 'In service')], viewAccess: { defaultViewId: 'v_all', allowUserSwitch: true } });
    await t.size(1440, 420);
    await t.database('Equipment');
    return null;
  },
  'db-field-type-colours.png': async (t) => {
    await t.database('Bookings');
    await btn(t, 'Field type colours').click();
    await hit(t, 'Colour all types');
    return null;
  },
  'db-field-dependencies.png': async (t) => {
    await t.database('Bookings');
    await columnMenu(t, 'Days');
    await t.page.getByText(/Show dependencies/).last().click();
    await t.size(1440, 1100);
    await t.settle();
    return modal(t, 'Used in the panel');
  },
  'db-table-dependencies.png': async (t) => {
    await t.database('Customers');
    await t.size(1440, 1100);
    await t.page.getByRole('button', { name: 'Dependencies' }).first().click();
    const w = modal(t, 'Incoming links');
    await w.waitFor({ timeout: 10000 });
    return w;
  },
  'db-fields-recently-deleted.png': async (t) => {
    await t.fake('**/trashed-fields', { window_hours: 72, list: [
      { id: 9101, name: 'Fuel type', trashed_at: day(0, 'T06:40:00+00:00'), purge_at: day(3, 'T06:40:00+00:00'), hours_left: 70 },
      { id: 9100, name: 'Old inventory number', trashed_at: day(-1, 'T09:00:00+00:00'), purge_at: day(2, 'T09:00:00+00:00'), hours_left: 48 }] });
    await t.database('Equipment');
    await btn(t, 'Recently deleted fields').click();
    await t.page.getByText('Fuel type').waitFor();
    return { loc: modal(t, 'Recently deleted fields'), pad: 40 };
  },
  'db-records-recently-deleted.png': async (t) => {
    const row = (id, name, kind, who, del, left) => ({ id, name, deleted_at: day(del, 'T09:12:00+00:00'),
      deleted_by: { kind, name: who, via: kind === 'ai' ? 'Claude' : null }, purge_at: day(left, 'T09:12:00+00:00'), hours_left: left * 24 });
    await t.fake('**/api/trash/rows*', { total: 4, name_hidden: false, window_hours: 720, list: [
      row(148, 'Mini excavator 1.8 t', 'person', 'Emma Clarke', 0, 30),
      row(131, 'Tower light, diesel', 'token', 'Emma Clarke', -1, 29),
      row(127, 'Plate compactor 90 kg', 'token', 'Emma Clarke', -1, 29),
      row(96, 'Generator 20 kVA', 'ai', 'Emma Clarke', -6, 24)] });
    await t.database('Equipment');
    await btn(t, 'Recently deleted records').click();
    const w = modal(t, 'Recently deleted records');
    await w.getByRole('checkbox').nth(1).check();
    await w.getByRole('checkbox').nth(2).check();
    return { loc: w, pad: 40 };
  },
  'db-recent-operations.png': async (t) => {
    const at = (min) => new Date(Date.parse(day(0, 'T08:00:00Z')) - min * 60e3).toISOString();
    const job = (id, kind, table, status, total, done, min, result) => ({ job_id: id, kind, table_id: t.tableNamed(table).id, status, done, total, result, error: null, created_at: at(min), finished_at: status === 'running' ? null : at(min - 1), acknowledged: false });
    await t.fake('**/api/jobs/recent*', { jobs: [
      job(5, 'bulk-patch', 'Equipment', 'running', 240, 150, 0, null),
      job(4, 'bulk-delete', 'Bookings', 'done', 312, 312, 95, { ok_count: 312, errors: [] }),
      job(3, 'bulk-create', 'Field gallery', 'done', 120, 120, 1500, { ok_count: 118, errors: [{ row: 1 }, { row: 2 }] }),
      job(2, 'bulk-duplicate', 'Invoices', 'done', 20, 20, 3100, { ok_count: 20, errors: [] })] });
    await t.database('Equipment');
    await t.page.getByText('AL', { exact: true }).last().click();
    await hit(t, /Recent operations/);
    const w = modal(t, 'Bulk operations you started');
    await w.getByText('Equipment').first().waitFor();
    // the turning icon of the running edit stands still, or the engine waits for it to end
    await w.evaluate((el) => el.querySelectorAll('.animate-spin').forEach((x) => x.classList.remove('animate-spin')));
    return w;
  },

  // fields.md
  'field-new.png': async (t) => {
    await t.database('Equipment');
    await t.size(3200, 900);
    await t.page.locator('[title="Add field"]').first().click();
    await t.size(1440, 900);
    const { win } = await fieldWindow(t, { fit: false });
    await win.locator('input').first().fill('Weight');
    await win.getByRole('button', { name: /Single line text/ }).first().click();
    await t.page.getByPlaceholder(/Search types/).waitFor();
    return null;
  },
  'field-edit-window.png': async (t) => {
    const w = await edit(t, 'Equipment', 'Maker / Model');   // a number has a part more and is taller than a picture may be
    return w.win;
  },
  'field-duplicate.png': async (t) => {
    await t.database('Equipment');
    await columnMenu(t, 'Daily rate');
    await t.page.getByText(/Duplicate field/).last().click();
    await t.size(1440, 900);
    return t.page.getByText('Copy field values?').last().locator('xpath=ancestor::div[contains(@class,"shadow-") or contains(@style,"shadow")][1]');
  },
  'field-type-change.png': async (t) => {
    const w = await edit(t, 'Parts', 'Supplier');   // a handful of values: each becomes an option
    await pickType(t, w.win, /Single line text/, 'Single select');
    await t.settle(w.win);
    return part(t, w, null, /^Constraints/);
  },
  'field-delete-several.png': async (t) => {
    await t.database('Equipment');
    await t.size(3400, 900);
    for (const n of ['Maker / Model', 'Year built', 'Deposit']) await t.page.locator('th').filter({ has: t.page.getByText(n, { exact: true }) }).first().click({ modifiers: ['Control'] });
    await t.page.locator('th').filter({ has: t.page.getByText('Year built', { exact: true }) }).first().click({ button: 'right' });
    await t.page.getByText(/Delete 3 fields/).last().click();
    await t.size(1440, 900);
    return modal(t, 'Delete 3 fields');
  },

  // field-types.md
  'field-types-list.png': async (t) => {
    await t.database('Equipment');
    await t.size(3200, 1200);
    await t.page.locator('[title="Add field"]').first().click();
    await t.size(1440, 1300);
    const { win } = await fieldWindow(t, { fit: false });
    await win.getByRole('button', { name: /Single line text/ }).first().click();
    const search = t.page.getByPlaceholder(/Search types/);
    await search.waitFor();
    const list = search.locator('xpath=ancestor::*[contains(@style,"fixed") or contains(@style,"absolute")][1]');
    await list.evaluate((el) => { for (const x of [el, ...el.querySelectorAll('div')]) if (x.style.maxHeight) x.style.maxHeight = 'none'; });
    return list;
  },
  'field-select-options.png': async (t) => {
    const w = await edit(t, 'Bookings', 'Status');
    await part(t, w, null, /^Constraints/);
    await w.win.locator('button[title="Option colour"]').nth(1).click();
    return w.win;
  },
  'field-rollup-options.png': async (t) => {
    const w = await edit(t, FIELDS, 'Rollup');
    await w.win.getByText('Add condition', { exact: true }).click();
    await w.win.getByText('Select field', { exact: true }).click();
    await t.page.getByText('Status', { exact: true }).last().click();
    await t.page.waitForTimeout(800);
    await w.win.getByText('— value —', { exact: true }).click();
    await t.page.getByText('Reserved', { exact: true }).last().click();
    await t.page.waitForTimeout(500);
    return part(t, w, /^Through link field/, /^Decimal places/);
  },
  'field-rollup-join.png': async (t) => {
    const w = await edit(t, FIELDS, 'Rollup');
    await w.win.getByText('Days', { exact: true }).first().click();
    await t.page.getByText('Number', { exact: true }).last().click();
    await t.page.waitForTimeout(500);
    await w.win.locator('select').filter({ hasText: 'Join text' }).first().selectOption({ label: 'Join text' });
    await w.win.getByText('\u2014 pick a sort field \u2014').click({ timeout: 15000 });   // "Checking\u2026" before that
    await t.page.getByText('From', { exact: true }).last().click();
    await w.win.locator('[data-sort-key]').waitFor();
    return part(t, w, /^Through link field/, /^Filter records/);
  },

  // field-display.md
  'field-display-link-variants.png': async (t) => exampleTable(t, 'Link with a text', { width: 1120 }),
  'field-display-numbers.png': async (t) => exampleTable(t, 'Paid as a bar', { width: 1700 }),
  'field-display-addresses.png': async (t) => exampleTable(t, 'Address with a map', { width: 820 }),
  'field-display-progress.png': async (t) => {
    const w = await edit(t, FIELDS, 'Paid as a bar with value');
    return part(t, w, /^Progress bar/, /^Panel display/);
  },
  'field-display-location.png': async (t) => {
    const w = await exampleTable(t, 'Address with a map');
    await t.size(1200, 900);
    await w.getByText(/Gartenfelder/).last().click();
    await t.page.getByText('Address (shown to the driver)').waitFor({ timeout: 10000 });
    await zoomOut(t);
    return { loc: modal(t, 'My location'), pad: 120 };
  },
  'field-display-richtext.png': async (t) => {
    await exampleSection(t, 'Text');
    return { loc: t.page.locator('[data-widget-id]').filter({ hasText: 'Yearly service' }).last(), pad: 8 };
  },
  'field-display-formula-select.png': async (t) => {
    await formulaLabels(t);
    const w = await edit(t, FIELDS, 'Formula as a select');
    return part(t, w, /^Display as select/, /^Description/);
  },
  'field-display-formula-labels.png': async (t) => { await examples(t); await formulaLabels(t); return exampleTable(t, 'Formula as a select', { width: 1500 }); },

  // field-rules.md
  'field-default-value.png': async (t) => {
    const w = await edit(t, 'Bookings', 'Status');
    await w.win.getByText('— No default —').last().click();
    await t.page.getByText('Reserved', { exact: true }).last().click();
    return part(t, w, /^Default value/, /^Constraints/);
  },
  'db-defaults-panel.png': async (t) => {
    await t.fake(new RegExp(`/api/raw/tables/${t.tableNamed('Bookings').id}/schema`), (real) => {
      const f = (name) => real.fields.find((x) => x.name === name);
      for (const [name, value] of [['Status', 'Reserved'], ['Transport', 'Customer collects']]) f(name).default_value = { kind: 'single_select', value: f(name).select_options.find((o) => o.value === value).id };
      f('Days').default_value = { kind: 'text', value: '1' };
      f('From').default_value = { kind: 'date_now', value: true };
      return real;
    });
    await t.database('Bookings');
    await t.size(1440, 1000);
    await t.page.getByRole('button', { name: 'Defaults' }).click();
    return t.page.getByText('Fills in a field').last().locator('xpath=ancestor::div[contains(@style,"box-shadow")][1]');
  },
  'field-constraints.png': async (t) => {
    const w = await edit(t, 'Equipment', 'Daily rate');
    await check(w.win, 'Required (everywhere)');
    const range = w.win.getByPlaceholder('—');
    await range.nth(0).fill('1');
    await range.nth(1).fill('5000');
    return part(t, w, /^Constraints/, /^Progress bar/);
  },
  'field-date-allowance.png': async (t) => {
    const key = 'field_' + await fieldId(t, FIELDS, 'Date');
    await t.fake(new RegExp(`/api/field-meta/${t.tableNamed(FIELDS).id}`), (real) => { real.fields[key] = { ...real.fields[key], dateAllowance: 'today_future' }; return real; });
    const w = await exampleTable(t, 'Date and time', { width: 1200 });
    await w.locator('td').filter({ hasText: /^\d\d\/\d\d\/\d{4}$/ }).last().dblclick();
    const today = t.page.locator('button:visible').filter({ hasText: /^Today$/ }).last();
    await today.waitFor({ timeout: 8000 });
    return { loc: today.locator('xpath=../..'), pad: 60 };
  },
  'field-roles.png': async (t) => {
    const w = await edit(t, 'Equipment', 'Replacement value');
    await part(t, w, /^Panel display/, /^AI fill/);
    await w.win.getByText(/^All except/).first().click();
    await t.page.waitForTimeout(400);
    return { loc: w.win, pad: 44 };
  },
  'field-manage-options.png': async (t) => {
    const key = 'field_' + await fieldId(t, 'Equipment', 'Category');
    await t.fake(new RegExp(`/api/field-meta/${t.tableNamed('Equipment').id}`), (real) => { real.fields[key] = { ...real.fields[key], allowAddOptions: true }; return real; });
    await t.database('Equipment');
    await t.page.getByText('Power & climate', { exact: true }).first().click();
    await t.page.waitForTimeout(600);
    await t.page.locator('[title="Manage options"]').last().click();
    const box = modal(t, 'Add option');
    return { loc: box, pad: 60 };
  },
  'field-new-record-from-picker.png': async (t) => {
    const w = await edit(t, 'Invoices', 'Booking');
    await check(w.win, 'Allow +New record from picker');
    await w.win.locator('select').filter({ hasText: 'New booking' }).last().selectOption({ label: 'New booking' });
    return part(t, w, /^Linked records/, /^Picker filter/);
  },
  'field-ai-fill.png': async (t) => {
    const w = await edit(t, FIELDS, 'Short text');
    await check(w.win, 'Enable AI fill for this field');
    await w.win.locator('select').filter({ hasText: 'Select an attachment field' }).selectOption({ label: 'Files' });
    const text = w.win.locator('textarea').last();
    await text.click();
    await t.page.keyboard.type('The inspection number from the top of the page');
    return part(t, w, /^AI fill/, /^Show dependencies/);
  },

  // formulas.md
  'field-formula-editor.png': async (t) => {
    await t.fake('**/formula-preview', { value: 1487.5, error: null, unsupported: false, rowId: 3, rowLabel: 'Depot Berlin' });
    const w = await edit(t, FIELDS, 'Formula');
    return part(t, w, null, /^Description/);
  },
  'field-formula-ai.png': async (t) => {
    await t.fake('**/formula-preview', { value: 1487.5, error: null, unsupported: false, rowId: 3, rowLabel: 'Depot Berlin' });
    await t.fake('**/api/ai/formula-explain', { explanation: 'Adds 19 % tax to the price. The result is the price that the customer pays.' });
    const w = await edit(t, FIELDS, 'Formula');
    await w.win.getByText('Explain', { exact: true }).click();
    await w.win.getByText('AI assist', { exact: true }).click();
    await w.win.locator('textarea').first().fill('Price with 19 % tax, but nothing if the price is empty');
    return part(t, w, null, /^Decimal places/);
  },

  'field-stage-moves.png': async (t) => {
    const key = 'field_' + await fieldId(t, 'Bookings', 'Status');
    const move = (role, from, to) => ({ role, from, to });
    await t.fake(new RegExp(`/api/field-meta/${t.tableNamed('Bookings').id}`), (real) => {
      real.fields[key] = { ...real.fields[key], transitions: [move('automation', '*', '*'), move('*', '__create__', 'Reserved'), move('role1', 'Reserved', 'Cancelled'), move('role2', 'Reserved', 'Out'), move('role2', 'Out', 'Returned')] };
      return real;
    });
    const table = t.tableNamed('Bookings').id;
    const { list } = await t.get(`/api/baserow/tables/${table}/data?limit=1&sort=-id`);
    await t.mode('design');
    await t.size(1440, 1500);
    await t.go(`/nf_dashboard/r/${table}/${list[0].id ?? list[0].Id}/rl_default`);
    const stages = t.page.locator('[data-widget-id="w_stages"]').first();
    await stages.waitFor({ timeout: 25000 });
    await t.settle();
    await stages.click({ position: { x: 10, y: 8 }, force: true });
    const win = t.page.locator('[data-setup-panel]').last();
    await win.waitFor();
    const float = win.getByTitle('Undock (float)');
    if (await float.count()) await float.click();
    await win.getByText('Add a move').waitFor();
    await win.evaluate((el) => Object.assign(el.style, { top: '40px', left: '200px', width: '720px', height: '446px', maxHeight: 'none' }));
    await t.page.waitForTimeout(800);
    return win;
  },

  // import.md
  'db-import-mapping.png': async (t) => importWindow(t),
  'db-import-preview.png': async (t) => {
    await importWindow(t);
    await t.page.getByRole('button', { name: /^Review/ }).click();
    await t.page.getByText('← Back').waitFor({ timeout: 20000 });
    for (const b of await modal(t, '← Back').locator('input[type=checkbox]').all()) await b.check();
    return modal(t, '← Back');
  },
  'db-import-summary.png': async (t) => {
    await t.fake('**/rows/bulk-create*', { created: Array.from({ length: 104 }, (_, i) => 5000 + i), updated: Array.from({ length: 16 }, (_, i) => i + 1), failures: [] });
    await importWindow(t);
    await t.page.getByRole('button', { name: /^Review/ }).click();
    await t.page.getByText('← Back').waitFor({ timeout: 20000 });
    await modal(t, '← Back').locator('button').last().click();
    await t.page.getByText('Import another file').waitFor({ timeout: 20000 });
    return modal(t, 'Import another file');
  },

  // daily/table.md
  'daily-table-toolbar.png': async (t) => {
    await onPage(t, BOOKINGS, (c, v) => { Object.assign(c, TOOLS); v.group = []; }, { size: [1440, 460] });
    return null;
  },
  'daily-table-manual-order.png': async (t) => {
    await onPage(t, DELIVERIES, (c, v) => { Object.assign(c, TOOLS, { manualOrderEnabled: true, manualOrderKind: 'native' }); v.group = []; v.sort = []; }, { size: [1440, 620] });
    await btn(t, 'Sort').click();
    await t.page.waitForTimeout(800);
    await t.page.locator('tbody tr').nth(2).locator('td').nth(1).hover();
    await t.page.locator('tbody [title="Drag to reorder"]').waitFor({ timeout: 5000 });
    await keepHover(t);
    return null;
  },
  'daily-table-ask-ai.png': async (t) => {
    const f = async (name) => 'field_' + await fieldId(t, 'Bookings', name);
    await t.fake('**/api/ai/operator', { conditions: [{ field: await f('Status'), operator: 'is', value: 'Out' }, { field: await f('To'), operator: 'is before', value: day(0) }], logicalOperator: 'and', mode: 'view',
      sort: [{ fieldId: await f('To'), desc: true }], group: [], columns: [], explanation: 'Bookings that should be back already, newest first', dropped: [], rawQuery: '' });
    await onPage(t, BOOKINGS, (c, v) => { Object.assign(c, TOOLS); v.group = []; }, { size: [1440, 620] });
    await t.page.locator('[title^="Describe what you want"]').first().click();
    await t.page.getByPlaceholder(/^Describe what you want/).fill('Equipment that should be back already, newest first');
    await t.page.keyboard.press('Control+Enter');
    await t.page.waitForTimeout(1200);
    return null;
  },
  'daily-table-row-menu.png': async (t) => {
    const f = async (name) => 'field_' + await fieldId(t, 'Bookings', name);
    const mapping = [{ fieldId: await f('Notes'), label: 'Notes' }];
    const contextFieldIds = [await f('Customer')];
    await onPage(t, BOOKINGS, (c, v) => { Object.assign(c, TOOLS, { aiExtract: { sourceKind: 'fields', contextFieldIds, mapping } }); v.group = []; }, { size: [1440, 620] });
    await t.page.locator('tbody tr').nth(2).locator('td').nth(2).click({ button: 'right' });
    await t.page.waitForTimeout(500);
    return { loc: t.page.getByText('Insert row above').locator('xpath=ancestor::div[contains(@class,"shadow") or contains(@style,"shadow")][1]'), pad: 90 };
  },
  'daily-table-cell-range.png': async (t) => {
    await onPage(t, FLEET, (c, v) => { Object.assign(c, TOOLS, { allowFillHandle: true }); v.group = []; }, { size: [1440, 560] });
    const cell = (r, c) => t.page.locator('tbody tr').nth(r).locator('td').nth(c);
    await cell(1, 2).click({ modifiers: ['Control'] });
    for (const key of ['Right', 'Right', 'Down', 'Down', 'Down', 'Down']) await t.page.keyboard.press(`Shift+Arrow${key}`);
    await t.page.waitForTimeout(400);
    return null;
  },
  'daily-table-bulk-edit.png': async (t) => {
    await onPage(t, FLEET, (c, v) => { Object.assign(c, TOOLS); v.group = []; }, { size: [1440, 760] });
    for (let r = 0; r < 5; r++) { const row = t.page.locator('tbody tr').nth(r); await row.locator('td').first().hover(); await row.locator('[title="Select row"], input[type=checkbox]').first().click(); }
    await t.page.getByText('Edit cells').first().click();
    await t.page.getByText('Daily rate', { exact: true }).last().click();
    await t.page.getByText('Add amount').last().click();
    await t.page.getByPlaceholder(/^e\.g\. 5 or/).fill('5');
    await t.page.waitForTimeout(300);
    return { loc: modal(t, 'Add amount'), pad: 110 };
  },
  'daily-table-totals.png': async (t) => {
    const id = await fieldId(t, 'Bookings', 'Value');
    await t.page.evaluate(([k, v]) => localStorage.setItem(k, v), [`edablo_aggr_${t.tableNamed('Bookings').id}`, JSON.stringify({ [id]: 'sum', ['field_' + id]: 'sum' })]);
    await onPage(t, BOOKINGS, (c, v) => { Object.assign(c, TOOLS, { showFooter: true }); v.group = []; }, { size: [1440, 620] });
    await t.page.locator('tfoot').getByTitle(/Summarize/).nth(5).click();
    await t.page.waitForTimeout(500);
    return null;
  },
  'daily-table-labels.png': async (t) => {
    const id = 'field_' + await fieldId(t, 'Equipment', 'Inventory number');
    await onPage(t, FLEET, (c, v) => { Object.assign(c, TOOLS, { pdf: { enabled: true, header: true, orientation: 'auto', colors: true, title: '', filename: '', visibleTo: [], ownerOnly: false,
      labels: { enabled: true, codeFieldId: id, codeFieldLabel: 'Inventory number', kind: 'qr', cols: 3, wMm: 70, hMm: 37, showText: true } } }); v.group = []; }, { size: [1440, 620] });
    await t.page.locator('[data-widget-id] button:has(svg.lucide-printer)').first().click();
    await t.page.waitForTimeout(400);
    return { loc: t.page.getByText('Print table').locator('xpath=ancestor::div[contains(@class,"shadow") or contains(@style,"shadow")][1]'), pad: 60 };
  },

  // daily/records.md
  'daily-public-link.png': async (t) => {
    await onPage(t, BOOKINGS, (c, v) => { Object.assign(c, TOOLS); v.group = []; }, { size: [1440, 900] });
    await t.page.locator('tbody tr').nth(1).locator('td').nth(2).click({ button: 'right' });
    await t.page.getByText('Public link').last().click();
    const box = modal(t, 'Update this row');
    const forms = box.locator('select').filter({ hasText: 'Take a booking' });
    if (await forms.count()) await forms.selectOption({ label: 'Take a booking' });
    await t.page.waitForTimeout(900);
    return box;
  },
  'daily-richtext-toolbar.png': async (t) => {
    const loc = await exampleSection(t, 'Text');
    await t.page.getByText('Everything works.').first().click();
    await t.page.waitForTimeout(800);
    return { loc, pad: 6 };
  },
  'daily-link-picker.png': async (t) => {
    await exampleSection(t, 'Linked records');
    await t.size(1440, 1200);
    await t.page.getByText(/^BK-\d{4}-/).first().scrollIntoViewIfNeeded();
    await t.page.locator('[data-widget-id]').filter({ hasText: /BK-\d{4}-/ }).last().locator('button:has(svg.lucide-link-2), button:has(svg.lucide-link), svg.lucide-link, svg.lucide-link-2').last().click();
    await t.page.waitForTimeout(1200);
    return { loc: t.page.getByText('Linked (3)').locator('xpath=ancestor::div[contains(@class,"shadow") or contains(@style,"shadow")][1]'), pad: 70 };
  },

  // daily/search.md
  'daily-search-results.png': async (t) => { await search(t, 'excavator'); return null; },
  'daily-search-record.png': async (t) => {
    await search(t, 'EX-001');
    await t.page.getByText('EX-001', { exact: true }).last().click();
    await t.page.waitForTimeout(1200);
    return null;
  },

  // daily/location.md
  'daily-location-window.png': async (t) => {
    const id = 'field_' + await fieldId(t, 'Deliveries', 'Site address');
    await onPage(t, DELIVERIES, (c, v) => { v.group = []; v.visibleFields.unshift(id); c.colOrder.unshift(id); c.columns[id] = { visible: true }; }, { size: [1440, 900] });
    await t.page.locator('tbody svg.lucide-map-pin').first().click();
    const box = t.page.getByPlaceholder(/^Search an address/);
    await box.waitFor();
    // the live answer is a list of the companies at that address
    const near = (label, i) => ({ label, lat: 52.461 + i / 1000, lng: 13.323 + i / 1000 });
    await t.fake('**/api/geo/search?*', { results: ['Schloßstraße 80, Steglitz, 12165 Berlin, Deutschland', 'Schloßstraße 80, Charlottenburg, 14059 Berlin, Deutschland', 'Schloßstraße 8, Köpenick, 12557 Berlin, Deutschland'].map(near), provider: 'nominatim', degraded: false });
    await box.pressSequentially('Schlossstrasse 80, Berlin', { delay: 20 });
    await t.page.getByText('12557 Berlin').waitFor();
    const pin = await t.page.locator('.leaflet-marker-icon').last().boundingBox();
    await t.page.mouse.move(pin.x + pin.width / 2, pin.y + pin.height);
    for (let i = 0; i < 2; i++) { await t.page.mouse.wheel(0, 60); await t.page.waitForTimeout(500); }
    await t.page.waitForTimeout(2500);
    return { loc: modal(t, 'My location'), pad: 10 };
  },

  // daily/files.md
  'daily-files-window.png': async (t) => {
    await photos(t);
    const photo = 'field_' + await fieldId(t, 'Equipment', 'Photo');
    await onPage(t, FLEET, (c, v) => { v.group = []; const id = photo; for (const list of [v.visibleFields, c.colOrder]) { if (list.includes(id)) list.splice(list.indexOf(id), 1); list.unshift(id); } c.columns[id] = { visible: true }; }, { size: [1440, 900] });
    await t.page.locator('tbody tr').filter({ hasText: 'EX-001' }).first().locator('td').nth(1).click({ position: { x: 3, y: 3 } });
    await t.page.waitForTimeout(1500);
    return modal(t, '3 files');
  },
  'daily-files-preview.png': async (t) => {
    await photos(t);
    const photo = 'field_' + await fieldId(t, 'Equipment', 'Photo');
    await onPage(t, FLEET, (c, v) => { v.group = []; const id = photo; for (const list of [v.visibleFields, c.colOrder]) { if (list.includes(id)) list.splice(list.indexOf(id), 1); list.unshift(id); } c.columns[id] = { visible: true }; }, { size: [1440, 900] });
    await t.page.locator('tbody tr').filter({ hasText: 'EX-001' }).first().locator('img').nth(1).evaluate((el) => el.click());
    await t.page.waitForTimeout(2500);
    return null;
  },
  'daily-files-section.png': async (t) => {
    await t.fake(new RegExp(`/api/baserow/tables/${t.tableNamed('Documents').id}/data`), (real) => {
      for (const r of real.list || []) { delete r._lmb; for (const v of Object.values(r)) if (Array.isArray(v)) for (const f of v) if (f?.uploaded_at) f.uploaded_at = day(-12, 'T09:15:00Z'); }
      return real;
    });
    await t.mode('live');
    await t.size(1440, 900);
    await t.go('/nf_documents');
    const row = t.page.locator('tbody tr').filter({ hasText: 'FB-120: 3D model' }).first();
    await row.waitFor({ timeout: 25000 });
    await t.page.waitForTimeout(1500);
    await row.locator('img').last().evaluate((el) => el.click());
    await t.page.getByTitle('Section', { exact: true }).click({ timeout: 60000 });
    await t.page.waitForTimeout(800);
    await t.page.getByRole('button', { name: 'z', exact: true }).last().click();   // across the bracket: the whole cut face looks at the reader
    const slider = t.page.locator('input[type=range]').last();
    await slider.fill(await slider.evaluate((el) => {
      const step = Number(el.step) || 1;
      return String(Number(el.min) + Math.round((Number(el.max) - Number(el.min)) / 2 / step) * step);
    }));
    await t.page.waitForTimeout(1200);
    return null;
  },
});
