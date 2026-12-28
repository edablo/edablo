// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Gallery/index.jsx
// "Gallery" view renderer for multi-view ('data') widgets (F17 S1).
// Multi-column CSS grid of cards: photo ON TOP, configured text lines below.
// The card is the SHARED MiniatureCard in its vertical variant
// (photoSide:'top') -- the only difference vs the Miniatures view is the photo
// position and the layout (Miniatures = photo left/right + vertical stack;
// Gallery = photo top + auto-fill multi-column grid). Plugs into
// VIEW_RENDERERS keyed by view.type='gallery'. Self-contained on the data
// side (getBrFields + getBrTableData, the same primitives Miniatures/Kanban
// use), so it honors scopeRowIds when hosted inside the linked record widget.
//
// config keys (view.typeConfig + shared, flattened by viewToFlat):
//   tableId, filters - shared source + developer filter -> server WHERE
//   setupSort        - view.sort [{id:'field_XXXX', desc}] -- dev default sort,
//                      applied CLIENT-SIDE (same numeric/date/locale-aware
//                      compare as Kanban's setupSort handling)
//   grouping         - view.group [{fieldId, desc, defaultCollapsed}] -- dev
//                      default grouping, nested levels supported. Self-
//                      contained group-tree builder (mirrors
//                      useTableSortGroup.buildGroupTree, adapted for Gallery's
//                      plain row objects instead of react-table rows). Group
//                      header uses the shared groupDisplayValue renderer
//                      (Table/List parity). Collapse state persists per user
//                      (localStorage, widget+view key -- Kanban collapse
//                      parity), seeded from defaultCollapsed when the grouping
//                      definition changes.
//   photoFieldId     - attachment field for the photo (string field id, D3);
//                      unset -> auto: first Attachment field of the table
//                      (the photo is the essence of this view); a row without
//                      an attachment shows a gray placeholder; a table with
//                      no Attachment field at all -> text-only cards
//   cardSize         - 'S'|'M'|'L' -> photo box ~64/128/256 px + column width
//   photoFit         - 'contain' (default: the whole picture) | 'cover' (fills the
//                      photo box, cropped at the edges; T2618)
//   lines            - [{ size:'main'|'small', fields:[{fieldId}],
//                         visibility:'always'|'hover' }] -- per-line
//                      visibility replaces the Airtable Minimal/Simple/Rich
//                      presets; 'always' renders on the card, 'hover' lines
//                      render as a no-reflow overlay card (S3)
//   colorRules       - reused background/leftBorder rules (_evalRule)
//   allowEnlarge     - card click -> edablo:open-record (default true)
//   title, titleMode - optional heading
//
// Photos render ONLY as <img loading="lazy"> (inside MiniatureCard) -- never
// CSS background-image (learning 191f8ed: the browser fetches + decodes ALL
// bg images in the DOM regardless of visibility).

