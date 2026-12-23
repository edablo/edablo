// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/interactions/index.jsx
// T1477: WHICH INTERACTIONS A TYPE HAS, declared next to the type.
//
// InteractionsTab used to answer that question with thirteen `if (vt === …)
// return (…)` arms in one 393-line function, and every new view type added a
// fourteenth. The arms were not different code -- they were the same six shapes
// (a heading, a list of role-gated rows, an "open record" row with its layout
// picker, a plain toggle, a footnote, and the occasional bespoke control) in
// different combinations. So the combinations became data and the tab became a
// renderer: a new view type is an ENTRY here, not a branch there.
//
// SHAPE OF AN ENTRY: a list of blocks, rendered in order. A block is one of
//   { heading, pt, mb }        a section title
//   { ops }                    (ctx) -> rows, rendered through the shared OpRow
//   { openRecord: {...} }      the label + roles + toggle row, and its layout picker
//   { toggle: {...} }          a label + toggle row; `perms: '<key>Perms'` adds the
//                              role badge, exactly as an `ops` row carries permKey
//   { note }                   the small grey line under a section
//   { render }                 (ctx) -> JSX, for the genuinely one-off controls
//   { group: [...] }           wraps its children in a <div>, as two arms did
//   { when, blocks }           a whole section that only some states show
// `ctx` carries what the arms used to close over: the config `c`, the setter
// `ch`, the shared row lists, the flags, and the renderers.
//
// WHY PROPS TRAVEL WITH THE ENTRY rather than being spread into every block:
// the sibling ticket T1476 settled that convention for the display panels an
// hour earlier, and spreading would deepen T1498 (props passed and not received)
// instead of leaving it alone.
//
// T1751: EVERY toggle here that hands the viewer an operation now names a perms
// key. Before this ticket the `{ toggle }` shape had no role axis at all, and
// the split between the two shapes was accidental rather than meant: the kanban's
// "Open record on card click" and the table's "Open record details" are the same
// operation, read through the same `allowEnlargePerms` at runtime, and only the
// table's could be narrowed to a role -- the kanban's, the gallery's and the
// timeline's were authored through a shape that wrote no perms key, so the gate
// was there and nothing could ever set it. The five direct-manipulation toggles
// (drag on kanban / calendar / timeline, sorting and collapsing on the kanban)
// had no gate at all until the OP_PERM_KEYS list in utils/roles grew them. What is left
// without a `perms` is deliberate and says so at the entry: the chart's drill-down.
//
// The 21 `permKey` values scattered through the old arms are the reason this file
// has a guard of its own (test_interactions_map.cjs): the server enforces only
// six of them, so a key dropped in a rewrite would not fail a test -- it would
// quietly stop appearing in the panel, and the role gate it configured would
// stop being configurable while still being read.

import CardQuickActionsCfg from '../CardQuickActionsCfg';   // T1836

// ── the plain toggle rows, per type ──────────────────────────────────────────
// T1053 S1: the chart's only click behaviour. Kept deliberately small: one
// toggle, no per-op role chips, because the drill-down opens the SAME record list
// the widget's own filters already gate.
// T1836: card quick actions (swipe on touch, buttons on desktop). One block,
// shared by every card view; hidden on a read-only (lookup-of-link) view, where
// no field of the shown rows can be written from here.
const QUICK_ACTIONS = { when: (ctx) => !ctx.readOnly, blocks: [{ render: (ctx) => <CardQuickActionsCfg c={ctx.c} ch={ctx.ch} /> }] };

const CHART_CLICK = { label: 'Click bar to see records', key: 'clickToRecords', defaultOn: true };

// T1404: the five instrument-ish views share one row and differ only in the
// words. Keeping the words WITH the type is the whole point of this file -- the
// old arm carried three parallel `({matrix:…, scheduler:…})[vt]` lookups whose
// keys had to be kept in step by hand, and a sixth instrument meant editing all
// three inside the same line.
const INSTRUMENT_VIEW = (heading, label, note) => [
  { group: [
    { heading, mb: true },
    { list: [{ openRecord: { key: 'allowOpenRecord', label, defaultOn: true, perms: 'allowOpenRecordPerms', layout: true } }] },
    { note },
  ] },
];

