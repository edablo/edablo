// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2396 S9 -- the day and the company every product picture shows: Northfield Rentals on
 * the tenant demo-rental, seeded with DEMO_TODAY. Used by capture.cjs and every recipe, so
 * one date stands on all pictures; a date in a recipe is an offset from it, never a literal.
 */
const DAY = process.env.DEMO_TODAY || '2026-12-19';
/** The pinned moment: ten in the morning. */
const NOW = new Date(`${DAY}T10:00:00+01:00`);

/** The date `n` days from the pinned day, with `rest` after it: day(-2, 'T07:15:00Z'). */
const day = (n = 0, rest = '') => new Date(Date.parse(`${DAY}T00:00:00Z`) + n * 864e5).toISOString().slice(0, 10) + rest;

/**
 * Stand-ins: widgets the product has and the demo company does not use. They are built
 * from the company's own tables and added to a page in this browser only -- the tenant is
 * not changed, and the whole-page pictures show the pages as they are (standIns.on = false).
 */
const OWN = ['nf_route', 'nf_myday'];
const standIns = { on: true, pages: {} };

/** `get` reads the API of the signed-in demo. Call once, before the pages are read. */
async function prepareStandIns(get) {
  const tables = (await get('/api/baserow/tables')).tables;
  const T = {}, F = {};
  for (const name of ['Bookings', 'Equipment', 'Invoices', 'Handovers', 'Service orders', 'Deliveries', 'Work order parts', 'Employees']) {
    T[name] = String(tables.find((x) => x.title === name).id);
    const f = await get(`/api/baserow/tables/${T[name]}/fields`);
    F[name] = Object.fromEntries((f.fields || f.list || f).map((x) => [x.title, 'field_' + String(x.id).replace('field_', '')]));
  }
  const none = { logicalOperator: 'and', conditions: [] };
  const deliveries = (await get('/api/page-config/nf_deliveries')).views[0].sections[0].body.layout.find((w) => w.views?.[0]?.type === 'route');
  let n = 0;
  const widget = (type, h, config) => ({ id: `w_standin_${++n}`, type, x: 0, y: 0, w: 24, h, config });
  const data = (table, type, name, h, typeConfig, more = {}, only = []) => ({ ...widget('data', h, {}), _v: 2,
    shared: { databaseId: 'baserow', tableId: T[table], developerFilter: { logicalOperator: 'and', conditions: only.map(([name, uidt, operator, value], i) => ({ id: `only${i}`, type: 'condition', field: F[table][name], fieldUidt: uidt, operator, value, _fieldLabel: name })) }, permissions: {} },
    views: [{ viewId: `v_standin_${n}`, name, type, userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: { recordLayoutId: 'rl_default', ...typeConfig }, ...more }],
    viewAccess: { enabledTypes: [type], defaultViewId: `v_standin_${n}`, allowUserSwitch: false } });
  const I = F.Invoices, B = F.Bookings, E = F.Equipment, H = F.Handovers, W = F['Work order parts'];
  const parts = ['Number', 'Name', 'Type', 'Quantity', 'Progress [%]', 'State', 'Work order'].map((x) => W[x]);
  const chart = (table, chartType, title, x, y, group, more = {}) => ({ ...widget('chart', 24, { tableId: T[table], chartType, orientation: 'vertical', stacking: 'none', legend: 'bottom',
    title, titleMode: 'visible', headingSize: 'sm', align: 'left', print: true, x: { sort: 'x', order: 'asc', includeEmpty: false, filter: null, ...x }, y, y2: null, group, filters: none, ...more }), w: 12 });
  const tile = (title, description, more) => ({ ...widget('stat', 14, { tableId: T.Invoices, title, description, aggregation: 'sum', field: I.Gross, decimals: 0, dateField: I['Issued on'], dateFieldUidt: 'Date',
    filters: none, frameStyle: 'border', onClick: { action: 'filtered_list' }, colorRules: [{ id: 'otherwise', operator: 'otherwise', color: '#3b82f6', applyBg: true }], ...more }), w: 12 });
  standIns.pages = {
    nf_reports: [
      tile('Revenue: change', 'Month over month', { comparison: { enabled: true, period: 'month', goodDirection: 'up' } }),
      tile('Revenue: trend', 'The last periods', { sparkline: { enabled: true } }),
      chart('Invoices', 'area', 'Invoices per month and status', { fieldId: I['Issued on'], fieldLabel: 'Issued on', dateBucket: 'month' }, { agg: 'sum', fieldId: I.Gross, fieldLabel: 'Gross', label: 'Gross' }, { fieldId: I.Status, fieldLabel: 'Status' }, { stacking: 'standard' }),
      chart('Bookings', 'funnel', 'Bookings by status', { fieldId: B.Status, fieldLabel: 'Status', sort: 'value', order: 'desc' }, { agg: 'count', fieldId: '', fieldLabel: '', label: '' }, null)],
    nf_dashboard: [
      widget('section_header', 4, { title: 'Who changed what', description: 'The last 30 days', headingSize: 'sm' }),
      widget('activity', 18, { title: 'Latest changes', titleMode: 'visible', tableIds: ['Bookings', 'Equipment', 'Handovers', 'Service orders'].map((x) => Number(T[x])),
        window: '30d', limit: 25, showRowEvents: true, recordLayoutId: 'rl_default' })],
    nf_deliveries: [widget('map', 30, { title: 'Deliveries today', titleMode: 'visible', tableId: T.Deliveries, locationFieldId: F.Deliveries['Site address'], labelFieldId: F.Deliveries['Delivery no.'],
      start: deliveries.views[0].typeConfig.start, endMode: 'same', filters: deliveries.shared.developerFilter, recordLayoutId: 'rl_default' })],
    nf_handovers: [data('Handovers', 'list', 'Documents', 24, { slot1FieldId: H.Document, slot2Fields: ['Equipment', 'Customer', 'Return due'].map((x) => ({ fieldId: H[x] })), photoFieldId: H['Customer signature'], allowEnlarge: true },
      { sort: [{ id: H['Handed over on'], desc: true }] })],
    nf_team: [data('Employees', 'record_detail', 'Employee', 60, {}, { }, [['Full name', 'SingleLineText', 'equal', 'Anna Lewis']])],
    nf_structure: [
      data('Equipment', 'tree', 'Tree', 30, { parentFieldId: E['Part of set'], slot1FieldId: E.Name, slot2Fields: [{ fieldId: E['Inventory number'] }, { fieldId: E.State }], startOpen: 'all', showCounts: true }),
      data('Equipment', 'matrix', 'Matrix', 30, { rowFieldId: E.Category, colFieldId: E.Yard, labelFieldId: E.Name, showEmpty: true })],
    nf_attach: [data('Work order parts', 'table', 'Part structure', 30, { colOrder: parts, columns: Object.fromEntries(parts.map((id) => [id, { visible: true }])), hierarchy: { parentFieldId: W.Parent, lead: 'outline' }, fieldFormats: { [W['Progress [%]']]: { progressMode: 'barValue' } } },)],
  };
}

