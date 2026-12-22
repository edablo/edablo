// SPDX-License-Identifier: AGPL-3.0-or-later
// widgetConfig/viewDisplayCfgs/index.js -- T1476: which panel the Display
// chapter opens, as a TABLE instead of an eighteen-branch ternary.
//
// It was one JSX expression of 1764 characters on one line, and it grew by a
// branch per view type: 13 branches at the 2026-09-02 audit, 18 at the
// 2026-09-06 one, with the map recommended both times and written neither. The
// same knowledge -- "this view type is rendered by that component" -- is already
// a table next door in viewTypes.js / viewRenderers.js, so the chain was also a
// second source of truth about it.
//
// TWO MAPS, AND THE ORDER BETWEEN THEM IS LOAD-BEARING (this is the comment that
// stood over the chain, and it explains the `!isData &&` half of the lookup):
// a STANDALONE chart, pivot or stat widget carries no envelope, so editView is
// null -- each has to be caught BEFORE the per-view map, or it falls through to
// the TableDisplayCfg default and renders the TABLE config.
//
// WHY THE DEFAULT IS EXPLICIT: a chain ends in "otherwise this one"; a map ends
// in `undefined`, and an undefined component is a blank chapter discovered by
// whoever opens that one widget's setup, not by the build. `table` deliberately
// has no entry -- it IS the default -- so the fallback stays the same fact it
// was, written once.
//
// PROPS RIDE WITH THE ENTRY, they are not spread blindly: `fullBleed`,
// `widgetId` and `onUpdateLayout` are values the panel holds, so an entry says
// WHICH of them its component takes. Handing all three to every panel would
// make the props-passed-but-never-received class (T1498) worse, not better --
// and the asymmetries below are real, not oversights carried over:
//   * the pivot WIDGET takes fullBleed, the pivot VIEW does not
//   * the tree VIEW adds `structure`, the tree WIDGET does not
// Both are exactly what the chain did on 2026-09-06; changing either is a
// behaviour change and belongs in a ticket that says so.
import PivotDisplayCfg from './PivotDisplayCfg';
import TreeDisplayCfg from './TreeDisplayCfg';
import SchedulerDisplayCfg from './SchedulerDisplayCfg';
import MatrixDisplayCfg from './MatrixDisplayCfg';
import RouteMapDisplayCfg from './RouteMapDisplayCfg';
import ProdTreeDisplayCfg from './ProdTreeDisplayCfg';   // T2243
import ScannerDisplayCfg from './ScannerDisplayCfg';       // T1777
import TimerDisplayCfg from './TimerDisplayCfg';           // T1777
import AlertBoardDisplayCfg from './AlertBoardDisplayCfg';  // T1777
import ImageAppearanceCfg from './ImageAppearanceCfg';
import GridAppearanceCfg from './GridAppearanceCfg';
import {
  StatTileDisplayCfg, TableDisplayCfg, CalendarDisplayCfg, ListDisplayCfg,
  ChartDisplayCfg, KanbanDisplayCfg, GalleryDisplayCfg, TimelineDisplayCfg,
  RecordDetailDisplayCfg,
} from '../DisplayTabs';

// An entry: { Cfg, props?, fullBleed?, layout? }
//   props     -- static extras the component needs (section, structure)
//   fullBleed -- pass the panel's fullBleed flag
//   layout    -- pass widgetId + onUpdateLayout (the table alone edits columns)
// T1776 (the maintainer, 2026-09-19): matrix, scheduler, route and tree now answer the
// SAME component in BOTH maps. Before this, each rendered its fields panel in
// the Display chapter as a view and in the Data chapter as a standalone widget
// -- one component, two chapters, decided by nothing but how it was mounted.
// The `tree` line is the asymmetry the comment at the top of this file called
// out and refused to change without a ticket ("the tree VIEW adds `structure`,
// the tree WIDGET does not"). This is that ticket: the widget's own Data chapter
// carried a SECOND, independent editor for the same three keys (parentFieldId,
// startOpen, showCounts), so the asymmetry was not a choice about what a widget
// needs -- it was a duplicate nobody had removed.
export const DISPLAY_CFG_BY_WIDGET = {
  chart:     { Cfg: ChartDisplayCfg },
  grid:      { Cfg: GridAppearanceCfg },
  image:     { Cfg: ImageAppearanceCfg },
  pivot:     { Cfg: PivotDisplayCfg, props: { section: 'appearance' }, fullBleed: true },
  stat:      { Cfg: StatTileDisplayCfg },
  tree:      { Cfg: TreeDisplayCfg, props: { structure: true }, fullBleed: true },
  matrix:    { Cfg: MatrixDisplayCfg },
  scheduler: { Cfg: SchedulerDisplayCfg },
  // The widget type is `map`, the VIEW type is `route` -- the one pair whose two
  // keys differ, and the reason a map-to-map comparison cannot check this table.
  // Keep the note ABOVE the entry: test_display_cfg_map parses these lines with
  // an anchored regex and a trailing comment makes the entry invisible to it.
  map:       { Cfg: RouteMapDisplayCfg },
  // T1777: three tool widgets that had NO Display chapter at all -- their
  // presentation sat in Data Source because there was nowhere else for it to go.
  // `activity` is deliberately NOT here: its only misplaced control ("Opening a
  // record") belongs in Interactions, and a Display chapter with nothing in it is
  // the empty window T1749 fixed, not a tidier rail.
  scanner:   { Cfg: ScannerDisplayCfg },
  timer:     { Cfg: TimerDisplayCfg },
  alerts:    { Cfg: AlertBoardDisplayCfg },
};

export const DISPLAY_CFG_BY_VIEW = {
  tree:          { Cfg: TreeDisplayCfg, props: { structure: true }, fullBleed: true },
  scheduler:     { Cfg: SchedulerDisplayCfg },
  matrix:        { Cfg: MatrixDisplayCfg },
  route:         { Cfg: RouteMapDisplayCfg },
  kanban:        { Cfg: KanbanDisplayCfg },
  gallery:       { Cfg: GalleryDisplayCfg, fullBleed: true },
  pivot:         { Cfg: PivotDisplayCfg, props: { section: 'appearance' } },
  // T2169 S2: linked view; a progress bar is answered by ChartDisplayCfg with its own panel.
  chart:         { Cfg: ChartDisplayCfg },
  timeline:      { Cfg: TimelineDisplayCfg },
  // T2243: linked-only view; structure, operations and layout in one chapter.
  prodtree:      { Cfg: ProdTreeDisplayCfg },
  calendar:      { Cfg: CalendarDisplayCfg },
  list:          { Cfg: ListDisplayCfg, fullBleed: true },
  record_detail: { Cfg: RecordDetailDisplayCfg, fullBleed: true },
};

export const DISPLAY_CFG_DEFAULT = { Cfg: TableDisplayCfg, fullBleed: true, layout: true };

// hasOwnProperty, not `map[key]`: a view type is a string out of a saved page
// config, and `map['constructor']` on a plain object answers with something from
// Object.prototype -- a "component" that is not one. The chain could not have
// this hole because it compared strings; the map has to close it deliberately.
const own = (map, key) => (typeof key === 'string' && Object.prototype.hasOwnProperty.call(map, key) ? map[key] : null);

// The whole dispatch, in the order the chain had it: an envelope-less widget
// first, then the active view's type, then the table.
export function displayCfgFor({ isData, widgetType, viewType }) {
  return (!isData && own(DISPLAY_CFG_BY_WIDGET, widgetType)) || own(DISPLAY_CFG_BY_VIEW, viewType) || DISPLAY_CFG_DEFAULT;
}
