// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/undoLabels.js — T1279: ONE place that turns an undo step into words.
//
// Before this file every step was labelled with a bare VERB at the call site
// ("Edit settings", "Move/resize", "Delete row"). A verb with no object is
// unreadable in a series: eight consecutive "Edit settings" rows describe eight
// different edits to possibly different widgets, and the person about to press
// Ctrl+Z cannot tell which one comes back. So a label here is always
// verb + object, and for a settings change the verb is replaced by the AREA that
// actually changed (Columns / Filter / Height…), derived by diffing the widget
// before and after.
//
// Import discipline: this module imports nothing but utils/cellText (itself a
// leaf). It is pulled in by usePageEditor, undoStore and the row hooks -- i.e.
// all three undo layers -- so an import back into any state/ or widgets/ module
// would close a cycle across the whole editor (T791: a cycle is one module-level
// eager read away from a blank page). That is also why the widget type falls
// back to a humanised string here instead of reading widgets/registry.
import cellText from './cellText';

const clean = (v) => String(v ?? '').trim();

/** 'section_header' -> 'Section header'; the registry's own label, without importing it. */
export function humanType(type) {
  const t = clean(type);
  if (!t) return 'widget';
  if (t === 'data') return 'Table';
  const s = t.replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** What the designer calls this widget: its title, else the name of its first view, else its type. */
export function widgetName(w) {
  if (!w) return '';
  const c = w.config ?? {};
  return clean(c.title) || clean(c.label) || clean(w.views?.[0]?.name) || humanType(w.type);
}

/**
 * Object phrase for a set of names. One name reads plainly; two are both worth
 * printing; from three on the row would truncate anyway, so it names the first
 * two and counts the rest (the menu puts the FULL list in the row's tooltip).
 */
export function namesPhrase(names) {
  const list = (names ?? []).map(clean).filter(Boolean);
  if (!list.length) return '';
  if (list.length <= 2) return list.join(', ');
  return `${list[0]}, ${list[1]} +${list.length - 2}`;
}

/** Normalise whatever a call site passed as a label into { label, op }. */
export function stepMeta(label, fallback = 'Edit') {
  if (label && typeof label === 'object') return { label: clean(label.label) || fallback, op: label.op || null };
  return { label: clean(label) || fallback, op: null };
}

// ---------------------------------------------------------------- widget diff
// Which named area of a widget a key belongs to. ONE base map, because a widget
// keeps the same settings in two places depending on its age and type (a plain
// widget's `config`, an envelope view's `typeConfig`) -- two maps would drift.
// Only the genuinely path-dependent keys are overridden below: `group` is a
// chart's dimension on a config and the view's group-by everywhere else.
const AREA_BASE = {
  title: 'Title', titleMode: 'Title', titleIcon: 'Title', headingSize: 'Title', align: 'Title',
  textSize: 'Title', descriptionMode: 'Title', descriptionIcon: 'Title',
  bgColor: 'Appearance', frameStyle: 'Appearance', colors: 'Appearance', selectStyle: 'Appearance',
  valueLayout: 'Appearance',   // T2031 multi-select chips: side by side | stacked
  valueAlign: 'Appearance', size: 'Appearance', cardSize: 'Appearance', photoFit: 'Appearance', eventSize: 'Appearance',
  bottomGap: 'Appearance', zoom: 'Appearance',
  autoHeight: 'Height', heightCap: 'Height', heightMode: 'Height', fillPage: 'Height',
  rowHeight: 'Row height', pageSize: 'Row height',
  filters: 'Filter', developerFilter: 'Filter', linkFilter: 'Filter', userFilter: 'User filters',
  userTabs: 'Filter tabs', allTab: 'Filter tabs', userTabsEnabled: 'Filter tabs',
  userDropdowns: 'Filter tabs', userDropdownsEnabled: 'Filter tabs', defaultTabId: 'Filter tabs',
  columns: 'Columns', colOrder: 'Columns', columnOrder: 'Columns', colWidths: 'Columns',
  visibleFields: 'Columns', customLabel: 'Columns',
  sort: 'Sorting', setupSort: 'Sorting', allowSort: 'Sorting',
  grouping: 'Grouping', groupChips: 'Grouping', group: 'Grouping',
  buttons: 'Buttons', colorRules: 'Colours',
  onClick: 'Interactions', clickToRecords: 'Interactions', statJump: 'Interactions',
  allowOpenRecord: 'Interactions', allowDrag: 'Interactions', allowDragEdit: 'Interactions',
  allowEnlarge: 'Interactions', allowCollapse: 'Interactions', defaultCollapsed: 'Interactions',
  selectMode: 'Interactions', drillWidthPx: 'Interactions',
  visibleTo: 'Permissions', ownerOnly: 'Permissions', hideForOwner: 'Permissions', permissions: 'Permissions',
  roleAccess: 'Permissions', editable: 'Permissions', locked: 'Permissions',
  tableId: 'Data source', databaseId: 'Data source', listTable: 'Data source',
  src: 'Data source', srcMode: 'Data source', recordSource: 'Data source', pinnedRowId: 'Data source',
  field: 'Value', aggregation: 'Value', decimals: 'Value', multiAgg: 'Value', stat: 'Value',
  progressMode: 'Value', metrics: 'Value',
  chartType: 'Chart', x: 'Chart', y: 'Chart', y2: 'Chart', y2Type: 'Chart', stacking: 'Chart',
  legend: 'Chart', orientation: 'Chart', barColor: 'Chart', xLabelAngle: 'Chart',
  slot1FieldId: 'Card fields', slot2Fields: 'Card fields', hitFields: 'Card fields', photoFieldId: 'Card fields',
  photoSide: 'Card fields', titleFieldId: 'Card fields', labelImageSide: 'Card fields',
  attachDisplayMode: 'Card fields', attachmentDisplayMode: 'Card fields',
  attachShowFileName: 'Card fields', attachAllowExpand: 'Card fields', attachUserSwitch: 'Card fields',
  dateFieldId: 'Fields', startFieldId: 'Fields', endFieldId: 'Fields',
  stackFieldId: 'Fields', swimlaneFieldId: 'Fields',
  defaultMode: 'Display', defaultScale: 'Display', defaultCustomDays: 'Display',
  defaultCustomWeeks: 'Display', defaultWeekendMode: 'Display',
  // A pivot keeps its whole vertical axis under one key, written by TWO chapters
  // of the setup (Grouping and Display). A flat map would have to pick one and be
  // wrong in the other, so this one key is read a level deeper.
  rows: { group: 'Grouping', '*': 'Rows' },
  levels: 'Levels', manualOrderId: 'Manual order',
  recordLayoutId: 'Record layout', recordSectionId: 'Record layout',
  addFormId: 'Forms', publicLinkFormId: 'Forms', defaultValue: 'Default value', required: 'Forms',
  linkDisplay: 'Link display', linkMiniatureConfig: 'Link display', aiSuggest: 'Link display', addLinked: 'Link + New',
  visibleWhen: 'Visibility rule', visibleWhenMode: 'Visibility rule',
  description: 'Description', print: 'Print', pdf: 'Print', exportFilename: 'Print',
  allowCopyLink: 'Print', aiExtract: 'AI extract', envelope: 'Views',
};
const AREA_CONFIG = { ...AREA_BASE, group: 'Chart' };   // a chart groups its bars; a view groups its rows
const AREA_TC = AREA_BASE;
const AREA_VIEW = {
  visibleFields: 'Columns', sort: 'Sorting', group: 'Grouping', userFilter: 'User filters',
  name: 'View name', type: 'View type',
};
const AREA_SHARED = {
  developerFilter: 'Filter', permissions: 'Permissions', tableId: 'Data source', databaseId: 'Data source',
};

/** Icon key the history menu draws for a step. Area names map to their own glyph. */
export const AREA_OP = {
  Columns: 'columns', Filter: 'filter', 'User filters': 'filter', 'Filter tabs': 'filter',
  Sorting: 'sort', Grouping: 'group', Height: 'height', 'Row height': 'height',
  Buttons: 'buttons', Colours: 'colors', Permissions: 'permissions', 'Data source': 'data',
  Title: 'title', Appearance: 'appearance', Print: 'print', Interactions: 'interactions',
  Value: 'value', Chart: 'chart', Levels: 'levels', 'Record layout': 'layout',
  Description: 'description', 'View name': 'view', 'View type': 'view',
  'Card fields': 'columns', 'AI extract': 'ai', Settings: 'settings', Rows: 'rows',
  Fields: 'columns', Display: 'appearance', 'Manual order': 'sort', Forms: 'layout',
  'Default value': 'value', 'Link display': 'layout', 'Visibility rule': 'permissions', Views: 'view',
};

const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

const collectKeys = (before, after, map, out) => {
  const b = before ?? {}, a = after ?? {};
  new Set([...Object.keys(b), ...Object.keys(a)]).forEach(k => {
    if (same(b[k], a[k])) return;
    const m = map[k];
    // A nested map means the key holds several areas at once (see `rows`): name
    // the sub-keys that actually differ, and fall back to its '*' entry.
    if (m && typeof m === 'object') {
      const sub = new Set();
      collectKeys(b[k], a[k], m, sub);
      sub.forEach(x => out.add(x === null ? (m['*'] ?? null) : x));
      if (!sub.size) out.add(m['*'] ?? null);
      return;
    }
    out.add(m ?? null);
  });
};

/**
 * Which area(s) of a widget changed. Returns a human area name, two joined, or
 * 'Settings' when the change is broader than two areas / lands on a key no map
 * knows -- deliberately vague rather than wrong.
 */
export function widgetArea(before, after) {
  if (!before || !after) return null;
  const areas = new Set();
  collectKeys(before.config, after.config, AREA_CONFIG, areas);
  collectKeys(before.shared, after.shared, AREA_SHARED, areas);
  if (!same(before.viewAccess, after.viewAccess)) areas.add('Permissions');
  const bv = before.views ?? [], av = after.views ?? [];
  if (bv.length !== av.length) areas.add('Views');
  for (let i = 0; i < Math.max(bv.length, av.length); i++) {
    collectKeys(bv[i], av[i], AREA_VIEW, areas);
    collectKeys(bv[i]?.typeConfig, av[i]?.typeConfig, AREA_TC, areas);
  }
  areas.delete('View type');                       // rides along with typeConfig resets
  const named = [...areas].filter(Boolean);
  if (!named.length) return areas.size ? 'Settings' : null;
  if (named.length === 1) return named[0];
  if (named.length === 2) return named.join(', ');
  return 'Settings';
}

/**
 * Label for "this widget's settings changed": the AREA, then which widget.
 *
 * The name comes from BEFORE the edit. Measured on the beta: renaming a widget
 * types one character at a time, config-kind steps coalesce into one burst, and
 * the burst keeps the FIRST push's label -- so naming the widget by its new
 * title produced "Title — T" for a rename to "T1031 Pivot verify". The name the
 * person recognises is the one the widget had when they started editing.
 */
export function widgetEditStep(before, after) {
  const area = widgetArea(before, after) || 'Settings';
  const name = widgetName(before) || widgetName(after);
  return { label: name ? `${area} — ${name}` : area, op: AREA_OP[area] ?? 'settings' };
}

/** "Deleted A, B +2" — the batch form; `full` carries the untruncated list for the tooltip. */
export function batchStep(verb, names, op) {
  const list = (names ?? []).filter(Boolean);
  return { label: `${verb} ${namesPhrase(list)}`.trim(), op, full: list.length > 2 ? list.join(', ') : null };
}

// -------------------------------------------------------------- layout lookup
const viewOf = (cfg, viewId) => (cfg?.views ?? []).find(v => v.id === viewId) ?? null;

/** The widget array a page op targets: a section's body layout, else the view's own. */
export function layoutOf(cfg, viewId, sectionId = null) {
  const v = viewOf(cfg, viewId);
  if (!v) return [];
  if (sectionId) {
    const sec = (v.sections ?? []).find(s => s.id === sectionId);
    return sec?.body?.kind === 'composer' ? (sec.body.layout ?? []) : [];
  }
  if (v.layout) return v.layout;
  return (v.sections ?? []).flatMap(s => (s.body?.kind === 'composer' ? (s.body.layout ?? []) : [s.body?.widget]).filter(Boolean));
}

/** Find one widget anywhere in a view (own layout, any section, full-bleed body). */
export function findWidget(cfg, viewId, widgetId) {
  return layoutOf(cfg, viewId).find(w => w?.id === widgetId) ?? null;
}

/** Names of the listed widget ids, in layout order. */
export function widgetNames(cfg, viewId, ids, sectionId = null) {
  const set = new Set(ids ?? []);
  return layoutOf(cfg, viewId, sectionId).filter(w => set.has(w?.id)).map(widgetName);
}

/** Title of a section, else a positional fallback ("Section 2"). */
export function sectionName(cfg, viewId, sectionId) {
  const secs = viewOf(cfg, viewId)?.sections ?? [];
  const i = secs.findIndex(s => s.id === sectionId);
  if (i < 0) return '';
  return clean(secs[i].header?.title) || `Section ${i + 1}`;
}

/**
 * Drag/resize label. The grid hands back the WHOLE layout on mouse-up, so which
 * widgets actually moved is a diff, not an argument -- and whether it was a move
 * or a resize is the difference between (x,y) and (w,h) changing.
 */
export function movedStep(beforeLayout, afterLayout) {
  const by = new Map((beforeLayout ?? []).map(w => [w.id, w]));
  const moved = [], resized = [];
  (afterLayout ?? []).forEach(w => {
    const b = by.get(w.id);
    if (!b) return;
    if (b.w !== w.w || b.h !== w.h) resized.push(widgetName(b));
    else if (b.x !== w.x || b.y !== w.y) moved.push(widgetName(b));
  });
  if (resized.length) return { label: `Resized — ${namesPhrase(resized)}`, op: 'resize' };
  if (moved.length) return { label: `Moved — ${namesPhrase(moved)}`, op: 'move' };
  return { label: 'Move/resize', op: 'move' };
}

/**
 * Label factory for "settings of THIS widget changed". Deferred on purpose: the
 * area can only be named once both sides exist, and updateConfig hands the label
 * (before, after) after it has computed the new config.
 */
export function widgetEditLabel(viewId, widgetId) {
  return (before, after) => widgetEditStep(findWidget(before, viewId, widgetId), findWidget(after, viewId, widgetId));
}

// ------------------------------------------------------------------ row identity
/**
 * How a row is named in a step: the value of the FIRST column of the grid, which
 * is what the person sees as the record's identity (the primary field in every
 * default view). dataKeys are the row's own payload keys, in column order.
 */
export function rowTitle(row, dataKeys) {
  if (!row) return '';
  for (const k of dataKeys ?? []) {
    const t = clean(cellText(row[k]));
    if (t) return t.length > 40 ? `${t.slice(0, 39)}…` : t;
  }
  return '';
}

/** "Deleted row X" / "Deleted 4 rows" — with the identity when we have it. */
export function rowsStep(verb, titles, count, op) {
  const phrase = namesPhrase(titles);
  if (count === 1) return { label: phrase ? `${verb} row ${phrase}` : `${verb} row`, op };
  return { label: phrase ? `${verb} ${count} rows: ${phrase}` : `${verb} ${count} rows`, op };
}
