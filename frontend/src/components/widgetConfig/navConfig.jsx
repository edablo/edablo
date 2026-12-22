// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/navConfig.jsx
// Single source of truth for nav sections, icons, labels, and AVAILABILITY.
// Both WidgetConfigPanel (wcp:true items) and RecordLayoutDesigner (record:true items)
// import from here. Reorganising this file updates both panels automatically.
//
// T1083: NAV_AVAILABLE / NAV_DEFAULT / WCP_SECTIONS moved here out of
// WidgetConfigPanel. They answer "which items does THIS widget type have", which
// is the same register as "which items exist at all" -- and keeping the answer
// inside the panel meant a second panel (MasterDetailConfig, imported BY that
// one) could not read it without an import cycle, so it grew its own list
// instead. That local list is how master_detail ended up carrying a tab no
// other rail had ever heard of.
import {
  Rows3, Database, Filter, Users, Columns, Layers, ArrowUpDown, Palette,
  Layout, LayoutDashboard, MousePointer2, MousePointerClick, FunnelPlus,
  Wand2, Sigma, BadgeCheck, EyeDashed, ListTree,
} from 'lucide-react';

// NAV_SECTIONS: ordered sections with all possible nav items.
// item.wcp:true    => rendered in WidgetConfigPanel
// item.record:true => rendered in RecordLayoutDesigner
// Both panels show all their items (greyed when unavailable for the selected widget type).
export const NAV_SECTIONS = [
  {
    id: 'shared', label: 'Shared', color: 'blue',
    items: [
      // T1078 (the maintainer, 2026-08-18): `data` is now record:true and `linked_field`
      // is GONE, folded into it. The record designer's "Field" tab did the same
      // job this one does -- it says WHERE the widget takes its rows from. Only
      // the thing you point at differs: a table on a page, a link (or
      // lookup-of-link) field in a record, because a record widget is always
      // anchored to the mounted row. One concept, two pickers -- keeping two
      // ids, two icons and two labels for it was precisely what made the two
      // rails read as different controls. `ai_extract` goes record:true
      // for the same reason as visible_when in T1077: no REC_NAV_AVAILABLE entry
      // lists them, so they render permanently greyed rather than absent.
      // T1079: the `views` entry is GONE, not greyed. It was never in any
      // availability list -- not NAV_AVAILABLE, not NAV_DEFAULT, not the data
      // assembly (NAV_DATA_SHARED + per-view + NAV_DATA_ACCESS), not
      // REC_NAV_AVAILABLE, not recNavAvailable -- and WidgetConfigPanel hid it
      // with a dedicated `if(itemId==='views') return null`. So it was not a tab
      // that happened to be unavailable; it was no tab at all, and T1078 greying
      // it in the record rail only made the two panels disagree about a phantom.
      // The view picker is a bar above the rail in BOTH panels now, which is
      // where a scope switch belongs. (LinkedWidgetConfig keeps its own internal
      // `section === 'views'` branch -- different vocabulary, different file.)
      // T1080 (the maintainer 2026-08-18): `views` is a REAL tab again, and this time it
      // earns the slot -- T1079 deleted it as a phantom because nothing rendered
      // it and nothing ever enabled it. Now the Views tab IS the view selector
      // and manager in both panels (ViewTabsBar vertical), so it has a render
      // site, an availability entry, and something to do. The horizontal strip
      // above the rail is gone with it.
      { id: 'views',        wcp: true,  record: true  },
      { id: 'data',         wcp: true,  record: true  },
      { id: 'filters',      wcp: true,  record: true  },
      { id: 'display',      wcp: true,  record: true  },
      { id: 'visibility',   wcp: true,  record: true  },
      // T1074: the SECOND visibility gate gets its own tab, because the two are
      // not variants of one thing. `visibility` holds visibleTo -- WHO may see
      // this, enforced server-side, a secret. `visible_when` holds the T1073
      // condition -- WHETHER this record has anything to say through it, pure
      // presentation. One tab holding both read as "two ways of spelling the
      // same setting", which is how a decoration gets mistaken for a permission.
      // T1077 (the maintainer, 2026-08-18): wcp:true. The flag pair answers "does this
      // PANEL know the concept", not "is the tab usable right now" -- the second
      // question is what greying is for, and the rail greys whatever is missing
      // from NAV_AVAILABLE. That is the point -- both rails now carry the SAME
      // items in the SAME order, and the eye stops disappearing between two
      // panels that are meant to look alike. It was wcp:false for a "not built
      // yet" reason, which is exactly the case greying exists to express.
      // T1076 has since landed the page section's real condition source (the
      // stat arm), so `visible_when` IS in NAV_AVAILABLE.section_header now and
      // lights up there -- do not flip this back to false.
      { id: 'visible_when', wcp: true,  record: true  },
      { id: 'buttons',      wcp: true,  record: true  },
      // T1053 S11: T1047 gave section headers a badges tab and wired both the
      // render site (WidgetConfigPanel) and NAV_AVAILABLE / REC_NAV_AVAILABLE,
      // but never added the item HERE -- and both rails are built by filtering
      // this list, so the tab could not be reached in either panel. The icon and
      // the label were already in place below.
      { id: 'badges',       wcp: true,  record: true  },
    ],
  },
  {
    id: 'view', label: 'View', color: 'purple',
    items: [
      { id: 'columns',      wcp: true,  record: true  },
      { id: 'metrics',      wcp: true,  record: true  },   // T1031 S13: pivot rows+metrics
      { id: 'grouping',     wcp: true,  record: true  },
      // T1130 (the maintainer, 2026-08-24): Levels (the list tree) is its own chapter,
      // not a block appended below the root card config in Display. It has its
      // own stored key (view.typeConfig.levels), its own per-level filters and
      // its own card editor per level -- everything the rail exists to give a
      // slot to. It sits DIRECTLY under Grouping on purpose: the two are the
      // same axis and only one of them can be in force, so the exclusion the
      // ticket's S2 spells out inside the Grouping tab is at least visible in
      // the rail as adjacency.
      // record:true, deliberately NOT the record:false the ticket asked for.
      // The record designer DOES have a list-with-a-tree: a record-layout
      // `linked` widget in its Cards view carries the levels builder (T17 S5),
      // which is the parity the very next bullet of the same ticket asks to
      // keep. The record rail is built by filtering THIS list on record:true
      // (recordDesigner/constants.RECORD_NAV_SECTIONS), so record:false would
      // have made that tab unreachable and dropped a live feature.
      { id: 'levels',       wcp: true,  record: true  },
      { id: 'sort',         wcp: true,  record: true  },
      { id: 'colors',       wcp: true,  record: true  },
      { id: 'view_display', wcp: true,  record: true  },
      // T1128 (the maintainer, 2026-08-22): `list_table` is GONE, and this time it is a
      // deletion rather than another restoration. T1024 brought the tab back
      // after it had sat exported-but-unmounted for ~2.5 months -- and its own
      // comment recorded that nobody missed it, because the drill's own gear
      // kept writing the same `listTable` object all along. That is the answer,
      // not a footnote: the in-context editor is the one people use, and a nav
      // tab mirroring it is a second surface over one state. It was also greyed
      // for every widget type but `stat`, which is the rail entry T1123 exists
      // to stop multiplying. Configure the drill from inside the drill.
      { id: 'user_filters', wcp: true,  record: true  },
      { id: 'interactions', wcp: true,  record: true  },
      { id: 'ai_extract',   wcp: true,  record: true  },   // T25: PDF -> fields; T1078: record:true, greyed there (no REC_NAV_AVAILABLE entry lists it)
    ],
  },
];