// ── the map ──────────────────────────────────────────────────────────────────
export const INTERACTIONS_BY_VIEW = {
  // T1031 S12: a pivot crosses the wire in exactly two ways -- the CSV/XLSX
  // export and the shared-renderer PDF -- so it reuses those two table rows
  // VERBATIM (keys, perms, icons, filename field) and shows nothing else: every
  // other `ua` row has no pivot consumer.
  pivot: [
    { heading: 'User actions' },
    { list: [{ ops: (ctx) => ctx.ua.filter(r => r.key === 'allowExport' || r.key === 'pdf') }] },
  ],

  table: [
    { heading: 'User actions' },
    // T2541: a drill list has no widget id to keep a viewer's own sets under, so no switch there (T776).
    { list: [{ ops: (ctx) => ctx.ua.filter(r => !(ctx.readOnly && (r.key === 'allowFillHandle' || r.key === 'allowExcelImport'))
                                         && !(ctx.isDrill && r.key === 'allowSavedFilters')) },
             { ops: (ctx) => (ctx.isDrill ? [ctx.PANEL_PDF_OP] : []) }] },   // T1929: drill lists only
    { heading: 'Row operations', pt: true },
    { list: [
      { ops: (ctx) => (ctx.readOnly ? [] : [...ctx.ROW_OPS, ctx.BULK_EDIT_OP, ctx.PUBLIC_LINK_OP]) },
      { openRecord: { key: 'allowEnlarge', label: 'Open record details', defaultOn: false, perms: 'allowEnlargePerms', layout: true } },
      // T195: manual order. Plain table widgets bind a kind='field' entry of
      // their own table (shared decimal position column). Linked-records widgets
      // bind a kind='list' entry of the PARENT table (per-parent long-text id
      // list) -- requires the parent table + link field, which LinkedWidgetConfig
      // threads down.
      { render: (ctx) => ctx.manualOrderBlock() },
    ] },
  ],

  list: [
    { heading: 'User actions' },
    { list: [{ ops: (ctx) => ctx.VIEWER_ROWS }] },
    { heading: 'Row operations', pt: true },
    { list: [
      { ops: (ctx) => (ctx.readOnly ? [] : ctx.ROW_OPS) },
      { openRecord: { key: 'allowEnlarge', label: 'Open record on card click', defaultOn: true, perms: 'allowEnlargePerms', layout: true } },
    ] },
    QUICK_ACTIONS,
  ],

  kanban: [
    { heading: 'Board actions' },
    { list: [
      { toggle: { label: 'Drag cards between stacks', key: 'allowDrag', defaultOn: true, divider: true, perms: 'allowDragPerms' } },
      { toggle: { label: 'Card sorting',              key: 'allowSort', defaultOn: true, divider: true, perms: 'allowSortPerms' } },
      { toggle: { label: 'Collapse stacks',           key: 'allowCollapse', defaultOn: true, divider: true, perms: 'allowCollapsePerms' } },
      { toggle: { label: 'Open record on card click', key: 'allowEnlarge', defaultOn: true, layout: true, perms: 'allowEnlargePerms' } },
    ] },
    { heading: 'Viewer toolbar' },
    // T837: kanban reads these keys default-ON, hence defaultOn -- see opChecked.
    { list: [{ ops: (ctx) => [ctx.VR.search, ctx.VR.filter, ctx.VR.group].map(row => ({ ...row, defaultOn: true })) }] },
    { note: "Each viewer can sort columns for their own session; the designer’s order stays the default." },
    QUICK_ACTIONS,
  ],

  chart: [
    { heading: 'Chart actions' },
    { list: [{ toggle: CHART_CLICK }] },
    { note: 'Opens the records behind a bar, slice or point.' },
    // T2169 (the maintainer 2026-11-11, "jak w stat tile"): the Progress bar also takes the
    // stat tile's go-to-page action -- the SAME row (StatJumpTarget, statJumpPerms),
    // not a copy. Only for the progress bar: the axis charts do not draw its icon,
    // and a setting that does nothing is the T1437 class.
    { when: (ctx) => ctx.c?.chartType === 'progress', blocks: [
      { list: [{ ops: (ctx) => [ctx.STAT_JUMP_OP] }] },
      { note: 'With the record list off, a click on the bar goes to the page; with both on, the arrow icon does.' },
    ] },
  ],

  // T1391 / T1404 (setup parity): Matrix cards, Scheduler blocks, map stops,
  // scanner hits and timer entries open a record on click -- same key and same
  // per-ROLE gate as the tree. The record layout picker lives here with the same
  // key (recordLayoutId), so nothing migrates. An affordance, not visibility: a
  // role that may not open a card still sees it, and still prints it.
  matrix: INSTRUMENT_VIEW('Card actions', 'Open record on card click',
    'With drag editing on, a click without movement opens the record; a drag moves it.'),
  scheduler: INSTRUMENT_VIEW('Block actions', 'Open record on block click',
    'With drag editing on, a click without movement opens the record; a drag moves it.'),
  // T2027: the map also REORDERS -- per role, like dragging in the Scheduler.
  map: [
    { group: [
      { heading: 'Stop actions', mb: true },
      { list: [
        { openRecord: { key: 'allowOpenRecord', label: 'Open record from the list (icon on each stop)', defaultOn: true, perms: 'allowOpenRecordPerms', layout: true, wrap: 'border-b border-line' } },
        { toggle: { label: 'Reorder stops (drag, Optimize list)', key: 'allowDragEdit', defaultOn: true, divider: true, perms: 'allowDragEditPerms' } },
      ] },
      { note: 'Clicking a stop shows it on the map; the open icon opens the record (T1412). Reordering writes the Manual order field set in Display -- the field’s own edit roles still apply. Without that field only a designer can reorder, and the order is kept with the page.' },
    ] },
  ],
  scanner: INSTRUMENT_VIEW('Hit actions', 'Open record from a hit',
    'Applies to the hit card and the recent-scans list. When a scan is set to open the record and the role may not, the card is shown and says so.'),
  timer: INSTRUMENT_VIEW('Entry actions', 'Open record from an entry',
    'Applies to the entries list.'),

  // T1391: the tree. Three things, and every one is per ROLE, not a bare bool
  // (the maintainer's question "designer only, or the client too?" is answered by the
  // roles picker on each row, not by a second switch). Open record moved here
  // from the Data chapter -- same key, recordLayoutId, so nothing migrates.
  // Search is default-ON because the tree has always shipped its search box; the
  // toggle exists to take it away, not to grant it. Row height is default-OFF:
  // the designer picked one in View display, and letting a viewer override it is
  // an opt-in, exactly as the table treats it.
  tree: [
    { group: [
      { heading: 'Row actions', mb: true },
      { list: [{ openRecord: { key: 'allowOpenRecord', label: 'Open record on row click', defaultOn: true, perms: 'allowOpenRecordPerms', layout: true } }] },
    ] },
    { group: [
      { heading: 'User actions', mb: true },
      { list: [{ ops: (ctx) => ctx.treeUserRows }] },
      { note: "A viewer's row height is remembered per table in this browser and resets when the designer changes the default." },
    ] },
    QUICK_ACTIONS,
  ],

  // T1053 S7: the image widget's only click behaviour. It lived in the source
  // picker; the tab it now sits in is the one every other widget uses for "what
  // happens when the user clicks".
  image: [
    { heading: 'Image actions' },
    { render: (ctx) => ctx.imageHref() },
    { note: 'Leave empty for a plain, non-clickable image.' },
  ],

  gallery: [
    { heading: 'Card actions' },
    { list: [
      { toggle: { label: 'Open record on card click', key: 'allowEnlarge', defaultOn: true, layout: true, perms: 'allowEnlargePerms' } },
      { render: (ctx) => ctx.hoverLinesNote() },
    ] },
    QUICK_ACTIONS,
  ],

  calendar: [
    { heading: 'Event actions' },
    { list: [
      // T273c: table-pattern row (the maintainer: "spojne z interactions dla tabeli") --
      // per-op roles sit next to the toggle exactly like the table's "Open record
      // details" row. T312: the layout picker moved OUT of that inline cluster
      // into its own right-aligned sub-row (same column everywhere).
      { openRecord: { key: 'allowOpenRecord', label: 'Open record on event click', defaultOn: true, perms: 'allowOpenRecordPerms', layout: true, wrap: 'border-b border-line' } },
      { toggle: { label: 'Drag events to another day', key: 'allowDragEdit', defaultOn: true, divider: true, perms: 'allowDragEditPerms' } },
    ] },
    // T273: Add / Duplicate / Delete reuse the table's op keys + per-op role
    // perms so ViewRouter.applyOpRoleGates covers the calendar for free.
    // Lookup-of-link calendars are read-only end to end (readOnly).
    { when: (ctx) => !ctx.readOnly, blocks: [
      { heading: 'Row operations', pt: true },
      { list: [{ ops: (ctx) => ctx.ROW_OPS }] },
      { note: "On day-cell hover: the plus icon appends a blank row on that date, the form icon opens the chosen form with the date pre-filled (the record is created on save). Turn on either, both, or neither. Duplicate and Delete live in the event’s right-click menu." },
    ] },
  ],

  timeline: [
    { heading: 'Bar actions' },
    { list: [
      // T1318: the layout pin. Without it a bar click resolves to `unset` and a
      // live user gets "This record view is unavailable" (T927) -- every other
      // row view has had this control since T1009.
      { toggle: { label: 'Open record on bar click', key: 'allowOpenRecord', defaultOn: true, divider: true, layout: true, perms: 'allowOpenRecordPerms' } },
      { toggle: { label: 'Drag bars to reschedule',  key: 'allowDragEdit',   defaultOn: true, divider: true, perms: 'allowDragEditPerms' } },
    ] },
    { note: 'Drag a bar to move it in time; drag either edge to change its start or end date. Zoom, navigation and the Today marker live in the timeline toolbar.' },
    // T1322: create from the plot -- the Calendar's two actions (T302), same op
    // keys and per-op role perms, so ViewRouter.applyOpRoleGates covers the
    // timeline for free. Duplicate / Delete have no consumer here (T776).
    { when: (ctx) => !ctx.readOnly, blocks: [
      { heading: 'Row operations', pt: true },
      { list: [{ ops: (ctx) => ctx.ROW_OPS.slice(0, 2) }] },
      { note: "Drag across an empty stretch of a lane to add a record for those days (the lane’s group is pre-filled); the plus icon in the toolbar adds one starting today. Add row writes a blank row at once, Create record opens the chosen form." },
    ] },
  ],
};

