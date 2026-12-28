// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2369 -- docs/manual/en/designer and the chapters in docs/manual/en. How a recipe works: ../manual.cjs
 *
 * Most of these pictures need a page the demo does not publish: rules, tabs, a badge. The
 * recipe edits the page's config on its way to the browser (editPage), in the shape of
 * backend/schemas; the records stay the real ones of the demo tenant.
 */
const { day } = require('../demo.cjs');
const OFFICE = 'role1', MECHANIC = 'role3';

/** {title: field} of a demo table; field.id is 'field_N'. */
async function fieldsOf(t, table) {
  const { fields } = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
  return new Proxy(Object.fromEntries(fields.map((f) => [f.title, f])), {
    get: (o, k) => { if (typeof k === 'string' && k !== 'then' && !o[k]) throw new Error(`no field "${k}" in ${table}`); return o[k]; },
  });
}
let seq = 0;
const uid = (p) => `${p}_shot${++seq}`;
const cond = (f, operator, value = '') => ({ id: uid('f'), type: 'condition', field: f.id, fieldUidt: f.uidt, operator, value, _fieldLabel: f.title });
const all = (...conditions) => ({ logicalOperator: 'and', conditions });
const any = (...conditions) => ({ logicalOperator: 'or', conditions });

/** Serve page `id` with edit(cfg) applied, for this recipe only. */
const editPage = (t, id, edit) => t.fake(new RegExp(`/api/page-config/${id}(\\?.*)?$`), (cfg) => { edit(cfg); return cfg; });
const widgetsOf = (cfg) => cfg.views[0].sections.flatMap((s) => s.body?.layout || []);
/** A widget is called by its page and its title: every new seed of the demo draws new ids. */
const nameOf = (w) => w.config?.title || w.views?.[0]?.name;
const idOf = (t, pg, name) => t.widget((w) => nameOf(w) === name && t.pages.find((p) => p.id === pg).items.includes(w)).w.id;
/** Serve page `pg` with only the widget `name`, changed by edit(widget, view). */
const editWidget = (t, pg, name, edit, alone = true) => editPage(t, pg, (cfg) => {
  const w = widgetsOf(cfg).find((x) => nameOf(x) === name);
  if (alone) {   // its section stands alone too, so the recipe finds it as the first one
    const own = cfg.views[0].sections.find((s) => s.body?.layout?.includes(w));
    own.body.layout = [w]; cfg.views[0].sections = [own]; w.x = 0; w.y = 0;
  }
  if (w.views) w.viewAccess.defaultViewId = w.views[0].viewId;
  if (w.views) w.views[0].typeConfig.title = w.views[0].name;
  edit(w, w.views && w.views[0], cfg);
});
const FLEET = ['nf_fleet', 'Fleet'], BOOK = ['nf_bookings', 'Bookings'], DELIV = ['nf_deliveries', 'Deliveries'], DOCS = ['nf_documents', 'Documents'];

/** Section n of the default card of a demo table. */
const cardSection = (t, table, n) => t.page.locator(`[data-section-id="sec_${t.tableNamed(table).id}_${n}"]`);
/** Where the setup window opens: {x, y, w, h}. */
const placeSetup = (t, rect, key = 'setupWin:pageWidget') => t.page.evaluate(([k, r]) => localStorage.setItem(k, JSON.stringify({ mode: 'float', ...r })), [key, rect]);
/** The setup window on `chapter`, on a page of the given size, at `rect`. */
async function setupAt(t, [pg, name], chapter, { size = [1440, 900], rect = { x: 720, y: 70, w: 690, h: 800 }, fit = false } = {}) {
  await t.size(...size);
  await placeSetup(t, rect);
  const id = idOf(t, pg, name);
  const { loc } = await t.show((w) => w.id === id, 'design');
  await t.widgetMenu(loc);
  await t.page.getByText('Settings', { exact: true }).last().click({ timeout: 4000 });
  return t.chapter(chapter, { fit });
}
const showColumns = (v, fields) => { v.typeConfig.colOrder = fields.map((f) => f.id); v.typeConfig.columns = Object.fromEntries(fields.map((f) => [f.id, { visible: true }])); };

/** Columns of a setup window beside the widget it belongs to. */
const HEADER = { visible: true, title: '', frameStyle: 'none', bgColor: 'none', buttons: [], print: true, pdf: { enabled: false } };
const section = (id, header, layout) => ({ id, header: { ...HEADER, ...header }, body: { kind: 'composer', layout } });
/** A data widget with one table view. */
const tableWidget = (t, id, table, name, fields, filter = all(), at = {}, extra = {}) => {
  const v = { viewId: 'v_' + id, name, type: 'table', userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: { recordLayoutId: 'rl_default', allowEnlarge: true, ...extra } };
  showColumns(v, fields);
  return { id, type: 'data', x: 0, y: 0, w: 24, h: 12, ...at, config: {}, _v: 2, shared: { databaseId: 'baserow', tableId: t.tableNamed(table).id, developerFilter: filter, permissions: {} },
    views: [v], viewAccess: { enabledTypes: ['table'], defaultViewId: v.viewId, allowUserSwitch: false } };
};
/** Open a page in the Designer (or Live) and wait for its widgets. */
async function openPage(t, id, mode = 'design') {
  await t.mode(mode);
  await t.go('/' + id);
  await t.page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
  await t.settle();
}
/** Setup window of the section whose header shows `title`. */
async function sectionSetup(t, pg, title, chapter, { size = [1440, 900], rect = { x: 740, y: 100, w: 680, h: 700 }, fit = false } = {}) {
  await t.size(...size);
  await placeSetup(t, rect);
  await openPage(t, pg);
  await t.page.locator('main, body').last().getByText(title, { exact: true }).last().click();
  return t.chapter(chapter, { fit });
}
const overdue = (f) => all(cond(f.To, 'date_is_before', 'today'), cond(f.Status, 'equal', 'Out'));

