// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Tree/index.jsx
// T1308: Tree -- records of one table linked to themselves (a "Parent" link
// field) as an expandable hierarchy: org chart, categories, BOM, subtasks.
// Every row is fetched once through the widget context (developer + section
// filters apply); the forest is built client-side (treeModel.js), a row
// whose parent was filtered out becomes a root rather than vanishing, a row
// on two parents shows under both, cycles are never followed. A search box
// keeps the hits and the path to them. Click opens the record (T1305 rule:
// the layout picked in setup, or the table's row-click pin).
//
// config keys: tableId, parentFieldId (link_row to the SAME table),
//   labelFieldId, extraFieldId (a second column shown faint), startOpen
//   ('all' | 'roots' | 'none'), showCounts, recordLayoutId, filters, plus the
//   CommonFields chrome.

import { useState, useEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { ChevronRight, ChevronDown, Search, ListTree, ExternalLink, AlertTriangle, Loader2, ChevronsDownUp, ChevronsUpDown, AlignJustify, RotateCcw } from 'lucide-react';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import WidgetHeader from '../../components/WidgetHeader';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';   // T1388 S6: the table's Buttons chapter
import ViewSwitcher from '../../components/ViewSwitcher';   // T1373 S1: as a VIEW of a data widget the tree carries the switcher itself, like every renderer
import { HEADING_SIZE } from '../../utils/textSizes';
import { parentIdsOf, buildTree, flatten, matchingIds, treeCard } from './treeModel';
import { collatorCompare } from '../../utils/sortingFns';   // one collation for every label the user reads
import MiniatureCard from '../../components/MiniatureCard';   // T1381: the row's content is a card def
import useCardActions, { CardQuickActions, cardActionFieldIds } from '../../hooks/useCardActions';   // T1836
// T1386: the SAME height mechanism list/gallery/miniatures use. Its own notes
// call out the case that matters here -- "a body that grows on its own (Levels
// expanding a node)" -- which is exactly a tree branch opening.
import { useHeightCap } from '../useHeightCap';
import { PX_MAP } from '../../components/table/tableHelpers';   // T1387: the table's row-height ladder, in px
import { CARD_ROW_HEIGHT_DEFAULT } from '../../components/widgetConfig/RowHeightControl';   // T1387: one default, two readers
// T1391: every Interactions op is per ROLE. canSeeByPerms is the same gate
// Pivot puts on its export; the persistence trio is the same one TableGrid uses
// for the viewer's row height, so the two widgets forget and remember alike.
import { ROW_HEIGHT_LADDER } from '../../components/widgetConfig/RowHeightControl';
import { useAuth } from '../../context/AuthContext';
import { canSeeByPerms } from '../../utils/roles';
import { readJSON, writeJSON, removeKey, tableStateKey } from '../../utils/storage';
import SmartPortal from '../../components/SmartPortal';
import { MenuSurface, MenuItem, MenuSeparator } from '../../components/MenuPrimitives';
// T1393: the SAME curated user-filter layer Chart/Table/List/Kanban mount --
// hook, reorder, bar -- so the designer's tabs and dropdowns are configured
// and drawn one way everywhere. What differs in a tree is WHERE the filter is
// applied: not in the server WHERE (that would drop a matching row's parents
// and, with them, its place in the hierarchy) but in the browser, as a
// predicate that keeps a hit together with every ancestor -- treeModel's
// matchingIds, the same rule the search box has used since T1308.
import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1474: schema -> narrowed rows, with the generation guard
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1474: the block five widgets used to paste
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1474: the bar plus its show-condition, five widgets deep
import { evalNode } from '../../utils/conditionEval';
import { useLocalTabCounts } from '../../hooks/useTabCounts';   // T2252
// T1394: colour rules -- the TABLE's resolver and the table's pastel mix, not a
// tree-flavoured copy. resolveChannelColor answers both channels (leftBorder,
// background) with rules-first-then-select-option, exactly as TableBody paints
// a row; colorRuleFieldIds is the walk over the rules' conditions that TableGrid
// spreads into its fetch (T794 made it shared after the calendar grew a private
// one). A rule on a column the fetch does not carry evaluates false with no
// word to anyone -- and intermittently, since an early fetch sends '' (every
// field) and the same rule then works. So the ids go into the narrowing.
import { rowPaint, channelBlinkStyle, colorRuleFieldIds } from '../../components/table/tableHelpers';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1404 / KL-698: stable defaults, or the reload effect loops
import { useTheme } from '../../context/ThemeContext';
// T1395: print. The tree publishes what a query cannot express and nothing a
// query can: `rowOrder` (the contract's own sequence key) = this widget's
// flattened walk; `scopeRowIds` = the kept set -- PUBLISHED EVEN WHEN EMPTY,
// because router_export treats [] as zero rows and a MISSING key as the whole
// table unfiltered, and that one falsy coercion is the difference between an
// honest empty page and printing rows the widget never showed; `tree.rows` =
// {rowid: {depth, path}}; `tree.labels` resolved here because paper does not
// fall back to a field title the way the screen does.
import usePrintState from '../../hooks/usePrintState';
import { printFieldIds, printableColorRules } from '../../utils/printState';
import { fieldLabel } from '../../utils/fieldMeta';
import { useTranslation } from 'react-i18next';   // T1447
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { SetupIssueStrip } from '../../components/WidgetStates';   // T1491: four copies of this strip appeared in one week


// T1495: the tree's indent, which lived as `6 + depth * 18` inside the JSX. The
// numbers are a SCALE, not a coincidence -- one step per level plus a base gutter
// -- and typed inline they were invisible to anyone changing density (T968) and
// had no relation to MenuItem's own indent. Named here so the render asks for a
// role. Deliberately NOT moved to treeModel.js: that module is pure data shape
// and knows nothing about pixels, which is why the literal ended up in the JSX
// in the first place.
const INDENT_BASE_PX = 6;   // gutter before a depth-0 row
const INDENT_PX = 18;       // one nesting level
const rid = row => row?.Id ?? row?.id;
// T1392: which field types compare as numbers / as dates in the sibling order.
const NUM_UIDTS  = new Set(['Number','Decimal','Currency','Percent','FormulaNumber','Rating','Duration','AutoNumber','Count']);
const DATE_UIDTS = new Set(['Date','DateTime','FormulaDate','CreatedTime','LastModifiedTime']);

export default function TreeWidget({ config = {}, widgetId = null, actionWidgetId = null, extraFilters = '', onHeightChange = null, fullBleed = false, onTypeConfigChange = null, viewNav = null , scopeRowIds = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, parentFieldId = '', labelFieldId = '', extraFieldId = '', filters,
    photoFieldId = '', photoSide = 'left', slot1FieldId = '', slot2Fields = EMPTY_LIST, rowHeight = CARD_ROW_HEIGHT_DEFAULT,
    allowOpenRecord = true, allowOpenRecordPerms = null, allowUserSearch = true, allowUserSearchPerms = null, allowUserRowHeight = false, allowUserRowHeightPerms = null,
    sortFieldId = '', sortDir = 'asc',
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null, filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,
    colorRules = EMPTY_OBJECT,
    buttons = EMPTY_LIST,   // T1388 S6: page-level action buttons, the table's set (record-only kinds are dropped by widgetActionButtons)
    startOpen = 'roots', showCounts = true,
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null, cardActions = null,   // T1836: quick actions on a row
  } = config;
  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const [schema, setSchema] = useState([]);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [q, setQ] = useState('');
  const [expanded, setExpanded] = useState(null);   // null = untouched -> derived from startOpen
  const rootRef = useRef(null);
  const scrollRef = useRef(null);
  // T1391: per-role gates, then the viewer's own row height (opt-in, remembered
  // per table in this browser, reset whenever the designer changes the default
  // -- byte-for-byte the table's contract, TableGrid:243/570).
  const { user } = useAuth();
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const canOpen   = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)
    && !!config.recordLayoutId;
    // T1464: and a layout must be PICKED. Without this the widget still showed the
    // affordance, and the click ended on a modal written for the designer --
    // "No record layout selected. Pick one in the widget setup." -- shown to a user
    // who has no way into the setup. An affordance leading nowhere is worse than
    // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  const canSearch = allowUserSearch !== false && canSeeByPerms(allowUserSearchPerms, user);
  const canUserRH = !!allowUserRowHeight && canSeeByPerms(allowUserRowHeightPerms, user);
  const LS_ROW_H_KEY = tableStateKey('edablo_user_rh_', tableId, wid);
  const [userRowHeight, setUserRowHeight] = useState(null);
  const [rhOpen, setRhOpen] = useState(false);
  const rhBtnRef = useRef(null);
  // The stored override CARRIES THE DEFAULT IT WAS MADE AGAINST -- {v, base}
  // -- and counts only while the designer's default is still that `base`.
  // Two failed shapes led here, both measured on the BOM through a reload:
  //   1. TableGrid's pair (reset on [rowHeight], read on [key]): the reset fires
  //      on MOUNT like any effect and deletes the key before the read -- the
  //      viewer's choice never survives F5 (key present +300 ms, gone +1500 ms).
  //   2. A previous-value ref guarding the reset: fixes F5, but a default the
  //      designer changed BETWEEN reloads is invisible to a ref that starts
  //      life at the new value -- the stale override wins forever.
  // Tying the value to its base needs no in-memory memory at all: a reload
  // after a default change reads {v:0, base:2} against rowHeight 4, sees the
  // mismatch, drops it. writeJSON/readJSON because this is an OBJECT -- the raw
  // pair stringifies objects to "[object Object]" (the Timer's T1304 lesson).
  useEffect(() => {
    if (!LS_ROW_H_KEY) return;
    const st = readJSON(LS_ROW_H_KEY);
    if (st && typeof st === 'object' && st.base === rowHeight && Number.isFinite(st.v)) setUserRowHeight(st.v);
    else { setUserRowHeight(null); if (st != null) removeKey(LS_ROW_H_KEY); }
  }, [LS_ROW_H_KEY, rowHeight]);
  const effRowHeight = canUserRH ? (userRowHeight ?? rowHeight) : rowHeight;

  // T1393: curated user filters -- hidden + role gating (T1012/T1014), runtime
  // state and T270 persistence all come from the shared hooks; this widget only
  // decides what to DO with the resulting conditions (below).
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, saved, dropdownConditions,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, colorRules, allowSavedFilters,
  });

  // One id -> field map, read by the card AND the widget's own field slots (T1836: was a linear find).
  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  const parentF = schemaMap[parentFieldId] || null, labelF = schemaMap[labelFieldId] || schema.find(f => f.primary) || null, extraF = schemaMap[extraFieldId] || null;
  const setupIssue = !tableId ? t('tree.setupTable')
    : !parentF ? t('tree.setupParentField')
    : (parentF.link_row_table_id != null && String(parentF.link_row_table_id) !== String(tableId)) ? t('tree.parentMustLinkSame')
    : null;
  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  // T1474: schema first, then rows narrowed from it -- the shape Scheduler,
  // Matrix and Tree each wrote out.
  //
  // T1381: the CARD's fields belong in the narrowing too. Measured on the real
  // BOM the moment the card shipped: the row rendered its field LABELS with no
  // values and no thumbnail, because T1378 was still fetching only
  // parent/label/extra and the card asked for columns that had never left the
  // server. Exactly the failure KL-684 names -- a narrowing that silently drops
  // what it cannot see, and looks like missing DATA rather than a bad request.
  const wantFieldIds = useMemo(() => {
    const cardIds = [photoFieldId, slot1FieldId,
      ...(Array.isArray(slot2Fields) ? slot2Fields.map(x => x?.fieldId) : [])];
    const colorIds = [...colorRuleFieldIds(colorRules), colorRules?.backgroundField, colorRules?.leftBorderField];
    return [parentFieldId, labelFieldId, extraFieldId, sortFieldId, ...cardIds, ...userFilterFieldIds, ...colorIds, ...cardActionFieldIds(cardActions)];
  }, [parentFieldId, labelFieldId, extraFieldId, sortFieldId, photoFieldId, slot1FieldId,
      slot2Fields, userFilterFieldIds, colorRules, cardActions]);
  useSchemaThenRows({
    tableId, pageId, wid, wantFieldIds, where: devWhere, lastEvent,
    setSchema, setRows, setErr,
    scopeRowIds,   // T1436: see the Scheduler -- the host's scope was arriving and being dropped
  });

  const tree = useMemo(() => (rows && parentF) ? buildTree(rows, rid, r => parentIdsOf(r[parentF.title])) : null, [rows, parentF]);
  const labelOf = useCallback(r => cellText(labelF ? r[labelF.title] : '') || ('#' + rid(r)), [labelF]);
  // T1392: sibling order. treeModel.flatten has always taken a key + comparator;
  // until now the widget passed the label. A chosen field supplies the key, and
  // the comparator follows the field's TYPE -- numbers and dates compare as
  // numbers and dates, everything else through the shared collator -- because
  // "10" before "9" and "2025-1" before "2024-12" are what a text compare gives
  // you on those columns. Direction flips the sign; the hierarchy never moves.
  const sortF = schemaMap[sortFieldId] || null;
  const sortKeyOf = useCallback(r => {
    if (!sortF) return labelOf(r);
    const v = r[sortF.title];
    if (NUM_UIDTS.has(sortF.uidt)) { const n = Number(v); return Number.isFinite(n) ? n : null; }
    if (DATE_UIDTS.has(sortF.uidt)) { const t = Date.parse(v); return Number.isFinite(t) ? t : null; }
    return cellText(v);
  }, [sortF, labelOf]);
  const siblingCompare = useCallback((a, b) => {
    const s = sortDir === 'desc' ? -1 : 1;
    if (a == null && b == null) return 0;
    if (a == null) return 1;   // empties last, whatever the direction
    if (b == null) return -1;
    return s * (typeof a === 'number' && typeof b === 'number' ? (a - b) : collatorCompare(String(a), String(b)));
  }, [sortDir]);
  const quick = useCardActions({ config: cardActions, schemaMap, tableId, pageId, widgetId: wid, rows });
  const rowPx = PX_MAP[effRowHeight] ?? PX_MAP[CARD_ROW_HEIGHT_DEFAULT];
  // T1381: FALLBACK, not migration. A tree configured before the card editor has
  // only labelFieldId/extraFieldId; mapping them onto slot1/slot2 here means such
  // a tree renders identically without anybody rewriting its saved config. A card
  // counts as configured once it names a photo, a first slot or any extra field.
  // T2121: the title falls back to the primary field (treeModel.treeCard).
  const primaryFieldId = useMemo(() => (schema || []).find(f => f.primary)?.id ?? '', [schema]);
  const cardDef = useMemo(() => treeCard({ photoFieldId, photoSide, slot1FieldId, slot2Fields, labelFieldId, primaryFieldId }),
    [photoFieldId, photoSide, slot1FieldId, slot2Fields, labelFieldId, primaryFieldId]);

  // Open state: 'all' = every branch, 'roots' = the first level, 'none' = closed. T2086: only a SEARCH opens all (a hit must show); tabs/dropdowns no longer do -- any filter forced "all open" and collapse died once a page had a default dropdown.
  const openSet = useMemo(() => {
    if (expanded && !q.trim()) return expanded;
    if (!tree) return new Set();
    if (startOpen === 'all' || q.trim()) return null;
    if (startOpen === 'roots') return new Set(tree.roots);
    return new Set();
  }, [expanded, tree, startOpen, q]);
  // T1393: one predicate for search AND the user filters, and one keep-the-
  // family pass over it (matchingIds: a hit plus every ancestor). T1081 guard
  // via leafOverride -- a condition on a field ABSENT from this viewer's schema
  // (role-masked, stripped server-side) yields null, which evalNode DROPS, so
  // "don't know" never becomes "false" and a section of the tree does not
  // vanish for one role and stay for another.
  const searchHit = useMemo(() => { const s = q.trim().toLowerCase(); return s ? (r => labelOf(r).toLowerCase().includes(s) || (extraF && cellText(r[extraF.title]).toLowerCase().includes(s))) : null; }, [q, labelOf, extraF]);   // null = no search; shared by the view and the T2252 tab counts
  const leafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  // `keep` = hits + every ancestor (the family). `hits` = the rows that
  // actually satisfy the predicate. The difference is the PATH rows -- kept so
  // a hit has its context, but not matches -- and they render muted below, so a
  // reader does not take an ancestor for a match. Same rule for the search box.
  // Direction is UPWARD only, deliberately and as the search has always been: a
  // matching parent does not drag its non-matching children in. The maintainer's call if
  // he wants the subtree too; that is a second pass over `keep`, not a tweak.
  const { keep, hits } = useMemo(() => {
    if (!tree || (!searchHit && !userFilterTree)) return { keep: null, hits: null };
    const filterHit = r => !userFilterTree || evalNode(userFilterTree, r, schemaMap, { leafOverride }) !== false;
    const pred = r => (!searchHit || searchHit(r)) && filterHit(r);
    const hits = new Set([...tree.byId.entries()].filter(([, r]) => pred(r)).map(([id]) => id));
    return { keep: matchingIds(tree, pred), hits };
  }, [tree, searchHit, userFilterTree, schemaMap, leafOverride]);
  const tabCounts = useLocalTabCounts({ config, rows, tabs: visibleUserTabs, dropdownConditions, hit: searchHit, evalTree: (tr, r) => evalNode(tr, r, schemaMap, { leafOverride }) });   // T2252
  // Dropdown option swatches, from the schema this widget already fetched.
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  const items = useMemo(() => {
    if (!tree) return [];
    const flat = flatten(tree, openSet, sortKeyOf, siblingCompare);
    return keep ? flat.filter(x => keep.has(x.id)) : flat;
  }, [tree, keep, openSet, sortKeyOf, siblingCompare]);

  const toggle = (id) => setExpanded(prev => { const base = new Set(prev ?? (openSet === null ? (tree ? [...tree.byId.keys()] : []) : openSet)); if (base.has(id)) base.delete(id); else base.add(id); return base; });
  const setAll = (open) => setExpanded(open ? new Set(tree ? [...tree.byId.keys()] : []) : new Set());
  const openRec = useOpenRecord();
  const open = (id) => { if (!canOpen) return; openRec({ tableId, rowId: id, pageId, widgetId: wid, layoutId: config.recordLayoutId || null }); };

  // T1386: Auto / Fixed was a DEAD control until now -- T1381 added the switch
  // to the setup panel while the widget measured nothing and InterfaceCanvas
  // listened for nothing, so "Auto" wrote a config key no one read and the box
  // stayed the size it was drawn. Reuses the shared hook rather than a fourth
  // measuring loop; `contentKey` is the visible item count, so opening a branch
  // re-measures.
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    contentKey: items.length, ready: rows != null, defaultAuto: true, fullBleed,
  });

  usePrintState(wid, () => {
    if (!tableId || !tree) return null;
    const card = cardDef || { photoFieldId: '', photoSide, slot1FieldId: labelFieldId, slot2Fields: extraF ? [{ fieldId: extraF.id }] : [] };
    const rowsMeta = {}; const order = [];
    for (const it of items) { order.push(Number(it.id)); rowsMeta[it.id] = { depth: it.depth, path: !!(hits && !hits.has(it.id)) }; }
    const labels = {};
    for (const f of (card.slot2Fields || [])) { const sf = schemaMap[f.fieldId]; if (sf) labels[f.fieldId] = fieldLabel(sf, null); }
    return {
      kind: 'view', viewType: 'tree', tableId,
      filters: devWhere || '',
      scopeRowIds: keep ? [...keep].map(Number) : null,
      rowOrder: order,
      sort: [],
      fieldIds: printFieldIds(card, [parentFieldId, sortFieldId, colorRules?.backgroundField, colorRules?.leftBorderField, ...colorRuleFieldIds(colorRules)]),
      card,
      colorRules: printableColorRules(colorRules),
      tree: { rowHeight: effRowHeight, rows: rowsMeta, labels },
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  const actionButtons = widgetActionButtons(buttons);   // T1388 S6
  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden bg-surface" data-tree="1">
      {/* T1457: the header below carries data-toolbar -- it holds the view
          switcher, and every other view type of this envelope already has it. */}
      {(hasHeader || actionButtons.length > 0 || (viewNav && viewNav.canSwitch)) && (
        <div data-toolbar className="px-2.5 pt-2 shrink-0 flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {hasHeader && (
              <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
                description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
                align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
            )}
          </div>
          {/* T1388 S6: the same strip the table puts beside its title -- server-enforced roles, hidden buttons skipped (router_actions). */}
          {actionButtons.length > 0 && (
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} className="shrink-0 pt-0.5" />
          )}
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
        </div>
      )}
      <WidgetUserFilterBar
        visibleUserTabs={visibleUserTabs} visibleUserDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
        allTab={allTab} onReorderTabs={onReorderTabs} onReorderDropdowns={onReorderDropdowns}
        activeTabId={activeTabId} setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues} fieldOptions={userFilterFieldOptions}
        tableId={tableId} pageId={pageId} wid={wid} saved={saved} tabCounts={tabCounts} showTabCounts={!!config.showTabCounts} hideEmptyTabs={!!config.hideEmptyTabs} />
      <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0 text-xs">
        {canSearch ? <div className="relative flex-1 min-w-[140px]">
          <Search size={14} className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-fg-faint" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder={t('tree.searchPlaceholder')} data-tree-search="1"
            className="w-full h-7 rounded-lg border border-line bg-surface pl-7 pr-2 text-xs text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none" />
        </div> : <div className="flex-1" />}
        <button type="button" onClick={() => setAll(true)} title={t('tree.expandAll')} className="rounded-lg border border-line h-7 w-7 flex items-center justify-center text-fg-2 hover:bg-surface-2"><ChevronsUpDown size={14} /></button>
        <button type="button" onClick={() => setAll(false)} title={t('tree.collapseAll')} className="rounded-lg border border-line h-7 w-7 flex items-center justify-center text-fg-2 hover:bg-surface-2"><ChevronsDownUp size={14} /></button>
        {canUserRH && (
          <div className="relative" ref={rhBtnRef}>
            <button type="button" onClick={() => setRhOpen(p => !p)} title={t('tree.rowHeight')} data-tree-rh="1"
              className={'rounded-lg border border-line h-7 w-7 flex items-center justify-center ' + (rhOpen ? 'bg-accent-bg text-accent' : 'text-fg-2 hover:bg-surface-2')}>
              <AlignJustify size={14} />
            </button>
            {rhOpen && (
              <SmartPortal anchor={rhBtnRef} onClose={() => setRhOpen(false)}>
                <MenuSurface>
                  {ROW_HEIGHT_LADDER.map(opt => (
                    <MenuItem key={opt.v} active={effRowHeight === opt.v}
                      onClick={() => { setUserRowHeight(opt.v); if (LS_ROW_H_KEY) writeJSON(LS_ROW_H_KEY, { v: opt.v, base: rowHeight }); setRhOpen(false); }}>
                      {opt.l} <span className="text-2xs text-fg-faint ml-1">{opt.s}</span>
                    </MenuItem>
                  ))}
                  <MenuSeparator />
                  <MenuItem icon={RotateCcw} disabled={userRowHeight == null}
                    onClick={() => { setUserRowHeight(null); if (LS_ROW_H_KEY) removeKey(LS_ROW_H_KEY); setRhOpen(false); }}>
                    Reset to default
                  </MenuItem>
                </MenuSurface>
              </SmartPortal>
            )}
          </div>
        )}
        {rows == null && tableId && <Loader2 size={14} className="animate-spin text-fg-faint" />}
        {tree && <span className="text-2xs text-fg-faint tabular-nums" data-tree-stats="1">{t('tree.rootCount', { count: tree.roots.length })} · {t('viewState.recordCount', { count: rows.length })}</span>}
      </div>
      {(setupIssue || err) && (
        <SetupIssueStrip issue={setupIssue} error={err} icon={AlertTriangle} />
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 text-xs" style={{ maxHeight: scrollCapPx ?? undefined, overflowY: overflowY ?? 'auto' }}>
        {tree && items.length === 0 && <div className="px-3 py-4 text-fg-faint">{(q || userFilterTree) ? t('tree.nothingMatches') : t('tree.noRecords')}</div>}
        {items.map(it => {
          const r = quick.rowOf(tree.byId.get(it.id));
          const isOpen = openSet === null || openSet.has(it.id);   // T2086: same set flatten walks (was: any filter = open)
          const isPath = !!(hits && !hits.has(it.id));
          // T1394: a path row keeps its muting and gets NO rule colour -- the
          // muting says why the row is here, the colour would say what it is,
          // and only the first is in question for an ancestor kept for context.
          // T1474: the path row is deliberately unpainted, so it skips the helper
          // entirely rather than asking it for colours it will throw away.
          const { border: _border, bg: _bg, bgColor: _bgColor, ink: _ink } = isPath
            ? { border: null, bg: null, bgColor: null }
            : rowPaint(colorRules, r, schemaMap, _isDark);
          return (
            <CardQuickActions key={it.id} actions={quick} row={r} buttonsClass="top-1/2 -translate-y-1/2 right-7"><div data-tree-node={it.id} data-depth={it.depth} data-tree-path={isPath ? '1' : undefined}
              data-tree-color={_bgColor || _border ? '1' : undefined}
              className={'flex items-center gap-1 border-b border-line hover:bg-surface-2 group' + (isPath ? ' opacity-50' : '')}
              style={{ paddingLeft: INDENT_BASE_PX + it.depth * INDENT_PX,
                ...(_bgColor ? { backgroundColor: _bgColor } : {}), ...(_ink ?? {}), ...(channelBlinkStyle(_bg, _bgColor, null) ?? {}),
                ...(_border ? { boxShadow: `inset 3px 0 0 ${_border.hue}` } : {}), ...(_border ? (channelBlinkStyle(null, null, _border) ?? {}) : {}) }}>
              <button type="button" onClick={() => it.hasChildren && toggle(it.id)} tabIndex={-1}
                className={'w-9 md:w-5 h-7 flex items-center justify-center shrink-0 ' + (it.hasChildren ? 'text-fg-2' : 'text-transparent')} title={it.hasChildren ? (isOpen ? t('tree.collapse') : t('tree.expand')) : undefined} data-tree-toggle={it.hasChildren ? it.id : undefined}>
                {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              </button>
              <button type="button" onClick={() => open(it.id)} className={'flex-1 min-w-0 flex items-center gap-2 text-left' + (cardDef ? ' py-0.5' : ' h-7') + (canOpen ? '' : ' cursor-default')} title={canOpen ? t('tree.openRecord') : undefined}>
                {/* T1381: with a card definition the row shows the chosen fields
                    (and a preview image) through the SAME MiniatureCard every
                    other card surface uses; its own height then sets the row
                    height. Without one, the original single-line label + faint
                    second column is kept verbatim, so existing trees are
                    untouched and need no config migration.
                    T1387: ONE number (rowHeight) drives the card row. Labels need a
                    second line, so they appear from 2 lines up; at 1 line everything
                    goes inline; the thumbnail is as tall as the row. The maintainer's model --
                    it replaced a separate "show labels" switch on purpose. */}
                {cardDef ? (
                  <MiniatureCard def={cardDef} row={r} schemaMap={schemaMap} fallbackLabel={labelOf(r)} dense
                    rowPx={rowPx} showLabels={effRowHeight >= 1} inline={effRowHeight === 0}
                    className="!border-transparent !bg-transparent flex-1 min-w-0" />
                ) : (<>
                  <span className="truncate text-fg">{labelOf(r)}</span>
                  {extraF && <span className="truncate text-2xs text-fg-faint">{cellText(r[extraF.title])}</span>}
                </>)}
                {showCounts && it.count > 0 && <span className="ml-auto mr-2 text-2xs tabular-nums text-fg-faint" data-tree-count={it.id}>{it.count}</span>}
                {canOpen && <ExternalLink size={12} className="mr-2 shrink-0 text-fg-faint opacity-0 group-hover:opacity-100 [@media(hover:none)]:opacity-60" />}
              </button>
            </div></CardQuickActions>
          );
        })}
        {!tableId && <div className="px-3 py-6 text-center text-fg-faint"><ListTree size={26} className="mx-auto mb-2" />{t('tree.setupEmpty')}</div>}
      </div>
    </div>
  );
}