// `grid` is the table under its other name -- one entry, not a copy.
INTERACTIONS_BY_VIEW.grid = INTERACTIONS_BY_VIEW.table;

// T1477: `route` is the SAME widget as `map` seen through the view envelope, and
// until this line it had no arm at all -- while `NAV_VIEW_ITEMS.route` offers the
// Interactions chapter. A designer opening it on a Route map VIEW was told
// "Interactions not available for this widget type", so the per-role "Open record
// from the list" toggle existed on the standalone widget and was unreachable on
// the view. That is the T1437 / T1463 family (a chapter the rail offers that the
// panel cannot render), and the map is what makes the fix one line instead of a
// fourteenth branch. The map widget publishes its view type as 'route'
// (viewRenderers.js), which is why the two names both have to resolve here.
INTERACTIONS_BY_VIEW.route = INTERACTIONS_BY_VIEW.map;

// T1777: two widgets whose "what happens after a click / after a scan" sat in
// the Data chapter, which is the one place it cannot mean anything. Both use
// `render` rather than being restated as spec rows: the blocks carry reasoning
// that would not survive translation (the scanner's add-row toggle and the role
// that gates it are ONE control in two halves; the activity stream's layout is
// honest only while one table is watched). One copy, rendered where it belongs.
import { ScannerOnHitCfg } from '../../../widgets/Scanner/Config';
import { ActivityOpenRecordCfg } from '../../../widgets/Activity/Config';