/** Page config and card layouts on their way to the browser: unfolded, with the stand-ins. */
function dressed(url, json) {
  if (standIns.asIs) return json;   // the tutorial films (T2395)
  const id = (/\/api\/page-config\/([a-z0-9_]+)/.exec(url) || [])[1];
  // "My day" and "My route" are shown as their mechanic and driver see them (the demo visitor stands in for both)
  if (OWN.includes(id)) json = JSON.parse(JSON.stringify(json).replaceAll('{{currentUser.email}}', 'demo@northfield.example'));
  const more = standIns.on && standIns.pages[id];
  const sections = json?.views?.[0]?.sections;
  if (more && sections?.length && !sections.some((s) => s.id === 'sec_standins')) {
    let y = 0;
    const layout = more.map((w) => { const at = { ...w, y }; y += w.h; return at; });
    sections.push({ id: 'sec_standins', header: { ...sections[0].header, visible: false, title: '', description: '' }, body: { kind: 'composer', layout: JSON.parse(JSON.stringify(layout)) } });
  }
  return unfolded(json);
}

/** A page or a card as it looks after its folded sections were opened. Most sections of the
 *  demo start folded; a picture of a widget needs the section it stands in. */
function unfolded(json) {
  for (const x of [...(json?.views || []), ...(json?.layouts || [])]) for (const s of x.sections || []) if (s.header) s.header.defaultCollapsed = false;
  return json;
}

module.exports = { DAY, NOW, day, dressed, OWN, standIns, prepareStandIns };