import { useState, useEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { collatorCompare, sortBySetup } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads; T1836: one setup sort
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { isAttachmentField } from '../../utils/fieldMeta';
import { GalleryHorizontal, ChevronRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import useOpenRecord from '../../hooks/useOpenRecord';
import MiniatureCard from '../../components/MiniatureCard';
import useCardActions, { CardQuickActions, cardActionFieldIds } from '../../hooks/useCardActions';   // T1836
import usePrintState from '../../hooks/usePrintState';           // T45 S6
import { cardDefOf, printFieldIds, printableColorRules } from '../../utils/printState';
import { rowPaint, channelBlinkStyle, groupDisplayValue } from '../../components/table/tableHelpers';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import useRowsMinusDeleted from '../../hooks/useRowsMinusDeleted';
import WidgetActionButtons, { hasWidgetActionButtons } from '../../components/WidgetActionButtons';
import UserFilterBar from '../../components/UserFilterBar';
import useUserFilters from '../../hooks/useUserFilters';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015
import { useTheme } from '../../context/ThemeContext';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1449: config now reaches a hook dep array (KL-698)
import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1449: schema -> narrowed rows, with the scoping
import useGroupCollapse from '../../hooks/useGroupCollapse';
import { useHeightCap } from '../useHeightCap';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar

// cardSize -> photo box height (px) + min column width for the auto-fill grid.
const CARD_CFG = { S: { photoH: 64, minW: 150 }, M: { photoH: 128, minW: 210 }, L: { photoH: 256, minW: 300 } };
import { defaultTitleMode } from '../../utils/titleModeDefaults';
const GRID_GAP = 10;
const rid = (row) => row?.Id ?? row?.id;

// -- Grouping engine (self-contained, mirrors useTableSortGroup.buildGroupTree
// but reads PLAIN row objects -- Gallery has no react-table instance, unlike
// Table/List). Pure module-level functions, no closure over component state.
const _GRP_NUM_UIDT  = new Set(['Number','Decimal','Currency','Percent','FormulaNumber','Rating','Duration','AutoNumber','Count']);
const _GRP_DATE_UIDT = new Set(['Date','DateTime','CreatedTime','LastModifiedTime']);
function _galleryGroupKeyStr(v) {
  if (v == null || v === '') return '__empty__';
  if (Array.isArray(v)) { const s = v.map((x) => (x && typeof x === 'object') ? (x.value ?? x.title ?? String(x.Id ?? x.id ?? '')) : String(x)).filter(Boolean).join(', '); return s || '__empty__'; }
  if (typeof v === 'object') return String(v.value ?? v.title ?? v.Id ?? v.id ?? '') || '__empty__';
  return String(v);
}
function buildGalleryGroupTree(rows, levels, schemaMap, parentPath = '') {
  if (!levels || !levels.length || !rows.length) return null;
  const [level, ...rest] = levels;
  const field = schemaMap[String(level.fieldId)];
  const dataKey = field?.title ?? level.fieldId;
  const grouped = new Map();
  for (const row of rows) {
    const ks = _galleryGroupKeyStr(row[dataKey]);
    if (!grouped.has(ks)) grouped.set(ks, { ks, rawVal: row[dataKey], rows: [] });
    grouped.get(ks).rows.push(row);
  }
  const uidt = field?.uidt ?? '';
  const sorted = Array.from(grouped.values()).sort((a, b) => {
    if (a.ks === '__empty__') return 1;
    if (b.ks === '__empty__') return -1;
    let cmp;
    if (_GRP_DATE_UIDT.has(uidt)) cmp = new Date(a.ks) - new Date(b.ks);
    else if (_GRP_NUM_UIDT.has(uidt)) cmp = parseFloat(a.ks) - parseFloat(b.ks);
    else cmp = collatorCompare(a.ks, b.ks);
    return level.desc ? -cmp : cmp;
  });
  return sorted.map((g) => {
    const pathKey = parentPath ? `${parentPath}||${level.fieldId}:${g.ks}` : `${level.fieldId}:${g.ks}`;
    return {
      pathKey, fieldId: String(level.fieldId), rawVal: g.rawVal,
      defaultCollapsed: level.defaultCollapsed ?? false, rows: g.rows,
      children: rest.length ? buildGalleryGroupTree(g.rows, rest, schemaMap, pathKey) : null,
    };
  });
}

// T2508: a field just picked for grouping comes with the NEXT rows. Until then every row would
// fall into one group "Empty" and all cards be drawn again, so the old arrangement stays.
function groupValuesHere(grouping, rows, schemaMap) {
  if (!rows?.length) return true;
  return grouping.every((g) => { const f = schemaMap[String(g.fieldId)]; return !f || f.title in rows[0]; });
}

// The photo field: the configured field_XXXX (string keying, D3) when it shows attachments (a picked
// Lookup too, as Kanban, T2396); otherwise the table's first Attachment. T2494: the row request asks
// here as well, so the "auto" photo is really fetched.
function photoFieldOf(list, photoFieldId) {
  const cfg = (photoFieldId != null && photoFieldId !== '') ? list.find((f) => String(f.id) === String(photoFieldId)) : null;
  if (cfg && (isAttachmentField(cfg) || cfg.uidt === 'Lookup')) return cfg;
  return list.find((f) => f.uidt === 'Attachment') || null;
}

export default function GalleryWidget({ config = EMPTY_OBJECT, viewNav, actionWidgetId = null, widgetId = null, onHeightChange, scopeRowIds = null, fullBleed = false, onUnlinkRow = null, toolbarSlot = null, onTypeConfigChange = null }) {
  const emitOpenRecord = useOpenRecord();
  const {
    tableId, filters, setupSort = EMPTY_LIST, grouping = null,
    photoFieldId = null, cardSize = 'M', photoFit = 'contain', lines, colorRules = EMPTY_OBJECT,
    title, titleMode = defaultTitleMode('gallery'), headingSize, align = 'left', allowEnlarge = true, recordLayoutId = null, recordSectionId = null,
    buttons = [],   // T787: header action buttons, same as every other page widget
    userTabs = [], userDropdowns = [], allTab = null, defaultTabId = null, filterPersistence = 'remember', userTabsEnabled = true, userDropdownsEnabled = true,
    cardActions = null,   // T1836: swipe / desktop-button quick actions
  } = config;
  const { photoH, minW } = CARD_CFG[cardSize] ?? CARD_CFG.M;

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { theme } = useTheme();
  const { t } = useTranslation('common');
  const _isDark = theme === 'dark';

  const [schema, setSchema] = useState({ map: {}, list: [] });
  const [rawRows, setRows] = useState(null);
  // T798: a record deleted by an action button leaves the gallery immediately
  // instead of waiting for the SSE echo. Read-time filter -- setRows and the
  // refetch keep seeing the untouched list.
  const rows = useRowsMinusDeleted(tableId, rawRows);
  const quick = useCardActions({ config: cardActions, schemaMap: schema.map, tableId, pageId, widgetId: actionWidgetId || widgetId, rows: rawRows });   // T1836
  const [err, setErr] = useState(null);
  const rootRef = useRef(null);
  const scrollRef = useRef(null);

  // -- T88 S2: curated user filters (designer tabs + dropdowns) ----------------
  // Same shared useUserFilters hook + UserFilterBar as Table / List / Kanban: the
  // hook owns runtime state + per-widget LS persistence + WHERE derivation and is
  // schema-agnostic, so the dropdown bar's picker options come from THIS view's own
  // schema fetch (contract in the useUserFilters header). visibleUser* hide the
  // designer's hidden presets from the end-user. `userFilterWhere` is AND-ed into
  // the gallery fetch WHERE below, next to the developer filter.
  const wId = actionWidgetId || widgetId;
  const visibleUserTabs      = useVisibleUserTabs(userTabs);   // T1012: hidden + role allowlist, one definition
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: FULL config lists in -- the bar renders the visible ones, and a move
  // resolved against those would drop what this session cannot see.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    userFilterWhere,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wId, defaultTabId, filterPersistence,
  });
  // Picker option lists keyed by field id -- same { title, color:hex } shape the
  // table builds; single-select fields carry their options in the schema fetch.
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema.list ?? []), [schema]);

  const photoField = useMemo(() => photoFieldOf(schema.list, photoFieldId), [photoFieldId, schema]);

  const whereStr = useMemo(
    () => andWhereStrings([toWhereString(filters), userFilterWhere]),
    [JSON.stringify(filters || {}), userFilterWhere],
  );

  // Optional scopeRowIds restricts the fetch to the host record links (E1 S7a).
  const _scoped = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';

  // T45 S6: print AS a gallery (a grid of cards), not as a table.
  usePrintState(actionWidgetId || widgetId, () => {
    if (!tableId) return null;
    // T795/T802: photoHeight and minW travel too -- the printout sizes its photo
    // box AND counts its columns from the SAME cardSize the screen uses
    // (CARD_CFG above), instead of one hard-coded height and a fixed four columns.
    const card = { ...cardDefOf(config), photoFieldId: photoField ? String(photoField.id) : null, photoSide: 'top', photoHeight: photoH, photoFit, minW };   // gallery cards are photo-on-top
    return {
      kind: 'view', viewType: 'gallery', tableId,
      filters: whereStr || '',
      scopeRowIds: _scoped ? scopeRowIds : null,
      sort: setupSort || [],
      groupBy: grouping ? [grouping].flat().filter(Boolean) : [],
      fieldIds: printFieldIds(card, [colorRules?.backgroundField, colorRules?.leftBorderField]),
      card,
      colorRules: printableColorRules(colorRules),   // T288: cards keep their colour on paper
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  // T1449: the columns this widget reads -- the SAME list the print state
  // publishes above. If the paper needs a column so does the screen, and one
  // list means the two cannot drift apart about what this widget reads.
  const wantFieldIds = useMemo(
    // cardDefOf(config), not the print state's `card`: that one is scoped to its
    // callback, and printFieldIds reads only the field ids anyway -- the photo
    // geometry the print card adds is not a column.
    () => printFieldIds(cardDefOf(config), [colorRules?.backgroundField, colorRules?.leftBorderField, ...cardActionFieldIds(cardActions), ...[grouping].flat().map((g) => g?.fieldId), ...(setupSort || []).map((s) => s?.id)]),   // T2494: group and sort fields need not be on the card
    [config, colorRules, cardActions, grouping, setupSort]);

  // T1449: schema first, then rows narrowed BY that schema -- the shape Tree,
  // Scheduler and Matrix already share (T1474). The two used to go in parallel,
  // which is exactly why the row request could not name its columns, and a
  // request that names none asks for every column of every row: measured at
  // 141 MB / 28.4 s against 2.6 MB / 0.59 s on the same table (rowFieldsParam.js).
  // `rowIds` and `scopeEmpty` are passed through deliberately: without them a
  // linked host with nothing linked would fetch the WHOLE table and render
  // perfectly, showing the wrong rows.
  const reload = useSchemaThenRows({
    tableId, pageId, wid: actionWidgetId || widgetId,
    wantFieldIds, where: whereStr, lastEvent,
    wantFromSchema: (sch) => { const p = photoFieldOf(sch, photoFieldId); return p ? [p.id] : []; },   // T2494: the "auto" photo
    rowIds: rowIdsParam, scopeEmpty: _scopeEmpty,
    setSchema: sch => setSchema({ list: sch, map: Object.fromEntries(sch.map(f => [f.id, f])) }),
    setRows, setErr, errText: 'Failed to load',
  });

  useEffect(() => { reload(); }, [reload]);

  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);

  // Dev default sort (client-side): same numeric-aware / date-aware / locale
  // compare Kanban uses for its setupSort. Runs before grouping so groups get
  // pre-sorted rows (mirrors Table/List: sort THEN group).
  const sortedRows = useMemo(() => (rows ? sortBySetup(rows, setupSort, schema.map) : []), [rows, setupSort, schema]);

  // Dev default grouping (client-side, nested levels): builds a group tree over
  // the already-sorted rows. null when no grouping configured -> ungrouped grid.
  const activeGrouping = useMemo(() => (Array.isArray(grouping) && grouping.length && groupValuesHere(grouping, rows, schema.map) ? grouping : null), [grouping, rows, schema]);
  const groupTree = useMemo(() => {
    if (!activeGrouping || rows == null) return null;
    return buildGalleryGroupTree(sortedRows, activeGrouping, schema.map);
  }, [activeGrouping, sortedRows, schema]);

  // T895: collapse state comes from the shared resolver (Table/List parity). Gallery
  // keeps its localStorage persistence -- per user, per widget+view, the same pattern
  // as Kanban's stack collapse -- so the key travels in. Values written before T895
  // were a bare array of collapsed pathKeys; the reader ignores that shape and the
  // next write replaces it.
  const groupCollapseKey = 'edablo_gallery_group_collapsed_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const {
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
  } = useGroupCollapse({ grouping: activeGrouping, storageKey: groupCollapseKey });
  const anyCollapsed = anyGroupCollapsed(groupTree);


  // Default: one always-visible main line with the primary field.
  const effectiveLines = useMemo(() => {
    const ls = Array.isArray(lines) ? lines.filter((l) => l && Array.isArray(l.fields) && l.fields.length) : [];
    if (ls.length) return ls;
    const primary = schema.list.find((f) => f.primary);
    return primary ? [{ size: 'main', fields: [{ fieldId: primary.id }], visibility: 'always' }] : [];
  }, [lines, schema]);

  // F17 decision 2: per-line visibility. The card shows the 'always' lines;
  // 'hover' lines render as a no-reflow overlay card (S3): an absolutely
  // positioned expanded card ABOVE the grid (z-index + shadow) -- neighbors
  // never move, the base card keeps the cell height.
  const alwaysLines = useMemo(() => effectiveLines.filter((l) => l.visibility !== 'hover'), [effectiveLines]);
  const hoverLines = useMemo(() => effectiveLines.filter((l) => l.visibility === 'hover'), [effectiveLines]);
  // T2663: buttons that always stand under the card would be covered by the hover card, so every line shows.
  const allShown = quick.any && quick.buttons === 'always';
  const hasHover = hoverLines.length > 0 && !allShown;
  const [hovered, setHovered] = useState(null);

  // Card background / left-border from the reused color-rules system.
  const cardStyle = useCallback((row) => {
    const out = {};
    // T276: rules first, then colorRules.<channel>Field (single-select fallback);
    // fromField hues are the final chip color, rule hues keep the pastel mix.
    const { bg: _bg, border: _bd, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, row, schema.map, _isDark);
    if (_bg) Object.assign(out, { background: _bgColor }, _ink);
    if (_bd) out.borderLeft = '3px solid ' + _bd.hue;
    Object.assign(out, channelBlinkStyle(_bg, out.background, _bd) ?? {});
    return out;
  }, [colorRules, schema, _isDark]);

  // T1464: same shape as the six widgets gated first, so ONE contract covers
  // them all and test_open_record_layout.cjs recognises it without being
  // taught a second spelling.
  const canOpen = !!recordLayoutId, clickable = !!allowEnlarge && canOpen;   // T1808: the affordance asks what the action asks (T1633)
  const openRecord = useCallback((row) => {
    const rowId = rid(row);
    if (rowId == null) return;
    if (!canOpen) return;
    // T248: honour the Interactions record-layout pick (previously dropped here)
    // + the open-at-section deep-link.
    emitOpenRecord({ tableId, rowId, pageId, widgetId: actionWidgetId || widgetId, layoutId: recordLayoutId ?? undefined, sectionId: recordSectionId ?? undefined });
  }, [tableId, pageId, actionWidgetId, widgetId, recordLayoutId, recordSectionId, emitOpenRecord]);

  const hasToolbar = (viewNav && viewNav.canSwitch) || (title && titleMode !== 'off') || !!toolbarSlot || hasWidgetActionButtons(buttons);

  // T80 S5: shared Auto/Fixed height cap (measures the card grid + chrome).
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    contentKey: rows?.length ?? 0, ready: rows != null, defaultAuto: true, fullBleed,
  });

  if (!tableId) {
    return <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source.</div>;
  }

  const baseDef = { photoFieldId: photoField ? String(photoField.id) : null, photoSide: 'top', photoHeight: photoH, photoFit, lines: allShown ? effectiveLines : alwaysLines };
  const fullDef = { ...baseDef, lines: effectiveLines };
  const photoOnly = baseDef.lines.length === 0;

  // Auto-fill card grid for one row list -- the ungrouped path AND every
  // group's leaf section render through this (single source of the card
  // markup + hover-overlay behavior).
  const renderCardGrid = (list) => (
    <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${minW}px, 1fr))`, gap: GRID_GAP }}>
      {list.map((row, ri) => {
        const rowId = rid(row) ?? ri;
        const st = cardStyle(quick.rowOf(row));
        const isHov = hasHover && hovered === rowId;
        return (
          <div key={rowId} className={'relative ' + (isHov ? 'z-10' : '')}
            onMouseEnter={hasHover ? () => setHovered(rowId) : undefined}
            onMouseLeave={hasHover ? () => setHovered((h) => (h === rowId ? null : h)) : undefined}>
            <CardQuickActions actions={quick} row={row}><MiniatureCard
              as={clickable ? 'button' : 'div'}
              def={baseDef}
              hideBody={photoOnly}
              row={quick.rowOf(row)} schemaMap={schema.map}
              onClick={clickable ? () => openRecord(row) : undefined}
              onUnlink={(onUnlinkRow && rid(row) != null) ? () => onUnlinkRow(rid(row)) : undefined}
              className={(clickable ? 'hover:border-accent/60 hover:shadow-sm cursor-pointer ' : 'cursor-default ') + 'transition-all'}
              style={st} /></CardQuickActions>
            {isHov && (
              <div className="absolute inset-x-0 top-0 z-20">
                <MiniatureCard
                  as={clickable ? 'button' : 'div'}
                  def={fullDef}
                  row={quick.rowOf(row)} schemaMap={schema.map}
                  onClick={clickable ? () => openRecord(row) : undefined}
                  onUnlink={(onUnlinkRow && rid(row) != null) ? () => onUnlinkRow(rid(row)) : undefined}
                  className={(clickable ? 'cursor-pointer ' : 'cursor-default ') + 'shadow-menu ring-1 ring-accent/30'}
                  style={st} />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );

  // Grouped section: collapsible header (shared groupDisplayValue label + row
  // count, Table/List parity) -- a leaf level renders renderCardGrid for its
  // rows, a non-leaf level recurses into its children, indented.
  const renderGroupSection = (g, depth) => {
    const isCollapsed = isGroupCollapsed(g);
    return (
      <div key={g.pathKey} style={depth ? { marginLeft: depth * 16 } : undefined}>
        <div
          onClick={() => toggleGroupCollapsed(g)}
          className="flex items-center gap-1.5 select-none cursor-pointer rounded-lg border border-line hover:bg-accent-bg/50 px-2 mb-2"
          style={{ height: 30, background: depth === 0 ? 'var(--surface-2)' : 'var(--canvas)' }}>
          <ChevronRight size={14} style={{ transform: isCollapsed ? 'none' : 'rotate(90deg)', transition: 'transform 0.15s', color: 'var(--fg-muted)', flexShrink: 0 }} />
          {groupDisplayValue(schema.map, g.fieldId, g.rawVal)}
          <span className="text-2xs" style={{ color: 'var(--fg-muted)', background: 'var(--line)', padding: '1px 7px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 600 }}>{g.rows.length}</span>
        </div>
        {!isCollapsed && (
          g.children
            ? <div className="space-y-3 mb-3">{g.children.map((c) => renderGroupSection(c, depth + 1))}</div>
            : <div className="mb-3">{renderCardGrid(g.rows)}</div>
        )}
      </div>
    );
  };

  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden">
      {hasToolbar && (
        <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">
          {title && titleMode !== 'off' && (
            <span className={'font-semibold text-fg-2 truncate flex items-center gap-1 ' + toolbarTitleCls(headingSize, align, 'text-xs')}><GalleryHorizontal size={12} className="shrink-0 text-fg-muted" />{title}</span>
          )}
          <div className="ml-auto flex items-center gap-1.5">
            {err && <span className="text-2xs text-red-500">{err}</span>}
            {toolbarSlot}
            {/* T787: buttons sit LEFT of the view picker -- the picker keeps the
                far right edge on every toolbar (T779). */}
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
            {viewNav && viewNav.canSwitch && (
              <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
            )}
          </div>
        </div>
      )}
      {/* T88 S2: curated user filters through the shared table-faithful bar (dropdown
          on its own row when tabs are also active). Self-nulls when nothing is
          configured, so an unfiltered gallery adds no strip. useHeightCap measures
          scrollRef's offset from rootRef, so the bar's height is already in chrome. */}
      <UserFilterBar
        userTabs={visibleUserTabs}
        allTab={allTab}
        userDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled}
        userDropdownsEnabled={userDropdownsEnabled}
        onReorderUserTabs={onReorderTabs}
        onReorderUserDropdowns={onReorderDropdowns}
        activeTabId={activeTabId}
        setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues}
        setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues}
        fieldOptions={userFilterFieldOptions}
        tableId={tableId}
        optionsCtx={{ pageId, widgetId: wId }}   // T868
        layout="stacked"
      />
      {/* Group summary bar (List parity): record + group count, collapse-all
          toggle. Self-nulls when no grouping is configured. */}
      {activeGrouping && groupTree && (
        <div className="text-2xs flex items-center gap-1.5 px-2 py-1 border-b border-line shrink-0 select-none" style={{ color: 'var(--fg-faint)' }}>
          <button type="button"
            onClick={() => (anyCollapsed ? expandAllGroups() : collapseAllGroups())}
            title={anyCollapsed ? t('tree.expandAll') : t('tree.collapseAll')}
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '1px 3px', lineHeight: 0, color: 'var(--fg-faint)', transition: 'color 0.15s' }}
            className="hover:text-accent">
            <ChevronRight size={14} style={{ transform: anyCollapsed ? 'rotate(0deg)' : 'rotate(90deg)', transition: 'transform 0.15s' }} />
          </button>
          <span>{groupTree.length} {groupTree.length === 1 ? 'group' : 'groups'} &middot; {sortedRows.length} {sortedRows.length === 1 ? 'record' : 'records'}</span>
        </div>
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 px-2 py-2" style={{ maxHeight: scrollCapPx, overflowY }}>
        {rows == null ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : rows.length === 0 ? (
          <div className={(fullBleed ? 'h-full ' : 'py-8 ') + 'flex items-center justify-center text-xs text-fg-faint'}>{t('viewState.noRecords')}</div>
        ) : activeGrouping && groupTree ? (
          <div className="space-y-3">{groupTree.map((g) => renderGroupSection(g, 0))}</div>
        ) : renderCardGrid(sortedRows)}
      </div>
    </div>
  );
}