export const INTERACTIONS_BY_WIDGET = {
  // T2355: this entry WINS over INTERACTIONS_BY_VIEW.scanner, so it has to carry
  // that entry too -- without it the Open record toggle and the layout picker are
  // gone, and a scanner cannot be told which card to open.
  scanner: [
    { render: (ctx) => <ScannerOnHitCfg c={ctx.c} ch={ctx.ch} /> },
    ...INTERACTIONS_BY_VIEW.scanner,
  ],
  activity: [
    { render: (ctx) => <ActivityOpenRecordCfg /> },
  ],
  // T859: the tile carries up to TWO independent click actions, each with its own
  // toggle and its own role perms, rendered through the shared renderOpRow (same
  // chrome as every other role-gated operation). The gate is presentation-only
  // and enforced by StatTile itself (canSeeByPerms on onClickPerms /
  // statJumpPerms) -- the stat widget never routes through
  // ViewRouter.applyOpRoleGates, so these keys deliberately stay OFF that list.
  stat: [
    { heading: 'User actions' },
    { list: [{ ops: (ctx) => ctx.STAT_OPS }] },
  ],
};

// T1477: an EXPLICIT default. A lookup that misses returns undefined, and an
// undefined spec is an empty chapter found by whoever happens to open that
// widget -- not by the build. This entry is what the old chain's final `return`
// said, kept as a value so the renderer never has to ask "and if nothing
// matched".
export const INTERACTIONS_DEFAULT = [{ unavailable: true }];

// The lookup. `hasOwnProperty` is not decoration: viewType is a STRING out of a
// saved config, so `INTERACTIONS_BY_VIEW['constructor']` would otherwise hand
// back something off Object.prototype and the renderer would try to walk it. The
// old chain compared strings and could not have this hole; a map can, and the
// guard is the price of the map. (Convention shared with T1476's displayCfgFor.)
export function interactionsFor({ widgetType, viewType }) {
  const own = (map, k) => (typeof k === 'string' && Object.prototype.hasOwnProperty.call(map, k) ? map[k] : null);
  return own(INTERACTIONS_BY_WIDGET, widgetType)
      || own(INTERACTIONS_BY_VIEW, viewType || widgetType)
      || INTERACTIONS_DEFAULT;
}