/** Page Fleet with the tabs Available, Rented, In service. */
async function fleetTabs(t) {
  const f = await fieldsOf(t, 'Equipment');
  const cols = ['Inventory number', 'Name', 'Category', 'Daily rate', 'Yard', 'State'].map((k) => f[k]);
  await editPage(t, FLEET[0], (cfg) => {
    const [v0] = cfg.views;
    cfg.views = ['Available', 'Rented', 'In service'].map((label, i) => ({ ...v0, id: i ? 'v_tab' + i : v0.id, label, labelIcon: ['Check', 'Truck', 'Wrench'][i], allowCopyLink: true,
      pdf: i === 1 ? { enabled: true, orientation: 'landscape', colors: true, title: '', filename: 'Rented machines' } : { enabled: false },
      sections: [section('sec_t' + i, { visible: false }, [tableWidget(t, 'w_t' + i, 'Equipment', label, cols, all(cond(f.State, 'equal', label)), { h: 24 })])] }));
  });
}
async function publishWindow(t, title = true) {
  const at = (d, h) => new Date(Date.parse(day(0, 'T10:00:00+02:00')) - d * 864e5 - h * 36e5);
  const ver = (id, when, title, comment, changes) => ({ version_id: id, created_ms: when.getTime(), timestamp: when.toISOString(), title, comment, author_email: 'emma.clarke@northfield.example', author_name: 'Emma Clarke',
    subdirs: [], changes: { pages: [], sidebar: false, layouts: [], forms: [], cards: [], ...changes } });
  const inv = t.tableNamed('Invoices').id;
  await t.fake(/\/api\/interface\/status/, { namespaced: true, draft_dirty: true, table_names: { [inv]: 'Invoices' }, sourceless: [],
    changes: { pages: ['Deliveries', 'Bookings'], sidebar: true, layouts: [], forms: [], cards: [] },
    details: [{ kind: 'page', id: 'nf_deliveries', label: 'Deliveries', status: 'added', lines: [], used_on: [] },
      { kind: 'page', id: 'nf_bookings', label: 'Bookings', status: 'changed', lines: ['Added widget: "Overdue" (stat)', 'Changed widget "Bookings" (table): settings'], used_on: [] },
      { kind: 'nav', id: 'sidebar', label: null, status: 'changed', lines: ['Added page: "Deliveries"'], used_on: [] }] });
  await t.fake(/\/api\/interface\/versions$/, { namespaced: true, table_names: { [inv]: 'Invoices' }, versions: [
    ver('v3', at(1, 2), 'Invoices by month', 'New pivot on the page Invoices', { pages: ['Invoices'] }),
    ver('v2', at(6, 1), 'Service calendar', '', { pages: ['Service', 'Parts'], sidebar: true }),
    ver('v1', at(20, 3), 'First version', '', { initial: true, no_predecessor: false })] });
  await openPage(t, 'nf_dashboard');
  await t.page.getByRole('button', { name: 'Publish', exact: true }).first().click();
  await t.page.waitForTimeout(1500);
  if (title) await t.page.getByPlaceholder('What changed in this publish?').fill('New page Deliveries');
  return box(t, 'Publish interface');
}
async function sidebarSetup(t) {
  await openPage(t, 'nf_dashboard');
  await t.page.getByTitle('Edit sidebar').first().click();
  const dlg = box(t, 'Sidebar Setup');
  await dlg.waitFor({ timeout: 8000 });
  await t.page.waitForTimeout(1500);
  return dlg;
}
async function openTemplates(t) {
  await openPage(t, 'nf_dashboard');
  await t.page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-template-gallery')));
  await t.page.locator('[data-gallery-grid]').waitFor({ timeout: 15000 });
  return t.page.locator('[data-template-gallery] > div');
}

/** Layout or form designer of a table; the setup window of its widgets gets the given place. */
async function designCard(t, table, kind, id, rect = { x: 20, y: 70, w: 540, h: 640 }, edit = () => {}) {
  await t.fake(new RegExp(`/api/record-${kind}/${t.tableNamed(table).id}(\\?|$)`), (d) => {
    const it = d[kind].find((x) => (x.layoutId || x.formId) === id);
    it.formW = Math.max(640, 1400 - rect.w - rect.x);   // the drawer starts where the setup window ends
    edit(it);
    return d;
  });
  await placeSetup(t, rect, 'setupWin:recordDesigner');
  await openPage(t, 'nf_bookings');
  await t.page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: d })),
    { tableId: t.tableNamed(table).id, tableName: table, initialKind: kind, initialDesignId: id });
  await t.page.getByText(/^Design layout/).waitFor({ timeout: 15000 });
  await t.settle();
}
const rowsOf = async (t, table) => {
  const d = await t.get('/api/baserow/tables/' + t.tableNamed(table).id + '/data?limit=50');
  return d.rows || d.list || d.results || d.data || d;
};
const pdfOf = (code) => ({ enabled: true, header: true, orientation: 'auto', colors: true, title: '', filename: '{view} {today}', visibleTo: [], ownerOnly: false,
  labels: code ? { enabled: true, codeFieldId: code.id, codeFieldLabel: code.title, kind: 'qr', cols: 3, wMm: 70, hMm: 37, showText: true } : undefined });

/** Press where `loc` stands: the design frame lies above it, so a plain click would wait for it. */
async function press(t, loc) {
  await loc.scrollIntoViewIfNeeded();
  const b = await loc.boundingBox();
  await t.page.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
}
/** The open dialog or menu that holds `text`. */
const box = (t, text) => t.page.locator('.shadow-modal, .shadow-menu, [style*="shadow-menu"]').filter({ hasText: text }).last();

