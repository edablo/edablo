// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/rawDataEnvelope.js
// T81 S2: the Raw Data synthetic envelope relocated 1:1 from RawDataPage.jsx.
// Pure functions, no JSX/React: the raw flag set, the D2 per-view sanitizer
// (saved view vs live schema, natural-position insert of unseen fields), the
// synthetic 'All records' fallback and the v2 widget-root builder ViewRouter
// renders from. RawDataPage owns persistence (PUT saved-views) as before.

// Stable pageId for SSE registry + widget-context params. The backend treats
// an unknown pageId as "no widget gating" (permissions pass-through) and the
// SSE endpoint accepts any page_id string.
const RAW_PAGE_ID = '__raw';

// ── Synthetic widget builder ───────────────────────────────────
// Mirrors pageconfig_schema.normalize_widget output: the v2 envelope lives on
// the widget ROOT (_v/shared/views/viewAccess), type 'data'. columns/colOrder
// keyed field_XXXX so TableWidget's no-columns guard passes and the grid shows
// every live field with full CRUD + the whole user toolbar.
// The raw flag set re-applied to EVERY view on load (D2 contract): the raw
// browser always renders an XL table. All view controls (Columns / Filter /
// Grouping / Sort / Colors / Row height / Search) live in the owner-bar icon
// strip now (per-view), so the in-grid toolbar controls are disabled here.
// Row height is NOT forced — it persists per-view in view.typeConfig.rowHeight.
const RAW_VIEW_FLAGS = {
  widgetSize:          'XL',
  // T1855: XL alone reads as "Auto height" in TableWidget (autoHeight ?? XL), and
  // Auto means "the zone grows to its content and the PAGE scrolls" -- so since
  // T1627 the row virtualizer bound to the outer shell for good. Raw Data never
  // grows: the page is a fixed flex column and the grid zone scrolls INSIDE it.
  // The virtualizer then listened to a shell that never moves and kept the first
  // window forever (measured on beta, sandbox 938 at a 420px viewport: 22 rows,
  // 20 rendered, zone scrolled to 505px, nothing past row 20). Saying what the
  // host really is puts the binding back on the measured zone.
  autoHeight:          false,
  allowAdd:            true,
  // T1907: the legacy `allowAdd` alone resolves to Create record ONLY (T302
  // mapping, addActions.js) -- and that action's icon sits in the toolbar Raw
  // Data hides, so a raw table had no way to add a row at all (tester saw two
  // rows and nothing to click). The new keys win over the legacy one.
  allowAddRow:         true,
  allowCreateRecord:   true,
  allowCopy:           true,
  allowDelete:         true,
  // allowEnlarge is NOT here: since T1009 it is derived per table from the
  // row-click pin (see rawInteractionFlags). Raw Data forced it true, so a row
  // click always offered to open a record and then hit the T927 "No record
  // layout selected" panel, because a raw view pins no layout and there was
  // nothing else to resolve.
  allowFillHandle:     true,
  // Raw Data ARRANGE model (Option B): right-click Sort / Group / Filter AND a
  // left-click on a column header do NOT touch session state — they write to the
  // ACTIVE VIEW's config (per-view, persistent) via the edablo:raw-arrange event
  // → RawDataPage. The result shows on the owner-bar Sort / Grouping / Filter
  // icons (with a count badge), is removed there, and switches per view.
  // allowUserSort stays ON only to make the column header click-to-sort; its
  // handler is intercepted in TableGrid (rawColMenu) and rerouted to the view.
  // The in-grid toolbar buttons are hidden (suppressToolbarRow) — the owner-bar
  // strip is the single management surface (no session layer in Raw Data).
  allowUserSort:       true,
  allowUserGrouping:   false,  // grouping/filter have no header click; routed via the column menu → view config
  allowUserSearch:     false,  // Search lives in the owner-bar strip (transient)
  allowUserRowHeight:  false,  // Row height lives in the owner-bar strip
  userFilterButton:    false,  // Filter button lives in the owner-bar strip
  suppressToolbarRow:  true,   // hide the in-grid toolbar control row (owner-bar strip is the only entry point here)
  showFooter:          true,
  // D1 — field-type icons in column headers (scroll-to-column via owner-bar Columns icon).
  showFieldTypeIcons:       true,
  freezePrimaryCol:         true,
  allowUserResizeColumns:   true,
  allowColReorder:          true,   // T157: drag a column header to reorder (parity with the Columns picker); writes typeConfig.colOrder via RawDataPage.handleColReorder
  // Trailing "+" column in the header — clicking it opens FieldEditorModal in
  // create mode (lands at the END of the table). Replaces the old "+ Add field"
  // header-bar button; the position makes it obvious where a new field appears.
  addFieldColumn:           true,
  // rawColMenu — Raw-Data column-menu rules: the primary field's "Show in this
  // view" toggle is locked ON (primary is the record identity, always visible)
  // and the per-column "Allow editing" lock is hidden (the raw editor is fully
  // editable by design — a per-column lock is meaningless here).
  rawColMenu:               true,
};

