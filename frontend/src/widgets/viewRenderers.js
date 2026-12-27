// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/viewRenderers.js
// View-level renderer map for multi-view ('data') widgets, keyed by view.type.
// Presence of a key here means that view type is built and available; this is
// the gating mechanism for 'what is built' at the view level (it replaces
// STUB_WIDGET_TYPES for view types, per DESIGN_multi_view.md §2). A new key is
// added per slice as each view type ships (kanban, calendar, gallery, chart,
// record_detail).
//
// Kept in its own module to avoid a registry <-> ViewRouter import cycle:
// registry imports ViewRouter, ViewRouter imports this, this imports Table.

import lazyWithReload from '../utils/lazyWithReload';
import { lazyPart } from '../components/lazyPart';


// T80 S2: 'chart' left this map -- Chart is now a standalone widget (registry),
// not a view type. Its recharts lazy chunk lives in Chart/LazyChart.jsx.
export const VIEW_RENDERERS = {
  // T2647: table, list, record detail and miniatures (400 kB of source) are not in the
  // first load either. lazyPart, not lazyWithReload: the panel fetches them at boot, and
  // one that is already here is drawn without the "Loading view" frame.
  table: lazyPart(() => import('./Table'), 'table'),
  list: lazyPart(() => import('./ListView'), 'list'),
  // T2157: calendar, kanban, gallery and timeline are their own chunks. Statically
  // imported they rode in the startup payload of every page (~390 kB of source in
  // the useWidgetViews chunk), while most pages show a table or a list. ViewRouter
  // already wraps every renderer in Suspense, so the only visible difference is the
  // "Loading view" box on the first paint of that view type in a tab.
  // Written inline, in the shape check_view_scope.cjs reads.
  calendar: lazyWithReload(() => import('./Calendar'), 'calendar'),
  record_detail: lazyPart(() => import('./RecordDetailView'), 'record_detail'),
  // T87: 'miniatures' is no longer an offered view type (dropped from
  // PLANNED_VIEW_TYPES in S0) and existing views were migrated to 'list' in S1.
  // The renderer is INTENTIONALLY kept registered as a safety net: /versions/
  // snapshots (T59) can still contain type:'miniatures', and a rollback must be
  // able to render them. Same pattern as record_detail. Do NOT remove this entry
  // (nor widgets/Miniatures/) without first purging miniatures from all snapshots.
  miniatures: lazyPart(() => import('./Miniatures'), 'miniatures'),
  kanban: lazyWithReload(() => import('./Kanban'), 'kanban'),
  gallery: lazyWithReload(() => import('./Gallery'), 'gallery'),
  timeline: lazyWithReload(() => import('./Timeline'), 'timeline'),
  // T962: master detail as a view type of the record-bound LINKED widget only
  // (list left, selected record's layout inline right). React.lazy ON PURPOSE
  // -- the LazyChart precedent: a static import would close the cycle
  // viewRenderers -> LinkedMasterDetail -> RecordDetailPane ->
  // RecordDetailBody -> ... -> registry -> LinkedViewWidget -> ViewRouter ->
  // viewRenderers, the exact T791/T792 TDZ class; the lazy chunk evaluates
  // after the main graph settles and ViewRouter already wraps renderers in
  // Suspense. NOT in PLANNED_VIEW_TYPES (page pickers must not offer it);
  // linked pickers add it via LINKED_EXTRA_VIEW_TYPES. The renderer itself
  // guards against non-linked hosts (requires scopeRowIds).
  // T1138: lazyWithReload, not lazy -- a deploy deletes the chunk this name points
  // at, and the tab that already loaded the old index is the one that pays for it.
  master_detail: lazyWithReload(() => import('./LinkedMasterDetail'), 'master_detail'),
  // T1031 S4: pivot as a view type of the record-bound LINKED widget only
  // (the host's link scope arrives as scopeRowIds through rendererProps and
  // the widget's own scoped fetch path from S2 does the rest). React.lazy
  // for the same TDZ-cycle reason as master_detail; ViewRouter already
  // wraps renderers in Suspense. NOT in PLANNED_VIEW_TYPES -- page pickers
  // must keep offering the standalone pivot WIDGET instead; linked pickers
  // add this via LINKED_EXTRA_VIEW_TYPES.
  pivot: lazyWithReload(() => import('./Pivot'), 'pivot'),
  // T2169 S2: the chart (and with it the Progress bar, chartType 'progress') as a
  // view type of the record-bound LINKED widget only -- the pivot's T1031 S4 pattern.
  // The chart has taken scopeRowIds since E11 (and router_chart ANDs them into the
  // WHERE, drill included), so the host's link scope needs no new plumbing. NOT in
  // PLANNED_VIEW_TYPES: a page keeps offering the standalone Chart widget (T80 S2).
  // Lazy for the TDZ-cycle reason above, and it keeps recharts out of the main chunk.
  chart: lazyWithReload(() => import('./Chart'), 'chart_view'),
  // T1373 S1: the tree as a view type -- the SAME component as the standalone widget
  // (widgets/Tree), which already speaks the view contract (config = viewToFlat, actionWidgetId,
  // print state kind 'view'). Lazy for the same TDZ-cycle reason as master_detail / pivot.
  tree: lazyWithReload(() => import('./Tree'), 'tree'),
  scheduler: lazyWithReload(() => import('./Scheduler'), 'scheduler'),   // T1373 S2
  matrix: lazyWithReload(() => import('./Matrix'), 'matrix'),   // T1373 S3
  route: lazyWithReload(() => import('./RouteMap'), 'route'),   // T1373 S4: the view type is 'route' -- the name the map already publishes in its print state
  // T2243: the production tree (a BOM's operations as a dependency tree with the
  // bottleneck framed) -- a view of the record-bound LINKED widget only, the chart's
  // T2169 S2 pattern: the host record's link scope arrives as scopeRowIds. NOT in
  // PLANNED_VIEW_TYPES; linked pickers add it via LINKED_EXTRA_VIEW_TYPES (beta).
  prodtree: lazyWithReload(() => import('./ProdTree'), 'prodtree'),
};