export const NAV_ICONS = {
  views:         <Rows3             size={14}/>,   // T1080: back, and now with a render site
  data:          <Database          size={14}/>,   // T1078: also the record designer's link-field picker -- one source concept, one icon
  filters:       <Filter            size={14}/>,
  buttons:       <MousePointerClick size={14}/>,
  columns:       <Columns           size={14}/>,
  grouping:      <Layers            size={14}/>,
  levels:        <ListTree          size={14}/>,   // T1130: Layers is grouping's; a tree gets the tree
  metrics:       <Sigma             size={14}/>,
  sort:          <ArrowUpDown       size={14}/>,
  user_filters:  <FunnelPlus        size={14}/>,
  display:       <Layout            size={14}/>,
  view_display:  <LayoutDashboard    size={14}/>,
  colors:        <Palette           size={14}/>,
  interactions:  <MousePointer2     size={14}/>,
  visibility:    <Users             size={14}/>,
  visible_when:  <EyeDashed         size={14}/>,   // T1074: same icon as the marker the section wears
  ai_extract:    <Wand2             size={14}/>,
  badges:        <BadgeCheck        size={14}/>,
};

export const NAV_LABELS = {
  views: 'Views',       data: 'Data Source',  filters: 'Filters',   buttons: 'Buttons',
  // T1078: `linked_field: 'Field'` removed. A record widget's source picker is
  // the same tab as a page widget's -- it just points at a link instead of a
  // table -- so it wears the `data` id, icon and label in both rails.
  columns: 'Columns',   metrics: 'Metrics',   grouping: 'Grouping', sort: 'Sort',         user_filters: 'User Filters',
  levels: 'Levels',   // T1130

  // T1044 (the maintainer): the rail used to read "Display" and "View display" side by
  // side, which tells you nothing about which holds what. The word now appears
  // ONCE, on the tab where the work happens. MIND THE DIVERGENCE: nav id
  // 'display' is the RARE shared tab (title/frame/export, same for every widget
  // type) and renders as "Title & frame"; nav id 'view_display' is the
  // per-view type config (chart axes, row height, entry size) and renders as
  // plain "Display". Ids are load-bearing across NAV_AVAILABLE /
  // NAV_VIEW_ITEMS and stored active-tab state, so they stay as they are.
  display: 'Title & frame',   colors: 'Colours',     interactions: 'Interactions',
  view_display: 'Display',
  // T1074 (the maintainer): 'Visibility' had to go, because a section now has TWO gates
  // and neither is well described by it. This tab holds the ROLE chips -- who
  // may see the thing, enforced server-side -- so it reads 'Access', matching
  // the copy the tab itself already shows ("Who can see this section").
  // Deliberately NOT 'Accessibility', which the maintainer floated and left open: in an
  // interface that word means a11y (screen readers, contrast, keyboard), so a
  // permissions tab wearing it would be MORE confusing than the name it
  // replaced, not less. Ids stay put -- see the divergence note above; only the
  // label moves, so stored active-tab state keeps working.
  visibility: 'Access',
  visible_when: 'Visible',
  ai_extract: 'AI Extract',
  badges: 'Badges',
};

