// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/envelopeMachinery.js
// Shared v2-envelope <-> flat-config machinery for multi-view ('data') widget
// config UIs. Single source of truth (DRY): WidgetConfigPanel (page widgets)
// AND LinkedWidgetConfig (record-layout linked widget) both use these so the
// flat tab components (Columns/Group/Sort/UserFilters/Display/Colors) drive an
// envelope identically. See DESIGN_multi_view.md.

// Reconstruct the flat draft the tabs expect from a view of the v2 envelope.
// Superset of ViewRouter.viewToFlat: always includes empty filters / sort /
// group so the Filter / Sort / Grouping tabs render an empty (not undefined)
// state. Render is unaffected -- viewToFlat drops the same empties.
export function flattenForPanel(widget, idx) {
  const shared = (widget && widget.shared) || {};
  const view = (widget && widget.views && widget.views[idx]) || {};
  const flat = { ...(view.typeConfig || {}) };
  flat.tableId   = shared.tableId;
  flat.filters   = shared.developerFilter || { logicalOperator: 'and', conditions: [] };
  const perm = shared.permissions || {};
  flat.ownerOnly = perm.ownerOnly;
  flat.visibleTo = perm.visibleTo;
  flat.hideForOwner = perm.hideForOwner;   // T697
  flat.frameStyle = shared.frameStyle;
  flat.bgColor    = shared.bgColor;
  flat.print      = shared.print;                 // T45 S3: widget-level print flag
  // T1141: the widget-wide visibility CONDITION. It lives on the widget's own
  // `config` for every widget type -- flat ones write it there, the record rail
  // writes it there, and SectionedCanvas/useSectionStatVisibility reads it there
  // -- so the enveloped widget keeps the same key in the same place rather than
  // inventing a third home. Deliberately NOT view-scoped: the rule hides the
  // WIDGET, so filing it under the active view's typeConfig would give one
  // widget as many contradictory answers as it has views.
  flat.visibleWhen = ((widget && widget.config) || {}).visibleWhen;
  flat.setupSort = Array.isArray(view.sort)  ? view.sort  : [];
  flat.grouping  = Array.isArray(view.group) ? view.group : [];
  return flat;
}

// A drill-down column config (StatTile / Chart `listTable`: columns / colOrder /
// colWidths / fieldFormats) is keyed by FIELD ID, so it is meaningless against a
// different table. Returns what survives a source switch -- nothing but the
// table-agnostic rowHeight. `undefined` when there was no config to begin with,
// so callers can skip the patch entirely.
export function listTableForNewTable(listTable) {
  if (!listTable || typeof listTable !== 'object') return undefined;
  return (listTable.rowHeight != null) ? { rowHeight: listTable.rowHeight } : {};
}

// Every flat config key whose VALUE is scoped to ONE table: field-id keyed maps,
// field-id references, per-field rules, select-option ids of a field, row ids.
// None of it means anything against a different table -- at best the ids resolve
// to nothing (the drill-down panel rendered them as bare "field_8871" headers
// over empty cells), at worst they collide with an unrelated field that reuses
// the id. So a source switch drops the lot, exactly like the developerFilter
// reset that already lived here.
//
// Deliberately NOT here (table-agnostic, a reset would just destroy work):
// sizes / rowHeight / cardSize / lines / zoom, frameStyle / bgColor, chart type
// / stacking / orientation / legend, titles + titleMode, print, permissions,
// the userTabsEnabled / userDropdownsEnabled mode toggles, filterPersistence
// (T270 -- a behaviour switch, not a field reference), and `buttons` -- action
// buttons carry their own tableId + formId and are often page-scoped.
export const TABLE_SCOPED_KEYS = [
  'columns', 'colOrder', 'colWidths', 'fieldFormats',          // grid columns
  'grouping', 'setupSort',                                     // group / sort field refs
  'userTabs', 'userDropdowns', 'defaultTabId', 'allTab',       // user filter tabs + dropdowns
  'colorRules', 'colorByFieldId',                              // per-field / per-value colour rules
  'aiExtract',                                                 // AI extract field mapping
  'levels',                                                    // List levels link-field chain
  'x', 'y', 'y2', 'group',                                     // chart axes + series split
  'dateFieldId', 'titleFieldId',                               // calendar (see endFieldId below -- shared name, two view types)
  'photoFieldId', 'slot1FieldId', 'slot2Fields',               // card content (list / gallery / kanban)
  'stackFieldId', 'swimlaneFieldId', 'columnOrder', 'hiddenColumns',  // kanban (order/hidden hold select-option ids)
  // `endFieldId` is read by the TIMELINE and, since T1804 S5, by the CALENDAR
  // too. One line covers both because typeConfig is per VIEW, so the two never
  // share a bucket -- but a reader who takes the comment literally would add a
  // second entry for the calendar and get a duplicate that does nothing.
  'startFieldId', 'endFieldId', 'labelFieldId', 'groupFieldId',       // timeline + calendar end date
  'lengthFieldId',                                             // T2608: calendar hour grid -- the length of an entry, a field of the OLD table
  'recordSource', 'recordLayoutId', 'pinnedRowId', 'rowId',    // record detail (row ids of the OLD table)
];