// Sanitize one saved view against the live schema (D2 load contract): force
// type 'table', intersect the saved columns/colOrder with live fields, then
// insert live fields the view has never seen at their NATURAL position (the
// order they arrive in `fields`, which the backend sorts by database_field.
// "order" ASC). A freshly duplicated field has order = right after its source,
// so it lands next to the original instead of at the end. A field the owner
// hid stays hidden (it IS in the saved map with visible:false). Unknown
// typeConfig keys (filters, colorRules, label/width overrides) pass through
// verbatim; the flag set overrides.
// T1009 S4: what a row click does in Raw Data, derived from the table's pin.
// The pin IS the switch -- no pin means no expand icon and no "Open record" in
// the row menu, which is what makes the click silent instead of nagging. Passing
// the layout id through as recordLayoutId is what turns the open from a
// context-free one (nothing to resolve) into a pinned one.
const rawInteractionFlags = (clickLayoutId) => ({
  allowEnlarge:   !!clickLayoutId,
  recordLayoutId: clickLayoutId || null,
});

// ...and the same keys taken back OUT before a view is persisted. They are
// DERIVED per table, so storing them would leave a copy of the pin in every
// saved raw view -- stale the moment the pin moves, and (worse) visible to the
// T944 asset index, which reads `recordLayoutId` as a usage and would report
// each saved view as a place pinning the layout. Sanitize re-applies the live
// values on load either way, so nothing is lost by not writing them.
const stripDerivedRawFlags = (views) => (Array.isArray(views) ? views : []).map((v) => {
  const tc = v?.typeConfig;
  if (!tc || typeof tc !== 'object') return v;
  if (!('recordLayoutId' in tc) && !('allowEnlarge' in tc)) return v;
  const { recordLayoutId: _rl, allowEnlarge: _ae, ...rest } = tc;
  return { ...v, typeConfig: rest };
});