// The rail every panel renders: NAV_SECTIONS filtered to the wcp:true half.
// Full list, always -- greying is the rail's job, not this list's (T1077).
export const WCP_SECTIONS = NAV_SECTIONS.map(s => ({...s, items: s.items.filter(i => i.wcp).map(i => i.id)}));

// Which items are ENABLED per widget type. Everything absent renders greyed.
// T1083: moved here from WidgetConfigPanel -- see the file header.
// T1141 S10 (the maintainer, 2026-08-23): `visible_when` stops being a section-only axis
// on pages too. Every page widget gets it, through the STAT source T1076 built
// for page sections -- a page has nothing mounted, so the question a widget can
// ask is about a table, never about "this record". The arm is therefore chosen
// by where the widget lives rather than by a switch with a dead half.
// T1130: `levels` is deliberately in NO entry below. This map answers per WIDGET
// TYPE, and a tree is a property of the LIST VIEW, not of a widget -- so the
// answer lives in the per-view lists (WidgetConfigPanel.NAV_VIEW_ITEMS.list and
// LinkedWidgetConfig.VIEW_NAV.list). Every widget type that has no views at all
// therefore greys the item, which is the rail's normal way of saying "not here".
export const NAV_AVAILABLE = {
  stat:           ['data','filters','display','view_display','colors','interactions','visibility','visible_when'],   // T1048 S2: type config one slot down; T1128: list_table retired -- the drill configures itself
  grid:           ['data','filters','display','view_display','interactions','visibility','visible_when'],   // T1053 S10: row height is presentation, not source
  table:          ['data','columns','filters','grouping','sort','user_filters','display','view_display','colors','interactions','buttons','visibility','visible_when'],
  section_header: ['display','visibility','visible_when','buttons','badges','user_filters','interactions'],   // T1075: the section's PDF block and filter dropdowns leave Display for the slots their widget counterparts already use; T1076: visible_when, the stat arm
  text:           ['display','visibility','buttons','visible_when'],
  image:          ['data','view_display','display','interactions','visibility','visible_when'],   // T1048 S3: the source picker IS this widget's data; T1053 S7: fit/align and the link have their own homes
  // T1437: no 'colors'. The chapter was listed here, ColorsTab had no branch for it
  // and Chart reads no colorRules at all -- an offer that refused. A chart's colours
  // are a FIXED categorical palette by design (T100 D3), not per-row rules, so this
  // is not a gap to fill. Absent from this list means the rail renders it GREYED,
  // not missing (T1123): the designer sees that the chapter exists and that it does
  // not apply here, instead of setting a rule into a void.
  // T1777 S2: grouping -- "which field splits the series", same address as a table
  // T1778: metrics -- "what number is this", the address the pivot uses
  chart:          ['data','filters','metrics','grouping','sort','user_filters','display','view_display','interactions','visibility','visible_when'],
  map:            ['data','filters','user_filters','display','view_display','colors','interactions','buttons','visibility','visible_when'],   // T1446 (the maintainer 2026-09-06): buttons -- it lists the table's ROWS as stops, so the strip means the same here as beside a table title; T1404: Open record per role; T1437: colours -- the pin and the stop row paint from the table's rules, on screen and on paper  // T1776
  // T1777: view_display -- see viewDisplayCfgs/index.js for what is in it
  scanner:        ['data','filters','display','view_display','interactions','visibility','visible_when'],   // T1303; T1404: Filters narrow which rows a code may hit
   // T1446 (2026-09-06): buttons UNDECIDED, tracked as T1582 -- and deliberately not decided here. Scanner is the only widget where neither reason applies: it HAS a tableId and it opens records, so the strip would work; it is also a one-handed tool, not a list. The maintainer ruled on the four instruments, not on this one, so the honest state is a question with a number rather than a silence that reads like a decision.
   // T1404 step 2 (decision 2026-09-05): NO user_filters. What it lists is the SESSION's scan hits, not a row set from the table -- a condition on fields has nothing to apply to. It keeps `filters` (the developer narrows what a scan may match) and `interactions` (it does open records).
  // T1777: view_display -- see viewDisplayCfgs/index.js for what is in it
  timer:          ['data','filters','user_filters','display','view_display','colors','interactions','buttons','visibility','visible_when'],   // T1446 (the maintainer 2026-09-06): buttons, same strip as the table; T1304; T1404 step 2: user filters over today's entries; T1404: colours + Open record: Filters narrow today's list
  calculator:     ['data','display','visibility','visible_when'],   // T1310: Data = inputs + formulas; no table, so no Filters
   // T1404 step 5 (decision 2026-09-05): NO data chapters, and that is the answer, not a gap. This widget has NO tableId at all -- `data` here is its OWN inputs and formulas -- so filters / user_filters / sort / colors would have no rows to act on and Open record nothing to open.
   // T1446 (2026-09-06): NO buttons, same reason one line up -- an action button runs against a tableId, and this widget has none. Written down because the four instruments beside it DID get the strip, and silence here would read as the same oversight T1446 was closing.
  wizard:         ['data','display','visibility','visible_when'],   // T1306: Data = table + form; the form itself is shaped in the forms manager
   // T1404 step 5 (decision 2026-09-05): NO data chapters. It renders RecordFormModal inline to CREATE one record; it never lists a set, so there is nothing to filter, sort or colour. `data` = table + form, which is all it needs.
   // T1446 (2026-09-06): NO buttons -- it never lists a set, so there is no row the strip could act on.
  scheduler:      ['data','filters','user_filters','display','view_display','colors','interactions','buttons','visibility','visible_when'],   // T1446 (the maintainer 2026-09-06): buttons, same strip as the table; T1307; T1404: Open record per role, then step 2 user filters, step 4 colours  // T1776
  tree:           ['data','filters','display','view_display','sort','user_filters','colors','interactions','buttons','visibility','visible_when'],   // T1308; T1388 S1: view_display = card + row height + Auto/Fixed, which T1381 had parked under Data; T1391: interactions = open record (moved from Data) + user search / row height, each per ROLE; T1392: sort = SIBLING order (field + direction), a flat sort would tear the hierarchy; T1393: user_filters keep the FAMILY (a hit stays with every ancestor, treeModel.matchingIds), evaluated in the browser; T1394: colors = the table's rule editor and the table's resolver on the card row
  matrix:         ['data','filters','sort','user_filters','display','view_display','colors','interactions','buttons','visibility','visible_when'],   // T1446 (the maintainer 2026-09-06): buttons, same strip as the table; T1309; T1404: Open record per role, then step 2 user filters, step 4 colours, step 3 sort = order of the cards INSIDE a cell (the axes are their field's option order -- not this widget's call)  // T1776
  activity:       ['data','display','interactions','visibility','visible_when'],   // T1537: data = tables + window + limit + what counts; interactions = which layout a click opens
   // T1537: NO filters / user_filters / sort / colors, and each for its own reason, not one blanket one. The stream is not a row view of ONE table, so a widget-wide filter would have no table to bind to (the same argument the alert board makes one line up). Sort is fixed newest-first because that IS the widget -- an activity feed in another order is a different thing wearing its name. Colours act on rows of data; these rows are events.
   // T1537: NO buttons -- an action button runs against one table, and a stream spans several.
  // T1777: view_display -- see viewDisplayCfgs/index.js for what is in it
  // T1311: every rule carries its own table and filter.
  // T1446: two foreign comments were removed from this line -- they described
  // `map` (T1233) and `chart` (T1039/T1043) and had been read as saying
  // something about the alert board.
  // T1777: the note lives ABOVE the entry now. Appending to it cost the line
  // budget the moment `view_display` was added, and the same shape made a
  // sibling entry invisible to a regex-anchored gate (KL-460).
  alerts:         ['data','display','view_display','visibility','visible_when'],
   // T1404 (decision 2026-09-05): NO widget-level filters and NO interactions. Each RULE carries its own tableId + filters, so a widget-wide filter would be a second, contradicting place to say the same thing; and the board opens no record (it dispatches edablo:stat-click to the drill list).
   // T1446 (2026-09-06): NO buttons, and for the same reason -- the table lives per RULE here, and an action button runs against ONE table, so there is nothing widget-wide to point it at.
  // T1094: user_filters. The pivot renderer had read userTabs/allTab/defaultTabId
  // and mounted the tab bar since T1031, but no availability entry listed the
  // tab -- so the layer worked at RUNTIME while its only editor sat greyed, and
  // the config was reachable through POST /api/page-config alone. Chart (T1036)
  // is the precedent for the pair; both widgets carry the same flat envelope, so
  // UserFiltersTab's `c={draft}` writes exactly where the renderer reads.
  pivot:          ['data','filters','metrics','grouping','user_filters','display','view_display','interactions','visibility','visible_when'],   // T1031 S13: matrix -> its own tab; T1048 S1: appearance one slot down
  view:           ['display','visibility','visible_when'],
  // T1083: master_detail joins the registry instead of hand-writing its own
  // rail. `views` is greyed on purpose -- the widget has exactly ONE fixed list
  // view, so a view manager would offer a choice that does not exist. The two
  // shell keys (list width, right-pane record layout) are NOT a slot of their
  // own any more; they open `view_display`, which is where the linked
  // master-detail view has kept them since T962.
  // T1951 (the maintainer 2026-10-20): 'colors' is back. T1437 took it away on the premise
  // that master detail only composes other widgets and has nothing of its own to
  // paint -- false: the LEFT list is a ListView fed by envelope.views[0].typeConfig,
  // and its cardStyle paints every card through rowPaint(colorRules). Rules saved
  // before T1437 kept painting (whole cards, blinking) with no editor left to change
  // them. MasterDetailConfig never lost its ColorsTab branch, so this line is the
  // whole switch: the table's rule editor, written through chEnv onto view 0.
  // T2091 (the maintainer 2026-10-29): NO 'visible_when'. The rail offered it, but the whole
  // panel goes to MasterDetailConfig, which renders nothing for that id -- a chapter
  // that opened onto an empty pane (found by the T2089 panel<->schema mirror). Zero
  // master_detail widgets on any tenant carried config.visibleWhen (measured on production
  // 2026-10-30), so nothing stored loses its editor. Wanted back = its own ticket,
  // with a real editor in MasterDetailConfig.
  master_detail:  ['data','filters','display','visibility','buttons','grouping','sort','view_display','user_filters','colors','interactions'],
};
export const NAV_DEFAULT = ['data','filters','display','colors','interactions','visibility'];
