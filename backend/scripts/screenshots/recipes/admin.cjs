// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/** T2369 -- docs/manual/en/administration, automations. How a recipe works: ../manual.cjs */
const { day, DAY } = require('../demo.cjs');

const { execFileSync } = require('child_process');

// ---- helpers of this area ---------------------------------------------------------

/** One region around several elements (a window and the menu it opened). It carries their
 *  text, so the check for real names and addresses reads it. */
async function around(t, ...locs) {
  const boxes = [], text = [];
  for (const l of locs) {
    await l.waitFor({ timeout: 8000 });
    boxes.push(await l.boundingBox());
    text.push(await l.innerText());
  }
  const x = Math.min(...boxes.map((b) => b.x)), y = Math.min(...boxes.map((b) => b.y));
  const r = Math.max(...boxes.map((b) => b.x + b.width)), d = Math.max(...boxes.map((b) => b.y + b.height));
  await t.page.evaluate(([css, txt]) => {
    document.getElementById('shot-region')?.remove();
    const el = document.createElement('div');
    el.id = 'shot-region';
    el.textContent = txt;
    el.style.cssText = css;
    document.body.appendChild(el);
  }, [`position:fixed;left:${x}px;top:${y}px;width:${r - x}px;height:${d - y}px;opacity:0;overflow:hidden;pointer-events:none;z-index:99999`, text.join(' ')]);
  return t.page.locator('#shot-region');
}

/** The open menu on top of everything. */
const menu = (t, has) => t.page.locator('[data-smart-portal], .shadow-menu').filter(has ? { hasText: has } : {}).last();

/** "Edit field" of one column, on Databases. The grid draws only the columns on the screen,
 *  so the screen is very wide for the moment of the right click. */
async function editField(t, table, field) {
  await t.database(table);
  await t.size(7600, 1100);
  const head = t.page.locator('th, [role="columnheader"]').filter({ has: t.page.getByText(field, { exact: true }) }).first();
  await head.click({ button: 'right', timeout: 15000 });
  await t.page.getByText(/Edit field(…|\.\.\.)/).last().click({ timeout: 8000 });
  await t.size(1440, 900);
  const win = t.page.getByRole('button', { name: 'Save changes' }).last().locator('xpath=../..');
  await win.waitFor({ timeout: 10000 });
  await t.settle(win);
  return win;
}

/** Role list of a setting: opens it with `open`, leaves every role but `off` ticked and the list open. */
async function pickRoles(t, open, off) {
  await open.click();
  const list = menu(t, 'All roles');
  await list.waitFor({ timeout: 5000 });
  // the list is set, not toggled: the demo may have closed the same thing already
  for (const r of ['Office', 'Yard', 'Mechanic', 'Driver', 'Visitor']) {
    const row = list.getByText(r, { exact: true }).locator('xpath=ancestor-or-self::*[self::button or @role][1]');
    const on = await row.locator('svg.lucide-check').count() > 0;
    if (on === off.includes(r)) await row.click();
  }
  return list;
}

const fieldId = async (t, table, field) => {
  const f = (await t.get(`/api/baserow/tables/${t.tableNamed(table).id}/fields`)).fields.find((x) => x.title === field);
  if (!f) throw new Error(`no field "${field}" in ${table}`);
  return f.id;
};

/** The two owners of the demo plus an invented team, in the shape of /api/provision/users. */
const TEAM = [['Emma Clarke', 'emma.clarke', ['role1'], 1.2, 41], ['Jonas Weber', 'jonas.weber', ['role1'], 20, 96], ['Ryan Brooks', 'ryan.brooks', ['role3'], 2.5, 58],
  ['Paul Harris', 'paul.harris', ['role2'], 0.4, 27], ['Daniel Kraus', 'daniel.kraus', ['role4'], 26, 12], ['Mia Novak', 'mia.novak', ['role2', 'role4'], 49, 8]];
const people = (real, extra = {}) => ({ ...real, users: [...real.users.filter((u) => !TEAM.some(([name]) => name === u.name)), ...TEAM.map(([name, box, roles, ago, n], i) => ({
  row_id: 20 + i, email: box + '@northfield.example', name, role: roles[0], roles, active: true, avatarUrl: null, designer: false, developer: false,
  lastLogin: Math.floor(Date.parse(day(0, 'T08:00:00Z')) / 1000 - ago * 3600), lastIp: '203.0.113.' + (10 + i), online: i % 3 === 0, twofa: i < 2,
  lastChange: null, changes7d: n, changes30d: n * 4, ...extra[name] }))] });

/** Opens the role list of one setting of the field window, with the setting in the upper part. */
async function fieldRoles(t, win, label, off) {
  const row = win.locator('div', { has: t.page.locator('span', { hasText: label }) }).last();
  await row.evaluate((el) => { el.scrollIntoView({ block: 'center' }); let p = el.parentElement; while (p && !/auto|scroll/.test(getComputedStyle(p).overflowY)) p = p.parentElement; if (p) p.scrollTop += 120; });
  await win.evaluate((el) => { el.scrollTop = 0; });
  await t.page.waitForTimeout(300);
  return pickRoles(t, row.getByRole('button').first(), off);
}

/** A list that is open only while the pointer is over it stays open: the engine moves the
 *  pointer away before the picture. */
const keepHover = (t) => t.page.evaluate(() => { for (const e of ['mouseout', 'pointerout']) window.addEventListener(e, (ev) => ev.stopImmediatePropagation(), true); });

/** The Users window (Add or Edit), as tall as its content. */
async function userWindow(t, title) {
  const win = t.page.getByText(title).last().locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
  await win.waitFor({ timeout: 8000 });
  return win;
}
async function tickRoles(t, win, names) {
  await win.getByTitle(/role/i).first().click();
  const list = menu(t, 'Driver');
  for (const n of names) await list.getByText(n, { exact: true }).click();
  await t.page.keyboard.press('Escape');
}

/** The panel as an ordinary user of the demo. */
async function asEmma(t) {
  const me = await t.get('/api/auth/me');
  await t.fake(/\/api\/auth\/me$/, { ...me, name: 'Emma Clarke', email: 'emma.clarke@northfield.example', initials: 'EC', role: 'role1', roles: ['role1'], real_role: 'role1', real_roles: ['role1'], designer: false, developer: false });
  await t.mode('live');
}
/** Settings, open on the tab Account. */
async function account(t) {
  await t.size(1440, 1300);
  await t.go('/nf_dashboard');
  await t.page.locator('[data-app-topbar]').first().waitFor({ timeout: 25000 });
  await t.page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-settings', { detail: { tab: 'account' } })));
  const win = t.page.getByText('Sign out everywhere').first().locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
  await win.waitFor({ timeout: 15000 });
  return win;
}
/** A page a visitor sees who is not signed in; the session of the engine stays. */
async function signedOut(t, url, fn) {
  const at = /\/api\/auth\/me$/, no = (r) => r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"Unauthorized"}' });
  await t.page.route(at, no);
  try { await t.go(url); return await fn(); } finally { await t.page.unroute(at, no); }
}
const cardOf = async (t, inner) => inner.locator('xpath=ancestor::div[contains(@class,"shadow") or contains(@class,"rounded-2xl")][1]');

/** The card around `inner` that also holds the heading `title`. */
async function sectionOf(t, inner, title) {
  const cards = inner.locator('xpath=ancestor::*[self::div or self::section]');
  for (let i = await cards.count() - 1; i >= 0; i--) if (await cards.nth(i).getByText(title).count()) return cards.nth(i);
  throw new Error('no section');
}
async function webhookWindow(t) {
  const win = t.page.getByText(/^Webhooks — /).last().locator('xpath=ancestor::div[contains(@style,"fixed")][1]');
  await win.waitFor({ timeout: 8000 });
  return win;
}