module.exports = {
  'setup-common-controls.png': async (t) => {
    await editWidget(t, ...FLEET, () => {});
    const win = await setupAt(t, FLEET, 'visibility', { rect: { x: 600, y: 90, w: 640, h: 560 } });
    await win.getByRole('button', { name: /All roles/ }).click();
    await t.page.getByText('Driver', { exact: true }).last().click();
    return win;
  },
  'setup-ai-extract.png': async (t) => {
    const f = await fieldsOf(t, 'Documents');
    await editWidget(t, ...DOCS, (w, v) => {
      v.typeConfig.aiExtract = { sourceKind: 'attachment', sourceFieldId: f.Files.id, model: 'sonnet', auto: false, contextFieldIds: [],
        mapping: [{ label: 'The title on the first page, without the company name', fieldId: f.Document.id },
          { label: 'The version or revision, for example 2.1', fieldId: f.Version.id },
          { label: 'The date of issue, not the date of printing', fieldId: f.Date.id }] };
    });
    return setupAt(t, DOCS, 'ai_extract', { size: [1440, 1500], fit: true });
  },
  'setup-filters.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editWidget(t, ...BOOK, (w) => {
      w.shared.developerFilter = all(cond(f.Status, 'single_select_is_none_of', 'Returned,Cancelled'), cond(f.From, 'date_is_within', 'this_month'),
        { id: uid('g'), type: 'group', ...any(cond(f.Transport, 'equal', 'Delivery'), cond(f.Days, 'higher_than', '7')) });
    });
    return setupAt(t, BOOK, 'filters', { rect: { x: 500, y: 70, w: 860, h: 520 } });
  },
  'setup-grouping.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    await editWidget(t, ...FLEET, (w, v) => {
      v.group = [{ fieldId: f.Category.id, fieldName: 'Category', desc: false }, { fieldId: f.State.id, fieldName: 'State', desc: false }];
      v.typeConfig.groupChips = [{ id: 'ch1', fieldId: '', agg: 'count_records' }, { id: 'ch2', fieldId: f['Daily rate'].id, agg: 'sum' }];
      showColumns(v, [f['Inventory number'], f.Name, f['Daily rate'], f.Yard]);
    });
    await setupAt(t, FLEET, 'grouping', { rect: { x: 800, y: 80, w: 620, h: 640 } });
    return null;
  },
  'setup-columns.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    await editWidget(t, ...FLEET, (w, v) => showColumns(v, ['Inventory number', 'Name', 'Category', 'Daily rate', 'Yard', 'State'].map((k) => f[k])));
    return setupAt(t, FLEET, 'columns', { size: [1440, 1500], fit: true });
  },
  'setup-colors.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editWidget(t, ...BOOK, (w, v) => {
      v.group = [];
      v.sort = [{ id: f.To.id, desc: true }];
      w.shared.developerFilter = all(cond(f.To, 'date_is_before', 'today'));
      v.typeConfig.colorRules = { background: [], leftBorder: [
        { id: 'r1', color: '#ef4444', conditions: all(cond(f.To, 'date_is_before', 'today'), cond(f.Status, 'equal', 'Out')) },
        { id: 'r2', color: '#22c55e', conditions: all(cond(f.Status, 'equal', 'Returned')) }] };
      showColumns(v, ['Number', 'Customer', 'To', 'Status'].map((k) => f[k]));
      v.typeConfig.colWidths = { [f.Number.id]: 120, [f.Customer.id]: 150, [f.To.id]: 95, [f.Status.id]: 110 };
    });
    const win = await setupAt(t, BOOK, 'colors', { rect: { x: 790, y: 80, w: 640, h: 800 } });
    await win.locator('button:has(svg.lucide-chevron-right)').first().click();
    await win.getByTitle('Pick colour').nth(1).click();
    return null;
  },
  'setup-user-filters.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editWidget(t, ...BOOK, (w, v) => {
      v.group = [];
      Object.assign(v.typeConfig, {
        userTabsEnabled: true, userDropdownsEnabled: true, allTab: { id: 'all', label: 'All', icon: null }, defaultTabId: 'all',
        userTabs: [
          { id: 'ut1', label: 'Active', icon: null, filters: all(cond(f.Status, 'single_select_is_any_of', 'Reserved,Out')) },
          { id: 'ut2', label: 'Overdue', icon: null, filters: all(cond(f.To, 'date_is_before', 'today'), cond(f.Status, 'equal', 'Out')) }],
        userDropdowns: [{ id: 'ud1', label: 'Customer', fieldId: f.Customer.id, fieldUidt: f.Customer.uidt, defaultCondition: 'link_row_has', linkRowTableId: Number(t.tableNamed('Customers').id) },
          { id: 'ud2', label: 'Status', fieldId: f.Status.id, fieldUidt: f.Status.uidt, defaultCondition: 'single_select_is_any_of' }] });
      showColumns(v, ['Number', 'Customer', 'From', 'To', 'Status'].map((k) => f[k]));
    });
    await setupAt(t, BOOK, 'user_filters', { rect: { x: 780, y: 80, w: 640, h: 800 } });
    return null;
  },
  'setup-interactions.png': async (t) => {
    await editWidget(t, ...BOOK, (w, v) => Object.assign(v.typeConfig, { allowUserSearch: true, allowUserSort: true, userFilterButton: true, allowAddRow: true, allowCreateRecord: true, allowDelete: true,
      allowDeletePerms: { visibleTo: [OFFICE, 'role2', MECHANIC, 'role5'] } }));
    const win = await setupAt(t, BOOK, 'interactions', { size: [1440, 1500], fit: true });
    await win.getByText(/^All except/).click();
    return win;
  },
  'setup-column-settings.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    // what Edit field stores: the bar is full at 1000
    await t.fake(new RegExp(`/api/baserow/tables/${t.tableNamed('Equipment').id}/fields`), (d) => { Object.assign(d.fields.find((x) => x.id === f['Daily rate'].id), { progressMax: 1000 }); return d; });
    await editWidget(t, ...FLEET, (w, v) => {
      showColumns(v, ['Inventory number', 'Name', 'Category', 'Daily rate', 'Yard', 'State'].map((k) => f[k]));
      v.typeConfig.fieldFormats = { [f['Daily rate'].id]: { progressMode: 'barValue' } };
      v.group = [];
    });
    await openPage(t, FLEET[0]);
    const head = t.page.locator('[data-widget-id]').first().getByText('Daily rate', { exact: true }).first();
    await head.hover();
    await head.click({ button: 'right' });
    return null;
  },
  'setup-badges.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editPage(t, BOOK[0], (cfg) => {
      const sec = cfg.views[0].sections[0];
      Object.assign(sec.header, { visible: true, title: 'Bookings', badges: [{ id: 'bd1', label: 'Overdue', icon: 'AlertTriangle', fieldId: null,
        stat: { tableId: t.tableNamed('Bookings').id, aggregation: 'count_records', field: '', filters: overdue(f),
          colorRules: [{ id: 'cr1', operator: '>', value: '0', color: '#ef4444', applyBg: true }] } }] });
    });
    const win = await sectionSetup(t, BOOK[0], 'Bookings', 'badges', { size: [1440, 1340], rect: { x: 740, y: 150, w: 680, h: 1170 } });
    await win.locator('button:has(svg.lucide-chevron-right)').first().click();
    await t.page.waitForTimeout(1500);
    return null;
  },
  'setup-button-bar.png': async (t) => {
    const act = { kind: 'url', url: 'https://northfield.example' };
    await editPage(t, BOOK[0], (cfg) => Object.assign(cfg.views[0].sections[0].header, { visible: true, title: 'Bookings',
      dropdowns: [{ id: 'dd_docs', label: 'Documents', icon: 'FileText', groups: [{ name: 'Contracts' }, { name: 'Invoices' }] }], barOrder: ['b:b1', 'd:dd_docs'],
      buttons: [{ buttonId: 'b1', label: 'New booking', icon: 'Plus', color: 'orange', visibility: 'visible', action: { kind: 'form', tableId: t.tableNamed('Bookings').id, formId: 'fm_new_booking' } },
        ...[['b2', 'Rental contract', 'FileSignature', 'Contracts'], ['b3', 'Terms of rental', 'ScrollText', 'Contracts'], ['b4', 'Invoice', 'Receipt', 'Invoices'], ['b5', 'Payment reminder', 'BellRing', 'Invoices']]
          .map(([buttonId, label, icon, group]) => ({ buttonId, label, icon, group, color: 'gray', visibility: 'dropdown', dropdown: 'dd_docs', action: act }))] }));
    await sectionSetup(t, BOOK[0], 'Bookings', 'buttons', { rect: { x: 400, y: 180, w: 700, h: 680 } });
    const bar = t.page.getByRole('button', { name: 'Documents' }).first();
    await bar.evaluate((el) => el.click());   // a real press outside the window closes it
    return null;
  },
  'setup-undo-history.png': async (t) => {
    await openPage(t, 'nf_invoices');
    const at = (name) => t.page.locator(`[data-widget-id="${idOf(t, 'nf_invoices', name)}"]`);
    const menu = async (name, item) => {
      await t.widgetMenu(at(name));
      await t.page.getByText(item, { exact: true }).last().click();
      await t.page.waitForTimeout(1000);
    };
    await menu('Invoices by status', 'Duplicate');
    await t.widgetMenu(at('Invoices per month'));
    const del = t.page.getByText('Delete', { exact: true }).last();
    await del.evaluate(async (el) => { el.click(); await new Promise((r) => setTimeout(r, 300)); el.click(); });   // armed for 3 s only
    await t.page.waitForTimeout(1000);
    await menu('Invoices by status', 'Settings');
    const win = await t.chapter('display', { fit: false });
    await win.getByText('Border', { exact: true }).click();
    await t.page.waitForTimeout(1500);
    await t.chapter('view_display', { fit: false });
    await win.getByText('Include empty records', { exact: true }).locator('xpath=..').locator('button').last().click();
    await t.page.waitForTimeout(1500);
    await t.page.keyboard.press('Escape');
    await t.page.getByTitle(/history/i).first().click();
    return { loc: box(t, 'Current state'), pad: 80 };
  },
  'setup-access.png': async (t) => {
    await t.size(1440, 900);
    await editPage(t, 'nf_invoices', (cfg) => { const w = widgetsOf(cfg).find((x) => nameOf(x) === 'Invoices'); w.views[0].typeConfig.title = 'Invoices'; w.shared.permissions = { visibleTo: [OFFICE] }; });
    const win = await setupAt(t, ['nf_invoices', 'Invoices'], 'visibility', { rect: { x: 600, y: 90, w: 640, h: 560 } });
    await win.locator('[data-wcp-chapter] button').first().click();
    return win;
  },
  'setup-visible-when.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editPage(t, BOOK[0], (cfg) => Object.assign(cfg.views[0].sections[0].header, { visible: true, title: 'Overdue',
      visibleWhen: { source: 'stat', stat: { tableId: t.tableNamed('Bookings').id, aggregation: 'count_records', field: '', filters: overdue(f) }, rule: { operator: 'higher_than', value: 0 } } }));
    const win = await sectionSetup(t, BOOK[0], 'Overdue', null, { size: [1440, 1500], rect: { x: 600, y: 70, w: 820, h: 620 } });
    await win.getByRole('button', { name: 'Visible', exact: true }).first().click();   // the last one is the eye of the title
    await t.page.waitForTimeout(800);
    await t.fit(win, t.page.locator('[data-wcp-chapter]').first());
    return win;
  },
  'setup-section-title.png': async (t) => {
    await editPage(t, BOOK[0], (cfg) => Object.assign(cfg.views[0].sections[0].header, { visible: true, title: 'Overdue', titleIcon: 'AlertTriangle', description: 'Bookings that should be back by now', frameStyle: 'card' }));
    return sectionSetup(t, BOOK[0], 'Overdue', 'display', { size: [1440, 1500], fit: true });
  },
  'setup-title-frame.png': async (t) => {
    await editPage(t, 'nf_dashboard', (cfg) => Object.assign(widgetsOf(cfg).find((x) => nameOf(x) === 'Out on hire').config, { titleIcon: 'Truck', frameStyle: 'card', bgColor: 'blue' }));
    return setupAt(t, ['nf_dashboard', 'Out on hire'], 'display', { size: [1440, 1500], fit: true });
  },
  'setup-display-table.png': async (t) => {
    await editWidget(t, ...FLEET, (w, v) => { Object.assign(v.typeConfig, { autoHeight: false, rowHeight: 2, frozenCols: 1 }); });
    return setupAt(t, FLEET, 'view_display', { size: [1440, 1500], fit: true });
  },
  'setup-chapters.png': async (t) => {
    await editWidget(t, ...BOOK, () => {});
    return setupAt(t, BOOK, 'views', { size: [1440, 1500], fit: true });
  },
  // T2390: the window docked to the right edge; the page beside it gets narrower
  'setup-docked-right.png': async (t) => {
    await editWidget(t, ...BOOK, () => {});
    await setupAt(t, BOOK, 'views', { rect: { x: 720, y: 70, w: 690, h: 800, dockW: 560 } });
    await t.page.getByTitle('Dock right').first().click();
    await t.page.waitForTimeout(800);
    return null;
  },
  'setup-views-tab.png': async (t) => {
    await editWidget(t, ...BOOK, () => {});
    const win = await setupAt(t, BOOK, 'views', { rect: { x: 600, y: 90, w: 640, h: 560 } });
    await win.getByTitle('View options').last().click();
    return win;
  },
  'setup-widget-menu.png': async (t) => {
    await openPage(t, 'nf_dashboard');
    const w = t.page.locator(`[data-widget-id="${idOf(t, 'nf_dashboard', 'Out on hire')}"]`);
    await t.widgetMenu(w);
    await t.page.getByText('Copy formatting', { exact: true }).click();
    await t.page.waitForTimeout(3500);
    await t.widgetMenu(w);
    return { loc: box(t, 'Paste formatting'), pad: 110 };
  },
  'setup-multi-select.png': async (t) => {
    await openPage(t, 'nf_dashboard');
    for (const i of [0, 1, 2]) await t.page.locator('[data-widget-id]').nth(i).click({ modifiers: ['Control'] });
    return null;
  },
  // ---- sections, tabs, page settings, menu --------------------------------------------
  'setup-sections-overview.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    const cols = ['Number', 'Customer', 'Equipment', 'From', 'To', 'Status'].map((k) => f[k]);
    await editPage(t, BOOK[0], (cfg) => { cfg.views[0].sections = [
      section('sec_a', { title: 'Today', titleIcon: 'Sun' }, [tableWidget(t, 'w_a', 'Bookings', 'Today', cols, all(cond(f.From, 'date_is', 'today')), { h: 12 })]),
      section('sec_b', { title: 'This week', titleIcon: 'CalendarDays' }, [tableWidget(t, 'w_b', 'Bookings', 'This week', cols, all(cond(f.From, 'date_is_within', 'this_week')), { h: 14 })]),
      section('sec_c', { title: 'Overdue', titleIcon: 'AlertTriangle', defaultCollapsed: true }, [tableWidget(t, 'w_c', 'Bookings', 'Overdue', cols, overdue(f))])]; });
    await t.size(1440, 980);
    await openPage(t, BOOK[0], 'live');
    return null;
  },
  'setup-section-user-filters.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    await editPage(t, FLEET[0], (cfg) => Object.assign(cfg.views[0].sections[0].header, { visible: true, title: 'Fleet', filterTableId: t.tableNamed('Equipment').id,
      userTabsEnabled: true, userDropdownsEnabled: true, allTab: { id: 'all', label: 'All', icon: null }, defaultTabId: 'all',
      userTabs: [{ id: 'ut1', label: 'Available', icon: null, filters: all(cond(f.State, 'equal', 'Available')) }, { id: 'ut2', label: 'Rented', icon: null, filters: all(cond(f.State, 'equal', 'Rented')) }],
      userDropdowns: [{ id: 'ud1', label: 'Yard', fieldId: f.Yard.id, fieldUidt: f.Yard.uidt, defaultCondition: 'single_select_is_any_of' }] }));
    await sectionSetup(t, FLEET[0], 'Fleet', 'user_filters', { rect: { x: 740, y: 190, w: 680, h: 690 } });
    return null;
  },
  'setup-page-tabs.png': async (t) => {
    await fleetTabs(t);
    await openPage(t, FLEET[0]);
    await t.page.getByTitle('Right-click for view options').nth(1).click({ button: 'right' });
    return null;
  },
  'setup-page-tab-settings.png': async (t) => {
    await fleetTabs(t);
    await openPage(t, FLEET[0]);
    await placeSetup(t, { x: 740, y: 110, w: 680, h: 760 });
    await t.page.getByTitle('Right-click for view options').nth(1).click({ button: 'right' });
    await t.page.getByText('Settings', { exact: true }).last().click();
    return t.chapter('display', { fit: false });
  },
  'setup-page-settings-kiosk.png': async (t) => {
    await editPage(t, 'nf_attach', (cfg) => { cfg.kiosk = { enabled: true, intervalS: 120, keepAwake: true }; });
    await openPage(t, 'nf_attach');
    await placeSetup(t, { x: 920, y: 100, w: 480, h: 480 }, 'setupWin:pageSettings');
    await t.page.getByTitle('Page settings').first().click();
    return null;
  },
  'setup-sidebar.png': async (t) => {
    await t.size(1440, 1300);
    const dlg = await sidebarSetup(t);
    await dlg.locator('button:has(svg.lucide-chevron-right)').nth(1).click();
    return dlg;
  },
  'setup-appearance.png': async (t) => {
    await t.size(1440, 640);
    return sidebarSetup(t);
  },
  'setup-sidebar-menu.png': async (t) => {
    await openPage(t, 'nf_service');
    await t.page.locator('nav, aside').first().getByText('Service', { exact: true }).click({ button: 'right' });
    await t.page.getByText('Move to section', { exact: true }).last().click();
    return { loc: box(t, 'Move to section'), pad: 130 };
  },
  'daily-phone-thumb-bar.png': async (t) => {
    const pins = ['nf_dashboard', 'nf_bookings', 'nf_fleet', 'nf_deliveries'];
    await t.fake(/\/api\/config\/menu/, (m) => { for (const s of m.menu) for (const x of s.subsections) x.thumbBar = pins.includes(x.id); return m; });
    await t.size(390, 844);
    await openPage(t, 'nf_deliveries', 'live');
    return null;
  },
  'daily-theme-picker.png': async (t) => {
    await openPage(t, 'nf_dashboard', 'live');
    await t.page.getByTitle(/Appearance/).first().click();
    return { loc: box(t, 'High contrast'), pad: 90 };
  },
  'setup-display-parameters.png': async (t) => {
    const me = await t.get('/api/auth/me');
    await t.fake(/\/api\/auth\/me$/, { ...me, developer: true, is_dev_tenant: true });
    await openPage(t, 'nf_dashboard');
    await t.page.getByTitle('Display parameters').first().click();
    return null;
  },
  // ---- publishing ---------------------------------------------------------------------
  'setup-publish-window.png': async (t) => publishWindow(t),
  'setup-version-restore.png': async (t) => {
    await publishWindow(t, false);
    await t.page.getByRole('button', { name: 'Restore' }).first().click();
    return box(t, 'Publish interface');
  },
  'setup-view-as.png': async (t) => {
    await openPage(t, 'nf_dashboard');
    await t.page.getByText('View-As', { exact: true }).first().click();
    await t.page.getByText('Mechanic', { exact: true }).last().click();
    return { loc: box(t, 'Apply preview'), pad: 90 };
  },
  // ---- templates, start screen, settings ----------------------------------------------
  'setup-templates.png': async (t) => {
    await t.size(1440, 560);
    const win = await openTemplates(t);
    await t.page.locator('[data-gallery-kind="app"]').click();
    return win;
  },
  'setup-template-detail.png': async (t) => {
    const win = await openTemplates(t);
    await win.locator('[data-template-card^="app:"]', { hasText: 'Warehouse and trade' }).first().click();
    await t.page.waitForTimeout(4000);
    return win;
  },
  'setup-template-mapping.png': async (t) => {
    const win = await openTemplates(t);
    await win.locator('[data-template-card^="page:"]', { hasText: 'Service tickets' }).first().click();
    await t.page.waitForTimeout(2500);
    const tables = win.locator('[data-map-table]');
    const damage = (sel) => sel.evaluate((el) => [...el.options].find((o) => /^Service orders/.test(o.text)).value);
    for (let i = 0; i < await tables.count(); i++) await tables.nth(i).selectOption(await damage(tables.nth(i)));
    await t.page.waitForTimeout(1500);
    const fields = win.locator('[data-map-field]');
    for (let i = 0; i < await fields.count() - 1; i++) await fields.nth(i).selectOption({ label: ['Status', 'Planned date'][i] });
    return win;
  },
  'setup-sample-data.png': async (t) => {
    await t.fake(/\/api\/templates\/gallery/, (g) => ({ ...g, sampleData: [{ applyId: 'ap_1', templateId: 'x', label: 'Equipment rental', rows: 64 }] }));
    await t.size(1440, 600);
    return openTemplates(t);
  },
  'setup-start-screen.png': async (t) => {
    await t.fake(/\/api\/config\/menu/, (m) => ({ ...m, menu: m.menu.filter((s) => s.system) }));
    await t.fake(/\/api\/sidebar\/config\?/, (d) => ({ ...d, full: { ...d.full, sections: [] } }));
    await t.size(1440, 760);
    await t.fake(/\/api\/provision\/users$/, (d) => ({ ...d, users: (d.users || []).slice(0, 1) }));
    await t.mode('design');
    await t.go('/');
    await t.page.locator('[data-start-screen]').waitFor({ timeout: 15000 });
    return null;
  },
  'admin-settings-window.png': async (t) => {
    await openPage(t, 'nf_dashboard', 'live');
    await t.page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-settings', { detail: { tab: 'account' } })));
    await t.page.waitForTimeout(1500);
    return box(t, 'Account');
  },
  'admin-settings-about.png': async (t) => {
    await openPage(t, 'nf_dashboard', 'live');
    await t.page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-settings', { detail: { tab: 'about' } })));
    await t.page.waitForTimeout(1500);
    return box(t, 'Account');
  },
  // ---- record layouts, forms, buttons on a card ----------------------------------------
  'setup-record-layout-designer.png': async (t) => {
    await designCard(t, 'Bookings', 'layouts', 'rl_default');
    await press(t, cardSection(t, 'Bookings', 2).last().getByText('Customer', { exact: true }).first());
    return null;
  },
  'setup-buttons.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await t.size(1600, 1160);
    await designCard(t, 'Bookings', 'layouts', 'rl_default', { x: 20, y: 70, w: 720, h: 1060 }, (lay) => {
      const b = lay.sections[0].body.widgets.w_buttons.config.buttons.find((x) => x.label === 'Take back');
      Object.assign(b, { icon: 'PackageCheck', color: 'green', visibility: 'visible' });
      b.action.values = { [f.Status.id]: 'Returned', [f.To.id]: { mode: 'dynamic', src: 'today' } };
    });
    await press(t, t.page.getByText('Take back', { exact: true }).last());
    await t.page.waitForTimeout(800);
    await t.page.locator('button:has(svg.lucide-chevron-right)').nth(3).click();
    await t.page.waitForTimeout(2500);
    return null;
  },
  'setup-visible-when-record.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await designCard(t, 'Bookings', 'layouts', 'rl_default', { x: 20, y: 70, w: 760, h: 520 }, (lay) => {
      lay.sections.find((x) => x.id === `sec_${t.tableNamed('Bookings').id}_3`).header.visibleWhen = all(cond(f.Status, 'equal', 'Returned'));
    });
    await press(t, cardSection(t, 'Bookings', 3).last().getByText('Billing', { exact: true }).first());
    await t.page.waitForTimeout(800);
    await t.page.getByRole('button', { name: 'Visible', exact: true }).first().click();
    return null;
  },
  'setup-record-layouts-list.png': async (t) => {
    const tid = t.tableNamed('Bookings').id;
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Bookings').id}(\\?|$)`), (d) => {
      const [l] = d.layouts;
      d.layouts = [l, { ...l, layoutId: 'rl_office', name: 'Office card', default: false }, { ...l, layoutId: 'rl_driver', name: 'Driver card', default: false }];
      return { ...d, clickLayoutId: 'rl_office' };
    });
    const at = (page_id, section, subsection, kinds) => ({ source: 'page', page_id, section, subsection, label: subsection, in_menu: true, kinds, locations: [subsection], widget_tables: [Number(tid)] });
    await t.fake(/\/assets\/usages/, { assets: {
      rl_default: { kind: 'layout', name: 'Default', count: 0, usages: [], shared_id: { id: 'rl_default', tables: t.tables.map((x) => x.id) } },
      rl_office: { kind: 'layout', name: 'Office card', count: 2, usages: [at('nf_board', 'Rental', 'Booking board', ['Record layout']), at('nf_bookings', 'Rental', 'Bookings', ['Record layout'])] },
      rl_driver: { kind: 'layout', name: 'Driver card', count: 0, usages: [] } } });
    await openPage(t, 'nf_bookings');
    await t.page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: d })), { tableId: tid, tableName: 'Bookings', initialKind: 'layouts' });
    await t.page.waitForTimeout(1500);
    return box(t, 'Add layout');
  },
  'card-toolbar.png': async (t) => {
    await t.fake(new RegExp(`/api/record-layouts/${t.tableNamed('Bookings').id}(\\?|$)`), (d) => {
      d.layouts[0].toolbarConfig = { pdf: pdfOf(null) };
      return d;
    });
    // the customer card shows its bookings beside their card; a table of them opens the booking in its own window
    const f = await fieldsOf(t, 'Bookings');
    const customers = t.tableNamed('Customers').id;
    await t.fake(new RegExp(`/api/record-layouts/${customers}(\\?|$)`), (d) => {
      const c = d.layouts[0].sections.map((x) => x.body.widgets?.w_bk).find(Boolean).config;
      const view = c.envelope.views[0];
      const shown = ['Number', 'Equipment', 'From', 'To', 'Status'].map((n) => f[n].id);
      c.defaultViewType = view.type = 'table';
      c.envelope.viewAccess.enabledTypes = ['table'];
      view.typeConfig = { allowEnlarge: true, recordLayoutId: 'rl_default', colOrder: shown, columns: Object.fromEntries(shown.map((id) => [id, { visible: true }])) };
      return d;
    });
    const row = ((await t.get(`/api/baserow/tables/${customers}/data?limit=100`)).list).find((r) => r.Name === 'Oakfield Groundworks');
    await t.size(1440, 900);
    await openPage(t, `nf_customers/r/${customers}/${row.id ?? row.Id}/rl_default`, 'live');
    const cell = t.page.locator('[data-widget-id="w_bk"]').last().locator('td', { hasText: /^BK-/ }).nth(2);
    await cell.scrollIntoViewIfNeeded();
    await cell.hover();
    await cell.locator('xpath=ancestor::tr[1]').getByTitle('Open record').click();
    await t.page.waitForTimeout(2500);
    await t.size(1440, 620);
    await t.page.waitForTimeout(800);
    return null;
  },
  'setup-form-designer.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await t.size(1600, 900);
    await designCard(t, 'Bookings', 'forms', 'fm_new_booking', { x: 20, y: 110, w: 450, h: 600 }, (fm) => {
      Object.assign(fm, { formW: 640, submitLabel: 'Create', upsertKeyFieldId: f.Number.id });
      Object.assign(fm.sections[1].body.widgets['w_' + f.From.id].config, { defaultMode: 'dynamic', dynamicSource: 'today', required: true });
    });
    await press(t, cardSection(t, 'Bookings', 1).last().getByText(/^From/).first());
    await t.page.waitForTimeout(800);
    await t.page.getByRole('button', { name: 'Data Source', exact: true }).first().click();
    return null;
  },
  'setup-public-link.png': async (t) => {
    const at = (d) => new Date(Date.parse(day(0, 'T10:00:00+02:00')) + d * 864e5).toISOString();
    const link = (o) => ({ rowId: null, formId: 'fm_new_booking', editableFields: [], contextFields: [], singleUse: false, requireLogin: false, allowUpsert: false, maxPerDay: 200, createdBy: 'Emma Clarke', url: 'https://demo-rental.example.com/f/Yk3vQ8rT1mZx7LpW', ...o });
    await t.fake(/\/api\/public-links\?/, { links: [link({ id: 'pl1', label: 'Website, rental request', expiresAt: at(24), createdAt: at(-6), useCount: 4, maxUses: 20, state: 'active' }),
      link({ id: 'pl2', label: 'Trade fair', expiresAt: at(-30), createdAt: at(-60), useCount: 11, maxUses: null, state: 'expired' })] });
    await openPage(t, 'nf_bookings');
    await t.page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: d })), { tableId: t.tableNamed('Bookings').id, tableName: 'Bookings', initialKind: 'forms' });
    await t.page.waitForTimeout(1500);
    await t.page.getByTitle('Public link').first().click();
    await t.page.waitForTimeout(1000);
    await t.page.locator('input[maxlength="120"]').fill('Partner companies');
    return box(t, 'Max submissions');
  },
  'setup-manual-orders.png': async (t) => {
    const order = (orderId, name, n, dflt) => ({ orderId, name, default: dflt, fieldId: 'field_' + n, kind: 'field', linkFieldId: null });
    const id = t.tableNamed('Deliveries').id;
    await t.fake(new RegExp(`/api/manual-orders/${id}`), { _v: 1, tableId: Number(id), orders: [order('mo_1', 'Route plan', 990801, true), order('mo_2', 'Priority', 990802, false)] });
    await editWidget(t, ...DELIV, (w, v) => { v.typeConfig.manualOrderId = 'mo_1'; v.typeConfig.manualOrderFieldId = 'field_990801'; });
    await setupAt(t, DELIV, 'sort', { rect: { x: 740, y: 80, w: 680, h: 740 } });
    await t.page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:open-manual-orders', { detail: d })), { tableId: t.tableNamed('Deliveries').id, tableName: 'Deliveries' });
    return box(t, 'Add manual order');
  },
  // ---- what people see -------------------------------------------------------------------
  'setup-quick-actions.png': async (t) => {
    const f = await fieldsOf(t, 'Service orders');
    await editWidget(t, 'nf_service', 'Service orders', (w, v) => {
      v.type = 'list'; v.group = []; w.w = 12; w.viewAccess.enabledTypes = ['list'];
      w.shared.developerFilter = all(cond(f.Status, 'single_select_is_none_of', 'Done'));
      v.typeConfig = { title: v.name, slot1FieldId: f.Order.id, slot2Fields: [f.Equipment, f.Kind, f['Planned date'], f.Status].map((x) => ({ fieldId: x.id })), allowEnlarge: true, recordLayoutId: 'rl_default',
        cardActions: { buttons: true, left: { type: 'postpone', fieldId: f['Planned date'].id, label: 'Postpone', icon: 'CalendarClock' }, right: { type: 'set', fieldId: f.Status.id, value: 'Done', label: 'Done', icon: 'Check' } } };
    });
    await setupAt(t, ['nf_service', 'Service orders'], 'interactions', { size: [1440, 1000], rect: { x: 850, y: 80, w: 570, h: 890 } });
    // the engine parks the mouse before the picture; keyboard focus shows the same buttons
    await t.page.getByRole('button', { name: 'Postpone' }).first().focus();
    await t.page.waitForTimeout(600);
    return null;
  },
  'daily-ai-extract.png': async (t) => {
    const f = await fieldsOf(t, 'Documents');
    const v = { [f.Document.id]: 'Machine sheet EX-001, mini excavator 1.8 t', [f.Version.id]: '3.1', [f.Date.id]: day(-23) };
    await t.fake(/\/api\/ai\/fill-fields$/, { values: v, labels: v, provenance: 'ai', errors: {}, nulls: [], model: 'sonnet' });
    await openPage(t, DOCS[0], 'live');
    const row = (await rowsOf(t, 'Documents')).find((r) => /EX-001|manual/i.test(r.Document));
    await t.page.evaluate((d) => window.dispatchEvent(new CustomEvent('edablo:ai-extract', { detail: d })), { tableId: t.tableNamed('Documents').id, rowId: row.id ?? row.Id ?? row._id, kind: 'extract',
      requests: [{ fieldIds: Object.keys(v), source: { type: 'attachment', fieldId: f.Files.id } }] });
    await t.page.waitForTimeout(2500);
    return box(t, 'Apply');
  },
  'setup-print-pdf.png': async (t) => {
    await editWidget(t, ...FLEET, (w, v) => { v.typeConfig.pdf = pdfOf(null); });
    return setupAt(t, FLEET, 'interactions', { size: [1440, 1500], fit: true });
  },
  'daily-print-labels.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    await editWidget(t, ...FLEET, (w, v) => { v.typeConfig.pdf = pdfOf(f['Inventory number']); });
    await openPage(t, FLEET[0], 'live');
    await t.page.locator('[data-widget-id] button:has(svg.lucide-printer)').first().click();
    return null;
  },
  'setup-views-overview.png': async (t) => {
    await editWidget(t, ...BOOK, (w) => { w.viewAccess.allowUserSwitch = true; });
    await openPage(t, BOOK[0], 'live');
    await t.page.locator('[data-widget-id]').first().getByTitle('Switch view').click();
    return null;
  },
  'db-view-settings.png': async (t) => {
    await t.mode('design');
    await t.database('Equipment');
    await t.page.getByTitle('Row height').first().click();
    return null;
  },
  'daily-save-own-filter.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await editWidget(t, ...BOOK, (w, v) => { v.group = [];
      Object.assign(v.typeConfig, { userDropdownsEnabled: true, allowSavedFilters: true, userFilterButton: true,
        userDropdowns: [{ id: 'ud1', label: 'Customer', fieldId: f.Customer.id, fieldUidt: f.Customer.uidt, defaultCondition: 'link_row_has', linkRowTableId: Number(t.tableNamed('Customers').id) },
          { id: 'ud2', label: 'Status', fieldId: f.Status.id, fieldUidt: f.Status.uidt, defaultCondition: 'single_select_is_any_of' }] }); });
    await openPage(t, BOOK[0], 'live');
    await t.page.locator('[data-widget-id]').first().getByText('Customer', { exact: true }).first().click();
    const find = t.page.getByPlaceholder('Find an option...');
    await find.fill('Hillcrest');
    await find.locator('xpath=ancestor::*[contains(., "none of")][1]').getByText('Hillcrest Homes', { exact: true }).click();
    await t.page.waitForTimeout(1200);
    await t.page.keyboard.press('Escape');
    await t.page.getByTitle('Save these filters as mine').click();
    await t.page.keyboard.type('My bookings, Hillcrest');
    return null;
  },
};
