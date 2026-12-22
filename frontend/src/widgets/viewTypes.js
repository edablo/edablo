// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/viewTypes.js
// Canonical, ordered list of ALL planned data-view types for multi-view ('data')
// widgets. `built` is derived from VIEW_RENDERERS presence (single source of
// truth -- a type becomes selectable the moment its renderer is registered).
// Used by the WCP view-tabs bar / type pickers; unbuilt types render greyed.
import { Table2, Calendar, Columns3, CalendarRange, GalleryHorizontal, LayoutGrid, IdCard, Columns2, Sigma, ListTree, CalendarClock, Grid3x3, Route, BarChart2, Network } from 'lucide-react';
import { VIEW_RENDERERS } from './viewRenderers';

export const PLANNED_VIEW_TYPES = [
  { type: 'table',         label: 'Table',         Icon: Table2 },
  { type: 'list',          label: 'Cards',         Icon: LayoutGrid },
  { type: 'calendar',      label: 'Calendar',      Icon: Calendar },
  { type: 'kanban',        label: 'Kanban',        Icon: Columns3 },
  { type: 'timeline',      label: 'Timeline',      Icon: CalendarRange },   // T1302; T2125: released to LIVE
  { type: 'gallery',       label: 'Gallery',       Icon: GalleryHorizontal },
  // T1373 S1 (the maintainer, 2026-09-05: 'to maja byc widgety, ale tez reprezentacje danych do wyboru'):
  // the tree is ALSO a view type of the data widget. The standalone widget stays; this entry
  // renders the same component through the view envelope (tableId + developer filter from
  // the widget, the tree's own settings in the view's typeConfig). T2083: released to LIVE
  // together with the widget (the maintainer 2026-10-28).
  { type: 'tree',          label: 'Tree',          Icon: ListTree },
  { type: 'scheduler',     label: 'Scheduler',     Icon: CalendarClock },   // T1373 S2: same adapter as the tree; T2125: released to LIVE
  { type: 'matrix',        label: 'Matrix',        Icon: Grid3x3 },   // T1373 S3; T2125: released to LIVE
  { type: 'route',         label: 'Route map',     Icon: Route },   // T1373 S4
  // T2250: the production tree is a page view too -- source = the whole table, the
  // top level = the project, plus the By-operation work list ("Co moge robic"). It was
  // linked-only (T2243) while it needed a host record to scope it; the work list across
  // every project needs none. No standalone widget: one renderer, one setup, no fork.
  { type: 'prodtree',      label: 'Production tree', Icon: Network },
  // T80 S2: 'chart' is no longer a view type -- it is a standalone widget.
  // T87: 'miniatures' is no longer a view type -- it collapsed into 'list' (same
  // MiniatureCard atom, same data path; List's continuous heightCap from T80
  // subsumed Miniatures' only distinct feature, the S/M/L/XL maxHeight). Existing
  // miniatures views were migrated to list (T87 S1). The card-as-resource for the
  // linking picker (record_miniatures/{tableId}.json, useLinkedMiniatures) is a
  // SEPARATE thing and is untouched. Do not re-add here.
  // T959: 'record_detail' is addable again (reverses 47cb99cb). The old
  // objection was "as a view it has no selection model"; the selection model IS
  // the shared filter (recordSource firstOfFilter -- a filter pinned to a hard
  // value binds one specific record, a dynamic filter binds "latest X"), with
  // 'pinned' as the explicit-row alternative. Renders a Designer layout chosen
  // explicitly in Display (no default-layout fallback), normal per-field edit.
  // The list+detail-by-selection pattern remains 'master_detail'.
  { type: 'record_detail', label: 'Record detail', Icon: IdCard },
];

export const isViewTypeBuilt = (t) => !!VIEW_RENDERERS[t];
export const viewTypeLabel = (t) => PLANNED_VIEW_TYPES.find((v) => v.type === t)?.label || String(t || '');   // read at CALL time (T791 cycle class), never at module init

// Planned types annotated with their built flag (ordered).
// T791: `built` is a GETTER, not an eager read. This module and viewRenderers
// sit in an import cycle (viewRenderers -> RecordDetailView -> RecordLayoutEngine
// -> InterfaceCanvas -> registry -> MasterDetail -> RecordDetailPane ->
// RecordDetailBody -> RecordLayoutDesigner -> WidgetInspector -> LinkedDisplayBar
// -> here), so whether VIEW_RENDERERS is initialised by the time this line runs
// depends purely on which entry the bundler picks -- i.e. on chunk order, which
// changes under us on unrelated commits. Read it eagerly and one day the map
// call hits the binding inside its TDZ: "Cannot access X before initialization",
// thrown before React mounts -> blank panel, no login field, smoke times out on
// a locator with no hint as to why. A getter defers the read to first property
// access, which is always after both modules finished evaluating. Do NOT flatten
// this back to `built: !!VIEW_RENDERERS[v.type]`.
export const VIEW_TYPES = PLANNED_VIEW_TYPES.map((v) => ({
  ...v,
  get built() { return !!VIEW_RENDERERS[v.type]; },
}));

// T962: master detail as a VIEW TYPE exists only for the record-bound linked
// widget (list left + the selected record's layout inline right, scoped to the
// host record's link). Deliberately NOT in PLANNED_VIEW_TYPES: page-level
// pickers (WidgetPickerPanel's data cards, the WCP ViewTabsBar palette) map
// that list, and on a page the pattern is the standalone `master_detail`
// WIDGET -- offering the view type there would duplicate it (T684, parked, is
// the layout-level axis). Linked pickers (LinkedWidgetConfig's ViewTabsBar via
// `extraTypes`, LinkedDisplayBar's add menu) append these entries explicitly.
// `built` stays a GETTER for exactly the T791 reason above; consumers must
// also fold this array lazily (render-time), never at module init.
export const LINKED_EXTRA_VIEW_TYPES = [
  { type: 'master_detail', label: 'Master detail', Icon: Columns2, get built() { return !!VIEW_RENDERERS.master_detail; } },
  // T1031 S4: pivot over the host record's LINKED ROWS (employee card ->
  // months matrix of that employee's entries). Linked-only for the same
  // reason as master_detail: on a page the standalone pivot WIDGET already
  // covers it, so offering the view type there would duplicate the picker.
  { type: 'pivot', label: 'Pivot', Icon: Sigma, get built() { return !!VIEW_RENDERERS.pivot; } },
  // T2169 S2: a chart over the host record's LINKED rows -- and so the Progress bar
  // on a project card ("40 of 47" of that project's orders). Linked-only, like the
  // pivot: on a page the standalone Chart widget covers it.
  { type: 'chart', label: 'Chart', Icon: BarChart2, get built() { return !!VIEW_RENDERERS.chart; } },
  // T2243 'prodtree' moved to PLANNED_VIEW_TYPES at T2250 (page view too); the linked
  // pickers fold VIEW_TYPES + this list, so it is still offered on a record card. Listing
  // it in both would show it twice there.
];

// T1416 (the maintainer, 2026-09-05: 'jezeli cos jest na beta, to blokujemy tez wybor tego widoku na live'):
// a beta VIEW TYPE is gated like a beta widget -- the picker (T1411), the Views palette and the
// render (ViewRouter) all ask this one question.
// T2243: the linked-only types carry the flag too -- which is why this sits BELOW both lists.
export const isBetaViewType = (t) => !![...PLANNED_VIEW_TYPES, ...LINKED_EXTRA_VIEW_TYPES].find((v) => v.type === t)?.beta;