/** What this recipe left in the storage of the browser goes away with the page. */
async function forget(t, re) {
  await t.page.evaluate((src) => window.addEventListener('pagehide', () => {
    for (const st of [localStorage, sessionStorage]) for (const k of Object.keys(st)) if (new RegExp(src).test(k)) st.removeItem(k);
  }), re.source);
}
/** The assistant panel, open in the mode Ask with a stored conversation. */
async function assistant(t, thread) {
  await t.fake(/\/api\/ai-builder\/assistant\/status/, { used: 4, limit: 50, scope: 'user', counts: 'assistant', budget: { limit: 1000, used: 120, pct: 12, level: 0, month: DAY.slice(0, 7) },
    enabled: true, reason: null, model: 'claude-sonnet-5-6', modes: ['ask', 'design'], mode: 'ask', profile_empty: false });
  await t.fake(/\/api\/ai-builder\/assistant\/threads\/th_1$/, { id: 'th_1', mode: 'ask', ...thread });
  await t.mode('live');
  await t.go('/nf_dashboard');   // a page before this one may still have a forget() to run
  await t.page.evaluate(() => { for (const [k, v] of [['open', '1'], ['mode', 'ask'], ['thread_ask', 'th_1']]) localStorage.setItem('edablo_assistant_' + k, v); });
  await t.go('/nf_bookings');
  await forget(t, /^edablo_assistant/);
}

/** The operator's panel: what /me says there, and a roster in the shape of list_customers(). */
async function customers(t) {
  const me = await t.get('/api/auth/me');
  await t.fake(/\/api\/auth\/me$/, { ...me, tenant_id: 'edablo', tenant_name: 'Operator', name: 'Admin', initials: 'AD', email: 'admin@example.com', edablo_mode: 'multi', self_hosted: true });
  const row = (id, name, active, bases, max, usage, alerts = []) => ({ tenant_id: id, name, subdomain: id, active, max_databases: max, base_count: bases,
    plan: null, plan_id: null, overrides: { max_databases: max }, plan_limits: {}, limits: { max_databases: max }, usage: { measured_at: day(0, 'T07:00:00'), ...usage }, alerts, alert_recipient: '' });
  await t.fake(/\/api\/customers$/, { domain: 'example.com', customers: [
    row('harbour', 'Harbour Lifts', false, 1, 1, { users_total: 4, records_total: 2110, storage_files_mb: 340, storage_db_mb: 60, traffic_mb_mtd: 0, ai_credits_mtd: 0, databases: 1 }),
    row('northfield', 'Northfield Rentals', true, 1, 1, { users_total: 14, records_total: 18450, storage_files_mb: 6200, storage_db_mb: 410, traffic_mb_mtd: 9300, ai_credits_mtd: 820, databases: 1 }),
    row('southgate', 'Southgate Tools', true, 2, 2, { users_total: 9, records_total: 7320, storage_files_mb: 1900, storage_db_mb: 150, traffic_mb_mtd: 2600, ai_credits_mtd: 0, databases: 2 })] });
  await t.fake(/\/api\/customers\/plans$/, { plans: [] });
  const nav = await t.get('/api/config/menu');
  await t.fake(/\/api\/config\/menu/, { ...nav, menu: [] });
  await t.mode('live');
  await t.go('/workspace/customers');
}

// ---- permissions, roles -------------------------------------------------------------
// ---- helpers of the automations: the demo has none, so the editor gets one in the shape of the engine ----

const num = (id) => Number(String(id).replace('field_', ''));
const formula = (text) => ({ formula: text, version: '0.1', mode: 'simple' });

/** The example of the chapters: a booking changes to Returned, so a check of the machine is created. */
async function flow(t) {
  const of = async (name) => Object.fromEntries((await t.get(`/api/baserow/tables/${t.tableNamed(name).id}/fields`)).fields.map((x) => [x.title, x.id]));
  const b = await of('Bookings'), d = await of('Service orders'), i = await of('Invoices'), c = await of('Customers');
  const bookings = t.tableNamed('Bookings').id, damage = t.tableNamed('Service orders').id;
  const row = (name, path = '') => `get('previous_node.501.0.${b[name]}${path}')`;
  const returned = `equal(concat(${row('Status')}, ''), 'Returned')`, machine = row('Equipment');
  const set = (name, value) => ({ field_id: num(d[name]), enabled: true, value: formula(value) });
  return { b, d, i, c, row, returned, machine, bookings, damage,
    trigger: { id: 501, type: 'local_baserow_rows_updated', label: '', service: { type: 'local_baserow_rows_updated', table_id: bookings } },
    router: { id: 502, type: 'router', label: '', service: { type: 'router', default_edge_label: 'Other changes', edges: [{ uid: 'a1b2', label: 'Returned', order: 1, condition: formula(returned) }] } },
    create: { id: 503, type: 'local_baserow_create_row', label: '', service: { type: 'local_baserow_upsert_row', table_id: damage, field_mappings: [set('Equipment', machine), set('Kind', "'Interval service'"), set('Status', "'Planned'")] } },
    graph: { 0: 501, 501: { next: { '': [502] } }, 502: { next: { a1b2: [503] } }, 503: {} },
    payload: { results: [{ id: 5, Number: 'BK-2026-2003', Equipment: [{ id: 12, value: 'Scissor lift 10 m' }], Status: { id: 4, value: 'Returned' } }], has_next_page: false } };
}

/** The Automations page with one automation on the list. */
async function automation(t, { name = 'Check the machine after a return', nodes, graph, history = [], counts }) {
  const root = nodes.find((n) => n.id === graph[0]);
  const wf = { id: 41, name, order: 1, state: 'live', graph, published_on: day(-13, 'T09:00:00Z'), allow_test_run_until: null };
  await t.fake(/\/api\/automations$/, { appId: 7, integrationId: 3, automations: [{ id: 41, name, state: 'live', enabled: true, published: true, actionCount: Math.max(0, nodes.length - 1),
    trigger: root ? { type: root.type, tableId: root.service.table_id || null, tableName: root.service.table_id ? 'Bookings' : null } : null }] });
  await t.fake(/\/api\/automations\/meta$/, { baserowPublicUrl: 'https://data.northfield.example' });
  await t.fake(/\/api\/automations\/41$/, { workflow: wf, nodes, integrationId: 3, aiAvailable: true });
  await t.fake(/\/api\/automations\/41\/history$/, { count: history.length, next: null, previous: null, results: history, success_count: counts ? counts[0] : history.length, fail_count: counts ? counts[1] : 0 });
  await t.mode('design');
  await t.go('/workspace/automations');
}
async function openRow(t) {
  await t.page.locator('div.cursor-pointer').filter({ has: t.page.locator('svg') }).filter({ hasText: /Live$/ }).first().click({ timeout: 20000 });
}
/** The same with the editor open, in the steps or the graph view. Returns the editor window. */
async function editor(t, opt) {
  await automation(t, opt);
  await t.size(...(opt.size || [1000, 760]));
  await openRow(t);
  await t.button('Edit').first().click({ timeout: 10000 });
  const box = t.page.getByPlaceholder('Automation name').locator('xpath=ancestor::*[contains(@class,"shadow-modal")][1]');
  await box.waitFor();
  if (opt.view !== 'graph') await box.getByTitle('Steps view').click();
  await t.page.waitForTimeout(2500);
  return box;
}
const stepCard = (t, label) => t.page.locator('.shadow-modal').getByText(label, { exact: true }).first().locator('xpath=ancestor::div[contains(@class,"rounded-lg") and contains(@class,"border")][1]');