function sanitizeRawView(view, fields, clickLayoutId = null) {
  const tc        = view.typeConfig && typeof view.typeConfig === 'object' ? view.typeConfig : {};
  const savedCols = tc.columns && typeof tc.columns === 'object' ? tc.columns : {};
  const liveKeys  = fields.map(f => f.field_key);   // PG order (ORDER BY "order" ASC)
  const liveSet   = new Set(liveKeys);
  const savedOrder = (Array.isArray(tc.colOrder) ? tc.colOrder : []).filter(k => liveSet.has(k));

  // Display order = the saved view order verbatim, then splice in each live field
  // the view has never seen. Two cases, told apart by WHERE in the PG order the
  // unseen key sits:
  //  - A brand-new field (the trailing "+" column) gets Baserow's true max
  //    order → it forms an unbroken run of unseen keys at the very END of
  //    `liveKeys`. The view's own drag-reordering (onColReorder, HeaderRow)
  //    only ever touches typeConfig.colOrder, never PG order, so that run must
  //    be appended at the visual END of colOrder too — anchoring it next to
  //    its PG predecessor would land it wherever that predecessor happens to
  //    have been dragged to in THIS view, not at the end (the bug: a field
  //    added via "+" appeared mid-table because an unrelated column had been
  //    drag-reordered toward the end without moving in PG).
  //  - A duplicate / "insert right" field gets an order right after its
  //    SOURCE (not the true end), so it keeps the anchor-by-PG-predecessor
  //    placement — it shows up next to the source's CURRENT displayed
  //    position, matching what "duplicate"/"insert right" visually promise.
  // (Earlier walk flushed saved entries on a PG/saved mismatch and pushed new
  // fields to the end unconditionally — the "duplicate lands far away" bug.)
  const colOrder = [...savedOrder];
  const placed = new Set(savedOrder);

  let tailStart = liveKeys.length;
  while (tailStart > 0 && !placed.has(liveKeys[tailStart - 1])) tailStart--;
  const trailingNew = liveKeys.slice(tailStart);   // unbroken brand-new run at the true PG end
  for (const k of trailingNew) placed.add(k);

  for (let i = 0; i < tailStart; i++) {
    const k = liveKeys[i];
    if (placed.has(k)) continue;
    let anchorPos = -1;
    for (let j = i - 1; j >= 0; j--) {
      const pos = colOrder.indexOf(liveKeys[j]);
      if (pos >= 0) { anchorPos = pos; break; }
    }
    if (anchorPos >= 0) colOrder.splice(anchorPos + 1, 0, k);
    else colOrder.unshift(k);
    placed.add(k);
  }
  colOrder.push(...trailingNew);   // brand-new fields always land at the visual end

  const columns = {};
  for (const k of colOrder) {
    const saved = savedCols[k];
    columns[k] = saved && typeof saved === 'object' ? saved : { visible: true };
  }
  return {
    ...view,
    type:          'table',
    visibleFields: colOrder.filter(k => columns[k].visible !== false),
    typeConfig:    { ...tc, ...RAW_VIEW_FLAGS, ...rawInteractionFlags(clickLayoutId), columns, colOrder },
  };
}

// The synthetic 'All records' fallback = sanitizing an empty view (every live
// field visible + the flag set) — behaviour-equivalent to the pre-D2 builder.
const syntheticRawView = (fields, clickLayoutId = null) => sanitizeRawView({
  viewId: 'raw_all', name: 'All records', type: 'table',
  userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: {},
}, fields, clickLayoutId);

function buildRawWidget(tableId, fields, saved, clickLayoutId = null) {
  const hasSaved = Array.isArray(saved?.views) && saved.views.length > 0;
  const views    = hasSaved ? saved.views.map(v => sanitizeRawView(v, fields, clickLayoutId))
                            : [syntheticRawView(fields, clickLayoutId)];
  const va       = saved?.viewAccess || {};
  return {
    id:   `raw_${tableId}`,
    type: 'data',
    _v:   2,
    shared: {
      databaseId:      'baserow',
      tableId:         tableId,
      developerFilter: { logicalOperator: 'and', conditions: [] },
      permissions:     {},
    },
    views,
    viewAccess: {
      enabledTypes:    ['table'],
      defaultViewId:   views.some(v => v.viewId === va.defaultViewId) ? va.defaultViewId : views[0].viewId,
      allowUserSwitch: false,  // ViewTabsBar in page header handles view switching; no inline toolbar switcher needed
    },
  };
}

// T1906: per-column choices from the column menu ("Draw the value as", Label,
// file display mode) arrive as onColumnPropChange(fid, prop, value). Raw Data
// supplied no handler, so the popover's onColPatch called nothing: the select
// snapped back and the cell never changed, with no error anywhere. This writes
// the prop into the given view's typeConfig.columns[fid] -- the same place the
// visibility toggle writes; `undefined` removes the key (the popover's "off").
function setRawColumnProp(widget, viewId, fid, prop, value) {
  const views = (widget.views || []).map(v => {
    if (v.viewId !== viewId) return v;
    const tc   = v.typeConfig || {};
    const col  = { ...((tc.columns || {})[fid] || {}) };
    if (value === undefined) delete col[prop]; else col[prop] = value;
    return { ...v, typeConfig: { ...tc, columns: { ...(tc.columns || {}), [fid]: col } } };
  });
  return { ...widget, views };
}

export { RAW_PAGE_ID, RAW_VIEW_FLAGS, sanitizeRawView, syntheticRawView, buildRawWidget, stripDerivedRawFlags, setRawColumnProp };