// These read as lists everywhere downstream; clearing them to [] rather than
// undefined keeps the existing "empty means none" shape the tabs already render.
const EMPTY_LIST_KEYS = new Set(['grouping', 'setupSort']);

// Flat patch that clears every table-scoped key actually present in `prev`.
// Keys the caller's own patch already sets are skipped, so a widget Config that
// picks its own reset value (Chart's x/y/y2 -> null, TableCfg's grouping -> [])
// still wins. `listTable` is nested, so it keeps its rowHeight instead of
// vanishing.
export function tableScopedReset(prev, patch = {}) {
  const src = prev || {};
  const out = {};
  for (const k of TABLE_SCOPED_KEYS) {
    if (k in patch) continue;
    if (src[k] === undefined) continue;
    out[k] = EMPTY_LIST_KEYS.has(k) ? [] : undefined;
  }
  if (!('listTable' in patch)) {
    const next = listTableForNewTable(src.listTable);
    if (next !== undefined) out.listTable = next;
  }
  return out;
}

// Route a flat tab patch back into the v2 envelope (inverse of the normalizer
// hoisting). PURE: given the current widget + edited view index + a flat patch,
// returns the next widget. One atomic result so a mixed change (e.g. tableId
// clears shared + view + typeConfig) is a single save.
export function applyEnvelopePatch(w, editIdx, p) {
  const sharedPatch = {}; const viewPatch = {}; const tcPatch = {}; const cfgPatch = {}; let tableChanged = false;
  // Extracted so the table-scoped reset below lands in the same buckets as a
  // hand-written patch -- grouping/setupSort are view-level, the rest typeConfig.
  const route = (k, v) => {
    if (k === 'tableId') { sharedPatch.tableId = v; if (v !== (w && w.shared && w.shared.tableId)) tableChanged = true; }
    else if (k === 'filters') { sharedPatch.developerFilter = v; }
    else if (k === 'ownerOnly' || k === 'visibleTo' || k === 'hideForOwner') { sharedPatch.permissions = { ...(sharedPatch.permissions || {}), [k]: v }; }
    else if (k === 'frameStyle' || k === 'bgColor' || k === 'print') { sharedPatch[k] = v; }
    // T1141: see flattenForPanel -- the condition belongs to the widget, not to
    // the view being edited. Without this line it would fall through to tcPatch
    // (the default bucket) and be written into views[editIdx].typeConfig, where
    // no reader looks: the tab would save and the widget would never hide.
    else if (k === 'visibleWhen') { cfgPatch.visibleWhen = v; }
    else if (k === 'setupSort') { viewPatch.sort = v; }
    else if (k === 'grouping') { viewPatch.group = v; }
    else { tcPatch[k] = v; }
  };
  for (const [k, v] of Object.entries(p)) route(k, v);
  if (tableChanged) {
    if (!('filters' in p)) sharedPatch.developerFilter = { logicalOperator: 'and', conditions: [] };
    const reset = tableScopedReset(flattenForPanel(w, editIdx), p);
    for (const [k, v] of Object.entries(reset)) route(k, v);
  }

  const hasCfg = Object.keys(cfgPatch).length > 0;
  const hasShared = Object.keys(sharedPatch).length > 0;
  const hasTc = Object.keys(tcPatch).length > 0;
  const hasView = Object.keys(viewPatch).length > 0 || hasTc;
  let nw = w;
  if (hasShared) {
    const sp = { ...sharedPatch };
    if (sp.permissions) sp.permissions = { ...((w.shared && w.shared.permissions) || {}), ...sp.permissions };
    nw = { ...nw, shared: { ...(nw.shared || {}), ...sp } };
  }
  if (hasView) {
    nw = { ...nw, views: (nw.views || []).map((v, i) => i === editIdx ? {
      ...v, ...viewPatch,
      ...(hasTc ? { typeConfig: { ...(v.typeConfig || {}), ...tcPatch } } : {}),
    } : v) };
  }
  if (hasCfg) {
    // An empty rule DELETES the key rather than storing an empty object: absent
    // == always visible is the convention every gate in this feature uses, and a
    // stored empty rule is the one shape that could later read as "a rule that
    // answers no".
    const cfg = { ...(nw.config || {}), ...cfgPatch };
    if (!cfg.visibleWhen) delete cfg.visibleWhen;
    nw = { ...nw, config: cfg };
  }
  return nw;
}