/** A mail to the customer of the booking: the trigger row, its customer, the mail. */
async function mail(t, f, text = ', thank you, the machine is back.') {
  const who = `get('previous_node.506.${f.c.Name}')`, to = `get('previous_node.506.${f.c.Email}')`;
  await editor(t, { name: 'Thank you after a return', size: [1000, 1500], graph: { 0: 501, 501: { next: { '': [506] } }, 506: { next: { '': [507] } } }, nodes: [f.trigger,
    { id: 506, type: 'local_baserow_get_row', label: 'Read the customer', service: { type: 'local_baserow_get_row', table_id: t.tableNamed('Customers').id, row_id: formula(f.row('Customer', '.0.id')), filters: [], filter_type: 'AND' } },
    { id: 507, type: 'http_request', label: 'Send email', service: { type: 'http_request', http_method: 'POST', url: formula("'https://demo-rental.example.com/api/automations/email'"), headers: [], query_params: [], form_data: [], timeout: 30, body_type: 'json',
      body_content: formula(`concat('{"to":', to_json(${to}), ',"subject":', to_json(concat('Booking ', ${f.row('Number')}, ' is closed')), ',"body":', to_json(concat('Hello ', ${who}, '${text}')), ',"html":', 'false', '}')`) } }] });
}

module.exports = {
  'admin-permissions-overview.png': async (t) => {
    await t.database('Invoices');
    await t.page.locator('[data-testid="table-access-overview"]').click();
    const win = t.page.getByTestId('table-access-dialog');
    await win.getByText('Invoices', { exact: true }).click();
    await win.getByText('Only these roles').click();
    await win.getByText('Office', { exact: true }).click();
    return { loc: win, pad: 16 };
  },
  // three tables limited, so that the list says something
  'admin-permissions-tables.png': async (t) => {
    const real = await t.get('/api/table-access');
    const id = (n) => String(t.tableNamed(n).id);
    await t.fake(/\/api\/table-access$/, { ...real, tables: {
      [id('Invoices')]: ['owner', 'role1'], [id('Employees')]: ['owner'], [id('Service work')]: ['owner', 'role1', 'role3'] } });
    await t.database('Invoices');
    await t.page.locator('[data-testid="table-access-overview"]').click();
    const win = t.page.getByTestId('table-access-dialog');
    await win.getByText('3 of').waitFor({ timeout: 5000 });
    return { loc: win, pad: 16 };
  },
  'admin-permissions-field-hidden.png': async (t) => {
    const win = await editField(t, 'Equipment', 'Replacement value');
    const list = await fieldRoles(t, win, /^Visible to roles/, ['Driver']);
    return { loc: await around(t, win, list), pad: 12 };
  },
  'admin-permissions-field-readonly.png': async (t) => {
    const win = await editField(t, 'Equipment', 'Hour meter');
    const list = await fieldRoles(t, win, /^Editable by roles/, ['Mechanic', 'Driver']);
    return { loc: await around(t, win, list), pad: 12 };
  },
  'admin-permissions-widget.png': async (t) => {
    const win = await t.setup((w) => w.config?.title === 'Invoices by status', 'visibility', { fit: false });
    await win.evaluate((el) => { el.style.height = '520px'; });
    const list = await pickRoles(t, win.getByTitle(/Who can see this/).first(), ['Mechanic', 'Driver']);
    return around(t, win, list);
  },
  'admin-permissions-page.png': async (t) => {
    await t.size(1440, 1300);
    await t.go('/nf_invoices');
    await t.page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    await t.page.evaluate(() => window.dispatchEvent(new CustomEvent('edablo:open-sidebar-setup')));
    const win = t.page.getByText('Sidebar Setup', { exact: true }).locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
    await win.waitFor({ timeout: 8000 });
    const card = win.locator('div.rounded-xl', { has: t.page.locator('input[value="Finance"]') }).last();
    await card.getByTitle('Expand').click();
    const row = card.locator('div.pl-8', { has: t.page.locator('input[value="Invoices"]') });
    const list = await pickRoles(t, row.getByTitle(/Visible to roles/).first(), ['Mechanic', 'Driver']);
    return { loc: await around(t, card, list), pad: 8 };
  },
  // the menu, with Driver ticked and not applied yet
  'admin-permissions-view-as.png': async (t) => {
    await t.go('/nf_team');
    await t.page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    await t.page.locator('[data-mode-segment="View-As"]').click();
    await menu(t, 'Preview draft as').getByText('Driver', { exact: true }).click();
    return null;
  },
  // what the server sends for that role: the role itself and a menu without the closed sections
  'admin-permissions-view-as-driver.png': async (t) => {
    const me = await t.get('/api/auth/me');
    await t.fake(/\/api\/auth\/me$/, { ...me, roles: ['role4'], view_as: ['role4'] });
    const nav = await t.get('/api/config/menu?draft=1');
    const keep = (o) => (Array.isArray(o) ? o.filter((x) => !['Dashboard', 'Today in the yard', 'My day', 'Rental', 'Fleet', 'Logistics', 'Workshop', 'Finance', 'Admin'].includes(x?.label)).map(keep)
      : o && typeof o === 'object' ? Object.fromEntries(Object.entries(o).map(([k, v]) => [k, keep(v)])) : o);
    await t.fake(/\/api\/config\/menu/, keep(nav));
    await t.mode('viewas');
    await t.go('/nf_team');
    await t.page.getByText(/Viewing as/).waitFor({ timeout: 25000 });
    await t.page.locator('[data-widget-id]').first().waitFor({ timeout: 25000 });
    return null;
  },

  // ---- roles ----
  'admin-roles-list.png': async (t) => {
    await t.fake(/\/api\/provision\/users$/, people(await t.get('/api/provision/users')));
    await t.go('/workspace/roles');
    const card = t.page.locator('div.rounded-xl', { hasText: 'Name and activate the roles' }).last();
    await card.waitFor({ timeout: 20000 });
    await t.settle(card);
    await t.page.locator('button[title*="in Users"]').nth(4).hover();
    const pop = t.page.locator('.shadow-menu', { hasText: 'Manage in Users' });
    await pop.waitFor({ timeout: 5000 });
    await keepHover(t);
    return around(t, card, pop);
  },
  'admin-roles-row-visibility.png': async (t) => {
    const real = await t.get('/api/row-scope');
    const del = t.tableNamed('Deliveries').id, emp = t.tableNamed('Employees').id;
    const driver = await fieldId(t, 'Deliveries', 'Driver'), mail = await fieldId(t, 'Employees', 'Email');
    await t.fake(/\/api\/row-scope$/, { ...real, identity: { tableId: emp, emailField: mail },
      tables: { [del]: { role4: { logicalOperator: 'and', conditions: [{ id: 'c1', type: 'condition', field: driver, fieldId: driver, operator: 'link_row_contains', op: 'link_row_contains', value: '{{currentUser}}' }] } } } });
    await t.size(1440, 1500);
    await t.go('/workspace/roles');
    const card = t.page.locator('div.rounded-xl', { has: t.page.getByRole('heading', { name: 'Row visibility' }) }).last();
    await card.getByRole('button', { name: 'Driver', exact: true }).click({ timeout: 20000 });
    await card.getByText('Deliveries', { exact: true }).last().click();
    await t.settle(card);
    return card;
  },
  'admin-roles-sight.png': async (t) => {
    const real = await t.get('/api/row-scope-widgets?roles=role4');
    const set = { Deliveries: ['lists', 8], Equipment: ['whole'], Handovers: ['whole'], Bookings: ['cards', 10], Customers: ['cards', 7],
      'Service orders': ['none', 0], Invoices: ['hidden', 0], Employees: ['unreachable', 0] };
    const tables = real.tables.filter((x) => set[x.tableName]).map((x) => {
      const [mode, n] = set[x.tableName];
      const lists = x.lists.filter((l) => mode === 'whole' || (mode === 'lists' && ['Deliveries', "Today's routes"].includes(l.title))).map((l) => ({ ...l, filtered: mode === 'lists' }));
      return { ...x, mode, admitted: n ?? x.total, lists, numbers: [] };
    });
    await t.fake(/\/api\/row-scope-widgets\?/, { ...real, tables });
    await t.size(1440, 1500);
    await t.go('/workspace/roles');
    const card = t.page.locator('[data-role-sight]');
    await card.locator('[data-sight-role="role4"]').click({ timeout: 20000 });
    await card.locator('[data-sight-show]').click();
    await card.getByRole('button', { name: /^Deliveries/ }).click({ timeout: 8000 });
    return card;
  },

  // ---- users ----
  'admin-users-add.png': async (t) => {
    await t.go('/workspace/users');
    await t.button('Add user').click({ timeout: 20000 });
    const win = await userWindow(t, /^Add user/);
    await win.locator('input').nth(0).fill('Anna Reed');
    await win.locator('input[type=email], input[placeholder*="@"]').first().fill('anna.reed@northfield.example');
    await tickRoles(t, win, ['Driver']);
    return { loc: win, pad: 16 };
  },
  'admin-users-invite.png': async (t) => {
    await t.fake(/\/api\/provision\/user$/, { ok: true, emailed: false, inviteToken: 'Yk3vQ8', inviteUrl: 'https://northfield.example.com/panel/invite/Yk3vQ8rT1mZx7LpW', email: 'anna.reed@northfield.example' });
    await t.go('/workspace/users');
    await t.button('Add user').click({ timeout: 20000 });
    const win = await userWindow(t, /^Add user/);
    await win.locator('input').nth(0).fill('Anna Reed');
    await win.locator('input[type=email], input[placeholder*="@"]').first().fill('anna.reed@northfield.example');
    await tickRoles(t, win, ['Driver']);
    await win.getByRole('button', { name: /^(Save|Add user|Create)/ }).last().click();
    const done = t.page.getByText(/Invite link ready/).locator('xpath=ancestor::div[contains(@class,"rounded")][1]');
    await done.waitFor({ timeout: 8000 });
    return { loc: done, pad: 16 };
  },
  'admin-users-danger.png': async (t) => {
    await t.fake(/\/api\/provision\/users$/, people(await t.get('/api/provision/users')));
    await t.size(1440, 1300);
    await t.go('/workspace/users');
    const row = t.page.locator('div', { hasText: 'Emma Clarke' }).filter({ has: t.page.getByTitle(/^Edit/) }).last();
    await row.getByTitle(/^Edit/).last().click({ timeout: 20000 });
    return { loc: await userWindow(t, /^Edit user/), pad: 16 };
  },

  // ---- own account ----
  'admin-account.png': async (t) => { await asEmma(t); return account(t); },
  'admin-account-password.png': async (t) => {
    await asEmma(t);
    const win = await account(t);
    await win.getByRole('button', { name: 'Change password' }).click();
    const box = win.locator('input[type=password]');
    for (const i of [0, 1, 2]) await box.nth(i).fill('a long password');
    return win;
  },
  'admin-account-2fa-setup.png': async (t) => {
    const secret = 'NORTHFIELD2EXAMPLE3KEY4567';
    const qr = execFileSync('python3', ['-c', 'import segno, sys; print(segno.make(sys.argv[1], error="m").svg_data_uri(scale=4, border=2))',
      `otpauth://totp/edablo:emma.clarke@northfield.example?secret=${secret}&issuer=edablo`], { encoding: 'utf8' }).trim();
    await t.fake(/\/api\/auth\/2fa\/setup$/, { secret, otpauth_uri: 'otpauth://totp/edablo', qr_svg: qr });
    await asEmma(t);
    const win = await account(t);
    await win.getByRole('button', { name: 'Set up 2FA' }).click();
    await win.locator('img[src^="data:image/svg"]').waitFor({ timeout: 5000 });
    return win;
  },
  'admin-login.png': async (t) => signedOut(t, '/login', async () => {
    await t.page.locator('input[placeholder="Email or username"]').first().fill('emma.clarke@northfield.example', { timeout: 20000 });
    await t.page.locator('input[placeholder="Password"]').first().fill('a long password');
    return { loc: await cardOf(t, t.page.locator('input[placeholder="Password"]').first()), pad: 12 };
  }),
  'admin-invite.png': async (t) => {
    await t.fake(/\/api\/auth\/invite\//, { ok: true, email: 'anna.reed@northfield.example', name: 'Anna Reed', tenant_name: 'Northfield Rentals' });
    return signedOut(t, '/invite/example', async () => {
      const box = t.page.locator('input[type=password]').first();
      await box.waitFor({ timeout: 20000 });
      return { loc: await cardOf(t, box), pad: 24 };
    });
  },
  'admin-notifications.png': async (t) => {
    const at = (h) => Math.floor(Date.parse(day(0, 'T08:00:00Z')) / 1000) - h * 3600;
    const item = (id, kind, title, body, h, read, table) => ({ id, kind, title, body, link_table_id: t.tableNamed(table).id, link_row_id: 1,
      actor: null, source: 'panel', created_at: at(h), read_at: read ? at(h - 1) : null });
    await t.fake(/\/api\/notifications\?/, { unread: 2, items: [
      item(31, 'mention', 'Paul Harris mentioned you in a comment', 'The bucket is worn, please look at the photos.', 1, false, 'Handovers'),
      item(30, 'due', 'Due in 3 days: BK-2026-2002', day(3, ' · login anna.lewis@northfield.example'), 2, false, 'Bookings'),
      item(29, 'assigned', 'You were assigned: BK-2026-2011', 'Field "Adviser"', 21, true, 'Bookings')] });
    await t.fake(/\/api\/notifications\/prefs$/, { email_enabled: true, muted_kinds: [] });
    await t.mode('live');
    await t.go('/nf_dashboard');
    await t.page.getByLabel('Notifications', { exact: true }).first().click({ timeout: 25000 });
    await t.page.getByTitle('Notification settings').click({ timeout: 5000 });
    const pop = t.page.getByText('E-mail copies').locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
    return { loc: pop, pad: 16 };
  },
  'admin-due-reminders.png': async (t) => {
    const tb = t.tableNamed('Bookings').id, to = await fieldId(t, 'Bookings', 'To');
    const num = (id) => Number(String(id).replace('field_', ''));
    await t.fake(/\/api\/notif-rules\?/, { list: [{ id: 4, table_id: tb, date_field_id: num(to), offsets: [1, 0], kind: 'due', recipient_mode: 'role', recipient: 'role1', active: true }] });
    await t.size(1440, 1100);
    await t.database('Bookings');
    await t.button('Reminders').click();
    const win = t.page.getByText('Due-date reminders', { exact: true }).locator('xpath=ancestor::div[contains(@class,"shadow") or contains(@style,"shadow")][1]');
    await win.waitFor({ timeout: 8000 });
    await win.getByText('Add a reminder').click();
    const sel = win.locator('select');
    await sel.first().selectOption({ label: 'From' });
    await sel.last().selectOption({ label: 'Driver' });
    return { loc: win, pad: 16 };
  },

  // ---- companies: the operator's panel of an installation for many companies ----
  'admin-customers-list.png': async (t) => {
    await t.size(1440, 480);
    await customers(t);
    await t.page.getByText('Harbour Lifts', { exact: true }).waitFor({ timeout: 20000 });
    return null;
  },
  'admin-customers-add.png': async (t) => {
    await customers(t);
    await t.button('Add customer').click({ timeout: 20000 });
    const win = t.page.getByRole('button', { name: 'Create customer' }).locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
    const inp = win.locator('input');
    await inp.nth(0).fill('Northfield Rentals');
    await inp.nth(1).fill('northfield');
    await inp.nth(2).fill('thomas.reed@northfield.example');
    return { loc: win, pad: 16 };
  },
  'admin-customers-limits.png': async (t) => {
    await customers(t);
    await t.page.getByTestId('customer-edit-northfield').click({ timeout: 20000 });
    const win = t.page.getByText(/^Plan and limits/).last().locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
    await win.waitFor({ timeout: 8000 });
    await win.locator('input').last().fill('3');
    return { loc: win, pad: 16 };
  },

  // ---- programmatic access: every key is covered before the picture ----
  'admin-api-data-token-new.png': async (t) => {
    const row = { id: 7, name: 'Monthly report', created_by: 'anna.lewis@northfield.example', created_at: day(0, 'T07:58:00+00:00'),
      permissions: { create: false, read: true, update: false, delete: false }, tables: null, tables_mixed: false };
    await t.fake(/\/api\/tokens$/, { id: 7, name: 'Monthly report', key: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', host: 'https://data.example.com',
      created_at: row.created_at, workspace_id: 1, baserow_token_id: 7, tokens: [row] });
    await t.go('/workspace/api-access');
    await t.page.getByPlaceholder(/^New token name/).fill('Monthly report', { timeout: 20000 });
    await t.button(/^Generate token/).click();
    const win = t.page.getByText('Your API token', { exact: true }).locator('xpath=ancestor::div[contains(@class,"shadow-modal")][1]');
    await win.waitFor({ timeout: 8000 });
    await win.getByText(/^a{32}$/).evaluate((el) => { el.style.filter = 'blur(5px)'; });
    return { loc: win, pad: 16 };
  },
  'admin-api-personal-tokens.png': async (t) => {
    const tok = (id, name, login, scope, state, created, used, revoked) => ({ id, name, login, scope, state, created_by: 'anna.lewis@northfield.example',
      created_at: created, expires_at: null, last_used_at: used, revoked_at: revoked });
    await t.fake(/\/api\/personal-tokens$/, { tokens: [
      tok('7c1e90b2', 'Stock sync', 'stock@example.com', 'data', 'active', day(-42, 'T08:10:00+00:00'), day(0, 'T07:45:00+00:00'), null),
      tok('1fa4d07e', 'Old web shop', 'thomas.reed@northfield.example', 'data', 'revoked', day(-217, 'T10:20:00+00:00'), day(-45, 'T16:02:00+00:00'), day(-43, 'T09:00:00+00:00'))] });
    await t.go('/workspace/api-access');
    const row = t.page.getByText(/Stock sync/).first();
    await row.waitFor({ timeout: 20000 });
    return { loc: await sectionOf(t, row, /^Personal tokens \(/i), pad: 12 };
  },
  'admin-api-automation-key.png': async (t) => {
    await t.fake(/\/api\/automation-keys$/, { id: 3, key: 'edablok_4hT' + 'a'.repeat(32), keyPrefix: 'edablok_4hT', label: 'n8n returns', shownOnce: true, createdAt: day(0, 'T08:00:00+00:00'),
      keys: [{ id: 3, keyPrefix: 'edablok_4hT', label: 'n8n returns', createdBy: 'anna.lewis@northfield.example', createdAt: day(0, 'T08:00:00+00:00'), revoked: false, lastUsedAt: null }] });
    await t.go('/workspace/api-access');
    const box = t.page.getByPlaceholder(/^Key label/);
    await box.fill('n8n returns', { timeout: 20000 });
    await t.button('Create key').click();
    await t.page.getByText(/Copy this key now/).waitFor({ timeout: 8000 });
    return { loc: await sectionOf(t, box, /^Automation keys( \(|$)/i), pad: 12 };
  },

  // ---- webhooks ----
  'admin-webhook-new.png': async (t) => {
    await t.size(1440, 1400);
    await t.go('/workspace/webhooks');
    await t.page.getByText(/New webhook on…/).first().click({ timeout: 20000 });
    await t.page.getByText('Bookings', { exact: true }).last().click();
    const win = await webhookWindow(t);
    await win.getByPlaceholder(/^e.g. Notify n8n/).fill('Bookkeeping');
    await win.getByPlaceholder(/^https:\/\/n8n/).fill('https://n8n.northfield.example/webhook/bookings');
    for (const f of ['Status', 'Value']) {
      const row = win.locator('label').filter({ hasText: new RegExp(`^${f.replace(/[[\]]/g, '\\$&')}$`) });
      await row.first().click({ timeout: 20000 });   // the list of fields arrives after the window
    }
    await win.getByPlaceholder('Search fields…').evaluate((el) => { el.closest('.rounded-lg').querySelector('.overflow-y-auto').scrollTop -= 14; });
    await win.getByText('Add header').click();
    await win.getByPlaceholder('Header').fill('X-Source');
    await win.getByPlaceholder('Value', { exact: true }).fill('northfield');
    return { loc: win, pad: 16 };
  },
  'admin-webhook-calls.png': async (t) => {
    const tb = t.tableNamed('Bookings').id, url = 'https://n8n.northfield.example/webhook/bookings';
    const hook = { id: 5, name: 'Bookkeeping', url, request_method: 'POST', active: true, include_all_events: false, table_id: tb, table_name: 'Bookings', events: ['rows.updated'], failed_triggers: 1, event_config: [] };
    const call = (id, at, status, error, response) => ({ id, event_id: `0b6${id}`, event_type: 'rows.updated', called_time: at, called_url: url, response_status: status, error, response,
      request: `POST /webhook/bookings\nContent-type: application/json\n\n${JSON.stringify({ table_id: Number(tb), event_type: 'rows.updated', items: [{ id: 14, Number: 'BK-2026-2002', Status: 'Returned' }], old_items: [{ id: 14, Number: 'BK-2026-2002', Status: 'Out' }] }, null, 2)}` });
    await t.fake(/\/api\/raw\/webhooks$/, { webhooks: [hook] });
    await t.fake(/\/api\/raw\/webhooks\/5$/, { ...hook, use_user_field_names: true, headers: {}, calls: [
      call(22, day(0, 'T07:52:10Z'), 500, null, 'HTTP 500\n\n{"message":"Workflow could not be started"}'),
      call(21, day(0, 'T07:31:44Z'), 200, null, 'HTTP 200\n\n{"ok":true}')] });
    await t.size(1440, 1100);
    await t.go('/workspace/webhooks');
    await t.page.getByTitle('Edit webhook').first().click({ timeout: 20000 });
    const win = await webhookWindow(t);
    await win.getByText(/^Recent calls/).click();
    await win.getByText('500', { exact: true }).click();
    return { loc: win, pad: 16 };
  },

  // ---- snapshots and recovery ----
  'admin-snapshot-browse.png': async (t) => {
    // The server knows no such snapshot, so its header is left out: the page shows the data of now.
    await t.page.route(/\/api\//, (r) => { const h = { ...r.request().headers() }; delete h['x-edablo-snapshot']; delete h['x-edablo-snapshot']; return r.fallback({ headers: h }); });
    await t.page.evaluate((at) => sessionStorage.setItem('edablo_snapshot', JSON.stringify({ id: 4, schema: 'snap_4', label: 'Before the price change', created_at: at })), day(-2, 'T15:30:00+00:00'));
    await t.mode('live');
    await t.go('/nf_invoices');
    await t.page.getByText(/^Viewing snapshot/).waitFor({ timeout: 20000 });
    await forget(t, /^edablo_snapshot$/);
    await t.page.getByText(/^INV-\d{4}-/).first().waitFor({ timeout: 20000 }).catch(() => {});
    return null;
  },
  'admin-recovery-rows.png': async (t) => {
    const tb = t.tableNamed('Bookings').id;
    const schema = 'recovery_0311', at = day(0, 'T06:10:00+00:00');
    const names = ['Number', 'Customer', 'From', 'To', 'Status', 'Value'];
    const row = (id, status, ...v) => ({ id, status, cells: Object.fromEntries(v.map((x, i) => [String(i + 1), x])) });
    const all = [row(31, 'lost', 'BK-2026-2031', 'Lakeside Council', day(5), day(9), 'Reserved', '640.00'),
      row(32, 'lost', 'BK-2026-2032', 'Hillcrest Homes', day(6), day(7), 'Reserved', '180.00'),
      row(28, 'changed', 'BK-2026-2028', 'Stonebridge Builders', day(-2), day(2), 'Out', '890.00')];
    await t.fake(/\/api\/recovery\/points/, { list: [{ id: 'nightly_0200', label: day(-1, 'T02:00:00.000Z'), ts: Math.floor(Date.parse(day(-1, 'T02:00:00Z')) / 1000), before_tenant: false }],
      pitr: { available: true, earliest: day(-7, 'T04:05:00.000Z'), latest: day(0, 'T07:55:00.000Z'), enough_disk: true, estimate_sec: 342 }, born: day(-227, 'T08:00:00.000Z') });
    await t.fake(/\/api\/recovery\/jobs/, { list: [{ id: 3, snap_schema: schema, source: 'nightly', point_id: 'nightly_0200', point_label: day(-1, ' 02:00'), status: 'ready', error: null, created_at: at, ready_at: at, phase: '', phase_at: null, elapsed_sec: 0, estimate_sec: 0 }] });
    await t.fake(/\/api\/recovery\/restores/, { list: [] });
    await t.fake(/\/api\/recovery\/tables/, { list: [{ id: tb, name: 'Bookings', row_count: 60 }] });
    await t.fake(/\/api\/recovery\/diff/, { table_id: tb, lost: 2, changed: 1, added: 0, snap_total: 60, live_total: 58 });
    await t.fake(/\/api\/recovery\/rows/, { table_id: tb, fields: names.map((name, i) => ({ id: i + 1, name, primary: i === 0 })), rows: all, total: 3, limit: 500, offset: 0, only: '' });
    await t.size(1440, 1300);
    await t.go('/workspace/recovery');
    await t.button(/Restore rows/).click({ timeout: 20000 });
    await t.button(/^Bookings/).last().click();
    await t.page.getByText('BK-2026-2031').click({ timeout: 8000 });
    await t.page.getByText('BK-2026-2032').click();
    const top = t.page.getByText('Open sandboxes', { exact: true });
    return { loc: top.locator('xpath=..'), pad: 12 };
  },

  // ---- AI ----
  'admin-ai-profile.png': async (t) => {
    await t.fake(/\/api\/ai-builder\/assistant\/profile/, { ...(await t.get('/api/ai-builder/assistant/profile')), industry: 'service',
      about: 'We rent building machines to small builders and councils. The office takes bookings, drivers deliver in the morning, and the workshop checks every machine that comes back.',
      glossary: [{ term: 'Wet hire', meaning: 'Rental with a driver' }, { term: 'Off-hire', meaning: 'The customer reports that the machine can be collected' }],
      data_hints: 'Open damage: table Service orders, Status is not Done, Kind is Damage repair.\nUnpaid invoices: table Invoices, Status is Issued or Overdue.' });
    await t.size(1440, 1500);
    await t.go('/workspace/ai');
    const b = t.button('Save profile');
    await b.waitFor({ timeout: 20000 });
    return { loc: b.locator('xpath=ancestor::div[contains(@class,"shadow-sm")][1]'), pad: 12 };
  },

  'admin-ai-proposal.png': async (t) => {
    const page = await t.get('/api/page-config/nf_invoices');
    const first = page.views[0].sections[0].body;   // a shorter page, so that the buttons fit
    first.layout = first.layout.filter((w) => w.views?.[0]?.name === 'Invoices').map((w) => ({ ...w, y: 0 }));
    page.views[0].sections.splice(1);
    await t.fake(/\/api\/page-config\/nf_invoices/, page);
    const gross = await fieldId(t, 'Invoices', 'Gross'), status = await fieldId(t, 'Invoices', 'Status');
    const after = JSON.parse(JSON.stringify(page)), sec = after.views[0].sections[0], items = sec.body.layout;
    for (const w of items) w.y += 6;
    const tile = (id, x, title, description, aggregation, field, color) => items.unshift({ id, type: 'stat', x, y: 0, w: 8, h: 6, config: { tableId: String(t.tableNamed('Invoices').id), field, aggregation,
      filters: { logicalOperator: 'and', conditions: [{ id: 'f1', type: 'condition', field: status, fieldUidt: 'SingleSelect', operator: 'equal', value: 'Overdue', _fieldLabel: 'Status' }] },
      onClick: { action: 'filtered_list' }, colorRules: [{ id: 'otherwise', operator: 'otherwise', color, applyBg: true }], title, description, frameStyle: 'border', decimals: 0 } });
    tile('w_new1', 0, 'Overdue invoices', 'Status: Overdue', 'count_records', '', '#ef4444');
    tile('w_new2', 8, 'Overdue amount', 'Gross, status Overdue', 'sum', gross, '#ef4444');
    const id = 'prp_5b21c07d9a44', at = day(0, 'T07:40:00+00:00');
    const row = { id, source: 'mcp', token_id: null, instance: 'Claude', created_by: 'thomas.reed@northfield.example', created_at: at, summary: 'Two tiles above the invoice list: how many invoices are overdue and how much money that is.',
      risk: 'medium', status: 'proposed', status_at: at, status_by: null, reject_reason: null, ops_count: 1, page_ids: ['nf_invoices'], error: null, superseded_by: null, stale: false, freshness: null };
        await t.fake(new RegExp(`/api/ai-builder/proposals/${id}$`), { ...row, dropped: [], inverse_ops: null, backup: null, notes: [], ownedByCaller: false,
      proposal: { summary: row.summary, risk: 'medium', ops: [{ kind: 'page.save', endpoint: '/api/page-config/nf_invoices', target: { pageId: 'nf_invoices', baseRev: 0 }, payload: after }] },
      description: [{ kind: 'page.save', icon: 'page', text: 'Page "Invoices" → section "Invoices": adds stat tile "Overdue invoices", stat tile "Overdue amount"', pageId: 'nf_invoices', pageTitle: 'Invoices',
        marks: { added: ['w_new1', 'w_new2'], removed: [], changed: [sec.id] } }] });
    await t.fake(new RegExp(`/api/ai-builder/proposals/${id}/overlaps`), { proposal_id: id, overlaps: [], covered: false });
    await t.size(1440, 1500);
    await t.go('/ai-proposals/' + id);
    const body = t.page.locator('[data-ai-proposal]');
    await t.button('Apply to draft').waitFor({ timeout: 25000 });
    await t.page.waitForTimeout(4000);
    return { loc: body, pad: 0 };
  },

  // ---- the assistant ----
  'admin-assistant-ask.png': async (t) => {
    const d = t.tableNamed('Deliveries').id;
    await assistant(t, { title: 'Deliveries on Monday', messages: [
      { role: 'user', text: 'Which deliveries go out on Monday?' },
      { role: 'assistant', text: `Two deliveries are planned for Monday, ${day(2)}:\n\n- [DL-2026-0906](/nf_bookings/r/${d}/8/rl_default) at 12:00, Carl-Schurz-Strasse 2, 13597 Berlin\n`
        + `- [DL-2026-0908](/nf_bookings/r/${d}/10/rl_default) at 14:00, Breite Strasse 24, 13187 Berlin\n\nDaniel Kraus drives both.`, proposals: [] }] });
    await t.size(1440, 620);
    await t.page.getByText('DL-2026-0908').first().waitFor({ timeout: 25000 });
    return null;
  },
  'admin-assistant-change.png': async (t) => {
    const b = t.tableNamed('Bookings').id, id = 'prp_77ad01c93e10';
    const p = { id, status: 'proposed', summary: 'Set booking BK-2026-2003 to Returned', risk: 'low', preview_url: `/ai-proposals/${id}`, kind: 'data', will: [],
      changes: [{ action: 'update', table: 'Bookings', record: 'BK-2026-2003', link: `/nf_bookings/r/${b}/5/rl_default`, fields: [{ field: 'Status', was: 'Out', will: 'Returned' }] }] };
    await t.fake(new RegExp(`/api/ai-builder/proposals/${id}$`), { ...p, source: 'assistant', created_at: day(0, 'T08:00:00+00:00'), stale: false, proposal: { ops: [] } });
    await assistant(t, { title: 'Booking returned', messages: [
      { role: 'user', text: 'Lakeside Council brought the machine back. Set booking BK-2026-2003 to Returned.' },
      { role: 'assistant', text: 'I prepared the change. Please check it and press Apply.', proposals: [p] }] });
    const card = t.page.locator('[data-assistant-data-proposal]');
    await card.waitFor({ timeout: 25000 });
    await t.size(1440, 480);
    return card.locator('xpath=ancestor::*[.//*[@data-assistant-usage]][1]');
  },
  'admin-assistant-table.png': async (t) => {
    const status = await fieldId(t, 'Invoices', 'Status'), gross = await fieldId(t, 'Invoices', 'Gross'), due = await fieldId(t, 'Invoices', 'Payment due');
    const cfg = await t.get('/api/page-config/nf_invoices');
    const tc = cfg.views[0].sections[0].body.layout.find((w) => w.views?.[0]?.name === 'Invoices').views[0].typeConfig;
    Object.assign(tc, { userFilterButton: true, allowSavedFilters: true });
    await t.fake(/\/api\/page-config\/nf_invoices/, cfg);
    const cond = (field, fieldUidt, operator, value) => ({ id: field, type: 'condition', field, fieldUidt, operator, value });
    await t.fake(/\/api\/ai\/operator$/, { conditions: [cond(status, 'SingleSelect', 'equal', 'Overdue'), cond(due, 'Date', 'lt', DAY.slice(0, 8) + '01')], logicalOperator: 'and', mode: 'replace',
      sort: [{ fieldId: gross, desc: true }], group: [], columns: [], explanation: 'Overdue invoices due before December, largest amount first', dropped: [], rawQuery: '' });
    await t.mode('live');
    await t.go('/nf_invoices');
    await t.page.getByTitle('Describe what you want to see').first().click({ timeout: 25000 });
    const box = t.page.getByPlaceholder(/^Describe what you want to see/);
    await box.fill('overdue invoices from before December, largest amount first');
    await t.button('Ask').click();
    const menuBox = box.locator('xpath=ancestor::*[@data-dropdown-keep][1]');
    await menuBox.getByText('Proposed view').waitFor({ timeout: 8000 });
    return { loc: menuBox, pad: 44 };
  },

  // ---- automations ----
  'auto-editor-graph.png': async (t) => {
    const f = await flow(t);
    return editor(t, { nodes: [f.trigger, f.router, f.create], graph: f.graph, view: 'graph', size: [1440, 760] });
  },
  'auto-generate.png': async (t) => {
    const f = await flow(t);
    await t.fake(/\/api\/automations$/, { automations: [], appId: 7, integrationId: 3 });
    await t.fake(/\/api\/automations\/generate$/, { notes: [], spec: { name: 'Inspect the machine after a return',
      trigger: { type: f.trigger.type, tableId: f.bookings, tableName: 'Bookings' }, actions: [], elseActions: [],
      branches: [{ label: 'Returned', formula: f.returned.replace('501', '{{trigger}}'), actions: [{ type: 'local_baserow_create_row', tableId: f.damage, tableName: 'Service orders', rowId: null,
        mappings: [{ fieldId: num(f.d.Equipment), fieldName: 'Equipment', value: { text: f.machine.replace('501', '{{trigger}}'), formula: true } }, { fieldId: num(f.d.Kind), fieldName: 'Kind', value: { text: 'Interval service', formula: false } },
          { fieldId: num(f.d.Status), fieldName: 'Status', value: { text: 'Planned', formula: false } }] }] }] } });
    await t.mode('design');
    await t.go('/workspace/automations');
    await t.button('Generate with AI').first().click({ timeout: 20000 });
    const text = t.page.getByPlaceholder(/^Describe the automation/);
    await text.fill('When the status of a booking changes to Returned, create an interval service for the same machine in Service orders.');
    await t.page.getByRole('button', { name: 'Generate', exact: true }).click();
    await t.button('Create draft').waitFor({ timeout: 8000 });
    return text.locator('xpath=ancestor::*[contains(@class,"shadow-modal")][1]');
  },
  'auto-trigger-menu.png': async (t) => {
    const box = await editor(t, { nodes: [], graph: {}, size: [1000, 520] });
    await t.button('Add trigger').click();
    await t.page.getByText('Periodic trigger').waitFor();
    return box;
  },
  'auto-trigger-periodic.png': async (t) => {
    await editor(t, { name: 'Morning reminder', nodes: [{ id: 501, type: 'periodic', label: '', service: { type: 'periodic', interval: 'DAY', hour: 7, minute: 30 } }], graph: { 0: 501 } });
    return { loc: stepCard(t, 'Periodic trigger'), pad: 9 };
  },
  'auto-trigger-http.png': async (t) => {
    await editor(t, { name: 'Order from the web shop', nodes: [{ id: 501, type: 'http_trigger', label: '', service: { type: 'http_trigger', uid: '6f1d2c84-93ab-4e07-b5d1-2a7c90e4f318' } }], graph: { 0: 501 } });
    await t.page.getByText(/6f1d2c84/).or(t.page.locator('input[value*="6f1d2c84"]')).first().waitFor({ timeout: 8000 });
    return { loc: stepCard(t, 'HTTP trigger'), pad: 9 };
  },
  'auto-test-run.png': async (t) => {
    const f = await flow(t);
    const run = (id, at, test) => ({ id, status: 'success', message: '', started_on: at + ':02.100Z', completed_on: at + ':03.400Z', is_test_run: test, event_payload: f.payload,
      node_histories: [[f.trigger, 'Rows are updated', f.payload], [f.router, 'Router', { edge: { label: 'Returned' } }], [f.create, 'Create a row', { id: 41, order: '41.00000000000000000000', Order: 'SO-2026-0291', Status: 'Planned' }]]
        .map(([n, label, result], i) => ({ id: id * 10 + i, node: n.id, node_type: n.type, node_label: label, parent_node_id: null, iteration: null, status: 'success', message: '', result, started_on: at + ':02.100Z', completed_on: at + ':02.600Z' }))
        .map((h) => ({ ...h, result: JSON.stringify(h.result) })) });
    const box = await editor(t, { nodes: [f.trigger, f.router, f.create], graph: f.graph, view: 'graph', size: [1440, 800], history: [run(88, day(0, 'T07:58'), true)] });
    await box.locator('select').first().selectOption('88');
    await box.locator('.react-flow__node').filter({ hasText: 'Rows are updated' }).first().click();
    await box.getByText('This run').waitFor({ timeout: 8000 });
    return box;
  },
  'auto-run-history.png': async (t) => {
    const f = await flow(t);
    const ok = (id, at) => ({ id, status: 'success', message: '', started_on: at + ':10.000Z', completed_on: at + ':11.300Z', is_test_run: false, event_payload: f.payload, node_histories: [] });
    const at = day(0, 'T06:12'), why = '502 Bad Gateway';
    const call = { id: 505, type: 'http_request', label: '', service: { type: 'http_request', http_method: 'POST', url: formula("'https://www.example.com/hooks/booking'"), headers: [], body_type: 'none' } };
    const step = (i, n, label, status, message, ms) => ({ id: 900 + i, node: n.id, node_type: n.type, node_label: label, parent_node_id: null, iteration: null, status, message, result: null, started_on: at + ':20.000Z', completed_on: `${at}:20.${ms}Z` });
    const bad = { id: 93, status: 'error', message: why, started_on: at + ':20.000Z', completed_on: at + ':20.900Z', is_test_run: false,
      event_payload: { results: [{ id: 14, Number: 'BK-2026-2012', Status: { id: 4, value: 'Returned' } }], has_next_page: false },
      node_histories: [step(0, f.trigger, 'Rows are updated', 'success', '', 120), step(1, f.create, 'Create row', 'success', '', 240), step(2, call, 'HTTP request', 'error', why, 780)] };
    await automation(t, { nodes: [f.trigger, f.create, call], graph: { 0: 501, 501: { next: { '': [503] } }, 503: { next: { '': [505] } }, 505: {} }, history: [ok(95, day(0, 'T07:31')), bad, ok(91, day(-1, 'T13:05'))], counts: [26, 1] });
    await t.size(1000, 900);
    await openRow(t);
    await t.button('History').first().click();
    const win = t.page.getByText('Run history', { exact: true }).locator('xpath=ancestor::*[contains(@class,"shadow-modal")][1]');
    await win.getByText(/· error$/).first().click({ timeout: 8000 });
    await win.getByText('Triggered by').waitFor();
    return win;
  },
  'auto-action-menu.png': async (t) => {
    const f = await flow(t);
    const box = await editor(t, { nodes: [f.trigger], graph: { 0: 501 }, size: [1000, 980] });
    await t.button('Add action').click();
    await t.page.getByText('Iterate on items').waitFor();
    return box;
  },
  'auto-action-create.png': async (t) => {
    const f = await flow(t);
    await editor(t, { nodes: [f.trigger, f.create], graph: { 0: 501, 501: { next: { '': [503] } } }, size: [1000, 1300] });
    return { loc: stepCard(t, 'Create row'), pad: 9 };
  },
  'auto-action-list.png': async (t) => {
    const f = await flow(t), inv = t.tableNamed('Invoices').id;
    await editor(t, { name: 'Remind about overdue invoices', size: [1000, 1300], graph: { 0: 501, 501: { next: { '': [504] } } }, nodes: [
      { id: 501, type: 'periodic', label: '', service: { type: 'periodic', interval: 'DAY', hour: 7, minute: 30 } },
      { id: 504, type: 'local_baserow_list_rows', label: '', service: { type: 'local_baserow_list_rows', table_id: inv, filter_type: 'AND', search_query: formula("''"),
        filters: [{ id: 1, field: num(f.i.Status), type: 'single_select_equal', value: formula("'Overdue'"), value_is_formula: true }] } }] });
    return { loc: stepCard(t, 'List rows'), pad: 9 };
  },
  'auto-action-http.png': async (t) => {
    const f = await flow(t);
    await editor(t, { name: 'Tell the web shop', size: [1000, 1300], graph: { 0: 501, 501: { next: { '': [505] } } }, nodes: [f.trigger,
      { id: 505, type: 'http_request', label: '', service: { type: 'http_request', http_method: 'POST', url: formula("'https://www.example.com/hooks/booking'"), headers: [{ key: 'X-Source', value: formula("'Northfield Rentals'") }],
        query_params: [], form_data: [], timeout: 30, body_type: 'json', body_content: formula(`concat('{"booking": "', ${f.row('Number')}, '", "status": "returned"}')`) } }] });
    return { loc: stepCard(t, 'HTTP request'), pad: 9 };
  },
  'auto-action-email.png': async (t) => {
    const f = await flow(t);
    await mail(t, f);
    return { loc: stepCard(t, 'Send email'), pad: 9 };
  },
  'auto-router.png': async (t) => {
    const f = await flow(t);
    const check = { ...f.create, label: 'Create a check', service: { ...f.create.service, field_mappings: f.create.service.field_mappings.slice(0, 2) } };
    await editor(t, { nodes: [f.trigger, f.router, check], graph: f.graph, size: [1000, 1800] });
    return { loc: stepCard(t, 'Conditional branches'), pad: 9 };
  },
  'auto-formula-variables.png': async (t) => {
    const f = await flow(t);
    await mail(t, f, ', thank you for your booking. Our team checked the machine after the return and found no damage. '
      + 'We will send the invoice to this address within two days. If you need the same machine again, please answer this mail or call our office. '
      + 'We are open from Monday to Friday, from seven in the morning to five in the afternoon, and on Saturday until noon. '
      + 'New this month: two scissor lifts, a mini excavator and a trailer for small loads. '
      + 'You find the prices and the free dates on our website, or ask for our list. Thank you for working with us. Your team at Northfield Rentals');
    const card = stepCard(t, 'Send email');
    await card.getByText('Variables', { exact: true }).nth(1).click();
    await t.page.getByText('Operators', { exact: true }).last().waitFor({ timeout: 5000 });
    return { loc: card, pad: 9 };
  },
  // T2382: the live health window of developers. The numbers are made up: the real ones carry the names of real clients.
  'admin-server-stats.png': async (t) => {
    const now = Math.floor(Date.now() / 1000);
    const me = await t.get('/api/auth/me');
    await t.fake(/\/api\/auth\/me$/, { ...me, developer: true, is_dev_tenant: true });
    await t.fake(/\/panel\/dev-stats/, (real) => ({
      ...real, uptime_s: 3 * 3600 + 420,
      http: { ...real.http, in_flight: 2, in_flight_hw: 9, rps_now: 4, rps_60: 3.2, total: 18420, s4xx: 31, s5xx: 0,
        latency: { ...(real.http && real.http.latency), n: 640, p50: 38, p95: 210, p99: 480, idle_p50: 31, max: 1900, window_s: 300 } },
      pool: { ...real.pool, in_use: 3, max: 20, high_water: 7, checkouts: 51234, waited: 0, wait_ms_max: 0, exhausted: 0, since: now - 10000 },
      loop: { lag_ms: 2, lag_max_ms: 38, spikes: [] },
      tenants: [
        { tenant: 'northfield', total: 11800, e4: 12, e5: 0, in_flight: 1, sse: 3, avg_ms: 44, p95_ms: 190, max_ms: 1500, last_ago_s: 2 },
        { tenant: 'demo', total: 5200, e4: 9, e5: 0, in_flight: 0, sse: 1, avg_ms: 51, p95_ms: 240, max_ms: 1900, last_ago_s: 14 },
        { tenant: '-', total: 1420, e4: 10, e5: 0, in_flight: 0, sse: 0, avg_ms: 8, p95_ms: 22, max_ms: 120, last_ago_s: 1 },
      ],
      slow_endpoints: [
        { path: '/api/baserow/tables/{id}/rows/query', count: 4210, err5: 0, avg_ms: 61, max_ms: 1900, avg_conc: 1.2 },
        { path: '/api/baserow/widget-aggregate/multi', count: 2980, err5: 0, avg_ms: 47, max_ms: 820, avg_conc: 1.4 },
        { path: '/api/page-config/{id}', count: 1230, err5: 0, avg_ms: 33, max_ms: 410, avg_conc: 1 },
      ],
      errors: [
        { ts: now - 410, status: 404, tenant: 'northfield', method: 'GET', path: '/api/files/old-link', ms: 9 },
        { ts: now - 2600, status: 401, tenant: '-', method: 'GET', path: '/api/auth/me', ms: 4 },
      ],
    }));
    await t.size(1700, 1100);
    await t.mode('live');
    await t.go('/nf_dashboard');
    await t.page.locator('[data-app-topbar]').first().waitFor({ timeout: 25000 });
    await t.page.locator('button[title^="Server stats"]').first().click({ timeout: 15000 });
    const win = t.page.getByText('Slow endpoints (by total time)').first().locator('xpath=ancestor::div[contains(@class,"shadow")][1]');
    await win.waitFor({ timeout: 15000 });
    return win;
  },
};
