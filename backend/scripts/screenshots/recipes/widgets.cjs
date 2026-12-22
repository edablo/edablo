// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/** T2369 -- docs/manual/en/widgets, charts. How a recipe works: ../manual.cjs */
const { day, DAY } = require('../demo.cjs');

const titled = (title) => (w) => w.config?.title === title;

/** {name: field} of a demo table. */
const fieldsOf = async (t, table) => {
  const r = await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`);
  return Object.fromEntries((r.fields || r.list || r).map((f) => [f.title || f.name, f]));
};
const fk = (f) => (/^field_/.test(String(f.id)) ? f.id : 'field_' + f.id);
const cond = (f, operator, value) => ({ id: 'c' + fk(f), type: 'condition', field: fk(f), fieldUidt: f.uidt, operator, value, _fieldLabel: f.title });
const all = (...conditions) => ({ logicalOperator: 'and', conditions });

/** The stored setup of one widget, as it would be after a designer changed it. */
const configured = (t, key, change) => {
  const { pg, w } = t.widget(key);
  return t.fake(new RegExp(`/api/page-config/${pg.id}(\\?|$)`), (cfg) => {
    for (const s of cfg.views?.[0]?.sections || []) for (const x of s.body?.layout || []) if (x.id === w.id) change(x.config, x);
    return cfg;
  });
};
/** The setting named `label` in the open setup window. */
const setting = (t, label) => t.page.locator('[data-wcp-chapter] label', { hasText: new RegExp(`^${label.replace(/[()]/g, '\\$&')}$`) }).first().locator('xpath=..');
const choose = async (t, label, option) => {
  const box = setting(t, label);
  if (await box.locator('select').count()) await box.locator('select').first().selectOption({ label: option });
  else {
    await box.locator('[data-ss] button').first().click();
    await t.page.locator('button.edablo-menu-item', { hasText: option }).last().click();
  }
  await t.page.waitForTimeout(500);
};
/** Make the window wider, then as tall as its content. */
const wide = async (t, win, width) => {
  await t.page.mouse.move(5, 5);
  await win.evaluate((el, w) => { el.style.width = w + 'px'; el.style.maxWidth = 'none'; el.style.left = '120px'; }, width);
  await t.page.waitForTimeout(300);
  await t.fit(win, t.page.locator('[data-wcp-chapter]').first());
  return win;
};
const sectionSetup = async (t, change) => {
  if (change) await t.fake(/\/api\/page-config\/nf_reports(\?|$)/, (cfg) => { change(cfg.views[0].sections[0].header); return cfg; });
  await t.size(1440, 1200);
  await t.mode('design');
  await t.go('/nf_reports');
  await t.page.getByText('The year in money and in rented days').first().click({ timeout: 25000 });
  await t.page.locator('[data-wcp-chapter]').first().waitFor();
};

module.exports = {
  'setup-activity-data.png': async (t) => {
    const win = await t.setup('widget:activity', 'data');
    await win.getByPlaceholder(/login/).fill('emma.clarke');
    return win;
  },
  'setup-activity-interactions.png': async (t) => t.setup('widget:activity', 'interactions'),

  'setup-alerts-rule.png': async (t) => {
    await configured(t, 'widget:alerts', (c) => {
      c.rules = c.rules.filter((r) => r.label === 'Overdue returns');
      Object.assign(c.rules[0].filters.conditions[0], { operator: 'date_is_before', value: 'today' });
      c.rules[0].quietLabel = 'All machines are back';
    });
    return wide(t, await t.setup('widget:alerts', 'data'), 660);
  },
  'setup-alerts-display.png': async (t) => t.setup('widget:alerts', 'view_display'),

  'setup-calculator-inputs.png': async (t) => {
    await configured(t, 'widget:calculator', (c) => { c.inputs = c.inputs.slice(0, 4); c.inputs[1].max = 90; c.outputs = []; });
    return wide(t, await t.setup('widget:calculator', 'data'), 660);
  },
  'setup-calculator-results.png': async (t) => {
    await configured(t, 'widget:calculator', (c) => { c.outputs = c.outputs.slice(0, 2); });
    const win = await wide(t, await t.setup('widget:calculator', 'data'), 660);
    await t.page.waitForTimeout(1200);
    return { loc: win.locator('textarea').first().locator('xpath=ancestor::div[contains(@class,"rounded-lg")][1]'), pad: 10 };
  },

  'setup-matrix-widget.png': async (t) => {
    await configured(t, 'widget:matrix', (c) => { c.allowDragEdit = false; });
    const win = await t.setup('widget:matrix', 'view_display');
    await choose(t, 'Card detail', 'State');
    return wide(t, win, 620);
  },
  'setup-tree-widget.png': async (t) => {
    const f = await fieldsOf(t, 'Equipment');
    await configured(t, 'widget:tree', (c) => { c.slot1FieldId = fk(f.Name); c.slot2Fields = [{ fieldId: fk(f.State) }]; c.photoFieldId = fk(f.Photo); });
    return t.setup('widget:tree', 'view_display');
  },
  'setup-scheduler-widget.png': async (t) => {
    const f = await fieldsOf(t, 'Service work');
    await configured(t, 'widget:scheduler', (c) => Object.assign(c, { title: 'Workshop plan', tableId: String(t.tableNamed('Service work').id),
      resourceFieldId: fk(f.Mechanic), startFieldId: fk(f.Start), endFieldId: fk(f.End), labelFieldId: fk(f['Job no.']), allowDragEdit: false }));
    return wide(t, await t.setup('widget:scheduler', 'view_display'), 620);
  },
  'setup-map-widget.png': async (t) => {
    const layout = t.widget('widget:scanner').w.config.recordLayoutId;
    await configured(t, 'widget:map', (c) => {
      c.recordLayoutId = layout;
    });
    return t.setup('widget:map', 'view_display');
  },

  'setup-master-detail-display.png': async (t) => t.setup('widget:master_detail', 'view_display'),
  'daily-master-detail-phone.png': async (t) => {
    await t.size(390, 844);
    await t.show('widget:master_detail');
    await t.page.getByText(/^HO-\d{4}-/).first().click();
    await t.page.getByText('Back to list').waitFor({ timeout: 8000 });
    await t.settle();
    return null;
  },

  'setup-chart-display.png': async (t) => t.setup('chart:combo', 'view_display', { fit: false }),
  'setup-chart-appearance.png': async (t) => {
    const f = await fieldsOf(t, 'Invoices');
    await configured(t, 'chart:combo', (c) => { c.group = { fieldId: fk(f.Status), fieldLabel: 'Status' }; c.stacking = 'standard'; });
    const win = await t.setup('chart:combo', 'view_display', { fit: false });
    await t.page.locator('[data-wcp-chapter]').first().evaluate((el) => { el.scrollTop = el.scrollHeight; });
    return win;
  },
  'setup-chart-metrics.png': async (t) => {
    await t.setup('chart:line', 'metrics');
    await choose(t, 'Aggregate', 'Sum');
    return t.chapter('metrics');
  },
  'setup-chart-grouping.png': async (t) => {
    const f = await fieldsOf(t, 'Bookings');
    await configured(t, titled('Revenue by category per month'), (c) => { c.group = { fieldId: fk(f.Customer), fieldLabel: 'Customer' }; });
    return wide(t, await t.setup(titled('Revenue by category per month'), 'grouping'), 620);
  },
  'daily-chart-records.png': async (t) => {
    const f = await fieldsOf(t, 'Enquiries');
    const columns = ['Enquiry', 'Received on', 'Company', 'Contact name', 'Category', 'Status'].filter((n) => f[n]).map((n) => fk(f[n]));
    await configured(t, titled('Enquiries by status'), (c) => { c.listTable = { colOrder: columns, columns: Object.fromEntries(columns.map((id) => [id, { visible: true }])) }; });
    const { loc } = await t.show(titled('Enquiries by status'));
    await loc.locator('.recharts-bar-rectangle').nth(2).click();
    await t.page.waitForTimeout(2500);
    return null;
  },
  'setup-chart-bar.png': async (t) => t.setup('chart:bar:standard', 'view_display'),
  'setup-chart-line.png': async (t) => t.setup('chart:line', 'view_display'),
  'setup-chart-area.png': async (t) => t.setup('chart:area', 'view_display'),
  'setup-chart-scatter.png': async (t) => t.setup('chart:scatter', 'view_display'),
  'setup-chart-pie.png': async (t) => {
    await configured(t, 'chart:pie', (c) => { c.legend = 'right'; c.x.limit = 6; });
    return t.setup('chart:pie', 'view_display');
  },
  'setup-chart-donut.png': async (t) => {
    await configured(t, 'chart:donut', (c) => { c.legend = 'right'; });
    return t.setup('chart:donut', 'view_display');
  },
  'setup-chart-funnel.png': async (t) => {
    await configured(t, 'chart:funnel', (c) => { c.x.sort = 'value'; c.x.order = 'desc'; });
    return t.setup('chart:funnel', 'sort');
  },
  'setup-chart-combo.png': async (t) => t.setup('chart:combo', 'metrics'),
  'setup-progress-statuses.png': async (t) => t.setup('feature:progress:grouped', 'view_display', { fit: false }),
  'setup-progress-appearance.png': async (t) => {
    const win = await t.setup('feature:progress:grouped', 'view_display', { fit: false });
    await t.page.locator('[data-wcp-chapter]').first().evaluate((el) => { el.scrollTop = el.scrollHeight; });
    return win;
  },

  'setup-pivot-rows.png': async (t) => {
    const win = await t.setup(titled('Invoices per month'), 'metrics');
    await win.getByPlaceholder('2025-01').fill(DAY.slice(0, 4) + '-01');
    return win;
  },
  'setup-pivot-metric.png': async (t) => {
    const win = await t.setup(titled('Invoices per month'), 'metrics');
    await wide(t, win, 620);
    await t.page.waitForTimeout(600);
    await win.getByText('Paid').first().click();
    return wide(t, win, 620);
  },
  'setup-pivot-grouping.png': async (t) => {
    const f = await fieldsOf(t, 'Invoices');
    await configured(t, titled('Invoices per month'), (c) => { c.rows.group = { fieldId: fk(f.Customer), fieldLabel: 'Customer', order: 'value', dir: 'desc', startCollapsed: false, orderMetric: 'm2', filter: null }; });
    return wide(t, await t.setup(titled('Invoices per month'), 'grouping'), 620);
  },
  'setup-pivot-display.png': async (t) => {
    await configured(t, titled('Invoices per month'), (c) => { c.colWidths = { m1: 120 }; });
    return t.setup(titled('Invoices per month'), 'view_display');
  },
  'daily-pivot-grouped.png': async (t) => {
    const f = await fieldsOf(t, 'Invoices');
    await configured(t, titled('Invoices per month'), (c, x) => {
      x.h = 32;
      c.metrics = c.metrics.slice(0, 2); c.heightMode = 'auto';
      c.rows.group = { fieldId: fk(f.Status), fieldLabel: 'Status', order: 'label', dir: 'asc', startCollapsed: false, filter: null };
    });
    await t.size(1440, 1300);
    const { loc } = await t.show(titled('Invoices per month'));
    await loc.getByText('Overdue', { exact: true }).click();
    await loc.locator('button').filter({ has: t.page.locator('svg.lucide-file-down') }).first().click();
    await t.page.waitForTimeout(500);
    return loc;
  },

  'setup-image-data.png': async (t) => {
    const win = await t.setup('widget:image', 'data');
    await win.getByRole('button', { name: 'Link' }).click();
    await win.getByPlaceholder('https://').fill('https://www.northfield.example/logo.png');
    return win;
  },
  'setup-image-display.png': async (t) => {
    const win = await t.setup('widget:image', 'view_display');
    await win.getByText('Cover', { exact: true }).click();
    return win;
  },

  'setup-stat-data.png': async (t) => {
    await configured(t, 'feature:stat:comparison', (c) => { c.comparison = { enabled: false }; c.sparkline = { enabled: false }; });
    const win = await t.setup('feature:stat:comparison', 'data');
    await setting(t, 'Summary type').locator('[data-ss] button').first().click();
    await t.page.waitForTimeout(400);
    return win;
  },
  'setup-stat-compare.png': async (t) => {
    await configured(t, 'feature:stat:comparison', (c) => { c.goal = { enabled: true, target: 500000 }; });
    return t.setup('feature:stat:comparison', 'data');
  },
  'setup-stat-multi.png': async (t) => {
    const f = await fieldsOf(t, 'Invoices');
    const tableId = String(t.tableNamed('Invoices').id);
    await configured(t, 'feature:stat:goal', (c) => {
      const src = (filters) => ({ tableId, field: fk(f['Gross']), fn: 'sum', filters });
      Object.assign(c, { title: 'Still to be paid', goal: undefined, aggregation: 'count_records', field: '', filters: undefined,
        multiAgg: { sources: { A: src({}), B: src(all(cond(f.Status, 'equal', 'Paid'))) }, formula: 'A - B' } });
    });
    await wide(t, await t.setup('feature:stat:goal', 'data'), 620);
    await t.page.waitForTimeout(1500);
    return { loc: t.page.getByRole('button', { name: /Add source/ }).locator('xpath=..'), pad: 10 };
  },
  'setup-stat-display.png': async (t) => t.setup('feature:stat:comparison', 'view_display'),
  'setup-stat-colors.png': async (t) => {
    await configured(t, titled('Overdue returns'), (c) => { c.filters.conditions[0].operator = 'date_is_before'; c.filters.conditions[0].value = 'today'; c.colorRules = [
      { id: 'r1', operator: '=', value: '0', color: '#22c55e', applyBg: true },
      { id: 'r2', operator: '>', value: '5', color: '#ef4444', applyBg: true, blink: true },
      { id: 'otherwise', operator: 'otherwise', color: '#f97316', applyBg: true }]; });
    const win = await wide(t, await t.setup(titled('Overdue returns'), 'colors'), 620);
    await win.locator('button[style*="background"]').nth(1).click();
    await t.page.waitForTimeout(300);
    return win;
  },

  'setup-timer-data.png': async (t) => {
    const layout = t.widget('widget:scanner').w.config.recordLayoutId;
    await configured(t, 'widget:timer', (c) => { c.recordLayoutId = layout; });
    return t.setup('widget:timer', 'data');
  },
  'setup-timer-display.png': async (t) => {
    const f = await fieldsOf(t, 'Field gallery');
    await configured(t, 'widget:timer', (c) => Object.assign(c, { tableId: String(t.tableNamed('Field gallery').id), durationFieldId: fk(f.Number), durationUnit: 'hours', colorRules: [], colorMode: undefined, linkFieldId: undefined, sort: [], filters: undefined, allowOpenRecord: false }));
    return t.setup('widget:timer', 'view_display');
  },
  'daily-timer-running.png': async (t) => {
    const { w } = t.widget('widget:timer');
    await configured(t, 'widget:timer', (c, x) => { x.h += 2; });
    const id = t.tableNamed('Service work').id;
    await t.fake(new RegExp(`/api/baserow/tables/${id}/data`), (json) => {
      const rows = json.list || json.rows;
      const like = (r, n, from, to) => ({ ...r, Id: 9000 + n, id: 9000 + n, Start: `${day(0)}T${from}:00Z`, End: to ? `${day(0)}T${to}:00Z` : null,
        Duration: to ? (Date.parse(`${day(0)}T${to}:00Z`) - Date.parse(`${day(0)}T${from}:00Z`)) / 1000 : null });
      if (!rows.length) return json;
      const rep = { ...rows[0], Note: 'Hydraulic hose replaced' };
      const dia = { ...(rows.find((r) => JSON.stringify(r['Service order']) !== JSON.stringify(rep['Service order'])) || rows[0]), Note: 'Finding the leak' };
      const out = [like(rep, 1, '07:18', null), like(rep, 2, '06:15', '07:05'), like(rep, 3, '05:00', '05:55'), like(dia, 4, '04:10', '04:50')];
      out[0].Note = 'Test run after the repair';
      return { ...json, [json.list ? 'list' : 'rows']: out };
    });
    await t.page.evaluate(([k, v]) => localStorage.setItem(k, v), ['edablo_timer:' + w.id, JSON.stringify({ rowId: 9001, startedAt: day(0, 'T07:18:00Z'), note: 'Test run after the repair', linkLabel: '', linkIds: [] })]);
    const { loc } = await t.show('widget:timer');
    await loc.getByTitle('Show the single stretches').click();
    return loc;
  },

  'setup-scanner-data.png': async (t) => t.setup('widget:scanner', 'data'),
  'setup-scanner-interactions.png': async (t) => {
    await configured(t, 'widget:scanner', (c) => { c.allowAppend = true; });
    const win = await wide(t, await t.setup('widget:scanner', 'interactions'), 620);
    await win.locator('[title*="Roles that can add"]').first().click();
    await t.page.waitForTimeout(400);
    return win;
  },
  'daily-scanner-hit.png': async (t) => {
    const { loc } = await t.show('widget:scanner');
    const box = loc.locator('input').first();
    for (const code of ['PC-003', 'SL-004', 'EX-001']) { await box.fill(code); await box.press('Enter'); await t.page.waitForTimeout(1500); }
    return loc;
  },

  'setup-text-frame.png': async (t) => {
    await configured(t, 'widget:text', (c) => { c.description = 'The tiles at the top count live:\n\n- A click opens the list.\n- **Needs attention** collects limits from several tables.\n- **Latest changes** shows who changed what.'; c.frameStyle = 'card'; });
    return t.setup('widget:text', 'display');
  },
  'setup-wizard-data.png': async (t) => t.setup('widget:wizard', 'data'),

  'setup-section-header-frame.png': async (t) => {
    await sectionSetup(t);
    return t.chapter('display');
  },
  'setup-section-header-filters.png': async (t) => {
    const f = await fieldsOf(t, 'Invoices');
    const tableId = String(t.tableNamed('Invoices').id);
    await sectionSetup(t, (h) => {
      h.filterTableId = tableId;
      h.allTab = { id: 'all', label: 'All', icon: 'List' }; h.defaultTabId = 'all';
      h.userTabs = [['Paid', 'Check'], ['Overdue', 'TriangleAlert']].map(([v, icon]) => ({ id: 'tab_' + v, label: v, icon, filters: all(cond(f.Status, 'equal', v)) }));
      h.badges = [['Invoices', '#3b82f6', undefined], ['Overdue', '#ef4444', all(cond(f.Status, 'equal', 'Overdue'))]].map(([label, color, filters]) => ({
        id: 'b' + label, fieldId: '', label, icon: null,
        stat: { tableId, aggregation: 'count_records', decimals: 0, filters, colorRules: [{ id: 'otherwise', operator: 'otherwise', color, applyBg: true }] } }));
    });
    const win = t.page.locator('[data-wcp-chapter]').first().locator('xpath=ancestor::*[contains(@class,"fixed") or @role="dialog"][1]');
    await t.chapter('user_filters');
    await win.evaluate((el) => { el.style.width = '660px'; el.style.maxWidth = 'none'; el.style.left = '420px'; el.style.top = '240px'; });
    await t.page.mouse.move(5, 5);
    await t.page.waitForTimeout(600);
    return null;
  },
};
