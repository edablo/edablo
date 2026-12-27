// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/registry.js
// Central widget registry — maps type string → component + metadata
// To add a new widget: import it here and add an entry to WIDGET_REGISTRY

import StatTile   from './StatTile';
import Text       from './Text';
import ImageWidget from './Image';
import SectionHeader from './SectionHeader';
import ViewRouter from './ViewRouter';
import MasterDetailWidget from './MasterDetail/LazyMasterDetail';   // T2647
import ChartWidget from './Chart/LazyChart';  // T80 S2: standalone chart widget (lazy recharts chunk)
import PivotWidget from './Pivot/LazyPivot';  // T1031 S2: standalone pivot widget; T1448: lazy -- the static edge here was what pinned it in the main chunk
import RouteMapWidget from './RouteMap/LazyRouteMap';  // T1233: route map (leaflet is already in the static graph via LocationEditor, so no lazy chunk)
import ScannerWidget from './Scanner/LazyScanner';   // T1303: barcode / QR scanner (ZXing loads on first scan)
import TimerWidget from './Timer/LazyTimer';       // T1304: start-stop time tracking
import CalculatorWidget from './Calculator/LazyCalculator';   // T1310: what-if calculator (nothing persisted)
import WizardWidget from './Wizard/LazyWizard';   // T1306: multi-step record form, inline
import SchedulerWidget from './Scheduler/LazyScheduler';   // T1307: resource scheduler (rows = resources, x = time)
import TreeWidget from './Tree/LazyTree';   // T1308: self-linked records as a hierarchy
import MatrixWidget from './Matrix/LazyMatrix';   // T1309: kanban across two axes
import AlertBoardWidget from './AlertBoard/LazyAlertBoard';   // T1311: things that need a reaction
import ActivityWidget from './Activity/LazyActivity';   // T1537: who changed what, across tables

export const WIDGET_REGISTRY = {
  stat: {
    component: StatTile,
    label: 'Stat Tile',
    description: 'Single number — count, sum or average',
    // T1527 (the maintainer, 2026-09-12): 4 -> 8. The tile gained three chapters (goal,
    // comparison, sparkline) and 4 units is 76px -- enough for the figure and
    // nothing else, so a designer who switched a chapter on at the default size
    // saw it do nothing and had no way to learn why. Measured: all three fit at
    // ~10, the figure plus one chapter at 8. Rejected: measuring at runtime and
    // hiding what does not fit (a block that vanishes when the window is resized)
    // and leaving it to the designer (the common case would silently clip).
    // Existing tiles keep their height; this is the size a NEW one is born at.
    defaultSize: { w: 6, h: 8 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M2 11a1 1 0 011-1h2a1 1 0 011 1v5a1 1 0 01-1 1H3a1 1 0 01-1-1v-5zM8 7a1 1 0 011-1h2a1 1 0 011 1v9a1 1 0 01-1 1H9a1 1 0 01-1-1V7zM14 4a1 1 0 011-1h2a1 1 0 011 1v12a1 1 0 01-1 1h-2a1 1 0 01-1-1V4z"/></svg>',
  },
  table: {
    component: ViewRouter,
    label: 'Table',
    description: 'Inline-edit table (TanStack)',
    defaultSize: { w: 24, h: 16 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M3 4a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm0 4a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm0 4a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm0 4a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1z" clip-rule="evenodd"/></svg>',
  },
  section_header: {
    component: SectionHeader,
    label: 'Section Header',
    description: 'Full-width group separator with collapsible section',
    defaultSize: { w: 24, h: 4 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M3 5a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zM3 10a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zM3 15a1 1 0 011-1h6a1 1 0 110 2H4a1 1 0 01-1-1z" clipRule="evenodd"/></svg>',
  },
  text: {
    component: Text,
    label: 'Text',
    description: 'Static heading or description',
    defaultSize: { w: 4, h: 4 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M4 4a2 2 0 012-2h8a2 2 0 012 2v1h1a1 1 0 110 2h-1v9a2 2 0 01-2 2H6a2 2 0 01-2-2V7H3a1 1 0 110-2h1V4zm3 1v1h6V5H7zm-1 4a1 1 0 011-1h6a1 1 0 110 2H7a1 1 0 01-1-1zm0 4a1 1 0 011-1h4a1 1 0 110 2H7a1 1 0 01-1-1z" clipRule="evenodd"/></svg>',
  },
  image: {
    component: ImageWidget,
    label: 'Image',
    description: 'Picture or logo — upload, drag & drop, or link',
    defaultSize: { w: 6, h: 8 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M4 3a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2H4zm12 12H4l4-8 3 6 2-4 3 6z" clipRule="evenodd"/><circle cx="7" cy="7" r="1.5"/></svg>',
  },
  // T80 S2: Chart is a standalone, free-resize widget (sibling of stat) -- it
  // left the multi-view envelope (it is an aggregation, not a row-view of the
  // same dataset, and is usually fixed-size / not full-width). Config UI =
  // ChartConfig (Data tab, table source) + ChartDisplayCfg (Display tab,
  // type/axes/appearance). Not in STUB_WIDGET_TYPES -> offered in the picker.
  chart: {
    component: ChartWidget,
    label: 'Chart',
    description: 'Bar, line or pie — server-side aggregation (count, sum, group by)',
    defaultSize: { w: 12, h: 20 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 3a1 1 0 011 1v11h12a1 1 0 110 2H4a2 2 0 01-2-2V4a1 1 0 011-1z"/><path d="M7 12a1 1 0 01-1-1V8a1 1 0 112 0v3a1 1 0 01-1 1zm4 0a1 1 0 01-1-1V6a1 1 0 112 0v5a1 1 0 01-1 1zm4 0a1 1 0 01-1-1V9a1 1 0 112 0v2a1 1 0 01-1 1z"/></svg>',
  },
  // T1031 S2: on-demand summary matrix (rows = date bucket, columns = N
  // metrics with per-column filters). Data tab = PivotConfig (table +
  // widget filter), Display tab = PivotDisplayCfg (rows/metrics/appearance).
  pivot: {
    component: PivotWidget,
    label: 'Pivot',
    description: 'Summary matrix \u2014 months \u00d7 metrics, each column with its own filter',
    defaultSize: { w: 12, h: 20 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 3h14a1 1 0 011 1v12a1 1 0 01-1 1H3a1 1 0 01-1-1V4a1 1 0 011-1zm1 4v2h3V7H4zm5 0v2h3V7H9zm5 0v2h2V7h-2zM4 11v2h3v-2H4zm5 0v2h3v-2H9zm5 0v2h2v-2h-2z"/></svg>',
  },
  // T1233: rows of a table as pins on a map + a driving run through them
  // (start -> ordered stops -> end). Data tab = RouteMapConfig (table, address
  // field, pin label, start/end); ordering = POST /api/geo/route. Free-resize
  // box like chart/stat (no onHeightChange).
  map: {
    component: RouteMapWidget,
    label: 'Route map',
    description: 'Pins from an address field and a planned driving run through them',
    defaultSize: { w: 24, h: 32 },   // a map needs height to be readable; the box free-resizes anyway
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clip-rule="evenodd"/></svg>',
  },
  // T1303: a code from the camera or a USB scanner finds the row that carries
  // it, or appends one. Data tab = ScannerConfig.
  scanner: {
    component: ScannerWidget,
    label: 'Scanner',
    description: 'Barcode / QR: the camera or a USB scanner finds the record with that code, or adds it',
    defaultSize: { w: 12, h: 20 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 4h2v12H3zM6 4h1v12H6zM8 4h2v12H8zM11 4h1v12h-1zM13 4h2v12h-2zM16 4h1v12h-1z"/></svg>',
  },
  // T1304: start-stop time tracking; one row per stretch, created on Start.
  timer: {
    component: TimerWidget,
    label: 'Timer',
    description: 'Start / Stop writes one row per stretch of work: start, end, duration, note, what it was for',
    // T1465: 16 rows = 224 px, which fits the header, the clock and about one and
    // a half entry rows -- a timer read as broken the moment it was added, before
    // the designer had done anything wrong. 24 shows the clock and three entries.
    defaultSize: { w: 8, h: 24 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm1-12a1 1 0 10-2 0v4a1 1 0 00.293.707l2.5 2.5a1 1 0 001.414-1.414L11 9.586V6z" clip-rule="evenodd"/></svg>',
  },
  // T1310: inputs + formulas + results, nothing written anywhere.
  calculator: {
    component: CalculatorWidget,
    label: 'Calculator',
    description: 'What-if: the viewer types numbers, formulas answer -- quotes, margins, instalments; nothing is saved',
    // T1465: 14 rows = 196 px fitted the header and one row of inputs -- the
    // RESULTS started below the fold. The widget reports its own height now
    // (Auto by default), so this is the box before the first measurement lands
    // and the floor a designer gets after pinning Fixed; either way it has to
    // hold an answer.
    defaultSize: { w: 8, h: 22 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M6 2a2 2 0 00-2 2v12a2 2 0 002 2h8a2 2 0 002-2V4a2 2 0 00-2-2H6zm1 3h6v2H7V5zm0 4h2v2H7V9zm4 0h2v2h-2V9zm-4 4h2v2H7v-2zm4 0h2v2h-2v-2z" clip-rule="evenodd"/></svg>',
  },
  // T1306: a record form on the page, one section per step.
  wizard: {
    component: WizardWidget,
    label: 'Multi-step form',
    description: 'A record form as a wizard: one section per step, Back / Next, submit creates the row',
    defaultSize: { w: 14, h: 24 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 5a2 2 0 012-2h10a2 2 0 012 2v2H3V5zm0 4h14v2H3V9zm0 4h9v2H3v-2z"/></svg>',
  },
  // T1307: rows = resources, x = time, blocks dragged into place.
  scheduler: {
    component: SchedulerWidget,
    label: 'Scheduler',
    description: 'Resources as rows, time across; drag a block to move it, hand it to another resource or change its end',
    defaultSize: { w: 24, h: 24 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M2 4h16v2H2zM2 8h5v2H2zm7 0h9v2H9zM2 12h9v2H2zm11 0h5v2h-5zM2 16h4v2H2zm6 0h10v2H8z"/></svg>',
  },
  // T1308: records linked to themselves as an expandable tree.
  tree: {
    component: TreeWidget,
    label: 'Tree',
    description: 'Records linked to themselves as a hierarchy: org chart, categories, BOM, subtasks',
    defaultSize: { w: 10, h: 20 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 3h6v4H3zM11 8h6v4h-6zM11 14h6v4h-6zM6 7v9h5v-2H8V7z"/></svg>',
    // T2083: released to LIVE (the maintainer 2026-10-28) -- the northwind BOM tree runs on it
  },
  // T1309: kanban across two axes -- rows x columns, cards in the cells.
  matrix: {
    component: MatrixWidget,
    label: 'Matrix',
    description: 'Kanban across two axes: rows from one field, columns from another; drag a card to change both',
    defaultSize: { w: 24, h: 22 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M3 3h6v6H3zM11 3h6v6h-6zM3 11h6v6H3zM11 11h6v6h-6z"/></svg>',
  },
  // T1311: rules over tables with thresholds; firing ones on top.
  // T1537: the page-wide answer to "what happened", from panel.audit_log. Sibling
  // of the record History widget, which answers the same question for ONE row.
  // T2125: released to LIVE (the maintainer 2026-10-31).
  activity: {
    component: ActivityWidget,
    label: 'Activity',
    description: 'Who changed what across the tables you pick — from the audit log',
    defaultSize: { w: 8, h: 12 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm1-12a1 1 0 10-2 0v4a1 1 0 00.293.707l2.5 2.5a1 1 0 001.414-1.414L11 9.586V6z" clip-rule="evenodd"/></svg>',
  },
  alerts: {
    component: AlertBoardWidget,
    label: 'Alert board',
    description: 'Rules with thresholds -- overdue, out of stock, SLA red; what fires sits on top, a click opens the rows',
    defaultSize: { w: 10, h: 16 },
    icon: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"><path d="M10 2a6 6 0 00-6 6v3.6l-1.7 1.7A1 1 0 003 15h14a1 1 0 00.7-1.7L16 11.6V8a6 6 0 00-6-6zm0 16a2 2 0 002-2H8a2 2 0 002 2z"/></svg>',
  },
};

// Multi-view (slice 3a): the normalizer serves migrated table widgets as
// type "data". Route "data" through the same ViewRouter and reuse the Table
// card metadata. "table" stays a transitional alias (entry above) until
// nothing emits it; "data" is excluded from the picker as a Table alias.
WIDGET_REGISTRY.data = { ...WIDGET_REGISTRY.table };

// E7 S3: full-bleed master-detail page widget (left list + inline record
// detail). Excluded from the generic picker grid below -- the picker renders
// it as a dedicated card in the Data views section (replace-page confirm).
WIDGET_REGISTRY.master_detail = {
  component: MasterDetailWidget,
  label: 'Master detail',
  description: 'Full-page split: record list on the left, record detail inline on the right',
  defaultSize: { w: 24, h: 48 },
  icon: '',
};

// T2169: picker presets (Progress bar) live in ./presets.js -- import-free, so the
// config panel can read them without pulling every widget in through this file.
export { WIDGET_PRESETS, presetOf } from './presets';

/**
 * Get widget entry by type string.
 * Returns null if not found — caller should handle gracefully.
 */
export function getWidget(type) {
  return WIDGET_REGISTRY[type] ?? null;
}

/** Widget types the picker does not list as widgets: data/table are aliases that
 *  the view entries cover. master_detail is NOT here (T2494): since T1526 the one
 *  list is its only entrance, and skipping it left no way to add the widget. */
export const STUB_WIDGET_TYPES = new Set(['data', 'table']);

/** All registered, available widget types as array (for picker UI) */
